#!/usr/bin/env bash
# Run the whole pipeline. With no arguments it builds a tiny demo repository (a planted
# off-by-one and its fix) so you can watch every stage in about 20 seconds, for free.
#
#   ./scripts/run.sh                                   # demo, gold + noop controls
#   ./scripts/run.sh ~/code/repo-a ~/code/repo-b       # your repositories
#   AGENTS="gold noop claude-code:haiku" ./scripts/run.sh ~/code/repo
set -euo pipefail

DATA="${DATA:-data}"
AGENTS="${AGENTS:-gold noop}"
SANDBOX="${SANDBOX:-local}"

if [ "$#" -eq 0 ]; then
  demo="$(mktemp -d)/demo"
  mkdir -p "$demo/toy" "$demo/tests"
  git -C "$demo" init -q -b main
  printf '[project]\nname = "toy"\nversion = "0"\n[tool.pytest.ini_options]\npythonpath = ["."]\n' >"$demo/pyproject.toml"
  : >"$demo/toy/__init__.py"
  printf 'def is_adult(age):\n    return age > 18\n' >"$demo/toy/calc.py"
  printf 'from toy.calc import is_adult\n\n\ndef test_child():\n    assert not is_adult(5)\n' >"$demo/tests/test_calc.py"
  git -C "$demo" add -A && git -C "$demo" -c user.name=demo -c user.email=demo@example.com commit -qm "Add is_adult"
  printf 'def is_adult(age):\n    return age >= 18\n' >"$demo/toy/calc.py"
  printf '\n\ndef test_eighteen():\n    assert is_adult(18)\n' >>"$demo/tests/test_calc.py"
  git -C "$demo" add -A && git -C "$demo" -c user.name=demo -c user.email=demo@example.com commit -qm "Treat 18-year-olds as adults"
  set -- "$demo"
  DATA="$(dirname "$demo")/data"
  echo "demo repository: $demo"
fi

agent_flags=()
for a in $AGENTS; do agent_flags+=(-a "$a"); done

uv run forge pipeline "$@" -d "$DATA" -s "$SANDBOX" "${agent_flags[@]}"
echo "files in $DATA"
