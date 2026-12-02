"""Go modules tested with `go test -json`.

Test ids are `<package dir>::<TestName>` with the package dir relative to the *repository*
root, so ids stay stable whether go.mod sits at the root or in a sub-directory.
"""

from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath

from forge.languages.base import Language, TestCommand
from forge.models import TestStatus

ACTION = {"pass": TestStatus.PASSED, "fail": TestStatus.FAILED, "skip": TestStatus.SKIPPED}
MODULE_LINE = re.compile(r"^module\s+(\S+)", re.MULTILINE)


class Go(Language):
    name = "go"
    source_suffixes = (".go",)
    env_error_patterns = (
        re.compile(r"cannot find module providing package \S+"),
        re.compile(r"missing go\.sum entry for module providing package \S+"),
        re.compile(r"go: go\.mod requires go >= \S+"),
        re.compile(r"dial tcp [^\n]*(?:connection refused|i/o timeout|no such host)"),
        re.compile(r"server selection error[^\n]*"),
    )

    def is_test_file(self, path: str) -> bool:
        p = PurePosixPath(path)
        return p.name.endswith("_test.go") or "testdata" in p.parts

    @staticmethod
    def module_dir(root: Path, test_files: list[str]) -> str:
        """Directory (relative to `root`) of the go.mod that owns the first test file."""
        probe = PurePosixPath(test_files[0]) if test_files else PurePosixPath("x")
        for parent in [probe.parent, *probe.parent.parents]:
            if (root / parent / "go.mod").exists():
                return str(parent)
        return "."

    def command(self, root: Path, test_files: list[str]) -> TestCommand:
        mod = PurePosixPath(self.module_dir(root, test_files))
        pkgs = sorted({PurePosixPath(f).parent for f in test_files})
        targets = []
        for pkg in pkgs:
            rel = pkg.relative_to(mod) if pkg.is_relative_to(mod) else pkg
            targets.append("./" + str(rel) if str(rel) != "." else ".")
        return TestCommand(argv=["go", "test", "-json", "-count=1", *targets], cwd=str(mod))

    def test_files_for(self, test_ids: list[str]) -> list[str]:
        # An id carries its package dir; any file path inside that dir selects the package.
        return sorted({f"{t.split('::', 1)[0]}/_pkg_test.go" for t in test_ids})

    def parse(self, output: str, root: Path, cmd: TestCommand) -> dict[str, TestStatus]:
        module = _module_path(root / cmd.cwd)
        statuses: dict[str, TestStatus] = {}
        for line in output.splitlines():
            if not line.startswith("{"):
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            test, action = event.get("Test"), event.get("Action")
            if not test or "/" in test or action not in ACTION:
                continue  # package-level events and subtests fold into their parent test
            pkg_dir = _relative_package(event.get("Package", ""), module)
            repo_dir = PurePosixPath(cmd.cwd) / pkg_dir
            statuses[f"{repo_dir}::{test}"] = ACTION[action]
        return statuses


def _module_path(mod_dir: Path) -> str:
    go_mod = mod_dir / "go.mod"
    if go_mod.exists() and (m := MODULE_LINE.search(go_mod.read_text(encoding="utf-8"))):
        return m.group(1)
    return ""


def _relative_package(pkg: str, module: str) -> str:
    if not module or pkg == module:
        return "."
    return pkg.removeprefix(module + "/")
