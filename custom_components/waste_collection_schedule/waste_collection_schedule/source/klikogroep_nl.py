from typing import ClassVar, final

from waste_collection_schedule import date_parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown, postcode
from waste_collection_schedule.exceptions import SourceArgumentNotFound
from waste_collection_schedule.regions import region
from waste_collection_schedule.transformers import RowTransformer

# municipality -> (title, url, portal, customer number in the portal)
_MUNICIPALITIES = {
    "maassluis": (
        "Gemeente Maassluis",
        "https://www.maassluis.nl",
        "https://cp-maassluis.klikocontainermanager.com",
        505,
    ),
    "oudeijsselstreek": (
        "Gemeente Oude IJsselstreek",
        "https://www.oude-ijsselstreek.nl",
        "https://cp-oudeijsselstreek.klikocontainermanager.com",
        454,
    ),
}


def _url(municipality, postcode, house_number, **_) -> str:
    _title, _site, portal, customer = _MUNICIPALITIES[municipality]
    postcode = str(postcode).replace(" ", "").upper()
    return f"{portal}/MyKliko/wasteCalendarJSON/{customer}/{postcode}/{house_number}"


def _rows(response, source) -> list[tuple[str, str]]:
    # 412 is the answer for an address outside the municipality, an empty
    # calendar the one for an address without containers.
    if response.status_code != 412:
        response.raise_for_status()
    calendar = response.json().get("calendar")
    if not calendar:
        params = source.params
        raise SourceArgumentNotFound(
            "postcode", f"{params['postcode']} {params['house_number']}"
        )
    return [(date, waste) for date, wastes in calendar.items() for waste in wastes]


@final
class Source(BaseSource):
    TITLE = "Kliko Groep"
    DESCRIPTION = "Source for Dutch municipalities with a Kliko Groep waste portal."
    URL = "https://www.klikogroep.nl"
    COUNTRY = "nl"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@Timmy5314"]
    RAISE_ON_EMPTY = True

    REGIONS = tuple(
        region(title, url=url, municipality=key)
        for key, (title, url, _portal, _customer) in _MUNICIPALITIES.items()
    )

    TEST_CASES: ClassVar[dict] = {
        "Maassluis": {
            "municipality": "maassluis",
            "postcode": "3144AS",
            "house_number": "2",
        },
        "Oude IJsselstreek": {
            "municipality": "oudeijsselstreek",
            "postcode": "7071CT",
            "house_number": 1,
        },
    }

    PARAMS = (
        dropdown("municipality", list(_MUNICIPALITIES), label="Municipality"),
        postcode(house_field="house_number"),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your municipality and enter the same postcode and house "
            "number as in the waste portal or app of your municipality."
        ),
        "nl": (
            "Kies je gemeente en vul dezelfde postcode en hetzelfde huisnummer "
            "in als in het afvalportaal of de afval-app van je gemeente."
        ),
    }

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    retrieve = retrievers.Request(
        _url, headers={"Accept": "application/json"}, raise_for_status=False
    )

    parse = staticmethod(_rows)

    transform = RowTransformer(
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        type_value_map={
            "gft+e": wt.ORGANIC,
            "OPK": wt.PAPER,
            "pbd": wt.RECYCLABLES,
        },
    )
