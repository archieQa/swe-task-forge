"""Two control agents that every benchmark needs before a real agent's number means anything.

- `gold` applies the reference fix: it must score 100%, or the harness is broken.
- `noop` changes nothing: it must score 0%, or some task passes without any work.
"""

from __future__ import annotations

from forge import git
from forge.agents.base import Agent, AgentResult
from forge.models import Task
from forge.workspace import Workspace


class GoldAgent(Agent):
    name = "gold"

    def solve(self, task: Task, ws: Workspace, timeout: float) -> AgentResult:
        ok, err = git.apply(ws.root, task.patch)
        return AgentResult(exit_code=0 if ok else 1, log_tail=err)


class NoopAgent(Agent):
    name = "noop"

    def solve(self, task: Task, ws: Workspace, timeout: float) -> AgentResult:
        return AgentResult()
