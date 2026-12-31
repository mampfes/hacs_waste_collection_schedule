"""Offline tests for AbfallIoParser LOCATION/DESCRIPTION preservation."""

import datetime
import os
import sys
from types import SimpleNamespace

from freezegun import freeze_time

sys.path.append(
    os.path.join(
        os.path.dirname(__file__), "../custom_components/waste_collection_schedule"
    )
)

from waste_collection_schedule.service.AbfallIO import AbfallIoParser  # isort:skip
from waste_collection_schedule.service.ICS import IcsEvent  # isort:skip
from waste_collection_schedule.source.abfall_io import Source  # isort:skip
from waste_collection_schedule.transformers import ICSTransformer  # isort:skip

DAY = datetime.date(2026, 7, 10)
LOCATION = "Aalen, Oesterleinstraße 19"
DESCRIPTION = "Schadstoffmobil, 10:00, Standort: Aalen, Oesterleinstraße 19"


def _feed(
    *,
    summary: str = "Schadstoffmobil",
    location: str | None = LOCATION,
    description: str | None = DESCRIPTION,
    prefix: str = "",
) -> bytes:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//wcs-test//EN",
        "BEGIN:VEVENT",
        "UID:abfall-io-location",
        f"DTSTART;VALUE=DATE:{DAY:%Y%m%d}",
        f"SUMMARY:{summary}",
    ]
    if location is not None:
        lines.append(f"LOCATION:{location}")
    if description is not None:
        lines.append(f"DESCRIPTION:{description}")
    lines.extend(["END:VEVENT", "END:VCALENDAR", ""])
    return (prefix + "\r\n".join(lines)).encode("utf-8")


def _response(body: bytes) -> SimpleNamespace:
    return SimpleNamespace(content=body, text=body.decode("utf-8", errors="replace"))


@freeze_time("2026-07-01")
def test_parser_returns_ics_event_with_location_and_description() -> None:
    events = AbfallIoParser()(_response(_feed()))

    assert len(events) == 1
    event = events[0]
    assert isinstance(event, IcsEvent)
    assert event.date == DAY
    assert event.title == "Schadstoffmobil"
    assert event.location == LOCATION
    assert event.description == DESCRIPTION


@freeze_time("2026-07-01")
def test_parser_keeps_metadata_after_html_warning_prefix() -> None:
    body = _feed(prefix="<b>Sonderabfall</b><br>\r\n")

    events = AbfallIoParser()(_response(body))

    assert events[0].location == LOCATION
    assert events[0].description == DESCRIPTION


@freeze_time("2026-07-01")
def test_parser_decodes_utf8_location() -> None:
    events = AbfallIoParser()(_response(_feed()))

    assert events[0].location == "Aalen, Oesterleinstraße 19"


@freeze_time("2026-07-01")
def test_parser_leaves_missing_metadata_as_none() -> None:
    events = AbfallIoParser()(_response(_feed(location=None, description=None)))

    assert events[0].location is None
    assert events[0].description is None


@freeze_time("2026-07-01")
def test_pipeline_copies_location_and_description_onto_collection() -> None:
    events = AbfallIoParser()(_response(_feed()))
    collection = Source.transform(events[0])

    assert collection is not None
    assert collection.location == LOCATION
    assert collection.description == DESCRIPTION


@freeze_time("2026-07-01")
def test_tuple_transformer_path_still_drops_metadata() -> None:
    collection = ICSTransformer()((DAY, "Schadstoffmobil"))

    assert collection is not None
    assert collection.location is None
    assert collection.description is None
