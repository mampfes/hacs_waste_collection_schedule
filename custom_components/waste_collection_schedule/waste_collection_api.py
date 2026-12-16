# This is the class organizing the different sources when using the yaml configuration
from datetime import date, time
from random import randrange
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_time_change,
)

from . import const
from .waste_collection_schedule import Customize, SourceShell


class WasteCollectionApi:
    """Class to manage the waste collection sources when using the yaml configuration."""

    def __init__(
        self,
        hass: HomeAssistant,
        separator: str,
        fetch_time: time,
        fetch_interval_days: int,
        random_fetch_time_offset: int,
        day_switch_time: time,
    ):
        self._hass = hass
        # One item per configured source, None if it failed to load: the position
        # is the source_index of the sensors and must not shift.
        self._source_shells: list[SourceShell | None] = []
        self._separator = separator
        self._fetch_time = fetch_time
        self._fetch_interval_days = max(1, fetch_interval_days)
        self._random_fetch_time_offset = random_fetch_time_offset
        self._day_switch_time = day_switch_time
        self._last_fetch_date: date | None = None

        # start timer to fetch date once per day
        async_track_time_change(
            hass,
            self._fetch_callback,
            self._fetch_time.hour,
            self._fetch_time.minute,
            self._fetch_time.second,
        )

        # start timer for day-switch time
        if self._day_switch_time != self._fetch_time:
            async_track_time_change(
                hass,
                self._update_sensors_callback,
                self._day_switch_time.hour,
                self._day_switch_time.minute,
                self._day_switch_time.second,
            )

        # add a timer at midnight (if not already there) to update days-to
        midnight = time.min
        if midnight != self._fetch_time and midnight != self._day_switch_time:
            async_track_time_change(
                hass,
                self._update_sensors_callback,
                midnight.hour,
                midnight.minute,
                midnight.second,
            )

    @property
    def separator(self):
        """Separator string, used to separator waste types."""
        return self._separator

    @property
    def fetch_time(self):
        """When to fetch to data."""
        return self._fetch_time

    @property
    def day_switch_time(self):
        """When to hide entries for today."""
        return self._day_switch_time

    def add_source_shell(
        self,
        source_name: str,
        customize: dict[str, Customize],
        source_args: Any,
        calendar_title: str,
        day_offset: int,
        ignore_duplicates: bool | None = None,
        show_original_label: bool = True,
    ):
        new_shell = SourceShell.create(
            source_name=source_name,
            customize=customize,
            source_args=source_args,
            calendar_title=calendar_title,
            day_offset=day_offset,
            ignore_duplicates=ignore_duplicates,
            show_original_label=show_original_label,
            # canonical waste-type names in the Home Assistant UI language
            display_language=self._hass.config.language,
        )

        self._source_shells.append(new_shell)
        return new_shell

    def _fetch(self, *_):
        today = date.today()
        if (
            self._last_fetch_date is not None
            and (today - self._last_fetch_date).days < self._fetch_interval_days
        ):
            self._update_sensors_callback()
            return

        fetch_succeeded = True
        for shell in self.shells:
            if not shell.fetch():
                fetch_succeeded = False

        if fetch_succeeded:
            self._last_fetch_date = today

        self._update_sensors_callback()

    @property
    def shells(self) -> list[SourceShell]:
        """The sources that were loaded, without the failed ones."""
        return [shell for shell in self._source_shells if shell is not None]

    @property
    def source_count(self) -> int:
        """Number of configured sources, including the failed ones."""
        return len(self._source_shells)

    def get_shell(self, index: int) -> SourceShell | None:
        """Return the source configured at index, None if there is none loaded."""
        return self._source_shells[index] if index < len(self._source_shells) else None

    @callback
    def _fetch_callback(self, *_):
        async_call_later(
            self._hass,
            randrange(0, 60 * self._random_fetch_time_offset)
            if self._random_fetch_time_offset > 0
            else 0,
            self._fetch_now_callback,
        )

    @callback
    def _fetch_now_callback(self, *_):
        self._hass.async_add_executor_job(self._fetch)

    @callback
    def _update_sensors_callback(self, *_):
        dispatcher_send(self._hass, const.UPDATE_SENSORS_SIGNAL)
