"""OpenRouter client with a scripted transport. No live provider call."""

from __future__ import annotations

import json

from cornelius_runner.llm.config import load_model_config
from cornelius_runner.llm.openrouter import ProviderError
from tests.fakes import ScriptedTransport, chat_text, make_client


def test_failed_primary_retries_the_role_fallback_and_logs_usage(tmp_path):
    config = load_model_config(environ={})
    primary = config.roles["orchestrator"].model
    fallback = config.roles["orchestrator"].fallback
    transport = ScriptedTransport(
        [
            {"error": {"message": "overloaded"}},
            chat_text("ok", cost=0.01),
        ]
    )
    client = make_client(tmp_path, transport)
    result = client.complete(
        role="orchestrator",
        messages=[{"role": "user", "content": "hi"}],
    )
    assert result.content == "ok"
    assert transport.calls[0]["payload"]["model"] == primary
    assert transport.calls[1]["payload"]["model"] == fallback
    assert transport.calls[0]["url"] == "http://mock.invalid/v1/chat/completions"
    assert transport.calls[0]["has_bearer"]
    assert "openrouter.ai" not in transport.calls[0]["url"]
    rows = [
        json.loads(line)
        for line in (tmp_path / "usage.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert rows[0]["model"] == primary
    assert rows[0]["error"] == "overloaded"
    assert rows[0]["fallback"] is False
    assert rows[1]["model"] == "fixture/model"
    assert rows[1]["fallback"] is True
    assert rows[1]["prompt_tokens"] == 3
    assert rows[1]["cost_usd"] == 0.01
    log = (tmp_path / "usage.jsonl").read_text(encoding="utf-8")
    assert "fixture-openrouter-key" not in log


def test_env_can_override_a_role_model():
    config = load_model_config(environ={"CORNELIUS_MODEL_FAST": "fixture/fast-model"})
    assert config.roles["fast"].model == "fixture/fast-model"
    assert config.roles["fast"].fallback


def test_provider_error_does_not_include_a_second_fallback_after_the_retry(tmp_path):
    transport = ScriptedTransport(
        [
            ProviderError("HTTP 503"),
            ProviderError("HTTP 503"),
            chat_text("too far"),
        ]
    )
    client = make_client(tmp_path, transport)
    try:
        client.complete(role="fast", messages=[{"role": "user", "content": "hi"}])
    except ProviderError as exc:
        assert "HTTP 503" in str(exc)
    else:
        raise AssertionError("fallback failure should surface")
    assert len(transport.calls) == 2
