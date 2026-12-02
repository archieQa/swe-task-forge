"""Run tests in a throwaway container: fresh filesystem, no network, capped CPU and memory.

This is the backend to grade agent patches with: an agent's code is untrusted, and a
container makes "it works on my machine" impossible. Dependency caches are named volumes,
so only the first run of a repository pays for downloads.
"""

from __future__ import annotations

import subprocess
import time
import uuid
from pathlib import Path

from forge.sandbox.base import ExecResult, Sandbox

IMAGES = {
    "python": "ghcr.io/astral-sh/uv:python3.12-bookworm-slim",
    "go": "golang:1.25-bookworm",
}
CACHES = {
    "python": ["forge-uv-cache:/root/.cache/uv"],
    "go": ["forge-go-mod:/go/pkg/mod", "forge-go-build:/root/.cache/go-build"],
}


class DockerSandbox(Sandbox):
    name = "docker"

    def __init__(self, network: bool = False, cpus: str = "2", memory: str = "4g") -> None:
        self.network = network
        self.cpus = cpus
        self.memory = memory

    def command(
        self, workspace: Path, argv: list[str], cwd: str, language: str, name: str
    ) -> list[str]:
        cmd = [
            "docker", "run", "--rm", "--name", name,
            "--cpus", self.cpus, "--memory", self.memory,
            "--network", "bridge" if self.network else "none",
            "-v", f"{workspace.resolve()}:/work",
            "-w", f"/work/{cwd}".rstrip("/."),
            "-e", "GOFLAGS=-mod=mod", "-e", "UV_LINK_MODE=copy",
        ]  # fmt: skip
        for volume in CACHES.get(language, []):
            cmd += ["-v", volume]
        return [*cmd, IMAGES[language], *argv]

    def run(
        self, workspace: Path, argv: list[str], cwd: str, timeout: float, language: str
    ) -> ExecResult:
        name = f"forge-{uuid.uuid4().hex[:12]}"
        start = time.monotonic()
        try:
            proc = subprocess.run(
                self.command(workspace, argv, cwd, language, name),
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout,
                check=False,
            )
            return ExecResult(proc.returncode, proc.stdout + proc.stderr, time.monotonic() - start)
        except subprocess.TimeoutExpired as exc:
            subprocess.run(["docker", "kill", name], capture_output=True, check=False)
            out = (
                (exc.stdout or b"").decode(errors="replace")
                if isinstance(exc.stdout, bytes)
                else (exc.stdout or "")
            )
            return ExecResult(-9, out, time.monotonic() - start, timed_out=True)
