"""One place that turns "run these tests in this workspace" into a `TestReport`."""

from __future__ import annotations

from forge.languages import Language
from forge.models import TestReport
from forge.sandbox import Sandbox
from forge.workspace import Workspace


def run_tests(
    ws: Workspace, lang: Language, sandbox: Sandbox, test_files: list[str], timeout: float
) -> TestReport:
    cmd = lang.command(ws.root, test_files)
    result = sandbox.run(ws.root, cmd.argv, cmd.cwd, timeout, lang.name)
    return TestReport(
        statuses=lang.parse(result.output, ws.root, cmd),
        exit_code=result.exit_code,
        timed_out=result.timed_out,
        output_tail=result.tail(),
    )
