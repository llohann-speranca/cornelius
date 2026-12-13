"""Load PROMPT.md plus one skill or agent file.

PROMPT.md is the headless constitution. CLAUDE.md stays on disk untouched.
The skill text is appended after it. Skill files under .claude are not rewritten.
prompts/skills/<name>.md is preferred when that file exists.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from cornelius_runner.paths import repo_root

_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class PromptError(Exception):
    """The skill or agent name is unsafe or the file is missing."""


@dataclass(frozen=True)
class AgentPrompt:
    name: str
    model: str
    tools: tuple[str, ...]
    body: str


def load_run_prompt(skill_name: str, arguments: str, root: Path | None = None) -> str:
    repo = root or repo_root()
    prompt_path = repo / "PROMPT.md"
    if not prompt_path.is_file():
        raise PromptError("PROMPT.md is missing")
    base = prompt_path.read_text(encoding="utf-8")
    skill = _read_skill(repo, skill_name)
    skill = skill.replace("$ARGUMENTS", arguments)
    separator = "" if base.endswith("\n") else "\n"
    return base + separator + "\n" + skill


def load_agent(agent_name: str, root: Path | None = None) -> AgentPrompt:
    repo = root or repo_root()
    text = _read_named(repo / ".claude" / "agents", agent_name, kind="agent")
    meta, body = _split_frontmatter(text)
    tools = _tool_names(meta.get("tools"))
    model = str(meta.get("model") or "sonnet")
    return AgentPrompt(name=agent_name, model=model, tools=tools, body=body)


def _read_skill(repo: Path, name: str) -> str:
    """Prefer prompts/skills/<name>.md over .claude/skills/<name>/SKILL.md."""
    if not _NAME.fullmatch(name):
        raise PromptError(f"Refused name {name!r}")
    override = repo / "prompts" / "skills" / f"{name}.md"
    if override.is_file():
        return override.read_text(encoding="utf-8")
    path = repo / ".claude" / "skills" / name / "SKILL.md"
    if not path.is_file():
        raise PromptError(f"Not found: {path}")
    return path.read_text(encoding="utf-8")


def _read_named(directory: Path, name: str, *, kind: str) -> str:
    if not _NAME.fullmatch(name):
        raise PromptError(f"Refused name {name!r}")
    if kind == "skill":
        path = directory / name / "SKILL.md"
    else:
        path = directory / f"{name}.md"
    if not path.is_file():
        raise PromptError(f"Not found: {path}")
    return path.read_text(encoding="utf-8")


def _split_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    end = None
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            end = index
            break
    if end is None:
        return {}, text
    loaded = yaml.safe_load("\n".join(lines[1:end])) or {}
    if not isinstance(loaded, dict):
        loaded = {}
    body = "\n".join(lines[end + 1 :]).lstrip("\n")
    return loaded, body


def _tool_names(raw) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, list):
        return tuple(str(item).strip() for item in raw if str(item).strip())
    if isinstance(raw, str):
        return tuple(part.strip() for part in raw.split(",") if part.strip())
    return ()
