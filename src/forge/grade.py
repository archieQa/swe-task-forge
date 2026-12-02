"""Stage 5 · grade an agent's patch exactly the way the task was validated.

    base + agent patch + hidden tests → run FAIL_TO_PASS and PASS_TO_PASS

Resolved means: every FAIL_TO_PASS test now passes and no PASS_TO_PASS test broke. The
hidden tests are applied *after* the agent's patch, so an agent that edited them gets a
conflict instead of a free pass.
"""

from __future__ import annotations

from pathlib import Path

from forge import languages
from forge.models import AgentRun, GradeResult, Task
from forge.sandbox import Sandbox
from forge.testrun import run_tests
from forge.workspace import PatchApplyError, checkout


def grade(task: Task, run: AgentRun, sandbox: Sandbox, timeout: float) -> GradeResult:
    lang = languages.get(task.language)
    iid, agent = task.instance_id, run.agent
    with checkout(Path(task.repo_path), task.base_commit) as ws:
        try:
            ws.apply("agent patch", run.patch)
        except PatchApplyError as exc:
            return GradeResult(
                instance_id=iid, agent=agent, applied=False, apply_error=exc.detail[:500]
            )
        try:
            ws.apply("test_patch", task.test_patch)
        except PatchApplyError as exc:
            return GradeResult(
                instance_id=iid,
                agent=agent,
                applied=True,
                test_patch_conflict=True,
                apply_error=exc.detail[:500],
            )
        files = lang.test_files_for(task.FAIL_TO_PASS + task.PASS_TO_PASS)
        report = run_tests(ws, lang, sandbox, files, timeout)
    return GradeResult(
        instance_id=iid,
        agent=agent,
        applied=True,
        report=report,
        fail_to_pass_passed=[t for t in task.FAIL_TO_PASS if report.passed(t)],
        fail_to_pass_failed=[t for t in task.FAIL_TO_PASS if not report.passed(t)],
        pass_to_pass_failed=[t for t in task.PASS_TO_PASS if not report.passed(t)],
    )
