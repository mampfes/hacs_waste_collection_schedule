"""Selection made by tools/affected_sources.py, on a small library and the real one."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import affected_sources as tool  # noqa: E402

CORE = tool.CORE


@pytest.fixture
def graph(tmp_path):
    files = {
        "__init__.py": "",
        "parsers.py": "",
        "service/__init__.py": "",
        "service/Shared.py": "",
        "service/Platform.py": "from .Shared import helper\n",
        "service/Unused.py": "",
        "source/__init__.py": "",
        "source/alone.py": "from waste_collection_schedule import parsers\n",
        "source/direct.py": (
            "from waste_collection_schedule.service.Platform import Parser\n"
        ),
        "source/lazy.py": (
            "def f():\n    from waste_collection_schedule.service import Shared\n"
        ),
        "source/child.py": "from waste_collection_schedule.source import direct\n",
        "source/orphan.py": (
            "import waste_collection_schedule.service.Deleted as deleted\n"
        ),
        "source/any.py": (
            "import importlib\n"
            "def f(n):\n    return importlib.import_module('a.' + n)\n"
        ),
    }
    for name, text in files.items():
        path = tmp_path / CORE / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tool.ImportGraph(tmp_path)


@pytest.mark.parametrize(
    "paths,expected",
    [
        # "any" picks sources at run time, so it goes with every module.
        ([f"{CORE}source/alone.py"], "alone,any"),
        ([f"{CORE}source/direct.py"], "any,child,direct"),
        ([f"{CORE}source/brand_new.py"], "any,brand_new"),
        ([f"{CORE}service/Platform.py"], "any,child,direct"),
        ([f"{CORE}service/Shared.py"], "any,child,direct,lazy"),
        # Deleted, but still imported.
        ([f"{CORE}service/Deleted.py"], "any,orphan"),
        (["tests/fixtures/alone/case.json"], "alone"),
        (["tests/fixtures/alone/case.json", "doc/source/alone.md"], "alone"),
        (["README.md", "frontend/src/card.ts", "tests/test_tls.py"], "none"),
        ([f"{tool.COMPONENT}config_flow.py", f"{tool.COMPONENT}manifest.json"], "none"),
        (["tests/unpinned_interactions.py"], "none"),
        ([], "none"),
        ([f"{CORE}parsers.py"], "all"),
        ([f"{CORE}__init__.py"], "all"),
        ([f"{CORE}service/__init__.py"], "all"),
        ([f"{CORE}source/__init__.py"], "all"),
        ([f"{CORE}source/data.json"], "all"),
        ([f"{CORE}source/alone.py", "requirements.txt"], "all"),
        (["tests/cassette.py"], "all"),
        (["tests/test_offline_fixtures.py"], "all"),
        (["pytest.ini"], "all"),
        ([".github/workflows/validate.yaml"], "all"),
        (["tools/affected_sources.py"], "all"),
        (["something/new.txt"], "all"),
        # Never hand a name on that a shell or pytest could read differently.
        ([f"{CORE}source/$(id).py"], "all"),
        (["tests/fixtures/a b/case.json"], "all"),
    ],
)
def test_selection(graph, paths, expected):
    assert tool.select(paths, graph)[0] == expected


def test_the_real_library():
    graph = tool.ImportGraph()
    fixtures = {path.name for path in (ROOT / tool.FIXTURES).iterdir() if path.is_dir()}
    assert fixtures <= graph.sources

    def selected(path):
        return tool.select([CORE + path], graph)[0]

    # Everything the retrieve/parse/transform steps are made of is needed by all.
    for module in ("base_source", "parsers", "retrievers", "service/PdfPages"):
        assert selected(f"{module}.py") == "all"
    arcgis = set(selected("service/ArcGis.py").split(","))
    assert 10 < len(arcgis) < len(fixtures) / 2
    # offenbach_de is a subclass of insert_it_de's source.
    assert "offenbach_de" in selected("source/insert_it_de.py").split(",")


def test_replay_sources_keeps_the_selection_and_the_static_checks():
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "--collect-only",
            "-p",
            "no:cacheprovider",
            "tests/test_offline_fixtures.py",
            "--replay-sources",
            "koppl_at,reading_gov_uk",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    tests = [
        line.split("::", 1)[1] for line in result.stdout.splitlines() if "::" in line
    ]
    replayed = {name.split("[")[1].split("::")[0] for name in tests if "[" in name}
    assert replayed == {"koppl_at", "reading_gov_uk"}, result.stdout[-2000:]
    assert "test_the_unpinned_interaction_count_only_goes_down" in tests
