from __future__ import annotations

import textwrap

from forge import mutate
from tests.conftest import PATCH

TWO_FILES = textwrap.dedent(
    """\
    diff --git a/a.py b/a.py
    --- a/a.py
    +++ b/a.py
    @@ -1,2 +1,2 @@
    -x = 1
    +x = 2
    @@ -10,2 +10,4 @@
     y = 1
    +z = 3
    +w = 4
    diff --git a/b.py b/b.py
    --- a/b.py
    +++ b/b.py
    @@ -1,1 +1,1 @@
    -q = 0
    +q = 1
    """
)


def test_flip_operator_changes_one_added_line() -> None:
    m = mutate.flip_operator(PATCH)
    assert m is not None
    assert m.name == "flip:>="
    assert "+    return age < 18" in m.patch
    assert "-    return age > 18" in m.patch  # removed lines are untouched


def test_flip_operator_skips_comments() -> None:
    assert mutate.flip_operator("@@ -1 +1 @@\n+# a == b\n") is None


def test_drop_line_prefers_a_line_that_does_something() -> None:
    m = mutate.drop_line(PATCH)
    assert m is not None
    assert "+    return age >= 18" not in m.patch


def test_drop_hunk_drops_the_largest_hunk_and_keeps_others() -> None:
    m = mutate.drop_hunk(TWO_FILES)
    assert m is not None
    assert "+z = 3" not in m.patch
    assert "+x = 2" in m.patch and "+q = 1" in m.patch


def test_drop_hunk_removes_file_headers_left_without_hunks() -> None:
    patch = (
        TWO_FILES.split("diff --git a/b.py")[0]
        + "diff --git a/b.py b/b.py\n--- a/b.py\n+++ b/b.py\n@@ -1 +1,3 @@\n+1\n+2\n+3\n"
    )
    m = mutate.drop_hunk(patch)
    assert m is not None
    assert "b.py" not in m.patch


def test_single_hunk_has_no_drop_hunk_mutant() -> None:
    assert mutate.drop_hunk(PATCH) is None


def test_mutants_are_distinct_and_limited() -> None:
    found = mutate.mutants(TWO_FILES, limit=2)
    assert len(found) == 2
    assert all(m.patch != TWO_FILES for m in found)
    assert mutate.mutants("") == []
