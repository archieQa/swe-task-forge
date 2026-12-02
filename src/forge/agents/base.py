"""The agent interface. An agent receives a workspace at the base commit (no hidden tests,
no history) and the problem statement, and edits files in place. The pipeline, not the
agent, reads the resulting diff, so every agent is graded the same way."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from forge.models import Task
from forge.workspace import Workspace

PROMPT = """You are working in a checkout of the repository `{repo}`.
Resolve the issue below by editing the source code in this directory.

Rules:
- Change source files only. Do not add, edit or delete tests: hidden tests will grade your work.
- Keep the change minimal and in the style of the surrounding code.
- When you are done, stop. Do not explain the change.

<issue>
{statement}
</issue>
"""


class AgentUnavailableError(RuntimeError):
    """The agent cannot run at all (not installed, not logged in). Not any task's fault."""


@dataclass(frozen=True, slots=True)
class AgentResult:
    exit_code: int = 0
    timed_out: bool = False
    cost_usd: float = 0.0
    log_tail: str = ""


class Agent(ABC):
    name: str

    @abstractmethod
    def solve(self, task: Task, ws: Workspace, timeout: float) -> AgentResult:
        """Edit `ws.root` to resolve `task.problem_statement`."""

    @staticmethod
    def prompt(task: Task) -> str:
        return PROMPT.format(repo=task.repo, statement=task.problem_statement)
