"""Landratsamt Bodenseekreis (bodenseekreis.de).

Composes: :class:`~waste_collection_schedule.retrievers.FanOutRetriever`. The
county's calendar export only answers a link the site signed itself: the
``cHash`` is keyed with the site's secret, so a trimmed or hand-built export URL
gets a 404 (#8248), and each signed link covers one calendar year. The source
fills in the page's calendar form, posts it to the form's ``generateCalLink``
action as the page's script does, and fetches every signed ICS link the reply
lists (one per year on offer, currently this year and next).

A municipality with a single collection district is posted without one, as the
page does; posting its district id returns empty calendars.

Restmüll and Bioabfall each come in two rhythms and a household has one of
them, so ``waste_types`` picks the page's checkboxes by the names printed next
to them. Left empty, the posted types are the ones the page's "Alle Müllarten
auswählen" ticks for the chosen municipality, so types limited to another
municipality and the paper container that needs registering stay out, as on the
page.

Some labels end in a note in brackets that changes from year to year (the stop
times of the hazardous-waste collection, the villages of a scrap-metal round).
The parser drops it, so the label, and the sensor built on it, stays the same
across years. The 4-weekly Restmüll dates fall on 2-weekly ones and both map to
general waste, so the raw label is carried and same-day duplicates are merged
by default, as in ``koppl_at``.
"""

from typing import Any, ClassVar, NamedTuple, final
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality, waste_types
from waste_collection_schedule.exceptions import SourceArgumentRequiredWithSuggestions
from waste_collection_schedule.transformers import ICSTransformer

_CALENDAR_URL = "https://www.bodenseekreis.de/umwelt-landnutzung/abfallentsorgung-privat/termine/abfuhrkalender/"
_FIELD = "tx_bodenseeawacalendar_calendar[{}]"


class _Form(NamedTuple):
    """The calendar form, filled in for one collection district."""

    action: str
    data: list[tuple[str, str]]


def _options(form: Any, selector: str) -> dict[str, str]:
    return {
        option.get_text(strip=True): str(option["value"])
        for option in form.select(selector)
        if option.get("value")
    }


def _names(value: Any) -> list[str]:
    """The configured waste types: a comma list, or a list of names."""
    items = value.split(",") if isinstance(value, str) else value or []
    return [name for name in (str(item).strip() for item in items) if name]


def _fill_form(response: Any, *_keys: Any, **params: Any) -> _Form:
    """Fill in the calendar page's form for the configured district."""
    form = BeautifulSoup(response.text, "html.parser").find("form", id="exportForm")
    button = form.find("button", class_="generate-calendar") if form else None
    if form is None or button is None:
        raise ValueError("Calendar form not found; the page layout may have changed.")

    city_id = lookups.resolve(
        _options(form, "#location-select option"),
        params["municipality"],
        argument="municipality",
        normalize=lookups.normalize_loose,
    )
    districts = _options(form, f'div[data-city="{city_id}"] option')
    if len(districts) == 1:
        district_id = ""
    elif not params["district"]:
        raise SourceArgumentRequiredWithSuggestions(
            "district", "this municipality has several districts", list(districts)
        )
    else:
        district_id = lookups.resolve(
            districts,
            params["district"],
            argument="district",
            normalize=lookups.normalize_loose,
        )

    # Every type the page offers this municipality, by the name printed next to
    # its checkbox, and whether "Alle Müllarten auswählen" ticks it.
    offered: dict[str, tuple[str, bool]] = {}
    for box in form.select(f'input[name="{_FIELD.format("wastetypes")}[]"]'):
        if box.get("data-city-filter") not in ("0", city_id):
            continue
        label = form.find("label", attrs={"for": box.get("id")})
        name = label.get_text(strip=True) if label else str(box["value"])
        offered[name] = (str(box["value"]), box.get("data-not-all") != "1")
    names = _names(params.get("waste_types"))
    if names:
        ids = {name: value for name, (value, _) in offered.items()}
        wanted = {
            lookups.resolve(
                ids, name, argument="waste_types", normalize=lookups.normalize_loose
            )
            for name in names
        }
        # Posted in page order, whatever order the names were given in.
        wastetypes = [value for value in ids.values() if value in wanted]
    else:
        wastetypes = [value for value, in_all in offered.values() if in_all]
    return _Form(
        action=urljoin(str(response.url), str(button["data-action"])),
        data=[
            *retrievers.form_inputs(str(form), hidden_only=True).items(),
            (_FIELD.format("city"), city_id),
            (_FIELD.format("district"), district_id),
            *((_FIELD.format("wastetypes") + "[]", value) for value in wastetypes),
        ],
    )


def _ics_links(response: Any, *_keys: Any, **_params: Any) -> list[str]:
    """The signed ICS links of the generated calendar, one per year."""
    soup = BeautifulSoup(response.text, "html.parser")
    links = list(
        dict.fromkeys(
            str(link["href"])
            for link in soup.find_all("a", href=True)
            if "%5Bformat%5D=ics" in str(link["href"])
        )
    )
    if not links:
        raise ValueError(
            "No ICS link in the calendar; the page layout may have changed."
        )
    return links


@final
class Source(BaseSource):
    TITLE = "Landratsamt Bodenseekreis"
    DESCRIPTION = "Source for Landratsamt Bodenseekreis, Germany."
    URL = "https://www.bodenseekreis.de"
    COUNTRY = "de"
    IGNORE_DUPLICATES_DEFAULT = True

    TEST_CASES: ClassVar[dict] = {
        "Friedrichshafen B": {
            "municipality": "Friedrichshafen",
            "district": "Friedrichshafen B",
        },
        "Hagnau": {"municipality": "Hagnau"},
        "Ueberlingen A, own bins": {
            "municipality": "Überlingen",
            "district": "Überlingen A",
            "waste_types": (
                "Restmüll 4-wöchentlich, Bioabfall wöchentlich, Gelber Sack, "
                "Papier 4-wöchentlich, Problemstoffsammlung"
            ),
        },
    }
    ERROR_TEST_CASES: ClassVar[dict] = {
        "unknown municipality": {"municipality": "Konstanz"},
        "district missing": {"municipality": "Markdorf"},
    }

    PARAMS = (municipality(), district(optional=True), waste_types())

    HOWTO: ClassVar[dict] = {
        "en": "Enter your municipality and collection district as listed on "
        f"<{_CALENDAR_URL}>. Leave the district empty if your municipality has only one. "
        "The calendar lists both rhythms of Restmüll and of Bioabfall. To get only "
        "your own bins, enter the waste types as named on that page, comma "
        "separated, e.g. 'Restmüll 4-wöchentlich, Bioabfall 2-wöchentlich, Gelber "
        "Sack'. Left empty, every type is included except the paper container "
        "that needs registering.",
        "de": "Geben Sie Ihren Wohnort und Abfuhrbezirk wie auf "
        f"<{_CALENDAR_URL}> an. Hat Ihr Wohnort nur einen Bezirk, bleibt das Feld leer. "
        "Der Kalender enthält Restmüll und Bioabfall in beiden Rhythmen. Für nur "
        "die eigenen Tonnen die Abfallarten wie auf der Seite benannt "
        "kommagetrennt eintragen, z. B. 'Restmüll 4-wöchentlich, Bioabfall "
        "2-wöchentlich, Gelber Sack'. Bleibt das Feld leer, sind alle Abfallarten "
        "enthalten außer dem Papiercontainer nach Anmeldung.",
    }

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.ORGANIC,
        wt.PAPER,
        wt.GARDEN_WASTE,
        wt.HAZARDOUS,
        wt.METAL,
    ]

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Chain(
            retrievers.Lookup(_CALENDAR_URL, pick=_fill_form),
            retrievers.Lookup(
                lambda form, **_: form.action,
                method="POST",
                data=lambda form, **_: form.data,
                pick=_ics_links,
            ),
        ),
        targets=lambda source, context: context[-1],
        fetch=retrievers.Request(lambda url, context, **_: url),
    )
    parse = parsers.EachResponse(parsers.IcsParser(regex=r"^(.*?)(?: \(.*\))?$"))

    transform = ICSTransformer(
        type_value_map={
            "Restmüll 2-wöchentlich": wt.GENERAL_WASTE,
            "Restmüll 4-wöchentlich": wt.GENERAL_WASTE,
            "Gelber Sack": wt.RECYCLABLES,
            "Bioabfall 2-wöchentlich": wt.ORGANIC,
            "Bioabfall wöchentlich": wt.ORGANIC,
            "Papier 4-wöchentlich": wt.PAPER,
            "Papiercontainer 2-wöchentlich nur nach Anmeldung": wt.PAPER,
            "Papiersammlung Vereine": wt.PAPER,
            "Gartenabfall": wt.GARDEN_WASTE,
            "Christbaumsammlung": wt.GARDEN_WASTE,
            "Problemstoffsammlung": wt.HAZARDOUS,
            "Altmetallsammlung Vereine": wt.METAL,
        },
        carry_raw_label=True,
    )
