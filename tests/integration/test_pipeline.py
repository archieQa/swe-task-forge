"""End to end on a real git repository: real `git archive`, real patches, real pytest runs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from forge import git, jsonl, statements
from forge.agents import GoldAgent, NoopAgent
from forge.build import build
from forge.cli import app
from forge.config import Paths
from forge.grade import grade
from forge.mine import mine
from forge.models import Blame, Candidate, Task, Verdict
from forge.run import BudgetExceededError, attempt, run_all
from forge.sandbox import LocalSandbox
from forge.triage import classify
from forge.validate import validate
from forge.workspace import checkout

pytestmark = pytest.mark.integration
BOX = LocalSandbox()


@pytest.fixture
def built(candidate: Candidate) -> Task:
    task, decision = build(candidate, statements.CommitMessageWriter())
    assert task, decision.reason
    return task


@pytest.fixture
def valid(built: Task) -> Task:
    return built.with_validation(validate(built, BOX, timeout=120, n_mutants=3))


def test_mine_finds_only_the_fix_commit(
    toy_repo: tuple[Path, str, str], candidate: Candidate
) -> None:
    _, base, fix = toy_repo
    assert candidate.commit == fix
    assert candidate.src_files == ["toy/calc.py"]
    assert candidate.test_files == ["tests/test_calc.py"]
    assert base not in {c.commit for c in mine(toy_repo[0])}


def test_build_splits_fix_from_tests_and_hides_trailers(built: Task) -> None:
    assert "tests/" not in built.patch and "toy/calc.py" in built.patch
    assert "tests/test_calc.py" in built.test_patch and "toy/calc.py" not in built.test_patch
    assert "Co-Authored-By" not in built.problem_statement
    assert "`clamp_age`" in built.problem_statement  # the interface the tests call
    assert ">= 18" not in built.problem_statement


def test_secret_gate_drops_the_task(make_repo, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    repo, commit = make_repo("leaky")
    commit("base", {"app.py": "X = 1\n", "tests/test_app.py": "def test_x():\n    assert True\n"})
    key = "AKIA" + "Q" * 16
    commit(
        "add key",
        {"app.py": f"X = 1\nKEY = '{key}'\n", "tests/test_app.py": "def test_x():\n    assert 1\n"},
    )
    (cand,) = mine(repo)
    task, decision = build(cand, statements.CommitMessageWriter())
    assert task is None
    assert decision.reason.startswith("secret gate")
    assert key not in decision.reason


def test_workspace_has_no_history(toy_repo: tuple[Path, str, str]) -> None:
    repo, base, fix = toy_repo
    with checkout(repo, base, snapshot=True) as ws:
        log = git.run(ws.root, "log", "--format=%H")
        assert fix not in log and base not in log  # the fix commit cannot be found
        assert len(log.splitlines()) == 1
        (ws.root / "toy" / "calc.py").write_text("changed\n")
        assert "+changed" in git.worktree_diff(ws.root)


def test_validate_finds_fail_to_pass_and_kills_mutants(valid: Task) -> None:
    v = valid.validation
    assert v and v.valid, v
    assert "tests/test_calc.py::test_eighteen_is_adult" in v.fail_to_pass
    assert "tests/test_calc.py::test_clamp_age" in v.fail_to_pass
    # test_add only failed because the module could not import `clamp_age` before the fix:
    # collateral, so it is the regression guard, not something the task checks.
    assert v.pass_to_pass == ["tests/test_calc.py::test_add"]
    assert v.mutants_total >= 1
    assert v.mutants_killed == v.mutants_total


def test_validate_rejects_tests_that_pass_without_the_fix(make_repo) -> None:  # type: ignore[no-untyped-def]
    repo, commit = make_repo("weak")
    commit(
        "base", {"m.py": "def f():\n    return 1\n", "tests/test_m.py": "def test_f():\n    pass\n"}
    )
    commit(
        "refactor",
        {
            "m.py": "def f():\n    value = 1\n    return value\n",
            "tests/test_m.py": "def test_f():\n    assert True\n",
        },
    )
    (cand,) = mine(repo)
    task, _ = build(cand, statements.CommitMessageWriter())
    assert task
    v = validate(task, BOX, timeout=120)
    assert not v.valid


def test_gold_resolves_noop_does_not(valid: Task) -> None:
    gold = attempt(GoldAgent(), valid, timeout=60)
    noop = attempt(NoopAgent(), valid, timeout=60)
    g_gold, g_noop = grade(valid, gold, BOX, 120), grade(valid, noop, BOX, 120)
    assert g_gold.resolved and not g_noop.resolved
    assert classify(valid, gold, g_gold).blame is Blame.NONE
    assert classify(valid, noop, g_noop) == Verdict(
        instance_id=valid.instance_id, agent="noop", blame=Blame.AGENT, label="no-patch",
        reason=classify(valid, noop, g_noop).reason,
    )  # fmt: skip


def test_budget_stops_before_the_next_task(valid: Task) -> None:
    with pytest.raises(BudgetExceededError):
        list(run_all(NoopAgent(), [valid], timeout=10, budget_usd=1.0, spent_usd=1.0))


def test_cli_pipeline_end_to_end(
    toy_repo: tuple[Path, str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    data = tmp_path / "data"
    runner = CliRunner()
    res = runner.invoke(app, ["pipeline", str(toy_repo[0]), "-d", str(data)])
    assert res.exit_code == 0, res.output
    paths = Paths(data)
    summary = json.loads(paths.summary.read_text())
    assert summary["funnel"] == {"mined": 1, "built": 1, "validated": 1}
    assert summary["agents"]["gold"]["resolved"] == 1
    assert summary["agents"]["noop"]["resolved"] == 0
    assert (tmp_path / "assets" / "funnel.png").exists()

    (task,) = jsonl.read(paths.validated, Task)
    shown = runner.invoke(app, ["show", task.instance_id, "-d", str(data)])
    assert shown.exit_code == 0 and "FAIL_TO_PASS" in shown.output

    rerun = runner.invoke(app, ["run", "-a", "gold", "-d", str(data)])
    assert "0 to run, 1 already done" in rerun.output  # resumes instead of repeating

    readme = tmp_path / "README.md"
    readme.write_text("<!-- forge:headline:start -->\n<!-- forge:headline:end -->\n")
    rep = runner.invoke(app, ["report", "-d", str(data), "--readme", str(readme)])
    assert rep.exit_code == 0
    assert "real fix passes **1/1**, empty patch **0/1**" in readme.read_text()
