"""Skill text: prompts/skills overrides .claude/skills, and recall stays off the vault."""

from __future__ import annotations

from cornelius_runner.paths import repo_root
from cornelius_runner.runtime.prompts import load_run_prompt


def test_override_wins_over_the_original_skill_file(tmp_path):
    (tmp_path / "PROMPT.md").write_text("BASE\n", encoding="utf-8")
    original = tmp_path / ".claude" / "skills" / "recall"
    original.mkdir(parents=True)
    (original / "SKILL.md").write_text("ORIGINAL-SKILL\n", encoding="utf-8")
    override = tmp_path / "prompts" / "skills"
    override.mkdir(parents=True)
    (override / "recall.md").write_text("OVERRIDE-SKILL $ARGUMENTS\n", encoding="utf-8")

    loaded = load_run_prompt("recall", "topic", root=tmp_path)

    assert "OVERRIDE-SKILL topic" in loaded
    assert "ORIGINAL-SKILL" not in loaded


def test_skill_without_override_loads_from_claude_skills():
    root = repo_root()
    path = root / ".claude" / "skills" / "intake" / "SKILL.md"
    assert path.is_file()
    assert not (root / "prompts" / "skills" / "intake.md").is_file()

    loaded = load_run_prompt("intake", "a-file")

    assert path.read_text(encoding="utf-8") in loaded


def test_recall_override_has_no_vault_path_or_wikilink():
    text = (repo_root() / "prompts" / "skills" / "recall.md").read_text(
        encoding="utf-8"
    )
    assert "Brain/" not in text
    assert "[[" not in text
