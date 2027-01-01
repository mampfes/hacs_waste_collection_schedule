"""Summarize one config entry without fetching or exposing its source arguments."""

import platform
from collections.abc import Mapping
from datetime import date
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from requests.exceptions import ConnectionError as RequestsConnectionError
from requests.exceptions import Timeout

from . import const
from .config_flow import _SOURCES
from .wcs_coordinator import WCSCoordinator

# A catalog ID may identify a local ICS preset. Only expose provider modules.
_MODULES = frozenset(item["module"] for group in _SOURCES.values() for item in group)


def _error_category(error: Exception | None) -> str | None:
    """Never include exception text, which can contain addresses or credentials."""
    # Match the import used by providers and the coordinator's repair check.
    from waste_collection_schedule.exceptions import SourcePermanentError

    if error is None:
        return None
    if isinstance(error, SourcePermanentError):
        return "permanent"
    if isinstance(error, (Timeout, TimeoutError)):
        return "timeout"
    if isinstance(error, (RequestsConnectionError, ConnectionError)):
        return "connection"
    return "other"


def _cached_report(coordinator: WCSCoordinator) -> dict[str, Any]:
    """Read the published calendar view while a worker may be refreshing it."""
    shell = coordinator.shell
    # Match the local dates used by SourceShell and the fetch scheduler.
    today = date.today()
    with shell._entries_lock:
        refreshed = shell.refreshtime
        dates = [event.date for event in shell._entries]
        error = shell.last_error

    return {
        "fetch_interval_days": coordinator._fetch_interval_days,
        "has_source_refresh": refreshed is not None,
        "days_since_source_refresh": (
            max(0, (today - refreshed.date()).days) if refreshed else None
        ),
        "last_error_category": _error_category(error),
        "dedicated_calendar_count": len(shell.get_dedicated_calendar_types()),
        "schedule": {
            "collection_count": len(dates),
            "upcoming_collection_count": sum(day >= today for day in dates),
            "days_until_last_collection": (max(dates) - today).days if dates else None,
        }
        if refreshed
        else None,
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Report only known module names, counts and status for the selected entry."""
    integration = await async_get_integration(hass, const.DOMAIN)
    source = entry.data.get(const.CONF_SOURCE_NAME)
    sensors = entry.options.get("sensors", [])
    customize = entry.options.get(const.CONF_CUSTOMIZE, {})
    # A failed migration can leave options in a legacy shape.
    rules = list(customize.values()) if isinstance(customize, Mapping) else None
    coordinator = hass.data.get(const.DOMAIN, {}).get(entry.entry_id)
    health = None
    if entry.state == ConfigEntryState.LOADED and coordinator is not None:
        health = await hass.async_add_executor_job(_cached_report, coordinator)
        health["coordinator_update_success"] = coordinator.last_update_success

    return {
        "environment": {
            "home_assistant_version": HA_VERSION,
            "integration_version": integration.version,
            "python_version": platform.python_version(),
        },
        "configuration": {
            "source": source
            if isinstance(source, str) and source in _MODULES
            else None,
            "entry_state": entry.state.value,
            "version": entry.version,
            "minor_version": entry.minor_version,
            "configured_sensor_count": len(sensors)
            if isinstance(sensors, list)
            else None,
            "customization_count": len(rules) if rules is not None else None,
            "alias_count": sum(bool(rule.get(const.CONF_ALIAS)) for rule in rules)
            if rules is not None and all(isinstance(rule, Mapping) for rule in rules)
            else None,
        },
        "health": health,
    }
