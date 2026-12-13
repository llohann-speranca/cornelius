"""Stateless Streamable HTTP client for sectio-wiki POST /mcp.

The running door uses `legacy: 'stateless'` and `responseMode: 'json'`, so
each call is one JSON-RPC `tools/call` with a Bearer token. No session is kept.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol

import httpx

from cornelius_runner.sectio.errors import SectioToolError, SectioTransportError

MCP_PROTOCOL_VERSION = "2025-06-18"


class SectioTransport(Protocol):
    def post(
        self, url: str, headers: dict[str, str], body: dict
    ) -> tuple[int, str, str]:
        """Return HTTP status, content-type, and response text. Do not log headers."""


@dataclass
class ToolResult:
    text: str
    structured: dict
    raw: dict


class HttpxSectioTransport:
    """Default transport. follow_redirects is off so a mock cannot bounce elsewhere."""

    def __init__(self, timeout_seconds: float = 60.0) -> None:
        self.timeout_seconds = timeout_seconds

    def post(
        self, url: str, headers: dict[str, str], body: dict
    ) -> tuple[int, str, str]:
        try:
            response = httpx.post(
                url,
                headers=headers,
                json=body,
                timeout=self.timeout_seconds,
                follow_redirects=False,
            )
        except httpx.HTTPError as exc:
            raise SectioTransportError(
                f"request failed: {exc.__class__.__name__}"
            ) from exc
        content_type = response.headers.get("content-type", "")
        return response.status_code, content_type, response.text


class SectioClient:
    def __init__(
        self,
        *,
        url: str,
        api_key: str,
        transport: SectioTransport | None = None,
    ) -> None:
        if not url.strip():
            raise SectioTransportError("SECTIO_MCP_URL is missing")
        if not api_key.strip():
            raise SectioTransportError("SECTIO_API_KEY is missing")
        self.url = url
        self._api_key = api_key
        self.transport = transport or HttpxSectioTransport()
        self._next_id = 0

    def call(self, name: str, arguments: dict | None = None) -> ToolResult:
        self._next_id += 1
        body = {
            "jsonrpc": "2.0",
            "id": self._next_id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
        }
        status, content_type, text = self.transport.post(self.url, headers, body)
        if status >= 400:
            raise SectioTransportError(f"HTTP {status}")
        payload = _decode_mcp_body(content_type, text)
        return _tool_result(payload)


def _decode_mcp_body(content_type: str, text: str) -> dict:
    if "text/event-stream" in content_type:
        decoded = None
        for line in text.splitlines():
            if not line.startswith("data:"):
                continue
            chunk = line[5:].strip()
            if not chunk or chunk == "[DONE]":
                continue
            decoded = json.loads(chunk)
        if not isinstance(decoded, dict):
            raise SectioTransportError("MCP event stream had no JSON payload")
        return decoded
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SectioTransportError("MCP response was not JSON") from exc
    if not isinstance(payload, dict):
        raise SectioTransportError("MCP response was not a JSON object")
    return payload


def _tool_result(payload: dict) -> ToolResult:
    if payload.get("error"):
        error = payload["error"]
        message = error.get("message") if isinstance(error, dict) else str(error)
        raise SectioToolError("JSONRPC", str(message))
    result = payload.get("result") or {}
    if not isinstance(result, dict):
        raise SectioTransportError("MCP result was not an object")
    content = result.get("content") or []
    text = ""
    if content and isinstance(content, list) and isinstance(content[0], dict):
        text = str(content[0].get("text") or "")
    structured = result.get("structuredContent") or {}
    if not isinstance(structured, dict):
        structured = {}
    if result.get("isError"):
        body = structured or _json_object(text)
        raise SectioToolError(
            str(body.get("code") or "TOOL_ERROR"),
            str(body.get("message") or text or "Sectio tool error"),
            body.get("details") if isinstance(body.get("details"), dict) else {},
        )
    return ToolResult(text=text, structured=structured, raw=result)


def _json_object(text: str) -> dict:
    try:
        loaded = json.loads(text) if text else {}
    except json.JSONDecodeError:
        return {}
    return loaded if isinstance(loaded, dict) else {}
