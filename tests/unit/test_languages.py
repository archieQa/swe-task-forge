from __future__ import annotations

import json
from pathlib import Path

import pytest

from forge import languages
from forge.languages import TestCommand
from forge.languages.golang import Go
from forge.languages.python import Python
from forge.models import TestStatus

PY = Python()
GO = Go()


@pytest.mark.parametrize(
    ("path", "is_test"),
    [
        ("tests/test_calc.py", True),
        ("pkg/calc_test.py", True),
        ("conftest.py", True),
        ("test/helpers.py", True),
        ("toy/calc.py", False),
        ("tests/data.json", False),
    ],
)
def test_python_test_files(path: str, is_test: bool) -> None:
    assert PY.is_test_file(path) is is_test


def test_python_command_uses_uv_when_locked(tmp_path: Path) -> None:
    assert PY.command(tmp_path, ["tests/a.py"]).argv[:3] == ["python", "-m", "pytest"]
    (tmp_path / "uv.lock").write_text("")
    cmd = PY.command(tmp_path, ["tests/a.py"])
    assert cmd.argv[:4] == ["uv", "run", "--frozen", "--quiet"]
    assert cmd.argv[-1] == "tests/a.py"
    assert "-rA" in cmd.argv


def test_python_parse_summary(tmp_path: Path) -> None:
    out = (
        "PASSED tests/test_a.py::test_one\n"
        "FAILED tests/test_a.py::test_two - assert 1 == 2\n"
        "ERROR tests/test_a.py::test_three - fixture missing\n"
        "XFAIL tests/test_a.py::test_four\n"
        "ERROR tests/test_b.py\n"  # collection error: no node id
    )
    got = PY.parse(out, tmp_path, TestCommand(argv=[]))
    assert got == {
        "tests/test_a.py::test_one": TestStatus.PASSED,
        "tests/test_a.py::test_two": TestStatus.FAILED,
        "tests/test_a.py::test_three": TestStatus.ERROR,
        "tests/test_a.py::test_four": TestStatus.SKIPPED,
    }


def test_python_env_error() -> None:
    assert PY.looks_like_env_error("ModuleNotFoundError: No module named 'httpx'")
    assert PY.looks_like_env_error("AssertionError: 1 != 2") is None


def test_go_test_files() -> None:
    assert GO.is_test_file("engine/store_test.go")
    assert GO.is_test_file("engine/testdata/x.json")
    assert not GO.is_test_file("engine/store.go")


def test_go_command_from_nested_module(tmp_path: Path) -> None:
    (tmp_path / "engine").mkdir()
    (tmp_path / "engine" / "go.mod").write_text("module example.com/engine\n")
    cmd = GO.command(tmp_path, ["engine/store_test.go", "engine/api/h_test.go"])
    assert cmd.cwd == "engine"
    assert cmd.argv == ["go", "test", "-json", "-count=1", ".", "./api"]


def test_go_command_without_go_mod_runs_from_root(tmp_path: Path) -> None:
    assert GO.command(tmp_path, ["pkg/a_test.go"]) == TestCommand(
        argv=["go", "test", "-json", "-count=1", "./pkg"], cwd="."
    )


def test_go_parse_maps_packages_to_repo_dirs(tmp_path: Path) -> None:
    (tmp_path / "engine").mkdir()
    (tmp_path / "engine" / "go.mod").write_text("module example.com/engine\n")
    events = [
        {"Action": "pass", "Package": "example.com/engine", "Test": "TestRoot"},
        {"Action": "fail", "Package": "example.com/engine/api", "Test": "TestHandler"},
        {"Action": "pass", "Package": "example.com/engine/api", "Test": "TestHandler/sub"},
        {"Action": "skip", "Package": "example.com/engine/api", "Test": "TestSlow"},
        {"Action": "fail", "Package": "example.com/engine/api"},  # package-level
        {"Action": "output", "Package": "example.com/engine/api", "Test": "TestHandler"},
    ]
    out = "go: downloading x\n" + "\n".join(json.dumps(e) for e in events) + "\n{broken json\n"
    got = GO.parse(out, tmp_path, TestCommand(argv=[], cwd="engine"))
    assert got == {
        "engine::TestRoot": TestStatus.PASSED,
        "engine/api::TestHandler": TestStatus.FAILED,
        "engine/api::TestSlow": TestStatus.SKIPPED,
    }


def test_go_test_files_for_ids_select_packages() -> None:
    assert GO.test_files_for(["engine/api::TestA", "engine/api::TestB"]) == [
        "engine/api/_pkg_test.go"
    ]
    assert PY.test_files_for(["tests/a.py::t1", "tests/a.py::t2"]) == ["tests/a.py"]


def test_registry() -> None:
    assert languages.get("go").name == "go"
    with pytest.raises(ValueError, match="unknown language"):
        languages.get("cobol")
    assert languages.detect(["a.go", "a_test.go"]) is languages.get("go")
    assert languages.detect(["tests/test_a.py", "a.py"]) is languages.get("python")
    assert languages.detect(["README.md"]) is None
