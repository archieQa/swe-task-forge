"""Run tests as a subprocess on this machine.

Fast and dependency-free, but not isolated: use it for building and validating tasks from
code you trust. Secrets are stripped from the environment and the whole process group is
killed on timeout.
"""

from __future__ import annotations

import os
import signal
import subprocess
import time
from pathlib import Path

from forge.sandbox.base import ExecResult, Sandbox

#: Environment variables a test runner legitimately needs. Everything else (API keys,
#: tokens, cloud credentials) is dropped before the command starts.
PASSTHROUGH = (
    "PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "TERM",
    "GOPATH", "GOMODCACHE", "GOCACHE", "GOFLAGS", "GOTOOLCHAIN", "GOPROXY",
    "UV_CACHE_DIR", "UV_PYTHON", "PYTHONDONTWRITEBYTECODE",
)  # fmt: skip


def scrubbed_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k in PASSTHROUGH}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.setdefault("GOFLAGS", "-mod=mod")
    return env


class LocalSandbox(Sandbox):
    name = "local"

    def run(
        self, workspace: Path, argv: list[str], cwd: str, timeout: float, language: str
    ) -> ExecResult:
        start = time.monotonic()
        proc = subprocess.Popen(
            argv,
            cwd=workspace / cwd,
            env=scrubbed_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            start_new_session=True,  # own process group, so a timeout kills the children too
        )
        try:
            out, _ = proc.communicate(timeout=timeout)
            return ExecResult(proc.returncode, out, time.monotonic() - start)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            out, _ = proc.communicate()
            return ExecResult(-9, out or "", time.monotonic() - start, timed_out=True)
