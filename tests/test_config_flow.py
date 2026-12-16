import asyncio
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest
from homeassistant.const import CONF_NAME

from custom_components.waste_collection_schedule import config_flow
from custom_components.waste_collection_schedule.config_flow import (
    _SOURCES,
    WasteCollectionConfigFlow,
)
from custom_components.waste_collection_schedule.const import (
    CONF_ALIAS,
    CONF_COLLECTION_TYPES,
    CONF_COUNTRY_NAME,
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


# --- selecting a region pre-fills that region's own arguments -----------------


class _StubHass:
    """The slice of HomeAssistant that the source and args steps touch."""

    class config:
        language = "en"

    @staticmethod
    async def async_add_executor_job(func, *args):
        return func(*args)


def _open_source_step(country: str) -> tuple[WasteCollectionConfigFlow, list[dict]]:
    """Pick ``country`` and return the flow plus the source dropdown's options."""
    flow = WasteCollectionConfigFlow()
    flow.flow_id = "test"
    flow.handler = DOMAIN
    flow.hass = cast(Any, _StubHass())
    asyncio.run(flow.async_step_user())
    form = cast(Any, asyncio.run(flow.async_step_user({CONF_COUNTRY_NAME: country})))
    (selector,) = form["data_schema"].schema.values()
    # The first option is the empty one shown before anything is selected.
    return flow, selector.config["options"][1:]


@pytest.mark.parametrize(
    ("country", "module", "title", "field", "expected"),
    [
        # "Triesen" is a prefix of "Triesenberg" and is listed first.
        ("Liechtenstein", "abfalltransport_li", "Triesen", "municipality", "triesen"),
        (
            "Liechtenstein",
            "abfalltransport_li",
            "Triesenberg",
            "municipality",
            "triesenberg",
        ),
        ("France", "clissonsevremaine_fr", "Clisson", "commune", "Clisson"),
        # The provider's own entry has no default_params, so nothing is pre-filled.
        (
            "France",
            "clissonsevremaine_fr",
            "Clisson Sèvre et Maine Agglo",
            "commune",
            None,
        ),
    ],
)
def test_selected_region_prefills_its_own_arguments(
    country: str, module: str, title: str, field: str, expected: str | None
) -> None:
    flow, options = _open_source_step(country)
    (value,) = [o["value"] for o in options if o["label"] == f"{title} ({module})"]

    form = cast(Any, asyncio.run(flow.async_step_source({CONF_SOURCE_NAME: value})))

    (marker,) = [m for m in form["data_schema"].schema if m == field]
    assert (marker.description or {}).get("suggested_value") == expected


@pytest.mark.parametrize("country", sorted(_SOURCES))
def test_every_source_option_resolves_to_its_own_default_params(
    country: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    flow, options = _open_source_step(country)
    flow.async_step_args = AsyncMock()  # type: ignore[method-assign]
    # The step rebuilds its form on every submission, and validating a dropdown of
    # over 1000 options each time would dominate the runtime. The form is not used.
    monkeypatch.setattr(config_flow, "SelectSelector", lambda config: str)
    entries = _SOURCES[country]

    # A few entries share module, title and id and differ only in default_params
    # (e.g. app_abfallplus_de lists "Prignitz" for three apps). Their dropdown
    # values are identical, so the flow cannot tell them apart and the first one
    # wins. That is a gap in the source data; it is expected here, not correct.
    expected: dict[str, dict[str, Any]] = {}
    for option, entry in zip(options, entries, strict=True):
        expected.setdefault(option["value"], entry["default_params"])

    async def select_each_option() -> dict[str, dict[str, Any]]:
        resolved = {}
        for value in expected:
            await flow.async_step_source({CONF_SOURCE_NAME: value})
            resolved[value] = flow._extra_info_default_params
        return resolved

    assert asyncio.run(select_each_option()) == expected
