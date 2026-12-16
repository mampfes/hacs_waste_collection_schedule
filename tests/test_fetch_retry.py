import asyncio
import os
import sys
from datetime import date
from typing import Any, cast
from unittest.mock import AsyncMock, Mock, patch

import pytest

sys.path.append(
    os.path.join(
        os.path.dirname(__file__), "../custom_components/waste_collection_schedule"
    )
)

from waste_collection_schedule import Collection  # isort:skip
from waste_collection_schedule.source_shell import SourceShell  # isort:skip


def test_source_shell_fetch_reports_success_and_failure() -> None:
    class _Source:
        def __init__(self) -> None:
            self.should_fail = True

        def fetch(self):
            if self.should_fail:
                raise RuntimeError("temporary upstream failure")
            return [Collection(date=date(2026, 7, 20), t="Test collection")]

    source = _Source()
    shell = SourceShell(
        source=source,
        customize={},
        title="Test source",
        description="Test source",
        url=None,
        calendar_title=None,
        unique_id="test-source",
        day_offset=0,
    )

    assert shell.fetch() is False
    assert shell.refreshtime is None

    source.should_fail = False
    assert shell.fetch() is True
    assert shell.refreshtime is not None

    cached_entries = list(shell._entries)
    cached_refreshtime = shell.refreshtime
    source.should_fail = True

    assert shell.fetch() is False
    assert shell._entries == cached_entries
    assert shell.refreshtime is cached_refreshtime


def test_coordinator_allows_same_day_retry_after_failed_fetch() -> None:
    from custom_components.waste_collection_schedule import wcs_coordinator

    class _Hass:
        @staticmethod
        async def async_add_executor_job(target):
            return target()

    class _Shell:
        def __init__(self) -> None:
            self.fetch_results = iter((False, True))
            self.fetch_count = 0

        def fetch(self) -> bool:
            self.fetch_count += 1
            return next(self.fetch_results)

    async def _run() -> tuple[int, object]:
        coordinator = object.__new__(wcs_coordinator.WCSCoordinator)
        coordinator._hass = _Hass()
        coordinator._shell = cast(Any, _Shell())
        coordinator._last_fetch_date = None
        coordinator._fetch_interval_days = 1
        coordinator._update_sensors_callback = lambda *_: asyncio.sleep(0)

        with patch.object(wcs_coordinator, "get_device_key_store", return_value=None):
            await coordinator._fetch_now()
            assert coordinator._last_fetch_date is None

            await coordinator._fetch_now()
            assert coordinator._last_fetch_date is not None

            await coordinator._fetch_now()

        return coordinator.shell.fetch_count, coordinator._last_fetch_date

    fetch_count, last_fetch_date = asyncio.run(_run())

    assert fetch_count == 2
    assert last_fetch_date is not None


def test_coordinator_first_refresh_reports_failed_fetch() -> None:
    from custom_components.waste_collection_schedule import wcs_coordinator

    coordinator = object.__new__(wcs_coordinator.WCSCoordinator)
    coordinator._shell = cast(Any, type("Shell", (), {"title": "Test source"})())

    async def _run() -> None:
        with (
            patch.object(coordinator, "_fetch_now", AsyncMock(return_value=False)),
            pytest.raises(
                wcs_coordinator.UpdateFailed,
                match="Unable to fetch waste collection data from Test source",
            ),
        ):
            await coordinator._async_update_data()

    asyncio.run(_run())


def test_coordinator_starts_timers_only_after_successful_fetch() -> None:
    from custom_components.waste_collection_schedule import wcs_coordinator

    coordinator = object.__new__(wcs_coordinator.WCSCoordinator)
    coordinator._shell = cast(Any, type("Shell", (), {"title": "Test source"})())
    coordinator._async_track_timers = Mock()

    async def _run() -> None:
        with (
            patch.object(coordinator, "_fetch_now", AsyncMock(return_value=False)),
            pytest.raises(wcs_coordinator.UpdateFailed),
        ):
            await coordinator._async_update_data()
        coordinator._async_track_timers.assert_not_called()

        with patch.object(coordinator, "_fetch_now", AsyncMock(return_value=True)):
            await coordinator._async_update_data()
        coordinator._async_track_timers.assert_called_once_with()

    asyncio.run(_run())


def test_coordinator_shutdown_cancels_custom_timers() -> None:
    from custom_components.waste_collection_schedule import wcs_coordinator

    coordinator = object.__new__(wcs_coordinator.WCSCoordinator)
    unsubs = [Mock() for _ in range(4)]
    (
        coordinator._fetch_tracker,
        coordinator._day_switch_tracker,
        coordinator._midnight_tracker,
        coordinator._fetch_later_unsub,
    ) = unsubs

    coordinator._async_unsub_timers()

    for unsub in unsubs:
        unsub.assert_called_once_with()
    assert coordinator._fetch_tracker is None
    assert coordinator._day_switch_tracker is None
    assert coordinator._midnight_tracker is None
    assert coordinator._fetch_later_unsub is None


def test_yaml_api_retries_all_sources_after_partial_failure() -> None:
    from custom_components.waste_collection_schedule.waste_collection_api import (
        WasteCollectionApi,
    )

    class _Shell:
        def __init__(self, *results: bool) -> None:
            self.fetch_results = iter(results)
            self.fetch_count = 0

        def fetch(self) -> bool:
            self.fetch_count += 1
            return next(self.fetch_results)

    successful_shell = _Shell(True, True)
    recovering_shell = _Shell(False, True)
    api = object.__new__(WasteCollectionApi)
    api._source_shells = cast(Any, [successful_shell, recovering_shell])
    api._last_fetch_date = None
    api._fetch_interval_days = 1
    api._update_sensors_callback = lambda *_: None

    api._fetch()
    assert api._last_fetch_date is None

    api._fetch()
    assert api._last_fetch_date is not None

    api._fetch()
    assert successful_shell.fetch_count == 2
    assert recovering_shell.fetch_count == 2


def test_yaml_source_index_is_stable_when_a_source_fails_to_load(
    tmp_path, caplog
) -> None:
    from homeassistant.core import HomeAssistant

    from custom_components.waste_collection_schedule import init_yaml, sensor

    def static(waste_type: str) -> dict[str, Any]:
        return {"name": "static", "args": {"type": waste_type, "dates": ["2099-01-01"]}}

    config = init_yaml.CONFIG_SCHEMA(
        {
            "waste_collection_schedule": {
                "sources": [
                    {"name": "static", "args": {"no_such_argument": 1}},
                    static("Papier"),
                    static("Glas"),
                ],
                "sensors": [
                    {"name": "Default index"},
                    {"name": "Broken", "source_index": 0},
                    {"name": "Papier", "source_index": 1},
                    {"name": "Glas", "source_index": 2},
                    {"name": "Combined", "source_index": [0, 1, 2]},
                    {"name": "Out of range", "source_index": 3},
                ],
            }
        }
    )

    async def _run() -> tuple[dict[str, set[str]], int]:
        hass = HomeAssistant(str(tmp_path))
        entities: list[sensor.ScheduleSensor] = []
        try:
            with patch.object(init_yaml, "async_load_platform", AsyncMock()) as load:
                assert await init_yaml.async_setup(hass, config)
            for call in load.await_args_list:
                platform, discovery_info = call.args[1], call.args[3]
                if platform != "sensor":
                    continue
                setup = sensor.async_setup_platform(
                    hass, {}, entities.extend, discovery_info
                )
                if discovery_info["sensor_config"]["name"] == "Out of range":
                    with pytest.raises(ValueError, match=r"3 out of range \(0-2\)"):
                        await setup
                else:
                    await setup
            api = hass.data["waste_collection_schedule"]["YAML_CONFIG"]
            return {e.unique_id: e._aggregator.types for e in entities}, len(api.shells)
        finally:
            await hass.async_stop(force=True)

    types, loaded_sources = asyncio.run(_run())

    assert types == {
        "Papier": {"Papier"},
        "Glas": {"Glas"},
        "Combined": {"Papier", "Glas"},
    }
    assert loaded_sources == 2
    for name in ("Default index", "Broken", "Combined"):
        assert f"Sensor {name}: no data from source_index 0" in caplog.text
    for name in ("Papier", "Glas"):
        assert f"Sensor {name}:" not in caplog.text
