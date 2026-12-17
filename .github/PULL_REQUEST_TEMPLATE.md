## Summary

<!-- What does this PR do? -->

> [!IMPORTANT]
> **Target `release/3.0.0`, not `master`**, and base your branch on it. This includes fixes to existing sources. `master` (2.x) is frozen and only takes emergency fixes when the integration as a whole is broken, no matter which source is used (for example, it no longer loads after a Home Assistant update). A source that stops working is not an emergency.

## Type of change

- [ ] New source
- [ ] Bug fix / source fix
- [ ] Documentation update
- [ ] Other

## Checklist

- [ ] This PR targets `release/3.0.0` (only exception: 2.x is broken as a whole, not just one source)
- [ ] `python -m pytest tests/test_source_components.py -q` passes
- [ ] New sources use the `BaseSource` pipeline (new legacy-style sources are not accepted; fixes to existing legacy sources are fine)
- [ ] `ruff check --fix` and `ruff format` run on changed source files
- [ ] No generated files in diff (README.md, info.md, sources.json, translations/*.json — CI regenerates these post-merge)
- [ ] `doc/source/<name>.md` created for new sources
- [ ] TEST_CASES use real, publicly accessible addresses (not my own)
