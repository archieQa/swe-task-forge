from __future__ import annotations

import json
import subprocess
from typing import Any

import pytest

from forge import statements
from forge.statements import ClaudeWriter, CommitMessageWriter, StatementInput
from tests.conftest import PATCH, TEST_PATCH


def test_interface_names_are_what_tests_call_and_the_fix_creates() -> None:
    assert statements.interface_names(PATCH, TEST_PATCH) == ["clamp_age"]


def test_leaked_tokens_flags_fix_only_names() -> None:
    patch = PATCH.replace("min(age, 130)", "min(age, AGE_CEILING)")
    assert statements.leaked_tokens("Use AGE_CEILING.", patch, TEST_PATCH) == ["AGE_CEILING"]
    assert statements.leaked_tokens("Tests use clamp_age.", patch, TEST_PATCH) == []
    assert (
        statements.leaked_tokens("NOT_AGE_CEILING_X", patch, TEST_PATCH) == []
    )  # whole tokens only


def test_strip_trailers() -> None:
    body = "Real text.\n\nCo-Authored-By: Bot <b@x.y>\nSigned-off-by: A <a@b.c>"
    assert statements.strip_trailers(body) == "Real text."


def test_commit_writer() -> None:
    inp = StatementInput(
        "Fix ages.", "Body.\n\nCo-Authored-By: X <x@y.z>", TEST_PATCH, ["clamp_age"]
    )
    text = CommitMessageWriter().write(inp)
    assert text == "Fix ages.\n\nBody.\n\nThe tests that check this change use: `clamp_age`."


def test_claude_writer_never_receives_the_fix(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake_run(argv: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        seen["prompt"] = argv[2]
        return subprocess.CompletedProcess(argv, 0, json.dumps({"result": "  An issue.  "}), "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    out = ClaudeWriter().write(StatementInput("Fix ages", "", TEST_PATCH, ["clamp_age"]))
    assert out == "An issue."
    assert "clamp_age" in seen["prompt"]
    assert "return age >= 18" not in seen["prompt"]  # the fix is never shown


@pytest.mark.parametrize(
    ("code", "stdout", "match"),
    [(1, "", "failed"), (0, json.dumps({"result": ""}), "empty")],
)
def test_claude_writer_errors(
    monkeypatch: pytest.MonkeyPatch, code: int, stdout: str, match: str
) -> None:
    monkeypatch.setattr(
        subprocess, "run", lambda argv, **_: subprocess.CompletedProcess(argv, code, stdout, "boom")
    )
    with pytest.raises(RuntimeError, match=match):
        ClaudeWriter().write(StatementInput("s", "", "", []))


def test_get_writer() -> None:
    assert isinstance(statements.get("commit"), CommitMessageWriter)
    writer = statements.get("claude:sonnet")
    assert isinstance(writer, ClaudeWriter)
    assert writer.model == "sonnet"
    with pytest.raises(ValueError, match="unknown statement writer"):
        statements.get("magic")
