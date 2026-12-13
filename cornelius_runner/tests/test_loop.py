"""Tool loop: depth, budget, hub deferral, and the verbatim system prompt."""

from __future__ import annotations

import json

from cornelius_runner.llm.config import ROLES, load_model_config
from cornelius_runner.paths import repo_root
from cornelius_runner.runtime.loop import AgentLoop
from cornelius_runner.runtime.prompts import load_run_prompt
from cornelius_runner.sectio.client import SectioClient
from cornelius_runner.sectio.guard import PublishingGuard
from tests.fakes import ScriptedTransport, chat_text, chat_tool, make_client
from tests.mock_mcp import MockMcpServer
from tests.test_guard import SPACE_ID, _hub_tree

PARENT_SECRET = "PARENT-SECRET-9f3c"


def _loop(
    client,
    *,
    guard=None,
    max_turns=4,
    timeout=30.0,
    depth=2,
    clock=None,
    allow_deferred=False,
):
    return AgentLoop(
        client=client,
        guard=guard,
        max_turns=max_turns,
        timeout_seconds=timeout,
        max_subagent_depth=depth,
        allow_deferred=allow_deferred,
        clock=clock,
    )


def test_registry_has_no_interactive_question_tool(tmp_path):
    loop = _loop(make_client(tmp_path, ScriptedTransport([])))
    names = loop.registry.names()
    assert "AskUserQuestion" not in names
    assert "spawn_subagent" in names
    assert "invoke_skill" in names


def test_subagent_depth_violation_is_refused_without_a_model_call(tmp_path):
    transport = ScriptedTransport([])
    loop = _loop(make_client(tmp_path, transport), depth=1)
    subagent = loop.spawn_subagent(agent_name="insight-extractor", prompt="go", depth=1)
    skill = loop.invoke_skill(skill_name="recall", args="go", depth=1)
    assert subagent["refused"] is True
    assert "depth" in subagent["reason"]
    assert skill["refused"] is True
    assert transport.calls == []


def test_subagent_history_is_isolated_from_the_parent(tmp_path):
    transport = ScriptedTransport(
        [
            chat_tool(
                "spawn_subagent",
                {"agent_name": "insight-extractor", "prompt": "extract the paragraph"},
                call_id="parent-call",
            ),
            chat_text("child-answer"),
            chat_text("parent-final"),
        ]
    )
    loop = _loop(make_client(tmp_path, transport))
    receipt = loop.run(
        skill="recall",
        system_prompt="PARENT-SYSTEM",
        user_text=PARENT_SECRET,
        run_id="run-test",
    )
    assert receipt["status"] == "ok"
    assert receipt["text"] == "parent-final"
    child_messages = transport.calls[1]["payload"]["messages"]
    blob = str(child_messages)
    assert PARENT_SECRET not in blob
    assert "PARENT-SYSTEM" not in blob
    assert child_messages[-1]["content"] == "extract the paragraph"
    assert len(child_messages) == 2
    assert PARENT_SECRET in str(transport.calls[0]["payload"]["messages"])


def test_budget_ceiling_stops_the_run(tmp_path):
    transport = ScriptedTransport(
        [
            chat_tool(
                "spawn_subagent",
                {"agent_name": "insight-extractor", "prompt": "again"},
                cost=0.5,
            ),
            chat_text("should not run", cost=0.5),
        ]
    )
    loop = _loop(make_client(tmp_path, transport, ceiling=0.1))
    receipt = loop.run(
        skill="recall",
        system_prompt="sys",
        user_text="hi",
        run_id="run-test",
    )
    assert receipt["status"] == "budget_exceeded"
    assert receipt["exit_code"] == 1
    assert len(transport.calls) == 1
    assert receipt["usage"]["cost_usd"] == 0.5
    log = (tmp_path / "usage.jsonl").read_text(encoding="utf-8")
    assert "fixture-openrouter-key" not in log
    row = json.loads(log.splitlines()[0])
    assert row["model"] == "fixture/model"
    assert row["prompt_tokens"] == 4
    assert row["cost_usd"] == 0.5


def test_unknown_hub_defers_with_exit_2(tmp_path):
    with MockMcpServer() as server:
        server.tree = _hub_tree()
        transport = ScriptedTransport(
            [
                chat_tool(
                    "publish_page",
                    {
                        "title": "Note",
                        "body": "hello",
                        "properties": {
                            "id": "reference:note",
                            "type": "Reference",
                            "title": "Note",
                            "isPartOf": "hub:missing",
                        },
                    },
                )
            ]
        )
        client = make_client(tmp_path, transport)
        guard = PublishingGuard(
            client=SectioClient(url=server.url, api_key="fixture-bearer-token"),
            space_id=SPACE_ID,
            run_id="run-test",
            skill="recall",
            workspace="fixture-workspace",
            host="fixture-host",
        )
        receipt = _loop(client, guard=guard).run(
            skill="recall",
            system_prompt="sys",
            user_text="file this",
            run_id="run-test",
        )
        assert receipt["exit_code"] == 2
        assert receipt["status"] == "deferred"
        assert receipt["deferred"][0]["code"] == "UNRESOLVED_HUB"
        assert "hub:research" in receipt["deferred"][0]["nearest_hubs"]
        assert all(call["name"] != "create_page" for call in server.calls)
        assert any(call["name"] == "get_tree" for call in server.calls)


def test_wall_clock_cap_stops_before_a_model_call(tmp_path):
    transport = ScriptedTransport([chat_text("late")])
    loop = _loop(make_client(tmp_path, transport), timeout=0, clock=lambda: 0)
    receipt = loop.run(
        skill="recall", system_prompt="sys", user_text="hi", run_id="run-test"
    )
    assert receipt["status"] == "timeout"
    assert receipt["exit_code"] == 1
    assert transport.calls == []


def test_max_turns_stops_a_second_model_call(tmp_path):
    transport = ScriptedTransport(
        [
            chat_tool("publish_page", {"title": "T", "properties": {}}),
            chat_text("should not run"),
        ]
    )
    loop = _loop(make_client(tmp_path, transport), max_turns=1)
    receipt = loop.run(
        skill="recall", system_prompt="sys", user_text="hi", run_id="run-test"
    )
    assert receipt["status"] == "max_turns"
    assert len(transport.calls) == 1


def test_system_prompt_starts_with_prompt_md():
    prompt = load_run_prompt("recall", "what is trust")
    adapted = (repo_root() / "PROMPT.md").read_text(encoding="utf-8")
    claude = (repo_root() / "CLAUDE.md").read_text(encoding="utf-8")
    assert prompt.startswith(adapted)
    assert "what is trust" in prompt
    assert "Obsidian" in claude
    assert "open /path/to/folder" in claude
    assert "open /path/to/folder" not in adapted
    assert "plugin marketplace" not in adapted.lower()
    assert "isPartOf" in adapted


def test_models_yaml_defines_every_role_and_a_fallback():
    config = load_model_config(environ={})
    assert set(config.roles) == set(ROLES)
    for role in config.roles.values():
        assert role.model
        assert role.fallback
