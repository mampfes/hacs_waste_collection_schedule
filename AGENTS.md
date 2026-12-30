# Contributor instructions for AI coding assistants

This file is written for AI coding assistants (Claude Code, Cursor, codex, Aider, etc.) helping contributors add or fix sources in this repository. GitHub Copilot reads `.github/copilot-instructions.md` instead — that file mirrors this one.

For the full human-facing guide, see [`CONTRIBUTING.md`](CONTRIBUTING.md).

> **Claude Code users:** Claude Code also reads [`CLAUDE.md`](CLAUDE.md) (a role-aware project guide) and exposes specialised slash commands. Use `/new-source` to be walked through investigating a provider, generating the source module, and submitting a PR. See [`.claude/agents/`](.claude/agents/) for the full list of available agents.

## Project layout

Two nested packages:

- `custom_components/waste_collection_schedule/` — Home Assistant integration layer (config flow, sensors, calendar, services).
- `custom_components/waste_collection_schedule/waste_collection_schedule/` — Core library, importable as `waste_collection_schedule`. No HA dependency.

Source modules live at `custom_components/waste_collection_schedule/waste_collection_schedule/source/<provider>.py`. Shared platforms (used by multiple sources) live at `.../service/<Platform>.py`.

## Source module contract

Every file under `source/` must define:

- `TITLE: str` — display name shown in the README and config flow.
- `DESCRIPTION: str` — one-line summary.
- `URL: str` — provider website.
- `TEST_CASES: dict[str, dict]` — at least one working test case (constructor kwargs).
- A `Source` class with `__init__(**kwargs)` and `fetch() -> list[Collection]`.

Optional but recommended:

- `COUNTRY: str` (ISO-3166-1 alpha-2, lower-case).
- `EXTRA_INFO: list[dict]` for sources that cover multiple municipalities.
- `PARAM_DESCRIPTIONS`, `PARAM_TRANSLATIONS`, `HOW_TO_GET_ARGUMENTS_DESCRIPTION` keyed by language code. **Only `en`, `de`, `it`, `fr`, `nl`, `sl`, `da`, `fi`, `sv`, `nb`, `sk`, `hr`, `pl`, `es`, `eu`, `hu` are supported** — other codes (e.g. `lt`, `cs`) will fail `test_source_has_necessary_parameters`. See the [HOW_TO_GET_ARGUMENTS_DESCRIPTION rules](#how_to_get_arguments_description-rules) section below.

`Collection(date, t, icon=None, picture=None)` is the data model. Return one per collection event. For `icon`, use a member of the canonical `Icons` enum (`from waste_collection_schedule import Icons` — full catalogue at `custom_components/waste_collection_schedule/waste_collection_schedule/icons.py`) rather than a raw `"mdi:..."` string.

## Files you must NOT hand-edit

The following are regenerated automatically by CI after every merge to `master`. **Do not edit them in your PR branch** — your changes will be overwritten:

- `README.md`, `info.md`
- `custom_components/waste_collection_schedule/sources.json`
- `custom_components/waste_collection_schedule/source_metadata.json`
- `custom_components/waste_collection_schedule/translations/{en,de,it,fr}.json`
- `doc/ics/*.md` (generated from `doc/ics/yaml/*.yaml`)

`doc/source/*.md` is **not** generated — you must create one manually for each new source.

## Icons

The integration ships with a canonical icon catalogue (`Icons` enum at `custom_components/waste_collection_schedule/waste_collection_schedule/icons.py`). Use it for all `ICON_MAP` values:

```py
from waste_collection_schedule import Collection, Icons

ICON_MAP = {
    "Glass": Icons.GLASS,
    "Paper": Icons.PAPER,
}
```

**Adding a new catalogue member is gated.** Only propose a new `Icons.*` member when (a) your provider returns a category that doesn't fit any existing member, AND (b) the category is general enough to expect other sources to use it. Open an issue first — propose name + MDI icon + example providers — and wait for maintainer agreement. Then a small separate PR adds the member, after which your source PR can use it. Do not add raw `"mdi:..."` strings to `ICON_MAP` to skip this conversation.

**Personal taste is not a catalogue concern.** If a user just prefers a different MDI icon for a waste category, they override it locally via `customize.icon` in their YAML (or via the GUI's icon picker). No source change needed:

```yaml
waste_collection_schedule:
  sources:
    - name: my_source
      args: { ... }
      customize:
        - type: "Glass"
          icon: mdi:bottle-wine
```

See `doc/contributing_source.md` for the full version of these rules.

## ICS providers

If the provider exposes an ICS feed, prefer adding a single YAML at `doc/ics/yaml/<name>.yaml` over writing a new source file. The generic `ics` source consumes it. Use `{%Y}` as a year placeholder if the URL embeds the current year. CI will regenerate the corresponding `doc/ics/<name>.md` automatically after merge — do not run `update_docu_links.py` in your PR branch.

## Source ownership (encouraged for all new sources)

If you add a new Python source, consider declaring yourself as an owner by adding `SOURCE_CODEOWNERS` to the module:

```python
SOURCE_CODEOWNERS = ["@your-github-handle"]
```

For a new ICS YAML provider, add the `codeowners` key:

```yaml
codeowners:
  - "@your-github-handle"
```

Owners are automatically pinged and assigned when a bug report is filed for their source. This is the primary way maintainers know who to contact when a source breaks. Every handle must start with `@`.

## Common review rejections

Things the maintainers consistently bounce in code review — avoid these from the start:

- **Hardcoded dates or weekday rules.** Sources must fetch from a real, dated upstream (API, ICS, or scrapeable HTML). A rule like "Recycling is every other Monday" is not acceptable.
- **Generic `Exception`.** Use `SourceArgumentNotFound` or `SourceArgumentNotFoundWithSuggestions` from `waste_collection_schedule.exceptions` for missing/invalid user input. Bubble up `requests.HTTPError` for upstream failures.
- **`if __name__ == "__main__"` blocks.** Sources are libraries; no standalone entry points.
- **Dummy parameters** added solely to satisfy the config GUI. If a parameter has no use, drop it.
- **Unsupported language codes in `PARAM_DESCRIPTIONS`, `PARAM_TRANSLATIONS`, or `HOW_TO_GET_ARGUMENTS_DESCRIPTION`.** Only `en`, `de`, `it`, `fr`, `nl`, `sl`, `da`, `fi`, `sv`, `nb`, `sk`, `hr`, `pl`, `es`, `eu`, `hu` are valid keys. Including any other code (e.g. `lt`, `cs`) fails `test_source_has_necessary_parameters`. If a contributor wrote their `HOW_TO_GET_ARGUMENTS_DESCRIPTION` in only one language (e.g. `{"en": "..."}`) that is fine — do not add translations for the other languages. See the [HOW_TO_GET_ARGUMENTS_DESCRIPTION rules](#how_to_get_arguments_description-rules) section.
- **Editing files in the "must not hand-edit" list above** — they get overwritten by CI after merge.
- **Suppressing failures silently.** Returning `[]` on an HTTP error masks problems as "no upcoming collections".
- **Unformatted code.** Run `ruff check --fix` and `ruff format` before committing (see Commands below).
- **Raw `mdi:*` strings in `ICON_MAP`.** Use the canonical `Icons` enum (`from waste_collection_schedule import Icons`) so icons stay consistent across sources for the same logical waste category. See `custom_components/waste_collection_schedule/waste_collection_schedule/icons.py`.
- **A dedicated `tests/test_<source>.py` unit-test file.** `TEST_CASES` plus a live run of `test_sources.py -s <name> -l` is the normal, expected coverage for a source — don't add a standalone test file just because it seems thorough. Default to not adding one; add it only when absolutely necessary, i.e. logic so non-trivial (a tricky date/regex parser, say) that `TEST_CASES` genuinely cannot exercise it, and even then mock any network calls — don't hit the live API from the test. With ~600 sources, one test file per source doesn't scale, and root `pytest.ini`'s `python_files` allowlist covers only `test_source_components.py` and `test_fetch_retry.py` — anything else in `tests/` is never collected by `pytest tests/` or CI.

## HOW_TO_GET_ARGUMENTS_DESCRIPTION rules

`HOW_TO_GET_ARGUMENTS_DESCRIPTION` is an optional dict shown in the Home Assistant config flow above the input fields. It explains to users how to find the required parameter values (e.g. "Visit https://example.com and note the ID from the URL").

**Valid language keys:** only `"en"`, `"de"`, `"it"`, `"fr"`, `"nl"`, `"sl"`, `"da"`, `"fi"`, `"sv"`, `"nb"`, `"sk"`, `"hr"`, `"pl"`, `"es"`, `"eu"`, `"hu"` — the same set as `PARAM_TRANSLATIONS` and `PARAM_DESCRIPTIONS`. Any other key (e.g. `"lt"`, `"cs"`) will cause `test_source_has_necessary_parameters` to fail.

**It does not need to be provided in every language.** A contributor who only writes English or only writes their native language is perfectly valid:

```python
# Valid — only one language
HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": "Visit https://example.com and select your street.",
}

# Also valid — contributor provided two languages
HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": "Visit https://example.com and select your street.",
    "de": "Besuchen Sie https://example.com und wählen Sie Ihre Straße.",
}

# Invalid — "lt" is not a supported language code
HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "lt": "Apsilankykite https://example.com ir pasirinkite savo gatvę.",
}
```

**For reviewers and AI agents fixing up contributor PRs:** if a contributor has used an unsupported language code (e.g. `"lt"`), remove that key. Do not replace it by adding `"en"` unless you can write an accurate description of how to obtain the arguments — that knowledge belongs to the contributor. If you cannot write an accurate description, either remove the entire `HOW_TO_GET_ARGUMENTS_DESCRIPTION` dict or leave a comment for the contributor to provide one. Do **not** add language keys that the contributor did not originally include.

## Commands

```bash
# Run the full automated test suite
python -m pytest tests/

# Test a specific source against its TEST_CASES
cd custom_components/waste_collection_schedule/waste_collection_schedule/test
python test_sources.py -s <source_name> -l

# Format + lint before every commit — REQUIRED on every file you change
# ruff replaces black, flake8 and isort
ruff check --fix <path>
ruff format <path>

# Activate the git pre-commit hook (run once after cloning — enforces formatting automatically)
pre-commit install
```

`pre-commit run --all-files` runs the full lint suite (ruff lint + format, mypy, codespell, bandit, pyupgrade, yamlfmt).

> **AI agents:** Always run `ruff check --fix <path> && ruff format <path>` on every changed file before calling `git commit`. The pre-commit hook enforces this for human contributors; agents must do it explicitly.

> **Note:** Do not run `update_docu_links.py` in a PR branch. The `Update Documentation` CI workflow runs it automatically on every push to `master` (post-merge) and commits the generated output.

## Example sources to model on

- HTML scraping (BeautifulSoup): [`source/birmingham_gov_uk.py`](custom_components/waste_collection_schedule/waste_collection_schedule/source/birmingham_gov_uk.py)
- ICS-based: [`source/stadtreinigung_hamburg.py`](custom_components/waste_collection_schedule/waste_collection_schedule/source/stadtreinigung_hamburg.py)
- JSON/REST API: [`source/toronto_ca.py`](custom_components/waste_collection_schedule/waste_collection_schedule/source/toronto_ca.py)

## Versioning

The project follows strict semantic versioning (Option A; full policy in `doc/versioning.md`). New sources are a minor bump, fixes are a patch, and breaking changes are a major. Converting a legacy source to the BaseSource pipeline is breaking (it changes the waste-type labels), so migrations are batched into a major release; the legacy `fetch()` contract stays supported. Deprecate before removing: keep a shim only when removal would change entity IDs, record it in `DEPRECATIONS.md`, keep it for at least two minor releases, and batch removals into the next major.

## Pull request checklist

1. Source module passes `test_sources.py -s <name>` against real TEST_CASES.
2. New `doc/source/<name>.md` exists (legacy sources only; pipeline sources are auto-generated).
3. A recorded fixture/cassette covers the source's TEST_CASES (one per distinct response shape for shared-service sources).
4. `python -m pytest tests/` passes locally.
5. Changed files are formatted and linted with `ruff format` and `ruff check --fix`.
6. Until 3.0.0 is released, every PR (new sources, source fixes, features, docs) targets `release/3.0.0`. `master` (2.x) is frozen: it only takes emergency fixes when the integration as a whole is broken, no matter which source is used (for example, it no longer loads after a Home Assistant update). A source that stops working is not an emergency and is fixed on `release/3.0.0` only. The repository is `mampfes/hacs_waste_collection_schedule`; base the feature branch on `release/3.0.0`.
7. Do **not** commit changes to fully generated files (`sources.json`, `source_metadata.json`, `.github/source_owners.json`, `doc/ics/*.md`, pipeline `doc/source/<id>.md`). CI regenerates them after merge and a PR check rejects those edits. `README.md` / `info.md` country lists and `translations/*.json` `args_*` sections are also generated — leave them alone — but the intro, `options.step.init`, and `translation_templates/` are hand-maintained. Rebuild the frontend bundle with `npm run build` when you change `frontend/src`.
