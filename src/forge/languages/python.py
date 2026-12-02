"""Python projects tested with pytest. Test ids are pytest node ids: `tests/test_x.py::test_y`."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

from forge.languages.base import Language, TestCommand
from forge.models import TestStatus

# `pytest -rA` prints one summary line per test: "PASSED tests/test_a.py::test_b"
SUMMARY = re.compile(r"^(PASSED|FAILED|ERROR|XPASS|XFAIL) (\S+?)(?: - .*)?$", re.MULTILINE)
STATUS = {
    "PASSED": TestStatus.PASSED,
    "XPASS": TestStatus.PASSED,
    "XFAIL": TestStatus.SKIPPED,
    "FAILED": TestStatus.FAILED,
    "ERROR": TestStatus.ERROR,
}


class Python(Language):
    name = "python"
    source_suffixes = (".py",)
    env_error_patterns = (
        re.compile(r"ModuleNotFoundError: No module named '[^']+'"),
        re.compile(r"No solution found when resolving dependencies"),
        re.compile(r"error: Failed to (?:download|fetch|build) .+"),
        re.compile(r"command not found: pytest|No module named pytest"),
    )

    def is_test_file(self, path: str) -> bool:
        p = PurePosixPath(path)
        return p.suffix == ".py" and (
            p.name.startswith("test_")
            or p.name.endswith("_test.py")
            or p.name == "conftest.py"
            or any(part in {"tests", "test"} for part in p.parts[:-1])
        )

    def command(self, root: Path, test_files: list[str]) -> TestCommand:
        runner = (
            ["uv", "run", "--frozen", "--quiet", "pytest"]
            if (root / "uv.lock").exists()
            else ["python", "-m", "pytest"]
        )
        flags = ["-rA", "-q", "-p", "no:cacheprovider", "--no-header", "-o", "addopts="]
        return TestCommand(argv=[*runner, *flags, *test_files])

    def parse(self, output: str, root: Path, cmd: TestCommand) -> dict[str, TestStatus]:
        statuses: dict[str, TestStatus] = {}
        for word, node in SUMMARY.findall(output):
            if "::" in node:  # "ERROR tests/test_a.py" without :: is a collection error
                statuses[node] = STATUS[word]
        return statuses
