# "Bloki i domki nad jeziorem" has a different layout and is not supported.
from typing import ClassVar, final

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district
from waste_collection_schedule.service.TypedMonthForm import TypedMonthFormParser
from waste_collection_schedule.transformers import ICSTransformer

_INDEX_URL = "https://zgkim-golina.pl/harmonogramy"
_YEAR_PATTERN = r"/files/harmonogram/(20\d\d)/"

MIXED = "Odpady zmieszane"
ASH = "Popioły"
BULKY = "Opony, elektrosprzęt, wielkogabaryty"
PLASTIC_METAL = "Metale i tworzywa sztuczne"
GLASS = "Szkło"
PAPER = "Papier"
BIO = "Bio"

_TYPES = {
    MIXED: wt.GENERAL_WASTE,
    ASH: wt.OTHER,
    BULKY: wt.BULKY_WASTE,
    PLASTIC_METAL: wt.RECYCLABLES,
    GLASS: wt.GLASS,
    PAPER: wt.PAPER,
    BIO: wt.ORGANIC,
}


@final
class Source(BaseSource):
    TITLE = "ZGKiM w Golinie"
    DESCRIPTION = "Source for ZGKiM w Golinie (Gmina Golina), Poland."
    URL = "https://zgkim-golina.pl"
    COUNTRY = "pl"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = list(_TYPES.values())

    TEST_CASES: ClassVar[dict] = {
        "Rejon 01 04": {"district": "01 04"},
        "Rejon 05 01": {"district": "05 01"},
        "Rejon 07 02": {"district": "07 02"},
    }

    PARAMS = (district("district"),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Find your street or village on https://zgkim-golina.pl/harmonogramy "
            "and enter the district number (Rejon) next to it, e.g. '01 04'. "
            "'Bloki i domki nad jeziorem' is not supported."
        ),
        "pl": (
            "Znajdź swoją ulicę lub miejscowość na stronie "
            "https://zgkim-golina.pl/harmonogramy i wpisz podany obok numer "
            "rejonu, np. '01 04'. Harmonogram 'Bloki i domki nad jeziorem' nie "
            "jest obsługiwany."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(
            _INDEX_URL,
            pick=retrievers.yearly_links(
                _YEAR_PATTERN + r"(?!.*bloki).*\.pdf$",
                argument="district",
                link_name=lambda text: text.removeprefix("Rejon "),
            ),
        ),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
    )
    parse = parsers.EachResponse(
        TypedMonthFormParser(
            tables=[
                ((100, 235, 420, 440), (MIXED, ASH)),
                ((530, 45, 830, 440), (PLASTIC_METAL, GLASS, PAPER, BIO)),
            ],
            single=((320, 170, 420, 235), BULKY),
            year_pattern=_YEAR_PATTERN,
        )
    )
    transform = ICSTransformer(type_value_map=_TYPES, carry_raw_label=True)
