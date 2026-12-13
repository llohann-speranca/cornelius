"""Scripted OpenRouter transport. It does not open a socket."""

from __future__ import annotations

import json

from cornelius_runner.llm.budget import Budget
from cornelius_runner.llm.config import load_model_config
from cornelius_runner.llm.openrouter import OpenRouterClient


class ScriptedTransport:
    def __init__(self, scripts: list) -> None:
        self.scripts = list(scripts)
        self.calls: list[dict] = []

    def post_json(self, url: str, headers: dict, payload: dict) -> dict:
        self.calls.append(
            {"url": url, "payload": payload, "has_bearer": _bearer(headers)}
        )
        if not self.scripts:
            raise AssertionError(
                "OpenRouter transport was called with no scripted response left"
            )
        item = self.scripts.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def chat_text(text: str, cost: float = 0.001) -> dict:
    return {
        "model": "fixture/model",
        "choices": [
            {
                "message": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 3,
            "completion_tokens": 2,
            "total_tokens": 5,
            "cost": cost,
        },
    }


def chat_tool(
    name: str, arguments: dict, *, cost: float = 0.001, call_id: str = "call-1"
) -> dict:
    return {
        "model": "fixture/model",
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": json.dumps(arguments),
                            },
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ],
        "usage": {
            "prompt_tokens": 4,
            "completion_tokens": 3,
            "total_tokens": 7,
            "cost": cost,
        },
    }


def make_client(
    tmp_path, transport: ScriptedTransport, ceiling: float = 2.0
) -> OpenRouterClient:
    return OpenRouterClient(
        api_key="fixture-openrouter-key",
        config=load_model_config(environ={}),
        budget=Budget(ceiling),
        usage_log=tmp_path / "usage.jsonl",
        run_id="run-test",
        transport=transport,
        base_url="http://mock.invalid/v1",
    )


def _bearer(headers: dict) -> bool:
    auth = headers.get("Authorization", "")
    return auth.startswith("Bearer ") and len(auth) > len("Bearer ")
