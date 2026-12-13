"""Report required environment variables without printing their values."""

from __future__ import annotations

import os

# The four variables the plan's doctor lists by name. Live hub, write-scope,
# and FAISS checks are not done here: they would call Sectio or a local stack.
REQUIRED_ENV: tuple[str, ...] = (
    "OPENROUTER_API_KEY",
    "SECTIO_MCP_URL",
    "SECTIO_API_KEY",
    "SECTIO_SPACE_ID",
)


def doctor(environ: dict | None = None) -> int:
    env = os.environ if environ is None else environ
    missing = False
    for name in REQUIRED_ENV:
        present = bool(str(env.get(name, "")).strip())
        state = "present" if present else "missing"
        print(f"{name}: {state}")
        if not present:
            missing = True
    return 1 if missing else 0
