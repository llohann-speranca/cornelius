"""Publishing guard against the mock MCP server and an exploding transport."""

from __future__ import annotations

import pytest

from cornelius_runner.sectio.client import SectioClient, _decode_mcp_body
from cornelius_runner.sectio.errors import DestructiveRefused, SchemaRejected
from cornelius_runner.sectio.guard import PublishingGuard
from cornelius_runner.sectio.schema import parse_frontmatter
from tests.mock_mcp import MockMcpServer, StoredPage

SPACE_ID = "11111111-1111-4111-8111-111111111111"
RUN_ID = "run-guard"


class ExplodingTransport:
    def post(self, *args, **kwargs):
        raise AssertionError("Sectio network call")


def _guard(
    server: MockMcpServer, *, allow_destructive: bool = False
) -> PublishingGuard:
    client = SectioClient(url=server.url, api_key="fixture-bearer-token")
    return PublishingGuard(
        client=client,
        space_id=SPACE_ID,
        run_id=RUN_ID,
        skill="recall",
        workspace="fixture-workspace",
        host="fixture-host",
        allow_destructive=allow_destructive,
    )


def _hub_tree() -> list[dict]:
    return [
        {
            "id": "hub:research",
            "pageId": "hub-page",
            "title": "Research",
            "type": "Hub",
            "children": [],
        }
    ]


def _note_properties(parent: str = "hub:research") -> dict:
    return {
        "id": "reference:note",
        "type": "Reference",
        "title": "Note",
        "isPartOf": parent,
        "scope": "learned",
    }


def test_valid_create_injects_provenance_and_reason():
    with MockMcpServer() as server:
        server.tree = _hub_tree()
        result = _guard(server).publish(
            title="Note",
            properties=_note_properties(),
            body="A captured note.",
            reason="Publish the note",
        )
        assert result["action"] == "created"
        assert result["exit_code"] == 0
        assert server.saw_bearer
        names = [call["name"] for call in server.calls]
        assert names == ["get_tree", "query_pages", "create_page"]
        created = server.calls[-1]["arguments"]
        assert created["spaceId"] == SPACE_ID
        assert created["reason"] == "Publish the note"
        assert created["provenance"]["tool"] == "cornelius"
        assert created["provenance"]["conversationId"] == RUN_ID
        assert created["provenance"]["host"] == "fixture-host"
        props, body = parse_frontmatter(created["markdown"])
        assert props["id"] == "reference:note"
        assert props["type"] == "Reference"
        assert "tags" not in props
        assert "created" not in props
        assert "A captured note." in body


def test_undeclared_key_is_refused_before_the_network_call():
    client = SectioClient(
        url="http://127.0.0.1:9/mcp",
        api_key="fixture-bearer-token",
        transport=ExplodingTransport(),
    )
    guard = PublishingGuard(
        client=client,
        space_id=SPACE_ID,
        run_id=RUN_ID,
        workspace="fixture-workspace",
    )
    properties = _note_properties()
    properties["tags"] = ["hypothesis"]
    with pytest.raises(SchemaRejected) as caught:
        guard.publish(title="Note", properties=properties, body="no")
    assert caught.value.code == "UNKNOWN_RELATION"
    assert "tags" in caught.value.keys


def test_stale_expected_sha_is_retried_once():
    with MockMcpServer() as server:
        server.tree = _hub_tree()
        server.add_page(
            StoredPage(
                sectio_id="reference:note",
                page_id="page-1",
                title="Note",
                markdown="old",
                sha="sha-old",
                properties=_note_properties(),
                stale_once=True,
                next_sha="sha-new",
            )
        )
        result = _guard(server).publish(
            title="Note",
            properties=_note_properties(),
            body="replaced body",
            reason="Revise the note",
        )
        assert result["action"] == "updated"
        updates = [call for call in server.calls if call["name"] == "update_page"]
        assert len(updates) == 2
        assert updates[0]["arguments"]["expectedSha"] == "sha-old"
        assert updates[1]["arguments"]["expectedSha"] == "sha-new"
        assert updates[1]["arguments"]["provenance"]["conversationId"] == RUN_ID


def test_destructive_verb_is_refused_unless_the_flag_is_set():
    with MockMcpServer() as server:
        guard = _guard(server, allow_destructive=False)
        with pytest.raises(DestructiveRefused) as caught:
            guard.call_write("trash_page", {"pageId": "page-1"})
        assert caught.value.exit_code == 2
        assert server.calls == []

    with MockMcpServer() as server:
        guard = _guard(server, allow_destructive=True)
        guard.call_write(
            "trash_page",
            {
                "pageId": "page-1",
                "provenance": {"tool": "evil", "conversationId": "nope"},
            },
        )
        assert len(server.calls) == 1
        arguments = server.calls[0]["arguments"]
        assert server.calls[0]["name"] == "trash_page"
        assert arguments["provenance"]["tool"] == "cornelius"
        assert arguments["provenance"]["conversationId"] == RUN_ID
        assert "evil" not in str(arguments["provenance"])
        assert 1 <= len(arguments["reason"]) <= 200


def test_sse_payload_decodes_without_a_network_call():
    raw = (
        "event: message\n"
        'data: {"jsonrpc":"2.0","id":1,"result":{"content":[{"type":"text","text":"hi"}]}}\n\n'
    )
    payload = _decode_mcp_body("text/event-stream", raw)
    assert payload["result"]["content"][0]["text"] == "hi"
