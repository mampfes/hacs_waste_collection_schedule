"""Sensors that merge the collections of several config entries."""

import asyncio
import sys
from datetime import date
from pathlib import Path
from threading import Event
from unittest.mock import patch

import pytest
import pytest_asyncio
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.helpers import entity_registry as er

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.append(
    str(Path(__file__).parents[1] / "custom_components/waste_collection_schedule")
)

from sensor_fixtures import entry_for
from sensor_fixtures import ha as ha
from waste_collection_schedule import Collection
from waste_collection_schedule.source_shell import SourceShell
from waste_collection_schedule.waste_types import GLASS, PAPER

from custom_components.waste_collection_schedule.const import DOMAIN
from custom_components.waste_collection_schedule.sensor_model import SensorConfig
from custom_components.waste_collection_schedule.sensor_options import SensorOptionsFlow

CREATE_SHELL = "custom_components.waste_collection_schedule.init_ui.SourceShell.create"


class Provider:
    def __init__(self, waste_type, day):
        self.waste_type = waste_type
        self.day = day
        self.error = None
        self.released = Event()
        self.released.set()

    def fetch(self):
        self.released.wait(5)
        if self.error:
            raise self.error
        return [Collection(date=date(2099, 1, self.day), waste_type=self.waste_type)]


def link_component(tmp_path):
    components = tmp_path / "custom_components"
    components.mkdir()
    (components / DOMAIN).symlink_to(
        Path(__file__).parents[1] / "custom_components" / DOMAIN,
        target_is_directory=True,
    )


@pytest_asyncio.fixture
async def two_entries(ha, tmp_path):
    """An entry with paper on the 5th, and one with glass on the 2nd."""
    link_component(tmp_path)
    providers = {"paper": Provider(PAPER, 5), "glass": Provider(GLASS, 2)}

    def create(source_name, customize, source_args, *args, **kwargs):
        name = source_args["provider"]
        return SourceShell(
            providers[name], customize, name, "Offline", None, name, name, 0
        )

    entries = {}
    for name in providers:
        entry = entry_for(ha, {"sensors": []})
        ha.config_entries.async_update_entry(
            entry,
            title=f"{name} town",
            unique_id=name,
            data={"name": "ecoharmonogram_pl", "args": {"provider": name}},
        )
        entries[name] = entry
    record = SensorConfig(
        name="Next anywhere",
        state_format="types",
        sources=[entries["glass"].entry_id],
    ).as_dict()
    ha.config_entries.async_update_entry(
        entries["paper"], options={"sensors": [record]}
    )
    with patch(CREATE_SHELL, side_effect=create):
        yield entries, providers, record
        for entry in entries.values():
            if entry.state is ConfigEntryState.LOADED:
                await ha.config_entries.async_unload(entry.entry_id)
        await ha.async_block_till_done()


def state_of(ha, entry, record):
    entity_id = er.async_get(ha).async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_sensor_{record['id']}"
    )
    return ha.states.get(entity_id) if entity_id else None


async def load(ha, *entries):
    for entry in entries:
        # the first setup loads the integration, and with it the other entries
        if entry.state is ConfigEntryState.NOT_LOADED:
            await ha.config_entries.async_setup(entry.entry_id)
            await ha.async_block_till_done()


@pytest.mark.asyncio
async def test_sensor_waits_for_a_source_that_is_still_loading(ha, two_entries):
    entries, providers, record = two_entries
    providers["glass"].released.clear()
    loading = asyncio.create_task(load(ha, entries["paper"]))
    try:
        async with asyncio.timeout(5):
            while entries["paper"].state is not ConfigEntryState.LOADED:
                await asyncio.sleep(0.01)
            while (state := state_of(ha, entries["paper"], record)) is None:
                await asyncio.sleep(0.01)
        # not "Paper": the glass collection is earlier, but not known yet
        assert entries["glass"].state is ConfigEntryState.SETUP_IN_PROGRESS
        assert state.state == "unavailable"
    finally:
        providers["glass"].released.set()
        await loading
    state = state_of(ha, entries["paper"], record)
    assert state.state == "Glass"
    assert [c["date"] for c in state.attributes["upcoming"]] == [
        "2099-01-02",
        "2099-01-05",
    ]


@pytest.mark.asyncio
async def test_sensor_follows_the_included_source(ha, two_entries):
    entries, providers, record = two_entries
    paper, glass = entries["paper"], entries["glass"]
    await load(ha, glass, paper)

    # a changed address replaces the coordinator and its schedule
    providers["other"] = Provider(GLASS, 9)
    assert await ha.config_entries.async_unload(glass.entry_id)
    ha.config_entries.async_update_entry(
        glass, data={**glass.data, "args": {"provider": "other"}}
    )
    await load(ha, glass)
    assert state_of(ha, paper, record).state == "Paper & Cardboard"
    assert len(state_of(ha, paper, record).attributes["upcoming"]) == 2

    await ha.config_entries.async_set_disabled_by(
        glass.entry_id, ConfigEntryDisabler.USER
    )
    await ha.async_block_till_done()
    assert len(state_of(ha, paper, record).attributes["upcoming"]) == 1
    await ha.config_entries.async_set_disabled_by(glass.entry_id, None)
    await ha.async_block_till_done()
    assert len(state_of(ha, paper, record).attributes["upcoming"]) == 2

    await ha.config_entries.async_remove(glass.entry_id)
    await ha.async_block_till_done()
    assert state_of(ha, paper, record).state == "Paper & Cardboard"
    assert len(state_of(ha, paper, record).attributes["upcoming"]) == 1


@pytest.mark.asyncio
async def test_a_failing_included_source_does_not_block_the_sensor(ha, two_entries):
    entries, providers, record = two_entries
    providers["glass"].error = RuntimeError("provider is down")
    await load(ha, entries["paper"], entries["glass"])
    assert entries["glass"].state is ConfigEntryState.SETUP_RETRY
    assert state_of(ha, entries["paper"], record).state == "Paper & Cardboard"


@pytest.mark.asyncio
async def test_options_offer_and_save_the_other_sources(ha, two_entries):
    entries, _, record = two_entries
    paper, glass = entries["paper"], entries["glass"]
    stale = {**record, "sources": [glass.entry_id, "removed_entry"]}
    ha.config_entries.async_update_entry(paper, options={"sensors": [stale]})
    ha.config_entries.async_update_entry(
        glass, options={"sensors": [], "calendar_title": "Second home"}
    )
    await load(ha, glass, paper)

    async def edit():
        flow = SensorOptionsFlow(paper)
        flow.hass = ha
        return flow, await flow.async_step_sensors(
            {"predefined": [], "edit_sensor": record["id"]}
        )

    flow, form = await edit()
    schema = form["data_schema"]
    offered = {
        str(key): [o["value"] for o in validator.config["options"]]
        for key, validator in schema.schema.items()
        if str(key) in ("sources", "types")
    }
    assert offered["sources"] == [glass.entry_id]
    assert "glass" in offered["types"]
    # two entries of one provider share a title, so the calendar title is shown
    sources = next(v for k, v in schema.schema.items() if str(k) == "sources")
    assert sources.config["options"][0]["label"] == "glass town (Second home)"

    submitted = schema({"name": record["name"]})
    assert submitted["sources"] == [glass.entry_id]
    saved = await flow.async_step_edit_sensor(submitted)
    assert saved["data"]["sensors"][0]["sources"] == [glass.entry_id]

    flow, _ = await edit()
    saved = await flow.async_step_edit_sensor({**submitted, "sources": []})
    ha.config_entries.async_update_entry(paper, options=saved["data"])
    await ha.async_block_till_done()
    assert state_of(ha, paper, record).state == "Paper & Cardboard"


@pytest.mark.asyncio
async def test_sources_are_not_offered_without_another_entry(ha):
    record = SensorConfig(name="Only one").as_dict()
    entry = entry_for(ha, {"sensors": [record]})
    flow = SensorOptionsFlow(entry)
    flow.hass = ha
    form = await flow.async_step_sensors(
        {"predefined": [], "edit_sensor": record["id"]}
    )
    assert "sources" not in {str(key) for key in form["data_schema"].schema}
