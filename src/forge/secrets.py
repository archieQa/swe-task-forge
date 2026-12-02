"""The secret gate: a task whose patches contain a credential is never written to disk.

Always runs a small built-in pattern list, and gitleaks on top when it is installed, so the
gate is never silently off and never weaker than the built-in list.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

FALLBACK = (
    re.compile(r"AKIA[0-9A-Z]{16}"),  # AWS access key id
    re.compile(r"(?:sk|pk)-(?:ant-|proj-)?[A-Za-z0-9_\-]{20,}"),  # OpenAI / Anthropic style keys
    re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),  # GitHub tokens
    re.compile(r"AIza[0-9A-Za-z_\-]{35}"),  # Google API keys
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"(?:mongodb(?:\+srv)?|postgres(?:ql)?|mysql|redis|amqp)://[^:\s/]+:[^@\s]{3,}@"),
)


def scan(text: str) -> list[str]:
    """Rule ids (never the secret values) of every finding in `text`."""
    if not text.strip():
        return []
    found = {f"pattern:{p.pattern[:24]}" for p in FALLBACK if p.search(text)}
    if shutil.which("gitleaks"):
        found.update(_gitleaks(text))
    return sorted(found)


def _gitleaks(text: str) -> list[str]:
    with tempfile.TemporaryDirectory(prefix="forge-leak-") as tmp:
        src, report = Path(tmp) / "patch.txt", Path(tmp) / "report.json"
        src.write_text(text, encoding="utf-8")
        subprocess.run(
            ["gitleaks", "detect", "--no-git", "--no-banner", "--redact", "-s", str(src),
             "--report-format", "json", "--report-path", str(report)],
            capture_output=True,
            check=False,
        )  # fmt: skip
        if not report.exists():
            return []
        return sorted({str(f["RuleID"]) for f in json.loads(report.read_text() or "[]")})
