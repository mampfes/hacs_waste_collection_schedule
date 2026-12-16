import asyncio

from homeassistant.const import CONF_NAME

from custom_components.waste_collection_schedule.config_flow import (
    WasteCollectionConfigFlow,
)
from custom_components.waste_collection_schedule.const import (
    CONF_ALIAS,
    CONF_COLLECTION_TYPES,
    CONF_CUSTOMIZE,
    CONF_SENSORS,
    CONF_SOURCE_ARGS,
    CONF_SOURCE_NAME,
    CONF_TYPE,
    DOMAIN,
)


def test_reconfigure_keeps_the_title_and_updates_the_arguments(tmp_path) -> None:
    from inspect import signature
    from types import MappingProxyType
    from unittest.mock import Mock

    from homeassistant.config_entries import ConfigEntries, ConfigEntry
    from homeassistant.core import HomeAssistant

    old_args = {"type": "Paper", "dates": ["2099-01-01"]}
    new_args = {"type": "Paper", "dates": ["2099-02-02"]}
    # The arguments ConfigEntry requires differ between Home Assistant versions.
    entry_args = {
        "domain": DOMAIN,
        "title": "Grandma",
        "data": {CONF_SOURCE_NAME: "static", CONF_SOURCE_ARGS: old_args},
        "options": {},
        "source": "user",
        "unique_id": "fixture",
        "version": 1,
        "minor_version": 1,
        "discovery_keys": MappingProxyType({}),
        "subentries_data": [],
    }
    supported = signature(ConfigEntry).parameters
    entry = ConfigEntry(**{k: v for k, v in entry_args.items() if k in supported})

    async def reconfigure():
        hass = HomeAssistant(str(tmp_path))
        hass.config_entries = ConfigEntries(hass, {})
        hass.config_entries._entries[entry.entry_id] = entry
        hass.config_entries.async_schedule_reload = Mock()

        flow = WasteCollectionConfigFlow()
        flow.hass = hass
        flow.flow_id = "test"
        flow.handler = DOMAIN
        flow.context = {"source": "reconfigure", "entry_id": entry.entry_id}
        result = await flow.async_step_reconfigure(dict(new_args))
        await hass.async_stop(force=True)
        return result

    result = asyncio.run(reconfigure())

    assert (result["type"], result["reason"]) == ("abort", "reconfigure_successful")
    assert entry.data[CONF_SOURCE_ARGS] == new_args
    assert entry.title == "Grandma"


def test_every_abort_reason_has_a_text_in_every_language() -> None:
    """The frontend shows the raw key of an abort reason that has no text."""
    import json
    import re
    from pathlib import Path

    integration = (
        Path(__file__).resolve().parent.parent
        / "custom_components/waste_collection_schedule"
    )
    code = (integration / "config_flow.py").read_text(encoding="utf-8")
    reasons = set(re.findall(r'\breason="(\w+)"', code))
    assert "reconfigure_successful" in reasons
    # Raised inside Home Assistant by _abort_if_unique_id_configured().
    reasons.add("already_configured")

    for path in sorted((integration / "translations").glob("*.json")):
        texts = json.loads(path.read_text(encoding="utf-8"))["config"]["abort"]
        missing = sorted(reason for reason in reasons if not texts.get(reason))
        assert not missing, f"{path.name}: config.abort has no text for {missing}"


def test_sequential_config_flows_do_not_share_options() -> None:
    def make_flow(source_name: str, waste_type: str) -> WasteCollectionConfigFlow:
        flow = WasteCollectionConfigFlow()
        flow.flow_id = source_name
        flow.handler = DOMAIN
        flow._title = source_name
        flow._args_data = {CONF_SOURCE_NAME: source_name, CONF_SOURCE_ARGS: {}}
        flow._fetched_types = [waste_type]
        return flow

    async def run_flows() -> None:
        first = make_flow("test_paper_provider", "Paper")
        await first.async_step_flow_type(
            {"show_customize_config": True, "show_sensor_config": True}
        )
        await first.async_step_customize_select({CONF_TYPE: ["Paper"]})
        await first.async_step_customize({CONF_ALIAS: "Office paper"})
        first_entry = await first.async_step_sensor(
            {CONF_NAME: "Paper reminder", CONF_COLLECTION_TYPES: ["Office paper"]}
        )

        second = make_flow("test_glass_provider", "Glass")
        second_entry = await second.async_step_flow_type({})

        assert first_entry["options"][CONF_CUSTOMIZE] == {
            "Paper": {CONF_ALIAS: "Office paper"}
        }
        assert first_entry["options"][CONF_SENSORS] == [
            {CONF_NAME: "Paper reminder", CONF_COLLECTION_TYPES: ["Office paper"]}
        ]

        second_options = second_entry["options"]
        assert CONF_CUSTOMIZE not in second_options
        assert [sensor[CONF_NAME] for sensor in second_options[CONF_SENSORS]] == [
            "Glass"
        ]
        assert second_options[CONF_SENSORS][0][CONF_COLLECTION_TYPES] == ["Glass"]

    asyncio.run(run_flows())
