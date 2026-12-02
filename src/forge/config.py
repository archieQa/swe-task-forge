"""Settings and the on-disk layout of a forge run. One `Paths` object names every file the
pipeline reads or writes, so stages never guess where the previous one put its output."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    test_timeout: float = 900.0
    agent_timeout: float = 1200.0
    budget_usd: float = 15.0
    mutants: int = 3
    reruns: int = 1

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            test_timeout=float(os.environ.get("FORGE_TEST_TIMEOUT", cls.test_timeout)),
            agent_timeout=float(os.environ.get("FORGE_AGENT_TIMEOUT", cls.agent_timeout)),
            budget_usd=float(os.environ.get("FORGE_BUDGET_USD", cls.budget_usd)),
            mutants=int(os.environ.get("FORGE_MUTANTS", cls.mutants)),
            reruns=int(os.environ.get("FORGE_RERUNS", cls.reruns)),
        )


@dataclass(frozen=True, slots=True)
class Paths:
    root: Path

    @property
    def candidates(self) -> Path:
        return self.root / "candidates.jsonl"

    @property
    def tasks(self) -> Path:
        return self.root / "tasks.jsonl"

    @property
    def build_log(self) -> Path:
        return self.root / "build_log.jsonl"

    @property
    def validated(self) -> Path:
        return self.root / "validated.jsonl"

    def runs(self, agent: str) -> Path:
        return self.root / "runs" / f"{_safe(agent)}.jsonl"

    def grades(self, agent: str) -> Path:
        return self.root / "grades" / f"{_safe(agent)}.jsonl"

    @property
    def verdicts(self) -> Path:
        return self.root / "verdicts.jsonl"

    @property
    def reviews(self) -> Path:
        return self.root / "reviews.jsonl"

    @property
    def summary(self) -> Path:
        return self.root / "summary.json"


def _safe(name: str) -> str:
    return name.replace(":", "_").replace("/", "_")
