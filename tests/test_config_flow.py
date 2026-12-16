import asyncio
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest
from homeassistant.const import CONF_NAME

from custom_components.waste_collection_schedule.config_flow import (
    WasteCollectionConfigFlow,
)
from custom_components.waste_collection_schedule.const import (
    CONF_ALIAS,
    CONF_COLLECTION_TYPES,
    CONF_COUNTRY_NAME,
    CONF_CUSTOMIZE,
    CONF_SENSORS,
    CONF_SOURCE_ARGS,
    CONF_SOURCE_CALENDAR_TITLE,
    CONF_SOURCE_NAME,
    CONF_TYPE,
    DOMAIN,
)

# Importing the integration above makes its inner library importable.
from waste_collection_schedule.exceptions import (  # isort:skip
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)


# --- the argument form shown again after a validation error -------------------


def _reject(monkeypatch: pytest.MonkeyPatch, source: str, error: Exception) -> None:
    """Let ``source`` answer every fetch with ``error``."""

    def fetch(self):
        raise error

    monkeypatch.setattr(
        f"waste_collection_schedule.source.{source}.Source.fetch", fetch
    )


def _flow(entry_data: dict | None = None) -> WasteCollectionConfigFlow:
    """Return a flow on a stub of Home Assistant that holds one saved entry."""
    hass = AsyncMock()
    hass.config.language = "en"
    hass.config_entries.async_get_entry = lambda entry_id: AsyncMock(data=entry_data)
    hass.async_add_executor_job.side_effect = lambda func, *args: func(*args)

    flow = WasteCollectionConfigFlow()
    flow.flow_id = "test"
    flow.handler = DOMAIN
    flow.context = cast(Any, {"entry_id": "entry"})
    flow.hass = hass
    flow.async_set_unique_id = AsyncMock()  # type: ignore[method-assign]
    return flow


async def _submit(flow: WasteCollectionConfigFlow, form: Any, user_input: dict) -> Any:
    """Submit a form the way Home Assistant does: validate it, then call its step."""
    step = getattr(flow, "async_step_" + form["step_id"])
    return await step(form["data_schema"](user_input))


async def _submit_setup(country: str, source: str, title: str, user_input: dict) -> Any:
    """Walk the setup dialog to the argument form of ``source`` and submit it."""
    flow = _flow()
    form = await flow.async_step_user()
    form = await _submit(flow, form, {CONF_COUNTRY_NAME: country})
    form = await _submit(flow, form, {CONF_SOURCE_NAME: f"{source}\t{title}\t{source}"})
    return await _submit(flow, form, user_input)


async def _submit_reconfigure(source: str, saved: dict, user_input: dict) -> Any:
    """Submit the reconfigure form of an entry with the ``saved`` arguments."""
    flow = _flow({CONF_SOURCE_NAME: source, CONF_SOURCE_ARGS: saved})
    return await _submit(flow, await flow.async_step_reconfigure(), user_input)


def _suggested_value(form: Any, field_name: str) -> Any:
    (marker,) = [m for m in form["data_schema"].schema if m == field_name]
    return (marker.description or {}).get("suggested_value")


def test_setup_keeps_the_calendar_title_after_an_error(monkeypatch) -> None:
    _reject(monkeypatch, "irado_nl", SourceArgumentNotFound("postcode", "1111AA"))

    form = asyncio.run(
        _submit_setup(
            "Netherlands",
            "irado_nl",
            "Irado",
            {
                CONF_SOURCE_CALENDAR_TITLE: "My bins",
                "postcode": "1111AA",
                "house_number": "1",
            },
        )
    )

    assert form["errors"] == {"postcode": "invalid_arg"}
    assert _suggested_value(form, CONF_SOURCE_CALENDAR_TITLE) == "My bins"


def test_reconfigure_offers_the_suggestions_of_the_first_error() -> None:
    # The source rejects an unknown municipality before it sends any request.
    form = asyncio.run(
        _submit_reconfigure(
            "ritl_ca", {"municipality": "Lantier"}, {"municipality": "Lantie"}
        )
    )

    assert form["errors"] == {"municipality": "invalid_arg"}
    assert _suggested_value(form, "municipality") == "Lantie"
    dropdown = form["data_schema"].schema["municipality"]
    assert "Lantier" in [option["value"] for option in dropdown.config["options"]]


@pytest.mark.parametrize("step", ["setup", "reconfigure"])
def test_numbers_suggested_by_a_source_are_offered(monkeypatch, step: str) -> None:
    _reject(
        monkeypatch,
        "gmina_trzebnica_pl",
        SourceArgumentNotFoundWithSuggestions("region_id", "99", [1, 2]),
    )
    args = {"region_id": "99"}
    submission = (
        _submit_setup("Poland", "gmina_trzebnica_pl", "Gmina Trzebnica", args)
        if step == "setup"
        else _submit_reconfigure("gmina_trzebnica_pl", {"region_id": "1"}, args)
    )

    form = asyncio.run(submission)

    assert form["errors"] == {"region_id": "invalid_arg"}
    dropdown = form["data_schema"].schema["region_id"]
    assert [option["value"] for option in dropdown.config["options"]] == ["1", "2"]
    # The form accepts the choice and hands the source a string, as before.
    assert form["data_schema"]({"region_id": "2"})["region_id"] == "2"


def test_reconfigure_keeps_a_cleared_field_empty_after_an_error() -> None:
    # The frontend leaves a cleared field out of the submission.
    form = asyncio.run(
        _submit_reconfigure(
            "ritl_ca",
            {"municipality": "Mont-Blanc", "sector": "Secteur Est"},
            {"municipality": "Nowhere"},
        )
    )

    assert form["errors"] == {"municipality": "invalid_arg"}
    assert _suggested_value(form, "sector") is None


@pytest.mark.parametrize("step", ["setup", "reconfigure"])
def test_an_error_for_a_field_not_on_the_form_is_shown_above_it(
    monkeypatch, step: str
) -> None:
    # The source blames "houseNumberOrName", but the field is "house_number_or_name".
    _reject(
        monkeypatch,
        "sefton_gov_uk",
        SourceArgumentNotFoundWithSuggestions("houseNumberOrName", "1", ["1A", "1B"]),
    )
    args = {"house_number_or_name": "1", "streetname": "Road", "postcode": "L20 1AA"}
    submission = (
        _submit_setup("United Kingdom", "sefton_gov_uk", "Sefton Council", args)
        if step == "setup"
        else _submit_reconfigure("sefton_gov_uk", args, args)
    )

    form = asyncio.run(submission)

    assert form["errors"] == {"base": "invalid_arg"}
    # There is no field to offer the suggestions, so the message lists them.
    message = form["description_placeholders"]["invalid_arg_message"]
    assert "['1A', '1B']" in message


def test_an_error_for_several_arguments_is_shown_at_their_fields() -> None:
    # The source needs either a UPRN or both other fields, and checks it up front.
    form = asyncio.run(
        _submit_reconfigure("reading_gov_uk", {"uprn": "1"}, {"postcode": "RG1 1AA"})
    )

    assert form["errors"] == {"housenameornumber": "invalid_arg"}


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
