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
https://mohubudapest.hu/kerti-zoldhulladek-gyujtes.html. The dates outside 1 March
to 11 December are left out.

The bulky waste is not in that calendar. Its days are on a page per district, read by
:mod:`~waste_collection_schedule.service.MohuBpBulky`, which also looks the sector of
the address up if ``find_bulky_sector`` is switched on.
"""

import dataclasses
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
from waste_collection_schedule.config_params import (
    boolean,
    house_number,
    street,
    text_field,
)
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.service import MohuBpBulky as bulky
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import JsonTransformer

_API = "https://map.mohu.hu/api/WasteCalendar"
_GARDEN = "Kerti zöld hulladék"
_BY_ADDRESS = "the collection days differ by address"
# The standard help text ("only if different from the waste sector") does not apply:
# there is no other sector here. The HOWTO explains the field.
_BULKY_SECTOR = dataclasses.replace(field_terms.BULKY_ITEMS_SECTOR, descriptions={})

# Off by default: it sends the address to a third party.
_FIND_SECTOR = dataclasses.replace(
    boolean("find_bulky_sector", default=False),
    labels={
        "en": {
            "find_bulky_sector": "Find my bulky waste sector (sends the address to "
            "OpenStreetMap)"
        },
        "hu": {
            "find_bulky_sector": "Lomtalanítási körzet megkeresése (a címet elküldi az "
            "OpenStreetMapnek)"
        },
    },
)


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
    day = record["collectionDate"][5:10]
    return record["wasteStream"] != _GARDEN or "03-01" <= day <= "12-11"


@final
class Source(BaseSource):
    TITLE = "MOHU BUDAPEST Zrt. (Budapest)"
    DESCRIPTION = "Source script for www.mohubudapest.hu"
    URL = "https://www.mohubudapest.hu"
    COUNTRY = "hu"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
        wt.FOOD_WASTE,
        wt.BULKY_WASTE,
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
        "Eszék utca 14, bulky waste sector looked up": {
            "district": "1114",
            "street": "Eszék utca",
            "house_number": "14",
            "find_bulky_sector": True,
        },
        "Bem József utca 2, bulky waste sector 10": {
            "district": "1027",
            "street": "Bem József utca",
            "house_number": "2",
            "bulky_sector": "10",
        },
        "Váci utca 10 (district without bulky waste sectors)": {
            "district": "1052",
            "street": "Váci utca",
            "house_number": "10",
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
        "Unknown bulky waste sector": {
            "district": "1114",
            "street": "Eszék utca",
            "house_number": "14",
            "bulky_sector": "99",
        },
    }

    PARAMS = (
        text_field("district", "District (postcode)", coerce=str),
        street(),
        house_number(),
        text_field("bulky_sector", term=_BULKY_SECTOR, optional=True),
        _FIND_SECTOR,
        # Kept so configurations that set it keep loading; certificates are
        # always verified now.
        boolean("verify", default=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your district (its postcode, e.g. 1114), street and house "
            "number as the calendar at https://mohu.hu/hu/hulladeknaptar writes them. "
            "`verify` is no longer used.\n\n"
            "Garden waste is given from 1 March to 11 December.\n\n"
            "For the yearly bulky waste collection enter the number of your sector "
            "('körzet'), e.g. 4: choose your district on "
            "https://mohubudapest.hu/lomtalanitas-budapesten.html and find your "
            "address on its map. The sectors can change every year, so check the "
            "number when a new year's days are announced. The date is the day to put "
            "the waste out, after 18:00.\n\n"
            "Instead of entering the number you can switch on "
            "`find_bulky_sector`. The source then sends your postcode, street and "
            "house number to OpenStreetMap's public address search (Nominatim) and "
            "places the house on the district's map. It does not guess: if "
            "OpenStreetMap does not have the house, or it is near the edge of a "
            "sector, no bulky waste day is given and the log says so. An entered "
            "number always wins, and then no address is sent. "
            "Districts I and V have no sectors." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "Add meg a kerületedet (az irányítószámával, például 1114), az utcát és a "
            "házszámot úgy, ahogy a https://mohu.hu/hu/hulladeknaptar oldalon lévő "
            "naptár írja. A `verify` beállítást a forrás már nem használja.\n\n"
            "A zöldhulladék dátumai március 1. és december 11. között szerepelnek.\n\n"
            "Az évi lomtalanításhoz add meg a körzeted számát, például 4: a "
            "https://mohubudapest.hu/lomtalanitas-budapesten.html oldalon válaszd ki "
            "a kerületedet, és keresd meg a címedet a térképén. A körzetek évente "
            "változhatnak, ezért az új időpontok megjelenésekor ellenőrizd a számot. "
            "A dátum a lom kirakásának napja, 18 óra után.\n\n"
            "A szám beírása helyett bekapcsolhatod a `find_bulky_sector` beállítást. "
            "Ekkor a forrás elküldi az irányítószámodat, az utcádat és a házszámodat "
            "az OpenStreetMap nyilvános címkeresőjének (Nominatim), és a házadat "
            "megkeresi a kerület térképén. Nem találgat: ha az OpenStreetMap nem "
            "ismeri a házat, vagy az egy körzet széléhez közel van, nem jelenik meg "
            "lomtalanítási dátum, és erről bejegyzés kerül a naplóba. A beírt szám "
            "mindig elsőbbséget élvez, és olyankor a címed sem megy el. Az I. és az V. "
            "kerületben nincsenek körzetek." + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.Together(
        retrievers.FanOutRetriever(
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
                    json=lambda street_name, district, **_: _payload(
                        district, street_name
                    ),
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
        ),
        bulky.BulkyRetriever(),
    )
    parse = parsers.RoutedResponses(
        route=lambda response: "bulky" if "lomtalanitasi" in response.url else "days",
        parsers={
            "days": parsers.JsonParser("wasteCollection"),
            "bulky": bulky.BulkyDaysParser(),
        },
    )
    preprocess = preprocessors.RowFilter(_in_season)
    transform = JsonTransformer(
        date_key="collectionDate",
        type_key="wasteStream",
        type_value_map={
            "Kommunális": wt.GENERAL_WASTE,
            "Szelektív": wt.RECYCLABLES,
            _GARDEN: wt.GARDEN_WASTE,
            "Konyhai zöld- és élelmiszerhulladék": wt.FOOD_WASTE,
            bulky.BULKY: wt.BULKY_WASTE,
        },
        description_key="description",
    )
