from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from forge import __version__, agents, jsonl
from forge.cli import app
from forge.config import Paths
from forge.models import Task, Validation

runner = CliRunner()


def test_version() -> None:
    res = runner.invoke(app, ["--version"])
    assert res.exit_code == 0 and __version__ in res.output


def test_help_lists_every_stage() -> None:
    out = runner.invoke(app, ["--help"]).output
    for cmd in (
        "mine",
        "build",
        "validate",
        "run",
        "grade",
        "triage",
        "report",
        "show",
        "pipeline",
    ):
        assert cmd in out


def test_show_unknown_task(tmp_path: Path) -> None:
    res = runner.invoke(app, ["show", "nope", "-d", str(tmp_path)])
    assert res.exit_code != 0


def test_run_stops_cleanly_when_agent_cannot_log_in(
    task: Task, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    jsonl.write(Paths(tmp_path).validated, [task])

    def unavailable(*_: object, **__: object) -> None:
        raise agents.AgentUnavailableError("claude-code: Failed to authenticate")

    monkeypatch.setattr("forge.cli.run_all", unavailable)
    res = runner.invoke(app, ["run", "-a", "claude-code", "-d", str(tmp_path)])
    assert res.exit_code == 3


def test_run_exits_2_over_budget(task: Task, tmp_path: Path) -> None:
    jsonl.write(Paths(tmp_path).validated, [task])
    res = runner.invoke(app, ["run", "-a", "noop", "-d", str(tmp_path), "--budget", "0"])
    assert res.exit_code == 2


def test_invalid_tasks_are_never_run(task: Task, tmp_path: Path) -> None:
    bad = task.model_copy(update={"validation": Validation(valid=False, reason="no FAIL_TO_PASS")})
    jsonl.write(Paths(tmp_path).validated, [bad])
    res = runner.invoke(app, ["run", "-a", "noop", "-d", str(tmp_path)])
    assert res.exit_code == 0 and "0 to run" in res.output
