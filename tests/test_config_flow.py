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
