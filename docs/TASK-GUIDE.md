# What makes a good task

A task is a promise: *"if you fix the problem described here, these tests will pass, and if you don't, they won't."* This guide covers the three properties that keep that promise and how forge checks each one.

## 1. Fair: the solver can actually know what to do

**The problem statement describes behaviour, never the fix.**

| Good | Leaks the fix |
|---|---|
| "An 18-year-old is refused; 18 should count as an adult." | "Change `age > 18` to `age >= 18` in `is_adult`." |
| "Searching for `a.b` matches `axb` too." | "Escape the query with `regexp.QuoteMeta`." |
| "Upserting a new company overwrites its first-seen date." | "Use `$setOnInsert` for `first_seen`." |

**But the statement must name what the tests call.** If the hidden tests call `clamp_age(...)` and the fix is the thing that creates `clamp_age`, the solver can't guess that name. forge computes these *interface names* (identifiers the tests use that the fix adds) and adds them to the statement: *"The tests that check this change use: `clamp_age`."* If a statement leaves one out and an agent fails on exactly that name, triage blames the **grader**, not the agent.

How forge checks it:
- Statement writers never receive the patch, only the commit message and the hidden tests.
- `leaked_tokens` independently lists every code-shaped identifier (`snake_case`, `camelCase`, `PascalCase` with two or more words, `pkg.Member`, `CONSTANT_CASE`) and every string literal that exists only in the fix. Interface names are exempt. A statement with more than `--max-leaks` (default 0) is dropped.
- Plain words are never counted as leaks. "account" or "Registry" appear in any issue text, and counting them dropped every task in the first version of the check.
- Commit trailers (`Co-Authored-By:`, `Signed-off-by:`, `Change-Id:`) are stripped.

## 2. Reproducible: same input, same verdict

- The hidden tests must **fail without the fix** (at least one FAIL_TO_PASS test) and **pass with it**.
- A reference run is repeated (`FORGE_RERUNS`). A test that changes status between identical runs is flaky and removed; a task left with no F2P test is dropped.
- Failures caused by the environment (a missing module, a package that can't be found) are labelled `environment` during grading, and a validation run that can't pass anything with the real fix is dropped as an environment problem.
- **Collateral failures are not F2P.** When the tests call a function that doesn't exist yet, the package fails to compile (Go) or import (Python), and every old test fails along with the new ones. A test the test patch never touches, which passes at the base commit on its own, is moved back to PASS_TO_PASS.

## 3. Strict: a wrong fix fails

A task whose tests also pass a *half-done* fix will score wrong agent patches as right. forge measures this directly with **mutants**, near-miss versions of the real fix:

| Mutant | Simulates |
|---|---|
| `flip_operator` | an off-by-one or inverted condition (`>=` → `<`, `&&` → `\|\|`) |
| `drop_line` | a fix missing one line |
| `drop_hunk` | a fix that only handles one of several places |

**Grader strength** is the share of mutants the F2P tests reject. It's reported per task (see `assets/strictness.png`) and not used as a filter, so a reader can see which tasks to trust.

## Checklist for a task you hand-write or review

- [ ] The statement describes observable behaviour and would make sense as a GitHub issue
- [ ] It names every function or type the tests call that the fix introduces, and nothing else from the fix
- [ ] It contains no file paths, code lines or string literals from the fix
- [ ] At least one test fails at the base commit *because of the bug* (not only a compile or import break)
- [ ] Grader strength is reviewed; below 50% means the tests should be tightened upstream
- [ ] Nothing in either patch is a credential (the secret gate passed)
