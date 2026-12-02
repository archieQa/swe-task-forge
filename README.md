# swe-task-forge

**Turn real commits into SWE-bench-style coding tasks, prove each one is fair and strict, and when an attempt fails, say whether the agent, the environment or the grader is to blame.**

[![ci](https://github.com/archieQa/swe-task-forge/actions/workflows/ci.yml/badge.svg)](https://github.com/archieQa/swe-task-forge/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.12%20%7C%203.13-3776ab)
![coverage](https://img.shields.io/badge/coverage-96%25-1a7f37)
![types](https://img.shields.io/badge/mypy-strict-1f2328)

<!-- forge:headline:start -->
**8 validated tasks** from 1 of my repositories · hidden tests reject **77%** of near-miss fixes · **5** problem statements caught leaking the fix · controls: real fix passes **8/8**, empty patch **0/8**.
<!-- forge:headline:end -->

<sub>That line is written by `forge report --readme README.md` from `data/summary.json`. It is never typed by hand.</sub>

---

## The problem

Coding agents are scored on benchmarks built from real pull requests. You roll the repo back to before the PR, give the agent a description of the problem, and grade its patch with the PR's own tests. Running the agent is the easy part. **Most wrong benchmark numbers come from wrong tasks:**

| How a task goes wrong | What it does to the score | What forge does about it |
|---|---|---|
| The problem statement **leaks the fix** (names the new function, quotes the new code) | The agent copies instead of solving: inflated score | The leak check drops any statement that contains code names or strings that exist only in the fix |
| The tests **already pass** without the fix | Every agent "solves" it | Validation requires at least one FAIL_TO_PASS test |
| The tests are **loose**: a half-done fix passes too | Wrong patches are scored as right | Mutation testing: near-miss versions of the real fix must be rejected; the share rejected is the task's *grader strength* |
| The **environment** breaks (missing dependency, timeout) | Agent blamed for infrastructure | Triage labels it `environment`, with the log line as evidence |
| The tests call a function the statement **never mentions** | The agent can't know the name: unfair | The statement must list the names the tests call; triage blames the `grader` when one is missing |
| A **compile break** makes every test in a package "fail" before the fix | A one-line fix "checks" 240 tests and has no regression guard | Collateral failures are moved back to PASS_TO_PASS (see [Findings](docs/FINDINGS.md)) |
| **Flaky** tests | Random pass/fail | Every reference run is repeated; tests that change status are removed |

forge is the pipeline that catches all of this, end to end, on my own repositories.

## Results

![funnel](assets/funnel.png)

![strictness](assets/strictness.png)

![outcomes](assets/outcomes.png)

- **15 commits → 10 tasks → 8 validated.** 5 were dropped because the statement leaked the fix: `regexp.QuoteMeta`, `$setOnInsert`, `$lookup`, `alt_name` and `name:en` were all in the text. 2 more were dropped because nothing in their tests failed without the fix.
- **Controls behave:** the real fix (`gold`) passes 8/8 and an empty patch (`noop`) passes 0/8. If either control fails, the task is broken, not the agent.
- **Test strictness varies a lot**, from 33% to 100% of near-miss fixes rejected. A task at 33% would also accept many wrong agent patches; this is the number to read before trusting a score on it.
- **All numbers here cost $0.** The pipeline supports Claude Code and Codex as agents (tested with fakes), but this repo's published runs use only the free controls.

## Quickstart

```bash
git clone https://github.com/archieQa/swe-task-forge && cd swe-task-forge
uv sync                 # Python 3.12+, installs forge and the dev tools
./scripts/run.sh        # builds a tiny demo repo and runs every stage (~20 s, free)
```

On your own repositories:

```bash
uv run forge pipeline ~/code/my-repo ~/code/other-repo -d data
```

Requirements: [`uv`](https://docs.astral.sh/uv/), `git`, and the toolchain of the mined language (`go` for Go repos). `gitleaks` is used if installed. Docker is optional (`-s docker`).

## Usage

Every stage reads the previous stage's file and writes its own, so you can rerun, inspect or replace any single stage.

![forge --help](docs/img/help.svg)

| Stage | Command | Reads → writes | What it does |
|---|---|---|---|
| 1 | `forge mine REPO…` | git history → `candidates.jsonl` | Commits that change source **and** tests, small enough to be a task (≤400 lines, ≤6 source files). Skips merges, bumps, reverts, formatting |
| 2 | `forge build` | → `tasks.jsonl`, `build_log.jsonl` | Splits each commit into the fix (`patch`) and the hidden tests (`test_patch`), writes the problem statement, runs the secret gate and the leak check |
| 3 | `forge validate [-j N]` | → `validated.jsonl` | FAIL_TO_PASS / PASS_TO_PASS discovery, collateral and flakiness filtering, mutation testing |
| 4 | `forge run -a gold -a noop` | → `runs/<agent>.jsonl` | Each agent attempts every valid task in a fresh, history-free workspace. Resumes where it stopped |
| 5 | `forge grade [-j N]` | → `grades/<agent>.jsonl` | Applies the agent's patch plus the hidden tests and runs them |
| 6 | `forge triage` | → `verdicts.jsonl` | Labels every outcome as `none` / `agent` / `environment` / `grader`, with evidence |
| 7 | `forge report [--readme README.md]` | → `summary.json`, `assets/*.png` | Numbers, charts and the headline above |
| | `forge show ID` | | Prints one task: statement, tests, validation |
| | `forge pipeline REPO…` | | Stages 1–7 in order |

![forge triage](docs/img/triage.svg)

**Agents** (`-a`): `gold` (the real fix, which must pass), `noop` (no change, which must fail), `claude-code[:model]`, `codex[:model]`. The last two call paid model APIs. They are behind a budget guard (`--budget`, `FORGE_BUDGET_USD`) and stop cleanly with exit code 3 when the CLI isn't logged in.

**Statement writers** (`build --writer`): `commit` (free; the commit subject and body minus trailers, plus the names the tests call) or `claude[:model]`, which writes the statement from the commit message and the hidden tests and never sees the fix.

**Human review:** put corrected verdicts in `data/reviews.jsonl`. `triage` lets them override the rules, and anything marked `needs_review` is listed for a person to check.

**Settings** come from env vars: `FORGE_TEST_TIMEOUT` (900 s), `FORGE_AGENT_TIMEOUT` (1200 s), `FORGE_MUTANTS` (3), `FORGE_RERUNS` (1), `FORGE_BUDGET_USD` (15).

## How it works

```mermaid
flowchart LR
    R[(git history)] -->|mine| C[candidates]
    C -->|build| G{secret gate<br/>leak check}
    G -- drop --> L[build_log]
    G -- keep --> T[tasks]
    T -->|validate| V{F2P exists?<br/>not flaky?}
    V -- drop --> L2[reason logged]
    V -- valid --> M[mutation testing<br/>= grader strength]
    M --> VT[validated tasks]
    VT -->|run| A[agent patches]
    A -->|grade| GR[test results]
    GR -->|triage| VD[verdicts:<br/>agent · environment · grader]
    VD -->|report| S[summary.json · charts · README]
```

### Validation: proving a task is fair before any agent sees it

```mermaid
sequenceDiagram
    participant F as forge validate
    participant W as fresh workspace<br/>(git archive, no history)
    participant S as sandbox (local / docker)
    F->>W: base + hidden tests
    W->>S: run tests  →  A
    F->>W: base + hidden tests + real fix
    W->>S: run tests  →  B
    Note over F: FAIL_TO_PASS = pass in B, not in A<br/>PASS_TO_PASS = pass in both
    F->>W: base alone (only if some F2P test was never touched)
    W->>S: run tests  →  collateral failures move back to P2P
    F->>W: base + hidden tests + real fix (again)
    W->>S: any test that changed status is flaky → removed
    loop each mutant of the fix
        F->>W: base + hidden tests + mutant
        W->>S: must FAIL at least one F2P test
    end
    Note over F: grader strength = mutants rejected / mutants applied
```

### Triage: whose failure is it?

An ordered list of small rules. The first rule that matches wins, and rules the machine can't be sure about flag the verdict for human review.

```mermaid
flowchart TD
    S[graded attempt] --> R{F2P pass and<br/>no regression?}
    R -- yes --> OK[none · resolved]
    R -- no --> N{empty patch?}
    N -- timed out --> AT[agent · timeout]
    N -- crashed --> EC[environment · agent-crashed ⚑]
    N -- yes --> NP[agent · no-patch]
    N -- no --> D{patch applies?<br/>hidden tests intact?}
    D -- no --> BD[agent · bad diff]
    D -- yes --> E{test timeout or<br/>env error in log?}
    E -- yes --> EN[environment ⚑]
    E -- no --> RG{P2P broke?}
    RG -- yes --> REG[agent · regression]
    RG -- no --> U{tests call a name the<br/>statement never gives?}
    U -- yes --> GU[grader · underspecified ⚑]
    U -- no --> WF[agent · wrong fix]
```

⚑ = `needs_review`. The full design is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), and what makes a fair task is in [docs/TASK-GUIDE.md](docs/TASK-GUIDE.md).

## Design in one screen

```text
src/forge/
├── cli.py              typer CLI: one command per stage
├── models.py           frozen pydantic models: Candidate, Task (SWE-bench fields), Validation, AgentRun, GradeResult, Verdict
├── config.py           Settings (FORGE_* env) and Paths (one file per stage)
├── jsonl.py            typed JSONL read/write/append
├── git.py              every git call: commits, diffs, export_tree (git archive), snapshot, apply
├── patches.py          unified-diff reading: files, added/removed lines, code-shaped identifiers
├── workspace.py        checkout(): a throwaway, history-free work tree
├── mine.py             stage 1
├── build.py            stage 2 (+ secrets.py, statements.py)
├── validate.py         stage 3 (+ mutate.py, testrun.py)
├── run.py              stage 4: budget guard, resumable
├── grade.py            stage 5
├── triage.py           stage 6: ordered rule list
├── report.py           stage 7: summary, charts, README headline
├── languages/          Language ABC → python.py (pytest), golang.py (go test -json)
├── sandbox/            Sandbox ABC → local.py (scrubbed env, process-group kill), docker.py (no network, CPU/mem caps)
└── agents/             Agent ABC → reference.py (gold, noop), cli.py (Claude Code, Codex)
```

Three extension points, each a single class: a **Language**, a **Sandbox** and an **Agent**. Adding TypeScript means writing one `Language` subclass; adding an agent means writing one `argv()` method.

## Security model

- **The fix can't leak to the agent.** Workspaces are built with `git archive`, so there's no `.git` and no history to `git log` through. The agent sees a one-commit snapshot of the base.
- **The agent's tools are limited.** Claude Code runs with file tools only (no shell), project settings only, no MCP servers and no session persistence. The repo checks that its argv stays that way.
- **Secrets never reach test processes.** The local sandbox passes an allow-list of env vars (no API keys, no cloud credentials). The Docker sandbox adds `--network none` and CPU/memory caps.
- **Secrets never reach the dataset.** Every patch goes through gitleaks plus a built-in pattern list before a task is written. Only rule ids are logged, never values.
- **Stage files stay local.** They contain source code of the mined repositories, so `data/**/*.jsonl` is gitignored and only `summary.json` is published.

## Testing

Run the tests the way CI does:

```bash
make check          # ruff format + lint, mypy --strict on src and tests, pytest with an 85% coverage gate
make test-fast      # unit tests only, ~2 s
make test-docker    # container sandbox tests (needs Docker)
```

- **97 tests, 96% branch coverage.** Unit tests cover every module. Integration tests build a real git repository with a planted bug and run real git, real patches and real pytest through all seven stages, including the CLI.
- **CI** (GitHub Actions): lint, strict typecheck, a test matrix (Python 3.12 and 3.13 on Ubuntu, plus macOS once public), the Docker sandbox suite, and a gitleaks scan of the full history.
- **pre-commit** runs the same ruff, mypy and gitleaks checks locally (`make install`).
- Tests that need something missing (a Docker daemon, gitleaks) are skipped with a reason, never silently passed.

## Docs

- [ARCHITECTURE.md](docs/ARCHITECTURE.md): system design, data model, module map, sandbox and failure taxonomy
- [TASK-GUIDE.md](docs/TASK-GUIDE.md): what makes a task fair, reproducible and strict
- [FINDINGS.md](docs/FINDINGS.md): what the pipeline caught in real tasks
- [DECISIONS.md](docs/DECISIONS.md): every real design choice, with what was rejected
- [CHANGELOG.md](CHANGELOG.md): what changed and when

## Roadmap

- [x] Miner, task builder, validation with mutation testing, triage, report
- [x] Agent adapters for Claude Code and Codex (tested with fakes; published numbers use the free controls)
- [ ] TypeScript `Language` and more source repositories (≥ 3 repos, ≥ 25 tasks)
- [ ] Docker-sandbox runs of the full dataset

See [CHANGELOG.md](CHANGELOG.md) for what changed and when.

## License

MIT © Luars Qamo
