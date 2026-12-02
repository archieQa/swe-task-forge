from __future__ import annotations

import pytest

from forge import patches
from tests.conftest import PATCH, TEST_PATCH


def test_files_and_lines() -> None:
    assert patches.files(PATCH) == ["toy/calc.py"]
    assert "    return age >= 18" in patches.added_lines(PATCH)
    assert patches.removed_lines(PATCH) == ["    return age > 18"]


@pytest.mark.parametrize("empty", ["", "   \n"])
def test_empty_patch(empty: str) -> None:
    assert patches.files(empty) == []
    assert patches.added_lines(empty) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("clamp_age(x)", {"clamp_age"}),
        ("regexp.QuoteMeta(s)", {"regexp.QuoteMeta", "QuoteMeta"}),
        ("setOnInsert and MAX_RETRIES", {"setOnInsert", "MAX_RETRIES"}),
        ("account Registry delivery", set()),  # plain words are prose, not code
        ("abc a_b", set()),  # too short
    ],
)
def test_identifiers_are_code_shaped(text: str, expected: set[str]) -> None:
    assert patches.identifiers(text) == expected


def test_introduced_identifiers_ignore_known_text_and_comments() -> None:
    patch = PATCH.replace("+\n+\n+def clamp_age", "+# uses old_helper\n+\n+def clamp_age").replace(
        "max(0, min(age, 130))", "max_age_cap(age)"
    )
    found = patches.introduced_identifiers(patch, TEST_PATCH)
    assert "max_age_cap" in found
    assert "clamp_age" not in found  # appears in the tests: legitimately known
    assert "old_helper" not in found  # only in a comment


def test_introduced_strings() -> None:
    patch = PATCH.replace(
        "+    return max(0, min(age, 130))", '+    raise ValueError("age out of range")'
    )
    assert patches.introduced_strings(patch, "") == {"age out of range"}
    assert patches.introduced_strings(patch, 'msg = "age out of range"') == set()


def test_hunk_headers() -> None:
    assert patches.hunk_headers("") == []
    assert patches.hunk_headers(PATCH) == [""]
    with_header = PATCH.replace("@@ -5,2 +5,6 @@", "@@ -5,2 +5,6 @@ def add(a, b):")
    assert patches.hunk_headers(with_header) == ["def add(a, b):"]
