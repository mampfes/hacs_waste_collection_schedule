"""Reusable pieces for the Athos "WasteManagementServlet" platform.

The wizard itself is ``retrievers.AthosWasteManagementRetriever`` (data-driven
steps) and the notice filter is ``retrievers.AthosNoticeFilter``. This module
holds what a deployment adds on top of them that is not tied to one provider.
"""

from __future__ import annotations

from difflib import get_close_matches
from typing import Any

from bs4 import BeautifulSoup

from waste_collection_schedule.exceptions import (
    SourceArgumentExceptionMultiple,
    SourceArgumentNotFoundWithSuggestions,
)


class AthosCalendarRequired:
    """Step ``validate`` for the ``filedownload_ICAL`` step: fail clearly when
    the servlet answered with its HTML form instead of a calendar.

    The servlet does not reject an address it does not know (a street that is
    not in the village, a house number the street lacks): it answers the final
    POST with ``200`` and the address form again, which the ICS parser then
    dies on with an unrelated ``ValueError`` from deep inside the calendar
    library. A real answer is ``text/calendar`` and starts a VCALENDAR, so this
    checks for that and blames the address arguments instead.

    Usage::

        {
            "submit_action": "filedownload_ICAL",
            "fields": lambda **_: {"ApplicationName": "..."},
            "validate": AthosCalendarRequired("city", "street", "house_number"),
        }

    ``arguments`` are the source's own argument names, written exactly as in
    its ``PARAMS``; they are what the Home Assistant form highlights.
    """

    def __init__(self, *arguments: str) -> None:
        self.arguments = arguments

    def __call__(self, response: Any, source: Any) -> None:
        if "BEGIN:VCALENDAR" in response.text:
            return
        raise SourceArgumentExceptionMultiple(
            self.arguments,
            "No collection dates were found for this address. Please check "
            "the spelling of the village, street and house number (and any "
            "house number addition) against the provider's own calendar.",
        )


class AthosOptionRequired:
    """``initial_validate`` / step ``validate``: the address value has to be one
    of the options of the response's ``<select>``.

    Some deployments do not reject an unknown village, street or house number:
    they carry on with the first one in their list and answer with that
    address's calendar, so a typo silently yields somebody else's dates. Check
    each value on the response which lists its options (the village on the
    initial page, the streets after the village is posted, the house numbers
    after the street is posted).

    The options separate words with non-breaking spaces; a plain space in the
    configured value matches them.

    Usage::

        initial_validate=AthosOptionRequired("Ort", "city"),

    ``select`` is the form field's name, ``argument`` the source's own argument
    name as written in its ``PARAMS``.
    """

    def __init__(self, select: str, argument: str) -> None:
        self.select = select
        self.argument = argument

    def __call__(self, response: Any, source: Any) -> None:
        tag = BeautifulSoup(response.text, "html.parser").find(
            "select", {"name": self.select}
        )
        if tag is None:
            return
        options = [
            str(option.get("value", "")).replace("\xa0", " ")
            for option in tag.find_all("option")
        ]
        value = str(source.params[self.argument])
        if value.replace("\xa0", " ") in options:
            return
        raise SourceArgumentNotFoundWithSuggestions(
            self.argument,
            value,
            get_close_matches(value, options, n=5, cutoff=0.4) or options,
        )
