"""ETRA S.p.A., Veneto, Italy.

Every municipality ETRA serves has a "Calendario per la raccolta differenziata"
page on www.etraspa.it that looks the calendar up by street and house number.
The page's own requests are reused here:

1. ``/scelta-comune`` lists the municipalities (``COM-...`` ids).
2. ``/node/164`` (the calendar page) lists the streets of the municipality held
   in the ``comuneScelto`` cookie (``VIA-...`` ids).
3. A POST to ``/ajax/action/get-calendario-raccolta-per-zone-rifiuti-per-via``
   with the street id, house number and suffix returns one table per month
   (previous, current and next) with ``Data | Zona | Rifiuto`` rows, already
   narrowed to the zone of that house number. The month and year are only in
   the id of the table's container (``data122026-content``); the rows carry a
   weekday and a day ("Mer 02").
"""

import re
from typing import Any, ClassVar, final

from bs4 import BeautifulSoup, Tag
from waste_collection_schedule import (
    date_parsers,
    field_terms,
    lookups,
    parsers,
    regions,
)
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select, house_number
from waste_collection_schedule.retrievers import (
    Lookup,
    LookupChainRetriever,
    Request,
    Response,
    detached_source,
)
from waste_collection_schedule.transformers import HtmlTransformer

_BASE = "https://www.etraspa.it"
_CALENDAR_URL = f"{_BASE}/ajax/action/get-calendario-raccolta-per-zone-rifiuti-per-via"
# Households; ETRA uses UTZ-D-2 for businesses.
_HOUSEHOLD = "UTZ-D-1"

_MUNICIPALITIES = Request(f"{_BASE}/scelta-comune")
_STREETS = Request(
    f"{_BASE}/node/164",
    cookies=lambda municipality_id, *_, **__: {
        "comuneScelto": municipality_id,
        "menu-init": "casa",
    },
)

_MONTH_ID = re.compile(r"data(\d{2})(\d{4})-content")
_DAY = re.compile(r"\d{1,2}")
_HOUSE_NUMBER = re.compile(r"(\d+)\s*[/-]?\s*([A-Za-z]*)")


def _options(response: Response, selector: str, prefix: str) -> dict[str, str]:
    """``{name: id}`` for the ``<option>``s whose value starts with ``prefix``."""
    soup = BeautifulSoup(response.text, "html.parser")
    return {
        " ".join(option.get_text().split()): str(option["value"])
        for option in soup.select(selector)
        if str(option.get("value", "")).startswith(prefix)
    }


def _municipalities(response: Response) -> dict[str, str]:
    found = _options(response, "select option", "COM-")
    found.pop("ALTRI COMUNI", None)
    return found


def _streets(response: Response) -> dict[str, str]:
    return _options(response, "select#address-selector option", "VIA-")


def _pick_municipality(response: Response, municipality: Any = None, **_: Any) -> str:
    return lookups.resolve(
        _municipalities(response),
        municipality,
        argument="municipality",
        normalize=lookups.normalize_loose,
    )


def _pick_street(
    response: Response, municipality_id: str, *, street: Any = None, **_: Any
) -> str:
    return lookups.resolve(
        _streets(response), street, argument="street", normalize=lookups.normalize_loose
    )


def _calendar_form(street_id: str, house_number: Any) -> dict[str, str]:
    """The form the page posts: "26/A" or "26A" is number 26, suffix A."""
    text = str(house_number).strip()
    match = _HOUSE_NUMBER.fullmatch(text)
    number, suffix = match.groups() if match else (text, "")
    return {
        "via": street_id,
        "civico": number,
        "barrato": suffix.upper(),
        "tipoUtenza": _HOUSEHOLD,
    }


def _row_date(row: Tag) -> str:
    """``dd/mm/yyyy`` from the row's day and its month table's id."""
    container = row.find_parent("div", id=_MONTH_ID)
    cell = row.find("td")
    if container is None or cell is None:
        return ""
    month_id = _MONTH_ID.fullmatch(str(container["id"]))
    day = _DAY.search(cell.get_text())
    if month_id is None or day is None:
        return ""
    month, year = month_id.groups()
    return f"{day.group()}/{month}/{year}"


def _row_label(row: Tag) -> str:
    cells = row.find_all("td")
    return " ".join(cells[-1].get_text().split()) if len(cells) == 3 else ""


@final
class Source(BaseSource):
    TITLE = "ETRA S.p.A."
    DESCRIPTION = "Waste collection schedule for ETRA S.p.A. municipalities, Italy."
    URL = "https://www.etraspa.it"
    COUNTRY = "it"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@jan-tdy", "@marcotisi"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.RECYCLABLES,
        wt.PAPER,
        wt.GLASS,
        wt.GARDEN_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "San Martino di Lupari, Via Roma 1": {
            "municipality": "SAN MARTINO DI LUPARI",
            "street": "VIA ROMA",
            "house_number": "1",
        },
        "Bassano del Grappa, Via Matteotti 2": {
            "municipality": "BASSANO DEL GRAPPA",
            "street": "VIA MATTEOTTI",
            "house_number": "2",
        },
        "Vigonza, Via Roma 1": {
            "municipality": "VIGONZA",
            "street": "VIA ROMA",
            "house_number": "1",
        },
        "Cittadella, Via Roma 3/A": {
            "municipality": "CITTADELLA",
            "street": "VIA ROMA",
            "house_number": "3/A",
        },
        "Rubano, Via Roma 10": {
            "municipality": "RUBANO",
            "street": "VIA ROMA",
            "house_number": 10,
        },
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("street", field_terms.STREET),
        ),
        house_number(),
    )

    # One discoverable listing per municipality ETRA publishes a
    # calendar for, with `municipality` pre-filled; see
    # doc/regions/etraspa_it.yaml for the verified list and the
    # municipalities deliberately left out.
    REGIONS = regions.from_yaml("etraspa_it", municipality="municipality")

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your municipality and street as listed on ETRA's "
            "'Calendario per la raccolta differenziata' page, then enter your "
            "house number (with its suffix, e.g. 26/A, if it has one): ETRA "
            "assigns the collection zone by house number."
        ),
        "it": (
            "Scegli il comune e la via come compaiono nella pagina 'Calendario "
            "per la raccolta differenziata' di ETRA, poi inserisci il numero "
            "civico (con il barrato, es. 26/A, se presente): ETRA assegna la "
            "zona di raccolta in base al civico."
        ),
    }

    retrieve = LookupChainRetriever(
        steps=(
            Lookup(_MUNICIPALITIES, pick=_pick_municipality),
            Lookup(_STREETS, pick=_pick_street),
        ),
        url=_CALENDAR_URL,
        method="POST",
        data=lambda municipality_id, street_id, house_number, **_: _calendar_form(
            street_id, house_number
        ),
        raise_for_status=True,
    )

    # The month tabs are always there; an address ETRA publishes no calendar
    # for (e.g. Asiago) has no month tables, which RAISE_ON_EMPTY reports.
    parse = parsers.HtmlParser("div.result-content tbody tr", require=["div#tabs"])

    transform = HtmlTransformer(
        date_getter=_row_date,
        type_getter=_row_label,
        parse_date=date_parsers.for_format("%d/%m/%Y"),
        type_value_map={
            "Secco": wt.GENERAL_WASTE,
            "Umido": wt.ORGANIC,
            "Plastica": wt.RECYCLABLES,
            "Carta e cartone": wt.PAPER,
            "Vetro": wt.GLASS,
            "Verde e ramaglie": wt.GARDEN_WASTE,
        },
    )

    @classmethod
    def get_choices(cls, field: str, selections: dict) -> list[str]:
        """Municipalities, then the chosen municipality's streets, as ETRA spells them."""
        walker = detached_source()
        municipalities = _municipalities(_MUNICIPALITIES(walker))
        if field == "municipality":
            return sorted(municipalities)
        if field != "street" or not selections.get("municipality"):
            return []
        municipality_id = lookups.resolve(
            municipalities,
            selections["municipality"],
            argument="municipality",
            normalize=lookups.normalize_loose,
        )
        return sorted(_streets(_STREETS(walker, municipality_id)))
