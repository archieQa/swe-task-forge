from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from forge import agents
from forge.agents import AgentUnavailableError, ClaudeCode, Codex, GoldAgent, NoopAgent
from forge.agents.cli import CliAgent
from forge.models import Task
from forge.workspace import Workspace


def test_registry() -> None:
    assert isinstance(agents.get("gold"), GoldAgent)
    assert isinstance(agents.get("noop"), NoopAgent)
    assert agents.get("claude-code").name == "claude-code:sonnet"
    assert agents.get("claude-code:haiku").name == "claude-code:haiku"
    assert agents.get("codex:o4").name == "codex:o4"
    assert agents.get("codex").name == "codex"
    with pytest.raises(ValueError, match="unknown agent"):
        agents.get("devin")


def test_prompt_contains_statement_not_fix(task: Task) -> None:
    prompt = GoldAgent.prompt(task)
    assert task.problem_statement in prompt
    assert "age >= 18" not in prompt


def test_claude_code_runs_isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    argv = ClaudeCode(model="haiku").argv("do it")
    for flag in ("--strict-mcp-config", "--no-session-persistence", "--setting-sources"):
        assert flag in argv
    assert "Bash" not in argv  # file tools only
    assert "--bare" not in argv
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    assert "--bare" in ClaudeCode().argv("do it")


def test_claude_code_interprets_json() -> None:
    agent = ClaudeCode()
    ok = agent.interpret(0, json.dumps({"result": "done", "total_cost_usd": 0.42}), "")
    assert (ok.exit_code, ok.cost_usd, ok.log_tail) == (0, 0.42, "done")
    failed = agent.interpret(0, json.dumps({"is_error": True, "result": "tool error"}), "")
    assert failed.exit_code == 1
    garbage = agent.interpret(0, "not json", "trace")
    assert (garbage.exit_code, garbage.log_tail) == (1, "trace")
    with pytest.raises(AgentUnavailableError, match="authenticate"):
        agent.interpret(1, json.dumps({"is_error": True, "result": "Failed to authenticate"}), "")


def test_codex_argv() -> None:
    assert Codex(model="o4").argv("p") == [
        "codex", "exec", "--sandbox", "workspace-write", "--skip-git-repo-check", "--model", "o4", "p"
    ]  # fmt: skip


class Script(CliAgent):
    """A CLI agent whose command is a Python one-liner, to exercise the process handling."""

    name = "script"

    def __init__(self, code: str) -> None:
        self.code = code

    def argv(self, prompt: str) -> list[str]:
        return [sys.executable, "-c", self.code]


def test_cli_agent_edits_files_and_reports(task: Task, tmp_path: Path) -> None:
    result = Script("open('new.txt','w').write('x'); print('ok')").solve(
        task, Workspace(tmp_path), timeout=30
    )
    assert result.exit_code == 0
    assert result.log_tail.strip() == "ok"
    assert (tmp_path / "new.txt").read_text() == "x"


def test_cli_agent_timeout(task: Task, tmp_path: Path) -> None:
    result = Script("import time; time.sleep(30)").solve(task, Workspace(tmp_path), timeout=0.5)
    assert result.timed_out
    assert result.exit_code == -9


def test_missing_binary_is_unavailable(task: Task, tmp_path: Path) -> None:
    class Missing(Script):
        def argv(self, prompt: str) -> list[str]:
            return ["definitely-not-a-real-binary-xyz"]

    with pytest.raises(AgentUnavailableError, match="not installed"):
        Missing("").solve(task, Workspace(tmp_path), timeout=5)
