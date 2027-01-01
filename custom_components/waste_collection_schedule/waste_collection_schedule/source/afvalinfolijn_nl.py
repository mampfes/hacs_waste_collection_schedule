"""Afvalinfolijn (GSD ICT-Services, NL).

One endpoint that takes numbered commands: 1 finds the address, 3 lists the
waste streams of the municipality and 4 the collection days of the address.
"""

import json
from typing import Any, ClassVar, final

from waste_collection_schedule import date_parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import postcode, text_field
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.regions import region
from waste_collection_schedule.transformers import RowTransformer

_API_URL = "https://api.afvalinfolijn.nl"
# The API only reads the JSON when it is sent as a form.
_HEADERS = {
    "Accept": "application/json",
    "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
}
_ADDRESS, _STREAMS, _DAYS = 1, 3, 4


def _command(cmd: int, **info: Any) -> str:
    return json.dumps({"Request": {"cmd": cmd, "info": info}})


def _suffix(address: dict) -> str:
    return f"{address['adr_huisletter'] or ''}{address['adr_toevoeging'] or ''}"


def _address(response, *_, postcode, house_number, suffix=None, **__) -> dict:
    addresses = response.json()["adressen"]
    if not addresses:
        raise SourceArgumentNotFound("postcode", f"{postcode} {house_number}")
    wanted = (suffix or "").replace(" ", "").casefold()
    for address in addresses:
        if _suffix(address).replace(" ", "").casefold() == wanted:
            return {"adm_id": address["adm_id"], "adr_id": address["adr_id"]}
    raise SourceArgumentNotFoundWithSuggestions(
        "suffix", suffix, [_suffix(address) or "(none)" for address in addresses]
    )


def _rows(responses, source) -> list[tuple[str, str]]:
    streams, days = (response.json() for response in responses)
    names = {s["fra_id"]: s["fra_name"].strip() for s in streams["afvalstromen"]}
    return [(d["rtd_datum"][:10], names[d["fra_id"]]) for d in days["inzameldagen"]]


@final
class Source(BaseSource):
    TITLE = "Afvalinfolijn"
    DESCRIPTION = (
        "Source for the Afvalinfolijn and Afvalinzicht calendars, used by "
        "several Dutch municipalities."
    )
    URL = "https://afvalinzicht.nl"
    COUNTRY = "nl"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@Timmy5314"]
    RAISE_ON_EMPTY = True

    REGIONS = (
        region("Gemeente Bergen (Limburg)", url="https://www.bergen.nl"),
        region("Gemeente Landsmeer", url="https://www.landsmeer.nl"),
        region("Gemeente Oosterhout", url="https://www.oosterhout.nl"),
    )

    TEST_CASES: ClassVar[dict] = {
        "Bergen (L), De Burkel 3": {"postcode": "5851CC", "house_number": "3"},
        "Landsmeer": {"postcode": "1121HG", "house_number": "5"},
        "Oosterhout": {"postcode": "4904SG", "house_number": 1},
    }

    PARAMS = (
        postcode(house_field="house_number"),
        text_field("suffix", "House letter/addition", optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter the same postcode and house number as in the waste app or on "
            "the calendar page of your municipality."
        ),
        "nl": (
            "Vul dezelfde postcode en hetzelfde huisnummer in als in de "
            "afval-app of op de afvalkalender van je gemeente."
        ),
    }

    WASTE_TYPES: ClassVar[list] = [
        wt.BULKY_WASTE,
        wt.GARDEN_WASTE,
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(
            _API_URL,
            method="POST",
            headers=_HEADERS,
            data=lambda postcode, house_number, suffix=None, **_: _command(
                _ADDRESS,
                adr_postcode=str(postcode).replace(" ", "").upper(),
                adr_huisnr=f"{house_number} {suffix or ''}".strip(),
            ),
            pick=_address,
        ),
        targets=lambda source, address: (_STREAMS, _DAYS),
        fetch=retrievers.Request(
            _API_URL,
            method="POST",
            headers=_HEADERS,
            data=lambda cmd, address, **_: _command(cmd, **address),
        ),
    )

    parse = staticmethod(_rows)

    transform = RowTransformer(
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        type_value_map={
            "Fijn huishoudelijk restafval": wt.GENERAL_WASTE,
            "GFT afval": wt.ORGANIC,
            "GFT+E afval": wt.ORGANIC,
            "Groente, fruit en tuinafval": wt.ORGANIC,
            "OPK afval": wt.PAPER,
            "Plastic, Blik en Drankenkartons": wt.RECYCLABLES,
            "PMD afval": wt.RECYCLABLES,
            "Rest afval": wt.GENERAL_WASTE,
        },
    )
