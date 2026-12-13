"""Mirror sync, manifest scopes, and frontmatter edges. Mock MCP only."""

from __future__ import annotations

import json
import sys

from cornelius_runner.paths import repo_root
from cornelius_runner.sectio.client import SectioClient
from cornelius_runner.sectio.mirror import (
    extract_edges,
    load_manifest,
    pages_for_mount,
    sync_mirror,
)
from cornelius_runner.sectio.schema import render_markdown
from tests.mock_mcp import MockMcpServer, StoredPage
from tests.test_guard import SPACE_ID

SEARCH_DIR = repo_root() / "resources" / "local-brain-search"


def _client(server: MockMcpServer) -> SectioClient:
    return SectioClient(url=server.url, api_key="fixture-bearer-token")


def _page(
    page_id: str,
    sectio_id: str,
    sha: str,
    *,
    scope: str = "own",
    page_type: str = "Reference",
    parent: str = "hub:research",
    body: str = "Body text.\n\n[[Should Not Link]]",
    labels: list | None = None,
    superseded: bool = False,
    ended: bool = False,
    kind: str = "page",
) -> StoredPage:
    properties = {
        "id": sectio_id,
        "type": page_type,
        "title": "Note",
        "isPartOf": parent,
        "scope": scope,
        "isAbout": ["reference:other"],
        "contradicts": ["reference:rival"],
    }
    if page_type == "Person":
        properties["email"] = "ada@example.com"
    return StoredPage(
        sectio_id=sectio_id,
        page_id=page_id,
        title="Note",
        markdown=render_markdown(properties, body),
        sha=sha,
        properties=properties,
        labels=labels or ["insight"],
        superseded=superseded,
        ended=ended,
        kind=kind,
    )


def _get_pages(server: MockMcpServer) -> list[str]:
    return [
        call["arguments"]["pageId"]
        for call in server.calls
        if call["name"] == "get_page"
    ]


def test_incremental_sync_skips_unchanged_shas(tmp_path):
    with MockMcpServer() as server:
        server.add_page(_page("page-a", "reference:alpha", "sha-a"))
        server.add_page(_page("page-b", "reference:beta", "sha-b"))
        client = _client(server)
        first = sync_mirror(client, space_id=SPACE_ID, state_dir=tmp_path)
        assert _get_pages(server) == ["page-a", "page-b"]
        assert first["fetched"] == ["page-a", "page-b"]
        assert first["skipped"] == []
        server.calls.clear()
        second = sync_mirror(client, space_id=SPACE_ID, state_dir=tmp_path)
        assert _get_pages(server) == []
        assert set(second["skipped"]) == {"page-a", "page-b"}
        changed = server.pages["page-b"]
        changed.sha = "sha-b2"
        changed.markdown = changed.markdown.replace("Body text.", "Revised text.")
        server.calls.clear()
        third = sync_mirror(client, space_id=SPACE_ID, state_dir=tmp_path)
        assert _get_pages(server) == ["page-b"]
        assert third["fetched"] == ["page-b"]
        assert third["skipped"] == ["page-a"]
        manifest = load_manifest(tmp_path / "mirror" / "mirror_manifest.json")
        by_id = {page["page_id"]: page for page in manifest["pages"]}
        assert by_id["page-b"]["sha"] == "sha-b2"
        assert "Revised text." in (
            tmp_path / "mirror" / by_id["page-b"]["path"]
        ).read_text(encoding="utf-8")


def test_superseded_page_leaves_the_active_mirror(tmp_path):
    with MockMcpServer() as server:
        server.add_page(_page("page-live", "reference:live", "sha-live"))
        server.add_page(_page("page-old", "reference:old", "sha-old"))
        client = _client(server)
        sync_mirror(client, space_id=SPACE_ID, state_dir=tmp_path)
        old_file = tmp_path / "mirror" / "pages" / "reference__old.md"
        assert old_file.is_file()
        server.pages["page-old"].superseded = True
        server.calls.clear()
        report = sync_mirror(client, space_id=SPACE_ID, state_dir=tmp_path)
        assert not old_file.is_file()
        assert _get_pages(server) == []
        manifest = load_manifest(tmp_path / "mirror" / "mirror_manifest.json")
        active_ids = {page["sectio_id"] for page in manifest["pages"]}
        assert "reference:old" not in active_ids
        assert "reference:live" in active_ids
        assert report["pruned"] == [
            {
                "page_id": "page-old",
                "sectio_id": "reference:old",
                "reason": "superseded",
            }
        ]
        del server.pages["page-live"]
        report = sync_mirror(client, space_id=SPACE_ID, state_dir=tmp_path)
        manifest = load_manifest(tmp_path / "mirror" / "mirror_manifest.json")
        assert manifest["pages"] == []
        assert any(item["reason"] == "gone" for item in report["pruned"])
        assert not (tmp_path / "mirror" / "pages" / "reference__live.md").is_file()


def test_own_scope_does_not_include_learned_pages(tmp_path, monkeypatch):
    with MockMcpServer() as server:
        server.add_page(_page("page-own", "reference:mine", "sha-own", scope="own"))
        server.add_page(
            _page("page-learned", "reference:paper", "sha-learned", scope="learned")
        )
        server.add_page(
            _page(
                "page-proposal",
                "proposal:guess",
                "sha-proposal",
                scope="own",
                page_type="Proposal",
                parent="hub:proposals",
            )
        )
        server.add_page(
            _page(
                "page-person",
                "person:ada",
                "sha-person",
                scope="own",
                page_type="Person",
                parent="hub:people",
            )
        )
        server.add_page(
            _page(
                "page-path",
                "02-Permanent/Secret.md",
                "sha-path",
                scope="learned",
            )
        )
        sync_mirror(_client(server), space_id=SPACE_ID, state_dir=tmp_path)
    manifest = load_manifest(tmp_path / "mirror" / "mirror_manifest.json")
    own_ids = {page["sectio_id"] for page in pages_for_mount(manifest, "own")}
    assert own_ids == {"reference:mine"}
    assert "reference:paper" not in own_ids
    assert "proposal:guess" not in own_ids
    assert "person:ada" not in own_ids
    learned_ids = {page["sectio_id"] for page in pages_for_mount(manifest, "learned")}
    assert "reference:paper" in learned_ids
    assert "proposal:guess" in learned_ids
    assert "reference:mine" not in learned_ids
    reasoning = {page["sectio_id"] for page in pages_for_mount(manifest, "@reasoning")}
    assert "reference:mine" in reasoning
    assert "reference:paper" in reasoning
    assert "person:ada" not in reasoning
    lookup = {page["sectio_id"] for page in pages_for_mount(manifest, "@lookup")}
    assert "person:ada" in lookup

    monkeypatch.setenv("CORNELIUS_STATE_DIR", str(tmp_path))
    sys.path.insert(0, str(SEARCH_DIR))
    import memory_config

    assert memory_config.scope_of("02-Permanent/Foo.md") == "02-Permanent"
    assert memory_config.scope_of("02-Permanent/Secret.md") == "learned"
    assert memory_config.scope_of("reference:paper") == "learned"
    assert memory_config.scope_of("reference:mine") == "own"
    mounted = {page["sectio_id"] for page in memory_config.pages_for_read_mount("own")}
    assert "reference:paper" not in mounted
    assert "proposal:guess" not in mounted
    assert mounted == {"reference:mine"}


def test_edges_come_from_frontmatter_not_wikilinks():
    markdown = render_markdown(
        {
            "id": "reference:note",
            "type": "Reference",
            "title": "Note",
            "isPartOf": "hub:research",
            "isAbout": ["reference:other"],
            "contradicts": ["reference:rival"],
            "scope": "own",
        },
        "See [[Should Not Link]] and [[reference:other]].",
    )
    edges = extract_edges(markdown)
    targets = [edge["target"] for edge in edges]
    assert targets == ["hub:research", "reference:other", "reference:rival"]
    assert "Should Not Link" not in targets
    sys.path.insert(0, str(SEARCH_DIR))
    from sectio_edges import choose_explicit_edges

    chosen = choose_explicit_edges(markdown)
    assert [edge["target"] for edge in chosen] == targets
    assert choose_explicit_edges("# A vault note\n\n[[Real Link]]") is None


def test_sync_command_prints_a_manifest_without_the_token(
    tmp_path, monkeypatch, capsys
):
    from cornelius_runner.cli import execute

    with MockMcpServer() as server:
        server.add_page(_page("page-a", "reference:alpha", "sha-a", labels=["pattern"]))
        monkeypatch.setenv("SECTIO_MCP_URL", server.url)
        monkeypatch.setenv("SECTIO_API_KEY", "fixture-bearer-token")
        monkeypatch.setenv("SECTIO_SPACE_ID", SPACE_ID)
        monkeypatch.setenv("CORNELIUS_STATE_DIR", str(tmp_path))
        code = execute(["sync"])
        output = capsys.readouterr().out
        assert code == 0
        assert "fixture-bearer-token" not in output
        report = json.loads(output)
        assert report["fetched"] == ["page-a"]
        manifest = load_manifest(tmp_path / "mirror" / "mirror_manifest.json")
        page = manifest["pages"][0]
        assert page["page_id"] == "page-a"
        assert page["sectio_id"] == "reference:alpha"
        assert page["sha"] == "sha-a"
        assert page["type"] == "Reference"
        assert page["scope"] == "own"
        assert page["parent"] == "hub:research"
        assert page["labels"] == ["pattern"]
        assert {edge["relation"] for edge in page["edges"]} == {
            "isPartOf",
            "isAbout",
            "contradicts",
        }
        written = (tmp_path / "mirror" / page["path"]).read_text(encoding="utf-8")
        assert "tags:" not in written
        assert "[[Should Not Link]]" in written
