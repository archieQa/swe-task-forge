from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from forge.sandbox import DockerSandbox


def _docker_up() -> bool:
    if not shutil.which("docker"):
        return False
    return subprocess.run(["docker", "info"], capture_output=True, check=False).returncode == 0


pytestmark = [
    pytest.mark.docker,
    pytest.mark.skipif(not _docker_up(), reason="Docker daemon not running"),
]


def test_container_has_no_network(tmp_path: Path) -> None:
    code = "import socket; socket.create_connection(('1.1.1.1', 53), timeout=3)"
    res = DockerSandbox().run(tmp_path, ["python", "-c", code], ".", 120, "python")
    assert res.exit_code != 0


def test_container_sees_the_workspace(tmp_path: Path) -> None:
    (tmp_path / "hello.txt").write_text("hi")
    res = DockerSandbox().run(tmp_path, ["cat", "hello.txt"], ".", 120, "python")
    assert res.exit_code == 0 and "hi" in res.output
