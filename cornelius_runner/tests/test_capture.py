"""insight-capture-format against a scripted model and the mock MCP."""

from __future__ import annotations

import json

from cornelius_runner.runtime.capture import run_insight_capture
from cornelius_runner.sectio.client import SectioClient
from cornelius_runner.sectio.guard import PublishingGuard
from cornelius_runner.sectio.mirror import load_manifest
from cornelius_runner.sectio.schema import parse_frontmatter, validate_properties
from tests.fakes import ScriptedTransport, chat_text, chat_tool, make_client
from tests.mock_mcp import MockMcpServer
from tests.test_guard import SPACE_ID, _hub_tree

RUN_ID = "run-capture"


def test_insight_capture_publishes_one_page_and_syncs(tmp_path):
    note_path = tmp_path / "attention-is-a-budget.md"
    note_path.write_text(
        "---\n"
        "created: 2026-12-13\n"
        "tags: [insight]\n"
        "---\n"
        "\n"
        "# Attention is a budget\n"
        "\n"
        "I think attention works because it is spent, not stored.\n"
        "\n"
        "[[Should Not Link]]\n",
        encoding="utf-8",
    )
    properties = {
        "id": "reference:attention-is-a-budget",
        "type": "Reference",
        "title": "Attention is a budget",
        "scope": "own",
        "isPartOf": "hub:research",
        "isAbout": ["reference:attention"],
    }
    transport = ScriptedTransport(
        [
            chat_tool(
                "publish_page",
                {
                    "title": "Attention is a budget",
                    "body": (
                        "I think attention works because it is spent, not stored.\n\n"
                        "[[Should Not Link]]"
                    ),
                    "reason": "Capture the attention budget insight",
                    "properties": properties,
                },
            ),
            chat_text("Published one page."),
        ]
    )
    state_dir = tmp_path / "state"
    with MockMcpServer() as server:
        server.tree = _hub_tree()
        guard = PublishingGuard(
            client=SectioClient(url=server.url, api_key="fixture-bearer-token"),
            space_id=SPACE_ID,
            run_id=RUN_ID,
            skill="insight-capture-format",
            workspace="fixture-workspace",
            host="fixture-host",
        )
        receipt = run_insight_capture(
            note_path=note_path,
            client=make_client(tmp_path, transport),
            guard=guard,
            state_dir=state_dir,
            max_turns=4,
            timeout_seconds=30,
            max_subagent_depth=2,
            run_id=RUN_ID,
        )
        creates = [call for call in server.calls if call["name"] == "create_page"]
        assert len(creates) == 1
        sent = creates[0]["arguments"]
        assert sent["provenance"]["tool"] == "cornelius"
        assert sent["provenance"]["conversationId"] == RUN_ID
        assert sent["provenance"]["host"] == "fixture-host"
        assert "fixture-bearer-token" not in json.dumps(sent["provenance"])
        assert len(sent["reason"]) <= 200

    encoded = json.dumps(receipt)
    loaded = json.loads(encoded)
    assert loaded["skill"] == "insight-capture-format"
    assert loaded["status"] == "ok"
    assert loaded["exit_code"] == 0
    assert len(loaded["published"]) == 1
    published = loaded["published"][0]
    assert published["action"] == "created"
    assert published["id"] == "reference:attention-is-a-budget"
    assert published["provenance"]["tool"] == "cornelius"
    assert published["provenance"]["conversationId"] == RUN_ID
    props, body = parse_frontmatter(published["markdown"])
    validate_properties(props)
    assert props["type"] == "Reference"
    assert props["scope"] == "own"
    assert props["isPartOf"] == "hub:research"
    assert "created" not in props
    assert "tags" not in props
    assert "spent, not stored" in body
    assert "fixture-openrouter-key" not in encoded
    assert "fixture-bearer-token" not in encoded

    manifest = load_manifest(state_dir / "mirror" / "mirror_manifest.json")
    assert len(manifest["pages"]) == 1
    mirrored = manifest["pages"][0]
    assert mirrored["sectio_id"] == "reference:attention-is-a-budget"
    assert mirrored["parent"] == "hub:research"
    assert mirrored["resolved_scope"] == "own"
    targets = {edge["target"] for edge in mirrored["edges"]}
    assert "hub:research" in targets
    assert "reference:attention" in targets
    assert "Should Not Link" not in targets
    assert receipt["mirror"]["active"] == 1
