"""Stage 7 · numbers, charts and the README headline, all computed from the stage outputs.

Nothing here is typed by hand: the README headline sits between two markers and is
rewritten from `summary.json` on every run.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from forge import jsonl
from forge.build import BuildDecision
from forge.config import Paths
from forge.models import Blame, Candidate, Task, Verdict

CONTROL_AGENTS = {"gold", "noop"}
START, END = "<!-- forge:headline:start -->", "<!-- forge:headline:end -->"


def _reason_bucket(reason: str) -> str:
    return reason.split(":", 1)[0].strip()


def summarize(paths: Paths) -> dict[str, Any]:
    candidates = jsonl.read(paths.candidates, Candidate)
    decisions = jsonl.read(paths.build_log, BuildDecision)
    tasks = jsonl.read(paths.validated, Task)
    verdicts = jsonl.read(paths.verdicts, Verdict)
    valid = [t for t in tasks if t.validation and t.validation.valid]

    dropped = Counter(_reason_bucket(d.reason) for d in decisions if not d.kept)
    dropped.update(
        _reason_bucket(t.validation.reason)
        for t in tasks
        if t.validation and not t.validation.valid
    )

    strengths = [
        s for t in valid if t.validation and (s := t.validation.grader_strength) is not None
    ]
    agents: dict[str, Any] = {}
    for agent in sorted({v.agent for v in verdicts}):
        mine = [v for v in verdicts if v.agent == agent]
        failures = [v for v in mine if v.blame != Blame.NONE]
        blame = Counter(v.blame.value for v in failures)
        resolved = len(mine) - len(failures)
        agents[agent] = {
            "attempted": len(mine),
            "resolved": resolved,
            "resolve_rate": round(resolved / len(mine), 4) if mine else 0.0,
            "failures": len(failures),
            "blame": {
                b.value: blame.get(b.value, 0)
                for b in (Blame.AGENT, Blame.ENVIRONMENT, Blame.GRADER)
            },
            "labels": dict(Counter(v.label for v in mine)),
            "needs_review": sum(v.needs_review for v in mine),
        }
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "repos": sorted({t.repo for t in valid}),
        "languages": dict(Counter(t.language for t in valid)),
        "funnel": {
            "mined": len(candidates),
            "built": sum(d.kept for d in decisions),
            "validated": len(valid),
        },
        "dropped": dict(dropped.most_common()),
        "grader_strength": {
            "tasks_with_mutants": len(strengths),
            "mean": round(sum(strengths) / len(strengths), 3) if strengths else None,
            "fully_strict": sum(1 for s in strengths if s == 1.0),
        },
        "agents": agents,
        "tasks": [
            {
                "instance_id": t.instance_id,
                "fail_to_pass": len(t.validation.fail_to_pass),
                "pass_to_pass": len(t.validation.pass_to_pass),
                "mutants_total": t.validation.mutants_total,
                "mutants_killed": t.validation.mutants_killed,
            }
            for t in valid
            if t.validation
        ],
    }


def headline(summary: dict[str, Any]) -> str:
    n = summary["funnel"]["validated"]
    repos = len(summary["repos"])
    real = {
        a: s for a, s in summary["agents"].items() if a not in CONTROL_AGENTS and s["attempted"]
    }
    if not real:
        return _controls_headline(summary)
    best = max(real, key=lambda a: real[a]["resolve_rate"])
    s = real[best]
    fails = s["failures"]
    not_agent = s["blame"]["environment"] + s["blame"]["grader"]
    share = f"{round(100 * not_agent / fails)}%" if fails else "none"
    return (
        f"**{n} validated tasks** from {repos} of my repositories · **{best}** resolves "
        f"**{round(100 * s['resolve_rate'])}%** · of its failures, **{share}** were the grader or "
        f"the environment, not the agent."
    )


def _controls_headline(summary: dict[str, Any]) -> str:
    """Headline when only the free controls ran: what the dataset itself is proven to be."""
    n = summary["funnel"]["validated"]
    repos = len(summary["repos"])
    parts = [f"**{n} validated tasks** from {repos} of my repositories"]
    if (mean := summary["grader_strength"]["mean"]) is not None:
        parts.append(f"hidden tests reject **{round(100 * mean)}%** of near-miss fixes")
    if leaks := summary["dropped"].get("statement leaks the fix", 0):
        parts.append(f"**{leaks}** problem statements caught leaking the fix")
    gold, noop = summary["agents"].get("gold"), summary["agents"].get("noop")
    if gold and noop:
        parts.append(
            f"controls: real fix passes **{gold['resolved']}/{gold['attempted']}**, "
            f"empty patch **{noop['resolved']}/{noop['attempted']}**"
        )
    return " · ".join(parts) + "."


def write_summary(paths: Paths) -> dict[str, Any]:
    summary = summarize(paths)
    paths.summary.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def update_readme(readme: Path, text: str) -> bool:
    """Replace the text between the headline markers. Returns False if the markers are missing."""
    content = readme.read_text(encoding="utf-8")
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.DOTALL)
    if not pattern.search(content):
        return False
    readme.write_text(pattern.sub(f"{START}\n{text}\n{END}", content), encoding="utf-8")
    return True


INK, MUTED, GRID = "#1f2328", "#59636e", "#d1d9e0"
COLORS = {"resolved": "#1a7f37", "agent": "#cf222e", "environment": "#9a6700", "grader": "#8250df"}


def charts(summary: dict[str, Any], out_dir: Path) -> list[Path]:
    """The README charts: task funnel, outcome per agent, and per-task test strictness."""
    import matplotlib  # noqa: PLC0415  (lazy: matplotlib is slow to import)

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: PLC0415

    plt.rcParams.update({
        "font.size": 11, "axes.edgecolor": GRID, "axes.labelcolor": MUTED, "xtick.color": MUTED,
        "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False,
    })  # fmt: skip
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, draw in (
        ("funnel.png", _funnel),
        ("outcomes.png", _outcomes),
        ("strictness.png", _strictness),
    ):
        fig = draw(plt, summary)
        if fig is None:
            continue
        fig.tight_layout()
        written.append(out_dir / name)
        fig.savefig(written[-1], facecolor="white", bbox_inches="tight")
        plt.close(fig)
    return written


def _title(ax: Any, text: str) -> None:
    ax.set_title(text, loc="left", color=INK, fontsize=12, pad=10)


def _funnel(plt: Any, summary: dict[str, Any]) -> Any:
    f = summary["funnel"]
    fig, ax = plt.subplots(figsize=(8, 2.6), dpi=160)
    stages = ["Tasks validated", "Tasks built", "Commits mined"]
    values = [f["validated"], f["built"], f["mined"]]
    bars = ax.barh(stages, values, color=["#b6e3ff", "#54aeff", "#0969da"], height=0.6)
    ax.bar_label(bars, padding=4, color=INK, fontsize=11)
    ax.set_xlim(0, max(values) * 1.15 or 1)
    ax.xaxis.set_visible(False)
    ax.spines["bottom"].set_visible(False)
    _title(ax, "From commit history to validated tasks")
    return fig


def _outcomes(plt: Any, summary: dict[str, Any]) -> Any:
    agents = summary["agents"]
    if not agents:
        return None
    names = list(agents)
    fig, ax = plt.subplots(figsize=(8, 0.9 + 0.55 * len(names)), dpi=160)
    left = [0] * len(names)
    for key in ("resolved", "agent", "environment", "grader"):
        vals = [
            agents[a]["resolved"] if key == "resolved" else agents[a]["blame"][key] for a in names
        ]
        label = key if key == "resolved" else f"failed: {key}"
        ax.barh(names, vals, left=left, color=COLORS[key], label=label, height=0.55)
        left = [lv + v for lv, v in zip(left, vals, strict=True)]
    ax.invert_yaxis()
    ax.legend(ncols=4, loc="upper left", bbox_to_anchor=(0, -0.2), frameon=False, fontsize=9)
    _title(ax, "Outcome per agent (tasks), and who each failure belongs to")
    return fig


def _strictness(plt: Any, summary: dict[str, Any]) -> Any:
    tasks = [t for t in summary.get("tasks", []) if t["mutants_total"]]
    if not tasks:
        return None
    tasks.sort(key=lambda t: (t["mutants_killed"] / t["mutants_total"], t["instance_id"]))
    names = [t["instance_id"].split("__")[-1] for t in tasks]
    killed = [t["mutants_killed"] for t in tasks]
    survived = [t["mutants_total"] - t["mutants_killed"] for t in tasks]
    fig, ax = plt.subplots(figsize=(8, 0.9 + 0.38 * len(tasks)), dpi=160)
    ax.barh(names, killed, color=COLORS["resolved"], height=0.6, label="near-miss fix rejected")
    ax.barh(names, survived, left=killed, color=GRID, height=0.6, label="near-miss fix passed")
    ax.invert_yaxis()
    ax.xaxis.set_major_locator(plt.MaxNLocator(integer=True))
    ax.legend(ncols=2, loc="upper left", bbox_to_anchor=(0, -0.08), frameon=False, fontsize=9)
    _title(ax, "How strict each task's hidden tests are (mutants of the real fix)")
    return fig
