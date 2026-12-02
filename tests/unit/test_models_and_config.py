from __future__ import annotations

from pathlib import Path

import pytest

from forge import jsonl
from forge.config import Paths, Settings
from forge.models import GradeResult, Task, TestReport, TestStatus, Validation


def test_grader_strength() -> None:
    assert (
        Validation(valid=True, reason="", mutants_total=4, mutants_killed=3).grader_strength == 0.75
    )
    assert Validation(valid=True, reason="").grader_strength is None


def test_resolved_needs_a_passing_fail_to_pass_test() -> None:
    base = {"instance_id": "x", "agent": "a", "applied": True}
    assert GradeResult(**base, fail_to_pass_passed=["t"]).resolved  # type: ignore[arg-type]
    assert not GradeResult(**base).resolved  # type: ignore[arg-type]
    assert not GradeResult(**base, fail_to_pass_passed=["t"], pass_to_pass_failed=["u"]).resolved  # type: ignore[arg-type]


def test_report_helpers() -> None:
    r = TestReport(statuses={"a": TestStatus.PASSED, "b": TestStatus.FAILED})
    assert r.passed("a") and not r.passed("b") and not r.passed("zzz")
    assert r.passing == {"a"}


def test_with_validation_copies_test_lists(task: Task) -> None:
    v = Validation(valid=True, reason="valid", fail_to_pass=["f"], pass_to_pass=["p"])
    t = task.with_validation(v)
    assert (t.FAIL_TO_PASS, t.PASS_TO_PASS, t.validation) == (["f"], ["p"], v)


def test_jsonl_round_trip(task: Task, tmp_path: Path) -> None:
    path = tmp_path / "deep" / "tasks.jsonl"
    assert jsonl.write(path, [task, task]) == 2
    jsonl.append(path, task)
    assert jsonl.read(path, Task) == [task, task, task]
    assert jsonl.read(tmp_path / "missing.jsonl", Task) == []


def test_settings_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORGE_BUDGET_USD", "3.5")
    monkeypatch.setenv("FORGE_MUTANTS", "5")
    s = Settings.from_env()
    assert (s.budget_usd, s.mutants, s.test_timeout) == (3.5, 5, 900.0)


def test_paths_are_safe_file_names(tmp_path: Path) -> None:
    p = Paths(tmp_path)
    assert p.runs("claude-code:sonnet").name == "claude-code_sonnet.jsonl"
    assert p.grades("a/b").name == "a_b.jsonl"
    assert {p.candidates.name, p.tasks.name, p.validated.name, p.verdicts.name, p.reviews.name, p.summary.name} == {
        "candidates.jsonl", "tasks.jsonl", "validated.jsonl", "verdicts.jsonl", "reviews.jsonl", "summary.json"
    }  # fmt: skip
    assert p.build_log.name == "build_log.jsonl"
