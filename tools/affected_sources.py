#!/usr/bin/env python3
"""Tell which sources' cassettes a change can affect.

Replaying every cassette is the longest step in CI, and most PRs touch one
source. This maps the changed files to the sources whose replay they can
influence, following the imports between the modules of the core library:

* a source module or its cassettes: that source;
* a source or service module: every source importing it, directly or not;
* documentation, the frontend, the Home Assistant layer, unrelated tests: none;
* anything else, known or not: every source.

The last rule is the safety net. A path is only narrowed down when it is known
what it can influence, so a new kind of file costs time, never coverage. The
full replay runs after each merge.

Usage::

    python tools/affected_sources.py --base HEAD^1 [--head HEAD]

The working tree must be at ``--head``. Prints ``all``, ``none`` or a
comma-separated list, for ``pytest --replay-sources``; the reasons go to stderr.
"""

from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "waste_collection_schedule"
COMPONENT = f"custom_components/{PACKAGE}/"
CORE = f"{COMPONENT}{PACKAGE}/"
FIXTURES = "tests/fixtures/"

ALL = "all"
NONE = "none"

# Tests the replay itself is made of. Every other test module is not.
_REPLAY_TESTS = frozenset(
    {"tests/test_offline_fixtures.py", "tests/test_declared_waste_types.py"}
)
# Changing these cannot change what a cassette replays to. The unpinned count
# is compared with the committed cassettes in every run, selected or not.
_IRRELEVANT_FILES = frozenset(
    {
        ".gitattributes",
        ".gitignore",
        ".pre-commit-config.yaml",
        "pyrightconfig.json",
        "tests/unpinned_interactions.py",
    }
)
_IRRELEVANT_DIRS = (
    ".claude/",
    ".github/",
    "doc/",
    "frontend/",
    "images/",
    "tools/",
    "translation_templates/",
)
_RELEVANT_FILES = frozenset(
    {".github/workflows/validate.yaml", "tools/affected_sources.py"}
)
# What a module name may look like. The output ends up on a command line and
# file names come from the PR, so anything else is not passed on.
_NAME = re.compile(r"[A-Za-z0-9_-]+")


def _module_name(path: str) -> str:
    """``service.ArcGis`` for a file of the core library, "" for its root."""
    parts = path[len(CORE) : -len(".py")].split("/")
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _with_parents(module: str) -> Iterable[str]:
    """``module`` and its packages, whose ``__init__`` an import runs too."""
    parts = module.split(".")
    return (".".join(parts[:end]) for end in range(1, len(parts) + 1))


def _imports(path: Path, module: str) -> tuple[set[str], bool]:
    """Core modules a file names in an import, and if it imports dynamically.

    ``from x import y`` yields both ``x`` and ``x.y``, as either can be a
    module. Names that do not exist are kept: a module the change deletes is
    still found through the import left behind.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    package = (
        module.split(".") if path.name == "__init__.py" else module.split(".")[:-1]
    )
    found: set[str] = set()
    dynamic = False
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parents = package[: len(package) - node.level + 1]
                base = ".".join([PACKAGE, *parents, *([base] if base else [])])
            names = [base, *(f"{base}.{alias.name}" for alias in node.names)]
        elif isinstance(node, ast.Call):
            called = getattr(node.func, "attr", getattr(node.func, "id", None))
            dynamic = dynamic or called in ("import_module", "__import__")
        for name in names:
            if name.startswith(f"{PACKAGE}."):
                found.update(_with_parents(name[len(PACKAGE) + 1 :]))
    return found, dynamic


class ImportGraph:
    """Which core modules every source needs, from the import statements."""

    def __init__(self, root: Path = REPO_ROOT):
        self._imports: dict[str, set[str]] = {}
        dynamic = set()
        core = root / CORE
        for path in core.rglob("*.py"):
            relative = path.relative_to(root).as_posix()
            if relative.startswith(f"{CORE}test/"):
                continue
            module = _module_name(relative)
            self._imports[module], is_dynamic = _imports(path, module)
            if is_dynamic:
                dynamic.add(module)
        self._needs = {
            module[len("source.") :]: self._closure(module)
            for module in self._imports
            if module.startswith("source.")
        }
        # A source that picks its modules at run time can need any of them.
        self.dynamic = {
            source for source, needs in self._needs.items() if needs & dynamic
        }
        fixtures = root / FIXTURES
        # Only these are replayed: a legacy source has no cassettes.
        self.recorded = (
            {path.name for path in fixtures.iterdir() if path.is_dir()}
            if fixtures.is_dir()
            else set()
        )

    def _closure(self, module: str) -> set[str]:
        needs: set[str] = set()
        todo = list(_with_parents(module))
        while todo:
            current = todo.pop()
            if current not in needs:
                needs.add(current)
                todo.extend(self._imports.get(current, ()))
        return needs

    @property
    def sources(self) -> set[str]:
        return set(self._needs)

    def users_of(self, module: str) -> set[str]:
        return {source for source, needs in self._needs.items() if module in needs}


def affected(path: str, graph: ImportGraph) -> set[str] | None:
    """The sources a changed path can influence, or None for all of them."""
    if path in _RELEVANT_FILES:
        return None
    if path in _IRRELEVANT_FILES or path.startswith(_IRRELEVANT_DIRS):
        return set()
    if path.startswith(FIXTURES):
        source, _, file = path[len(FIXTURES) :].partition("/")
        return {source} if file else None
    if path.startswith("tests/"):
        is_test = re.fullmatch(r"tests/test_\w+\.py", path)
        return set() if is_test and path not in _REPLAY_TESTS else None
    if path.startswith(CORE):
        if path.startswith(f"{CORE}test/"):
            return set()
        if not path.endswith(".py"):
            return None
        module = _module_name(path)
        if not module.startswith(("source.", "service.")):
            return None
        users = graph.users_of(module)
        if module.startswith("source."):
            users.add(module[len("source.") :])
        return users | graph.dynamic
    if path.startswith(COMPONENT) or path.endswith(".md"):
        return set()
    return None


def select(paths: Iterable[str], graph: ImportGraph) -> tuple[str, list[str]]:
    """``(selection, reasons)`` for the changed paths."""
    selected: set[str] = set()
    reasons = []
    for path in paths:
        sources = affected(path, graph)
        if sources is None or (graph.recorded and sources >= graph.recorded):
            return ALL, [f"{path}: can affect every source"]
        if sources:
            names = ", ".join(sorted(sources)[:8])
            more = f" and {len(sources) - 8} more" if len(sources) > 8 else ""
            reasons.append(f"{path}: {names}{more}")
        selected |= sources
    unusual = sorted(name for name in selected if not _NAME.fullmatch(name))
    if unusual:
        return ALL, [f"unusual file name: {unusual[0]!r}"]
    return ",".join(sorted(selected)) or NONE, reasons


def changed_paths(base: str, head: str) -> list[str]:
    # Without rename detection a rename is a deletion and an addition, so the
    # users of the old name are found as well.
    diff = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", base, head],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return [path for path in diff.stdout.split("\0") if path]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", default="HEAD")
    args = parser.parse_args()
    paths = changed_paths(args.base, args.head)
    selection, reasons = select(paths, ImportGraph())
    print(f"{len(paths)} changed files", file=sys.stderr)
    for reason in reasons:
        print(f"  {reason!a}", file=sys.stderr)
    print(selection)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
