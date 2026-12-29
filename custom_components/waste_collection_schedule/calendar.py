"""Calendar platform support for Waste Collection Schedule."""

import logging
import uuid
from datetime import date, datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MAJOR_VERSION, MINOR_VERSION
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.util import dt as dt_util

from custom_components.waste_collection_schedule.waste_collection_schedule import (
    Collection,
)

# fmt: off
from custom_components.waste_collection_schedule.waste_collection_schedule.collection_aggregator import (
    CollectionAggregator,
)
from custom_components.waste_collection_schedule.waste_collection_schedule.source_shell import (
    SourceShell,
    _is_glob,
)
from custom_components.waste_collection_schedule.waste_collection_schedule.waste_types import (
    ALL_TYPES,
)

from .const import DOMAIN
from .init_ui import WCSCoordinator
from .init_yaml import WasteCollectionApi

# fmt: on

_LOGGER = logging.getLogger(__name__)

# HA's native calendar has supported entity registry colors since 2026.2.
_NATIVE_CALENDAR_COLORS = (MAJOR_VERSION, MINOR_VERSION) >= (2026, 2)


def _ordered_color_rules(rules):
    """Exact rule order is immaterial; overlapping globs retain precedence."""
    return sorted(rule for rule in rules if not _is_glob(rule[0])) + [
        rule for rule in rules if _is_glob(rule[0])
    ]


def _calendar_color_rules_changed(previous, desired):
    """Detect configuration edits, not changes in which events match a rule."""
    if "color_rules" not in previous:
        # Older metadata tracked only the dedicated calendar's own override.
        # A change to that value is known to be a config edit; a shared rule
        # cannot safely be inferred on the first observation after upgrading.
        return previous.get("override") != desired["override"]
    relevant = set(previous.get("effective_rule_keys", ())) | set(
        desired.get("effective_rule_keys", ())
    )
    return _ordered_color_rules(
        [rule for rule in previous["color_rules"] if rule[0] in relevant]
    ) != _ordered_color_rules(
        [rule for rule in desired["color_rules"] if rule[0] in relevant]
    )


def _calendar_color_should_update(current, previous, desired):
    """Preserve manual HA choices unless the WCS color override changes."""
    if previous is None:
        return current is None
    if previous == desired:
        return False
    if desired["color"] is None:
        # A conflicting set of collections has no single replacement color.
        # Clear only the old WCS color, not a manual HA selection.
        return (
            _calendar_color_rules_changed(previous, desired)
            and current is not None
            and current == previous.get("color")
        )
    return (
        _calendar_color_rules_changed(previous, desired)
        and (
            previous.get("effective_override", previous.get("override"))
            != desired.get("effective_override", desired["override"])
            or previous.get("color") != desired["color"]
        )
    ) or (
        current == previous.get("color") and previous.get("color") != desired["color"]
    )


def _dedicated_calendar_color(shell, key, records, previous=None):
    """Use the effective color only if all matching collections agree."""
    rule = shell._customize.get(key)
    if rule is None:
        return None
    override = rule.color
    color_rules = _ordered_color_rules(
        [[k, v.color] for k, v in shell._customize.items() if v.color is not None]
    )
    keys = _calendar_filter_types({key}, records)
    matching = [
        event
        for event in records
        if any(CollectionAggregator.matches_type(event, value) for value in keys)
    ]
    if not matching:
        # An empty schedule cannot tell us whether the provider's color or a
        # different matching rule has changed. Retain the last WCS intention.
        if previous is not None:
            return previous
        # A declared/canonical type can have no scheduled events yet.
        color = override or next(
            (waste_type.color for waste_type in ALL_TYPES if waste_type.id == key),
            None,
        )
        if color is None:
            return None
        return {
            "color": color,
            "override": override,
            "effective_override": override,
            "color_rules": color_rules,
            "effective_rule_keys": [key] if override is not None else [],
        }

    colors = {event.color for event in matching}
    effective_overrides = {
        event.color for event in matching if event.color_source == "customize"
    }
    effective_rule_keys = sorted(
        {
            event._color_customize_key
            for event in matching
            if event.color_source == "customize"
            and event._color_customize_key is not None
        }
    )
    desired = {
        "override": override,
        "color_rules": color_rules,
        "effective_rule_keys": effective_rule_keys,
    }
    if len(colors) != 1:
        if previous is not None:
            previous_override = previous.get(
                "effective_override", previous.get("override")
            )
            if (
                previous_override is not None
                and previous_override not in effective_overrides
                and _calendar_color_rules_changed(previous, desired)
            ):
                # Resetting a shared override may expose different provider
                # colors. There is no common default to assign to this calendar.
                return {**desired, "color": None, "effective_override": None}
        return None
    color = colors.pop()
    return {
        "color": color,
        **desired,
        "effective_override": color if effective_overrides else None,
    }


def _calendar_filter_types(keys: set[str] | None, records: list[Collection]):
    """Keep saved keys and resolve pre-alias names against current records."""
    if keys is None:
        return None
    return keys | {
        event.waste_type.id
        for event in records
        if any(key in event.waste_type.names.values() for key in keys)
    }


class WasteCollectionCalendar(CalendarEntity):
    """Calendar entity class."""

    # Per-type styling for the dashboard cards; it follows the config, not history.
    _unrecorded_attributes = frozenset({"waste_types"})

    def __init__(
        self,
        aggregator: CollectionAggregator,
        name: str,
        unique_id: str,
        coordinator: WCSCoordinator | None = None,
        api: WasteCollectionApi | None = None,
        include_types: set[str] | None = None,
        exclude_types: set[str] | None = None,
        calendar_color_key: str | None = None,
    ):
        self._api = api
        self._coordinator = coordinator
        self._aggregator = aggregator
        self._name = name
        self._include_types = include_types
        self._exclude_types = exclude_types
        self._unique_id = unique_id
        self._attr_unique_id = unique_id
        self._calendar_color_key = calendar_color_key

        if coordinator:
            self._attr_device_info = coordinator.device_info

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""
        await super().async_added_to_hass()

        self._sync_calendar_color()

        if self._coordinator:
            self.async_on_remove(
                self._coordinator.async_add_listener(
                    self._handle_coordinator_update, None
                )
            )

    @callback
    def _sync_calendar_color(self) -> None:
        """Synchronize only dedicated UI calendars using HA's registry API."""
        if (
            not _NATIVE_CALENDAR_COLORS
            or self._calendar_color_key is None
            or self._coordinator is None
        ):
            return
        registry = er.async_get(self.hass)
        entry = registry.async_get(self.entity_id)
        if entry is None:
            return
        calendar_options = dict(entry.options.get("calendar", {}))
        own_options = dict(entry.options.get(DOMAIN, {}))
        previous = own_options.get("calendar_color")
        shell = self._coordinator.shell
        desired = _dedicated_calendar_color(
            shell,
            self._calendar_color_key,
            shell._sensor_entries or shell._entries,
            previous,
        )
        if desired is None:
            return
        if _calendar_color_should_update(
            calendar_options.get("color"), previous, desired
        ):
            if calendar_options.get("color") != desired["color"]:
                if desired["color"] is None:
                    calendar_options.pop("color", None)
                else:
                    calendar_options["color"] = desired["color"]
                registry.async_update_entity_options(
                    self.entity_id, "calendar", calendar_options
                )
        if previous != desired:
            # Remember the last WCS intention, not the user's current HA color.
            # Unrelated reloads then cannot overwrite a manual calendar color.
            own_options["calendar_color"] = desired
            registry.async_update_entity_options(self.entity_id, DOMAIN, own_options)

    @callback
    def _handle_coordinator_update(self) -> None:
        self._sync_calendar_color()
        self.async_write_ha_state()

    @property
    def name(self):
        """Return entity name."""
        return self._name

    @property
    def event(self):
        """Return next collection event."""
        collections = self._get_upcoming(count=1)

        if len(collections) == 0:
            return None
        return self._convert(collections[0])

    @property
    def extra_state_attributes(self):
        """Return customised icons/pictures/colors per waste type for the dashboard cards."""
        waste_types: dict[str, dict[str, str]] = {}
        for collection in self._get_upcoming():
            # Merge per key so a later customized icon/picture is not blocked by
            # an earlier default-only color entry. Color uses the same effective
            # precedence as sensors (customize > source > default via
            # Collection.color). Sensor-level color overrides stay sensor-only.
            entry = waste_types.setdefault(collection.type, {})
            for key in ("icon", "picture", "color"):
                if key in entry:
                    continue
                value = getattr(collection, key, None)
                if value:
                    entry[key] = value
        waste_types = {name: style for name, style in waste_types.items() if style}
        return {"waste_types": waste_types} if waste_types else None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Return all events within specified time span."""
        events: list[CalendarEvent] = []

        for collection in self._get_upcoming():
            event = self._convert(collection)

            # Home Assistant asks for events that overlap [start_date, end_date):
            # the end is exclusive. An all-day event runs from its local midnight
            # to the next one, so a day that starts exactly at end_date is out,
            # while today's event still overlaps a range that starts after
            # midnight (#5852).
            if (
                event.start_datetime_local < end_date
                and event.end_datetime_local > start_date
            ):
                events.append(event)

        return events

    def _get_upcoming(self, count: int | None = None):
        records = self._aggregator.get_upcoming(include_today=True, preserve_bins=True)
        return self._aggregator.get_upcoming(
            count=count,
            include_today=True,
            include_types=_calendar_filter_types(self._include_types, records),
            exclude_types=_calendar_filter_types(self._exclude_types, records),
        )

    def _convert(self, collection: Collection) -> CalendarEvent:
        """Convert an collection into a Home Assistant calendar event."""
        start: date | datetime = collection.date
        end: date | datetime = collection.date + timedelta(days=1)
        if collection.start_time is not None:
            # get_default_time_zone() is missing in our minimum HA version
            tz = dt_util.DEFAULT_TIME_ZONE
            start = datetime.combine(collection.date, collection.start_time, tz)
            if (
                collection.end_time is not None
                and collection.end_time > collection.start_time
            ):
                end = datetime.combine(collection.date, collection.end_time, tz)
            else:
                end = start + timedelta(hours=1)
        return CalendarEvent(
            summary=collection.type,
            start=start,
            end=end,
            description=collection.description,
            location=collection.location,
            uid=str(uuid.uuid4()),
        )


def create_calendar_entries(
    shells: list[SourceShell],
    api: WasteCollectionApi | None = None,
    coordinator: WCSCoordinator | None = None,
) -> list[WasteCollectionCalendar]:
    entities: list[WasteCollectionCalendar] = []

    for shell in shells:
        aggregator = CollectionAggregator([shell])
        dedicated_types = shell.get_dedicated_calendar_types()
        records = shell._sensor_entries or shell._entries
        dedicated_filters = _calendar_filter_types(dedicated_types, records)

        # UI entries key entity identity on the config entry id, which survives
        # a reconfigure; YAML setups have no entry and keep the source-derived
        # id. Both spellings go through calc_unique_calendar_id so they cannot
        # drift apart (the config-entry migration relies on that).
        base_id = coordinator.config_entry.entry_id if coordinator else None

        for type in dedicated_types:
            entities.append(
                WasteCollectionCalendar(
                    api=api,
                    coordinator=coordinator,
                    aggregator=aggregator,
                    name=shell.get_calendar_title_for_type(type),
                    include_types={type},
                    unique_id=calc_unique_calendar_id(shell, type, base_id=base_id),
                    calendar_color_key=type if coordinator else None,
                )
            )

        # Display aliases can be shared by separate categories or provider bins.
        # Check the pre-merge records so a shared alias cannot hide a remainder.
        if any(
            not any(
                aggregator.matches_type(event, key)
                for key in _calendar_filter_types({saved_key}, records)
                for event in records
            )
            for saved_key in dedicated_types
        ) or any(
            not any(aggregator.matches_type(event, key) for key in dedicated_filters)
            for event in records
        ):
            entities.append(
                WasteCollectionCalendar(
                    api=api,
                    coordinator=coordinator,
                    aggregator=aggregator,
                    name=shell.calendar_title,
                    exclude_types=dedicated_types,
                    unique_id=calc_unique_calendar_id(shell, base_id=base_id),
                )
            )

    return entities


# Config flow setup
async def async_setup_entry(
    hass: HomeAssistant, config: ConfigEntry, async_add_entities: AddEntitiesCallback
):
    coordinator: WCSCoordinator = hass.data[DOMAIN][config.entry_id]
    shell = coordinator.shell

    entities = create_calendar_entries([shell], coordinator=coordinator)

    async_add_entities(entities, update_before_add=True)


# YAML setup
async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
):
    """Set up calendar platform."""
    # We only want this platform to be set up via discovery.
    if discovery_info is None:
        return

    entities = []

    api: WasteCollectionApi = discovery_info["api"]
    entities = create_calendar_entries(api.shells, api=api)

    async_add_entities(entities)


def calc_unique_calendar_id(
    shell: SourceShell, type: str | None = None, base_id: str | None = None
) -> str:
    """The one spelling of a calendar entity's unique_id.

    ``base_id`` is the config entry id for UI-configured entries. It defaults
    to the source-derived ``shell.unique_id``, which is what YAML setups use
    and what config entries used before version 3.
    """
    base = shell.unique_id if base_id is None else base_id
    return base + ("_" + type if type is not None else "") + "_calendar"
