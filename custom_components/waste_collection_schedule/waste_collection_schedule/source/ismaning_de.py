from datetime import datetime
from typing import ClassVar, final
from zoneinfo import ZoneInfo

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown, house_number, street
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.parsers import EachResponse, JsonParser
from waste_collection_schedule.preprocessors import RowFilter
from waste_collection_schedule.retrievers import FanOutRetriever, Lookup, Request
from waste_collection_schedule.transformers import JsonTransformer

AJAX_URL = "https://ismaning.de/wp-admin/admin-ajax.php"
_HEADERS = {"referer": "https://ismaning.de/umwelt-energie/abfall/abfallkalender/"}


def _form(operation: str, **fields) -> dict:
    return {"action": "iak_public", "operation": operation, "preview": "", **fields}


def _pick_years(response, **_) -> list[int]:
    """The published calendar years which are not over yet."""
    # Evaluated on every fetch: Home Assistant reuses the same Source instance.
    current = datetime.now(ZoneInfo("Europe/Berlin")).year
    return [y for y in response.json()["data"]["years"] if int(y) >= current]


def _pick_street(response, year, years, *, street, **_) -> int | None:
    """Street id, or None if the year has no street list yet."""
    streets = {s["name"].strip(): s["id"] for s in response.json()["data"]["streets"]}
    if not streets:
        return None
    wanted = str(street).strip().casefold()
    for name, street_id in streets.items():
        if name.casefold() == wanted:
            return street_id
    raise SourceArgumentNotFoundWithSuggestions("street", street, list(streets))


def _pick_house(response, year, years, street_id, *, street_nr=None, **_) -> str:
    """The ``house`` form value: empty for streets which are not split."""
    data = response.json()["data"]
    if not data["house_required"]:
        return ""
    numbers = [str(n) for n in data["houses"]]
    wanted = str(street_nr or "").strip()
    if not wanted:
        raise SourceArgumentRequiredWithSuggestions(
            "street_nr", "this street requires a house number.", numbers
        )
    for number in numbers:
        if number.casefold() == wanted.casefold():
            return number
    if data["other_houses"]:
        return "*"
    raise SourceArgumentNotFoundWithSuggestions("street_nr", wanted, numbers)


def _is_collection(record, source) -> bool:
    # The calendar also lists public holidays.
    return record["kind"] != "holiday"


@final
class Source(BaseSource):
    TITLE = "Gemeinde Ismaning – Abfallkalender"
    DESCRIPTION = (
        "Source for the waste collection schedule of the community Ismaning, Germany."
    )
    URL = "https://ismaning.de/umwelt-energie/abfall/abfallkalender/"
    COUNTRY = "de"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@Kufi089"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.HAZARDOUS,
        wt.GARDEN_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Am Englischen Garten (ohne Hausnummer)": {"street": "Am Englischen Garten"},
        "Bahnhofstraße 5 (mit Hausnummer)": {
            "street": "Bahnhofstraße",
            "street_nr": "5",
        },
        "Adalperostraße (4-rädrig)": {
            "street": "Adalperostraße (13 - 47) und (2 - 94)",
            "street_nr": "13",
            "bin_type": "4",
        },
    }

    PARAMS = (
        street("street"),
        house_number("street_nr", optional=True),
        dropdown(
            "bin_type", ["2", "4"], label="Bin type (number of wheels)", default="2"
        ),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Select the bin type: 2 for two-wheeled bins (default), 4 for "
            "four-wheeled containers. Enter your street as it is listed for that "
            "bin type on the calendar page. A house number is only needed if the "
            "page asks for one."
        ),
        "de": (
            "Wählen Sie die Tonnenart: 2 für 2-rädrige Tonnen (Standard), 4 für "
            "4-rädrige Container. Geben Sie Ihre Straße so ein, wie sie auf der "
            "Kalenderseite für diese Tonnenart aufgeführt ist. Eine Hausnummer ist "
            "nur nötig, wenn die Seite danach fragt."
        ),
    }

    # One calendar per published year; street ids are looked up for each.
    retrieve = FanOutRetriever(
        prepare=Lookup(
            AJAX_URL,
            method="POST",
            data=_form("years"),
            headers=_HEADERS,
            pick=_pick_years,
        ),
        targets=lambda source, years: years,
        fetch=Request(
            AJAX_URL,
            method="POST",
            before=(
                Lookup(
                    AJAX_URL,
                    method="POST",
                    data=lambda year, years, *, bin_type, **_: _form(
                        "streets", year=year, bin_type=str(bin_type)
                    ),
                    headers=_HEADERS,
                    pick=_pick_street,
                ),
                Lookup(
                    AJAX_URL,
                    method="POST",
                    data=lambda year, years, street_id, *, bin_type, **_: _form(
                        "houses",
                        year=year,
                        bin_type=str(bin_type),
                        street_id=street_id,
                    ),
                    headers=_HEADERS,
                    when=lambda year, years, street_id, **_: street_id is not None,
                    pick=_pick_house,
                ),
            ),
            when=lambda year, years, street_id, house, **_: street_id is not None,
            data=lambda year, years, street_id, house, *, bin_type, **_: _form(
                "calendar",
                year=year,
                bin_type=str(bin_type),
                street_id=street_id,
                house=house,
            ),
            headers=_HEADERS,
        ),
    )
    parse = EachResponse(JsonParser("data", "events"))
    preprocess = RowFilter(_is_collection)
    transform = JsonTransformer(
        date_key="date",
        type_key="title",
        type_value_map={
            "Restmüll": wt.GENERAL_WASTE,
            "Biomüll": wt.ORGANIC,
            "Papier": wt.PAPER,
            "Gelber Sack": wt.RECYCLABLES,
            "Giftmobil": wt.HAZARDOUS,
            "Giftmobil-Samstag": wt.HAZARDOUS,
            "Giftmobil-Fischerhäuser": wt.HAZARDOUS,
            "Christbaumabholung": wt.GARDEN_WASTE,
            # Community-wide volunteer litter-picking day, not a bulky waste collection.
            "Rama-Dama": wt.OTHER,
        },
        carry_raw_label=True,
    )
