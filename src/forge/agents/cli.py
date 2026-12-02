"""Coding agents driven through their command-line interfaces.

The agent runs on the host, inside a throwaway workspace, with file tools only (read,
search, edit). It cannot run shell commands, so it cannot execute code from the repo or
touch anything outside the workspace. That is a deliberate trade: weaker agents, a safe
laptop. Grading always happens in the sandbox, never here.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
from abc import abstractmethod

from forge.agents.base import Agent, AgentResult, AgentUnavailableError
from forge.models import Task
from forge.workspace import Workspace

FILE_TOOLS = ("Read", "Edit", "Write", "Glob", "Grep")
UNAVAILABLE = re.compile(r"authenticat|log ?in|credit balance|rate limit|quota", re.IGNORECASE)


class CliAgent(Agent):
    @abstractmethod
    def argv(self, prompt: str) -> list[str]: ...

    def env(self) -> dict[str, str]:
        return dict(os.environ)

    def interpret(self, returncode: int, stdout: str, stderr: str) -> AgentResult:
        """Turn the finished process into a result. Raise AgentUnavailableError when the
        CLI itself cannot work (not logged in, quota), so no task is blamed for it."""
        return AgentResult(exit_code=returncode, log_tail=(stderr or stdout)[-2000:])

    def solve(self, task: Task, ws: Workspace, timeout: float) -> AgentResult:
        argv = self.argv(self.prompt(task))
        try:
            proc = subprocess.Popen(
                argv,
                cwd=ws.root,
                env=self.env(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                errors="replace",
                start_new_session=True,
            )
        except FileNotFoundError as exc:
            raise AgentUnavailableError(f"{argv[0]!r} is not installed or not on PATH") from exc
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            out, err = proc.communicate()
            return AgentResult(exit_code=-9, timed_out=True, log_tail=(err or "")[-2000:])
        return self.interpret(proc.returncode, out or "", err or "")


class ClaudeCode(CliAgent):
    """Claude Code in headless mode (`claude -p`).

    Runs isolated from the user's own setup: no user settings or hooks, no MCP servers, no
    saved session. With ANTHROPIC_API_KEY set it uses `--bare`, which also skips CLAUDE.md
    discovery; without a key it uses the logged-in account.
    """

    def __init__(
        self, model: str = "sonnet", max_turns: int = 40, max_budget_usd: float = 2.0
    ) -> None:
        self.model = model
        self.max_turns = max_turns
        self.max_budget_usd = max_budget_usd
        self.name = f"claude-code:{model}"

    def argv(self, prompt: str) -> list[str]:
        argv = [
            "claude", "-p", prompt,
            "--model", self.model,
            "--output-format", "json",
            "--max-turns", str(self.max_turns),
            "--max-budget-usd", str(self.max_budget_usd),
            "--permission-mode", "acceptEdits",
            "--allowedTools", *FILE_TOOLS,
            "--setting-sources", "project",
            "--strict-mcp-config",
            "--no-session-persistence",
        ]  # fmt: skip
        if os.environ.get("ANTHROPIC_API_KEY"):
            argv.append("--bare")
        return argv

    def interpret(self, returncode: int, stdout: str, stderr: str) -> AgentResult:
        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError:
            return AgentResult(exit_code=returncode or 1, log_tail=(stderr or stdout)[-2000:])
        result = str(payload.get("result", ""))
        if payload.get("is_error") and UNAVAILABLE.search(result):
            raise AgentUnavailableError(f"claude: {result}")
        return AgentResult(
            exit_code=1 if payload.get("is_error") else returncode,
            cost_usd=float(payload.get("total_cost_usd") or 0.0),
            log_tail=result[-2000:],
        )


class Codex(CliAgent):
    """OpenAI Codex CLI (`codex exec`), sandboxed to writing inside the workspace."""

    def __init__(self, model: str = "") -> None:
        self.model = model
        self.name = f"codex:{model}" if model else "codex"

    def argv(self, prompt: str) -> list[str]:
        argv = ["codex", "exec", "--sandbox", "workspace-write", "--skip-git-repo-check"]
        if self.model:
            argv += ["--model", self.model]
        return [*argv, prompt]
