"""Config flow setup logic."""

import asyncio
import importlib
import json
import logging
from collections.abc import Mapping
from typing import Any

import homeassistant.helpers.config_validation as cv
import requests
import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .frontend_registration import (
    YAML_CONFIGURED,
    async_register_frontend,
    async_unregister_frontend,
)
from .service import get_fetch_all_service
from .waste_collection_schedule.service.DeviceKeyStore import (
    initialize_device_key_store,
)
from .waste_collection_schedule.source_shell import calc_unique_source_id
from .wcs_coordinator import FETCH_STATES, WCSCoordinator, cache_store, fetch_issue_id

from . import const  # type: ignore # isort:skip
from .waste_collection_schedule import SourceShell, Customize  # type: ignore # isort:skip

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["calendar", "sensor"]
CONTROL_PLATFORMS = ["button", "select", "number", "switch", "text"]
# HA warns about setups slower than this; a slower fetch continues in the
# background and fills the cache for the next setup retry
FIRST_FETCH_TIMEOUT = 10


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up component from a config entry, entry contains data from config entry database."""
    options = entry.options
    _LOGGER.debug(
        "Setting up entry %s, with data %s and options %s",
        entry.entry_id,
        entry.data,
        options,
    )

    # Re-adds the card resource if the last entry was removed earlier this session.
    await async_register_frontend(hass)

    # Initialize and load device key store
    device_store = initialize_device_key_store(hass)
    await device_store.async_load()

    from .sensor_migration import report_legacy_orphans

    # HA restores persisted repairs as nonfixable until their owner reports them.
    report_legacy_orphans(hass, entry)

    customize_dicts: dict[str, dict[str, Any]] = options.get(const.CONF_CUSTOMIZE, {})

    customize: dict[str, Customize] = {}
    for waste_type, c in customize_dicts.items():
        customize[waste_type] = Customize(
            waste_type=waste_type,
            alias=c.get(const.CONF_ALIAS),
            show=c.get(const.CONF_SHOW, True),
            icon=c.get(const.CONF_ICON),
            picture=c.get(const.CONF_PICTURE),
            color=c.get(const.CONF_COLOR),
            use_dedicated_calendar=c.get(const.CONF_USE_DEDICATED_CALENDAR, False),
            dedicated_calendar_title=c.get(const.CONF_DEDICATED_CALENDAR_TITLE, False),
            day_offset=c.get(const.CONF_DAY_OFFSET),
        )

    previous = hass.data.get(const.DOMAIN, {}).get(entry.entry_id)
    previous_manager = getattr(previous, "sensor_manager", None)
    display_keys = {"sensors", "auto_add_types", "device_controls"}
    reuse_schedule = (
        previous_manager is not None
        and previous_manager.data == dict(entry.data)
        and {k: v for k, v in previous_manager.options.items() if k not in display_keys}
        == {k: v for k, v in options.items() if k not in display_keys}
    )
    if reuse_schedule:
        shell = previous.shell
    else:
        shell = await hass.async_add_executor_job(
            SourceShell.create,
            entry.data[const.CONF_SOURCE_NAME],
            customize,
            entry.data[const.CONF_SOURCE_ARGS],
            options.get(const.CONF_SOURCE_CALENDAR_TITLE),
            options.get(const.CONF_DAY_OFFSET, const.CONF_DAY_OFFSET_DEFAULT),
            # None (option never explicitly set on this entry) lets
            # SourceShell.create resolve the source's own declared default
            # instead of always falling back to CONF_IGNORE_DUPLICATES_DEFAULT.
            options.get(const.CONF_IGNORE_DUPLICATES),
            options.get(
                const.CONF_SHOW_ORIGINAL_LABEL, const.CONF_SHOW_ORIGINAL_LABEL_DEFAULT
            ),
        )

    if shell is None:
        raise ConfigEntryError(
            f"Failed to set up source '{entry.data[const.CONF_SOURCE_NAME]}'. "
            "This is usually caused by a stale/invalid configuration, e.g. "
            "after the source's arguments changed in an update. Please "
            "reconfigure this integration entry. See the Home Assistant logs "
            "for details."
        )

    # Show canonical waste-type names in the Home Assistant UI language. Set
    # on every setup, also for a reused shell, so a reload picks up a changed
    # UI language; the shell binds it to the entries it fetches (#7025).
    shell.set_display_language(hass.config.language)

    coordinator = WCSCoordinator(
        hass,
        config_entry=entry,
        source_shell=shell,
        separator=options.get(const.CONF_SEPARATOR, const.CONF_SEPARATOR_DEFAULT),
        fetch_time=cv.time(
            options.get(const.CONF_FETCH_TIME, const.CONF_FETCH_TIME_DEFAULT)
        ),
        fetch_interval_days=options.get(
            const.CONF_FETCH_INTERVAL_DAYS, const.CONF_FETCH_INTERVAL_DAYS_DEFAULT
        ),
        random_fetch_time_offset=options.get(
            const.CONF_RANDOM_FETCH_TIME_OFFSET,
            const.CONF_RANDOM_FETCH_TIME_OFFSET_DEFAULT,
        ),
        day_switch_time=cv.time(
            options.get(const.CONF_DAY_SWITCH_TIME, const.CONF_DAY_SWITCH_TIME_DEFAULT)
        ),
    )

    restored = not reuse_schedule and await coordinator.async_restore_cache()
    if reuse_schedule:
        coordinator._last_fetch_date = previous._last_fetch_date
        coordinator.async_set_updated_data(previous.data or {})
        coordinator._async_track_timers()
    elif restored:
        # show the cached schedule now and fetch in the background (#8063)
        coordinator.async_set_updated_data({})
        coordinator._async_track_timers()
    else:
        try:
            async with asyncio.timeout(FIRST_FETCH_TIMEOUT):
                await coordinator.async_config_entry_first_refresh()
        except TimeoutError as err:
            coordinator._setup_timed_out = True
            raise ConfigEntryNotReady(
                f"{shell.title} did not respond within {FIRST_FETCH_TIMEOUT} seconds"
            ) from err

    hass.data.setdefault(const.DOMAIN, {})[entry.entry_id] = coordinator

    # Pre-import platforms in parallel to avoid blocking I/O in the event loop
    await asyncio.gather(
        *[
            hass.async_add_executor_job(
                importlib.import_module,
                f"custom_components.waste_collection_schedule.{platform}",
            )
            for platform in PLATFORMS
        ]
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if entry.options.get("device_controls"):
        await hass.config_entries.async_forward_entry_setups(entry, CONTROL_PLATFORMS)
    else:
        from .sensor_manager import cleanup_sensor_devices

        registry = er.async_get(hass)
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
            if entity.platform == const.DOMAIN and entity.unique_id.startswith(
                (entry.entry_id + "_control_", entry.entry_id + "_create_")
            ):
                registry.async_remove(entity.entity_id)
        cleanup_sensor_devices(hass, entry, set())

    entry.async_on_unload(entry.add_update_listener(async_update_listener))

    # Register new Service fetch_data
    if not hass.services.has_service(const.DOMAIN, "fetch_data"):
        hass.services.async_register(
            const.DOMAIN,
            "fetch_data",
            get_fetch_all_service(hass),
            schema=vol.Schema({}),
        )

    if reuse_schedule or restored:
        # Keep cached entities available while retrying any due fetch. The entry
        # owns cancellation on unload; _fetch_now honors the fetch interval.
        entry.async_create_background_task(
            hass,
            coordinator.async_fetch_with_retry(),
            "Waste collection refresh in the background",
        )

    return True


async def async_remove_config_entry_device(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    device_entry: dr.DeviceEntry,
) -> bool:
    """Allow deleting a device this entry no longer uses.

    Before 3.0 the device identifier followed the source arguments, so every
    reconfigure left the previous device and its entities behind. The devices
    in use are the entry's own one and, with device controls, one per sensor;
    both are identified by the config entry id. Deleting one of them would take
    the entity customisations with it, so that is refused.

    A disabled entry is never set up, so it is not migrated and its device in
    use still carries the identifier built from the current source arguments.
    That identifier is refused as well; devices left by earlier arguments do
    not match it and stay deletable.
    """
    entry_id = config_entry.entry_id
    in_use = {entry_id}
    if (source_id := _get_source_unique_id(config_entry.data)) is not None:
        in_use.add(source_id)
    return not any(
        domain == const.DOMAIN
        and (identifier in in_use or identifier.startswith(f"{entry_id}_sensor_"))
        for domain, identifier in device_entry.identifiers
    )


async def async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    coordinator = hass.data.get(const.DOMAIN, {}).get(entry.entry_id)
    manager = getattr(coordinator, "sensor_manager", None)
    sensor_keys = {"sensors", "auto_add_types"}
    if (
        manager is not None
        and manager.data == dict(entry.data)
        and {k: v for k, v in manager.options.items() if k not in sensor_keys}
        == {k: v for k, v in entry.options.items() if k not in sensor_keys}
    ):
        if entry.options.get("auto_add_types") and not manager.options.get(
            "auto_add_types"
        ):
            await manager.async_add_discovered_types()
        await manager.async_apply()
    else:
        await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Unload a config entry."""
    from homeassistant.helpers import issue_registry as ir

    coordinator = hass.data.get(const.DOMAIN, {}).get(entry.entry_id)
    # Unload the platforms that were loaded, even when this edit turns the controls off.
    platforms = PLATFORMS + (
        CONTROL_PLATFORMS
        if coordinator and coordinator.sensor_manager.options.get("device_controls")
        else []
    )
    unloaded = await hass.config_entries.async_unload_platforms(entry, platforms)
    if unloaded and coordinator:
        await coordinator.async_shutdown()
        ir.async_delete_issue(hass, const.DOMAIN, fetch_issue_id(entry.entry_id))
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Release the schedule, cache and repair belonging to the removed entry."""
    from homeassistant.helpers import issue_registry as ir

    hass.data.get(const.DOMAIN, {}).pop(entry.entry_id, None)
    state = hass.data.get(FETCH_STATES, {}).pop(entry.entry_id, None)
    ir.async_delete_issue(hass, const.DOMAIN, "legacy_sensors_" + entry.entry_id)
    ir.async_delete_issue(hass, const.DOMAIN, fetch_issue_id(entry.entry_id))
    async with state.cache_lock if state else asyncio.Lock():
        await cache_store(hass, entry.entry_id).async_remove()

    # Keep release-branch cache/repair cleanup above, then remove owned cards.
    remaining = [
        e
        for e in hass.config_entries.async_entries(const.DOMAIN)
        if e.entry_id != entry.entry_id
    ]
    if not remaining and not hass.data.get(YAML_CONFIGURED):
        await async_unregister_frontend(hass)


async def async_migrate_entry(hass: HomeAssistant, config_entry: ConfigEntry) -> bool:
    """Migrate old entry."""
    _LOGGER.debug("Migrating from version %s", config_entry.version)
    _LOGGER.debug("minor version %s", config_entry.minor_version)

    # Version number has gone backwards
    if config_entry.version > const.CONFIG_VERSION:
        _LOGGER.error(
            "Backwards migration not possible. Please update the integration."
        )
        return False

    # Version number has gone up
    if config_entry.version < const.CONFIG_VERSION or (
        config_entry.version == const.CONFIG_VERSION
        and config_entry.minor_version < const.CONFIG_MINOR_VERSION
    ):
        _LOGGER.debug("Migrating from version %s", config_entry.version)
        old_registry_base = _get_source_unique_id(config_entry.data)
        new_data = {**config_entry.data}

        if config_entry.version < 2 and const.CONFIG_VERSION >= 2:
            # Migrate from wychavon_gov_uk to roundlookup_uk
            if new_data.get("name", "") == "wychavon_gov_uk":
                _LOGGER.debug("Migrating from wychavon_gov_uk to roundlookup_uk")
                new_data["name"] = "roundlookup_uk"
                new_data["args"]["council"] = "Wychavon"

        # Implicitly migrate from any version <= 2.1 to 2.2 (or higher)
        if config_entry.version < 2 or (
            config_entry.version == 2 and config_entry.minor_version < 2
        ):
            # Migrate from chiltern_gov_uk to iapp_itouchvision_com
            if new_data.get("name", "") == "chiltern_gov_uk":
                _LOGGER.debug("Migrating from chiltern_gov_uk to iapp_itouchvision_com")
                new_data["name"] = "iapp_itouchvision_com"
                new_data["args"]["municipality"] = "BUCKINGHAMSHIRE"
        if config_entry.version < 2 or (
            config_entry.version == 2 and config_entry.minor_version < 3
        ):
            # Migrate from sicaapp_lu to sica_lu
            if new_data.get("name", "") == "sicaapp_lu":
                if not new_data["args"].get("commune"):
                    return False
                _LOGGER.debug("Migrating from sicaapp_lu to sica_lu")
                new_data["name"] = "sica_lu"
                new_data["args"]["municipality"] = new_data["args"].get("commune")
                del new_data["args"]["commune"]

        if config_entry.version < 2 or (
            config_entry.version == 2 and config_entry.minor_version < 4
        ):
            # remove version from ics source
            if new_data.get("name", "") == "ics":
                _LOGGER.debug("Migrating ics source")
                if new_data["args"].get("version"):
                    del new_data["args"]["version"]
        if config_entry.version < 2 or (
            config_entry.version == 2 and config_entry.minor_version < 5
        ):
            # Migrate was_wolfsburg_de remove city argument
            if new_data.get("name", "") == "was_wolfsburg_de":
                _LOGGER.debug("Migrating was_wolfsburg_de source")
                if new_data["args"].get("city"):
                    del new_data["args"]["city"]

        if config_entry.version < 2 or (
            config_entry.version == 2 and config_entry.minor_version < 5
        ):
            # source name change from fkf_bp_hu to mohu_bp_hu
            if new_data.get("name", "") == "fkf_bp_hu":
                new_data["name"] = "mohu_bp_hu"
                _LOGGER.debug("Migrating fkf_bp_hu to mohu_bp_hu")

        # Migrate aylesburyvaledc_gov_uk to iapp_itouchvision_com.py
        if config_entry.version < 2 or (
            config_entry.version == 2 and config_entry.minor_version < 6
        ):
            if new_data.get("name", "") == "aylesburyvaledc_gov_uk":
                _LOGGER.info(
                    "Migrating from aylesburyvaledc_gov_uk to iapp_itouchvision_com"
                )
                new_data["name"] = "iapp_itouchvision_com"
                new_data["args"]["municipality"] = "AYLESBURY VALE"

        if config_entry.version < 2 or (
            config_entry.version == 2 and config_entry.minor_version < 7
        ):
            # Migrate bsr_de source to new format
            if new_data.get("name", "") == "bsr_de":
                _LOGGER.info("Migrating bsr_de source to new format")
                try:
                    abf_strasse = new_data["args"]["abf_strasse"]
                    abf_hausnr = new_data["args"]["abf_hausnr"]
                    abf_strasse_as_list = abf_strasse.split(",", 1)
                    street_only = abf_strasse_as_list[0].strip()
                    postal_code_and_area = (
                        abf_strasse_as_list[1].strip()
                        if len(abf_strasse_as_list) > 1
                        else ""
                    )

                    params = {"searchQuery": f"{street_only}:::{abf_hausnr}"}
                    with requests.Session() as bsr_de_migrate_session:
                        bsr_de_migrate_response = bsr_de_migrate_session.get(
                            "https://umnewforms.bsr.de/p/de.bsr.adressen.app//plzSet/plzSet",
                            params=params,
                        )
                        bsr_de_migrate_response.raise_for_status()
                    data = bsr_de_migrate_response.json()
                except Exception:
                    _LOGGER.exception(
                        "Error migrating bsr_de source. Please reconfigure bsr_de."
                    )
                else:
                    candidates = [
                        candidate["value"]
                        for candidate in data
                        if postal_code_and_area in candidate["label"]
                    ]
                    if len(candidates) == 1:
                        # we have a single candidate, use it
                        del new_data["args"]["abf_strasse"]
                        del new_data["args"]["abf_hausnr"]
                        new_data["args"]["schedule_id"] = candidates[0]
                        _LOGGER.info(
                            "Migrated bsr_de source to new format. schedule_id is %s.",
                            candidates[0],
                        )
                    else:
                        # we have multiple candidates or none
                        _LOGGER.error(
                            "Cannot migrate bsr_de source, found %d candidates for street %s and house number %s. Please reconfigure bsr_de.",
                            len(candidates),
                            abf_strasse,
                            abf_hausnr,
                        )

        if config_entry.version < 2 or (
            config_entry.version == 2 and config_entry.minor_version < 8
        ):
            # Migrate iweb_itouchvision_com to iapp_itouchvision_com
            if new_data.get("name", "") == "iweb_itouchvision_com":
                _LOGGER.info(
                    "Migrating from iweb_itouchvision_com to iapp_itouchvision_com"
                )
                if not new_data["args"].get("council"):
                    return False
                new_data["name"] = "iapp_itouchvision_com"
                new_data["args"]["municipality"] = (
                    new_data["args"].get("council").replace("_", " ")
                )  # "TEST_VALLEY" to "TEST VALLEY"
                # only uprn and municipality args required, so delete council and postcode args
                del new_data["args"]["council"]
                del new_data["args"]["postcode"]

        if config_entry.version < 2 or (
            config_entry.version == 2 and config_entry.minor_version < 9
        ):
            # Migrate kuringgai_nsw_gov_au to impactapps.com_au
            if new_data.get("name", "") == "kuringgai_nsw_gov_au":
                _LOGGER.info("Migrating from kuringgai_nsw_gov_au to impactapps_com_au")
                new_data["name"] = "impactapps_com_au"
                new_data["args"]["service"] = "ku-ring-gai"
                # postcode arg no longer needed, so delete it
                del new_data["args"]["postcode"]

        if config_entry.version < 2 or (
            config_entry.version == 2 and config_entry.minor_version < 10
        ):
            # Migrate from birmingham_gov_uk to roundlookup_uk
            if new_data.get("name", "") == "peterborough_gov_uk":
                _LOGGER.debug("Migrating from peterborough_gov_uk to ics configuration")

                new_data["args"]["post_code"] = new_data["args"].get("post_code")
                new_data["args"]["uprn"] = new_data["args"].get("uprn")
                if "number" in new_data["args"]:
                    del new_data["args"]["number"]
                if "name" in new_data["args"]:
                    del new_data["args"]["name"]

        if config_entry.version < 2 or (
            config_entry.version == 2 and config_entry.minor_version < 11
        ):
            # Migrate Cambridge City and South Cambs to Greater Cambridge Waste
            if (
                new_data.get("name", "") == "cambridge_gov_uk"
                or new_data.get("name", "") == "scambs_gov_uk"
            ):
                _LOGGER.info(
                    "Migrating cambridge_gov_uk and scambs_gov_uk to greater_cambridge_waste_org"
                )
                new_data["name"] = "greater_cambridge_waste_org"
                # map across old args
                new_data["args"]["postcode"] = new_data["args"]["post_code"]
                new_data["args"]["name_or_number"] = new_data["args"]["number"]
                new_data["args"]["uprn"] = None
                # remove old args
                del new_data["args"]["post_code"]
                del new_data["args"]["number"]

        if config_entry.version < 2 or (
            config_entry.version == 2 and config_entry.minor_version < 12
        ):
            # Migrate Cambridge City and South Cambs to Greater Cambridge Waste
            if new_data.get("name", "") == "abfall_lippe_de":
                _LOGGER.info("Migrating abfall_lippe_de to abfallnavi_de")
                new_data["name"] = "abfallnavi_de"
                # map across old args
                new_data["args"]["ort"] = new_data["args"]["gemeinde"]
                del new_data["args"]["gemeinde"]
                new_data["args"]["service"] = "awvlippe"
                # remove old args
                if "bezirk" in new_data["args"]:
                    del new_data["args"]["bezirk"]

        if config_entry.version < 2 or (
            config_entry.version == 2 and config_entry.minor_version < 13
        ):
            # Remove deprecated region arg for afvalstoffendienst_nl
            if new_data.get("name", "") == "afvalstoffendienst_nl":
                if "region" in new_data["args"]:
                    _LOGGER.info(
                        "Migrating afvalstoffendienst_nl source by dropping region argument"
                    )
                    del new_data["args"]["region"]
            # Migrate Cambridge City and South Cambs to Greater Cambridge Waste
            if new_data.get("name", "") == "alw_wf_de":
                _LOGGER.info("Migrating alw_wf_de to jumomind_de")
                new_data["name"] = "jumomind_de"

                new_data["args"]["service_id"] = "wol"
                # map across old args
                new_data["args"]["city"] = new_data["args"]["ort"]
                del new_data["args"]["ort"]
                new_data["args"]["street"] = new_data["args"]["strasse"]
                del new_data["args"]["strasse"]

        update_kwargs: dict[str, Any] = {}
        if config_entry.version < 4 or (
            config_entry.version == 4 and config_entry.minor_version < 1
        ):
            # KAW moved the Landkreis Mainz-Bingen calendar to Müllmax (#8400).
            # Both deprecated names already fetch muellmax_de (service Mzb) by
            # town alone, so switch the entry over with the same town (#8395).
            # The entry, and with it every entity id, stays the same.
            if _migrate_mainz_bingen_to_muellmax(new_data):
                new_unique_id = _migrated_unique_id(hass, config_entry, new_data)
                if new_unique_id is not None:
                    update_kwargs["unique_id"] = new_unique_id

        if config_entry.version < 3:
            await _migrate_registry_unique_ids(hass, config_entry, old_registry_base)

        from .sensor_migration import async_migrate_sensors, migrate_legacy_customize

        options = (
            await async_migrate_sensors(
                hass, config_entry, source_name=new_data.get("name")
            )
            if config_entry.version < 4
            else dict(config_entry.options)
        )
        if config_entry.version < 4 or (
            config_entry.version == 4 and config_entry.minor_version < 2
        ):
            migrate_legacy_customize(hass, config_entry, options, new_data.get("name"))
        hass.config_entries.async_update_entry(
            config_entry,
            options=options,
            data=new_data,
            version=const.CONFIG_VERSION,
            minor_version=const.CONFIG_MINOR_VERSION,
            **update_kwargs,
        )

        _LOGGER.debug("Migration to version %s successful", config_entry.version)

    return True


_MAINZ_BINGEN_SOURCES = ("awb_mainz_bingen_de", "kaw_mainz_bingen_de")


def _migrate_mainz_bingen_to_muellmax(data: dict[str, Any]) -> bool:
    """Point a deprecated Mainz-Bingen entry at muellmax_de (service Mzb).

    Müllmax selects the calendar by town alone: the old `ort` becomes
    `mm_frm_ort_sel`, and the saved legacy `bezirk` / `strasse` arguments,
    which both deprecated sources already ignored, are dropped. An entry
    without a town is left on the deprecated source, which keeps working and
    logs its deprecation notice.

    Returns True when the entry was switched to muellmax_de.
    """
    source_name = data.get(const.CONF_SOURCE_NAME)
    if source_name not in _MAINZ_BINGEN_SOURCES:
        return False
    args = data.get(const.CONF_SOURCE_ARGS)
    ort = str(args.get("ort") or "").strip() if isinstance(args, dict) else ""
    if not ort:
        _LOGGER.warning(
            "Cannot migrate %s to muellmax_de: no ort configured. "
            "Please reconfigure it as muellmax_de with service Mzb.",
            source_name,
        )
        return False
    _LOGGER.info("Migrating %s to muellmax_de (service Mzb)", source_name)
    data[const.CONF_SOURCE_NAME] = "muellmax_de"
    data[const.CONF_SOURCE_ARGS] = {"service": "Mzb", "mm_frm_ort_sel": ort}
    return True


def _migrated_unique_id(
    hass: HomeAssistant, config_entry: ConfigEntry, data: Mapping[str, Any]
) -> str | None:
    """Return the unique_id a new entry for the migrated source would get.

    Built the same way as the config flow (`source + json.dumps(args)`), so
    duplicate detection recognises the migrated entry. Returns None when the
    id is unchanged, or when another entry already owns it; the old id is kept
    then, so two entries never share one.
    """
    new_unique_id = data[const.CONF_SOURCE_NAME] + json.dumps(
        data[const.CONF_SOURCE_ARGS]
    )
    if new_unique_id == config_entry.unique_id:
        return None
    for other in hass.config_entries.async_entries(const.DOMAIN):
        if other.entry_id != config_entry.entry_id and other.unique_id == new_unique_id:
            _LOGGER.warning(
                "Keeping the unique id of migrated entry %s (%s): entry %s (%s) "
                "is already configured for %s",
                config_entry.entry_id,
                config_entry.title,
                other.entry_id,
                other.title,
                new_unique_id,
            )
            return None
    return new_unique_id


def _get_source_unique_id(data: Mapping[str, Any]) -> str | None:
    """Rebuild the pre-v3 source-derived id entities/devices were registered under.

    Up to config version 2 every entity's unique_id and the device identifier
    were prefixed with ``SourceShell.unique_id``, i.e. the source name plus its
    arguments. Reuse ``calc_unique_source_id`` rather than re-spelling that
    format here, so the migration cannot drift away from the ids it has to find.
    """
    source_name = data.get(const.CONF_SOURCE_NAME)
    source_args = data.get(const.CONF_SOURCE_ARGS, {})
    if not source_name or not isinstance(source_args, dict):
        return None
    return calc_unique_source_id(source_name, source_args)


async def _migrate_registry_unique_ids(
    hass: HomeAssistant, config_entry: ConfigEntry, old_base: str | None
) -> None:
    """Migrate v2 source-based registry IDs to config-entry-based IDs.

    Entity identity used to track the source arguments, so reconfiguring an
    entry to a new address orphaned every entity. From version 3 the ids are
    based on the config entry id instead, which is stable across reconfigures.
    Re-key the existing registry entries here so the change is transparent:
    without this, upgrading would duplicate every entity and lose its history.
    """
    if old_base is None:
        return

    new_base = config_entry.entry_id
    if old_base == new_base:
        return

    @callback
    def _update_unique_id(entity_entry: er.RegistryEntry) -> dict[str, Any] | None:
        if not entity_entry.unique_id.startswith(old_base):
            return None
        return {"new_unique_id": new_base + entity_entry.unique_id[len(old_base) :]}

    await er.async_migrate_entries(hass, config_entry.entry_id, _update_unique_id)

    device_registry = dr.async_get(hass)
    for device_entry in dr.async_entries_for_config_entry(
        device_registry, config_entry.entry_id
    ):
        if (const.DOMAIN, old_base) in device_entry.identifiers:
            device_registry.async_update_device(
                device_entry.id,
                new_identifiers={(const.DOMAIN, new_base)},
            )
