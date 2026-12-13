"""doctor and the run help line. Neither prints a secret."""

from __future__ import annotations

from cornelius_runner.cli import execute
from cornelius_runner.doctor import REQUIRED_ENV, doctor

FIXTURE_SECRET = "fixture-secret-value-not-printed"


def test_doctor_reports_each_missing_variable_and_exits_nonzero(capsys):
    code = doctor({})
    output = capsys.readouterr().out
    assert code == 1
    for name in REQUIRED_ENV:
        assert f"{name}: missing" in output
    assert FIXTURE_SECRET not in output


def test_doctor_reports_present_without_printing_the_value(capsys):
    code = doctor({name: FIXTURE_SECRET for name in REQUIRED_ENV})
    output = capsys.readouterr().out
    assert code == 0
    assert FIXTURE_SECRET not in output
    for name in REQUIRED_ENV:
        assert f"{name}: present" in output


def test_run_skill_help_prints_a_usage_line(capsys):
    code = execute(["run", "recall", "--help"])
    output = capsys.readouterr().out
    assert code == 0
    assert output.startswith("usage:")
    assert "skill" in output
