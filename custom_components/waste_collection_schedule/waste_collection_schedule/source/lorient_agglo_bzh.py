"""Lorient Agglomération, France.

https://calendriercollecte.lorient-agglo.bzh/ generates a yearly PDF calendar
for an address: twelve month grids, each collection a coloured square behind
the day number (blue for non-recyclables, yellow for packaging, green for
biowaste). A day with two collections is a small picture split between both
colours, hence ``include_images``. Public holidays (a magenta disc) carry no
symbol; their catch-up day is a coloured square like any other collection.

The commune and street are checked against the provider's own lists first,
because an unknown address still gets a PDF, just an empty one. The island of
Groix is not served by this generator.
"""

import re
from typing import Any, ClassVar, final

from waste_collection_schedule import (
    config_params,
    field_terms,
    lookups,
    parsers,
    recurrence,
    retrievers,
)
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import SourceArgumentException
from waste_collection_schedule.field_terms import as_text
from waste_collection_schedule.service.PdfMarkerCalendar import (
    Marker,
    MarkerCalendarParser,
)
from waste_collection_schedule.transformers import ICSTransformer

_URL = "https://calendriercollecte.lorient-agglo.bzh/"
_API_URL = f"{_URL}api.php"

GENERAL = "Non-recyclables"
PACKAGING = "Emballages"
ORGANIC = "Biodéchets"

# The square behind a day number, or the picture of a split one.
_WIDTH = (10.0, 18.0)
_HEIGHT = (10.0, 16.0)


def _key(name: str) -> str:
    """A name with case, accents, spaces and punctuation ignored."""
    return lookups.normalize_loose(name).replace(" ", "")


def _commune(response: Any, **params: Any) -> tuple[str, str]:
    """The commune's INSEE code and its name as the calendar request spells it."""
    communes = {
        row["nom_commune"]: (row["code_insee"], row["nom_commune"])
        for row in response.json()
    }
    return lookups.resolve(
        communes, params["commune"], argument="commune", normalize=_key
    )


def _street(response: Any, _town: tuple[str, str], **params: Any) -> tuple[str, str]:
    """The street's type and name, as the calendar request takes them."""
    streets = {
        # A street without a type ("-") is listed by its name alone.
        f"{row['type_voie']} {row['nom_rue']}".removeprefix("- "): (
            row["type_voie"],
            row["nom_rue"],
        )
        for row in response.json()
    }
    return lookups.resolve(streets, params["street"], argument="street", normalize=_key)


def _house_number(value: object) -> str | None:
    """The digits of a house number ("12 bis" -> "12"); blank is no number."""
    text = as_text(value)
    if not text:
        return None
    number = re.match(r"\d+", text)
    if number is None or int(number.group()) == 0:
        raise SourceArgumentException(
            "house_number",
            f"'{text}' is not a house number: enter its digits, for example "
            "`12` or `12 bis`, or leave it empty for an address without one.",
        )
    return str(int(number.group()))  # "007" is sent as 7, as the page does


def _calendar(year: int, ids: tuple, house_number: str | None, **_: Any) -> dict:
    """The query string of one year's calendar for the resolved address."""
    (_, commune), (street_type, street_name) = ids
    return {
        "annee": year,
        "action": "generateCalendar",
        "nom_commune": commune,
        "type_voie": street_type,
        "nom_rue": street_name,
        # An address without a number is sent as the even side, as the
        # provider's page does.
        "numero": house_number or "",
        "cote_voie": "I" if house_number and int(house_number) % 2 else "P",
    }


@final
class Source(BaseSource):
    TITLE = "Lorient Agglomération"
    DESCRIPTION = "Source for Lorient Agglomération collection calendars, France."
    URL = _URL
    COUNTRY = "fr"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.ORGANIC]

    TEST_CASES: ClassVar[dict] = {
        "Lorient, 20 rue de Kermélo": {
            "commune": "Lorient",
            "street": "Rue de Kermélo",
            "house_number": 20,
        },
        # The town hall: two collections every Friday, a split cell each.
        "Calan, 2 place de l'Église": {
            "commune": "CALAN",
            "street": "PL DE L EGLISE",
            "house_number": "2",
        },
        # A street listed without a type, and without a house number.
        "Lorient, base des sous-marins": {
            "commune": "LORIENT",
            "street": "BASE DES SOUS MARINS",
        },
    }

    PARAMS = (
        config_params.municipality("commune"),
        config_params.street("street"),
        config_params.text_field(
            "house_number",
            term=field_terms.HOUSE_NUMBER,
            optional=True,
            coerce=_house_number,
        ),
    )

    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Look up your address on https://calendriercollecte.lorient-agglo.bzh/ "
            "and enter the commune, the street as the list there shows it (for "
            "example `RUE DE KERMELO` or `PL DE L EGLISE`) and your house "
            "number. On some streets the collection days depend on the side of "
            "the street or the number range, so enter the number whenever the "
            "address has one; leave it empty only for an address without one, "
            "which the provider then treats as the even side. Groix is not "
            "covered."
        ),
        "fr": (
            "Recherchez votre adresse sur "  # codespell:ignore adresse
            "https://calendriercollecte.lorient-agglo.bzh/ et indiquez la "
            "commune, la voie telle que la liste l'affiche (par exemple "  # codespell:ignore exemple
            "`RUE DE KERMELO` ou `PL DE L EGLISE`) et votre numéro. Dans "
            "certaines voies, les jours de collecte dépendent du côté de la voie "
            "ou de la plage de numéros : indiquez donc le numéro dès que "
            "l'adresse en a un, et laissez-le vide seulement pour une adresse "  # codespell:ignore adresse
            "sans numéro, que le service traite alors comme le côté pair. Groix "
            "n'est pas couverte."
        ),
    }

    retrieve = retrievers.YearlyRetriever(
        prepare=retrievers.Chain(
            retrievers.Lookup(
                _API_URL, params={"action": "getVilleCollecte"}, pick=_commune
            ),
            retrievers.Lookup(
                _API_URL,
                params=lambda town, **_: {
                    "action": "getVoieCollecte",
                    "code_insee": town[0],
                },
                pick=_street,
            ),
        ),
        fetch=retrievers.Request(_API_URL, params=_calendar, timeout=60),
    )
    parse = parsers.EachResponse(
        MarkerCalendarParser(
            [
                Marker(GENERAL, (0.04, 0.28, 0.44), width=_WIDTH, height=_HEIGHT),
                Marker(PACKAGING, (0.98, 0.69, 0.25), width=_WIDTH, height=_HEIGHT),
                Marker(ORGANIC, (0.17, 0.71, 0.45), width=_WIDTH, height=_HEIGHT),
            ],
            placement="cell",
            # The heading prints the house number beside the year; the request
            # names the year on its own.
            year_pattern=r"\bannee=(20\d{2})",
            weekdays=[
                name.upper()
                for name in recurrence.weekday_names("fr", abbreviated=True)
            ],
            include_images=True,
        ),
        # Next year's calendar is requested in December; a year the provider
        # cannot generate yet comes back as an HTML error page.
        skip_failures_from=1,
    )
    transform = ICSTransformer(
        type_value_map={
            GENERAL: wt.GENERAL_WASTE,
            PACKAGING: wt.RECYCLABLES,
            ORGANIC: wt.ORGANIC,
        }
    )
