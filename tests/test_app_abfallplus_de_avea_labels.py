import datetime
import os
import sys

import pytest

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
from waste_collection_schedule.source import app_abfallplus_de


@pytest.mark.parametrize(
    ("raw_label", "expected_type"),
    [
        ("Grünschnittsammlung Rheindorf", wt.GARDEN_WASTE),
        ("Grünschnittsammlung Schlebusch", wt.GARDEN_WASTE),
        ("Grünschnittsammlung Hitdorf", wt.GARDEN_WASTE),
        ("Schadstoffmobil Bürrig - ", wt.HAZARDOUS),
        ("Schadstoffmobil Rheindorf - ", wt.HAZARDOUS),
    ],
)
def test_avea_district_suffixed_labels_resolve(raw_label, expected_type):
    source = app_abfallplus_de.Source(app_id="de.k4systems.avea")
    entry = source.transform({"date": datetime.date(2027, 1, 8), "category": raw_label})

    assert entry is not None
    assert entry.waste_type == expected_type
    assert entry.original_label == raw_label.strip()
    assert entry._bin_identity == raw_label.strip()


def test_unrelated_labels_with_keyword_later_are_not_rewritten():
    assert (
        app_abfallplus_de._clean_label("Anmeldefrist Grünschnittsammlung")
        == "Anmeldefrist Grünschnittsammlung"
    )
