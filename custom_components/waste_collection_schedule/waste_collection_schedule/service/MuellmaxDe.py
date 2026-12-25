#!/usr/bin/env python3

import logging
import re
from typing import TYPE_CHECKING

from bs4 import BeautifulSoup, Tag

from ..exceptions import (
    SourceArgumentExceptionMultiple,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from ..retrievers import RetrieverFunc

if TYPE_CHECKING:
    from ..base_source import BaseSource

_LOGGER = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Pipeline components (BaseSource architecture)
#
# Müllmax is a deep, stateful form-wizard: GET a session token, then up to ~7
# conditional POSTs (select Abfuhrtermine, optional city, optional street
# search+select, auto-detected house number, choose iCalendar, tick every
# fraction, download), re-reading each page only to extract the form state
# (session id, house-number options, fraction checkboxes) that drives the next
# request. That acquisition belongs to the platform, so it lives here as a
# retriever rather than in every Müllmax source:
#
#     retrieve = MuellmaxRetriever()
#     parse    = IcsParser()      # the final response is a plain iCalendar feed
#
# MuellmaxRetriever walks the form on the shared session and returns the final
# ICS response; an ordinary IcsParser + ICSTransformer then turn it into
# collections, with the German bin names resolved by the shared vocabulary.
# --------------------------------------------------------------------------- #


# Müllmax blocks the session for 24h and serves this HTML page (instead of the
# expected form/iCal response) once its own query limit has been exceeded, see
# https://github.com/mampfes/hacs_waste_collection_schedule/issues/7287
# Matched against the page's visible text, so markup, entities or line breaks
# inside the sentence do not hide the block.
_RATE_LIMIT_PATTERN = re.compile(r"abfragelimit (?:wurde |ist )?überschritten", re.I)
_RATE_LIMIT_MESSAGE = (
    "Müllmax has temporarily blocked this connection because its query limit "
    "was exceeded (this is not a configuration problem). Access is deactivated "
    "for 24 hours; please wait and try again later. Müllmax only publishes new "
    "data once a day, so fetching more than once daily is unnecessary and is "
    "what typically triggers this block."
)


def _soup(text: str) -> BeautifulSoup:
    return BeautifulSoup(text, "html.parser")


def _session_token(text: str) -> "str | None":
    """The hidden ``mm_ses`` token threaded through every step of the form."""
    el = _soup(text).find("input", attrs={"name": "mm_ses"})
    value = el.get("value") if isinstance(el, Tag) else None
    return value if isinstance(value, str) else None


def _is_rate_limited(text: str) -> bool:
    # The cheap test first: a street list page is over 100 kB.
    if "abfragelimit" not in text.lower():
        return False
    visible = " ".join(_soup(text).get_text(" ").split())
    return _RATE_LIMIT_PATTERN.search(visible) is not None


def _page_name(text: str) -> str:
    """What a page calls itself, e.g. "Ortsauswahl", for logs and errors."""
    if text.startswith("BEGIN:VCALENDAR"):
        return "iCalendar"
    # Every form page opens with the same two headings ("Navigation", "Letzter
    # Hinweis"); the last one names the step.
    headings = _soup(text).find_all(["title", "h1", "h2"])
    name = " ".join(headings[-1].get_text(" ").split()) if headings else ""
    return name[:80] or "untitled page"


def _select_options(text: str, name: str) -> list[str]:
    select = _soup(text).find("select", attrs={"name": name})
    if not isinstance(select, Tag):
        return []
    options: list[str] = []
    for option in select.find_all("option"):
        value = option.get("value") if isinstance(option, Tag) else None
        if isinstance(value, str) and value:
            options.append(value)
    return options


def _fraction_checkboxes(text: str) -> dict[str, str]:
    """Every ``mm_frm_fra*`` checkbox, so the download covers all waste types."""
    values: dict[str, str] = {}
    for inp in _soup(text).find_all("input"):
        if not isinstance(inp, Tag):
            continue
        name = inp.get("name")
        if isinstance(name, str) and name.startswith("mm_frm_fra"):
            value = inp.get("value")
            values[name] = value if isinstance(value, str) else ""
    return values


def _resolve_house_number(
    given: "str | int | None", text: str, field: str = "mm_frm_hnr_sel"
) -> str:
    """Map a house number to the form's full ``id;area;number;`` option.

    A plain number is matched against every option's number field. A full
    value is used verbatim when the form still offers it, but a provider can
    change an option's area part between fetches (e.g. "55128;Mainz;5;"
    becoming "55128;Bretzenheim;5;") — when that happens the given value is no
    longer among ``options`` at all, so fall back to matching its number part
    the same way a plain number would (#7319).
    """
    options = _select_options(text, "mm_frm_hnr_sel")
    if given is None:
        raise SourceArgumentNotFoundWithSuggestions(field, "", options)
    given = str(given)
    if given in options:
        return given
    parts = given.split(";")
    number = parts[2] if len(parts) > 2 else parts[0]
    matches = [o for o in options if o.split(";")[2:3] == [number]]
    if len(matches) == 1:
        return matches[0]
    raise SourceArgumentNotFoundWithSuggestions(field, given, matches or options)


class MuellmaxRetriever(RetrieverFunc):
    """Walk the Müllmax form wizard and return the final iCalendar response.

    By default reads the platform's fixed field names from ``source.params``:
    ``service`` and the optional ``mm_frm_ort_sel`` / ``mm_frm_str_sel`` /
    ``mm_frm_hnr_sel``. A provider that moved its calendar to Müllmax can keep
    its own source and argument names by fixing the ``service`` id and naming
    the params that hold the city, street and house number, e.g.
    ``MuellmaxRetriever(service="Mzb", city="ort")`` (#8400). Runs on the shared
    session so the ``mm_ses`` token and cookies persist across the conditional
    steps.
    """

    def __init__(
        self,
        *,
        service: "str | None" = None,
        city: str = "mm_frm_ort_sel",
        street: str = "mm_frm_str_sel",
        house_number: str = "mm_frm_hnr_sel",
    ):
        self.service = service
        self.city = city
        self.street = street
        self.house_number = house_number

    def __call__(self, source: "BaseSource"):
        # The service id is part of the URL and must match Müllmax's spelling
        # exactly; a stray space or different case (e.g. "Evs " or "EVS") makes
        # the form silently reset and look like an address problem (#8130).
        # Every Müllmax service id is capitalised ("Evs", "Awm", "Usb", ...).
        service = self.service or source.params["service"]
        service = str(service).strip().capitalize()
        # Blame only the address fields this source actually declares.
        address_fields = [
            name
            for name in (self.city, self.street, self.house_number)
            if name in source.params
        ] or [self.city]
        url = (
            f"https://www.muellmax.de/abfallkalender/{service.lower()}"
            f"/res/{service}Start.php"
        )
        session = source.session

        token: str | None = None

        def check(response, name: str) -> None:
            _LOGGER.debug(
                "Müllmax %s, step %s: HTTP %s, page %r",
                service,
                name,
                response.status_code,
                _page_name(response.text),
            )
            if _is_rate_limited(response.text):
                raise SourceArgumentExceptionMultiple(
                    address_fields,
                    _RATE_LIMIT_MESSAGE,
                )
            response.raise_for_status()

        def read_form(response, name: str) -> None:
            nonlocal token
            check(response, name)
            # Every page of the form carries the session token, so a page
            # without one did not come from the form at all.
            token = _session_token(response.text)
            if token is None:
                raise ValueError(
                    f"Müllmax answered with an unexpected page "
                    f"({_page_name(response.text)!r}) at step {name!r} instead of "
                    "its form. This is not a configuration problem; the site may "
                    "be unavailable or blocking this connection."
                )

        response = session.get(url)
        read_form(response, "start")

        def step(name: str, data: dict) -> None:
            nonlocal response
            response = session.post(url, data={"mm_ses": token, **data})
            read_form(response, name)

        # Select "Abfuhrtermine"; returns either a city selector or a street search.
        step("Abfuhrtermine", {"mm_aus_ort.x": 0, "mm_aus_ort.y": 0})
        towns = _select_options(response.text, "mm_frm_ort_sel")

        # A stray space makes the form reset just like a wrong name would.
        ort = str(source.params.get(self.city) or "").strip()
        if ort:
            step(
                "town",
                {"xxx": 1, "mm_frm_ort_sel": ort, "mm_aus_ort_submit": "weiter"},
            )

        street = str(source.params.get(self.street) or "").strip()
        if street:
            step(
                "street search",
                {
                    "xxx": 1,
                    "mm_frm_str_name": street,
                    "mm_aus_str_txt_submit": "suchen",
                },
            )
            # A unique street match skips straight past the selection page;
            # posting the selection anyway resets the session to the start
            # page instead of advancing it (#7287).
            if 'name="mm_frm_str_sel"' in response.text:
                step(
                    "street",
                    {
                        "xxx": 1,
                        "mm_frm_str_sel": street,
                        "mm_aus_str_sel_submit": "weiter",
                    },
                )

        # The form decides whether a house number is needed for this address.
        if "mm_frm_hnr_sel" in response.text:
            hnr = _resolve_house_number(
                source.params.get(self.house_number), response.text, self.house_number
            )
            step(
                "house number",
                {"xxx": 1, "mm_frm_hnr_sel": hnr, "mm_aus_hnr_sel_submit": "weiter"},
            )

        # An accepted address leads to the page offering the output formats.
        # Anything else means the form stopped or silently reset itself.
        if "mm_ica_auswahl" not in response.text:
            self._raise_not_accepted(ort, street, towns, address_fields, response.text)

        # Switch the output to an iCalendar file, tick every fraction, download.
        step("iCalendar", {"xxx": 1, "mm_ica_auswahl": "iCalendar-Datei"})
        fractions = _fraction_checkboxes(response.text)
        if not fractions:
            raise SourceArgumentExceptionMultiple(
                address_fields,
                "Müllmax offers no waste types for this address, "
                "please recheck your arguments",
            )
        response = session.post(
            url,
            data={
                "mm_ses": token,
                "xxx": 1,
                "mm_frm_type": "termine",
                **fractions,
                "mm_ica_gen": "iCalendar-Datei laden",
            },
        )
        check(response, "download")
        return response

    def _raise_not_accepted(
        self,
        ort: str,
        street: str,
        towns: list[str],
        address_fields: list[str],
        page: str,
    ) -> None:
        """Say why the form did not get past the address."""
        if towns and not ort:
            raise SourceArgumentRequiredWithSuggestions(
                self.city, "this Müllmax service asks for a town", towns
            )
        # The form ignores case, so compare the same way.
        if towns and ort.casefold() not in {town.casefold() for town in towns}:
            raise SourceArgumentNotFoundWithSuggestions(self.city, ort, towns)
        if towns and not street and "mm_frm_str_name" not in page:
            raise ValueError(
                f"Müllmax lists the town {ort!r} but did not accept it (last page: "
                f"{_page_name(page)!r}). This is not a configuration problem; the "
                "site may have dropped the session or be blocking this connection."
            )
        raise SourceArgumentExceptionMultiple(
            address_fields,
            f"Müllmax did not accept this address (last page: {_page_name(page)!r}), "
            "please recheck your arguments",
        )
