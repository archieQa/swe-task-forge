# Changelog

## 0.1.0 · 2026-12-02
- Seven-stage pipeline: mine → build → validate → run → grade → triage → report.
- Languages: Python (pytest) and Go (`go test -json`). Sandboxes: local (scrubbed env) and Docker (no network).
- Validation: FAIL_TO_PASS / PASS_TO_PASS discovery, collateral-failure filter for compile and import breaks, flakiness reruns, mutation-based grader strength.
- Leak check on code-shaped identifiers and string literals; secret gate (built-in patterns plus gitleaks).
- Rule-based triage (agent / environment / grader) with evidence and human-review overrides.
- Reports: `summary.json`, three charts, a generated README headline.
- First dataset: 15 commits → 10 tasks → 8 validated; mean grader strength 77%.
