"""Stage 2 · turn a candidate commit into a task.

The commit's diff is split in two: tests go to `test_patch` (hidden from the agent, used to
grade), everything else to `patch` (the reference solution). The secret gate runs before
anything is written, and every decision is logged with its reason.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from forge import git, languages, secrets
from forge.models import Candidate, Task
from forge.statements import StatementInput, StatementWriter, interface_names, leaked_tokens


class BuildDecision(BaseModel):
    instance_id: str
    kept: bool
    reason: str


def instance_id(c: Candidate) -> str:
    return f"{c.repo}__{c.commit[:10]}"


def build(
    c: Candidate, writer: StatementWriter, max_leaks: int = 0
) -> tuple[Task | None, BuildDecision]:
    iid = instance_id(c)
    repo = Path(c.repo_path)
    lang = languages.get(c.language)
    paths = git.changed_files(repo, c.parent, c.commit)
    test_paths = [p for p in paths if lang.is_test_file(p)]
    other_paths = [p for p in paths if p not in test_paths]
    test_patch = git.diff(repo, c.parent, c.commit, test_paths)
    patch = git.diff(repo, c.parent, c.commit, other_paths)

    if found := secrets.scan(patch + "\n" + test_patch):
        return None, BuildDecision(
            instance_id=iid, kept=False, reason=f"secret gate: {', '.join(found)}"
        )

    inp = StatementInput(
        subject=c.subject,
        body=c.body,
        test_patch=test_patch,
        interface=interface_names(patch, test_patch),
    )
    try:
        statement = writer.write(inp)
    except (RuntimeError, OSError) as exc:
        return None, BuildDecision(instance_id=iid, kept=False, reason=f"statement writer: {exc}")

    leaks = leaked_tokens(statement, patch, test_patch)
    if len(leaks) > max_leaks:
        return None, BuildDecision(
            instance_id=iid, kept=False, reason=f"statement leaks the fix: {', '.join(leaks[:5])}"
        )

    task = Task(
        instance_id=iid,
        repo=c.repo,
        repo_path=c.repo_path,
        language=c.language,
        base_commit=c.parent,
        patch=patch,
        test_patch=test_patch,
        problem_statement=statement,
        statement_source=writer.name,
        leaked_tokens=leaks,
        created_at=datetime.now(UTC),
    )
    return task, BuildDecision(instance_id=iid, kept=True, reason="built")
