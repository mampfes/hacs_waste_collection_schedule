import asyncio
import os
import sys
from datetime import date, datetime, timedelta
from threading import Event
from typing import Any, cast
from unittest.mock import AsyncMock, Mock, patch

import pytest
from freezegun import freeze_time

sys.path.append(
    os.path.join(
        os.path.dirname(__file__), "../custom_components/waste_collection_schedule"
    )
)

from waste_collection_schedule import Collection  # isort:skip
from waste_collection_schedule.exceptions import SourcePermanentError  # isort:skip
from waste_collection_schedule.source_shell import (  # isort:skip
    Customize,
    SourceShell,
)
from waste_collection_schedule.waste_types import PAPER  # isort:skip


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


@pytest.mark.asyncio
async def test_coordinator_allows_same_day_retry_after_failed_fetch(ha) -> None:
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule import wcs_coordinator

    class _Source:
        def __init__(self) -> None:
            self.fetch_count = 0

        def fetch(self):
            self.fetch_count += 1
            if self.fetch_count == 1:
                raise RuntimeError("temporary upstream failure")
            return [Collection(date=date(2099, 1, 1), t="Test collection")]

    source = _Source()
    shell = SourceShell(
        source, {}, "Test source", "Test source", None, None, "retry", 0
    )
    coordinator = wcs_coordinator.WCSCoordinator(
        ha, entry_for(ha, {}), shell, ", ", "01:00", 1, 0, "10:00"
    )
    try:
        assert await coordinator._fetch_now() is False
        assert coordinator._last_fetch_date is None
        assert await coordinator._fetch_now() is True
        assert coordinator._last_fetch_date == date.today()
        assert await coordinator._fetch_now() is True
        assert source.fetch_count == 2
        assert coordinator._aggregator.get_upcoming()[0].date == date(2099, 1, 1)
    finally:
        await coordinator.async_shutdown()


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
    unsubs = [Mock() for _ in range(5)]
    (
        coordinator._fetch_tracker,
        coordinator._day_switch_tracker,
        coordinator._midnight_tracker,
        coordinator._fetch_later_unsub,
        coordinator._retry_unsub,
    ) = unsubs

    coordinator._async_unsub_timers()

    for unsub in unsubs:
        unsub.assert_called_once_with()
    assert coordinator._fetch_tracker is None
    assert coordinator._day_switch_tracker is None
    assert coordinator._midnight_tracker is None
    assert coordinator._fetch_later_unsub is None
    assert coordinator._retry_unsub is None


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


@pytest.mark.asyncio
@pytest.mark.parametrize("slow", [False, True])
@pytest.mark.parametrize("succeeds", [False, True])
async def test_provider_fetch_warning_is_delayed_once_and_cleared_on_completion(
    ha, monkeypatch, caplog, slow, succeeds
):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule import wcs_coordinator

    started = asyncio.Event()
    release = Event()

    class Source:
        def fetch(self):
            ha.loop.call_soon_threadsafe(started.set)
            if not release.wait(timeout=10):
                raise TimeoutError("Test did not release provider")
            if not succeeds:
                raise RuntimeError("Synthetic provider outage")
            return [Collection(date=date(2099, 1, 1), t="Paper")]

    shell = SourceShell(
        Source(), {}, "Test source", "Test source", None, None, "slow", 0
    )
    coordinator = wcs_coordinator.WCSCoordinator(
        ha, entry_for(ha, {}), shell, ", ", "01:00", 1, 0, "10:00"
    )
    loop_time = ha.loop.time
    elapsed = 0
    caplog.set_level("WARNING", logger=wcs_coordinator.__name__)

    def warnings():
        return [
            r.getMessage() for r in caplog.records if r.name == wcs_coordinator.__name__
        ]

    async def advance(seconds):
        nonlocal elapsed
        elapsed += seconds
        # Let the real event loop dispatch timers made due by the clock change.
        await asyncio.sleep(0)
        await asyncio.sleep(0)

    with monkeypatch.context() as clock:
        clock.setattr(ha.loop, "time", lambda: loop_time() + elapsed)
        task = ha.async_create_task(coordinator._fetch_now())
        try:
            await asyncio.wait_for(started.wait(), timeout=5)
            await advance(119)
            assert warnings() == []
            if slow:
                await advance(2)
                assert len(warnings()) == 1
                assert "Test source" in warnings()[0]
                assert "120 seconds" in warnings()[0]
                assert not task.done()
                await advance(120)
                assert len(warnings()) == 1
            release.set()
            assert await task is succeeds
            assert coordinator._last_fetch_date == (date.today() if succeeds else None)
            await advance(300)
            assert len(warnings()) == int(slow)
        finally:
            release.set()
            await task
            await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_cache_restores_entries_only_for_the_same_source_and_options(ha):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule import wcs_coordinator

    class _Source:
        def fetch(self):
            # two bins of one type on one day: the calendar merges them
            bins = []
            for label in ("Small bin", "Large bin"):
                bins.append(Collection(date=date(2099, 1, 1), waste_type=PAPER))
                bins[-1].set_original_label(label)
            bins[0].set_source_color("#123456")
            return [*bins, Collection(date=date(2099, 1, 8), t="Glass")]

    entry = entry_for(ha, {})
    data = {
        "name": "test",
        "args": {"street": "a", "password": "hunter2", "waste_type_ids": ["6"]},
    }
    ha.config_entries.async_update_entry(entry, data=data)
    source = _Source()

    def coordinator():
        shell = SourceShell(
            source, {}, "Test", "Test", None, None, "cache", 0, ignore_duplicates=True
        )
        return wcs_coordinator.WCSCoordinator(
            ha, entry, shell, ", ", "01:00", 1, 0, "10:00"
        )

    first = coordinator()
    assert await first._fetch_now()
    cache_file = ha.config.path(
        ".storage", f"waste_collection_schedule.cache.{entry.entry_id}"
    )
    with open(cache_file) as f:
        assert "hunter2" not in f.read()

    restarted = coordinator()
    assert await restarted.async_restore_cache()
    for attr in ("_entries", "_sensor_entries"):
        restored, fetched = getattr(restarted.shell, attr), getattr(first.shell, attr)
        assert restored == fetched
        assert [e.as_dict() for e in restored] == [e.as_dict() for e in fetched]
    assert len(restarted.shell._sensor_entries) > len(restarted.shell._entries)
    assert restarted.shell.raw_labels == ["Large bin", "Small bin"]
    assert restarted.shell.refreshtime == first.shell.refreshtime

    # malformed or incomplete payloads fall back to fetching
    store = wcs_coordinator.cache_store(ha, entry.entry_id)
    cached = await store.async_load()
    for broken in (["x"], {k: v for k, v in cached.items() if k != "raw_labels"}):
        await store.async_save(broken)
        assert not await coordinator().async_restore_cache()
    await store.async_save(cached)

    # the key covers exactly the source args and options that shape the entries
    def key(entry_data=data, **options):
        ha.config_entries.async_update_entry(entry, data=entry_data, options=options)
        return coordinator()._cache_key

    base = key()
    assert key({**data, "args": {"street": "x"}}) != base
    reordered = {"args": dict(reversed(data["args"].items())), "name": "test"}
    assert key(reordered) == base
    assert key(day_offset=1) != key()
    rules = {"Pa*": {"alias": "A"}, "P*": {"alias": "B"}}
    forward = key(customize=rules)
    key()  # HA ignores an update that only reorders a dict
    assert key(customize=dict(reversed(rules.items()))) != forward
    key()
    assert await coordinator().async_restore_cache()

    ha.config_entries.async_update_entry(
        entry, data={**data, "args": {**data["args"], "waste_type_ids": ["12"]}}
    )
    assert not await coordinator().async_restore_cache()
    ha.config_entries.async_update_entry(entry, data=data)

    # a fetch that outlives a reconfigure keeps the key it was started with
    running = coordinator()
    ha.config_entries.async_update_entry(entry, data={**data, "args": {"street": "x"}})
    assert await running._fetch_now()
    assert not await coordinator().async_restore_cache()

    # a cache with only past dates must not hide a broken setup
    ha.config_entries.async_update_entry(entry, data=data)
    stale = coordinator()
    source.fetch = lambda: [Collection(date=date(2000, 1, 1), t="Old")]
    assert await stale._fetch_now()
    assert not await coordinator().async_restore_cache()

    for c in (first, restarted, running, stale):
        await c.async_shutdown()


@pytest.mark.asyncio
@pytest.mark.parametrize("cached", [True, False])
async def test_restart_with_a_provider_that_never_answers_does_not_block_setup(
    running_entry, ha, monkeypatch, cached
):
    from homeassistant.config_entries import ConfigEntryState

    from custom_components.waste_collection_schedule import init_ui, wcs_coordinator
    from custom_components.waste_collection_schedule.const import DOMAIN

    entry, source = running_entry
    shell = ha.data[DOMAIN][entry.entry_id].shell
    assert await ha.config_entries.async_unload(entry.entry_id)
    # simulate a restart: no previous coordinator and no entries in memory
    ha.data[DOMAIN].pop(entry.entry_id)
    shell._entries = []
    if not cached:
        await wcs_coordinator.cache_store(ha, entry.entry_id).async_remove()

    release = Event()
    paper = Collection(date=date(2099, 1, 1), waste_type=PAPER)
    monkeypatch.setattr(source, "fetch", lambda: release.wait(10) and [paper])
    monkeypatch.setattr(init_ui, "FIRST_FETCH_TIMEOUT", 0.1)
    try:
        async with asyncio.timeout(5):
            assert await ha.config_entries.async_setup(entry.entry_id) is cached
        if cached:
            assert entry.state is ConfigEntryState.LOADED
            assert [e.date for e in shell._entries] == [date(2099, 1, 1)]
        else:
            assert entry.state is ConfigEntryState.SETUP_RETRY
            # the fetch outlives the timeout and fills the cache for the retry
            release.set()
            async with asyncio.timeout(5):
                while not await wcs_coordinator.cache_store(
                    ha, entry.entry_id
                ).async_load():
                    await asyncio.sleep(0.01)
    finally:
        release.set()
        await ha.async_block_till_done()


@pytest.mark.asyncio
async def test_fetch_with_retry_backs_off_until_a_fetch_succeeds(ha, monkeypatch):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule import wcs_coordinator

    class _Source:
        failures = 4

        def fetch(self):
            self.failures -= 1
            if self.failures >= 0:
                raise RuntimeError("Synthetic provider outage")
            return [Collection(date=date(2099, 1, 1), t="Paper")]

    delays = []
    monkeypatch.setattr(
        wcs_coordinator,
        "async_call_later",
        lambda _hass, delay, _action: delays.append(delay) or Mock(),
    )
    shell = SourceShell(_Source(), {}, "Test", "Test", None, None, "retry", 0)
    coordinator = wcs_coordinator.WCSCoordinator(
        ha, entry_for(ha, {}), shell, ", ", "01:00", 1, 0, "10:00"
    )
    try:
        for _ in range(5):
            await coordinator.async_fetch_with_retry()
        retries = [d for d in delays if d != wcs_coordinator.FETCH_WARNING_SECONDS]
        assert retries == [timedelta(minutes=m) for m in (5, 15, 60, 60)]
        assert coordinator._last_fetch_date == date.today()
        assert coordinator._retry_count == 0
    finally:
        await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_removing_the_entry_deletes_its_cache(running_entry, ha):
    from custom_components.waste_collection_schedule import wcs_coordinator

    entry, _source = running_entry
    store = wcs_coordinator.cache_store(ha, entry.entry_id)
    assert await store.async_load()
    await ha.config_entries.async_remove(entry.entry_id)
    assert await store.async_load() is None


@pytest.mark.asyncio
async def test_changed_source_args_do_not_wait_for_a_hung_fetch(ha):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule import wcs_coordinator

    started, release = asyncio.Event(), Event()

    class _Hung:
        def fetch(self):
            ha.loop.call_soon_threadsafe(started.set)
            release.wait(10)
            return [Collection(date=date(2099, 1, 1), t="Old address")]

    class _Fixed:
        def fetch(self):
            return [Collection(date=date(2099, 1, 1), t="New address")]

    entry = entry_for(ha, {})

    def coordinator(source):
        shell = SourceShell(source, {}, "Test", "Test", None, None, "args", 0)
        return wcs_coordinator.WCSCoordinator(
            ha, entry, shell, ", ", "01:00", 1, 0, "10:00"
        )

    old = coordinator(_Hung())
    hung = ha.async_create_task(old._fetch_now())
    try:
        await asyncio.wait_for(started.wait(), timeout=5)
        ha.config_entries.async_update_entry(entry, data={"name": "x", "args": {}})
        new = coordinator(_Fixed())
        async with asyncio.timeout(5):
            assert await new._fetch_now()
    finally:
        release.set()
        await hung
    # the old address's late result must not replace the new cache
    restarted = coordinator(_Fixed())
    assert await restarted.async_restore_cache()
    assert [e.type for e in restarted.shell._entries] == ["New address"]
    for c in (old, new, restarted):
        await c.async_shutdown()


@pytest.mark.asyncio
async def test_setup_retries_do_not_queue_fetches_behind_a_hung_one(
    running_entry, ha, monkeypatch
):
    from custom_components.waste_collection_schedule import init_ui, wcs_coordinator
    from custom_components.waste_collection_schedule.const import DOMAIN

    entry, source = running_entry
    assert await ha.config_entries.async_unload(entry.entry_id)
    ha.data[DOMAIN].pop(entry.entry_id)
    await wcs_coordinator.cache_store(ha, entry.entry_id).async_remove()

    release, calls = Event(), []
    monkeypatch.setattr(
        source, "fetch", lambda: calls.append(1) or (release.wait(10) and [])
    )
    monkeypatch.setattr(init_ui, "FIRST_FETCH_TIMEOUT", 0.1)
    try:
        for _ in range(4):
            await ha.config_entries.async_reload(entry.entry_id)
        fetches = [
            t
            for t in asyncio.all_tasks()
            if t.get_name() == "Waste collection provider fetch" and not t.done()
        ]
        assert len(fetches) == len(calls) == 1
    finally:
        release.set()
        await ha.async_block_till_done()


@pytest.mark.asyncio
@pytest.mark.parametrize("remove", [False, True])
async def test_in_progress_cache_write_is_ordered_with_reconfigure_or_removal(
    running_entry, ha, monkeypatch, remove
):
    from custom_components.waste_collection_schedule import wcs_coordinator
    from custom_components.waste_collection_schedule.const import DOMAIN

    entry, _source = running_entry
    old = ha.data[DOMAIN][entry.entry_id]
    writing, release = asyncio.Event(), asyncio.Event()
    save = old._store.async_save

    async def delayed_save(data):
        writing.set()
        await release.wait()
        await save(data)

    monkeypatch.setattr(old._store, "async_save", delayed_save)
    old._last_fetch_date = None
    fetching = ha.async_create_task(old._fetch_now())
    replacement = None
    changing = None
    try:
        await asyncio.wait_for(writing.wait(), timeout=5)
        assert await ha.config_entries.async_unload(entry.entry_id)
        if remove:
            changing = ha.async_create_task(
                ha.config_entries.async_remove(entry.entry_id)
            )
        else:
            ha.config_entries.async_update_entry(
                entry, data={**entry.data, "args": {"street": "new"}}
            )

            class Source:
                def fetch(self):
                    return [Collection(date=date(2099, 1, 1), t="New address")]

            shell = SourceShell(Source(), {}, "Test", "Test", None, None, "new", 0)
            replacement = wcs_coordinator.WCSCoordinator(
                ha, entry, shell, ", ", "01:00", 1, 0, "10:00"
            )
            changing = ha.async_create_task(replacement._fetch_now())

        # Neither operation may finish its disk work ahead of the older write.
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(asyncio.shield(changing), timeout=0.1)
        release.set()
        await fetching
        await changing

        if remove:
            assert (
                await wcs_coordinator.cache_store(ha, entry.entry_id).async_load()
                is None
            )
        else:
            assert await replacement.async_restore_cache()
            assert [e.type for e in replacement.shell._entries] == ["New address"]
    finally:
        release.set()
        await fetching
        if changing is not None:
            await changing
        if replacement is not None:
            await replacement.async_shutdown()


@pytest.mark.asyncio
@pytest.mark.parametrize("past_only", [False, True])
@pytest.mark.parametrize("release_before_retry", [False, True])
async def test_setup_retry_consumes_a_slow_success_without_upcoming_collections(
    running_entry, ha, monkeypatch, past_only, release_before_retry
):
    from homeassistant.config_entries import ConfigEntryState

    from custom_components.waste_collection_schedule import init_ui, wcs_coordinator
    from custom_components.waste_collection_schedule.const import DOMAIN

    entry, source = running_entry
    assert await ha.config_entries.async_unload(entry.entry_id)
    # The fixture reuses one shell; a real setup starts with an empty one.
    shell = ha.data[DOMAIN].pop(entry.entry_id).shell
    shell._entries = []
    shell._sensor_entries = []
    await wcs_coordinator.cache_store(ha, entry.entry_id).async_remove()

    release, calls = Event(), []
    result = [Collection(date=date(2000, 1, 1), t="Past")] if past_only else []

    def fetch():
        calls.append(1)
        assert release.wait(10)
        return result

    monkeypatch.setattr(source, "fetch", fetch)
    monkeypatch.setattr(init_ui, "FIRST_FETCH_TIMEOUT", 0.1)
    retry = None
    try:
        assert not await ha.config_entries.async_setup(entry.entry_id)
        assert entry.state is ConfigEntryState.SETUP_RETRY
        workers = [
            t
            for t in asyncio.all_tasks()
            if t.get_name() == "Waste collection provider fetch" and not t.done()
        ]
        assert len(workers) == 1
        if release_before_retry:
            release.set()
            await asyncio.gather(*workers)
        monkeypatch.setattr(init_ui, "FIRST_FETCH_TIMEOUT", 1)
        retry = ha.async_create_task(ha.config_entries.async_reload(entry.entry_id))
        if not release_before_retry:
            await asyncio.sleep(0.01)
            assert not retry.done()
            release.set()
        assert await asyncio.wait_for(asyncio.shield(retry), timeout=5)
        assert entry.state is ConfigEntryState.LOADED
        assert calls == [1]
        assert ha.data[DOMAIN][entry.entry_id].shell._entries == result
        # An empty/past disk cache still cannot mask an outage on a later restart.
        assert not await ha.data[DOMAIN][entry.entry_id].async_restore_cache()
    finally:
        release.set()
        if retry is not None:
            await retry
        await ha.async_block_till_done(wait_background_tasks=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("newer_version", [False, True])
async def test_unreadable_cache_does_not_block_a_live_fetch(
    running_entry, ha, monkeypatch, newer_version
):
    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.helpers.storage import Store

    from custom_components.waste_collection_schedule import wcs_coordinator
    from custom_components.waste_collection_schedule.const import DOMAIN

    entry, source = running_entry
    assert await ha.config_entries.async_unload(entry.entry_id)
    ha.data[DOMAIN].pop(entry.entry_id)
    store = wcs_coordinator.cache_store(ha, entry.entry_id)
    if newer_version:
        newer = Store(ha, wcs_coordinator.CACHE_STORAGE_VERSION + 1, store.key)
        await newer.async_save(await store.async_load())
    else:
        monkeypatch.setattr(
            store, "async_load", AsyncMock(side_effect=HomeAssistantError("Unreadable"))
        )
        monkeypatch.setattr(wcs_coordinator, "cache_store", lambda *_: store)
    calls = source.fetch_count
    assert await ha.config_entries.async_setup(entry.entry_id)
    assert source.fetch_count == calls + 1


@pytest.mark.asyncio
async def test_setup_retry_rebinds_adopted_entries_without_changing_previous_shell(ha):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule import wcs_coordinator

    source = Mock()
    source.fetch.return_value = [Collection(date=date(2099, 1, 1), waste_type=PAPER)]
    entry = entry_for(ha, {})

    def coordinator(language):
        shell = SourceShell(
            source,
            {},
            "Test",
            "Test",
            None,
            None,
            "retry",
            0,
            display_language=language,
        )
        return wcs_coordinator.WCSCoordinator(
            ha, entry, shell, ", ", "01:00", 1, 0, "10:00"
        )

    previous = coordinator("en")
    previous._setup_timed_out = True
    retry = coordinator("de")
    try:
        assert await previous._fetch_now()
        assert await retry._fetch_now()
        source.fetch.assert_called_once_with()
        for attr in ("_entries", "_sensor_entries"):
            assert [e.type for e in getattr(retry.shell, attr)] == [PAPER.names["de"]]
            assert [e.type for e in getattr(previous.shell, attr)] == [
                PAPER.names["en"]
            ]
    finally:
        await previous.async_shutdown()
        await retry.async_shutdown()


def _fetch_issue(ha, entry):
    from homeassistant.helpers import issue_registry as ir

    from custom_components.waste_collection_schedule.const import DOMAIN
    from custom_components.waste_collection_schedule.wcs_coordinator import (
        fetch_issue_id,
    )

    return ir.async_get(ha).async_get_issue(DOMAIN, fetch_issue_id(entry.entry_id))


OUTAGE = RuntimeError("Synthetic provider outage")
RETIRED_KEY = SourcePermanentError("Synthetic retired key")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "interval_days", "last_success_age_days", "raised"),
    [
        pytest.param(OUTAGE, 1, 2.9, False, id="short outage"),
        pytest.param(OUTAGE, 1, 3.1, True, id="past the threshold"),
        pytest.param(OUTAGE, 7, 8.9, False, id="long interval, short outage"),
        pytest.param(OUTAGE, 7, 9.1, True, id="long interval, past the threshold"),
        pytest.param(OUTAGE, 1, None, False, id="never succeeded"),
        pytest.param(RETIRED_KEY, 1, 1, True, id="permanent error"),
        pytest.param(RETIRED_KEY, 1, None, True, id="permanent, never succeeded"),
    ],
)
async def test_failed_fetch_raises_a_repair_issue(
    ha, error, interval_days, last_success_age_days, raised
):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule import wcs_coordinator

    source = Mock()
    source.fetch.side_effect = error
    shell = SourceShell(source, {}, "Test", "Test", None, None, "issue", 0)
    if last_success_age_days is not None:
        shell._refreshtime = datetime.now() - timedelta(days=last_success_age_days)
    entry = entry_for(ha, {})
    coordinator = wcs_coordinator.WCSCoordinator(
        ha, entry, shell, ", ", "01:00", interval_days, 0, "10:00"
    )
    try:
        assert not await coordinator._fetch_now()
        issue = _fetch_issue(ha, entry)
        assert (issue is not None) is raised
        if raised:
            assert issue.translation_placeholders == {
                "title": "My collection",
                "error": f"{type(error).__name__}: {error}",
                "last_success": (
                    shell.refreshtime.strftime("%Y-%m-%d %H:%M")
                    if shell.refreshtime
                    else "unknown"
                ),
            }
    finally:
        await coordinator.async_shutdown()


@pytest.mark.asyncio
async def test_fetch_repair_issue_keeps_the_error_short_and_on_one_line(ha):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule import wcs_coordinator

    source = Mock()
    source.fetch.side_effect = SourcePermanentError(
        "Rejected:\n\n<html>\r\n\t" + "x" * 1000
    )
    shell = SourceShell(source, {}, "Test", "Test", None, None, "issue", 0)
    entry = entry_for(ha, {})
    coordinator = wcs_coordinator.WCSCoordinator(
        ha, entry, shell, ", ", "01:00", 1, 0, "10:00"
    )
    try:
        assert not await coordinator._fetch_now()
        error = _fetch_issue(ha, entry).translation_placeholders["error"]
        assert error.startswith("SourcePermanentError: Rejected: <html> xxx")
        assert error.endswith("x…")
        assert len(error) == wcs_coordinator.FETCH_ISSUE_ERROR_LENGTH
    finally:
        await coordinator.async_shutdown()


@pytest.mark.asyncio
@pytest.mark.parametrize("cleared_by", ["success", "unload", "removal"])
async def test_fetch_repair_issue_is_cleared(
    running_entry, ha, monkeypatch, cleared_by
):
    from custom_components.waste_collection_schedule.const import DOMAIN

    entry, source = running_entry
    coordinator = ha.data[DOMAIN][entry.entry_id]
    coordinator._last_fetch_date = None
    with monkeypatch.context() as outage:
        outage.setattr(source, "fetch", Mock(side_effect=RETIRED_KEY))
        assert not await coordinator._fetch_now()
    assert _fetch_issue(ha, entry) is not None

    if cleared_by == "success":
        assert await coordinator._fetch_now()
    elif cleared_by == "unload":
        assert await ha.config_entries.async_unload(entry.entry_id)
    else:
        await ha.config_entries.async_remove(entry.entry_id)
    assert _fetch_issue(ha, entry) is None


@pytest.mark.asyncio
async def test_last_success_age_survives_a_restart(running_entry, ha, monkeypatch):
    from homeassistant.config_entries import ConfigEntryState

    from custom_components.waste_collection_schedule import wcs_coordinator
    from custom_components.waste_collection_schedule.const import DOMAIN

    entry, source = running_entry
    assert await ha.config_entries.async_unload(entry.entry_id)
    ha.data[DOMAIN].pop(entry.entry_id)
    store = wcs_coordinator.cache_store(ha, entry.entry_id)
    last_success = (datetime.now() - timedelta(days=4)).isoformat()
    await store.async_save({**await store.async_load(), "refreshtime": last_success})

    monkeypatch.setattr(source, "fetch", Mock(side_effect=OUTAGE))
    assert await ha.config_entries.async_setup(entry.entry_id)
    await ha.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED
    assert _fetch_issue(ha, entry) is not None


@pytest.mark.asyncio
async def test_permanent_error_during_setup_is_reported_until_removal(
    running_entry, ha, monkeypatch
):
    from homeassistant.config_entries import ConfigEntryState

    from custom_components.waste_collection_schedule import wcs_coordinator
    from custom_components.waste_collection_schedule.const import DOMAIN

    entry, source = running_entry
    assert await ha.config_entries.async_unload(entry.entry_id)
    ha.data[DOMAIN].pop(entry.entry_id)
    await wcs_coordinator.cache_store(ha, entry.entry_id).async_remove()

    monkeypatch.setattr(source, "fetch", Mock(side_effect=RETIRED_KEY))
    assert not await ha.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert _fetch_issue(ha, entry) is not None
    await ha.config_entries.async_remove(entry.entry_id)
    assert _fetch_issue(ha, entry) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("removed", [False, True])
async def test_permanent_error_after_the_setup_timeout_is_reported(
    running_entry, ha, monkeypatch, removed
):
    from homeassistant.config_entries import ConfigEntryState

    from custom_components.waste_collection_schedule import init_ui, wcs_coordinator
    from custom_components.waste_collection_schedule.const import DOMAIN

    entry, source = running_entry
    assert await ha.config_entries.async_unload(entry.entry_id)
    ha.data[DOMAIN].pop(entry.entry_id)
    await wcs_coordinator.cache_store(ha, entry.entry_id).async_remove()

    release = Event()

    def fetch():
        assert release.wait(10)
        raise RETIRED_KEY

    monkeypatch.setattr(source, "fetch", fetch)
    monkeypatch.setattr(init_ui, "FIRST_FETCH_TIMEOUT", 0.1)
    try:
        assert not await ha.config_entries.async_setup(entry.entry_id)
        assert entry.state is ConfigEntryState.SETUP_RETRY
        assert _fetch_issue(ha, entry) is None
        if removed:
            await ha.config_entries.async_remove(entry.entry_id)
    finally:
        release.set()
        await ha.async_block_till_done(wait_background_tasks=True)
    assert (_fetch_issue(ha, entry) is None) is removed


@pytest.mark.asyncio
async def test_removed_entry_whose_unload_failed_raises_no_repair_issue(
    running_entry, ha, monkeypatch
):
    from custom_components.waste_collection_schedule import init_ui
    from custom_components.waste_collection_schedule.const import DOMAIN

    entry, source = running_entry
    coordinator = ha.data[DOMAIN][entry.entry_id]
    monkeypatch.setattr(
        ha.config_entries, "async_unload_platforms", AsyncMock(return_value=False)
    )
    assert not await init_ui.async_unload_entry(ha, entry)
    await init_ui.async_remove_entry(ha, entry)
    try:
        coordinator._last_fetch_date = None
        monkeypatch.setattr(source, "fetch", Mock(side_effect=RETIRED_KEY))
        assert not await coordinator._fetch_now()
        assert _fetch_issue(ha, entry) is None
    finally:
        await coordinator.async_shutdown()


def test_abfall_io_reports_a_rejected_key_as_permanent() -> None:
    from waste_collection_schedule.service.AbfallIO import AbfallIoRetriever
    from waste_collection_schedule.service.AbfallIOGraphQL import (
        AbfallIoGraphQLRetriever,
    )

    source = Mock(params={"key": "retired", "idHouseNumber": 1})
    source.session.get.return_value.status_code = 401
    source.session.post.return_value.status_code = 401
    for retriever in (AbfallIoRetriever(), AbfallIoGraphQLRetriever()):
        with pytest.raises(SourcePermanentError, match="retired"):
            retriever(source)


def _legacy_schedule_key(source, options, rules):
    import hashlib
    import json

    dump = json.dumps(
        [source, options, list(rules.items())], sort_keys=True, default=str
    )
    return hashlib.sha256(dump.encode()).hexdigest()


def test_schedule_cache_key_recovers_reordered_exact_rules():
    from waste_collection_schedule.schedule_cache_key import ScheduleCacheKey

    source = {"name": "fixture", "args": {"city": "Falkenau"}}
    options = {
        "day_offset": None,
        "ignore_duplicates": None,
        "show_original_label": None,
    }
    rules = {
        "general_waste": {"alias": "Restmüll", "show": True},
        "paper": {"alias": "Papier", "show": True},
        "recyclables": {"alias": "Leichtstoffe", "show": True},
        "organic": {"show": False},
    }
    old = _legacy_schedule_key(source, options, rules)
    reordered = dict(sorted(rules.items()))
    before = ScheduleCacheKey(source, options, rules)
    after = ScheduleCacheKey(source, options, reordered)
    assert old != after.digest
    assert before.digest == after.digest
    assert after.matches(old)
    assert not ScheduleCacheKey(
        {**source, "args": {"city": "Other"}}, options, reordered
    ).matches(old)
    assert not ScheduleCacheKey(
        source, {**options, "day_offset": 1}, reordered
    ).matches(old)
    assert not ScheduleCacheKey(
        source, options, {**reordered, "organic": {"show": True}}
    ).matches(old)
    assert not after.matches(None)
    rules["organic"]["show"] = True
    assert before.digest == after.digest and before.matches(old)


def test_schedule_cache_key_keeps_wildcard_priority_and_bounds_legacy_search():
    from waste_collection_schedule.schedule_cache_key import ScheduleCacheKey

    original = {
        "paper": {"alias": "A"},
        "P*": {"show": False},
        "?aper": {"show": True},
        "organic": {"show": False},
    }
    source, options = {}, {}
    old = _legacy_schedule_key(source, options, original)
    same_priority = {k: original[k] for k in ("organic", "P*", "paper", "?aper")}
    different_priority = {k: original[k] for k in ("?aper", "paper", "P*", "organic")}
    first = ScheduleCacheKey(source, options, original)
    second = ScheduleCacheKey(source, options, same_priority)
    reversed_globs = ScheduleCacheKey(source, options, different_priority)
    assert first.digest == second.digest
    assert second.matches(old)
    assert reversed_globs.digest != first.digest
    assert not reversed_globs.matches(old)
    assert not reversed_globs.matches(first.digest)
    many = {str(i): {"show": True} for i in range(7)}
    descending = dict(reversed(many.items()))
    assert (
        ScheduleCacheKey(source, options, many).digest
        == ScheduleCacheKey(source, options, descending).digest
    )
    assert not ScheduleCacheKey(source, options, many).matches(
        _legacy_schedule_key(source, options, descending)
    )
    assert ScheduleCacheKey(source, options, descending).matches(
        _legacy_schedule_key(source, options, descending)
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize(
    "running_entry",
    [
        {
            "options": {
                "customize": {
                    "general_waste": {"show": True},
                    "paper": {"show": True, "use_dedicated_calendar": True},
                    "recyclables": {"show": True},
                    "organic": {"show": False},
                }
            }
        }
    ],
    indirect=True,
)
async def test_restart_after_config_storage_reorders_exact_rules(
    running_entry, ha, monkeypatch, legacy
):
    import json

    from homeassistant.config_entries import ConfigEntryState
    from homeassistant.helpers import entity_registry as er

    from custom_components.waste_collection_schedule import init_ui, wcs_coordinator
    from custom_components.waste_collection_schedule.const import DOMAIN

    entry, source = running_entry
    shell = ha.data[DOMAIN][entry.entry_id].shell
    registry = er.async_get(ha)
    ids = {
        e.entity_id
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        if ha.states.get(e.entity_id) is not None
    }
    assert ids
    store = wcs_coordinator.cache_store(ha, entry.entry_id)
    saved = await store.async_load()
    options = dict(entry.options)
    if legacy:
        saved["key"] = _legacy_schedule_key(
            dict(entry.data),
            {k: options.get(k) for k in wcs_coordinator.CACHE_KEY_OPTIONS},
            options["customize"],
        )
        await store.async_save(saved)
    assert await ha.config_entries.async_unload(entry.entry_id)
    ha.data[DOMAIN].pop(entry.entry_id)
    # Model HA's on-disk JSON sort and a fresh ConfigEntry on boot. Update the
    # unloaded test entry via an intermediate value because HA ignores purely
    # order-only dict changes in async_update_entry.
    persisted = json.loads(json.dumps(options, sort_keys=True))
    assert list(options["customize"]) != list(persisted["customize"])
    ha.config_entries.async_update_entry(entry, options={**options, "customize": {}})
    ha.config_entries.async_update_entry(entry, options=persisted)
    assert list(entry.options["customize"]) == list(persisted["customize"])
    shell._entries = []
    shell._sensor_entries = []
    release = Event()

    def unavailable():
        assert release.wait(10)
        raise RuntimeError("Synthetic provider outage")

    monkeypatch.setattr(source, "fetch", unavailable)
    monkeypatch.setattr(init_ui, "FIRST_FETCH_TIMEOUT", 0.1)
    try:
        async with asyncio.timeout(5):
            assert await ha.config_entries.async_setup(entry.entry_id)
        assert entry.state is ConfigEntryState.LOADED
        assert [e.date for e in shell._entries] == [date(2099, 1, 1)]
        assert all(
            ha.states.get(eid) is not None and ha.states.get(eid).state != "unavailable"
            for eid in ids
        )
    finally:
        release.set()
        await ha.async_block_till_done()


class _YearSource:
    """Serve the given dates, like a provider that drops the current year early."""

    def __init__(self, *dates: date, keep: bool = True) -> None:
        self.KEEP_CURRENT_YEAR = keep
        self.dates = dates

    def fetch(self):
        return [Collection(date=d, waste_type=PAPER) for d in self.dates]


def _year_shell(source, customize=None, day_offset=0) -> SourceShell:
    return SourceShell(
        source, customize or {}, "Test", "Test", None, None, "year", day_offset
    )


def _dates(shell: SourceShell) -> list[date]:
    assert shell._entries == shell._sensor_entries
    return sorted(e.date for e in shell._entries)


PAST, TODAY, DEC_31 = date(2026, 12, 2), date(2026, 12, 9), date(2026, 12, 31)
NEXT_YEAR = date(2027, 1, 7)


@pytest.mark.parametrize(
    ("keep", "fetched", "expected"),
    [
        pytest.param(False, [NEXT_YEAR], [NEXT_YEAR], id="flag off"),
        pytest.param(True, [NEXT_YEAR], [TODAY, DEC_31, NEXT_YEAR], id="next year"),
        pytest.param(
            True,
            [date(2026, 12, 30), NEXT_YEAR],
            [date(2026, 12, 30), NEXT_YEAR],
            id="current year still published",
        ),
        pytest.param(
            True, [PAST, NEXT_YEAR], [PAST, NEXT_YEAR], id="only past dates this year"
        ),
    ],
)
def test_rest_of_the_current_year_is_kept_only_if_the_provider_dropped_it(
    caplog, keep, fetched, expected
) -> None:
    caplog.set_level("INFO", logger="waste_collection_schedule.source_shell")
    source = _YearSource(PAST, TODAY, DEC_31, keep=keep)
    shell = _year_shell(source)
    with freeze_time(TODAY):
        assert shell.fetch()
        source.dates = fetched
        for _ in range(2):  # the next daily fetch neither loses nor repeats them
            assert shell.fetch()
            assert _dates(shell) == expected
    message = "kept 2 collections of the current year from the previous fetch"
    assert (message in caplog.text) is (TODAY in expected)


@pytest.mark.parametrize("keep", [False, True])
def test_empty_fetch_does_not_replace_upcoming_collections(caplog, keep) -> None:
    source = _YearSource(PAST, TODAY, DEC_31, keep=keep)
    shell = _year_shell(source)
    with freeze_time(TODAY):
        assert shell.fetch()
        refreshed = shell.refreshtime
        source.dates = ()
        assert not shell.fetch()
        assert _dates(shell) == [PAST, TODAY, DEC_31]
        assert shell.refreshtime is refreshed
        assert isinstance(shell.last_error, ValueError)
        assert "Test returned no collections, keeping 2 upcoming" in caplog.text

        source.dates = (NEXT_YEAR,)
        assert shell.fetch()
        assert shell.last_error is None


def test_empty_fetch_is_accepted_without_upcoming_collections() -> None:
    source = _YearSource()
    shell = _year_shell(source)
    with freeze_time(TODAY):
        assert shell.fetch()  # e.g. a new entry outside the collection season
        source.dates = (PAST, TODAY)
        assert shell.fetch()
    source.dates = ()
    with freeze_time(DEC_31):
        assert shell.fetch()
        assert _dates(shell) == []
        assert shell.last_error is None


@pytest.mark.asyncio
async def test_empty_fetch_keeps_the_cache_and_allows_a_same_day_retry(ha) -> None:
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule import wcs_coordinator

    source = _YearSource(date(2099, 1, 1))
    entry = entry_for(ha, {})

    def coordinator():
        return wcs_coordinator.WCSCoordinator(
            ha, entry, _year_shell(source), ", ", "01:00", 1, 0, "10:00"
        )

    first, restarted = coordinator(), coordinator()
    try:
        assert await first._fetch_now()
        first._last_fetch_date = yesterday = date.today() - timedelta(days=1)
        source.dates = ()
        assert not await first._fetch_now()
        assert first._last_fetch_date == yesterday

        assert await restarted.async_restore_cache()
        assert not await restarted._fetch_now()
        assert _dates(restarted.shell) == [date(2099, 1, 1)]

        source.dates = (date(2099, 1, 2),)
        assert await first._fetch_now()
        assert _dates(first.shell) == [date(2099, 1, 2)]
    finally:
        await first.async_shutdown()
        await restarted.async_shutdown()


def test_yaml_api_fetches_again_on_the_day_of_an_empty_fetch() -> None:
    from custom_components.waste_collection_schedule.waste_collection_api import (
        WasteCollectionApi,
    )

    source = _YearSource(TODAY, DEC_31)
    shell = _year_shell(source)
    api = object.__new__(WasteCollectionApi)
    api._source_shells = [shell]
    api._last_fetch_date = None
    api._fetch_interval_days = 1
    api._update_sensors_callback = lambda *_: None
    with freeze_time(TODAY):
        api._fetch()
    source.dates = ()
    with freeze_time(TODAY + timedelta(days=1)):
        api._fetch()
        assert _dates(shell) == [TODAY, DEC_31]
        source.dates = (DEC_31, NEXT_YEAR)
        api._fetch()
        assert _dates(shell) == [DEC_31, NEXT_YEAR]


def test_kept_collections_expire_with_the_year() -> None:
    source = _YearSource(TODAY, DEC_31)
    shell = _year_shell(source)
    with freeze_time(TODAY):
        shell.fetch()
    source.dates = (NEXT_YEAR,)
    with freeze_time(DEC_31):
        shell.fetch()
        assert _dates(shell) == [DEC_31, NEXT_YEAR]
    with freeze_time("2027-01-01"):
        shell.fetch()
        assert _dates(shell) == [NEXT_YEAR]


def test_nothing_is_kept_without_a_previous_fetch() -> None:
    shell = _year_shell(_YearSource(NEXT_YEAR))
    with freeze_time(TODAY):
        shell.fetch()
    assert _dates(shell) == [NEXT_YEAR]


def test_customization_does_not_affect_whether_the_current_year_is_kept() -> None:
    # An offset moves Jan 1 into the current year: still a next-year-only fetch.
    source = _YearSource(date(2026, 12, 20))
    shell = _year_shell(source, day_offset=-1)
    with freeze_time(TODAY):
        shell.fetch()
        source.dates = (date(2027, 1, 1),)
        for _ in range(2):
            shell.fetch()
            assert _dates(shell) == [date(2026, 12, 19), DEC_31]

    # A hidden type still shows that the provider publishes the current year.
    source = _YearSource(TODAY)
    shell = _year_shell(source, {"Glass": Customize("Glass", show=False)})
    with freeze_time(TODAY):
        shell.fetch()
        published = [
            Collection(date=DEC_31, t="Glass"),
            Collection(date=NEXT_YEAR, waste_type=PAPER),
        ]
        with patch.object(source, "fetch", return_value=published):
            shell.fetch()
    assert _dates(shell) == [NEXT_YEAR]


@pytest.mark.asyncio
async def test_kept_current_year_survives_a_restart_and_the_next_fetch(ha):
    from sensor_fixtures import entry_for

    from custom_components.waste_collection_schedule import wcs_coordinator

    today = date.today()
    rest = [today, date(today.year, 12, 31)]
    next_year = date(today.year + 1, 1, 7)
    source = _YearSource(*rest)
    entry = entry_for(ha, {})

    def coordinator():
        return wcs_coordinator.WCSCoordinator(
            ha, entry, _year_shell(source), ", ", "01:00", 1, 0, "10:00"
        )

    first, restarted = coordinator(), coordinator()
    try:
        assert await first._fetch_now()
        source.dates = (next_year,)
        first._last_fetch_date = None
        assert await first._fetch_now()

        assert await restarted.async_restore_cache()
        assert _dates(restarted.shell) == [*rest, next_year]
        assert await restarted._fetch_now()
        assert _dates(restarted.shell) == [*rest, next_year]
    finally:
        await first.async_shutdown()
        await restarted.async_shutdown()


def test_aw_harburg_de_keeps_the_current_year() -> None:
    from waste_collection_schedule.base_source import BaseSource
    from waste_collection_schedule.source.aw_harburg_de import Source

    assert BaseSource.KEEP_CURRENT_YEAR is False
    assert Source.KEEP_CURRENT_YEAR is True
