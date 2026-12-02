"""Stage 4 · let an agent attempt each validated task and capture its patch.

The agent works in a workspace at the base commit with no hidden tests and no history.
Afterwards the pipeline reads the diff itself, so an agent cannot report a patch it did
not make. A budget guard stops the stage before spending more than allowed.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

from forge import git
from forge.agents import Agent
from forge.models import AgentRun, Task
from forge.workspace import checkout


class BudgetExceededError(RuntimeError):
    pass


def attempt(agent: Agent, task: Task, timeout: float) -> AgentRun:
    with checkout(Path(task.repo_path), task.base_commit, snapshot=True) as ws:
        start = time.monotonic()
        result = agent.solve(task, ws, timeout)
        seconds = time.monotonic() - start
        patch = git.worktree_diff(ws.root)
    return AgentRun(
        instance_id=task.instance_id,
        agent=agent.name,
        patch=patch,
        seconds=round(seconds, 2),
        cost_usd=round(result.cost_usd, 4),
        exit_code=result.exit_code,
        timed_out=result.timed_out,
        log_tail=result.log_tail,
    )


def run_all(
    agent: Agent,
    tasks: Iterable[Task],
    *,
    timeout: float,
    budget_usd: float,
    spent_usd: float = 0.0,
    on_done: Callable[[AgentRun], None] | None = None,
) -> Iterator[AgentRun]:
    """Attempt tasks in order; raise BudgetExceededError *before* a task once the budget is used."""
    spent = spent_usd
    for task in tasks:
        if spent >= budget_usd:
            raise BudgetExceededError(
                f"spent ${spent:.2f} of ${budget_usd:.2f}; stopping before {task.instance_id}"
            )
        run = attempt(agent, task, timeout)
        spent += run.cost_usd
        if on_done:
            on_done(run)
        yield run
