"""What the pipeline needs to know about a language: which files are tests, how to run
them, and how to read the results. Adding a language means adding one class."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from forge.models import TestStatus


@dataclass(frozen=True, slots=True)
class TestCommand:
    __test__ = False  # not a pytest test class
    argv: list[str]
    cwd: str = "."  # relative to the workspace root


class Language(ABC):
    name: str
    source_suffixes: tuple[str, ...]
    #: Output patterns that mean "the environment is broken", not "the code is wrong".
    env_error_patterns: tuple[re.Pattern[str], ...] = ()

    @abstractmethod
    def is_test_file(self, path: str) -> bool: ...

    @abstractmethod
    def command(self, root: Path, test_files: list[str]) -> TestCommand:
        """The command that runs every test in `test_files` (or the packages holding them)."""

    @abstractmethod
    def parse(self, output: str, root: Path, cmd: TestCommand) -> dict[str, TestStatus]:
        """Map each test id found in the runner output to its status."""

    def owns(self, path: str) -> bool:
        return path.endswith(self.source_suffixes)

    def is_source_file(self, path: str) -> bool:
        return self.owns(path) and not self.is_test_file(path)

    def test_files_for(self, test_ids: list[str]) -> list[str]:
        """Files (or packages) to run so that every id in `test_ids` executes."""
        return sorted({t.split("::", 1)[0] for t in test_ids})

    def looks_like_env_error(self, output: str) -> str | None:
        for pattern in self.env_error_patterns:
            if m := pattern.search(output):
                return m.group(0)
        return None
