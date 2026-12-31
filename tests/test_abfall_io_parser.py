import datetime
from types import SimpleNamespace

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.service.AbfallIO import AbfallIoParser
from waste_collection_schedule.transformers import ICSTransformer


def test_location_and_description_reach_the_collection() -> None:
    """The mobile collection's stop is only in these two fields (#8926)."""
    day = datetime.date.today() + datetime.timedelta(days=7)
    ics = "\r\n".join(
        [
            "<br><b>Warning</b>: Undefined variable",
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//test//EN",
            "BEGIN:VEVENT",
            "UID:1",
            f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
            "SUMMARY:Schadstoffmobil",
            "LOCATION:Aalen\\, Marktplatz",
            "DESCRIPTION:Schadstoffmobil\\, 9-11 Uhr",
            "END:VEVENT",
            "BEGIN:VEVENT",
            "UID:2",
            f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
            "SUMMARY:Restmüll",
            "END:VEVENT",
            "END:VCALENDAR",
            "",
        ]
    )

    records = AbfallIoParser()(SimpleNamespace(content=ics.encode()))
    transform = ICSTransformer(
        type_value_map={"Schadstoffmobil": wt.HAZARDOUS, "Restmüll": wt.GENERAL_WASTE}
    )
    mobile, bin_ = [transform(record) for record in records]

    assert mobile.date == day
    assert mobile.location == "Aalen, Marktplatz"
    assert mobile.description == "Schadstoffmobil, 9-11 Uhr"
    assert bin_.location is None
    assert bin_.description is None
