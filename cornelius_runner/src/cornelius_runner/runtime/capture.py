"""Headless insight-capture-format.

The skill file stays untouched. This module appends the Sectio publishing
contract, runs one tool loop, then syncs the mirror. The receipt is the
object the CLI prints.
"""

from __future__ import annotations

from pathlib import Path

from cornelius_runner.llm.openrouter import OpenRouterClient
from cornelius_runner.runtime.loop import AgentLoop
from cornelius_runner.runtime.prompts import load_run_prompt
from cornelius_runner.sectio.guard import PublishingGuard
from cornelius_runner.sectio.mirror import sync_mirror

# Last instructions win over the skill's wiki-link template, which this round
# is not allowed to edit.
CAPTURE_ADDENDUM = """
## Sectio publish for this capture

Publish exactly one page with the publish_page tool, then stop.
- Class Reference. Scope own. id reference:<slug>.
- isPartOf must be a hub that already exists. Do not create a hub.
- Put the insight in the page body, in the author's words.
- One parent goes in isPartOf. Conceptual links go in isAbout. A tension goes in contradicts.
- Do not put created, tags, or wiki-links in frontmatter.
- One page only.
"""


def run_insight_capture(
    *,
    note_path: Path,
    client: OpenRouterClient,
    guard: PublishingGuard,
    state_dir: Path,
    max_turns: int,
    timeout_seconds: float,
    max_subagent_depth: int,
    allow_deferred: bool = False,
    run_id: str | None = None,
) -> dict:
    """Run the skill against the note file, publish through the guard, sync."""
    note = note_path.read_text(encoding="utf-8")
    system_prompt = load_run_prompt("insight-capture-format", str(note_path))
    system_prompt = system_prompt.rstrip() + "\n" + CAPTURE_ADDENDUM
    user_text = (
        "Publish this note as one Sectio page under an existing hub.\n\n"
        f"File: {note_path}\n\n{note}"
    )
    loop = AgentLoop(
        client=client,
        guard=guard,
        max_turns=max_turns,
        timeout_seconds=timeout_seconds,
        max_subagent_depth=max_subagent_depth,
        allow_deferred=allow_deferred,
    )
    receipt = loop.run(
        skill="insight-capture-format",
        system_prompt=system_prompt,
        user_text=user_text,
        run_id=run_id or client.run_id,
    )
    if receipt["exit_code"] != 0:
        receipt["mirror"] = None
        return receipt
    receipt["mirror"] = sync_mirror(
        guard.client, space_id=guard.space_id, state_dir=state_dir
    )
    return receipt
