from __future__ import annotations

from forge.validate import touched_tests

TEST_PATCH = """\
diff --git a/engine/api/x_test.go b/engine/api/x_test.go
--- a/engine/api/x_test.go
+++ b/engine/api/x_test.go
@@ -10,2 +10,6 @@ func TestExisting(t *testing.T) {
     ok(t)
 }
+
+func TestNewThing(t *testing.T) {
+    NewThing()
+}
"""


def test_touched_tests_use_changed_lines_and_hunk_headers() -> None:
    ids = {"engine/api::TestNewThing", "engine/api::TestExisting", "engine/api::TestOther"}
    assert touched_tests(TEST_PATCH, ids) == {
        "engine/api::TestNewThing",
        "engine/api::TestExisting",
    }


def test_touched_tests_match_whole_names() -> None:
    assert touched_tests(TEST_PATCH, {"engine/api::TestNew"}) == set()
