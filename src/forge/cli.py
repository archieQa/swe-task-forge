"""`forge`: the command line. One command per pipeline stage, plus `pipeline` to run them all.

Every command reads the previous stage's file from the data directory and writes its own,
so any stage can be re-run, inspected or replaced on its own.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from forge import __version__, agents, jsonl, report, sandbox, statements
from forge.build import BuildDecision, build
from forge.config import Paths, Settings
from forge.grade import grade
from forge.mine import MineFilters, mine
from forge.models import AgentRun, Candidate, GradeResult, Task, Verdict
from forge.run import BudgetExceededError, run_all
from forge.triage import apply_reviews, classify
from forge.validate import validate

app = typer.Typer(
    help="Turn real pull requests into validated coding-agent tasks, and find out who failed.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console(stderr=True)

DataDir = Annotated[Path, typer.Option("--data", "-d", help="Directory for every stage's files.")]
SandboxOpt = Annotated[
    str, typer.Option("--sandbox", "-s", help="Where tests run: local or docker.")
]
DEFAULT_DATA = Path("data")


def _settings() -> Settings:
    return Settings.from_env()


@app.callback(invoke_without_command=True)
def _main(
    version: Annotated[bool, typer.Option("--version", help="Show the version.")] = False,
) -> None:
    if version:
        typer.echo(f"swe-task-forge {__version__}")
        raise typer.Exit


@app.command("mine")
def mine_cmd(
    repos: Annotated[
        list[Path], typer.Argument(help="Local git repositories to mine.", exists=True)
    ],
    data: DataDir = DEFAULT_DATA,
    max_lines: Annotated[int, typer.Option(help="Skip commits larger than this.")] = 400,
    limit: Annotated[
        int | None, typer.Option(help="Look at only the newest N commits per repo.")
    ] = None,
) -> None:
    """Stage 1: find commits that change source and tests together."""
    paths = Paths(data)
    found: list[Candidate] = []
    for repo in repos:
        cands = mine(repo, MineFilters(max_lines=max_lines, limit=limit))
        console.print(f"[bold]{repo.name}[/]: {len(cands)} candidates")
        found += cands
    jsonl.write(paths.candidates, found)
    console.print(f"→ {len(found)} candidates in {paths.candidates}")


@app.command("build")
def build_cmd(
    data: DataDir = DEFAULT_DATA,
    writer: Annotated[
        str, typer.Option(help="Statement writer: commit or claude[:model].")
    ] = "commit",
    max_leaks: Annotated[
        int, typer.Option(help="Drop tasks whose statement leaks more fix tokens.")
    ] = 0,
) -> None:
    """Stage 2: split each commit into fix + hidden tests and write the problem statement."""
    paths = Paths(data)
    w = statements.get(writer)
    tasks: list[Task] = []
    log: list[BuildDecision] = []
    for c in jsonl.read(paths.candidates, Candidate):
        task, decision = build(c, w, max_leaks=max_leaks)
        log.append(decision)
        if task:
            tasks.append(task)
        else:
            console.print(f"[dim]drop {decision.instance_id}: {decision.reason}[/]")
    jsonl.write(paths.tasks, tasks)
    jsonl.write(paths.build_log, log)
    console.print(f"→ {len(tasks)} tasks built, {len(log) - len(tasks)} dropped")


@app.command("validate")
def validate_cmd(
    data: DataDir = DEFAULT_DATA,
    sandbox_name: SandboxOpt = "local",
    jobs: Annotated[int, typer.Option("--jobs", "-j", help="Tasks validated in parallel.")] = 1,
    only: Annotated[
        str | None, typer.Option(help="Validate only ids containing this text.")
    ] = None,
) -> None:
    """Stage 3: prove each task fails before the fix, passes after it, and rejects mutants."""
    paths, s = Paths(data), _settings()
    box = sandbox.get(sandbox_name)
    todo = [t for t in jsonl.read(paths.tasks, Task) if not only or only in t.instance_id]

    def one(t: Task) -> Task:
        v = validate(t, box, timeout=s.test_timeout, n_mutants=s.mutants, reruns=s.reruns)
        mark = "[green]valid[/]" if v.valid else f"[yellow]drop[/] {v.reason}"
        strength = f" strength {v.grader_strength:.0%}" if v.grader_strength is not None else ""
        console.print(f"{t.instance_id}: {mark}{strength} ({v.seconds:.0f}s)")
        return t.with_validation(v)

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        done = list(pool.map(one, todo))
    jsonl.write(paths.validated, done)
    console.print(
        f"→ {sum(1 for t in done if t.validation and t.validation.valid)} of {len(done)} valid"
    )


def _valid_tasks(paths: Paths) -> list[Task]:
    return [t for t in jsonl.read(paths.validated, Task) if t.validation and t.validation.valid]


@app.command("run")
def run_cmd(
    agent_specs: Annotated[
        list[str],
        typer.Option("--agent", "-a", help="gold, noop, claude-code[:model], codex[:model]."),
    ],
    data: DataDir = DEFAULT_DATA,
    budget: Annotated[
        float | None, typer.Option(help="Total USD for this command (default FORGE_BUDGET_USD).")
    ] = None,
) -> None:
    """Stage 4: let each agent attempt every validated task. Resumes where it stopped."""
    paths, s = Paths(data), _settings()
    tasks = _valid_tasks(paths)
    limit = budget if budget is not None else s.budget_usd
    spent = 0.0
    for spec in agent_specs:
        agent = agents.get(spec)
        out = paths.runs(agent.name)
        done = {r.instance_id for r in jsonl.read(out, AgentRun)}
        spent += sum(r.cost_usd for r in jsonl.read(out, AgentRun))
        todo = [t for t in tasks if t.instance_id not in done]
        console.print(f"[bold]{agent.name}[/]: {len(todo)} to run, {len(done)} already done")

        def save(r: AgentRun, out: Path = out) -> None:
            jsonl.append(out, r)
            console.print(
                f"  {r.instance_id}: {len(r.patch.splitlines())} diff lines, "
                f"${r.cost_usd:.2f}, {r.seconds:.0f}s"
            )

        try:
            for r in run_all(
                agent,
                todo,
                timeout=s.agent_timeout,
                budget_usd=limit,
                spent_usd=spent,
                on_done=save,
            ):
                spent += r.cost_usd
        except BudgetExceededError as exc:
            console.print(f"[red]budget[/]: {exc}")
            raise typer.Exit(code=2) from exc
        except agents.AgentUnavailableError as exc:
            console.print(f"[red]{agent.name} cannot run[/]: {exc}")
            raise typer.Exit(code=3) from exc
    console.print(f"→ total spent ${spent:.2f}")


@app.command("grade")
def grade_cmd(
    data: DataDir = DEFAULT_DATA,
    sandbox_name: SandboxOpt = "local",
    jobs: Annotated[int, typer.Option("--jobs", "-j")] = 1,
) -> None:
    """Stage 5: apply each agent patch plus the hidden tests and run them."""
    paths, s = Paths(data), _settings()
    box = sandbox.get(sandbox_name)
    tasks = {t.instance_id: t for t in _valid_tasks(paths)}
    for run_file in sorted((paths.root / "runs").glob("*.jsonl")):
        runs = [r for r in jsonl.read(run_file, AgentRun) if r.instance_id in tasks]
        if not runs:
            continue
        with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
            grades = list(
                pool.map(lambda r: grade(tasks[r.instance_id], r, box, s.test_timeout), runs)
            )
        jsonl.write(paths.grades(runs[0].agent), grades)
        console.print(
            f"[bold]{runs[0].agent}[/]: {sum(g.resolved for g in grades)}/{len(grades)} resolved"
        )


@app.command("triage")
def triage_cmd(data: DataDir = DEFAULT_DATA) -> None:
    """Stage 6: label every failure as agent, environment or grader, with evidence."""
    paths = Paths(data)
    tasks = {t.instance_id: t for t in _valid_tasks(paths)}
    verdicts: list[Verdict] = []
    for grade_file in sorted((paths.root / "grades").glob("*.jsonl")):
        grades = jsonl.read(grade_file, GradeResult)
        runs = (
            {r.instance_id: r for r in jsonl.read(paths.runs(grades[0].agent), AgentRun)}
            if grades
            else {}
        )
        verdicts += [
            classify(tasks[g.instance_id], runs[g.instance_id], g)
            for g in grades
            if g.instance_id in tasks
        ]
    verdicts = apply_reviews(verdicts, jsonl.read(paths.reviews, Verdict))
    jsonl.write(paths.verdicts, verdicts)
    table = Table("agent", "task", "blame", "label", "review", title="Verdicts")
    for v in verdicts:
        table.add_row(
            v.agent, v.instance_id, v.blame.value, v.label, "yes" if v.needs_review else ""
        )
    Console().print(table)


@app.command("report")
def report_cmd(
    data: DataDir = DEFAULT_DATA,
    readme: Annotated[
        Path | None, typer.Option(help="README whose headline markers get rewritten.")
    ] = None,
    assets: Annotated[Path, typer.Option(help="Where charts are written.")] = Path("assets"),
) -> None:
    """Stage 7: summary.json, charts and the README headline."""
    paths = Paths(data)
    summary = report.write_summary(paths)
    for chart in report.charts(summary, assets):
        console.print(f"chart → {chart}")
    line = report.headline(summary)
    if readme and not report.update_readme(readme, line):
        console.print(f"[yellow]no headline markers in {readme}[/]")
    typer.echo(line)


@app.command("show")
def show_cmd(instance_id: str, data: DataDir = DEFAULT_DATA) -> None:
    """Print one task: statement, tests and validation."""
    paths = Paths(data)
    tasks = {
        t.instance_id: t for t in jsonl.read(paths.validated, Task) or jsonl.read(paths.tasks, Task)
    }
    t = tasks.get(instance_id)
    if not t:
        raise typer.BadParameter(f"no task {instance_id!r}")
    out = Console()
    out.rule(f"[bold]{t.instance_id}[/] · {t.language} · base {t.base_commit[:10]}")
    out.print(t.problem_statement)
    if t.validation:
        v = t.validation
        out.rule("validation")
        out.print(
            f"valid: {v.valid} ({v.reason}) · "
            f"FAIL_TO_PASS {len(v.fail_to_pass)} · PASS_TO_PASS {len(v.pass_to_pass)}"
        )
        if v.grader_strength is not None:
            out.print(f"grader strength: {v.mutants_killed}/{v.mutants_total} mutants rejected")
        for test in v.fail_to_pass:
            out.print(f"  F2P {test}")


@app.command("pipeline")
def pipeline_cmd(
    repos: Annotated[list[Path], typer.Argument(exists=True)],
    agent_specs: Annotated[list[str], typer.Option("--agent", "-a")] = ["gold", "noop"],  # noqa: B006
    data: DataDir = DEFAULT_DATA,
    sandbox_name: SandboxOpt = "local",
    writer: str = "commit",
) -> None:
    """Every stage in order: mine → build → validate → run → grade → triage → report."""
    mine_cmd(repos, data)
    build_cmd(data, writer)
    validate_cmd(data, sandbox_name)
    run_cmd(agent_specs, data)
    grade_cmd(data, sandbox_name)
    triage_cmd(data)
    report_cmd(data)
