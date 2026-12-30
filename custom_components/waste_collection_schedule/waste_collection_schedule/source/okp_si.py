"""OKP Rogaška Slatina, Slovenia.

OKP (Javno podjetje za komunalne storitve Rogaška Slatina) collects household
waste in Rogaška Slatina, Rogatec, Šmarje pri Jelšah, Podčetrtek, Kozje and
Bistrica ob Sotli. Its search tool publishes a yearly overview per collection
group at https://odvoz.okp.si/iskalnik/pregledOdvoza: regular waste (mixed,
yellow bag, textile, white goods and electronics), bio waste, and glass/paper
per area. Each page paints the collection days of the year (holiday moves
included) and lists the settlements and streets collected on each weekday; the
shared ``service.OkpSi`` reads them and picks the household's weekday.
"""

from typing import ClassVar, final

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import house_number, municipality, street
from waste_collection_schedule.service.OkpSi import (
    OVERVIEW_URL,
    OverviewParser,
    SelectHousehold,
    is_interstitial,
    overview_targets,
)
from waste_collection_schedule.transformers import ICSTransformer


@final
class Source(BaseSource):
    TITLE = "OKP Rogaška Slatina"
    DESCRIPTION = (
        "Source for OKP Rogaška Slatina: Rogaška Slatina, Rogatec, Šmarje pri "
        "Jelšah, Podčetrtek, Kozje and Bistrica ob Sotli."
    )
    URL = "https://www.okp.si"
    COUNTRY = "si"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@tiefflieger666"]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Zahenberc, Rogatec": {
            "municipality": "Rogatec",
            "street": "Žahenberc",
            "house_number": "1",
        },
        "Spodnje Negonje, Rogaska Slatina": {
            "municipality": "Rogaška Slatina",
            "street": "Spodnje Negonje",
        },
        "Podcetrtek": {"municipality": "Podčetrtek", "street": "Olimje"},
        "Bistrica ob Sotli": {
            "municipality": "Bistrica ob Sotli",
            "street": "Kunšperk",
        },
        "Smarje pri Jelsah": {"municipality": "Šmarje pri Jelšah", "street": "Grliče"},
    }

    PARAMS = (
        municipality("municipality"),
        street("street"),
        house_number("house_number", optional=True),
    )

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.ORGANIC,
        wt.GLASS,
        wt.PAPER,
        wt.TEXTILES,
        wt.ELECTRONICS,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter the municipality (Rogaška Slatina, Rogatec, Šmarje pri Jelšah, "
            "Podčetrtek, Kozje or Bistrica ob Sotli) and the settlement or street "
            "as listed on https://odvoz.okp.si/iskalnik/index. A house number is "
            "only needed where a settlement is collected on several days "
            "(marked 'del*' in the schedule)."
        ),
        "sl": (
            "Vpišite občino (Rogaška Slatina, Rogatec, Šmarje pri Jelšah, "
            "Podčetrtek, Kozje ali Bistrica ob Sotli) ter naselje ali ulico, kot je "
            "zapisana na https://odvoz.okp.si/iskalnik/index. Hišna številka je "
            "potrebna le, kadar je odvoz v naselju razdeljen na več dni (oznaka "
            "'del*' v urniku)."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        targets=overview_targets,
        fetch=retrievers.Request(
            OVERVIEW_URL,
            params=lambda target, _context, **_: {
                "leto": target[0],
                "tipObjekta": 1,
                "skupina": target[1],
            },
            # The host answers some requests with a "Please wait while your
            # request is being verified" page that reloads itself.
            retry_if=is_interstitial,
            retries=3,
            retry_delay=6,
        ),
    )
    parse = parsers.EachResponse(OverviewParser())
    preprocess = SelectHousehold()
    transform = ICSTransformer(
        type_value_map={
            "Odvoz mešan komunalni odpad": wt.GENERAL_WASTE,
            "Odvoz rumena vreča": wt.RECYCLABLES,
            "Odvoz tekstil": wt.TEXTILES,
            "Odvoz bela tehnika in elektronska oprema": wt.ELECTRONICS,
            "Odvoz bioloških odpadkov": wt.ORGANIC,
            "Odvoz steklena embalaža": wt.GLASS,
            "Odvoz papir, časopisi, revije": wt.PAPER,
        },
    )
