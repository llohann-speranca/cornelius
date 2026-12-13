"""In-process Streamable HTTP MCP server. Never the real Sectio instance."""

from __future__ import annotations

import hashlib
import json
import socket
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Self

import yaml


@dataclass
class StoredPage:
    sectio_id: str
    page_id: str
    title: str
    markdown: str
    sha: str
    properties: dict
    stale_once: bool = False
    next_sha: str | None = None
    labels: list = field(default_factory=list)
    superseded: bool = False
    ended: bool = False
    kind: str = "page"


@dataclass
class MockMcpServer:
    tree: list = field(default_factory=list)
    pages: dict[str, StoredPage] = field(default_factory=dict)
    calls: list[dict] = field(default_factory=list)
    saw_bearer: bool = False

    def __post_init__(self) -> None:
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.mcp = self  # type: ignore[attr-defined]
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self) -> Self:
        self._thread.start()
        host, port = self.httpd.server_address
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            try:
                with socket.create_connection((host, port), timeout=0.1):
                    return self
            except OSError:
                time.sleep(0.02)
        raise RuntimeError("mock MCP server did not accept connections")

    def __exit__(self, *exc) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self._thread.join(timeout=3)

    @property
    def url(self) -> str:
        host, port = self.httpd.server_address
        return f"http://{host}:{port}/mcp"

    def add_page(self, page: StoredPage) -> None:
        self.pages[page.page_id] = page

    def handle(self, name: str, arguments: dict) -> dict:
        self.calls.append({"name": name, "arguments": arguments})
        if name == "get_tree":
            return _ok(json.dumps(self.tree), {"tree": self.tree})
        if name == "query_pages":
            items = []
            for page in self.pages.values():
                if not _matches(page, arguments.get("filters") or []):
                    continue
                if not _allows(page.properties.get("scope"), arguments.get("scopes")):
                    continue
                if not _allows(page.kind, arguments.get("kinds")):
                    continue
                items.append(
                    {
                        "id": page.page_id,
                        "pageId": page.page_id,
                        "sectioId": page.sectio_id,
                        "title": page.title,
                        "sha": page.sha,
                        "properties": page.properties,
                        "labels": list(page.labels),
                        "superseded": page.superseded,
                        "ended": page.ended,
                        "kind": page.kind,
                    }
                )
            offset = int(arguments.get("offset") or 0)
            limit = arguments.get("limit")
            if limit is not None:
                items = items[offset : offset + int(limit)]
            return _ok(
                "query",
                {
                    "items": items,
                    "limit": int(limit) if limit is not None else len(items),
                    "offset": offset,
                },
            )
        if name == "get_page":
            page = self.pages.get(arguments.get("pageId", ""))
            if page is None:
                return _err("NOT_FOUND", "Page not found")
            return _ok(
                page.markdown,
                {
                    "pageId": page.page_id,
                    "sha": page.sha,
                    "properties": page.properties,
                },
            )
        if name == "update_page":
            page = self.pages.get(arguments.get("pageId", ""))
            if page is None:
                return _err("NOT_FOUND", "Page not found")
            if page.stale_once and arguments.get("expectedSha") == page.sha:
                page.stale_once = False
                page.sha = page.next_sha or (page.sha + "-new")
                return _err(
                    "STALE_WRITE",
                    "Page changed since expectedSha",
                    {"currentSha": page.sha},
                )
            if arguments.get("expectedSha") != page.sha:
                return _err(
                    "STALE_WRITE",
                    "Page changed since expectedSha",
                    {"currentSha": page.sha},
                )
            page.markdown = arguments.get("markdown", page.markdown)
            page.title = arguments.get("title", page.title)
            parsed = _properties_from_markdown(page.markdown)
            if parsed:
                page.properties = parsed
                if isinstance(parsed.get("id"), str):
                    page.sectio_id = parsed["id"]
            page.sha = hashlib.sha256(page.markdown.encode()).hexdigest()
            return _ok(
                f"Updated {page.page_id}",
                {"pageId": page.page_id, "sha": page.sha},
            )
        if name == "create_page":
            markdown = str(arguments.get("markdown") or "")
            parsed = _properties_from_markdown(markdown)
            page_id = f"created-{len(self.pages) + 1}"
            sha = hashlib.sha256(markdown.encode()).hexdigest()
            self.pages[page_id] = StoredPage(
                sectio_id=str(parsed.get("id") or page_id),
                page_id=page_id,
                title=str(arguments.get("title") or parsed.get("title") or ""),
                markdown=markdown,
                sha=sha,
                properties=parsed,
                labels=list(arguments.get("labels") or []),
            )
            return _ok(
                "Created",
                {
                    "pageId": page_id,
                    "sha": sha,
                    "provenance": arguments.get("provenance"),
                },
            )
        return _ok(f"{name} ok", {"tool": name})


def _allows(value, allowed) -> bool:
    """A missing filter keeps the page. A missing value does too, so older fixtures still match."""
    if not allowed:
        return True
    if value is None:
        return True
    return value in allowed


def _properties_from_markdown(markdown: str) -> dict:
    if not markdown.startswith("---"):
        return {}
    parts = markdown.split("---", 2)
    if len(parts) < 3:
        return {}
    try:
        loaded = yaml.safe_load(parts[1]) or {}
    except yaml.YAMLError:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _matches(page: StoredPage, filters: list) -> bool:
    for clause in filters:
        if not isinstance(clause, dict):
            continue
        key = clause.get("key")
        if clause.get("op") == "eq" and page.properties.get(key) != clause.get("value"):
            return False
    return True


def _ok(text: str, structured: dict) -> dict:
    return {
        "content": [{"type": "text", "text": text}],
        "structuredContent": structured,
        "isError": False,
    }


def _err(code: str, message: str, details: dict | None = None) -> dict:
    body = {"code": code, "message": message, "details": details or {}}
    return {
        "content": [{"type": "text", "text": json.dumps(body)}],
        "structuredContent": body,
        "isError": True,
    }


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:
        mcp: MockMcpServer = self.server.mcp  # type: ignore[attr-defined]
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b""
        auth = self.headers.get("Authorization", "")
        mcp.saw_bearer = auth.startswith("Bearer ") and len(auth) > len("Bearer ")
        if self.path.rstrip("/") != "/mcp":
            self._send(404, {"error": "not the mcp path"})
            return
        if not mcp.saw_bearer:
            self._send(401, {"error": "missing bearer"})
            return
        try:
            body = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            self._send(400, {"error": "bad json"})
            return
        request_id = body.get("id")
        if body.get("method") != "tools/call":
            self._send(
                200,
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32601, "message": "Method not found"},
                },
            )
            return
        params = body.get("params") or {}
        result = mcp.handle(str(params.get("name")), params.get("arguments") or {})
        self._send(200, {"jsonrpc": "2.0", "id": request_id, "result": result})

    def log_message(self, format: str, *args) -> None:
        return

    def _send(self, status: int, payload: dict) -> None:
        encoded = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)
