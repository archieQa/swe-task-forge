from __future__ import annotations

from collections.abc import Callable

import pytest

from forge.models import AgentRun, Blame, GradeResult, Task, Verdict
from forge.triage import apply_reviews, classify, underspecified_names

F2P = "tests/test_calc.py::test_clamp_age"
P2P = "tests/test_calc.py::test_add"

MakeRun = Callable[..., AgentRun]
MakeGrade = Callable[..., GradeResult]


def test_resolved(task: Task, make_run: MakeRun, make_grade: MakeGrade) -> None:
    v = classify(task, make_run(), make_grade(fail_to_pass_passed=[F2P]))
    assert (v.blame, v.label) == (Blame.NONE, "resolved")


@pytest.mark.parametrize(
    ("run_kw", "label", "blame", "review"),
    [
        ({"patch": "", "timed_out": True}, "agent-timeout", Blame.AGENT, False),
        ({"patch": "", "exit_code": 1}, "agent-crashed", Blame.ENVIRONMENT, True),
        ({"patch": ""}, "no-patch", Blame.AGENT, False),
    ],
)
def test_no_change(
    task: Task,
    make_run: MakeRun,
    make_grade: MakeGrade,
    run_kw: dict[str, object],
    label: str,
    blame: Blame,
    review: bool,
) -> None:
    v = classify(task, make_run(**run_kw), make_grade(fail_to_pass_failed=[F2P]))
    assert (v.label, v.blame, v.needs_review) == (label, blame, review)


def test_bad_diffs(task: Task, make_run: MakeRun, make_grade: MakeGrade) -> None:
    assert (
        classify(task, make_run(), make_grade(applied=False, report=None)).label
        == "patch-did-not-apply"
    )
    v = classify(task, make_run(), make_grade(test_patch_conflict=True, report=None))
    assert v.label == "edited-hidden-tests"


def test_environment(task: Task, make_run: MakeRun, make_grade: MakeGrade) -> None:
    v = classify(task, make_run(), make_grade(timed_out=True, fail_to_pass_failed=[F2P]))
    assert (v.blame, v.label, v.needs_review) == (Blame.ENVIRONMENT, "test-timeout", True)
    out = "E   ModuleNotFoundError: No module named 'requests'"
    v = classify(task, make_run(), make_grade(output=out, fail_to_pass_failed=[F2P]))
    assert (v.blame, v.label) == (Blame.ENVIRONMENT, "environment-error")


def test_regression(task: Task, make_run: MakeRun, make_grade: MakeGrade) -> None:
    v = classify(task, make_run(), make_grade(fail_to_pass_passed=[F2P], pass_to_pass_failed=[P2P]))
    assert (v.blame, v.label, v.evidence) == (Blame.AGENT, "regression", P2P)


def test_underspecified_interface_blames_the_grader(
    task: Task, make_run: MakeRun, make_grade: MakeGrade
) -> None:
    hidden = task.model_copy(update={"problem_statement": "An 18-year-old is refused."})
    out = "ImportError: cannot import name 'clamp_age' from 'toy.calc'"
    v = classify(hidden, make_run(), make_grade(output=out, fail_to_pass_failed=[F2P]))
    assert (v.blame, v.label, v.needs_review, v.evidence) == (
        Blame.GRADER,
        "underspecified-interface",
        True,
        "clamp_age",
    )
    # The same failure is the agent's when the statement did name the function.
    v = classify(task, make_run(), make_grade(output=out, fail_to_pass_failed=[F2P]))
    assert (v.blame, v.label) == (Blame.AGENT, "wrong-fix")


def test_underspecified_names(task: Task) -> None:
    assert underspecified_names(task, "clamp_age missing") == []
    hidden = task.model_copy(update={"problem_statement": "nothing"})
    assert underspecified_names(hidden, "clamp_age missing") == ["clamp_age"]


def test_reviews_override_rules(task: Task, make_run: MakeRun, make_grade: MakeGrade) -> None:
    v = classify(task, make_run(), make_grade(fail_to_pass_failed=[F2P]))
    review = Verdict(
        instance_id=v.instance_id,
        agent=v.agent,
        blame=Blame.GRADER,
        label="flaky-test",
        reason="checked",
        reviewed_by="reviewer",
    )
    other = v.model_copy(update={"agent": "b"})
    assert apply_reviews([v, other], [review]) == [review, other]
