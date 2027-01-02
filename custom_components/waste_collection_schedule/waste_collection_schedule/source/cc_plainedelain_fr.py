"""Communauté de Communes de la Plaine de l'Ain (CCPA), France.

The CCPA publishes one yearly collection calendar PDF per commune group
("MEXIMIEUX_OUEST_CALENDRIER_COLLECTE_2027.pdf"), all linked from one page
whose link text names the commune ("MEXIMIEUX Ouest", "AMBRONAY"). The link is
found by its text rather than its URL: ``retrievers.yearly_links`` keeps the
commune's calendars from this year on, suggesting the listed communes when the
name does not match.

Every calendar is one page of twelve month grids, a day's cell painted green for
household waste, yellow for recycling, or split diagonally between the two. Up
to 2026 the calendars were two-page text grids under other names
("15_MEXIMIEUX_OUEST_2026_CALENDRIER_A4_CORR-1.pdf"); the page still links
them, several under a commune name that it no longer uses, so they are left out.
"""

from typing import ClassVar, final

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import municipality
from waste_collection_schedule.service.PdfMarkerCalendar import (
    Marker,
    MarkerCalendarParser,
)
from waste_collection_schedule.transformers import ICSTransformer

_INDEX_URL = (
    "https://cc-plainedelain.fr/les-services/gerer-vos-dechets/"
    "les-calendriers-de-collecte/"
)

# "/MEXIMIEUX_OUEST_CALENDRIER_COLLECTE_2027.pdf",
# "/AMBERIEU_HYPERCENTRE_CALENDRIER2027_CORR_compressed.pdf": the year sits in the
# file name (never in the /uploads/YYYY/MM/ folder, which is the upload date). The
# calendars up to 2026 start with a number.
_PDF_PATTERN = r"/(?!\d+_)(?=[^/]*CALENDRIER)[^/]*?(20\d\d)[^/]*\.pdf$"
_YEAR_PATTERN = r"(20\d\d)(?:[_-][^/]*)?\.pdf$"

_GENERAL = "Ordures ménagères"
_RECYCLING = "Tri sélectif"


@final
class Source(BaseSource):
    TITLE = "Communauté de Communes de la Plaine de l'Ain"
    DESCRIPTION = (
        "Source for the collection calendars of the Communauté de Communes de la "
        "Plaine de l'Ain (CCPA), France."
    )
    URL = "https://cc-plainedelain.fr"
    COUNTRY = "fr"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@bbr111"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES]

    TEST_CASES: ClassVar[dict] = {
        "Meximieux Ouest": {"municipality": "Meximieux OUEST"},
        "Meximieux Est-Sud": {"municipality": "Meximieux Est-Sud"},
        "Perouges": {"municipality": "Perouges"},
    }

    PARAMS = (municipality("municipality"),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your commune exactly as it is listed on "
            "https://cc-plainedelain.fr/les-services/gerer-vos-dechets/"
            "les-calendriers-de-collecte/ (for example 'Ambronay', "
            "'Meximieux Ouest' or 'Meximieux Est-Sud'). Case, accents and "
            "hyphens are ignored."
        ),
        "fr": (
            "Saisissez votre commune telle qu'elle figure sur "
            "https://cc-plainedelain.fr/les-services/gerer-vos-dechets/"
            "les-calendriers-de-collecte/ (par exemple « Ambronay », "  # codespell:ignore exemple
            "« Meximieux Ouest » ou « Meximieux Est-Sud »). La casse, les "
            "accents et les traits d'union sont ignorés."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(
            _INDEX_URL,
            pick=retrievers.yearly_links(_PDF_PATTERN, argument="municipality"),
        ),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(lambda url, urls, **_: url),
    )
    parse = parsers.EachResponse(
        MarkerCalendarParser(
            [
                Marker(
                    _GENERAL, (0.9, 0.35, 0.9, 0.25), width=(18, 28), height=(12, 20)
                ),
                Marker(
                    _RECYCLING, (0.0, 0.25, 0.9, 0.0), width=(18, 28), height=(12, 20)
                ),
            ],
            placement="cell",
            year_pattern=_YEAR_PATTERN,
            weekdays=("LU", "MA", "ME", "JE", "VE", "SA", "DI"),
        )
    )
    transform = ICSTransformer()
