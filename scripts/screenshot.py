"""Render a forge command's real terminal output to an SVG for the docs.

uv run python scripts/screenshot.py docs/img/triage.svg -- forge triage -d data
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from rich.console import Console
from rich.text import Text


def main() -> None:
    out, cmd = Path(sys.argv[1]), sys.argv[sys.argv.index("--") + 1 :]
    env = {**os.environ, "FORCE_COLOR": "1", "COLUMNS": "100", "TERM": "xterm-256color"}
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, check=True)
    with Path(os.devnull).open("w") as sink:
        console = Console(record=True, width=100, file=sink)
        console.print(Text.from_ansi(proc.stderr + proc.stdout))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(console.export_svg(title=" ".join(["$", *cmd])), encoding="utf-8")
    print(f"→ {out}")


if __name__ == "__main__":
    main()
