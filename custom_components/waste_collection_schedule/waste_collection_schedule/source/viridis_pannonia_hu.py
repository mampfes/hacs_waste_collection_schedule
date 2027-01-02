"""Viridis-Pannonia Nonprofit Kft. (Nagykanizsa, Hungary).

Viridis-Pannonia (NFV-Pannonia group) serves about 110 settlements around
Nagykanizsa, Nagyatád, Csurgó and Letenye in Zala and Somogy county. Its
calendar page lists every settlement twice: the provider's own day-grid design
(``/naptarak/<Name>.pdf``, not read) and, under "MOHU-féle, szöveges
naptárak", the MOHU-template calendar (``/naptarak/MOHU/<Name>-MOHU.pdf``),
the link text being the settlement.

The file name carries no year: the provider replaces the file in place at the
turn of the year (the 2026 files were uploaded on 29 December 2025), and the
year is read from the PDF heading ("2026. évi hulladéknaptár - Pat"). So there
is one URL per settlement, and ``KEEP_CURRENT_YEAR`` keeps the last days of the
old year once the new file has replaced it. Should the provider ever link
several years, the link naming the latest year is taken.

The PDFs are read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
Nagyatád prints a row per district and needs the ``district`` parameter with
the full printed names. Selective and garden waste are given for "Déli és
Északi városrész" or "Hókamalom puszta"; the southern and northern parts have
their own mixed waste day, so they give both names, separated by ";"
("Déli és Északi városrész; Északi városrész").
Nagykanizsa prints a street-dependent weekday table instead of the settlement
table and is not supported (no collection is found for it).

1 January is left out when the calendar does not say what happens on that day.

The bulky waste days printed beside the table are read by
:class:`~waste_collection_schedule.service.HuBulkyDays.WithBulkyDays`. Where
they differ by part (Nagyatád), the part named in ``district`` picks them
(:mod:`~waste_collection_schedule.service.HuBulkyStreets`).
"""

from __future__ import annotations

from typing import ClassVar, final

from waste_collection_schedule import lookups, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import district, municipality
from waste_collection_schedule.service import HuBulkyDays as bulky
from waste_collection_schedule.service import HuBulkyStreets as streets
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

_CALENDARS_URL = "https://www.nfv-pannonia.hu/aktualis/hulladekszallitasi-naptarak/"


@final
class Source(BaseSource):
    TITLE = "Viridis-Pannonia Nonprofit Kft."
    DESCRIPTION = (
        "Source for Viridis-Pannonia Nonprofit Kft. (Nagykanizsa) waste "
        "calendars: settlements around Nagykanizsa, Nagyatád, Csurgó and "
        "Letenye in Zala and Somogy county, Hungary."
    )
    URL = "https://www.viridis-pannonia.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True
    KEEP_CURRENT_YEAR = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
        wt.BULKY_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Nagyatád north": {
            "municipality": "Nagyatád",
            "district": "Déli és Északi városrész; Északi városrész",
        },
        "Pat": {"municipality": "Pat"},
        "Szenta": {"municipality": "szenta"},
        "Pötréte": {"municipality": "Potrete"},
        "Csurgó": {"municipality": "Csurgó"},
        "Nagyatád Hókamalom": {
            "municipality": "Nagyatád",
            "district": "Hókamalom puszta",
        },
        "Nagyatád Északi városrész": {
            "municipality": "Nagyatád",
            "district": "Déli és Északi városrész; Északi városrész",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Nagykanizsa (street table)": {"municipality": "Nagykanizsa"},
        "Nagyatád without district": {"municipality": "Nagyatád"},
        "Unknown settlement": {"municipality": "Kaposvár"},
    }

    PARAMS = (municipality(), district(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed under 'MOHU-féle, szöveges naptárak' "
            "on https://www.nfv-pannonia.hu/aktualis/hulladekszallitasi-naptarak/ "
            "(accents optional, e.g. 'Pötréte'). Leave 'District' empty unless "
            "your town's calendar has a row per district, then enter the full "
            "district name (Nagyatád: 'Hókamalom puszta', or 'Déli és Északi "
            "városrész; Déli városrész' or 'Déli és Északi városrész; Északi "
            "városrész', the second name giving your mixed waste day). "
            "Nagykanizsa has a street-dependent schedule and is not supported.\n\n"
            "The bulky waste days printed in the calendar are returned too. In "
            "Nagyatád they differ by part of the town: you get those of the part "
            "your 'District' names." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "A települést úgy írd be, ahogy a "
            "https://www.nfv-pannonia.hu/aktualis/hulladekszallitasi-naptarak/ "
            "oldalon a „MOHU-féle, szöveges naptárak” alatt szerepel (az ékezetek "
            "elhagyhatók), például „Pötréte”. A „Körzet” mezőt csak akkor töltsd ki, "
            "ha a településed naptárában körzetenként külön sor van: ekkor a teljes "
            "nevet írd be. Nagyatád: „Hókamalom puszta”, illetve „Déli és Északi "
            "városrész; Déli városrész” vagy „Déli és Északi városrész; Északi "
            "városrész”; a második név adja meg a vegyes hulladék napját. "
            "Nagykanizsát a forrás nem kezeli, mert ott utcánként más a rend.\n\n"
            "A naptárba nyomtatott lomtalanítási napokat is megkapod. Nagyatádon "
            "városrészenként eltérnek: azt a városrészt látod, amelyik a „Körzet” "
            "mezőben szerepel." + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.LookupChainRetriever(
        steps=(
            retrievers.Lookup(
                _CALENDARS_URL,
                pick=lookups.link_pick(
                    "municipality", href=r"/MOHU/[^/]+\.pdf(?:$|[?#])", newest=True
                ),
            ),
        ),
        url=lambda pdf_url, **_: pdf_url,
    )
    parse = streets.WithStreetBulkyDays(
        bulky.WithBulkyDays(grid.GridCalendarParser()),
        (streets.part_rows,),
        district="district",
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
            bulky.BULKY: wt.BULKY_WASTE,
        }
    )
