"""Plausible-but-wrong patches, used to measure how strict a task's tests are.

Each mutant is the reference fix with one realistic mistake: a hunk left out (a partial
fix), one added line dropped, or one operator flipped. A strict task's fail-to-pass tests
reject every mutant; a task whose tests pass a mutant would also pass a wrong agent patch.

Mutants edit hunk bodies only; `git apply --recount` recomputes the hunk headers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

FLIPS = (
    ("==", "!="), ("!=", "=="), ("<=", ">"), (">=", "<"), ("&&", "||"), ("||", "&&"),
    (" and ", " or "), (" or ", " and "), ("True", "False"), ("False", "True"),
    ("true", "false"), ("false", "true"), (" < ", " >= "), (" > ", " <= "),
)  # fmt: skip
COMMENT = re.compile(r"^\s*(#|//|/\*|\*)")


@dataclass(frozen=True, slots=True)
class Mutant:
    name: str
    patch: str


def _added_code_lines(lines: list[str]) -> list[int]:
    return [
        i
        for i, line in enumerate(lines)
        if line.startswith("+")
        and not line.startswith("+++")
        and line[1:].strip()
        and not COMMENT.match(line[1:])
    ]


def _hunk_spans(lines: list[str]) -> list[tuple[int, int]]:
    """(start, end) line ranges of every hunk, including its @@ header."""
    starts = [i for i, line in enumerate(lines) if line.startswith("@@")]
    spans = []
    for n, start in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(lines)
        for j in range(start + 1, end):  # a hunk also ends where the next file header begins
            if lines[j].startswith("diff --git"):
                end = j
                break
        spans.append((start, end))
    return spans


def drop_hunk(patch: str) -> Mutant | None:
    lines = patch.splitlines()
    spans = _hunk_spans(lines)
    if len(spans) < 2:
        return None
    # Drop the hunk with the most added lines: the one most likely to carry the fix.
    start, end = max(spans, key=lambda s: sum(1 for ln in lines[s[0] : s[1]] if ln.startswith("+")))
    kept = lines[:start] + lines[end:]
    return Mutant("drop-hunk", "\n".join(_prune_empty_files(kept)) + "\n")


def drop_line(patch: str) -> Mutant | None:
    lines = patch.splitlines()
    candidates = _added_code_lines(lines)
    if not candidates:
        return None
    # Prefer a line that does something: a condition, assignment, call or return.
    pick = next(
        (i for i in candidates if re.search(r"\b(if|return)\b|=|\(", lines[i])), candidates[0]
    )
    return Mutant("drop-line", "\n".join(lines[:pick] + lines[pick + 1 :]) + "\n")


def flip_operator(patch: str) -> Mutant | None:
    lines = patch.splitlines()
    for i in _added_code_lines(lines):
        for old, new in FLIPS:
            if old in lines[i][1:]:
                mutated = "+" + lines[i][1:].replace(old, new, 1)
                return Mutant(
                    f"flip:{old.strip()}", "\n".join([*lines[:i], mutated, *lines[i + 1 :]]) + "\n"
                )
    return None


def mutants(patch: str, limit: int = 3) -> list[Mutant]:
    found = [m for m in (flip_operator(patch), drop_line(patch), drop_hunk(patch)) if m]
    return [m for m in found if m.patch != patch][:limit]


def _prune_empty_files(lines: list[str]) -> list[str]:
    """Remove file headers whose hunks were all dropped."""
    out: list[str] = []
    block: list[str] = []
    for line in [*lines, "diff --git END"]:
        if line.startswith("diff --git"):
            if any(b.startswith("@@") for b in block) or any(b.startswith("Binary") for b in block):
                out.extend(block)
            block = [line]
        else:
            block.append(line)
    return out
