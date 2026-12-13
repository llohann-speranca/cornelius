"""One headless tool loop. Isolated child histories. Caps on turns, time, depth, and budget."""

from __future__ import annotations

import json
import time
from collections.abc import Callable

from cornelius_runner.llm.budget import BudgetExceeded
from cornelius_runner.llm.config import role_for_agent_model
from cornelius_runner.llm.openrouter import ChatResult, OpenRouterClient, ProviderError
from cornelius_runner.runtime.prompts import PromptError, load_agent, load_run_prompt
from cornelius_runner.runtime.registry import ToolRegistry, tool_message
from cornelius_runner.sectio.errors import DestructiveRefused, HubDeferred
from cornelius_runner.sectio.guard import PublishingGuard

# Claude tool names that correspond to a headless orchestration tool.
_AGENT_TOOL_MAP = {
    "Task": "spawn_subagent",
    "spawn_subagent": "spawn_subagent",
    "invoke_skill": "invoke_skill",
}


class AgentLoop:
    def __init__(
        self,
        *,
        client: OpenRouterClient,
        max_turns: int,
        timeout_seconds: float,
        max_subagent_depth: int,
        guard: PublishingGuard | None = None,
        allow_deferred: bool = False,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.client = client
        self.max_turns = max_turns
        self.timeout_seconds = timeout_seconds
        self.max_subagent_depth = max_subagent_depth
        self.guard = guard
        self.allow_deferred = allow_deferred
        self.clock = clock or time.monotonic
        self.registry = ToolRegistry(self, guard)

    def run(
        self,
        *,
        skill: str,
        system_prompt: str,
        user_text: str,
        run_id: str,
        depth: int = 0,
        role: str = "orchestrator",
        allowed_tools: set[str] | None = None,
    ) -> dict:
        started = self.clock()
        messages: list[dict] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text},
        ]
        tools = self.registry.openai_tools(allowed_tools)
        text = ""
        turns = 0
        deferred: list[dict] = []
        try:
            while True:
                if self.clock() - started >= self.timeout_seconds:
                    return self._receipt(
                        skill, run_id, "timeout", 1, text, turns, deferred
                    )
                if turns >= self.max_turns:
                    return self._receipt(
                        skill, run_id, "max_turns", 1, text, turns, deferred
                    )
                completion = self.client.complete(
                    role=role,
                    messages=messages,
                    tools=tools or None,
                )
                turns += 1
                text = completion.content or text
                # A call that crosses the ceiling ends the run. Do not start another model call.
                if self.client.budget.exhausted and completion.tool_calls:
                    return self._receipt(
                        skill, run_id, "budget_exceeded", 1, text, turns, deferred
                    )
                if not completion.tool_calls:
                    status = "budget_exceeded" if self.client.budget.exhausted else "ok"
                    code = 1 if status == "budget_exceeded" else 0
                    return self._receipt(
                        skill, run_id, status, code, text, turns, deferred
                    )
                messages.append(_assistant_message(completion))
                for call in completion.tool_calls:
                    try:
                        payload = self.registry.dispatch(
                            call.name, call.arguments, depth=depth
                        )
                    except HubDeferred as exc:
                        deferred.append(exc.proposal)
                        code = 0 if self.allow_deferred else 2
                        return self._receipt(
                            skill, run_id, "deferred", code, text, turns, deferred
                        )
                    except DestructiveRefused as exc:
                        return self._receipt(
                            skill,
                            run_id,
                            "refused",
                            exc.exit_code,
                            str(exc),
                            turns,
                            deferred,
                        )
                    messages.append(tool_message(call.id, payload))
        except BudgetExceeded as exc:
            return self._receipt(
                skill, run_id, "budget_exceeded", 1, str(exc), turns, deferred
            )
        except ProviderError as exc:
            return self._receipt(skill, run_id, "error", 1, str(exc), turns, deferred)

    def spawn_subagent(self, *, agent_name: str, prompt: str, depth: int) -> dict:
        """Run an agent with a new message list. The parent transcript is not copied."""
        if depth >= self.max_subagent_depth:
            return {
                "refused": True,
                "reason": (
                    f"subagent depth {depth} has reached the limit "
                    f"{self.max_subagent_depth}"
                ),
            }
        try:
            agent = load_agent(agent_name)
        except PromptError as exc:
            return {"refused": True, "reason": str(exc)}
        allowed = {
            _AGENT_TOOL_MAP[name] for name in agent.tools if name in _AGENT_TOOL_MAP
        }
        receipt = self.run(
            skill=agent_name,
            system_prompt=agent.body,
            user_text=prompt,
            run_id=self.client.run_id,
            depth=depth + 1,
            role=role_for_agent_model(agent.model),
            allowed_tools=allowed,
        )
        if receipt["exit_code"] == 2:
            proposal = (receipt.get("deferred") or [{}])[0]
            if receipt["status"] == "deferred":
                raise HubDeferred(
                    proposal or {"message": receipt["text"], "code": "UNRESOLVED_HUB"}
                )
            raise DestructiveRefused("nested")
        return {
            "output": receipt["text"],
            "status": receipt["status"],
            "exit_code": receipt["exit_code"],
        }

    def invoke_skill(self, *, skill_name: str, args: str, depth: int) -> dict:
        """Compose another skill. Same depth ceiling and the same budget."""
        if depth >= self.max_subagent_depth:
            return {
                "refused": True,
                "reason": (
                    f"skill depth {depth} has reached the limit {self.max_subagent_depth}"
                ),
            }
        try:
            system_prompt = load_run_prompt(skill_name, args)
        except PromptError as exc:
            return {"refused": True, "reason": str(exc)}
        receipt = self.run(
            skill=skill_name,
            system_prompt=system_prompt,
            user_text=args,
            run_id=self.client.run_id,
            depth=depth + 1,
            role="worker",
        )
        if receipt["status"] == "deferred" and receipt["exit_code"] == 2:
            proposal = (receipt.get("deferred") or [{}])[0]
            raise HubDeferred(
                proposal or {"message": receipt["text"], "code": "UNRESOLVED_HUB"}
            )
        return {
            "output": receipt["text"],
            "status": receipt["status"],
            "exit_code": receipt["exit_code"],
        }

    def _receipt(
        self,
        skill: str,
        run_id: str,
        status: str,
        exit_code: int,
        text: str,
        turns: int,
        deferred: list[dict],
    ) -> dict:
        return {
            "run_id": run_id,
            "skill": skill,
            "status": status,
            "exit_code": exit_code,
            "text": text,
            "turns": turns,
            "deferred": deferred,
            "published": list(self.guard.published) if self.guard is not None else [],
            "usage": {
                "cost_usd": self.client.budget.spent_usd,
                "total_tokens": self.client.budget.total_tokens,
                "calls": self.client.budget.calls,
            },
        }


def _assistant_message(completion: ChatResult) -> dict:
    message: dict = {"role": "assistant", "content": completion.content or ""}
    if completion.tool_calls:
        message["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": json.dumps(call.arguments),
                },
            }
            for call in completion.tool_calls
        ]
    return message
