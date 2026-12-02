"""The data that flows through the pipeline.

Every stage reads one of these models from JSONL and writes the next one:

    Candidate ──build──► Task ──validate──► Task(+validation) ──run──► AgentRun
                                                                        │
                                              Verdict ◄──triage── GradeResult ◄──grade

`Task` keeps the field names of SWE-bench (`instance_id`, `base_commit`, `patch`,
`test_patch`, `problem_statement`, `FAIL_TO_PASS`, `PASS_TO_PASS`) so the dataset can be
read by existing SWE-bench tooling.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, populate_by_name=True, extra="forbid")


class TestStatus(StrEnum):
    __test__ = False  # not a pytest test class
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"  # crashed, or the package did not compile
    SKIPPED = "skipped"


class TestReport(_Model):
    """Outcome of one test run: status per test id, plus how the run itself ended."""

    __test__ = False  # not a pytest test class

    statuses: dict[str, TestStatus] = Field(default_factory=dict)
    exit_code: int = 0
    timed_out: bool = False
    output_tail: str = ""

    def passed(self, test_id: str) -> bool:
        return self.statuses.get(test_id) == TestStatus.PASSED

    @property
    def passing(self) -> set[str]:
        return {t for t, s in self.statuses.items() if s == TestStatus.PASSED}


class Candidate(_Model):
    """A commit that changed source code and tests together: raw material for a task."""

    repo: str
    repo_path: str
    commit: str
    parent: str
    subject: str
    body: str = ""
    authored_at: datetime
    language: str
    src_files: list[str]
    test_files: list[str]
    lines_changed: int


class Validation(_Model):
    """Proof that a task is fair, reproducible and strict (see docs/ARCHITECTURE.md)."""

    valid: bool
    reason: str
    fail_to_pass: list[str] = Field(default_factory=list)
    pass_to_pass: list[str] = Field(default_factory=list)
    flaky: list[str] = Field(default_factory=list)
    mutants_total: int = 0
    mutants_killed: int = 0
    seconds: float = 0.0

    @property
    def grader_strength(self) -> float | None:
        """Share of plausible-but-wrong patches the tests reject. None when no mutant applied."""
        return self.mutants_killed / self.mutants_total if self.mutants_total else None


class Task(_Model):
    instance_id: str
    repo: str
    repo_path: str
    language: str
    base_commit: str
    patch: str
    test_patch: str
    problem_statement: str
    statement_source: str
    leaked_tokens: list[str] = Field(default_factory=list)
    created_at: datetime
    FAIL_TO_PASS: list[str] = Field(default_factory=list)
    PASS_TO_PASS: list[str] = Field(default_factory=list)
    validation: Validation | None = None

    def with_validation(self, v: Validation) -> Task:
        return self.model_copy(
            update={"validation": v, "FAIL_TO_PASS": v.fail_to_pass, "PASS_TO_PASS": v.pass_to_pass}
        )


class AgentRun(_Model):
    instance_id: str
    agent: str
    patch: str
    seconds: float
    cost_usd: float = 0.0
    exit_code: int = 0
    timed_out: bool = False
    log_tail: str = ""


class GradeResult(_Model):
    instance_id: str
    agent: str
    applied: bool
    apply_error: str = ""
    test_patch_conflict: bool = False
    report: TestReport | None = None
    fail_to_pass_passed: list[str] = Field(default_factory=list)
    fail_to_pass_failed: list[str] = Field(default_factory=list)
    pass_to_pass_failed: list[str] = Field(default_factory=list)

    @property
    def resolved(self) -> bool:
        return (
            self.applied
            and not self.fail_to_pass_failed
            and not self.pass_to_pass_failed
            and bool(self.fail_to_pass_passed)
        )


class Blame(StrEnum):
    """Who a failure belongs to. The point of the project is that it is not always the agent."""

    NONE = "none"  # resolved
    AGENT = "agent"
    ENVIRONMENT = "environment"
    GRADER = "grader"


class Verdict(_Model):
    instance_id: str
    agent: str
    blame: Blame
    label: str
    reason: str
    evidence: str = ""
    needs_review: bool = False
    reviewed_by: str | None = None
