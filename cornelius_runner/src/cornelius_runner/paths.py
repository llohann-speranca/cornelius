"""Locate the uv project and the Cornelius repo without assuming a vault."""

from __future__ import annotations

import os
from pathlib import Path


def project_root() -> Path:
    """Directory that holds pyproject.toml and config/models.yaml."""
    start = Path(__file__).resolve()
    for parent in start.parents:
        if (parent / "pyproject.toml").is_file() and (
            parent / "config" / "models.yaml"
        ).is_file():
            return parent
    raise FileNotFoundError("config/models.yaml not found beside a pyproject.toml")


def repo_root() -> Path:
    """Cornelius checkout that contains CLAUDE.md and .claude/skills.

    CORNELIUS_REPO overrides discovery so a test can point at a fixture tree.
    """
    override = os.environ.get("CORNELIUS_REPO", "").strip()
    if override:
        return Path(override)
    start = project_root()
    for parent in [start, *start.parents]:
        if (parent / "CLAUDE.md").is_file() and (
            parent / ".claude" / "skills"
        ).is_dir():
            return parent
    return start.parent
