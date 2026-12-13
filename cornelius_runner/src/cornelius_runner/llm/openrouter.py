"""OpenAI-compatible chat completions against OpenRouter.

The API key is read from the environment by the factory and kept off the usage
log. A failed primary call is retried once on the role's fallback model.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

import httpx

from cornelius_runner.llm.budget import Budget
from cornelius_runner.llm.config import ModelConfig, RoleModel

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"


class ProviderError(Exception):
    """OpenRouter rejected the call or the transport failed. Safe to retry once."""


class ChatTransport(Protocol):
    def post_json(self, url: str, headers: dict[str, str], payload: dict) -> dict:
        """Return the decoded JSON body. Do not log headers."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class ChatResult:
    content: str
    tool_calls: list[ToolCall]
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float


class HttpxChatTransport:
    def __init__(self, timeout_seconds: float = 120.0) -> None:
        self.timeout_seconds = timeout_seconds

    def post_json(self, url: str, headers: dict[str, str], payload: dict) -> dict:
        try:
            response = httpx.post(
                url,
                headers=headers,
                json=payload,
                timeout=self.timeout_seconds,
                follow_redirects=False,
            )
        except httpx.HTTPError as exc:
            raise ProviderError(f"request failed: {exc.__class__.__name__}") from exc
        if response.status_code >= 400:
            raise ProviderError(f"HTTP {response.status_code}")
        try:
            body = response.json()
        except json.JSONDecodeError as exc:
            raise ProviderError("response was not JSON") from exc
        if not isinstance(body, dict):
            raise ProviderError("response was not a JSON object")
        return body


class OpenRouterClient:
    def __init__(
        self,
        *,
        api_key: str,
        config: ModelConfig,
        budget: Budget,
        usage_log: Path,
        run_id: str,
        transport: ChatTransport | None = None,
        base_url: str = DEFAULT_BASE_URL,
        referer: str | None = None,
        title: str | None = None,
    ) -> None:
        if not api_key.strip():
            raise ProviderError("OPENROUTER_API_KEY is missing")
        self._api_key = api_key
        self.config = config
        self.budget = budget
        self.usage_log = usage_log
        self.run_id = run_id
        self.transport = transport or HttpxChatTransport()
        self.base_url = base_url.rstrip("/")
        self.referer = referer
        self.title = title
        self._log_lock = threading.Lock()

    def complete(
        self,
        *,
        role: str,
        messages: list[dict],
        tools: list[dict] | None = None,
        response_format: dict | None = None,
        image_data_urls: list[str] | None = None,
    ) -> ChatResult:
        if role not in self.config.roles:
            raise ProviderError(f"Unknown model role {role}")
        self.budget.ensure_can_spend()
        spec = self.config.roles[role]
        prepared = _with_images(messages, image_data_urls)
        try:
            return self._attempt(
                role=role,
                spec=spec,
                model=spec.model,
                messages=prepared,
                tools=tools,
                response_format=response_format,
                fallback=False,
            )
        except ProviderError:
            self.budget.ensure_can_spend()
            return self._attempt(
                role=role,
                spec=spec,
                model=spec.fallback,
                messages=prepared,
                tools=tools,
                response_format=response_format,
                fallback=True,
            )

    def _attempt(
        self,
        *,
        role: str,
        spec: RoleModel,
        model: str,
        messages: list[dict],
        tools: list[dict] | None,
        response_format: dict | None,
        fallback: bool,
    ) -> ChatResult:
        payload: dict = {
            "model": model,
            "messages": messages,
            "usage": {"include": True},
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if response_format is not None:
            payload["response_format"] = response_format
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        if self.referer:
            headers["HTTP-Referer"] = self.referer
        if self.title:
            headers["X-Title"] = self.title
        try:
            data = self.transport.post_json(
                f"{self.base_url}/chat/completions", headers, payload
            )
        except ProviderError as exc:
            self._record(
                role=role,
                model=model,
                prompt_tokens=0,
                completion_tokens=0,
                total_tokens=0,
                cost_usd=0.0,
                fallback=fallback,
                error=str(exc),
            )
            raise
        if data.get("error"):
            message = _error_message(data["error"])
            self._record(
                role=role,
                model=model,
                prompt_tokens=0,
                completion_tokens=0,
                total_tokens=0,
                cost_usd=0.0,
                fallback=fallback,
                error=message,
            )
            raise ProviderError(message)
        result = _parse_chat(data, model, spec)
        self.budget.add(cost_usd=result.cost_usd, total_tokens=result.total_tokens)
        self._record(
            role=role,
            model=result.model,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            total_tokens=result.total_tokens,
            cost_usd=result.cost_usd,
            fallback=fallback,
            error=None,
        )
        return result

    def _record(
        self,
        *,
        role: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
        cost_usd: float,
        fallback: bool,
        error: str | None,
    ) -> None:
        row = {
            "ts": datetime.now(UTC).isoformat(),
            "run_id": self.run_id,
            "role": role,
            "model": model,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "cost_usd": cost_usd,
            "fallback": fallback,
        }
        if error:
            row["error"] = error
        line = json.dumps(row, separators=(",", ":"))
        self.usage_log.parent.mkdir(parents=True, exist_ok=True)
        with self._log_lock, self.usage_log.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def _with_images(messages: list[dict], image_data_urls: list[str] | None) -> list[dict]:
    if not image_data_urls:
        return messages
    copied = [dict(message) for message in messages]
    for index in range(len(copied) - 1, -1, -1):
        content = copied[index].get("content")
        if copied[index].get("role") != "user" or not isinstance(content, str):
            continue
        parts: list[dict] = [{"type": "text", "text": content}]
        for url in image_data_urls:
            parts.append({"type": "image_url", "image_url": {"url": url}})
        copied[index]["content"] = parts
        break
    return copied


def _parse_chat(data: dict, requested_model: str, spec: RoleModel) -> ChatResult:
    choices = data.get("choices") or []
    if not choices:
        raise ProviderError("response had no choices")
    message = choices[0].get("message") or {}
    content = message.get("content") or ""
    if not isinstance(content, str):
        content = ""
    tool_calls: list[ToolCall] = []
    for call in message.get("tool_calls") or []:
        function = call.get("function") or {}
        raw_args = function.get("arguments") or "{}"
        if isinstance(raw_args, str):
            try:
                parsed = json.loads(raw_args) if raw_args else {}
            except json.JSONDecodeError:
                parsed = {"_raw": raw_args}
        elif isinstance(raw_args, dict):
            parsed = raw_args
        else:
            parsed = {}
        tool_calls.append(
            ToolCall(
                id=str(call.get("id") or ""),
                name=str(function.get("name") or ""),
                arguments=parsed if isinstance(parsed, dict) else {},
            )
        )
    usage = data.get("usage") or {}
    prompt_tokens = int(usage.get("prompt_tokens") or 0)
    completion_tokens = int(usage.get("completion_tokens") or 0)
    total_tokens = int(usage.get("total_tokens") or (prompt_tokens + completion_tokens))
    if usage.get("cost") is not None:
        cost = float(usage["cost"])
    else:
        cost = (
            prompt_tokens * spec.input_per_million_usd
            + completion_tokens * spec.output_per_million_usd
        ) / 1_000_000
    model = str(data.get("model") or requested_model)
    return ChatResult(
        content=content,
        tool_calls=tool_calls,
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        cost_usd=cost,
    )


def _error_message(error: object) -> str:
    if isinstance(error, dict):
        return str(error.get("message") or "provider error")
    return str(error)
