"""Gmina Brzeźnica (powiat wadowicki), Poland.

The municipality links the schedule PDF of its contractor PUK EMPOL on its waste
page. The PDF prints month grids whose day cells carry the colour of a region
("rejon"), and a legend table that lists the villages of each region on the same
colour. It can cover part of a year only: the first 2027 edition ends in July.
"""

from collections.abc import Iterable
from typing import Any, ClassVar, final

from waste_collection_schedule import config_params, lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.service.MarkedPdfCalendar import MarkedPdfCalendarParser
from waste_collection_schedule.transformers import ICSTransformer

_PAGE = (
    "https://www.xn--brzenica-o3b.pl/dla-mieszkancow/zalatw-sprawe/gospodarka-odpadami"
)

_VILLAGES = (
    "Bęczyn",
    "Brzezinka",
    "Brzeźnica",
    "Chrząstowice",
    "Kopytówka",
    "Kossowa",
    "Łączany",
    "Marcyporęba",
    "Nowe Dwory",
    "Paszkówka",
    "Sosnowice",
    "Tłuczań",
    "Wyźrał",
)

MIXED_AND_BIO = "Komunalne zmieszane, bioodpady"
SELECTIVE = "Selektywnie zbierane"


def _village_dates(
    records: list[dict[str, Any]], source: BaseSource
) -> Iterable[tuple[Any, str]]:
    """Yield the dates printed in the colour of the configured village.

    The PDF states that the selective collection takes place every month on the
    first collection date of the mixed waste.
    """
    village = lookups.resolve(
        {name: name for name in _VILLAGES},
        source.params["village"],
        argument="village",
    )
    months: set[tuple[int, int]] = set()
    for record in records:  # sorted by date within each document
        region = record["label_colors"].get(village)
        if region is None:
            raise ValueError(f"The schedule PDF has no coloured cell for {village}")
        if record["type"] != region:
            continue
        date = record["date"]
        yield date, MIXED_AND_BIO
        if (date.year, date.month) not in months:
            months.add((date.year, date.month))
            yield date, SELECTIVE


@final
class Source(BaseSource):
    TITLE = "Gmina Brzeźnica (powiat wadowicki)"
    DESCRIPTION = "Source for Gmina Brzeźnica, powiat wadowicki, Poland."
    URL = "https://www.brzeznica.pl"
    COUNTRY = "pl"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@OWYP87"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.ORGANIC, wt.RECYCLABLES]

    TEST_CASES: ClassVar[dict] = {
        "Paszkówka": {"village": "Paszkówka"},
        "Tłuczań": {"village": "Tłuczań"},
    }

    PARAMS = (config_params.dropdown("village", list(_VILLAGES), "Village"),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Select your village. This source covers Gmina Brzeźnica in powiat "
            "wadowicki, not the village Brzeźnica in Gmina Bochnia. Ash is "
            "collected together with the mixed waste. The municipality may publish "
            "the schedule for part of the year only; later dates appear once it "
            "links the next PDF."
        ),
        "pl": (
            "Wybierz swoją miejscowość. Źródło obejmuje gminę Brzeźnica w powiecie "
            "wadowickim, a nie wieś Brzeźnica w gminie Bochnia. Popiół jest "
            "odbierany razem z odpadami zmieszanymi. Gmina może opublikować "
            "harmonogram tylko na część roku; kolejne terminy pojawią się, gdy "
            "udostępni następny plik PDF."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(
            _PAGE, pick=retrievers.yearly_links(r"harmonogram[^/]*?(20\d{2})[^/]*\.pdf")
        ),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda target, urls, **_: target),
    )
    parse = parsers.EachResponse(
        MarkedPdfCalendarParser(
            pages=(0,),
            months=(
                "Styczeń",
                "Luty",
                "Marzec",
                "Kwiecień",
                "Maj",
                "Czerwiec",
                "Lipiec",
                "Sierpień",
                "Wrzesień",
                "Październik",
                "Listopad",
                "Grudzień",
            ),
            weekdays=("Po", "Wt", "Śr", "Cz", "Pi", "So", "Ni"),
            year_pattern=r"W ROKU (20\d{2})",
            # Some day cells use another shade than the legend.
            colors={
                "I": ((0, 0.69, 0.94),),
                "II": ((1, 0, 0), (0.93, 0, 0)),
                "III": ((0.57, 0.82, 0.31), (0, 0.69, 0.31)),
                "IV": ((1, 1, 0),),
                "V": ((0.5, 0.5, 0.5), (0.65, 0.65, 0.65)),
                "VI": ((0.8, 0, 1),),
            },
            allow_partial_year=True,
            legend_labels=_VILLAGES,
            # The PDF carries stray numerals hidden below the day grid.
            allow_overprinted_days=True,
        )
    )
    preprocess = staticmethod(_village_dates)
    transform = ICSTransformer(
        type_value_map={
            MIXED_AND_BIO: [wt.GENERAL_WASTE, wt.ORGANIC],
            SELECTIVE: wt.RECYCLABLES,
        }
    )
