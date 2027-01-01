import datetime
import os
import sys

sys.path.append(
    os.path.abspath(
        os.path.join(
            os.path.dirname(__file__),
            "..",
            "custom_components",
            "waste_collection_schedule",
        )
    )
)

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.source import awg_wuppertal_de


def test_leading_type_preserves_hyphenated_waste_type():
    assert awg_wuppertal_de._leading_type("Restmüll-50%") == "Restmüll-50%"
    assert awg_wuppertal_de._leading_type("Restmüll - Detail") == "Restmüll"


def test_regular_and_50_percent_restmuell_stay_distinct():
    source = awg_wuppertal_de.Source(street="Hauptstraße")
    day = datetime.date(2027, 1, 8)

    regular = source.transform((day, "Restmüll"))
    half = source.transform((day, "Restmüll-50%"))

    assert regular is not None and half is not None
    assert regular.waste_type == wt.GENERAL_WASTE
    assert half.waste_type == wt.GENERAL_WASTE
    assert regular.original_label == "Restmüll"
    assert half.original_label == "Restmüll-50%"
    assert regular._bin_identity == "Restmüll"
    assert half._bin_identity == "Restmüll-50%"
    assert regular._bin_identity != half._bin_identity
    assert half.description == "Restmüll-50%"
