"""cornelius doctor, cornelius sync, and cornelius run."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

from cornelius_runner.doctor import doctor
from cornelius_runner.llm.budget import Budget
from cornelius_runner.llm.config import load_model_config
from cornelius_runner.llm.openrouter import OpenRouterClient, ProviderError
from cornelius_runner.paths import repo_root
from cornelius_runner.runtime.capture import run_insight_capture
from cornelius_runner.runtime.loop import AgentLoop
from cornelius_runner.runtime.prompts import PromptError, load_run_prompt
from cornelius_runner.sectio.client import SectioClient
from cornelius_runner.sectio.errors import SectioError, SectioTransportError
from cornelius_runner.sectio.guard import PublishingGuard
from cornelius_runner.sectio.mirror import sync_mirror


def main(argv: list[str] | None = None) -> None:
    raise SystemExit(execute(argv))


def execute(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser, run_parser = _build_parser()
    # Print run help even when --help follows the skill name.
    if argv[:1] == ["run"] and "--help" in argv:
        run_parser.print_help()
        return 0
    args = parser.parse_args(argv)
    if args.command == "doctor":
        return doctor()
    if args.command == "sync":
        return _sync()
    return _run(args)


def _build_parser() -> tuple[argparse.ArgumentParser, argparse.ArgumentParser]:
    parser = argparse.ArgumentParser(prog="cornelius")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser(
        "doctor", help="Check required environment variables. Never prints values."
    )
    sub.add_parser(
        "sync",
        help="Sync Sectio pages into $CORNELIUS_STATE_DIR/mirror. Prints one JSON report.",
    )
    run = sub.add_parser(
        "run",
        help="Run one skill headlessly and print one JSON receipt on stdout.",
        description=(
            "Run one skill headlessly and print one JSON receipt on stdout. "
            "Diagnostics go to stderr."
        ),
    )
    run.add_argument(
        "--max-turns",
        type=int,
        default=None,
        help="Maximum model rounds (default from config/models.yaml).",
    )
    run.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="Wall-clock cap in seconds.",
    )
    run.add_argument(
        "--budget-usd",
        type=float,
        default=None,
        help="Hard USD ceiling for this run.",
    )
    run.add_argument(
        "--allow-destructive",
        action="store_true",
        help="Permit trash, restore, move, restrict, resolve, and supersede.",
    )
    run.add_argument(
        "--allow-deferred",
        action="store_true",
        help="Record an unresolved hub and exit 0 instead of 2.",
    )
    run.add_argument(
        "skill",
        help="Skill name. prompts/skills/<name>.md overrides .claude/skills/<name>/SKILL.md.",
    )
    run.add_argument(
        "skill_args",
        nargs="*",
        help="Words passed to the skill as $ARGUMENTS.",
    )
    return parser, run


def _sync() -> int:
    """Enumerate Sectio and refresh the local mirror. Does not call a model."""
    try:
        client, space_id, state_dir = _sectio_context()
    except SectioTransportError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    try:
        report = sync_mirror(client, space_id=space_id, state_dir=state_dir)
    except SectioError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    json.dump(report, sys.stdout)
    sys.stdout.write("\n")
    return 0


def _run(args: argparse.Namespace) -> int:
    if args.skill == "insight-capture-format":
        return _capture(args)
    config = load_model_config()
    run_id = uuid.uuid4().hex
    arguments = " ".join(args.skill_args).strip()
    try:
        system_prompt = load_run_prompt(args.skill, arguments)
    except PromptError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    try:
        client = _openrouter_client(config, run_id, args.budget_usd)
        guard = _guard(run_id, args.skill, arguments, args.allow_destructive)
    except (ProviderError, SectioTransportError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    loop = AgentLoop(
        client=client,
        guard=guard,
        max_turns=args.max_turns if args.max_turns is not None else config.max_turns,
        timeout_seconds=args.timeout
        if args.timeout is not None
        else config.timeout_seconds,
        max_subagent_depth=config.max_subagent_depth,
        allow_deferred=args.allow_deferred,
    )
    receipt = loop.run(
        skill=args.skill,
        system_prompt=system_prompt,
        user_text=arguments or args.skill,
        run_id=run_id,
    )
    print(f"run {run_id} status {receipt['status']}", file=sys.stderr)
    json.dump(receipt, sys.stdout)
    sys.stdout.write("\n")
    return int(receipt["exit_code"])


def _capture(args: argparse.Namespace) -> int:
    """Read one note file, publish it through the loop, sync, print the receipt."""
    if not args.skill_args:
        print("insight-capture-format expects a note file", file=sys.stderr)
        return 1
    note_path = Path(args.skill_args[0])
    if not note_path.is_file():
        print(f"Not a file: {note_path}", file=sys.stderr)
        return 1
    config = load_model_config()
    run_id = uuid.uuid4().hex
    try:
        client = _openrouter_client(config, run_id, args.budget_usd)
        guard = _guard(run_id, args.skill, note_path.name, args.allow_destructive)
        state = os.environ.get("CORNELIUS_STATE_DIR", "").strip()
        if not state:
            raise SectioTransportError("Missing CORNELIUS_STATE_DIR")
        state_dir = Path(state)
    except (ProviderError, SectioTransportError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    receipt = run_insight_capture(
        note_path=note_path,
        client=client,
        guard=guard,
        state_dir=state_dir,
        max_turns=args.max_turns if args.max_turns is not None else config.max_turns,
        timeout_seconds=args.timeout
        if args.timeout is not None
        else config.timeout_seconds,
        max_subagent_depth=config.max_subagent_depth,
        allow_deferred=args.allow_deferred,
        run_id=run_id,
    )
    print(f"run {run_id} status {receipt['status']}", file=sys.stderr)
    json.dump(receipt, sys.stdout)
    sys.stdout.write("\n")
    return int(receipt["exit_code"])


def _sectio_context() -> tuple[SectioClient, str, Path]:
    url = os.environ.get("SECTIO_MCP_URL", "").strip()
    api_key = os.environ.get("SECTIO_API_KEY", "").strip()
    space_id = os.environ.get("SECTIO_SPACE_ID", "").strip()
    state = os.environ.get("CORNELIUS_STATE_DIR", "").strip()
    missing = [
        name
        for name, value in (
            ("SECTIO_MCP_URL", url),
            ("SECTIO_API_KEY", api_key),
            ("SECTIO_SPACE_ID", space_id),
            ("CORNELIUS_STATE_DIR", state),
        )
        if not value
    ]
    if missing:
        raise SectioTransportError(f"Missing {', '.join(missing)}")
    return SectioClient(url=url, api_key=api_key), space_id, Path(state)


def _openrouter_client(
    config, run_id: str, budget_override: float | None
) -> OpenRouterClient:
    api_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise ProviderError("OPENROUTER_API_KEY is missing")
    ceiling = config.max_usd_per_run if budget_override is None else budget_override
    usage_log = _usage_path(run_id)
    return OpenRouterClient(
        api_key=api_key,
        config=config,
        budget=Budget(ceiling),
        usage_log=usage_log,
        run_id=run_id,
        base_url=os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
        referer=os.environ.get("OPENROUTER_HTTP_REFERER") or None,
        title=os.environ.get("OPENROUTER_X_TITLE") or "cornelius",
    )


def _guard(
    run_id: str, skill: str, arguments: str, allow_destructive: bool
) -> PublishingGuard:
    url = os.environ.get("SECTIO_MCP_URL", "").strip()
    api_key = os.environ.get("SECTIO_API_KEY", "").strip()
    space_id = os.environ.get("SECTIO_SPACE_ID", "").strip()
    missing = [
        name
        for name, value in (
            ("SECTIO_MCP_URL", url),
            ("SECTIO_API_KEY", api_key),
            ("SECTIO_SPACE_ID", space_id),
        )
        if not value
    ]
    if missing:
        raise SectioTransportError(f"Missing {', '.join(missing)}")
    workspace = os.environ.get("CORNELIUS_WORKSPACE", "").strip() or str(repo_root())
    return PublishingGuard(
        client=SectioClient(url=url, api_key=api_key),
        space_id=space_id,
        run_id=run_id,
        skill=f"{skill} {arguments}".strip(),
        workspace=workspace,
        allow_destructive=allow_destructive,
    )


def _usage_path(run_id: str) -> Path:
    base = os.environ.get("CORNELIUS_STATE_DIR", "").strip()
    if base:
        path = Path(base) / "runs" / run_id / "usage.jsonl"
    else:
        path = Path(tempfile.gettempdir()) / "cornelius" / run_id / "usage.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
