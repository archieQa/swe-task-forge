# Decisions

One entry per real choice: the date, the decision, why, and what was rejected.

## 2026-12-02 · SWE-bench field names for `Task`
**Why:** any existing harness can read the tasks; reviewers already know the schema.
**Rejected:** a custom schema with nicer names.

## 2026-12-02 · One JSONL file per stage, no database
**Why:** every stage can be rerun, diffed and inspected with `jq`; `report` recomputes everything from files, so numbers are reproducible.
**Rejected:** SQLite (hides state, harder to review in a PR).

## 2026-12-02 · Workspaces from `git archive`, not `git worktree`
**Why:** a worktree shares the object store, so `git log --all` would show the fix commit to the agent. An archive has no history at all.
**Rejected:** `git clone --depth 1` (still a remote with refs), worktrees.

## 2026-12-02 · Leak check on code-shaped tokens only
**Why:** the first version counted every word in the fix that wasn't in the tests and dropped 15/15 tasks over words like "account". Code-shaped tokens (snake, camel, multi-word Pascal, qualified, constants) plus string literals catch real leaks (`regexp.QuoteMeta`, `$setOnInsert`) without false alarms.
**Rejected:** an LLM judge for leaks (costs money and isn't deterministic).

## 2026-12-02 · Grader strength by mutation, reported not filtered
**Why:** it measures directly whether wrong fixes pass. Filtering on it would hide weak tasks, so reporting it per task lets readers judge.
**Rejected:** a coverage-based strictness proxy (coverage says a line ran, not that a wrong value fails).

## 2026-12-02 · Collateral failures move to PASS_TO_PASS
**Why:** Go compile breaks made ~240 unrelated tests F2P with no regression guard (see FINDINGS #1). One extra run of the base commit, only when needed, separates real F2P from collateral.
**Rejected:** per-test `-run` filters in Go (still needs the package to compile, so it doesn't solve the problem).

## 2026-12-02 · Triage as an ordered rule list
**Why:** each rule is a ~5-line function that is testable alone, the order encodes priority (a timeout explains an empty patch before "no patch" does), and uncertain rules set `needs_review`.
**Rejected:** one big if/else (untestable), an ML classifier (no labelled data, not explainable).

## 2026-12-02 · Agent auth failures stop the run
**Why:** an expired login once produced "9 failed tasks" that were really one environment problem. `AgentUnavailableError` exits with code 3 and records nothing.
**Rejected:** recording each one as an environment failure.

## 2026-12-02 · Published numbers use only the free controls
**Why:** `gold` and `noop` prove every task works with no model spend; the paid agent adapters are supported and tested with fakes, so anyone with a key can run them.
**Rejected:** a budget-capped Claude/Codex run.

## 2026-12-02 · Secret gate = built-in patterns ∪ gitleaks
**Why:** gitleaks alone missed a synthetic AWS key (low entropy), and patterns alone miss a lot. The union means the gate is never weaker than either.
**Rejected:** gitleaks only when installed (a silent downgrade on machines without it).

## 2026-12-02 · Stage files gitignored, only summary.json published
**Why:** tasks contain source code of the mined repositories. The summary and charts carry every number without the code.
**Rejected:** committing the full dataset (decide per repository at publish time).
