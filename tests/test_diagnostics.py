"""Offline config entry diagnostics with the real HA setup and cached calendar."""

import json
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from requests.exceptions import ConnectionError as RequestsConnectionError
from requests.exceptions import Timeout
from waste_collection_schedule import Collection
from waste_collection_schedule.exceptions import SourcePermanentError

from custom_components.waste_collection_schedule import diagnostics
from custom_components.waste_collection_schedule.const import DOMAIN


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "options": {
                "customize": {
                    "private-label": {
                        "alias": "private-alias",
                        "use_dedicated_calendar": True,
                    }
                },
                "fetch_interval_days": 3,
            }
        }
    ],
    indirect=True,
)
async def test_cached_diagnostics(ha, running_entry):
    entry, source = running_entry
    coordinator = ha.data[DOMAIN][entry.entry_id]
    ha.data[DOMAIN]["another-entry"] = object()
    calls = source.fetch_count
    report = await diagnostics.async_get_config_entry_diagnostics(ha, entry)
    assert source.fetch_count == calls
    assert report["environment"]["integration_version"]
    assert report["configuration"] == {
        "source": "ecoharmonogram_pl",
        "entry_state": "loaded",
        "version": entry.version,
        "minor_version": entry.minor_version,
        "configured_sensor_count": len(entry.options["sensors"]),
        "customization_count": 1,
        "alias_count": 1,
    }
    assert report["health"] == {
        "coordinator_update_success": True,
        "fetch_interval_days": 3,
        "has_source_refresh": True,
        "days_since_source_refresh": 0,
        "last_error_category": None,
        "dedicated_calendar_count": 1,
        "schedule": {
            "collection_count": 1,
            "upcoming_collection_count": 1,
            "days_until_last_collection": (date(2099, 1, 1) - date.today()).days,
        },
    }
    serialized = json.dumps(report)
    for private in ("private", "2099-01-01", "Custom paper", entry.entry_id, "fixture"):
        assert private not in serialized

    with patch.dict(ha.data[DOMAIN]):
        del ha.data[DOMAIN][entry.entry_id]
        assert (await diagnostics.async_get_config_entry_diagnostics(ha, entry))[
            "health"
        ] is None
    assert await ha.config_entries.async_unload(entry.entry_id)
    ha.data[DOMAIN][entry.entry_id] = coordinator
    assert (await diagnostics.async_get_config_entry_diagnostics(ha, entry))[
        "health"
    ] is None


@pytest.mark.asyncio
async def test_stale_and_empty_schedules(ha, running_entry, monkeypatch):
    entry, source = running_entry
    coordinator = ha.data[DOMAIN][entry.entry_id]
    shell = coordinator.shell
    monkeypatch.setattr(diagnostics, "date", Mock(today=lambda: date(2026, 1, 10)))
    shell._refreshtime = datetime(2026, 1, 7)
    shell._entries = [Collection(date(2026, 1, 8), "private")]
    coordinator.last_update_success = False
    shell._last_error = SourcePermanentError("private-url")
    calls = source.fetch_count
    report = await diagnostics.async_get_config_entry_diagnostics(ha, entry)
    assert "private" not in json.dumps(report)
    health = report["health"]
    assert health["days_since_source_refresh"] == 3
    assert health["last_error_category"] == "permanent"
    assert health["coordinator_update_success"] is False
    assert health["schedule"] == {
        "collection_count": 1,
        "upcoming_collection_count": 0,
        "days_until_last_collection": -2,
    }
    shell._entries = []
    report = await diagnostics.async_get_config_entry_diagnostics(ha, entry)
    assert report["health"]["schedule"] == {
        "collection_count": 0,
        "upcoming_collection_count": 0,
        "days_until_last_collection": None,
    }
    shell._refreshtime = None
    report = await diagnostics.async_get_config_entry_diagnostics(ha, entry)
    assert report["health"]["schedule"] is None
    assert report["health"]["days_since_source_refresh"] is None
    assert source.fetch_count == calls


@pytest.mark.parametrize(
    ("error", "category"),
    [
        (Timeout(), "timeout"),
        (RequestsConnectionError(), "connection"),
        (ValueError("private-url"), "other"),
    ],
)
def test_error_category(error, category):
    assert diagnostics._error_category(error) == category


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "customize"),
    [
        ("ics_abfall_kreis_kassel_de", None),
        ("https://private-url", {"private-label": None}),
    ],
)
async def test_failed_setup_does_not_expose_preset_or_arguments(
    ha, running_entry, name, customize
):
    entry = SimpleNamespace(
        entry_id="failed",
        state=ConfigEntryState.SETUP_ERROR,
        data={"name": name, "args": {"address": "private-address"}},
        options={"customize": customize, "sensors": None},
        version=2,
        minor_version=13,
    )
    report = await diagnostics.async_get_config_entry_diagnostics(ha, entry)
    assert report["health"] is None
    assert report["configuration"]["source"] is None
    assert report["configuration"]["configured_sensor_count"] is None
    assert report["configuration"]["alias_count"] is None
    assert "private" not in json.dumps(report)
