"""Publishing guard: validate, inject provenance, upsert, defer unknown hubs.

Write tools never leave this module without a v4 check. Read tools are forwarded
unchanged. Destructive verbs do not touch the network unless the caller passes
the explicit flag.
"""

from __future__ import annotations

import socket
import uuid

from cornelius_runner.sectio.client import SectioClient, ToolResult
from cornelius_runner.sectio.errors import (
    DestructiveRefused,
    HubDeferred,
    SchemaRejected,
    SectioToolError,
)
from cornelius_runner.sectio.schema import (
    DESTRUCTIVE_TOOLS,
    READ_TOOLS,
    parse_frontmatter,
    render_markdown,
    validate_properties,
    walk_tree,
)


class PublishingGuard:
    def __init__(
        self,
        *,
        client: SectioClient,
        space_id: str,
        run_id: str,
        skill: str = "",
        workspace: str = "",
        host: str | None = None,
        allow_destructive: bool = False,
    ) -> None:
        self.client = client
        self.space_id = space_id.strip()
        self.run_id = run_id
        self.skill = skill
        self.workspace = workspace or "cornelius"
        self.host = host or socket.gethostname()
        self.allow_destructive = allow_destructive
        self._tree_cache: list[dict] | None = None
        self.published: list[dict] = []

    def read(self, tool: str, arguments: dict | None = None) -> ToolResult:
        if tool not in READ_TOOLS:
            raise SchemaRejected("UNKNOWN_TOOL", f"{tool} is not a read tool")
        return self.client.call(tool, arguments or {})

    def publish(
        self,
        *,
        title: str,
        properties: dict,
        body: str = "",
        reason: str | None = None,
    ) -> dict:
        """Create or update one page. Returns action created, updated, or unchanged."""
        props = dict(properties)
        if "title" not in props:
            props["title"] = title
        # Local gate first. An undeclared key must not open a socket.
        validate_properties(props)
        self._require_space_id()
        cleaned_reason = self._reason(reason, props)
        if props.get("type") == "Hub":
            self._refuse_hub_create()
        self._require_existing_parent(props)
        markdown = render_markdown(props, body)
        provenance = self.provenance(f"{self.skill} {props['id']}".strip())
        page_id = self._existing_page_id(str(props["id"]))
        if page_id is None:
            result = self.client.call(
                "create_page",
                {
                    "spaceId": self.space_id,
                    "title": title,
                    "markdown": markdown,
                    "reason": cleaned_reason,
                    "provenance": provenance,
                },
            )
            return self._record(
                {
                    "action": "created",
                    "exit_code": 0,
                    "page_id": result.structured.get("pageId"),
                    "id": props["id"],
                    "markdown": markdown,
                    "properties": props,
                    "provenance": provenance,
                }
            )
        current = self.client.call("get_page", {"pageId": page_id})
        if current.text.strip() == markdown.strip():
            return self._record(
                {
                    "action": "unchanged",
                    "exit_code": 0,
                    "page_id": page_id,
                    "id": props["id"],
                    "markdown": markdown,
                    "properties": props,
                    "provenance": provenance,
                }
            )
        updated = self._update_with_one_retry(
            page_id=page_id,
            title=title,
            markdown=markdown,
            reason=cleaned_reason,
            provenance=provenance,
        )
        return self._record(
            {
                "action": "updated",
                "exit_code": 0,
                "page_id": page_id,
                "id": props["id"],
                "markdown": markdown,
                "properties": props,
                "provenance": provenance,
                "result": updated.structured,
            }
        )

    def call_write(self, tool: str, arguments: dict | None = None) -> ToolResult:
        """Forward one write tool after the destructive check and injection."""
        args = dict(arguments or {})
        blocked = tool in DESTRUCTIVE_TOOLS or self._arguments_create_hub(tool, args)
        if blocked and not self.allow_destructive:
            raise DestructiveRefused(tool)
        if "properties" in args and isinstance(args["properties"], dict):
            validate_properties(args["properties"])
        markdown = args.get("markdown")
        if isinstance(markdown, str) and markdown.strip():
            props, _body = parse_frontmatter(markdown)
            if props:
                validate_properties(props)
        args["provenance"] = self.provenance(tool)
        args["reason"] = self._reason(
            args.get("reason") if isinstance(args.get("reason"), str) else None, {}
        )
        if tool == "create_page" and "spaceId" not in args:
            self._require_space_id()
            args["spaceId"] = self.space_id
        return self.client.call(tool, args)

    def _record(self, payload: dict) -> dict:
        """Keep the page the guard actually sent, so a receipt can re-validate it."""
        self.published.append(payload)
        return payload

    def provenance(self, title: str | None = None) -> dict:
        """Provenance the model cannot omit or replace."""
        payload = {
            "tool": "cornelius",
            "host": self.host,
            "workspace": self.workspace,
            "conversationId": self.run_id,
        }
        if title:
            payload["title"] = title[:200]
        return payload

    def _update_with_one_retry(
        self,
        *,
        page_id: str,
        title: str,
        markdown: str,
        reason: str,
        provenance: dict,
    ) -> ToolResult:
        """Send expectedSha from get_page. On STALE_WRITE, re-read once and retry."""
        last_error: SectioToolError | None = None
        for attempt in range(2):
            current = self.client.call("get_page", {"pageId": page_id})
            expected = str(current.structured.get("sha") or "")
            try:
                return self.client.call(
                    "update_page",
                    {
                        "pageId": page_id,
                        "title": title,
                        "markdown": markdown,
                        "mode": "replace",
                        "reason": reason,
                        "provenance": provenance,
                        "expectedSha": expected,
                    },
                )
            except SectioToolError as exc:
                last_error = exc
                if exc.code != "STALE_WRITE" or attempt == 1:
                    raise
        assert last_error is not None
        raise last_error

    def _existing_page_id(self, sectio_id: str) -> str | None:
        # Ask for every kind and both scopes. The server default hides learned pages.
        result = self.client.call(
            "query_pages",
            {
                "spaceId": self.space_id,
                "filters": [{"key": "id", "op": "eq", "value": sectio_id}],
                "kinds": ["page", "decision", "log"],
                "scopes": ["own", "learned"],
                "limit": 5,
            },
        )
        items = result.structured.get("items") or []
        for item in items:
            if not isinstance(item, dict):
                continue
            props = (
                item.get("properties")
                if isinstance(item.get("properties"), dict)
                else {}
            )
            candidate = props.get("id") or item.get("sectioId")
            if candidate != sectio_id:
                continue
            page_id = item.get("pageId") or item.get("id")
            if isinstance(page_id, str) and page_id:
                return page_id
        return None

    def _require_existing_parent(self, properties: dict) -> None:
        self._load_tree()
        parent = properties.get("isPartOf")
        if not isinstance(parent, str) or not parent.strip():
            self._defer(
                properties,
                code="ROOT_NOT_HUB",
                why_not="Only a Hub may omit isPartOf, and Cornelius does not create Hubs.",
            )
        nodes = walk_tree(self._tree_cache or [])
        if any(node.get("id") == parent for node in nodes):
            return
        self._defer(
            properties,
            code="UNRESOLVED_HUB",
            why_not=(
                f"No page {parent} exists in the space tree. "
                "Cornelius does not invent a Hub."
            ),
        )

    def _defer(self, properties: dict, *, code: str, why_not: str) -> None:
        nodes = walk_tree(self._tree_cache or [])
        nearest = [
            str(node.get("id"))
            for node in nodes
            if node.get("type") == "Hub" and node.get("id")
        ]
        parent = properties.get("isPartOf")
        proposal = {
            "code": code,
            "id": properties.get("id"),
            "isPartOf": parent,
            "suggested_hub_name": parent,
            "nearest_hubs": nearest,
            "why_not": why_not,
            "message": f"{code}: {why_not}",
        }
        raise HubDeferred(proposal)

    def _load_tree(self) -> list:
        if self._tree_cache is not None:
            return self._tree_cache
        result = self.client.call("get_tree", {"spaceId": self.space_id, "depth": 12})
        tree = result.structured.get("tree")
        if tree is None:
            tree = []
        if not isinstance(tree, list):
            raise SchemaRejected("INVALID_TREE", "get_tree did not return a list")
        self._tree_cache = tree
        return tree

    def _refuse_hub_create(self) -> None:
        if not self.allow_destructive:
            raise DestructiveRefused("create_page")
        raise HubDeferred(
            {
                "code": "HUB_REQUEST_REQUIRED",
                "message": "HUB_REQUEST_REQUIRED: a root Hub needs requested_by and request, which headless mode does not mint.",
                "nearest_hubs": [],
                "why_not": "Headless Cornelius does not create Hubs.",
            }
        )

    def _arguments_create_hub(self, tool: str, arguments: dict) -> bool:
        if tool != "create_page":
            return False
        markdown = arguments.get("markdown")
        if isinstance(markdown, str):
            props, _body = parse_frontmatter(markdown)
            if props.get("type") == "Hub":
                return True
        return arguments.get("type") == "Hub"

    def _require_space_id(self) -> None:
        try:
            uuid.UUID(self.space_id)
        except ValueError as exc:
            raise SchemaRejected(
                "INVALID_SPACE", "SECTIO_SPACE_ID must be a UUID"
            ) from exc

    def _reason(self, reason: str | None, properties: dict) -> str:
        text = (reason or "").strip()
        if not text:
            target = properties.get("id") or "page"
            text = f"Publish {target}"
        if len(text) > 200:
            raise SchemaRejected("INVALID_REASON", "reason must be 1-200 characters")
        return text
