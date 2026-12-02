"""Stage 1 · find commits that are good raw material for a task.

A good candidate changes source code *and* tests in the same commit (the tests encode the
behaviour the fix adds), is small enough for one agent session, and is not a merge,
a formatting sweep or a dependency bump.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from forge import git, languages
from forge.models import Candidate

SKIP_SUBJECT_WORDS = ("merge", "bump", "format", "lint", "rename", "revert", "wip")


@dataclass(frozen=True, slots=True)
class MineFilters:
    max_lines: int = 400
    max_src_files: int = 6
    min_src_lines: int = 3
    limit: int | None = None


def mine(repo: Path, filters: MineFilters | None = None) -> list[Candidate]:
    f = filters or MineFilters()
    repo = repo.resolve()
    found: list[Candidate] = []
    for commit in git.commits(repo, limit=f.limit):
        if len(commit.parents) != 1:
            continue  # root commits have no "before"; merges have no single "before"
        if any(w in commit.subject.lower().split()[:2] for w in SKIP_SUBJECT_WORDS):
            continue
        parent = commit.parents[0]
        paths = git.changed_files(repo, parent, commit.sha)
        lang = languages.detect(paths)
        if lang is None:
            continue
        tests = [p for p in paths if lang.owns(p) and lang.is_test_file(p)]
        src = [p for p in paths if lang.is_source_file(p)]
        if not tests or not src or len(src) > f.max_src_files:
            continue
        lines = git.numstat(repo, parent, commit.sha)
        if lines > f.max_lines or lines < f.min_src_lines:
            continue
        found.append(
            Candidate(
                repo=repo.name,
                repo_path=str(repo),
                commit=commit.sha,
                parent=parent,
                subject=commit.subject,
                body=commit.body,
                authored_at=commit.authored_at,
                language=lang.name,
                src_files=src,
                test_files=tests,
                lines_changed=lines,
            )
        )
    return found
