"""A small, explicit wrapper around the git CLI.

Only the handful of operations the pipeline needs, each one a single git command, so every
behaviour can be reproduced by hand from a terminal.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

FIELD_SEP = "\x1f"
RECORD_SEP = "\x1e"


class GitError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Commit:
    sha: str
    parents: tuple[str, ...]
    subject: str
    body: str
    authored_at: datetime


def run(repo: Path, *args: str, stdin: str | None = None, check: bool = True) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def commits(repo: Path, rev: str = "HEAD", limit: int | None = None) -> list[Commit]:
    """Commits reachable from `rev`, newest first."""
    fmt = FIELD_SEP.join(["%H", "%P", "%s", "%b", "%aI"]) + RECORD_SEP
    args = ["log", f"--format={fmt}", rev]
    if limit:
        args.insert(1, f"-n{limit}")
    out = run(repo, *args)
    result = []
    for raw in out.split(RECORD_SEP):
        record = raw.strip("\n")
        if not record:
            continue
        sha, parents, subject, body, date = record.split(FIELD_SEP)
        result.append(
            Commit(
                sha=sha,
                parents=tuple(parents.split()),
                subject=subject,
                body=body.strip(),
                authored_at=datetime.fromisoformat(date),
            )
        )
    return result


def changed_files(repo: Path, parent: str, commit: str) -> list[str]:
    out = run(repo, "diff", "--name-only", "--no-renames", parent, commit)
    return [line for line in out.splitlines() if line]


def numstat(repo: Path, parent: str, commit: str) -> int:
    """Total added + deleted lines (binary files count as 0)."""
    total = 0
    for line in run(repo, "diff", "--numstat", "--no-renames", parent, commit).splitlines():
        added, deleted, _ = line.split("\t", 2)
        if added != "-":
            total += int(added) + int(deleted)
    return total


def diff(repo: Path, parent: str, commit: str, paths: list[str]) -> str:
    if not paths:
        return ""
    return run(repo, "diff", "--no-renames", "--binary", parent, commit, "--", *paths)


def export_tree(repo: Path, commit: str, dest: Path) -> None:
    """Write the tree of `commit` into `dest` without any history.

    The agent must never see the future: a clone would contain the fixing commit, so the
    workspace is built from `git archive` and gets a brand-new one-commit history.
    """
    dest.mkdir(parents=True, exist_ok=True)
    archive = subprocess.run(
        ["git", "-C", str(repo), "archive", "--format=tar", commit],
        capture_output=True,
        check=False,
    )
    if archive.returncode != 0:
        raise GitError(f"git archive {commit} failed: {archive.stderr.decode().strip()}")
    subprocess.run(["tar", "-x", "-C", str(dest)], input=archive.stdout, check=True)


def init_snapshot(path: Path, message: str = "base") -> None:
    """Turn a plain directory into a repo with exactly one commit (used to diff agent edits)."""
    run(path, "init", "-q", "-b", "main")
    run(path, "-c", "user.name=forge", "-c", "user.email=forge@localhost", "add", "-A")
    run(
        path,
        "-c",
        "user.name=forge",
        "-c",
        "user.email=forge@localhost",
        "commit",
        "-q",
        "--allow-empty",
        "--no-verify",
        "-m",
        message,
    )


def apply(path: Path, patch: str) -> tuple[bool, str]:
    """Apply a unified diff to the work tree. Returns (ok, error message)."""
    if not patch.strip():
        return True, ""
    proc = subprocess.run(
        # --recount: trust the hunk bodies, not their headers, so mutated patches still apply
        ["git", "-C", str(path), "apply", "--recount", "--whitespace=nowarn", "-"],
        input=patch,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode == 0, proc.stderr.strip()


def worktree_diff(path: Path) -> str:
    """Everything changed in the work tree since the snapshot commit, new files included."""
    run(path, "add", "-A")
    return run(path, "diff", "--cached", "--binary", "HEAD")
