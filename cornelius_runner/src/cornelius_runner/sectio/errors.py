"""Failures the publishing guard can raise before or after a Sectio call."""


class SectioError(Exception):
    """Base for Sectio client and guard failures."""

    exit_code = 1


class SchemaRejected(SectioError):
    """Payload failed the v4 key or class list. No network call was made."""

    def __init__(self, code: str, message: str, keys: list[str] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.keys = list(keys or [])


class HubDeferred(SectioError):
    """The page cannot be filed under an existing hub. Exit 2."""

    exit_code = 2

    def __init__(self, proposal: dict) -> None:
        super().__init__(proposal.get("message") or "Unresolved hub")
        self.proposal = proposal


class DestructiveRefused(SectioError):
    """A destructive verb was called without the explicit flag."""

    exit_code = 2

    def __init__(self, tool: str) -> None:
        super().__init__(
            f"Refused {tool}: destructive verbs stay off unless allow_destructive is set"
        )
        self.tool = tool


class SectioToolError(SectioError):
    """The MCP tool returned isError, including STALE_WRITE."""

    def __init__(self, code: str, message: str, details: dict | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or {}


class SectioTransportError(SectioError):
    """HTTP failure talking to the MCP endpoint. The message omits headers."""
