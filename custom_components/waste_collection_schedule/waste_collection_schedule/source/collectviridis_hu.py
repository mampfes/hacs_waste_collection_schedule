"""Collect Viridis Kft. (Bicske, Hungary).

Collect Viridis collects waste around Bicske, Budakeszi and Pilisvörösvár (Fejér
and Pest county). Every page of its site carries a "Hulladéknaptárak" menu
linking one calendar PDF per settlement, the link text being the settlement
name. The file names are random (``/storage/pdf/<hash>.pdf``) and carry no
year: the site links a single calendar per settlement, and its year is read
from the PDF heading ("2026. évi hulladéknaptár - BICSKE"). When next year's
calendar replaces the link, the rest of the current year is kept from the
previous fetch (``KEEP_CURRENT_YEAR``).

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.

Fifteen of the listed settlements (Baracska, Biatorbágy, Budakeszi, Etyek,
Gyúró, Kajászó, Martonvásár, Nagykovácsi, Páty, Pilisszántó, Pilisvörösvár,
Remeteszőlős, Solymár, Tordas, Üröm) are assigned to DEPÓNIA Nonprofit Kft. in
MOHU's list and name DEPÓNIA in their calendar, so they overlap with the
``deponia_hu`` source; this source serves whatever the Collect Viridis site
lists.

Bicske, Budakeszi and Solymár print several mixed-waste weekdays (the day
depends on the street). In Budakeszi, entering the ``street`` (as printed in
the calendar's street list) adds the mixed-waste and selective dates; without
it only green waste is returned. The list gives the days of family houses,
blocks of flats are collected more often and are not covered. Bicske and
Solymár return no mixed-waste dates.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

from typing import ClassVar, final

from waste_collection_schedule import lookups, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import municipality, street
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://home.collectviridis.hu/"


@final
class Source(BaseSource):
    TITLE = "Collect Viridis Kft."
    DESCRIPTION = (
        "Source for Collect Viridis Kft. (Bicske) waste calendars: settlements "
        "around Bicske, Budakeszi and Pilisvörösvár in Fejér and Pest county, "
        "Hungary."
    )
    URL = "https://www.collectviridis.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True
    # One calendar is linked per settlement; next year's replaces it in place.
    KEEP_CURRENT_YEAR = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Bodmér": {"municipality": "Bodmér"},
        "Pilisszántó": {"municipality": "pilisszanto"},
        "Telki": {"municipality": "Telki"},
        "Óbarok": {"municipality": "Óbarok"},
        "Budakeszi Ady Endre utca": {
            "municipality": "Budakeszi",
            "street": "Ady Endre utca",
        },
    }

    PARAMS = (municipality(), street(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed in the 'Hulladéknaptárak' menu of "
            "https://www.collectviridis.hu (accents optional, e.g. 'Bodmér'). "
            "In Budakeszi enter the street as printed in the calendar's street "
            "list (e.g. 'Ady Endre utca') to add the mixed waste and selective "
            "dates; without it only green waste is returned. The list gives the "
            "days of family houses; blocks of flats are collected more often and "
            "are not covered. Bicske and Solymár return no mixed waste dates."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://www.collectviridis.hu oldal "
            "„Hulladéknaptárak” menüjében szerepel (az ékezetek elhagyhatók), például "
            "„Bodmér”. Budakeszin add meg az utcát is, úgy, ahogy a naptár "
            "utcajegyzékében áll, például „Ady Endre utca”: ettől jelennek meg a "
            "vegyes és a szelektív hulladék dátumai, nélküle csak a zöldhulladéké. A "
            "jegyzék a családi házak napjait tartalmazza; a társasházaktól gyakrabban "
            "szállítanak, ezeket a forrás nem kezeli. Bicskén és Solymáron a vegyes "
            "hulladék dátumai nem jelennek meg."
        ),
    }

    retrieve = retrievers.LookupChainRetriever(
        steps=(
            retrievers.Lookup(
                _HOME_URL,
                pick=lookups.link_pick("municipality", href=r"/storage/pdf/"),
            ),
        ),
        url=lambda calendar_url, **_: calendar_url,
    )
    parse = grid.GridCalendarParser(district=None, street="street")
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
