## Summary

<!-- What does this PR do? -->

> [!IMPORTANT]
> **Target `release/3.0.0`, not `master`**, and base your branch on it. This includes fixes to existing sources. `master` (2.x) is frozen and only takes emergency fixes when the integration itself is broken (it no longer loads, sets up or updates).

## Type of change

- [ ] New source
- [ ] Bug fix / source fix
- [ ] Documentation update
- [ ] Other

## Checklist

- [ ] This PR targets `release/3.0.0` (or it is an emergency fix for a broken 2.x integration)
- [ ] `python -m pytest tests/test_source_components.py -q` passes
- [ ] New sources use the `BaseSource` pipeline (new legacy-style sources are not accepted; fixes to existing legacy sources are fine)
- [ ] `ruff check --fix` and `ruff format` run on changed source files
- [ ] No generated files in diff (README.md, info.md, sources.json, translations/*.json — CI regenerates these post-merge)
- [ ] `doc/source/<name>.md` created for new sources
- [ ] TEST_CASES use real, publicly accessible addresses (not my own)
