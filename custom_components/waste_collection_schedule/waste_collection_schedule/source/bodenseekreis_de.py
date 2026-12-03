"""Landratsamt Bodenseekreis (bodenseekreis.de).

Composes: :class:`~waste_collection_schedule.retrievers.FanOutRetriever`. The
district's "Abfuhrkalender" wizard no longer accepts hand-built export links:
since late 2026 every ``.../abfuhrkalender/export/`` URL must carry the TYPO3
``cHash`` the server signs it with, and the year is an internal id rather than
the calendar year. So the source walks the wizard the way the page's own
script does: it reads the form (hidden Extbase state, the municipalities, their
collection districts and the waste-type checkboxes), POSTs it to the
``generateCalLink`` action, and that reply links one signed ICS export per
published year (this year's and, from late autumn, next year's). Each export is
then one response for the shared ICS parser.

A municipality with a single collection district is posted without one: the
export then filters on nothing and returns that municipality's dates, whereas
naming its only district returns an empty calendar.

Restmüll and Bioabfall come in two rhythms each (2- or 4-weekly, weekly or
2-weekly) and a household has one of them, so ``waste_types`` picks the
checkboxes by the names the website prints. Left empty, every type the website's
own "select all" picks is exported, which leaves out the paper container that is
collected only after registration.
"""

import re
from typing import ClassVar, NamedTuple, final
from urllib.parse import urlencode, urljoin

from bs4 import BeautifulSoup, Tag
from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality, waste_types
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.transformers import ICSTransformer

_BASE_URL = "https://www.bodenseekreis.de"
_CALENDAR_URL = (
    f"{_BASE_URL}/umwelt-landnutzung/abfallentsorgung-privat/termine/abfuhrkalender/"
)
_PREFIX = "tx_bodenseeawacalendar_calendar"
_ICS_LINK = re.compile(r"/abfuhrkalender/export/\?.*format%5D=ics")
# "Problemstoffsammlung (Wertstoffhof Untersiggingen 8:30 - 9:20 Uhr)": the
# bracket names the place, time or village; the type is what precedes it.
_DETAIL = re.compile(r"\s*\(.*\)\s*$")


class _Form(NamedTuple):
    """The wizard's ``generateCalLink`` request, as the page's script sends it."""

    action: str
    body: str


def _type_label(summary: str) -> str:
    return _DETAIL.sub("", summary).strip()


def _form(
    response,
    *,
    municipality: str,
    district: str | None,
    waste_types: str | list[str] | None,
    **_,
) -> _Form:
    """Resolve the configured municipality, district and types on the form."""
    soup = BeautifulSoup(response.text, "html.parser")
    form = soup.find("form", id="exportForm")
    button = soup.select_one("button.generate-calendar[data-action]")
    city_select = soup.find("select", {"name": f"{_PREFIX}[city]"})
    if not (
        isinstance(form, Tag)
        and isinstance(button, Tag)
        and isinstance(city_select, Tag)
    ):
        raise ValueError(
            f"no calendar export form found on {_CALENDAR_URL}; "
            "the page layout may have changed."
        )

    cities = {
        option.get_text(strip=True): str(option["value"])
        for option in city_select.find_all("option")
        if option.get("value")
    }
    city_id = lookups.resolve(
        cities, municipality, argument="municipality", normalize=lookups.normalize_loose
    )

    fields: list[tuple[str, str]] = list(
        retrievers.form_inputs(form, hidden_only=True).items()
    )
    fields.append((f"{_PREFIX}[city]", city_id))

    districts_box = form.find("div", attrs={"data-city": city_id})
    districts = (
        {
            option.get_text(strip=True): str(option["value"])
            for option in districts_box.find_all("option")
            if option.get("value")
        }
        if isinstance(districts_box, Tag)
        else {}
    )
    if len(districts) > 1:
        if not district:
            raise SourceArgumentNotFoundWithSuggestions(
                "district", district, sorted(districts)
            )
        fields.append(
            (
                f"{_PREFIX}[district]",
                lookups.resolve(
                    districts,
                    district,
                    argument="district",
                    normalize=lookups.normalize_loose,
                ),
            )
        )
    fields += [(f"{_PREFIX}[street]", ""), (f"{_PREFIX}[number]", "")]

    # Every checkbox this municipality offers, and whether "select all" ticks it.
    offered: dict[str, tuple[str, bool]] = {}
    for checkbox in form.find_all("input", {"name": f"{_PREFIX}[wastetypes][]"}):
        city_filter = str(checkbox.get("data-city-filter", "0"))
        if city_filter not in ("0", city_id):
            continue
        label = form.find("label", attrs={"for": checkbox.get("id")})
        name = label.get_text(strip=True) if isinstance(label, Tag) else ""
        if name:
            offered[name] = (
                str(checkbox["value"]),
                str(checkbox.get("data-not-all", "0")) == "1",
            )
    # The config flow hands the filter over as a list, YAML as a comma list.
    names = waste_types.split(",") if isinstance(waste_types, str) else waste_types
    if names:
        wanted = [
            lookups.resolve(
                {name: value for name, (value, _) in offered.items()},
                name,
                argument="waste_types",
                normalize=lookups.normalize_loose,
            )
            for name in names
            if str(name).strip()
        ]
    else:
        wanted = [value for value, not_all in offered.values() if not not_all]
    fields += [(f"{_PREFIX}[wastetypes][]", value) for value in wanted]

    return _Form(urljoin(_CALENDAR_URL, str(button["data-action"])), urlencode(fields))


def _ics_links(response, form: _Form, **_) -> list[str]:
    """The signed ICS export of every year the reply offers, in page order."""
    soup = BeautifulSoup(response.text, "html.parser")
    links = list(
        dict.fromkeys(
            urljoin(_CALENDAR_URL, str(tag["href"]))
            for tag in soup.find_all("a", href=True)
            if _ICS_LINK.search(str(tag["href"]))
        )
    )
    if not links:
        raise ValueError(
            "the calendar wizard returned no iCal link; the page layout may have "
            "changed."
        )
    return links


@final
class Source(BaseSource):
    TITLE = "Landratsamt Bodenseekreis"
    DESCRIPTION = "Source for Landratsamt Bodenseekreis, Germany."
    URL = _BASE_URL
    COUNTRY = "de"
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Deggenhausertal": {"municipality": "Deggenhausertal"},
        "Ueberlingen A, own bins": {
            "municipality": "Überlingen",
            "district": "Überlingen A",
            "waste_types": (
                "Restmüll 4-wöchentlich, Bioabfall wöchentlich, Gelber Sack, "
                "Papier 4-wöchentlich, Problemstoffsammlung"
            ),
        },
        "Friedrichshafen C": {
            "municipality": "Friedrichshafen",
            "district": "Friedrichshafen C",
        },
    }
    ERROR_TEST_CASES: ClassVar[dict] = {
        "unknown municipality": {"municipality": "Konstanz"},
        "district missing": {"municipality": "Markdorf"},
    }

    PARAMS = (
        municipality(),
        district(optional=True),
        waste_types(),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your municipality as listed in the waste calendar on "
            "https://www.bodenseekreis.de/umwelt-landnutzung/abfallentsorgung-privat/"
            "termine/abfuhrkalender/. Municipalities with several collection "
            "districts (e.g. Friedrichshafen, Markdorf, Überlingen) also need the "
            "district (e.g. 'Überlingen A'). The calendar lists both rhythms of "
            "residual and organic waste; to get only your own bins, enter the waste "
            "types as named on the website, comma separated, e.g. 'Restmüll "
            "2-wöchentlich, Bioabfall 2-wöchentlich, Gelber Sack'. Left empty, every "
            "type is included except the paper container on registration."
        ),
        "de": (
            "Gemeinde so eingeben, wie sie im Abfuhrkalender auf "
            "https://www.bodenseekreis.de/umwelt-landnutzung/abfallentsorgung-privat/"
            "termine/abfuhrkalender/ steht. Gemeinden mit mehreren Abfuhrbezirken "
            "(z. B. Friedrichshafen, Markdorf, Überlingen) brauchen zusätzlich den "
            "Bezirk (z. B. 'Überlingen A'). Der Kalender enthält Restmüll und "
            "Bioabfall in beiden Rhythmen; für nur die eigenen Tonnen die "
            "Abfallarten wie auf der Webseite benannt kommagetrennt eintragen, "
            "z. B. 'Restmüll 2-wöchentlich, Bioabfall 2-wöchentlich, Gelber Sack'. "
            "Leer lassen für alle Abfallarten außer dem Papiercontainer nach "
            "Anmeldung."
        ),
    }

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.RECYCLABLES,
        wt.PAPER,
        wt.GARDEN_WASTE,
        wt.HAZARDOUS,
        wt.METAL,
    ]

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Chain(
            retrievers.Lookup(_CALENDAR_URL, pick=_form),
            retrievers.Lookup(
                lambda form, **_: form.action,
                method="POST",
                data=lambda form, **_: form.body,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                pick=_ics_links,
            ),
        ),
        targets=lambda source, context: context[1],
        fetch=retrievers.Request(lambda url, context, **_: url),
    )
    parse = parsers.EachResponse(parsers.IcsParser())
    transform = ICSTransformer(
        clean=_type_label,
        carry_raw_label=True,
        type_value_map={
            "Restmüll 2-wöchentlich": wt.GENERAL_WASTE,
            "Restmüll 4-wöchentlich": wt.GENERAL_WASTE,
            "Bioabfall 2-wöchentlich": wt.ORGANIC,
            "Bioabfall wöchentlich": wt.ORGANIC,
            "Gelber Sack": wt.RECYCLABLES,
            "Papier 4-wöchentlich": wt.PAPER,
            "Papiercontainer 2-wöchentlich nur nach Anmeldung": wt.PAPER,
            "Papiersammlung Vereine": wt.PAPER,
            "Gartenabfall": wt.GARDEN_WASTE,
            "Christbaumsammlung": wt.GARDEN_WASTE,
            "Problemstoffsammlung": wt.HAZARDOUS,
            "Altmetallsammlung Vereine": wt.METAL,
        },
    )
