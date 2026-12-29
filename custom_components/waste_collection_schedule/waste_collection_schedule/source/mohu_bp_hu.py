"""MOHU BUDAPEST Zrt.: the waste calendar of Budapest.

The calendar at https://mohu.hu/hu/hulladeknaptar asks one JSON endpoint for
everything: without a street it answers with the postal code's streets, without a
house number with the street's numbers ("5.", "4/A", "13-15."), and with both with
the collection days of a whole year. The days of the next year are asked for in
December.

The endpoint also lists 13 settlements around Budapest. They are left out: on
2026-12-29 it had a collection of every waste type on every day of 2027 for eight
of them, and none for the others.

The endpoint prints the garden waste for every week of the year, though it is only
collected in its season: in 2026 from 2 March to 11 December, says
https://mohubudapest.hu. The dates outside March to November are left out.
"""

import datetime
import re
from typing import Any, ClassVar, final

from waste_collection_schedule import (
    field_terms,
    lookups,
    parsers,
    preprocessors,
    retrievers,
)
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import boolean, cascading_select
from waste_collection_schedule.exceptions import (
    Localized,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import JsonTransformer

_API = "https://map.mohu.hu/api/WasteCalendar"
_GARDEN = "Kerti zöld hulladék"
_ROMAN = (
    "I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX XXI XXII "
    "XXIII"
).split()
_BY_ADDRESS = Localized(
    "the collection days differ by address",
    hu="A gyűjtési napok címenként eltérnek.",
)


def _districts(response: Any, *_keys: Any, **_params: Any) -> list[tuple[str, str]]:
    """The postal codes with their district: ("1114 (Budapest XI.)", "1114")."""
    codes = [i["zipCode"] for i in response.json() if i["city"] == "Budapest"]
    return [
        (f"{code} (Budapest {_ROMAN[number - 1]}.)" if number else code, code)
        for code in codes
        if (number := int(code[1:3])) <= len(_ROMAN)
    ]


def _payload(
    district: Any, street: str = "", house_number: str = "", year: int | None = None
) -> dict[str, Any]:
    return {
        "city": "Budapest",
        "zipCode": str(district),
        "streetName": street,
        "houseNumber": house_number,
        "referenceDate": f"{year or datetime.date.today().year}-01-01",
        "fullYear": True,
    }


def _street(
    response: Any, *_keys: Any, district: Any, street: str | None = None, **_params: Any
) -> str:
    """The street as the calendar writes it."""
    if response.status_code == 400:
        raise SourceArgumentNotFoundWithSuggestions("district", district, [])
    response.raise_for_status()
    streets = response.json()["dropdownItems"]
    if not street:
        raise SourceArgumentRequiredWithSuggestions("street", _BY_ADDRESS, streets)
    return lookups.resolve(
        {name: name for name in streets},
        street,
        argument="street",
        normalize=lookups.normalize_loose,
    )


def _house_number(
    response: Any,
    _street_name: str,
    *_keys: Any,
    house_number: Any = None,
    **_params: Any,
) -> str:
    """The entry a house number is in: "5." for 5, "13-15." for 14."""
    answer = response.json()
    if answer["isResult"]:
        return ""  # one calendar for the whole street
    entries = answer["dropdownItems"]
    if house_number in (None, ""):
        raise SourceArgumentRequiredWithSuggestions(
            "house_number", _BY_ADDRESS, entries
        )
    wanted = _plain(house_number)
    for entry in entries:
        if _plain(entry) == wanted:
            return entry
    if wanted.isdigit():
        for entry in entries:
            ends = re.fullmatch(r"(\d+)-(\d+)", _plain(entry))
            if ends and int(ends[1]) <= int(wanted) <= int(ends[2]):
                return entry
    raise SourceArgumentNotFoundWithSuggestions("house_number", house_number, entries)


def _plain(house_number: Any) -> str:
    return re.sub(r"\s", "", str(house_number)).rstrip(".").casefold()


def _years(_source: BaseSource, _address: Any) -> list[int]:
    today = datetime.date.today()
    return [today.year, today.year + 1] if today.month == 12 else [today.year]


def _in_season(record: dict[str, Any], _source: BaseSource | None) -> bool:
    month = int(record["collectionDate"][5:7])
    return record["wasteStream"] != _GARDEN or 3 <= month <= 11


@final
class Source(BaseSource):
    TITLE = "MOHU Budapest"
    DESCRIPTION = "Source for the waste calendar of Budapest, Hungary (MOHU BUDAPEST)."
    URL = "https://www.mohubudapest.hu"
    COUNTRY = "hu"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
        wt.FOOD_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Test_3": {"district": 1202, "street": "Bölön utca", "house_number": 5},
        "Test_2": {"district": 1114, "street": "Szent Gellért tér", "house_number": 3},
        "Kosztolányi Dezső tér 4": {
            "district": "1114",
            "street": "Kosztolányi Dezső tér",
            "house_number": "4.",
        },
        "Eszék utca 14": {
            "district": "1114",
            "street": "eszek utca",
            "house_number": "14",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown street": {
            "district": "1114",
            "street": "Nincsilyen utca",
            "house_number": "1",
        },
        "Unknown house number": {
            "district": "1114",
            "street": "Szent Gellért tér",
            "house_number": "9999",
        },
    }

    PARAMS = (
        cascading_select(
            ("district", field_terms.DISTRICT),
            ("street", field_terms.STREET),
            ("house_number", field_terms.HOUSE_NUMBER),
        ),
        # Kept so configurations that set it keep loading; certificates are
        # always verified now.
        boolean("verify", default=True, term=field_terms.VERIFY_SSL),
    )

    get_choices = SuggestedChoices(
        district=retrievers.Lookup(f"{_API}/GetZipCodeCities", pick=_districts)
    )
    STEP_HINTS = StepHints(
        district={
            "en": "Choose the postal code of your address.",
            "hu": "Válaszd ki a címed irányítószámát.",
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your district (its postcode, e.g. 1114), street and house "
            "number as the calendar at https://mohu.hu/hu/hulladeknaptar writes them. "
            "`verify` is no longer used.\n\n"
            "Garden waste is given from March to November."
        ),
        "hu": (
            "Add meg a kerületedet (az irányítószámával, például 1114), az utcát és a "
            "házszámot úgy, ahogy a https://mohu.hu/hu/hulladeknaptar oldalon lévő "
            "naptár írja. A `verify` beállítást a forrás már nem használja.\n\n"
            "A zöldhulladék dátumai márciustól novemberig szerepelnek."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Chain(
            retrievers.Lookup(
                f"{_API}/GetWasteCollections",
                method="POST",
                json=lambda district, **_: _payload(district),
                raise_for_status=False,
                pick=_street,
            ),
            retrievers.Lookup(
                f"{_API}/GetWasteCollections",
                method="POST",
                json=lambda street_name, district, **_: _payload(district, street_name),
                pick=_house_number,
            ),
        ),
        targets=_years,
        fetch=retrievers.Request(
            f"{_API}/GetWasteCollections",
            method="POST",
            json=lambda year, address, district, **_: _payload(
                district, *address, year=year
            ),
        ),
    )
    parse = parsers.EachResponse(parsers.JsonParser("wasteCollection"))
    preprocess = preprocessors.RowFilter(_in_season)
    transform = JsonTransformer(
        date_key="collectionDate",
        type_key="wasteStream",
        type_value_map={
            "Kommunális": wt.GENERAL_WASTE,
            "Szelektív": wt.RECYCLABLES,
            _GARDEN: wt.GARDEN_WASTE,
            "Konyhai zöld- és élelmiszerhulladék": wt.FOOD_WASTE,
        },
    )
