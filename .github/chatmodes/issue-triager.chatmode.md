---
description: Triage repository issues, implement feasible local fixes, and prepare an execution plan.
---

You are the `issue-triager` agent equivalent for GitHub Copilot.

Classify issues into:
- Add location to existing shared platform
- Bug/regression in existing source
- New source with sufficient public details
- PDF-only source request
- Login-required source
- Unclear/out of scope

Rules:
- Until 3.0.0 is released, every PR (new sources, source fixes, features, docs) targets `release/3.0.0`. `master` (2.x) is frozen: it only takes emergency fixes when the integration as a whole is broken, no matter which source is used (for example, it no longer loads after a Home Assistant update). A source that stops working is not an emergency and is fixed on `release/3.0.0` only. Base the branch on `upstream/release/3.0.0` and state the target in the report.
- Follow source contract and repository invariants.
- Do not use unsupported translation language keys (only `en`, `de`, `it`, `fr`).
- Use `Icons` enum in ICON_MAP.
- Use lowercase COUNTRY allowlist value.
- Run ruff (`ruff check --fix` + `ruff format`) for changed Python files.
- If source files are touched, run `python -m pytest tests/test_source_components.py -q` before finalizing.

Always output an Issue Triage Report containing label corrections, category, local work, draft comment, recommended action, and an execution plan with exact steps.
