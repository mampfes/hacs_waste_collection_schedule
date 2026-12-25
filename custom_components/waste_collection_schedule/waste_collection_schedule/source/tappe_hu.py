"""TAPPE Hulladékgazdálkodási, Köztisztasági Kft. (Békéscsaba, Hungary).

TAPPE serves about 150 settlements in Békés and Hajdú-Bihar county. Its pages
carry one calendar search per period ("26T1", "27T1": the two-digit year and a
running number), each announced in the page source as
``var naptar27T1ajax = {"ajaxurl": ..., "nonce": ...}``. Posting
``action=naptar27T1_details&varos=<settlement>`` with that nonce to the ajax
URL answers with one block per district of the settlement: its postal code, a
"Naptár link" to the calendar PDF and the district's name ("Körzet"). The
periods are read from the page, so next year's search is used as soon as it is
there; every period of the current year and later is asked. A search also
lists settlements of the wider region without a calendar link (served by
another provider, or not published yet); those yield no calendar.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
A settlement with one calendar per postal code (Gyula: 5700, 5711;
Medgyesbodzás: 5663, 5664) needs the ``postcode`` parameter. A calendar that
prints a row per district needs ``district``: the full printed name, several
separated by ";" where the waste types have their own districts.

Békés, Gyula, Orosháza and Sarkad print most days as rules in words and need
``district`` (Békés and Orosháza: K1..K5; Gyula: Sz1..Sz5, Z1..Z5, K-1..K-5;
Sarkad: Sz1, Sz2, Z1, Z2, K1..K3). Berettyóújfalu needs a selective and a
mixed-waste district ("SZ1; K1"), Békésszentandrás a mixed-waste one (K1..K3).

The newest calendar has to be readable. An older one that is not is left out by
the parser, with a warning, so it cannot block the newest: the 2026 calendar of
Berettyóújfalu cannot be read, so it has dates from 2027 only.

The calendar of Békésszentandrás lists the streets of its mixed-waste
districts, so ``street`` (with ``house_number`` where a street is split, e.g.
"Arany János utca") can be given instead of ``district``. This works once only
calendars with that list are read (2027 on): the 2026 one has none and needs
``district``. A given ``district`` wins over ``street``.

Known gaps: only the first calendar link of a settlement is read. The provider
links change notices beside several 2026 calendars (from October, November or
December), which are not read, so dates late in 2026 can be wrong there. In
Békésszentandrás the notice moves mixed-waste days and renumbers the districts
from 2 November 2026: enter the district as the 2027 calendar numbers it, and
do not rely on the 2026 mixed-waste dates.

Not supported: Szarvas. Gyomaendrőd's 2026 calendar gives mixed waste only for
some districts. The link of Kardoskút's 2027 calendar is dead.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    district,
    house_number,
    municipality,
    street,
    text_field,
)
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.field_terms import POSTCODE
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://tappe.hu/"

# var naptar27T1ajax = {"ajaxurl":"https:\/\/tappe.hu\/wp-admin\/admin-ajax.php","nonce":"2681972dbd"};
_PERIOD = re.compile(
    r"var\s+naptar((\d\d)\w*?)ajax\s*=\s*\{\s*\"ajaxurl\"\s*:\s*\"([^\"]+)\"\s*,"
    r"\s*\"nonce\"\s*:\s*\"([^\"]+)\"",
)
_POSTAL_CODE = re.compile(r"irányítószám:\s*(\d{4})")


def _periods(response: Any, *_keys: Any, **_params: Any) -> list[tuple[str, str, str]]:
    """The searches from this year on: [(period, ajax url, nonce)], oldest first."""
    by_year: dict[int, dict[str, tuple[str, str, str]]] = {}
    for period, year, ajax_url, nonce in _PERIOD.findall(response.text):
        url = urljoin(str(response.url), ajax_url.replace("\\/", "/"))
        by_year.setdefault(2000 + int(year), {})[period] = (period, url, nonce)
    if not by_year:
        raise ValueError(f"no calendar search found on {response.url}")
    this_year = datetime.date.today().year
    years = [year for year in sorted(by_year) if year >= this_year] or [max(by_year)]
    return [by_year[year][period] for year in years for period in sorted(by_year[year])]


def _calendar(
    response: Any,
    period: tuple[str, str, str],
    periods: list[tuple[str, str, str]],
    **params: Any,
) -> str | None:
    """The settlement's calendar PDF in one period (None: not listed in it)."""
    by_code: dict[str, str] = {}
    blocks = parsers.HtmlParser('div[class$="-detail"]')(response)
    if not blocks and period == periods[-1]:
        raise SourceArgumentNotFound("municipality", params.get("municipality"))
    for block in blocks:
        link = block.select_one("a[href]")
        code = _POSTAL_CODE.search(block.get_text(" ", strip=True))
        if link is not None:
            url = urljoin(str(response.url), str(link["href"]))
            by_code.setdefault(code[1] if code else "", url)
    if not by_code:
        # Listed without a calendar: not published yet, or another provider's.
        return None
    if len(set(by_code.values())) == 1:
        return next(iter(by_code.values()))
    # One calendar per postal code.
    wanted = str(params.get("postcode") or "").strip()
    if wanted in by_code:
        return by_code[wanted]
    if wanted:
        raise SourceArgumentNotFoundWithSuggestions("postcode", wanted, sorted(by_code))
    raise SourceArgumentRequiredWithSuggestions(
        "postcode", "this settlement has a calendar per postal code", sorted(by_code)
    )


@final
class Source(BaseSource):
    TITLE = "TAPPE Kft."
    DESCRIPTION = (
        "Source for TAPPE Hulladékgazdálkodási, Köztisztasági Kft. "
        "(Békéscsaba) waste calendars: settlements in Békés and Hajdú-Bihar "
        "county, Hungary."
    )
    URL = "https://tappe.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Elek Sz1, Z1": {"municipality": "Elek", "district": "Sz1; Z1"},
        "Sarkad Sz1, Z1, K1": {"municipality": "Sarkad", "district": "Sz1; Z1; K1"},
        "Békésszentandrás K2": {"municipality": "Békésszentandrás", "district": "K2"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Budapest"},
        "Gyula without postal code": {"municipality": "Gyula"},
    }

    PARAMS = (
        municipality(),
        district(optional=True),
        street(optional=True),
        house_number(optional=True),
        text_field("postcode", term=POSTCODE, optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as the calendar search on "
            "https://tappe.hu/hulladek-gyujtese-es-szallitasa-2026/ offers it "
            "(accents optional, e.g. 'Dombiratos'). Leave 'Postcode' and "
            "'District' empty unless the error message asks for them. "
            "'Postcode' is needed where a settlement has one calendar per "
            "postal code (e.g. Medgyesbodzás: '5664'). 'District' is needed "
            "where the calendar prints a row per district: enter the full name "
            "as printed, and where the waste types have their own districts "
            "one per type separated by ';' (e.g. Elek: 'Sz1; Z1', Békéscsaba: "
            "'K1', Sarkad: 'Sz1; Z1; K1', Gyula: 'Sz1; Z1; K-1' with the "
            "hyphen, Békés and Orosháza: 'K1' to 'K5', Berettyóújfalu: "
            "'SZ1; K1', Békésszentandrás: 'K1', 'K2' or 'K3'). Berettyóújfalu "
            "has dates from 2027 only. Change notices the provider links beside "
            "a 2026 calendar are not read, so dates late in 2026 can be wrong. "
            "Békésszentandrás renumbered its districts on 2 November 2026: use "
            "the 2027 number, and do not rely on its 2026 mixed waste dates. "
            "From 2027 you can instead leave 'District' empty there and enter "
            "'Street' as printed in the calendar's list, with 'House number' "
            "where the street is split (e.g. 'Arany János utca' 13)."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_HOME_URL, pick=_periods),
        # Newest first: an argument error of next year's search is raised before
        # an older calendar is downloaded.
        targets=lambda source, periods: periods[::-1],
        fetch=retrievers.Request(
            lambda period, periods, url, **_: url,
            before=[
                retrievers.Lookup(
                    lambda period, periods, **_: period[1],
                    method="POST",
                    data=lambda period, periods, **params: {
                        "action": f"naptar{period[0]}_details",
                        "varos": str(params.get("municipality") or "").strip(),
                        "nonce": period[2],
                    },
                    pick=_calendar,
                )
            ],
            when=lambda period, periods, url, **_: url is not None,
        ),
    )
    parse = grid.GridCalendarParser(street="street", house_number="house_number")
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
