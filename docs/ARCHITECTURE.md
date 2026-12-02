# Architecture

This doc covers how swe-task-forge is built: the system design, the data model, how modules depend on each other, the sandbox and security model, and the failure taxonomy. For what the tool is *for*, start with the [README](../README.md).

## 1. Design goals

| Goal | Consequence in the design |
|---|---|
| **Every number is reproducible** | Stages are pure functions from one JSONL file to the next. `report` recomputes everything from files, nothing is cached in memory, and the README headline is generated |
| **A task is guilty until proven valid** | `validate` must show FAIL_TO_PASS, no flakiness and mutation resistance before an agent ever sees the task. A task that fails validation is dropped with a reason, never "repaired" by weakening its tests |
| **The fix can't reach the solver** | History-free workspaces, statement writers that never see the patch, a leak check that verifies this independently |
| **Blame is evidence-based** | Triage rules each cite the log line or test id behind the verdict, uncertain verdicts are flagged for review, and human reviews override |
| **Cheap by default** | The free controls (`gold`, `noop`) and the free statement writer are the defaults. Paid agents need an explicit `-a` and stop at a budget |
| **Small, swappable parts** | Three ABCs (`Language`, `Sandbox`, `Agent`) are the only extension points. Every other module is a few functions |

## 2. System context

```mermaid
flowchart LR
    U([operator]) -->|forge CLI| F[swe-task-forge]
    F -->|git log / diff / archive| G[(local git repos)]
    F -->|go test / pytest| T[test toolchains]
    F -->|docker run --network none| D[(Docker, optional)]
    F -.->|claude -p / codex exec<br/>only if asked, budget-capped| A[agent CLIs]
    F -->|gitleaks| S[secret scanner]
    F --> O[(data/*.jsonl<br/>summary.json · assets/*.png)]
```

## 3. Pipeline and data model

Each stage is a CLI command and a module. Each one reads the previous stage's file and writes its own (`config.Paths` names every file).

```mermaid
flowchart TB
    subgraph files [data/]
      c[candidates.jsonl] --> t[tasks.jsonl]
      t --> v[validated.jsonl]
      v --> r[runs/&lt;agent&gt;.jsonl]
      r --> g[grades/&lt;agent&gt;.jsonl]
      g --> vd[verdicts.jsonl]
      rv[reviews.jsonl] --> vd
      vd --> s[summary.json]
      bl[build_log.jsonl] --> s
    end
```

All records are **frozen pydantic v2 models** (`models.py`), so a stage can't mutate another stage's output:

```mermaid
classDiagram
    class Candidate {
      repo, repo_path, commit, parent
      subject, body, authored_at, language
      src_files, test_files, lines_changed
    }
    class Task {
      instance_id, repo, base_commit
      patch, test_patch, problem_statement
      FAIL_TO_PASS, PASS_TO_PASS
      statement_source, created_at
      validation: Validation
      with_validation(v) Task
    }
    class Validation {
      valid, reason
      fail_to_pass, pass_to_pass, flaky
      mutants_total, mutants_killed
      grader_strength (property)
    }
    class AgentRun {
      instance_id, agent, patch
      seconds, cost_usd, exit_code, timed_out, log_tail
    }
    class GradeResult {
      applied, test_patch_conflict
      fail_to_pass_passed/failed
      pass_to_pass_passed/failed
      report: TestReport
      resolved (property)
    }
    class Verdict {
      instance_id, agent
      blame: none|agent|environment|grader
      label, reason, evidence
      needs_review, reviewed_by
    }
    Candidate --> Task : build
    Task *-- Validation : validate
    Task --> AgentRun : run
    AgentRun --> GradeResult : grade
    GradeResult --> Verdict : triage
```

`Task` uses the **SWE-bench field names** (`instance_id, repo, base_commit, patch, test_patch, problem_statement, FAIL_TO_PASS, PASS_TO_PASS`), so existing harnesses can read the tasks.

## 4. Module map

```mermaid
flowchart TB
    cli --> mine & build & validate & run & grade & triage & report
    build --> secrets & statements & git & languages
    statements --> patches
    validate --> mutate & testrun & workspace & patches
    run --> agents & workspace & git
    grade --> workspace & testrun
    triage --> statements
    testrun --> languages & sandbox
    workspace --> git
    mine --> git & languages
    subgraph core [leaf modules]
      models
      jsonl
      config
      git
      patches
    end
```

Dependencies only point downward: the leaf modules import nothing from the stages, and no stage imports another stage except through files. This is what lets each stage be tested on its own.

| Module | Responsibility | Key functions |
|---|---|---|
| `git.py` | The only place that runs `git` | `commits`, `diff`, `export_tree` (archive into a dir), `init_snapshot`, `apply --recount`, `worktree_diff` |
| `patches.py` | Reading unified diffs | `files`, `added_lines`, `hunk_headers`, `identifiers` (code-shaped tokens only), `introduced_identifiers` |
| `workspace.py` | Throwaway work trees | `checkout(repo, commit, snapshot=)` context manager; `Workspace.apply` raises `PatchApplyError(which, detail)` |
| `mine.py` | Stage 1 | `mine(repo, MineFilters)` |
| `build.py` | Stage 2 | `build(candidate, writer, max_leaks)` → `(Task \| None, BuildDecision)` |
| `secrets.py` | Secret gate | `scan(text)` → rule ids; built-in patterns always, plus gitleaks when installed |
| `statements.py` | Problem statements | `interface_names`, `leaked_tokens`, `strip_trailers`, `CommitMessageWriter`, `ClaudeWriter` |
| `validate.py` | Stage 3 | `discover`, `collateral_failures`, `flaky_tests`, `grader_strength`, `validate` |
| `mutate.py` | Near-miss fixes | `flip_operator`, `drop_line`, `drop_hunk`, `mutants(patch, limit)` |
| `run.py` | Stage 4 | `attempt`, `run_all(…, budget_usd, on_done)` raises `BudgetExceededError` *before* a task |
| `grade.py` | Stage 5 | `grade(task, run, sandbox, timeout)` |
| `triage.py` | Stage 6 | `RULES` tuple, `classify`, `apply_reviews` |
| `report.py` | Stage 7 | `summarize`, `headline`, `update_readme`, `charts` |

## 5. Extension points

```mermaid
classDiagram
    class Language {
      <<abstract>>
      is_test_file(path)
      command(root, test_files) TestCommand
      parse(output, root, cmd) dict
      looks_like_env_error(output)
    }
    class Sandbox {
      <<abstract>>
      run(workspace, argv, cwd, timeout, language) ExecResult
    }
    class Agent {
      <<abstract>>
      name
      solve(task, workspace, timeout) AgentResult
    }
    Language <|-- Python : pytest -rA
    Language <|-- Go : go test -json
    Sandbox <|-- LocalSandbox
    Sandbox <|-- DockerSandbox
    Agent <|-- GoldAgent
    Agent <|-- NoopAgent
    Agent <|-- CliAgent
    CliAgent <|-- ClaudeCode
    CliAgent <|-- Codex
```

- **Language:** Python runs `uv run --frozen pytest` when the repo has `uv.lock`, otherwise `python -m pytest`, and parses the `-rA` summary into `path::test` ids. Go runs `go test -json -count=1` on the packages that hold the hidden tests, from the module root (found by walking up to `go.mod`). Ids are `pkg/dir::TestName`; subtests roll up into their parent.
- **Sandbox:** `LocalSandbox` starts the test process in its own process group with an allow-listed environment and kills the whole group on timeout. `DockerSandbox` mounts the workspace at `/work` and runs with `--network none`, CPU and memory caps, and named cache volumes for Go modules and uv.
- **Agent:** `CliAgent` handles the subprocess, timeout and process-group kill. A subclass only writes `argv(prompt)` and optionally `interpret(...)`. `AgentUnavailableError` (binary missing, not logged in, out of credit) stops the whole run instead of being recorded as 9 failed tasks.

## 6. Validation algorithm

```text
A  = run(base + test_patch)
B  = run(base + test_patch + patch)
F2P = passing(B) − passing(A)
P2P = passing(B) ∩ passing(A)

collateral:  U = F2P − tests named in the test patch's changed lines or hunk headers
             if U: C = run(base)                       # the base commit with its own tests
                   move U ∩ passing(C) from F2P to P2P
flaky:       for each rerun: R = run(base + test_patch + patch); drop tests whose status ≠ B
strength:    for each mutant m of patch (up to N):
                 M = run(base + test_patch + m); killed += any F2P test not passing in M
```

A task is **valid** when the reference run passes something, F2P is non-empty after the collateral and flaky filters, and every patch applies. `grader_strength = killed / applied mutants`, and it's reported, not used as a filter, so weak tasks stay visible instead of disappearing.

**Mutants** are realistic partial fixes: one comparison or boolean operator flipped (`>=`→`<`, `&&`→`||`, `True`→`False`), one added code line dropped, or the largest hunk dropped (only for multi-hunk fixes). Mutants edit hunk bodies only, and `git apply --recount` recomputes the headers. A mutant that doesn't apply is skipped, because it says nothing about the tests.

## 7. Security model

| Threat | Control | Where |
|---|---|---|
| The agent reads the fix from git history | Workspaces come from `git archive` and get a fresh one-commit snapshot; the original `.git` is never copied | `git.export_tree`, `workspace.checkout` |
| The statement leaks the fix | Writers get the commit message and the tests, never the patch; `leaked_tokens` independently drops statements naming fix-only identifiers or strings | `statements.py` |
| The agent edits the hidden tests | The hidden tests are applied *after* the agent's patch; a conflict is labelled `agent · edited-hidden-tests` | `grade.py`, `triage.bad_diff` |
| Credentials end up in the dataset | `secrets.scan` on every patch before a task is written; only rule ids are logged | `build.py`, `secrets.py` |
| Test code reads the operator's keys | The local sandbox passes an allow-listed env; Docker adds no network | `sandbox/local.py`, `sandbox/docker.py` |
| A runaway test or agent | Timeouts with a process-group `SIGKILL` | `sandbox/local.py`, `agents/cli.py` |
| A runaway bill | Budget checked *before* each paid attempt; `AgentUnavailableError` stops the run on auth or credit errors | `run.py`, `agents/cli.py` |
| A paid agent loads the operator's personal config | `--setting-sources project --strict-mcp-config --no-session-persistence`, file tools only | `agents/cli.py` |

## 8. Failure taxonomy

| Blame | Label | Rule (first match wins) | Review? |
|---|---|---|---|
| none | `resolved` | every F2P passes and no P2P breaks | |
| agent | `agent-timeout` | empty patch and the agent hit its timeout | |
| environment | `agent-crashed` | empty patch and a non-zero exit | ⚑ |
| agent | `no-patch` | empty patch, clean exit | |
| agent | `patch-did-not-apply` | the agent's diff does not apply to the base | |
| agent | `edited-hidden-tests` | the hidden test patch conflicts with the agent's diff | |
| environment | `test-timeout` | the grading test run timed out | ⚑ |
| environment | `environment-error` | the log matches the language's env-error patterns (missing module, cannot find package, …) | |
| agent | `regression` | F2P passes but a P2P test broke | |
| grader | `underspecified-interface` | the failure names an identifier the tests call, the fix creates, and the statement never mentions | ⚑ |
| agent | `wrong-fix` | everything else | |

## 9. Testing strategy

| Layer | What | How |
|---|---|---|
| Unit | every module, every triage rule, every parser | pure inputs and fixtures; subprocess calls replaced with fakes where a real binary would cost money |
| Integration | all 7 stages, real git, real patches, real pytest | `toy_repo` fixture: a real repo with a planted off-by-one, a fix that adds `clamp_age`, and a Co-Authored-By trailer to strip |
| CLI | every command, exit codes 2 (budget) and 3 (agent unavailable), resume | `typer.testing.CliRunner` |
| Docker | network isolation, workspace mount | `@pytest.mark.docker`, skipped when no daemon; runs in CI |
| Static | ruff (E,F,W,I,B,UP,SIM,RUF,PTH,N,C4,RET,PL), `mypy --strict` on src *and* tests | `make check`, pre-commit, CI |

The coverage gate is 85%; the suite currently measures 96% with branch coverage.
