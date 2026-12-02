"""Reading unified diffs: which files a patch touches and which code names it introduces.

The leak check and the triage rules both need "names that exist only in the fix". Prose is
not a name: comment lines are skipped and only code-shaped tokens count (`snake_case`,
`camelCase`, `PascalCase` with two or more words, `CONSTANT_CASE`, `pkg.Member`). Plain
words such as "account" or "Registry" appear in any issue text and would be false alarms.
"""

from __future__ import annotations

import re

from unidiff.patch import PatchSet

TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
CODE_SHAPED = re.compile(
    r"""
    .*_.*                       # snake_case, CONSTANT_CASE, _private
    | [a-z]+[A-Z].*             # camelCase
    | [A-Z][a-z0-9]+[A-Z].*     # PascalCase with two or more words
    | .*\..*                    # qualified: pkg.Member, obj.method
    """,
    re.VERBOSE,
)
COMMENT = re.compile(r"^\s*(?:#|//|/\*|\*|--)")
STRING = re.compile(r"\"([^\"\n]{6,})\"|'([^'\n]{6,})'")


def files(patch: str) -> list[str]:
    if not patch.strip():
        return []
    return [f.path for f in PatchSet(patch)]


def _lines(patch: str, added: bool) -> list[str]:
    if not patch.strip():
        return []
    return [
        line.value.rstrip("\n")
        for pf in PatchSet(patch)
        for hunk in pf
        for line in hunk
        if (line.is_added if added else line.is_removed)
    ]


def hunk_headers(patch: str) -> list[str]:
    """The section text after each `@@ … @@` (usually the enclosing function)."""
    if not patch.strip():
        return []
    return [hunk.section_header for pf in PatchSet(patch) for hunk in pf]


def added_lines(patch: str) -> list[str]:
    return _lines(patch, added=True)


def removed_lines(patch: str) -> list[str]:
    return _lines(patch, added=False)


def code_lines(lines: list[str]) -> list[str]:
    return [line for line in lines if line.strip() and not COMMENT.match(line)]


def identifiers(text: str) -> set[str]:
    """Code-shaped names in `text`, plus each segment of qualified names (`a.b` → a.b, b)."""
    names: set[str] = set()
    for raw in TOKEN.findall(text):
        tok = raw.strip(".")
        if len(tok) >= 4 and CODE_SHAPED.fullmatch(tok):
            names.add(tok)
            names.update(p for p in tok.split(".") if len(p) >= 4 and CODE_SHAPED.fullmatch(p))
    return names


def introduced_identifiers(patch: str, known_text: str) -> set[str]:
    """Code names the patch adds (outside comments) that do not appear in `known_text`.

    `known_text` is what a solver may legitimately know: the hidden tests and the lines the
    patch removes. What remains is specific to the hidden fix.
    """
    return identifiers("\n".join(code_lines(added_lines(patch)))) - identifiers(known_text)


def introduced_strings(patch: str, known_text: str) -> set[str]:
    found = set()
    for line in code_lines(added_lines(patch)):
        for a, b in STRING.findall(line):
            s = a or b
            if s not in known_text:
                found.add(s)
    return found
