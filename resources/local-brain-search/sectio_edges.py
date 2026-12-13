"""Explicit edges for a Sectio page.

Wiki-links are not edges once the note is a Sectio page. The indexer calls
this instead of extract_wikilinks for those notes. Vault notes return None
so the existing wiki-link graph stays in place.
"""

from __future__ import annotations


def choose_explicit_edges(content: str) -> list[dict] | None:
    """Frontmatter edges, or None when this note is not a Sectio page."""
    try:
        from cornelius_runner.sectio.mirror import extract_edges, is_sectio_page
    except ImportError:
        return None
    if not is_sectio_page(content):
        return None
    return extract_edges(content)


def note_id_for(content: str, fallback: str) -> str:
    """Sectio id when the page has one, otherwise the vault-relative path."""
    try:
        from cornelius_runner.sectio.mirror import sectio_note_id
    except ImportError:
        return fallback
    return sectio_note_id(content, fallback)
