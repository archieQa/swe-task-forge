from __future__ import annotations

from forge.sandbox.base import ExecResult, Sandbox
from forge.sandbox.docker import DockerSandbox
from forge.sandbox.local import LocalSandbox


def get(name: str, network: bool = False) -> Sandbox:
    if name == "local":
        return LocalSandbox()
    if name == "docker":
        return DockerSandbox(network=network)
    raise ValueError(f"unknown sandbox {name!r}; use 'local' or 'docker'")


__all__ = ["DockerSandbox", "ExecResult", "LocalSandbox", "Sandbox", "get"]
