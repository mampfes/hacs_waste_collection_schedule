## Summary

<!-- What does this PR do? -->

> [!IMPORTANT]
> **New sources must target `release/3.0.0`, not `master`.** Base the feature branch on `release/3.0.0` and use the `BaseSource` pipeline. Bug fixes for the current stable release still go against `master`.

## Type of change

- [ ] New source
- [ ] Bug fix / source fix
- [ ] Documentation update
- [ ] Other

## Checklist

- [ ] This PR does not add a new source against `master` (new sources go to `release/3.0.0`)
- [ ] `python -m pytest tests/test_source_components.py -q` passes
- [ ] New sources use the `BaseSource` pipeline (new legacy-style sources are not accepted; fixes to existing legacy sources are fine)
- [ ] `ruff check --fix` and `ruff format` run on changed source files
- [ ] No generated files in diff (README.md, info.md, sources.json, translations/*.json — CI regenerates these post-merge)
- [ ] `doc/source/<name>.md` created for new sources
- [ ] TEST_CASES use real, publicly accessible addresses (not my own)
