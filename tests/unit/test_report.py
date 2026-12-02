from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from forge import jsonl, report
from forge.build import BuildDecision
from forge.config import Paths
from forge.models import Blame, Candidate, Task, Validation, Verdict


def _verdict(agent: str, blame: Blame, label: str = "x") -> Verdict:
    return Verdict(instance_id="t", agent=agent, blame=blame, label=label, reason="")


def _fill(paths: Paths, task: Task) -> None:
    cand = Candidate(
        repo="toy", repo_path="/x", commit="c", parent="p", subject="s", authored_at=datetime(2026, 1, 1, tzinfo=UTC),
        language="python", src_files=["a.py"], test_files=["t.py"], lines_changed=3,
    )  # fmt: skip
    jsonl.write(paths.candidates, [cand, cand, cand])
    jsonl.write(
        paths.build_log,
        [
            BuildDecision(instance_id="a", kept=True, reason="built"),
            BuildDecision(instance_id="b", kept=True, reason="built"),
            BuildDecision(instance_id="c", kept=False, reason="secret gate: aws"),
        ],
    )
    invalid = task.model_copy(
        update={"validation": Validation(valid=False, reason="environment: boom")}
    )
    jsonl.write(paths.validated, [task, invalid])
    jsonl.write(
        paths.verdicts,
        [
            _verdict("gold", Blame.NONE),
            _verdict("claude-code:sonnet", Blame.NONE),
            _verdict("claude-code:sonnet", Blame.GRADER),
            _verdict("claude-code:sonnet", Blame.AGENT),
            _verdict("claude-code:sonnet", Blame.AGENT),
        ],
    )


def test_summary_and_headline(task: Task, tmp_path: Path) -> None:
    paths = Paths(tmp_path)
    _fill(paths, task)
    s = report.write_summary(paths)
    assert s["funnel"] == {"mined": 3, "built": 2, "validated": 1}
    assert s["dropped"] == {"secret gate": 1, "environment": 1}
    assert s["grader_strength"] == {"tasks_with_mutants": 1, "mean": 1.0, "fully_strict": 1}
    sonnet = s["agents"]["claude-code:sonnet"]
    assert (sonnet["attempted"], sonnet["resolved"], sonnet["resolve_rate"]) == (4, 1, 0.25)
    assert sonnet["blame"] == {"agent": 2, "environment": 0, "grader": 1}
    assert paths.summary.exists()
    line = report.headline(s)
    assert "claude-code:sonnet" in line and "25%" in line and "33%" in line


def test_headline_without_real_agents(task: Task, tmp_path: Path) -> None:
    assert report.headline(report.summarize(Paths(tmp_path))) == (
        "**0 validated tasks** from 0 of my repositories."
    )
    paths = Paths(tmp_path)
    _fill(paths, task)
    jsonl.write(paths.verdicts, [_verdict("gold", Blame.NONE), _verdict("noop", Blame.AGENT)])
    jsonl.append(
        paths.build_log,
        BuildDecision(instance_id="d", kept=False, reason="statement leaks the fix: x"),
    )
    line = report.headline(report.summarize(paths))
    assert "reject **100%**" in line
    assert "**1** problem statements caught leaking" in line
    assert "real fix passes **1/1**, empty patch **0/1**" in line


def test_update_readme(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text(f"# x\n{report.START}\nold\n{report.END}\nrest\n")
    assert report.update_readme(readme, "new line")
    assert readme.read_text() == f"# x\n{report.START}\nnew line\n{report.END}\nrest\n"
    readme.write_text("no markers")
    assert not report.update_readme(readme, "x")


def test_charts_are_written(task: Task, tmp_path: Path) -> None:
    paths = Paths(tmp_path / "data")
    _fill(paths, task)
    written = report.charts(report.summarize(paths), tmp_path / "assets")
    assert [p.name for p in written] == ["funnel.png", "outcomes.png", "strictness.png"]
    assert all(p.stat().st_size > 5000 for p in written)
