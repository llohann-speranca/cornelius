"""Incremental Sectio mirror.

The active mirror is the set of pages a later search may read. Gone,
superseded, and ended pages are removed from that set. Scope and explicit
edges are read from the manifest this module writes, not from Brain/ folder
names or wiki-links.
"""

from __future__ import annotations

import json
from pathlib import Path

from cornelius_runner.sectio.client import SectioClient
from cornelius_runner.sectio.errors import SchemaRejected, SectioToolError
from cornelius_runner.sectio.schema import (
    CLASSES,
    V4_KEYS,
    parse_frontmatter,
    render_markdown,
)

PAGE_LIMIT = 100
MANIFEST_NAME = "mirror_manifest.json"

# Person, Team, and Service are records. These hubs hold the same kind of page.
REFERENCE_TYPES = frozenset({"Person", "Team", "Service"})
REFERENCE_HUBS = frozenset({"hub:people", "hub:organisations", "hub:services"})
PROPOSAL_HUBS = frozenset({"hub:proposals"})
_EDGE_LIST_KEYS = ("isAbout", "contradicts")

_OWN_MOUNTS = frozenset({"own", "voice", "core"})
_LEARNED_MOUNTS = frozenset({"learned"})
_REASONING_MOUNTS = frozenset({"@reasoning", "reasoning"})
_REFERENCE_MOUNTS = frozenset({"reference"})
_LOOKUP_MOUNTS = frozenset({"@lookup", "lookup"})


def sync_mirror(client: SectioClient, *, space_id: str, state_dir: Path) -> dict:
    """Enumerate pages, fetch new or changed shas, and rewrite the active mirror."""
    mirror = state_dir / "mirror"
    pages_dir = mirror / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    previous = load_manifest(mirror / MANIFEST_NAME)
    previous_by_id = {
        str(page["page_id"]): page
        for page in previous.get("pages") or []
        if page.get("page_id")
    }

    fetched: list[str] = []
    skipped: list[str] = []
    pruned: list[dict] = []
    active: list[dict] = []
    seen: set[str] = set()

    for item in _enumerate_pages(client, space_id):
        page_id = str(item.get("pageId") or item.get("id") or "")
        if not page_id or page_id in seen:
            continue
        seen.add(page_id)
        props = _item_properties(item)
        reason = _inactive_reason(item, props)
        if reason:
            pruned.append(_prune_record(item, props, page_id, reason))
            _delete_mirrored(mirror, previous_by_id.get(page_id), props, page_id)
            continue
        listed_sha = str(item.get("sha") or "")
        prior = previous_by_id.get(page_id)
        if _unchanged(mirror, prior, listed_sha):
            skipped.append(page_id)
            active.append(prior)
            continue
        try:
            current = client.call("get_page", {"pageId": page_id})
        except SectioToolError as exc:
            if exc.code == "NOT_FOUND":
                pruned.append(_prune_record(item, props, page_id, "gone"))
                _delete_mirrored(mirror, prior, props, page_id)
                continue
            raise
        remote_props = current.structured.get("properties")
        if not isinstance(remote_props, dict):
            remote_props = props
        markdown, kept = normalise_markdown(current.text, remote_props)
        if kept.get("supersededBy"):
            pruned.append(_prune_record(item, kept, page_id, "superseded"))
            _delete_mirrored(mirror, prior, kept, page_id)
            continue
        sha = str(current.structured.get("sha") or listed_sha)
        entry = _entry(
            page_id=page_id,
            properties=kept,
            sha=sha,
            labels=_labels(item, current.structured),
            kind=str(item.get("kind") or "page"),
        )
        path = pages_dir / _filename(entry["sectio_id"], page_id)
        path.write_text(markdown, encoding="utf-8")
        entry["path"] = f"pages/{path.name}"
        fetched.append(page_id)
        active.append(entry)

    for page_id, prior in previous_by_id.items():
        if page_id in seen:
            continue
        pruned.append(
            {
                "page_id": page_id,
                "sectio_id": prior.get("sectio_id"),
                "reason": "gone",
            }
        )
        _delete_mirrored(mirror, prior, {}, page_id)

    manifest = {"pages": active, "pruned": pruned}
    manifest_path = mirror / MANIFEST_NAME
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return {
        "active": len(active),
        "fetched": fetched,
        "skipped": skipped,
        "pruned": pruned,
        "manifest": str(manifest_path),
        "pages_dir": str(pages_dir),
    }


def load_manifest(path: Path) -> dict:
    if not path.is_file():
        return {"pages": [], "pruned": []}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"pages": [], "pruned": []}
    if not isinstance(loaded, dict):
        return {"pages": [], "pruned": []}
    pages = loaded.get("pages")
    pruned = loaded.get("pruned")
    return {
        "pages": pages if isinstance(pages, list) else [],
        "pruned": pruned if isinstance(pruned, list) else [],
    }


def normalise_markdown(
    markdown: str, properties: dict | None = None
) -> tuple[str, dict]:
    """Keep v4 keys only, in schema order. Wiki-links in the body stay text."""
    props, body = _split(markdown)
    if not props and properties:
        props = dict(properties)
        body = markdown
    kept = {key: props[key] for key in V4_KEYS if key in props}
    if kept:
        return render_markdown(kept, body), kept
    return markdown, {}


def extract_edges(markdown: str) -> list[dict]:
    """Edges from isPartOf, isAbout, and contradicts.

    A wiki-link in the body is not an edge. The target strings are Sectio ids.
    """
    props, _body = _split(markdown)
    edges: list[dict] = []
    parent = props.get("isPartOf")
    if isinstance(parent, str) and parent.strip():
        edges.append({"relation": "isPartOf", "target": parent.strip()})
    for relation in _EDGE_LIST_KEYS:
        for target in _string_list(props.get(relation)):
            edges.append({"relation": relation, "target": target})
    return edges


def is_sectio_page(markdown: str) -> bool:
    props, _body = _split(markdown)
    return props.get("type") in CLASSES


def sectio_note_id(markdown: str, fallback: str) -> str:
    """Index id for a Sectio page is its sectio id. Vault notes keep the path."""
    if not is_sectio_page(markdown):
        return fallback
    props, _body = _split(markdown)
    sectio_id = props.get("id")
    if isinstance(sectio_id, str) and sectio_id.strip():
        return sectio_id.strip()
    return fallback


def resolve_scope(entry: dict) -> str:
    """own, learned, reference, decision, or log.

    own is the voice mount. Learned pages and Proposals are never own.
    Reference pages are records, even when their raw scope field says own.
    """
    kind = str(entry.get("kind") or "page")
    if kind == "decision":
        return "decision"
    if kind == "log":
        return "log"
    page_type = str(entry.get("type") or "")
    parent = str(entry.get("parent") or "")
    scope = str(entry.get("scope") or "own")
    if page_type in REFERENCE_TYPES or parent in REFERENCE_HUBS:
        return "reference"
    if page_type == "Proposal" or parent in PROPOSAL_HUBS or scope == "learned":
        return "learned"
    if scope == "own" and kind == "page":
        return "own"
    return "learned"


def pages_for_mount(manifest: dict, mount: str) -> list[dict]:
    """Active pages visible to one read mount.

    own/voice/core does not include learned, Proposal, or reference pages.
    @reasoning adds learned. @lookup adds learned and reference.
    """
    allowed = _mount_scopes(mount)
    visible = []
    for page in manifest.get("pages") or []:
        if not isinstance(page, dict) or page.get("active") is False:
            continue
        if resolve_scope(page) in allowed:
            visible.append(page)
    return visible


def _mount_scopes(mount: str) -> frozenset[str]:
    name = mount.strip().lower()
    if name in _OWN_MOUNTS:
        return frozenset({"own"})
    if name in _LEARNED_MOUNTS:
        return frozenset({"learned"})
    if name in _REASONING_MOUNTS:
        return frozenset({"own", "learned"})
    if name in _REFERENCE_MOUNTS:
        return frozenset({"reference"})
    if name in _LOOKUP_MOUNTS:
        return frozenset({"own", "learned", "reference"})
    if name in {"decision", "log"}:
        return frozenset({name})
    return frozenset({name})


def _enumerate_pages(client: SectioClient, space_id: str) -> list[dict]:
    """Page through query_pages. A repeated page means the server ignored offset."""
    found: list[dict] = []
    seen: set[str] = set()
    offset = 0
    while True:
        result = client.call(
            "query_pages",
            {
                "spaceId": space_id,
                "kinds": ["page", "decision", "log"],
                "scopes": ["own", "learned"],
                "limit": PAGE_LIMIT,
                "offset": offset,
            },
        )
        items = result.structured.get("items") or []
        if not isinstance(items, list) or not items:
            break
        fresh = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            page_id = str(item.get("pageId") or item.get("id") or "")
            if not page_id or page_id in seen:
                continue
            seen.add(page_id)
            found.append(item)
            fresh += 1
        if fresh == 0 or len(items) < PAGE_LIMIT:
            break
        offset += PAGE_LIMIT
    return found


def _entry(
    *,
    page_id: str,
    properties: dict,
    sha: str,
    labels: list,
    kind: str,
) -> dict:
    sectio_id = properties.get("id") if isinstance(properties.get("id"), str) else ""
    parent = properties.get("isPartOf")
    parent_text = parent.strip() if isinstance(parent, str) else ""
    scope = (
        properties.get("scope")
        if properties.get("scope") in {"own", "learned"}
        else "own"
    )
    markdown = render_markdown(properties, "")
    edges = extract_edges(markdown)
    entry = {
        "page_id": page_id,
        "sectio_id": sectio_id,
        "sha": sha,
        "type": properties.get("type"),
        "scope": scope,
        "parent": parent_text or None,
        "edges": edges,
        "labels": labels,
        "kind": kind,
        "active": True,
        "slug_id": sectio_id.split(":", 1)[-1] if sectio_id else page_id,
        "url": None,
    }
    entry["resolved_scope"] = resolve_scope(entry)
    return entry


def _unchanged(mirror: Path, prior: dict | None, listed_sha: str) -> bool:
    if not prior or not listed_sha or prior.get("sha") != listed_sha:
        return False
    rel = prior.get("path")
    if not isinstance(rel, str) or not rel:
        return False
    return (mirror / rel).is_file()


def _inactive_reason(item: dict, properties: dict) -> str | None:
    if item.get("superseded") or properties.get("supersededBy"):
        return "superseded"
    if item.get("ended"):
        return "ended"
    return None


def _prune_record(item: dict, properties: dict, page_id: str, reason: str) -> dict:
    sectio_id = item.get("sectioId") or properties.get("id")
    return {
        "page_id": page_id,
        "sectio_id": sectio_id if isinstance(sectio_id, str) else None,
        "reason": reason,
    }


def _delete_mirrored(
    mirror: Path, prior: dict | None, properties: dict, page_id: str
) -> None:
    paths = []
    if prior and isinstance(prior.get("path"), str):
        paths.append(mirror / prior["path"])
    sectio_id = ""
    if prior and isinstance(prior.get("sectio_id"), str):
        sectio_id = prior["sectio_id"]
    elif isinstance(properties.get("id"), str):
        sectio_id = properties["id"]
    paths.append(mirror / "pages" / _filename(sectio_id, page_id))
    for path in paths:
        if path.is_file():
            path.unlink()


def _filename(sectio_id: str, page_id: str) -> str:
    stem = (sectio_id or page_id).replace(":", "__").replace("/", "_")
    return f"{stem}.md"


def _labels(item: dict, structured: dict) -> list:
    raw = item.get("labels")
    if not isinstance(raw, list):
        raw = structured.get("labels")
    if not isinstance(raw, list):
        return []
    return [str(label) for label in raw if str(label).strip()]


def _item_properties(item: dict) -> dict:
    props = item.get("properties")
    return dict(props) if isinstance(props, dict) else {}


def _split(markdown: str) -> tuple[dict, str]:
    try:
        props, body = parse_frontmatter(markdown)
    except SchemaRejected:
        return {}, markdown
    if not isinstance(props, dict):
        return {}, markdown
    return props, body


def _string_list(value) -> list[str]:
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    if isinstance(value, list):
        return [
            item.strip() for item in value if isinstance(item, str) and item.strip()
        ]
    return []
