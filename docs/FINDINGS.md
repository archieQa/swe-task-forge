# Findings: what the pipeline caught in real tasks

These come from mining 15 commits of my own Go service (`pulse-engine`) on 2026-12-02. Each one is a way a benchmark task can be wrong that a quick read would miss.

## 1. A compile break makes 240 tests look like they check a one-line fix

**What happened.** Five tasks came out of the first validation with ~240 FAIL_TO_PASS tests and **zero** PASS_TO_PASS tests. Each fix was small.

**Why.** The hidden tests call a function the fix creates. Without the fix, the Go package doesn't compile, so `go test` reports *every* test in the package as failed, including 230+ tests that have nothing to do with the change. They pass after the fix, so the naive rule (`pass after ∧ fail before`) labels them all FAIL_TO_PASS.

**Why it matters.**
1. The task has no regression guard: an agent could break 200 unrelated tests and the grader would not notice, because those tests are "supposed" to be failing → passing.
2. Grader strength is inflated: any mutant that still compiles passes the collateral tests.

**Fix.** A FAIL_TO_PASS candidate that the test patch never touches (its name isn't in a changed line or hunk header) and that passes at the base commit with the base's own tests is collateral. It moves back to PASS_TO_PASS. That costs one extra test run, and only for tasks that have such candidates.

**Result.** F2P went from ~240 to **1–5** tests per task. Each task now has **~240 regression guards**.

## 2. A task that was only "valid" because of the compile break

**What happened.** After fix #1, task `76d51d4e67` was dropped: no FAIL_TO_PASS test left.

**Why.** The new tests for that change are *live* tests: their helper calls `t.Skip` when `PULSE_MONGO_URI` isn't set, so without a database they never run. Before fix #1, the task looked valid with 243 F2P tests and 67% grader strength, but every one of those was collateral. Nothing in the task tested the behaviour it described. **Any patch that just made the package compile would have "solved" it.**

**Lesson.** Check that F2P contains the tests the change added. A count of failing-then-passing tests isn't enough.

## 3. Five problem statements named the fix

The commit-message writer produced statements containing code that only exists in the fix. The leak check dropped them:

| Leaked from the fix | Kind |
|---|---|
| `regexp.QuoteMeta` | the standard-library call the fix adds |
| `$setOnInsert` | the MongoDB update operator the fix adds |
| `$lookup` | the aggregation stage the fix adds |
| `alt_name`, `name:en`, `delivery`, `takeaway` | string keys the fix starts reading |
| `"shared"` | a string literal the fix introduces |

Commit messages are written by someone who already knows the fix, so they leak it naturally. That's why statements need their own check.

## 4. Commit trailers inside problem statements

The first statements ended with `Co-Authored-By: …`. The trailer regex only knew `-by:` in lower case, so `Co-Authored-By` (capital B) got through. A unit test written for the stripping function found it.

## 5. Grader strength ranges from 33% to 100%

On the 8 valid tasks, the hidden tests reject 77% of near-miss fixes on average. 4 tasks reject all of them, and one rejects only 1 of 3. A coding-agent score on that last task means much less than a score on the others, and the per-task chart (`assets/strictness.png`) is there so nobody has to take the average on trust.
