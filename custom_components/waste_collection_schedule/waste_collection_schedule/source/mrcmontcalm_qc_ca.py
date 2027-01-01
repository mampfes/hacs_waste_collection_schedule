"""MRC de Montcalm, Quebec, Canada.

The MRC publishes one annual collection calendar PDF per municipality, all
linked from a single page under "Calendriers des collectes dans votre
municipalité". The year sits in the file name and the folder changed between
years ("/media/2026/GMR/Calendrier Collectes 2026_Saint-Jacques.pdf" then
"/media/GMR/Calendrier Collectes 2027_Saint-Jacques.pdf"), so the links are read
from the page rather than hardcoded.

Every calendar is the same poster: twelve month grids in three columns, the
month names printed vertically, Sunday-first weekday headers, and a legend at
the foot naming the colour of each stream. Collection days carry a coloured
blob; the fills are spot colours (or plain RGB in the 2027 reissue), so
``resolve_spot_colors`` resolves them before the palette is matched. A handful
of days print their numerals in a smaller face (two dates in one dark cell):
``day_font_size`` skips those numerals, ``stroke_colors={}`` ignores the hollow
ring printed beside them, and ``allow_unmarked_missing_days`` accepts the gap.

Five of the ten municipalities use this exact grid and are offered here.
Saint-Alexis, Saint-Liguori and Sainte-Marie-Salomé print one of those
special days with a real collection colour (the parser refuses a marker on an
unreadable numeral), and Saint-Lin-Laurentides and Sainte-Julienne print one
grid per sector on the same page, which would merge the two schedules.
"""

from typing import ClassVar, final

from waste_collection_schedule import parsers, regions, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import municipality
from waste_collection_schedule.service.MarkedPdfCalendar import (
    MarkedPdfCalendarParser,
)
from waste_collection_schedule.transformers import JsonTransformer

_INDEX_URL = (
    "https://www.mrcmontcalm.com/services/environnement/"
    "gestion-des-matieres-residuelles"
)

# "/storage/app/media/2026/GMR/Calendrier%20Collectes%202026_Saint-Jacques.pdf",
# "/storage/app/media/GMR/calendrier-collectes-2027saint-roch-de-lachigan.pdf":
# the year is always part of the file name.
# The URL-encoded space in "%20Collectes%202026" runs the digits together as
# "202026"; (?!\d) stops the leftmost match reading "2020" out of it.
_PDF_PATTERN = r"(20\d{2})(?!\d)[^/]*\.pdf$"

_MUNICIPALITIES = (
    "Saint-Calixte",
    "Saint-Esprit",
    "Saint-Jacques",
    "Saint-Roch-de-l'Achigan",
    "Saint-Roch-Ouest",
)


def _link_name(text: str) -> str:
    """Drop the "Municipalité de " / "Ville de " lead-in of the link text."""
    for prefix in ("Municipalité de ", "Ville de "):
        if text.startswith(prefix):
            return text[len(prefix) :]
    return text


@final
class Source(BaseSource):
    TITLE = "MRC de Montcalm"
    DESCRIPTION = (
        "Collection calendars published by the MRC de Montcalm (Quebec) for "
        "its municipalities."
    )
    URL = _INDEX_URL
    COUNTRY = "ca"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@FishieGoRawr"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.RECYCLABLES,
        wt.BULKY_WASTE,
        wt.GARDEN_WASTE,
        wt.HAZARDOUS,
    ]

    TEST_CASES: ClassVar[dict] = {
        name: {"municipality": name} for name in _MUNICIPALITIES
    }

    PARAMS = (municipality("municipality"),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your municipality as it is listed under 'Calendriers des "
            "collectes dans votre municipalité' at "
            "https://www.mrcmontcalm.com/services/environnement/"
            "gestion-des-matieres-residuelles: Saint-Calixte, Saint-Esprit, "
            "Saint-Jacques, Saint-Roch-de-l'Achigan or Saint-Roch-Ouest. The "
            "calendar also prints the household hazardous waste (RDD) drop-off "
            "days. Those are drop-off points, often in another municipality, "
            "not curbside pick-ups."
        ),
        "fr": (
            "Choisissez votre municipalité telle qu'elle figure sous "
            "« Calendriers des collectes dans votre municipalité » à "
            "https://www.mrcmontcalm.com/services/environnement/"
            "gestion-des-matieres-residuelles : Saint-Calixte, Saint-Esprit, "
            "Saint-Jacques, Saint-Roch-de-l'Achigan ou Saint-Roch-Ouest. Le "
            "calendrier indique aussi les journées de dépôt des résidus "
            "domestiques dangereux (RDD) : des points de dépôt, parfois dans une "
            "autre municipalité, et non une collecte en bordure de rue."
        ),
    }

    REGIONS = tuple(
        regions.region(name, url=_INDEX_URL, municipality=name)
        for name in _MUNICIPALITIES
    )

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(
            _INDEX_URL,
            pick=retrievers.yearly_links(
                _PDF_PATTERN, argument="municipality", link_name=_link_name
            ),
        ),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
    )
    parse = parsers.EachResponse(
        MarkedPdfCalendarParser(
            pages=(0,),
            months=(
                "Janvier",
                "Février",
                "Mars",
                "Avril",
                "Mai",
                "Juin",
                "Juillet",
                "Août",
                "Septembre",
                "Octobre",
                "Novembre",
                "Décembre",
            ),
            weekdays=("D", "L", "M", "M", "J", "V", "S"),
            weekday_offset=1,
            vertical_month_headings=True,
            resolve_spot_colors=True,
            alignment="left",
            day_font_size=(9, 14),
            allow_unmarked_missing_days=True,
            stroke_colors={},
            year_pattern=r"COLLECTES (20\d{2})",
            colors={
                "waste": (
                    (0.557092, 0.465095, 0.437446, 0.104768),
                    (0.463, 0.468, 0.481),
                ),
                "recycling": (
                    (0.961791, 0.415167, 0.0565194, 0.000366217),
                    (0.0, 0.487, 0.732),
                ),
                "compost": (
                    (0.300298, 0.718807, 1.0, 0.23975),
                    (0.579, 0.313, 0.135),
                ),
                "bulky": (
                    (0.0740978, 1.0, 0.846555, 0.0109255),
                    (0.859, 0.118, 0.211),
                ),
                "green": (
                    (0.558282, 0.0314031, 1.0, 0.0),
                    (0.498, 0.738, 0.258),
                ),
                "trees": ((0.0, 0.348, 0.994, 0.0), (0.992, 0.717, 0.078)),
                "rdd": ((0.0, 0.717, 0.986, 0.0), (0.952, 0.424, 0.138)),
            },
        )
    )
    transform = JsonTransformer(
        date_key="date",
        type_key="type",
        type_value_map={
            "waste": wt.GENERAL_WASTE,
            "recycling": wt.RECYCLABLES,
            "compost": wt.ORGANIC,
            "bulky": wt.BULKY_WASTE,
            "green": wt.GARDEN_WASTE,
            "trees": wt.GARDEN_WASTE,
            "rdd": wt.HAZARDOUS,
        },
    )
