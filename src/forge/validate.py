"""Stage 3 · prove a task is fair, reproducible and strict before any agent sees it.

    run A = base + hidden tests              (the bug is present)
    run B = base + hidden tests + reference  (the bug is fixed)

    FAIL_TO_PASS = tests that pass in B and do not pass in A   → what the task checks
    PASS_TO_PASS = tests that pass in both                     → the regression guard

Collateral failures: when the hidden tests call a function the fix creates, run A does not
even compile (Go) or import (Python), so *every* test in that package fails there. A test
the test patch never touches, and that passes at the base commit with its own tests, did
not fail because of the bug: it is moved back to PASS_TO_PASS. Without this a one-line Go
fix "checks" 240 tests and has no regression guard at all.

A task is dropped when it has no FAIL_TO_PASS test, when B cannot run (environment), or
when a test changes status between two identical B runs (flaky). A surviving task is then
attacked with mutants of the reference fix; the share it rejects is its grader strength.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path

from forge import languages, mutate, patches
from forge.languages import Language
from forge.models import Task, TestReport, Validation
from forge.sandbox import Sandbox
from forge.testrun import run_tests
from forge.workspace import PatchApplyError, checkout


class InvalidTaskError(Exception):
    def __init__(
        self, reason: str, pass_to_pass: list[str] | None = None, flaky: list[str] | None = None
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.pass_to_pass = pass_to_pass or []
        self.flaky = flaky or []


@dataclass(frozen=True, slots=True)
class Runner:
    """Runs the task's hidden tests on top of the base commit plus optional extra patches."""

    task: Task
    lang: Language
    sandbox: Sandbox
    timeout: float

    @property
    def test_files(self) -> list[str]:
        files = patches.files(self.task.test_patch)
        return sorted(p for p in files if self.lang.owns(p) and self.lang.is_test_file(p))

    def run(self, *extra: tuple[str, str], hidden_tests: bool = True) -> TestReport:
        with checkout(Path(self.task.repo_path), self.task.base_commit) as ws:
            if hidden_tests:
                ws.apply("test_patch", self.task.test_patch)
            for name, patch in extra:
                ws.apply(name, patch)
            return run_tests(ws, self.lang, self.sandbox, self.test_files, self.timeout)


def discover(r: Runner) -> tuple[list[str], list[str], TestReport]:
    """FAIL_TO_PASS and PASS_TO_PASS from one run without and one run with the reference fix."""
    if not r.test_files:
        raise InvalidTaskError("no runnable test file in the test patch")
    try:
        before = r.run()
        after = r.run(("patch", r.task.patch))
    except PatchApplyError as exc:
        raise InvalidTaskError(f"{exc.which} does not apply to the base commit") from exc
    if after.timed_out:
        raise InvalidTaskError("environment: test run timed out")
    if not after.passing:
        hint = r.lang.looks_like_env_error(after.output_tail) or "see output"
        raise InvalidTaskError(f"environment: no test passes with the reference fix ({hint})")
    f2p = {t for t in after.passing if not before.passed(t)}
    p2p = {t for t in after.passing if before.passed(t)}
    if collateral := collateral_failures(r, f2p):
        f2p -= collateral
        p2p |= collateral
    if not f2p:
        raise InvalidTaskError(
            "no FAIL_TO_PASS test: the hidden tests already pass without the fix", sorted(p2p)
        )
    return sorted(f2p), sorted(p2p), after


def touched_tests(test_patch: str, test_ids: set[str]) -> set[str]:
    """Test ids whose name appears in a changed line or hunk header of the test patch."""
    changed = (
        *patches.added_lines(test_patch),
        *patches.removed_lines(test_patch),
        *patches.hunk_headers(test_patch),
    )
    text = "\n".join(changed)
    return {t for t in test_ids if re.search(rf"\b{re.escape(t.rsplit('::', 1)[-1])}\b", text)}


def collateral_failures(r: Runner, f2p: set[str]) -> set[str]:
    """FAIL_TO_PASS candidates that only failed because the package stopped building."""
    untouched = f2p - touched_tests(r.task.test_patch, f2p)
    if not untouched:
        return set()
    base_alone = r.run(hidden_tests=False)
    return {t for t in untouched if base_alone.passed(t)}


def flaky_tests(r: Runner, reference: TestReport, reruns: int) -> set[str]:
    flaky: set[str] = set()
    for _ in range(reruns):
        again = r.run(("patch", r.task.patch))
        flaky |= {t for t, s in reference.statuses.items() if again.statuses.get(t) != s}
    return flaky


def grader_strength(r: Runner, f2p: list[str], n_mutants: int) -> tuple[int, int]:
    """(mutants that applied, mutants the FAIL_TO_PASS tests rejected)."""
    total = killed = 0
    for m in mutate.mutants(r.task.patch, n_mutants):
        try:
            report = r.run((m.name, m.patch))
        except PatchApplyError:
            continue  # a mutant that does not apply says nothing about the tests
        total += 1
        killed += any(not report.passed(t) for t in f2p)
    return total, killed


def validate(
    task: Task, sandbox: Sandbox, *, timeout: float, n_mutants: int = 3, reruns: int = 1
) -> Validation:
    start = time.monotonic()
    r = Runner(task, languages.get(task.language), sandbox, timeout)
    try:
        f2p, p2p, reference = discover(r)
        flaky = flaky_tests(r, reference, reruns)
        f2p = [t for t in f2p if t not in flaky]
        p2p = [t for t in p2p if t not in flaky]
        if not f2p:
            raise InvalidTaskError(
                "flaky: every FAIL_TO_PASS test changed status between identical runs",
                flaky=sorted(flaky),
            )
    except InvalidTaskError as exc:
        return Validation(
            valid=False,
            reason=exc.reason,
            pass_to_pass=exc.pass_to_pass,
            flaky=exc.flaky,
            seconds=round(time.monotonic() - start, 1),
        )
    total, killed = grader_strength(r, f2p, n_mutants)
    return Validation(
        valid=True,
        reason="valid",
        fail_to_pass=f2p,
        pass_to_pass=p2p,
        flaky=sorted(flaky),
        mutants_total=total,
        mutants_killed=killed,
        seconds=round(time.monotonic() - start, 1),
    )
