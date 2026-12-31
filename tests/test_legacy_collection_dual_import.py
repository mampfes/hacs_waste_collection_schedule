import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENT_DIR = ROOT / "custom_components" / "waste_collection_schedule"


def test_legacy_collection_unified_across_dual_import_paths() -> None:
    """Top-level and custom_components import paths share LegacyCollection and strip trailing whitespace."""
    script = """
import datetime, importlib, sys, types
root, comp = sys.argv[1], sys.argv[2]
top_first = sys.argv[3] == "1"
sys.path.append(root)
sys.path.append(comp)
# Allow importing custom_components.waste_collection_schedule.waste_collection_schedule.*
# even in standalone environments without homeassistant installed.
try:
    import homeassistant  # noqa: F401
except ModuleNotFoundError:
    cc_pkg = types.ModuleType("custom_components")
    cc_pkg.__path__ = [f"{root}/custom_components"]
    wcs_outer = types.ModuleType("custom_components.waste_collection_schedule")
    wcs_outer.__path__ = [comp]
    sys.modules.setdefault("custom_components", cc_pkg)
    sys.modules.setdefault("custom_components.waste_collection_schedule", wcs_outer)

if top_first:
    top_pkg = importlib.import_module("waste_collection_schedule")
    top_col = importlib.import_module("waste_collection_schedule.collection")
    cc_shell = importlib.import_module(
        "custom_components.waste_collection_schedule.waste_collection_schedule.source_shell"
    )
else:
    cc_shell = importlib.import_module(
        "custom_components.waste_collection_schedule.waste_collection_schedule.source_shell"
    )
    top_pkg = importlib.import_module("waste_collection_schedule")
    top_col = importlib.import_module("waste_collection_schedule.collection")

assert top_col.LegacyCollection is cc_shell.LegacyCollection
entry = top_pkg.Collection(date=datetime.date(2026, 12, 31), t="Glas ")
assert isinstance(entry, cc_shell.LegacyCollection)

class _DummyIcsSource:
    def fetch(self):
        return [top_pkg.Collection(date=datetime.date(2026, 12, 31), t="Glas ")]

shell = cc_shell.SourceShell(
    source=_DummyIcsSource(),
    customize={},
    title="Test ICS",
    description="",
    url=None,
    calendar_title=None,
    unique_id="test_ics",
    day_offset=0,
)
shell.fetch()
assert len(shell._entries) == 1
assert shell._entries[0].type == "Glas"
"""
    for flag in ("1", "0"):
        proc = subprocess.run(
            [sys.executable, "-c", script, str(ROOT), str(COMPONENT_DIR), flag],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
