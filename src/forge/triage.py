"""Stage 6 · decide who a failure belongs to: the agent, the environment or the grader.

Triage is an ordered list of small rules. Each rule looks at one kind of evidence and either
returns a verdict or passes. The first verdict wins, so the order encodes priority:

    resolved                                   → none
    agent timed out / made no change           → agent
    agent process crashed before any change    → environment (review)
    diff does not apply / edited hidden tests  → agent
    test run timed out                         → environment (review: maybe an infinite loop)
    known environment error in the output      → environment
    only PASS_TO_PASS tests broke              → agent (regression)
    failing tests need a name the statement never gave → grader (underspecified, review)
    anything else                              → agent (wrong fix)

Rules a machine cannot be sure about set `needs_review`; a human review always overrides.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from forge import languages, patches
from forge.models import AgentRun, Blame, GradeResult, Task, Verdict


@dataclass(frozen=True, slots=True)
class Evidence:
    task: Task
    run: AgentRun
    grade: GradeResult

    @property
    def output(self) -> str:
        return self.grade.report.output_tail if self.grade.report else ""

    def verdict(
        self, blame: Blame, label: str, reason: str, evidence: str = "", review: bool = False
    ) -> Verdict:
        return Verdict(
            instance_id=self.task.instance_id,
            agent=self.run.agent,
            blame=blame,
            label=label,
            reason=reason,
            evidence=evidence[:600],
            needs_review=review,
        )


Rule = Callable[[Evidence], Verdict | None]


def resolved(e: Evidence) -> Verdict | None:
    if e.grade.resolved:
        return e.verdict(Blame.NONE, "resolved", "every FAIL_TO_PASS test passes, no regression")
    return None


def no_change(e: Evidence) -> Verdict | None:
    if e.run.patch.strip():
        return None
    if e.run.timed_out:
        return e.verdict(Blame.AGENT, "agent-timeout", "the agent ran out of time without a change")
    if e.run.exit_code != 0:
        reason = "the agent process failed before making a change"
        return e.verdict(Blame.ENVIRONMENT, "agent-crashed", reason, e.run.log_tail, review=True)
    return e.verdict(Blame.AGENT, "no-patch", "the agent made no change", e.run.log_tail)


def bad_diff(e: Evidence) -> Verdict | None:
    if not e.grade.applied:
        return e.verdict(
            Blame.AGENT,
            "patch-did-not-apply",
            "the agent's diff does not apply",
            e.grade.apply_error,
        )
    if e.grade.test_patch_conflict:
        return e.verdict(
            Blame.AGENT,
            "edited-hidden-tests",
            "the agent changed the test files",
            e.grade.apply_error,
        )
    return None


def environment(e: Evidence) -> Verdict | None:
    if e.grade.report and e.grade.report.timed_out:
        return e.verdict(
            Blame.ENVIRONMENT, "test-timeout", "the test run timed out", e.output, review=True
        )
    if hint := languages.get(e.task.language).looks_like_env_error(e.output):
        return e.verdict(
            Blame.ENVIRONMENT, "environment-error", "the runner hit an environment error", hint
        )
    return None


def regression(e: Evidence) -> Verdict | None:
    if not e.grade.fail_to_pass_failed and e.grade.pass_to_pass_failed:
        broken = ", ".join(e.grade.pass_to_pass_failed[:5])
        return e.verdict(
            Blame.AGENT, "regression", "fixed the issue but broke passing tests", broken
        )
    return None


def underspecified_names(task: Task, output: str) -> list[str]:
    """Names the fix introduces and the failing tests use, but the statement never mentions."""
    introduced = patches.introduced_identifiers(
        task.patch, "\n".join(patches.removed_lines(task.patch))
    )
    return sorted(
        (introduced & patches.identifiers(output)) - patches.identifiers(task.problem_statement)
    )


def underspecified(e: Evidence) -> Verdict | None:
    if names := underspecified_names(e.task, e.output):
        reason = "the failing tests need names the problem statement never gave"
        return e.verdict(
            Blame.GRADER, "underspecified-interface", reason, ", ".join(names), review=True
        )
    return None


def wrong_fix(e: Evidence) -> Verdict | None:
    failing = ", ".join(e.grade.fail_to_pass_failed[:5])
    return e.verdict(
        Blame.AGENT, "wrong-fix", "FAIL_TO_PASS tests still fail", f"{failing}\n{e.output[-400:]}"
    )


RULES: tuple[Rule, ...] = (
    resolved,
    no_change,
    bad_diff,
    environment,
    regression,
    underspecified,
    wrong_fix,
)


def classify(task: Task, run: AgentRun, grade: GradeResult) -> Verdict:
    evidence = Evidence(task, run, grade)
    for rule in RULES:
        if verdict := rule(evidence):
            return verdict
    raise AssertionError("wrong_fix always returns a verdict")  # pragma: no cover


def apply_reviews(verdicts: list[Verdict], reviews: list[Verdict]) -> list[Verdict]:
    """A human review replaces the rule's verdict for the same task and agent."""
    by_key = {(r.instance_id, r.agent): r for r in reviews}
    return [by_key.get((v.instance_id, v.agent), v) for v in verdicts]
