from __future__ import annotations

import logging
from inspect import Parameter, Signature

from waste_collection_schedule import Collection, Icons
from waste_collection_schedule.exceptions import (
    SourceArgumentExceptionMultiple,
    SourceArgumentNotFound,
)
from waste_collection_schedule.source.muellmax_de import Source as MuellmaxSource

_LOGGER = logging.getLogger(__name__)
_DEPRECATION_WARNING_LOGGED = False

TITLE = "KAW Mainz und Mainz-Bingen AöR (Deprecated)"
DESCRIPTION = (
    "Deprecated source for KAW Mainz und Mainz-Bingen AöR. "
    "Please use Müllmax (muellmax_de) with service Mzb instead."
)
URL = "https://kaw-mainz-bingen.de/lk/abfuhrtermine"
TEST_CASES = {
    "Stadt Ingelheim Ingelheim Süd": {
        "bezirk": "Stadt Ingelheim",
        "ort": "Ingelheim Süd",
    },
    "Verbandsgemeinde Rhein-Selz, Mommenheim": {
        "bezirk": "Verbandsgemeinde Rhein-Selz",
        "ort": "mOmMenHeiM",
    },
    "Stadt Bingen, Bingen-Stadt": {
        "bezirk": "Stadt Bingen",
        "ort": "Bingen-Stadt",
    },
}

# KAW moved the district calendar to Müllmax (service id "Mzb"), see
# https://github.com/mampfes/hacs_waste_collection_schedule/issues/8400
MUELLMAX_SERVICE = "Mzb"

# matched as substrings of the Müllmax waste type names, e.g. "KAW Restabfall"
ICON_MAP = {
    "Restabfall": Icons.GENERAL_WASTE,
    "Bioabfall": Icons.BIO_KITCHEN,
    "Altpapier": Icons.PAPER,
    "Gelbe": Icons.RECYCLING,
    "Problemmüll": Icons.HAZARDOUS,
}


class Source:
    def __init__(self, bezirk: str, ort: str, strasse: str | None = None):
        global _DEPRECATION_WARNING_LOGGED

        # bezirk and strasse are kept for compatibility with existing
        # configurations. Müllmax selects the calendar by ort only.
        self._bezirk: str = bezirk
        self._ort: str = ort
        self._strasse: str | None = strasse
        if not _DEPRECATION_WARNING_LOGGED:
            _LOGGER.warning(
                "kaw_mainz_bingen_de is deprecated, please use muellmax_de "
                "with service Mzb instead"
            )
            _DEPRECATION_WARNING_LOGGED = True

    def fetch(self) -> list[Collection]:
        source = MuellmaxSource(
            service=MUELLMAX_SERVICE, mm_frm_ort_sel=self._ort.strip()
        )
        try:
            entries = source.fetch()
        except SourceArgumentExceptionMultiple as e:
            # Müllmax resets to its start page for an ort it does not know
            raise SourceArgumentNotFound("ort", self._ort) from e

        for entry in entries:
            icon = _icon(entry.type)
            if icon is not None:
                entry.set_icon(icon)
        return entries


def _icon(waste_type: str) -> str | None:
    return next(
        (icon for name, icon in ICON_MAP.items() if name in waste_type),
        None,
    )


Source.__init__.__signature__ = Signature(
    parameters=[
        Parameter("self", Parameter.POSITIONAL_OR_KEYWORD),
        Parameter("bezirk", Parameter.POSITIONAL_OR_KEYWORD, annotation=str),
        Parameter("ort", Parameter.POSITIONAL_OR_KEYWORD, annotation=str),
    ]
)
