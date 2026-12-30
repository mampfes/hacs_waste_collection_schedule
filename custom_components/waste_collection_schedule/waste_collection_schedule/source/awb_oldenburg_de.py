r"""AWB Oldenburg (oldenburg.de).

The calendar is the TYPO3 "collectioncalendar" extension's ICS export, and it
takes two lookups before anything can be downloaded: a GET scrapes the form's
street ``<select>`` and its hidden TYPO3 security tokens (``__csrf`` et al.),
then a POST resubmits those tokens with the resolved street index, the house
number, the year and every waste-type flag, and answers with a per-request
``exportIcs`` link carrying its own cHash.

The calendar is published per year, and the city offers next year's in the
form's year ``<select>`` from autumn on. ``YearlyRetriever`` therefore reads
the form once (``prepare``) and then, per year, posts it and downloads the
linked calendar. ``rollover_month=1`` tries the next year all year round, but
``_form_data`` only lets the request go out once the city lists that year, so
until then no extra request is made and the current year's calendar stands
alone. The form's tokens stay valid for both posts within one session.

The provider marks an estimated/uncertain collection date with a trailing
"``: !``" in the ICS summary; ``regex`` on ``IcsParser`` strips it, mirroring
the legacy source's ``ICS(regex=r"(.*)\:\s*\!")``. "Bioabfall" and
"Restabfall" already resolve against the standard German aliases;
"Altpapier", "Gelber Sack/Tonne" and "Sommerbiotonne" are Oldenburg-specific
phrasings mapped explicitly.
"""

from datetime import date
from typing import ClassVar, NamedTuple, final

from bs4 import BeautifulSoup, Tag
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import house_number, street
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.parsers import EachResponse, IcsParser
from waste_collection_schedule.retrievers import Lookup, Request, YearlyRetriever
from waste_collection_schedule.transformers import ICSTransformer

_BASE_URL = "https://www.oldenburg.de"
_API_URL = (
    _BASE_URL
    + "/startseite/stadtraum/umwelt/abfall-entsorgung/awb-von-a-bis-z/abfuhrkalender.html"
)
_FORM_FIELD = "tx_collectioncalendar_collectioncalendar"


class _CalendarForm(NamedTuple):
    """The calendar form: where it posts, what it posts and the years it offers."""

    post_url: str
    data: dict
    years: frozenset[str]


def _read_form(response, street: str, house_number, **_) -> _CalendarForm:
    """Resolve the street index and collect the form's TYPO3 security tokens."""
    street_value = street
    house_number_value = house_number

    soup = BeautifulSoup(response.text, "html.parser")

    # The calendar form is the second form on the page.
    form = soup.find_all("form")[1]

    street_select = form.find("select", {"name": f"{_FORM_FIELD}[street]"})
    if not isinstance(street_select, Tag):
        raise SourceArgumentNotFoundWithSuggestions("street", street_value, [])
    mapping = {
        opt.text.strip(): str(opt["value"])
        for opt in street_select.find_all("option")
        if opt.get("value")
    }
    if street_value not in mapping:
        raise SourceArgumentNotFoundWithSuggestions(
            "street", street_value, list(mapping.keys())
        )

    data = {
        inp["name"]: inp.get("value", "")
        for inp in form.find_all("input", {"name": True})
    }
    for waste_type_id in range(1, 6):
        data[f"{_FORM_FIELD}[wasteTypes][{waste_type_id}]"] = str(waste_type_id)
    data[f"{_FORM_FIELD}[street]"] = mapping[street_value]
    data[f"{_FORM_FIELD}[houseNumber]"] = str(house_number_value)
    data[f"{_FORM_FIELD}[privacyPolicy-checkbox]"] = "1"

    year_select = form.find("select", {"name": f"{_FORM_FIELD}[year]"})
    years = frozenset(
        str(opt["value"])
        for opt in (
            year_select.find_all("option") if isinstance(year_select, Tag) else []
        )
        if opt.get("value")
    )

    action = str(form.get("action", ""))
    return _CalendarForm(
        _BASE_URL + action if action.startswith("/") else action, data, years
    )


def _form_data(year: int, form: _CalendarForm, **_) -> dict:
    """The form for one year. A later year goes out only once the city offers it."""
    if year != date.today().year and str(year) not in form.years:
        # YearlyRetriever skips a next year that raises, keeping this year's dates.
        raise ValueError(f"AWB Oldenburg has not published the {year} calendar yet")
    return {**form.data, f"{_FORM_FIELD}[year]": str(year)}


def _find_export_link(response, year, form, *, house_number, **_) -> str:
    """Read the per-request ``exportIcs`` download link off the submitted form."""
    soup = BeautifulSoup(response.text, "html.parser")
    for anchor in soup.find_all("a", href=True):
        if "exportIcs" in anchor["href"]:
            href = str(anchor["href"])
            return _BASE_URL + href if href.startswith("/") else href

    raise SourceArgumentNotFoundWithSuggestions("house_number", house_number, [])


@final
class Source(BaseSource):
    TITLE = "AWB Oldenburg"
    DESCRIPTION = "Source for 'Abfallwirtschaftsbetrieb Stadt Oldenburg (Oldb)'."
    URL = _BASE_URL
    COUNTRY = "de"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Polizeiinspektion Oldenburg": {"street": "Friedhofsweg", "house_number": 30}
    }

    PARAMS = (
        street(field="street"),
        house_number(field="house_number"),
    )

    retrieve = YearlyRetriever(
        prepare=Lookup(_API_URL, pick=_read_form),
        fetch=Request(
            lambda year, form, export_link, **_: export_link,
            before=(
                Lookup(
                    lambda year, form, **_: form.post_url,
                    method="POST",
                    data=_form_data,
                    pick=_find_export_link,
                ),
            ),
        ),
        rollover_month=1,
    )
    parse = EachResponse(IcsParser(regex=r"(.*)\:\s*\!"))
    transform = ICSTransformer(
        type_value_map={
            "altpapier": wt.PAPER,
            "gelber sack/tonne": wt.RECYCLABLES,
            "sommerbiotonne": wt.ORGANIC,
        }
    )
