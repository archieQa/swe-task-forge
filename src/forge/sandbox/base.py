"""Where test commands run. The pipeline only depends on this interface, so the same task
can be validated on a laptop (`LocalSandbox`) and graded in isolation (`DockerSandbox`)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class ExecResult:
    exit_code: int
    output: str
    seconds: float
    timed_out: bool = False

    def tail(self, chars: int = 4000) -> str:
        return self.output[-chars:]


class Sandbox(ABC):
    name: str

    @abstractmethod
    def run(
        self, workspace: Path, argv: list[str], cwd: str, timeout: float, language: str
    ) -> ExecResult:
        """Run `argv` inside `workspace/cwd` and return its combined stdout + stderr."""
