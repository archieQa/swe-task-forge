from __future__ import annotations

import sys
from pathlib import Path

import pytest

from forge import sandbox
from forge.sandbox import DockerSandbox, LocalSandbox
from forge.sandbox.local import scrubbed_env


def test_local_runs_and_captures_output(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    res = LocalSandbox().run(
        tmp_path, [sys.executable, "-c", "import os; print(os.getcwd())"], "sub", 30, "python"
    )
    assert res.exit_code == 0
    assert res.output.strip().endswith("sub")
    assert not res.timed_out


def test_local_timeout_kills_the_process(tmp_path: Path) -> None:
    res = LocalSandbox().run(
        tmp_path, [sys.executable, "-c", "import time; time.sleep(30)"], ".", 0.5, "python"
    )
    assert res.timed_out
    assert res.exit_code == -9
    assert res.seconds < 10


def test_secrets_never_reach_the_test_process(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-leak")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "nope")
    env = scrubbed_env()
    assert "ANTHROPIC_API_KEY" not in env and "AWS_SECRET_ACCESS_KEY" not in env
    assert "PATH" in env
    res = LocalSandbox().run(
        tmp_path,
        [sys.executable, "-c", "import os; print(os.environ.get('ANTHROPIC_API_KEY'))"],
        ".",
        30,
        "python",
    )
    assert res.output.strip() == "None"


def test_docker_command_is_isolated(tmp_path: Path) -> None:
    cmd = DockerSandbox().command(tmp_path, ["go", "test"], "engine", "go", "forge-x")
    assert cmd[:3] == ["docker", "run", "--rm"]
    assert cmd[cmd.index("--network") + 1] == "none"
    assert cmd[cmd.index("-w") + 1] == "/work/engine"
    assert "forge-go-mod:/go/pkg/mod" in cmd
    assert cmd[-3:] == ["golang:1.25-bookworm", "go", "test"]
    root = DockerSandbox(network=True).command(tmp_path, ["pytest"], ".", "python", "n")
    assert root[root.index("--network") + 1] == "bridge"
    assert root[root.index("-w") + 1] == "/work"


def test_registry() -> None:
    assert isinstance(sandbox.get("local"), LocalSandbox)
    assert isinstance(sandbox.get("docker"), DockerSandbox)
    with pytest.raises(ValueError, match="unknown sandbox"):
        sandbox.get("vm")
