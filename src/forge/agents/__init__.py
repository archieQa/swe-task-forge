"""Agent registry. Spec strings: `gold`, `noop`, `claude-code[:model]`, `codex[:model]`."""

from __future__ import annotations

from forge.agents.base import Agent, AgentResult, AgentUnavailableError
from forge.agents.cli import ClaudeCode, Codex
from forge.agents.reference import GoldAgent, NoopAgent


def get(spec: str) -> Agent:
    kind, _, model = spec.partition(":")
    if kind == "gold":
        return GoldAgent()
    if kind == "noop":
        return NoopAgent()
    if kind == "claude-code":
        return ClaudeCode(model=model or "sonnet")
    if kind == "codex":
        return Codex(model=model)
    raise ValueError(
        f"unknown agent {spec!r}; use gold, noop, claude-code[:model] or codex[:model]"
    )


__all__ = [
    "Agent",
    "AgentResult",
    "AgentUnavailableError",
    "ClaudeCode",
    "Codex",
    "GoldAgent",
    "NoopAgent",
    "get",
]
