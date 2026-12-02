"""Problem statements: what the agent is told, and the check that it does not give the fix away.

Two writers, one rule: **a writer never sees the fix.** It gets the commit message and the
hidden tests (which define the required behaviour and interface), never `task.patch`.
The leak check then confirms it, independently, by looking for identifiers and strings that
only exist in the fix.
"""

from __future__ import annotations

import json
import re
import subprocess
from abc import ABC, abstractmethod
from dataclasses import dataclass

from forge import patches

INTERFACE_LIMIT = 8
TRAILER = re.compile(r"^(?:[A-Z][A-Za-z-]+-[Bb]y|Change-Id|Fixes|Refs|Closes):.*$", re.MULTILINE)


def strip_trailers(body: str) -> str:
    """Drop git trailers (Co-Authored-By, Signed-off-by, ...): they are metadata, not the issue."""
    return TRAILER.sub("", body).strip()


@dataclass(frozen=True, slots=True)
class StatementInput:
    subject: str
    body: str
    test_patch: str
    interface: list[str]  # names the hidden tests call that the fix introduces


def interface_names(patch: str, test_patch: str) -> list[str]:
    """Names the tests depend on *and* the fix creates: they must be in the statement,
    otherwise a correct solution with a different name fails (an unfair, underspecified task)."""
    tested = patches.identifiers("\n".join(patches.added_lines(test_patch)))
    created = patches.identifiers("\n".join(patches.added_lines(patch))) - patches.identifiers(
        "\n".join(patches.removed_lines(patch))
    )
    return sorted(tested & created)[:INTERFACE_LIMIT]


def leaked_tokens(statement: str, patch: str, test_patch: str) -> list[str]:
    """Identifiers and string literals that exist only in the fix and appear in the statement."""
    known = test_patch + "\n" + "\n".join(patches.removed_lines(patch))
    secret = patches.introduced_identifiers(patch, known) | patches.introduced_strings(patch, known)
    return sorted(
        tok for tok in secret if re.search(rf"(?<![\w]){re.escape(tok)}(?![\w])", statement)
    )


class StatementWriter(ABC):
    name: str

    @abstractmethod
    def write(self, inp: StatementInput) -> str: ...


class CommitMessageWriter(StatementWriter):
    """Deterministic and free: the commit message, plus the interface the tests rely on."""

    name = "commit"

    def write(self, inp: StatementInput) -> str:
        parts = [inp.subject.strip().rstrip(".") + "."]
        if body := strip_trailers(inp.body):
            parts.append(body)
        if inp.interface:
            names = ", ".join(f"`{n}`" for n in inp.interface)
            parts.append(f"The tests that check this change use: {names}.")
        return "\n\n".join(parts)


PROMPT = """You write the issue text for a coding benchmark task.
A developer will receive ONLY your text and the repository as it was BEFORE the change.
Hidden tests will then check their work.

Write a short GitHub-style issue (60-160 words) that describes the observable problem or
the missing behaviour, as a user or maintainer would report it.
Rules:
- Describe behaviour, not implementation. Never describe how to fix it.
- You MUST mention these names, because the hidden tests call them: {interface}
- No code from the tests, no test names, no file names of the fix.
- Output only the issue text.

Commit message of the real change:
{subject}
{body}

Hidden tests (diff), to understand the expected behaviour:
{tests}
"""


class ClaudeWriter(StatementWriter):
    """Asks Claude Code (headless) for an issue-style statement. Costs a few cents per task."""

    name = "claude"

    def __init__(
        self, model: str = "haiku", timeout: float = 180.0, max_test_chars: int = 12000
    ) -> None:
        self.model = model
        self.timeout = timeout
        self.max_test_chars = max_test_chars

    def write(self, inp: StatementInput) -> str:
        prompt = PROMPT.format(
            interface=", ".join(inp.interface) or "(none)",
            subject=inp.subject,
            body=strip_trailers(inp.body),
            tests=inp.test_patch[: self.max_test_chars],
        )
        proc = subprocess.run(
            ["claude", "-p", prompt, "--model", self.model, "--output-format", "json",
             "--max-turns", "1", "--tools", "", "--setting-sources", "project",
             "--strict-mcp-config", "--no-session-persistence"],
            capture_output=True,
            text=True,
            timeout=self.timeout,
            check=False,
        )  # fmt: skip
        if proc.returncode != 0:
            raise RuntimeError(f"claude statement writer failed: {proc.stderr.strip()[:300]}")
        text = str(json.loads(proc.stdout).get("result", "")).strip()
        if not text:
            raise RuntimeError("claude statement writer returned an empty statement")
        return text


def get(name: str) -> StatementWriter:
    if name == "commit":
        return CommitMessageWriter()
    if name.startswith("claude"):
        _, _, model = name.partition(":")
        return ClaudeWriter(model=model or "haiku")
    raise ValueError(f"unknown statement writer {name!r}; use 'commit' or 'claude[:model]'")
