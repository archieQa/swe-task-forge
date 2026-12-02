"""Shared fixtures. `toy_repo` builds a real git repository with a planted bug and its fix, so
integration tests exercise real git, real patches and a real pytest run end to end."""

from __future__ import annotations

import os
import subprocess
import textwrap
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest

from forge.mine import mine
from forge.models import AgentRun, Candidate, GradeResult, Task, TestReport, TestStatus, Validation

GIT_ENV = {
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}


def _git(repo: Path, *args: str) -> str:
    env = {**os.environ, **GIT_ENV}
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True, env=env
    ).stdout.strip()


def _write(repo: Path, files: dict[str, str]) -> None:
    for rel, content in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(content).lstrip(), encoding="utf-8")


Commit = Callable[[str, dict[str, str]], str]


@pytest.fixture
def make_repo(tmp_path: Path) -> Callable[[str], tuple[Path, Commit]]:
    def factory(name: str = "toy") -> tuple[Path, Commit]:
        repo = tmp_path / name
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")

        def commit(message: str, files: dict[str, str]) -> str:
            _write(repo, files)
            _git(repo, "add", "-A")
            _git(repo, "commit", "-q", "-m", message)
            return _git(repo, "rev-parse", "HEAD")

        return repo, commit

    return factory


BASE_FILES = {
    "pyproject.toml": """
        [project]
        name = "toy"
        version = "0.0.0"
        [tool.pytest.ini_options]
        pythonpath = ["."]
    """,
    "toy/__init__.py": "",
    "toy/calc.py": """
        def add(a, b):
            return a + b


        def is_adult(age):
            return age > 18
    """,
    "tests/test_calc.py": """
        from toy.calc import add


        def test_add():
            assert add(2, 3) == 5
    """,
}

FIX_FILES = {
    "toy/calc.py": """
        def add(a, b):
            return a + b


        def is_adult(age):
            return age >= 18


        def clamp_age(age):
            return max(0, min(age, 130))
    """,
    "tests/test_calc.py": """
        from toy.calc import add, clamp_age, is_adult


        def test_add():
            assert add(2, 3) == 5


        def test_eighteen_is_adult():
            assert is_adult(18)
            assert not is_adult(17)


        def test_clamp_age():
            assert clamp_age(-4) == 0
            assert clamp_age(200) == 130
    """,
}


@pytest.fixture
def toy_repo(make_repo: Callable[[str], tuple[Path, Commit]]) -> tuple[Path, str, str]:
    """(repo, base sha, fix sha): the fix makes 18 an adult and adds `clamp_age`."""
    repo, commit = make_repo("toy")
    base = commit("Initial calculator", BASE_FILES)
    commit("Update readme", {"README.md": "# toy\n"})  # no tests: never a candidate
    fix = commit(
        "Treat 18-year-olds as adults\n\n"
        "An 18-year-old was refused.\n\n"
        "Co-Authored-By: Bot <b@x.y>",
        FIX_FILES,
    )
    return repo, base, fix


# ── factories for unit tests ────────────────────────────────────────────────────────────

PATCH = textwrap.dedent(
    """\
    diff --git a/toy/calc.py b/toy/calc.py
    --- a/toy/calc.py
    +++ b/toy/calc.py
    @@ -5,2 +5,6 @@
     def is_adult(age):
    -    return age > 18
    +    return age >= 18
    +
    +
    +def clamp_age(age):
    +    return max(0, min(age, 130))
    """
)

TEST_PATCH = textwrap.dedent(
    """\
    diff --git a/tests/test_calc.py b/tests/test_calc.py
    --- a/tests/test_calc.py
    +++ b/tests/test_calc.py
    @@ -1,3 +1,5 @@
    -from toy.calc import add
    +from toy.calc import add, clamp_age, is_adult
     def test_add():
         assert add(2, 3) == 5
    +def test_clamp_age():
    +    assert clamp_age(-4) == 0
    """
)


@pytest.fixture
def task() -> Task:
    return Task(
        instance_id="toy__abc",
        repo="toy",
        repo_path="/nonexistent",
        language="python",
        base_commit="abc",
        patch=PATCH,
        test_patch=TEST_PATCH,
        problem_statement="An 18-year-old is refused. Tests use `clamp_age`.",
        statement_source="commit",
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        FAIL_TO_PASS=["tests/test_calc.py::test_clamp_age"],
        PASS_TO_PASS=["tests/test_calc.py::test_add"],
        validation=Validation(
            valid=True,
            reason="valid",
            fail_to_pass=["tests/test_calc.py::test_clamp_age"],
            pass_to_pass=["tests/test_calc.py::test_add"],
            mutants_total=2,
            mutants_killed=2,
        ),
    )


@pytest.fixture
def make_run() -> Callable[..., AgentRun]:
    def factory(patch: str = "diff", **kw: object) -> AgentRun:
        data: dict[str, object] = {
            "instance_id": "toy__abc",
            "agent": "a",
            "patch": patch,
            "seconds": 1.0,
        }
        data.update(kw)
        return AgentRun.model_validate(data)

    return factory


@pytest.fixture
def make_grade() -> Callable[..., GradeResult]:
    def factory(output: str = "", timed_out: bool = False, **kw: object) -> GradeResult:
        data: dict[str, object] = {
            "instance_id": "toy__abc",
            "agent": "a",
            "applied": True,
            "report": TestReport(
                statuses={"tests/test_calc.py::test_add": TestStatus.PASSED},
                timed_out=timed_out,
                output_tail=output,
            ),
        }
        data.update(kw)
        return GradeResult.model_validate(data)

    return factory


@pytest.fixture
def candidate(toy_repo: tuple[Path, str, str]) -> Candidate:
    repo, _, _ = toy_repo
    (found,) = mine(repo)
    return found
