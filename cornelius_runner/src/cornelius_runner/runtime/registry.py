"""Small headless tool registry.

AskUserQuestion is intentionally absent. Local file, bash, web, and FAISS
tools are not registered in this round.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from cornelius_runner.sectio.errors import SchemaRejected

if TYPE_CHECKING:
    from cornelius_runner.runtime.loop import AgentLoop
    from cornelius_runner.sectio.guard import PublishingGuard


_SPECS: tuple[dict, ...] = (
    {
        "name": "spawn_subagent",
        "description": "Run one .claude agent in a fresh message history. Isolated from the caller.",
        "parameters": {
            "type": "object",
            "properties": {
                "agent_name": {"type": "string"},
                "prompt": {"type": "string"},
            },
            "required": ["agent_name", "prompt"],
            "additionalProperties": False,
        },
    },
    {
        "name": "invoke_skill",
        "description": "Run another SKILL.md in a fresh message history, sharing the run budget.",
        "parameters": {
            "type": "object",
            "properties": {
                "skill_name": {"type": "string"},
                "args": {"type": "string"},
            },
            "required": ["skill_name", "args"],
            "additionalProperties": False,
        },
    },
    {
        "name": "publish_page",
        "description": "Upsert one Sectio page through the publishing guard.",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "body": {"type": "string"},
                "properties": {"type": "object"},
                "reason": {"type": "string"},
            },
            "required": ["title", "properties"],
            "additionalProperties": False,
        },
    },
    {
        "name": "sectio_read",
        "description": "Call one Sectio read tool. Write tools are rejected here.",
        "parameters": {
            "type": "object",
            "properties": {
                "tool": {"type": "string"},
                "arguments": {"type": "object"},
            },
            "required": ["tool"],
            "additionalProperties": False,
        },
    },
    {
        "name": "sectio_write",
        "description": "Call one Sectio write tool through the publishing guard.",
        "parameters": {
            "type": "object",
            "properties": {
                "tool": {"type": "string"},
                "arguments": {"type": "object"},
            },
            "required": ["tool"],
            "additionalProperties": False,
        },
    },
)


class ToolRegistry:
    def __init__(self, loop: AgentLoop, guard: PublishingGuard | None = None) -> None:
        self.loop = loop
        self.guard = guard

    def names(self) -> list[str]:
        return [spec["name"] for spec in _SPECS]

    def openai_tools(self, allowed: set[str] | None = None) -> list[dict]:
        tools = []
        for spec in _SPECS:
            if allowed is not None and spec["name"] not in allowed:
                continue
            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": spec["name"],
                        "description": spec["description"],
                        "parameters": spec["parameters"],
                    },
                }
            )
        return tools

    def dispatch(self, name: str, arguments: dict, *, depth: int) -> dict:
        if name == "AskUserQuestion":
            return {"refused": True, "reason": "AskUserQuestion is not in the registry"}
        if name == "spawn_subagent":
            return self.loop.spawn_subagent(
                agent_name=str(arguments.get("agent_name") or ""),
                prompt=str(arguments.get("prompt") or ""),
                depth=depth,
            )
        if name == "invoke_skill":
            return self.loop.invoke_skill(
                skill_name=str(arguments.get("skill_name") or ""),
                args=str(arguments.get("args") or ""),
                depth=depth,
            )
        if self.guard is None:
            return {"error": "Sectio client is not configured for this run"}
        if name == "publish_page":
            try:
                return self.guard.publish(
                    title=str(arguments.get("title") or ""),
                    properties=arguments.get("properties") or {},
                    body=str(arguments.get("body") or ""),
                    reason=arguments.get("reason"),
                )
            except SchemaRejected as exc:
                return {
                    "refused": True,
                    "code": exc.code,
                    "message": str(exc),
                    "keys": exc.keys,
                }
        if name == "sectio_read":
            result = self.guard.read(
                str(arguments.get("tool") or ""),
                arguments.get("arguments") or {},
            )
            return {"text": result.text, "structured": result.structured}
        if name == "sectio_write":
            try:
                result = self.guard.call_write(
                    str(arguments.get("tool") or ""),
                    arguments.get("arguments") or {},
                )
            except SchemaRejected as exc:
                return {"refused": True, "code": exc.code, "message": str(exc)}
            return {"text": result.text, "structured": result.structured}
        return {"error": f"unknown tool {name}"}


def tool_message(call_id: str, payload: dict) -> dict:
    return {"role": "tool", "tool_call_id": call_id, "content": json.dumps(payload)}
