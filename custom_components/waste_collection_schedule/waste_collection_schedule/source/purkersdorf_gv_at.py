"""Stadtgemeinde Purkersdorf (purkersdorf.gv.at).

Composes :class:`~waste_collection_schedule.service.RiSKommunalAT.RiSKommunalRetriever`
and :class:`~waste_collection_schedule.service.RiSKommunalAT.RiSKommunalParser`.
The municipality runs the RiSKommunal CMS (the backend of the GEM2GO app) and
publishes a single town-wide waste calendar ("Müllabfuhrtermine"), so no
address lookup is required.

The calendar lists both residual-waste container series ("Restmüll (120 bis
240 l)" and "Restmüll (770 bis 1100 l)"). A household uses one of the two
container sizes, so ``restmuell`` filters out the other series via
:class:`~waste_collection_schedule.preprocessors.RowFilter`.
"""

from typing import ClassVar, final

from waste_collection_schedule import preprocessors
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown
from waste_collection_schedule.service.RiSKommunalAT import (
    RiSKommunalParser,
    RiSKommunalRetriever,
)
from waste_collection_schedule.transformers import ICSTransformer

_BASE_URL = "https://www.purkersdorf.gv.at"

# The town-wide calendar lists both residual-waste container series; a
# household uses either the regular bins (120–240 l) or large containers
# (770–1100 l).
_BIN_SIZES = ("120 bis 240 l", "770 bis 1100 l")


def _is_unselected_restmuell(label: str, bin_size: str) -> bool:
    """True if ``label`` is a Restmüll series for a different container size.

    A plain "Restmüll" entry (without a container-size suffix) and every
    non-Restmüll waste type are kept regardless of the selection.
    """
    low = label.lower()
    if "restmüll" not in low:
        return False
    return any(size in low and size != bin_size.lower() for size in _BIN_SIZES)


def _keep_selected(record, source) -> bool:
    """Drop the Restmüll container series the household did not choose.

    Runs before ``transform``, so ``record[1]`` holds the raw provider label.
    """
    bin_size = source.params.get("restmuell") if source is not None else None
    if not bin_size:
        return True
    return not _is_unselected_restmuell(record[1], bin_size)


@final
class Source(BaseSource):
    TITLE = "Stadtgemeinde Purkersdorf"
    DESCRIPTION = "Source for Stadtgemeinde Purkersdorf, Austria."
    URL = _BASE_URL
    COUNTRY = "at"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@bnbak"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Restmüll 120 bis 240 l": {"restmuell": "120 bis 240 l"},
        "Restmüll 770 bis 1100 l": {"restmuell": "770 bis 1100 l"},
    }

    PARAMS = (
        dropdown(
            "restmuell",
            list(_BIN_SIZES),
            label="Restmüll container size",
        ),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Purkersdorf publishes one town-wide waste calendar, so no street "
            "or address is required. Select your residual waste (Restmüll) "
            "container size ('120 bis 240 l' or '770 bis 1100 l'). All other "
            "waste types (Biomüll, Papier, Gelber Sack) apply to every "
            "household. Note that Purkersdorf publishes the first day of a "
            "3-day collection period."
        ),
        "de": (
            "Purkersdorf veröffentlicht einen einzigen gemeindeweiten "
            "Müllabfuhrplan, daher ist keine Straßen- oder Adressangabe nötig. "
            "Wählen Sie Ihre Restmüll-Gefäßgröße ('120 bis 240 l' oder "
            "'770 bis 1100 l'). Alle anderen Abfallarten (Biomüll, Papier, "
            "Gelber Sack) gelten für jeden Haushalt. Hinweis: Purkersdorf "
            "gibt jeweils den 1. Abholtag einer 3-tägigen Abholperiode an."
        ),
    }

    retrieve = RiSKommunalRetriever(
        base_url=_BASE_URL,
        query_params={
            "bdatum": "31.12.9999",
            "blnr": "",
            "detailonr": "225622707",
            "gnr_search": "0",
            "menuonr": "225625706",
            "sprache": "1",
            "typids": "225622707",
            "umkreis": "",
            "useronr": "0",
        },
        vdatum_today=True,
    )
    parse = RiSKommunalParser(strip_parens=False)
    preprocess = preprocessors.RowFilter(_keep_selected)

    # "Restmüll (120 bis 240 l)" and "Restmüll (770 bis 1100 l)" carry a
    # container-size suffix and do not match the shared vocabulary verbatim;
    # Biomüll, Papier and Gelber Sack resolve unmapped.
    transform = ICSTransformer(
        type_value_map={
            "Restmüll (120 bis 240 l)": wt.GENERAL_WASTE,
            "Restmüll (770 bis 1100 l)": wt.GENERAL_WASTE,
        },
    )
