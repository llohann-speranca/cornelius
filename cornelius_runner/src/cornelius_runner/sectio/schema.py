"""Leonardo schema v4 closed lists used by the publishing guard.

Copied from sectio-wiki `apps/server/src/leonardo/ontology/schema.yaml`
(version 4, generated 2026-12-01). A key or class outside this list is
refused locally so the network never sees an UNKNOWN_RELATION payload.
"""

from __future__ import annotations

import re

import yaml

from cornelius_runner.sectio.errors import SchemaRejected

# Closed classes. `owner_required` matches schema.yaml. Only Hub may be a root.
CLASSES: dict[str, dict] = {
    "Event": {"id_prefix": "event", "owner_required": False, "root": False},
    "Decision": {"id_prefix": "decision", "owner_required": True, "root": False},
    "Person": {"id_prefix": "person", "owner_required": False, "root": False},
    "Team": {"id_prefix": "team", "owner_required": False, "root": False},
    "Task": {"id_prefix": "task", "owner_required": True, "root": False},
    "Project": {"id_prefix": "project", "owner_required": True, "root": False},
    "Programme": {"id_prefix": "programme", "owner_required": True, "root": False},
    "Service": {"id_prefix": "service", "owner_required": True, "root": False},
    "Hub": {"id_prefix": "hub", "owner_required": True, "root": True},
    "Proposal": {"id_prefix": "proposal", "owner_required": False, "root": False},
    "Reference": {"id_prefix": "reference", "owner_required": False, "root": False},
}

# Sprint-1 frontmatter keys. Order is the order we emit.
V4_KEYS: tuple[str, ...] = (
    "id",
    "type",
    "title",
    "altLabel",
    "isPartOf",
    "isAbout",
    "scope",
    "owner",
    "email",
    "actualStartDate",
    "actualEndDate",
    "decidedOn",
    "supersedes",
    "supersededBy",
    "externalRefs",
    "contradicts",
    "between",
    "detectedBy",
    "resolvedOn",
    "resolvedBy",
)

# The plan's hand-edit ban, plus `supersedes`, which the running server also
# refuses in supersede-rules.ts (SERVER_OWNED = supersededBy, supersedes).
SERVER_OWNED_KEYS = frozenset(
    {
        "supersededBy",
        "supersedes",
        "between",
        "detectedBy",
        "resolvedOn",
        "resolvedBy",
    }
)

SCOPE_VALUES = frozenset({"own", "learned"})

READ_TOOLS = frozenset(
    {
        "list_spaces",
        "get_tree",
        "list_pages",
        "search_pages",
        "query_pages",
        "get_page",
        "get_properties",
        "get_backlinks",
        "get_breadcrumbs",
        "get_owner",
        "get_history",
        "list_amendments",
        "list_conflicts",
        "list_property_definitions",
    }
)

# Disabled unless allow_destructive is set. Root Hub create is handled beside this set.
DESTRUCTIVE_TOOLS = frozenset(
    {
        "trash_page",
        "restore_page",
        "move_page_to_space",
        "delete_comment",
        "restrict_page",
        "resolve_conflict",
        "supersede_page",
    }
)

GUARDED_WRITE_TOOLS = frozenset(
    {
        "create_page",
        "update_page",
        "set_properties",
        "add_label",
        "open_conflict",
        *DESTRUCTIVE_TOOLS,
    }
)

_STEM = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATE_KEYS = frozenset({"actualStartDate", "actualEndDate", "decidedOn"})


def validate_properties(properties: dict) -> None:
    """Refuse undeclared keys, unknown classes, and server-owned edits.

    Raises SchemaRejected. Callers must do this before any HTTP request.
    """
    if not isinstance(properties, dict):
        raise SchemaRejected("INVALID_PROPERTIES", "Page properties must be an object")

    unknown = [key for key in properties if key not in V4_KEYS]
    if unknown:
        listed = ", ".join(sorted(unknown))
        raise SchemaRejected(
            "UNKNOWN_RELATION",
            f"Undeclared key {listed} is not in the v4 relation list",
            keys=unknown,
        )

    owned = [key for key in properties if key in SERVER_OWNED_KEYS]
    if owned:
        listed = ", ".join(sorted(owned))
        raise SchemaRejected(
            "SERVER_OWNED_KEY",
            f"Server-owned key {listed} cannot be hand-edited",
            keys=owned,
        )

    klass = properties.get("type")
    if klass not in CLASSES:
        raise SchemaRejected(
            "UNKNOWN_TYPE",
            f"Class {klass!r} is not in the v4 class list",
        )

    spec = CLASSES[klass]
    sectio_id = properties.get("id")
    if not isinstance(sectio_id, str) or sectio_id.count(":") != 1:
        raise SchemaRejected("INVALID_ID", "id must look like prefix:stem")
    prefix, stem = sectio_id.split(":", 1)
    if prefix != spec["id_prefix"]:
        raise SchemaRejected(
            "INVALID_ID",
            f"id prefix {prefix} does not match class {klass} ({spec['id_prefix']})",
        )
    if not _STEM.fullmatch(stem):
        raise SchemaRejected("INVALID_ID", "id stem must be a lowercase slug")

    title = properties.get("title")
    if not isinstance(title, str) or not title.strip():
        raise SchemaRejected("INVALID_TITLE", "title is required")

    scope = properties.get("scope")
    if scope is not None and scope not in SCOPE_VALUES:
        raise SchemaRejected("INVALID_SCOPE", "scope must be own or learned")

    for key in _DATE_KEYS:
        value = properties.get(key)
        if value is not None and (
            not isinstance(value, str) or not _DATE.fullmatch(value)
        ):
            raise SchemaRejected("INVALID_DATE", f"{key} must be YYYY-MM-DD")

    parent = properties.get("isPartOf")
    if parent is not None and not isinstance(parent, str):
        raise SchemaRejected("INVALID_PARENT", "isPartOf must be a sectio id string")

    if spec["owner_required"]:
        owner = properties.get("owner")
        if not isinstance(owner, str) or not owner.strip():
            raise SchemaRejected("OWNER_REQUIRED", f"{klass} requires owner")

    if klass == "Person":
        email = properties.get("email")
        if not isinstance(email, str) or "@" not in email:
            raise SchemaRejected("PERSON_EMAIL_REQUIRED", "Person requires email")


def render_markdown(properties: dict, body: str) -> str:
    """Emit canonical frontmatter using only keys that survived validation."""
    ordered = {key: properties[key] for key in V4_KEYS if key in properties}
    dumped = yaml.safe_dump(ordered, sort_keys=False, allow_unicode=True).strip()
    text = body.strip()
    if text:
        return f"---\n{dumped}\n---\n\n{text}\n"
    return f"---\n{dumped}\n---\n"


def parse_frontmatter(markdown: str) -> tuple[dict, str]:
    """Split a markdown page into frontmatter mapping and body."""
    text = markdown.lstrip("\ufeff")
    if not text.startswith("---"):
        return {}, markdown
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, markdown
    end = None
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            end = index
            break
    if end is None:
        return {}, markdown
    loaded = yaml.safe_load("\n".join(lines[1:end])) or {}
    if not isinstance(loaded, dict):
        raise SchemaRejected("INVALID_FRONTMATTER", "Frontmatter must be a mapping")
    body = "\n".join(lines[end + 1 :]).lstrip("\n")
    return loaded, body


def walk_tree(nodes: list) -> list[dict]:
    """Flatten a get_tree node list. Missing children are an empty list."""
    found: list[dict] = []
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        found.append(node)
        found.extend(walk_tree(node.get("children") or []))
    return found
