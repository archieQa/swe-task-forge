"""Throwaway checkouts of a repository at one commit, with patches applied on top.

A workspace never contains git history from the source repository: it is exported with
`git archive` and given a single fresh commit, so nothing in it can reveal the fix.
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from forge import git


class PatchApplyError(RuntimeError):
    def __init__(self, which: str, detail: str) -> None:
        super().__init__(f"{which} did not apply: {detail}")
        self.which = which
        self.detail = detail


@dataclass
class Workspace:
    root: Path
    applied: list[str] = field(default_factory=list)

    def apply(self, name: str, patch: str) -> None:
        ok, err = git.apply(self.root, patch)
        if not ok:
            raise PatchApplyError(name, err)
        self.applied.append(name)


@contextmanager
def checkout(
    repo: Path, commit: str, *, snapshot: bool = False, keep: bool = False
) -> Iterator[Workspace]:
    """Yield a fresh work tree of `repo` at `commit`; deleted on exit unless `keep`.

    `snapshot=True` commits the tree into a new one-commit repo so that later edits (an
    agent's) can be read back with `git.worktree_diff`.
    """
    root = Path(tempfile.mkdtemp(prefix="forge-ws-"))
    try:
        git.export_tree(repo, commit, root)
        if snapshot:
            git.init_snapshot(root)
        else:
            git.run(root, "init", "-q")  # `git apply` needs a repo to resolve paths
        yield Workspace(root)
    finally:
        if not keep:
            shutil.rmtree(root, ignore_errors=True)
