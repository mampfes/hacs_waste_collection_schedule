"""St. Georgen bei Salzburg (gem-georgen.salzburg.at).

Composes: :class:`~waste_collection_schedule.service.RiSKommunalAT.RiSKommunalRetriever`
and :class:`~waste_collection_schedule.service.RiSKommunalAT.RiSKommunalParser`.
The municipality runs the RiSKommunal CMS (the backend of the GEM2GO app) and
publishes one "Müllabfuhrkalender" for every address, so the source needs no
address.

That one calendar carries both the 2-weekly and the 4-weekly general-waste
series ("2-wöchentliche Restmülltonne" / "4-wöchentliche Restmülltonne"), and a
household follows one of them. As in ``awb_es_de``, the optional
``restmuell_cadence`` argument keeps only the chosen series, so the
general-waste sensor shows a single household's collection dates rather than
both cadences merged. Both cadence labels are mapped explicitly because the
municipality's phrasing would not resolve against the shared vocabulary.
"""

from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown
from waste_collection_schedule.preprocessors import RowFilter
from waste_collection_schedule.service.RiSKommunalAT import (
    RiSKommunalParser,
    RiSKommunalRetriever,
)
from waste_collection_schedule.transformers import ICSTransformer

_BASE_URL = "https://www.gem-georgen.salzburg.at"

# The calendar lists both general-waste series; a household is on one of them.
_CADENCES = ("2-wöchentlich", "4-wöchentlich")


def _is_unselected_restmuell(label: str, cadence: str) -> bool:
    """True if ``label`` is a Restmüll cadence line other than ``cadence``.

    Every non-Restmüll type is kept.
    """
    low = label.lower()
    if "restmüll" not in low:
        return False
    return any(c in low and c != cadence.lower() for c in _CADENCES)


def _keep_chosen_cadence(record, source) -> bool:
    """Drop the general-waste series the resident did not choose."""
    cadence = source.params.get("restmuell_cadence") if source is not None else None
    if not cadence:
        return True
    return not _is_unselected_restmuell(record[1], cadence)


@final
class Source(BaseSource):
    TITLE = "St. Georgen bei Salzburg"
    DESCRIPTION = "Waste collection schedule for St. Georgen bei Salzburg, Austria."
    URL = _BASE_URL
    COUNTRY = "at"
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        # no address required: the municipality publishes a single calendar
        # (Müllabfuhrkalender) that applies to every address
        "St. Georgen bei Salzburg": {},
        "4-weekly general waste": {"restmuell_cadence": "4-wöchentlich"},
    }

    PARAMS = (
        dropdown(
            "restmuell_cadence",
            list(_CADENCES),
            label="Restmüll collection interval",
            optional=True,
        ),
    )

    retrieve = RiSKommunalRetriever(
        base_url=_BASE_URL,
        query_params={
            "bdatum": "31.12.9999",
            "blnr": "",
            "gnr_search": "0",
            # the "Müllabfuhrkalender" calendar type
            "menuonr": "219026614",
            "typids": "181571746",
            "detailonr": "181571746",
        },
        vdatum_today=True,
    )
    parse = RiSKommunalParser()
    preprocess = RowFilter(_keep_chosen_cadence)

    transform = ICSTransformer(
        type_value_map={
            "2-wöchentliche Restmülltonne": wt.GENERAL_WASTE,
            "4-wöchentliche Restmülltonne": wt.GENERAL_WASTE,
            "Biotonne": wt.ORGANIC,
            "Gelber Sack": wt.RECYCLABLES,
            "Altpapier": wt.PAPER,
        },
    )
