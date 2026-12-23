"""Landkreis Kusel (landkreis-kusel.de).

Demonstrates: the "submit the search form, then follow the download link of the
result page" shape, expressed as two ``IcsSessionRetriever`` steps. The iCal
endpoint takes an opaque location key that can not be derived reliably from the
``<select>`` (neither the option value nor always its label), so it is read off
the link the site itself offers.
"""

from datetime import datetime, timedelta
from typing import ClassVar, final
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from bs4.element import NavigableString
from waste_collection_schedule import parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import municipality
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.retrievers import form_inputs
from waste_collection_schedule.service.ICS import IcsFeedsParser, IcsSessionRetriever
from waste_collection_schedule.transformers import ICSTransformer

_API_URL = "https://abfallwirtschaft.landkreis-kusel.de"


def _make_comparable(ortsgemeinde: str) -> str:
    return (
        ortsgemeinde.lower()
        .replace("-", "")
        .replace(".", "")
        .replace("/", "")
        .replace(" ", "")
    )


def _pick_location(response, context) -> dict:
    """Read the option value of the municipality and the form's hidden state."""
    ortsgemeinde = context["ortsgemeinde"]
    soup = BeautifulSoup(response.text, "html.parser")
    select = soup.find("select", {"class": "form-select"})
    if not select or isinstance(select, NavigableString):
        raise ValueError("Invalid response from API")

    wanted = _make_comparable(ortsgemeinde)
    for option in select.find_all("option"):
        if _make_comparable(option.text) == wanted:
            value = option.get("value")
            if value:
                return {
                    "location": str(value),
                    "hidden": form_inputs(soup, hidden_only=True),
                }

    raise SourceArgumentNotFoundWithSuggestions(
        "ortsgemeinde",
        ortsgemeinde,
        [option.text for option in select.find_all("option")],
    )


def _search_form(location: str, hidden: dict, **_) -> dict:
    """The search form, asking for a rolling one-year window."""
    now = datetime.now()
    return {
        **hidden,
        "waste_calendar[location]": location,
        "waste_calendar[startDate]": now.strftime("%Y-%m-%d"),
        "waste_calendar[endDate]": (now + timedelta(days=365)).strftime("%Y-%m-%d"),
    }


def _pick_ical_link(response, context) -> dict:
    link = BeautifulSoup(response.text, "html.parser").select_one('a[href*="/ical?"]')
    if link is None:
        raise ValueError("Invalid response from API: iCal link not found")
    return {"ical_url": urljoin(_API_URL, str(link["href"]))}


@final
class Source(BaseSource):
    TITLE = "Landkreis Kusel"
    DESCRIPTION = "Source for Landkreis Kusel."
    URL = "https://www.landkreis-kusel.de/"
    COUNTRY = "de"

    TEST_CASES: ClassVar[dict] = {
        "Adenbach": {"ortsgemeinde": "Adenbach"},
        "St. Julian - Eschenau": {"ortsgemeinde": "St. Julian - Eschenau"},
        "rutsweiler glan (wrong spelling)": {"ortsgemeinde": "rutsweiler glan"},
        "Kusel": {"ortsgemeinde": "Kusel"},
    }

    PARAMS = (municipality("ortsgemeinde"),)

    RAISE_ON_EMPTY = True

    retrieve = IcsSessionRetriever(
        steps=[
            {"url": _API_URL, "extract": _pick_location},
            {
                "method": "POST",
                "url": _API_URL,
                "data": _search_form,
                "extract": _pick_ical_link,
            },
        ],
        feed_url=lambda ical_url, **_: ical_url,
        # The form takes a date window, so one request spans the year boundary.
        lookahead_month=None,
    )

    parse = IcsFeedsParser(parsers.IcsParser())

    transform = ICSTransformer(
        type_value_map={
            "Restmüll": wt.GENERAL_WASTE,
            "LVP-Abfälle": wt.RECYCLABLES,
            "Glas": wt.GLASS,
            "Bioabfall": wt.ORGANIC,
            "Papier": wt.PAPER,
            "Umweltmobil": wt.BULKY_WASTE,
        },
        # The feed's SUMMARY is e.g. "LVP-Abfälle (Gelbe Säcke) ()"; only the
        # first word identifies the waste type (matches the legacy source's
        # own ``d[1].split(" ")[0]``).
        clean=lambda label: label.split(" ")[0],
    )
