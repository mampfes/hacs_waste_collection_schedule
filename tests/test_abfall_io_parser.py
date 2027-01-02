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
ESCAPED_LOCATION = r"Aalen\, Knöcklingstraße 22"
PLAIN_LOCATION = "Aalen, Knöcklingstraße 22"
ESCAPED_DESCRIPTION = r"Schadstoffmobil\, 9-11 Uhr"
PLAIN_DESCRIPTION = "Schadstoffmobil, 9-11 Uhr"
SCHADSTOFF_TIME = "09:00-11:00"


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


def _vevent(
    *,
    uid: str,
    summary: str,
    location: str | None = None,
    description: str | None = None,
) -> list[str]:
    lines = [
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTART;VALUE=DATE:{DAY:%Y%m%d}",
        f"SUMMARY:{summary}",
    ]
    if location is not None:
        lines.append(f"LOCATION:{location}")
    if description is not None:
        lines.append(f"DESCRIPTION:{description}")
    lines.append("END:VEVENT")
    return lines


def _calendar(*events: list[str]) -> bytes:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//wcs-test//EN",
    ]
    for event in events:
        lines.extend(event)
    lines.extend(["END:VCALENDAR", ""])
    return "\r\n".join(lines).encode("utf-8")


def _parsed_by_title(body: bytes) -> dict[str, IcsEvent]:
    events = AbfallIoParser()(_response(body))
    return {event.title: event for event in events}


def _collection(event: IcsEvent):
    collection = Source.transform(event)
    assert collection is not None
    return collection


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


@freeze_time("2026-07-01")
def test_same_day_location_only_unescapes_comma_and_leaves_siblings_empty() -> None:
    """Restmüll without metadata next to Schadstoffmobil that only has LOCATION."""
    body = _calendar(
        _vevent(uid="rest", summary="Restmüll"),
        _vevent(
            uid="schadstoff",
            summary="Schadstoffmobil",
            location=ESCAPED_LOCATION,
        ),
    )
    parsed = _parsed_by_title(body)
    schadstoff = parsed["Schadstoffmobil"]
    restmuell = parsed["Restmüll"]
    schadstoff_collection = _collection(schadstoff)
    restmuell_collection = _collection(restmuell)

    assert set(parsed) == {"Restmüll", "Schadstoffmobil"}
    assert schadstoff.date == DAY
    assert restmuell.date == DAY
    assert schadstoff.location == PLAIN_LOCATION
    assert schadstoff.description is None
    assert restmuell.location is None
    assert restmuell.description is None
    assert schadstoff_collection.location == PLAIN_LOCATION
    assert schadstoff_collection.description is None
    assert restmuell_collection.location is None
    assert restmuell_collection.description is None


@freeze_time("2026-07-01")
def test_same_day_location_and_description_unescape_commas() -> None:
    """Schadstoffmobil keeps LOCATION and DESCRIPTION; Restmüll stays empty."""
    body = _calendar(
        _vevent(uid="rest", summary="Restmüll"),
        _vevent(
            uid="schadstoff",
            summary="Schadstoffmobil",
            location=ESCAPED_LOCATION,
            description=ESCAPED_DESCRIPTION,
        ),
    )
    parsed = _parsed_by_title(body)
    schadstoff = parsed["Schadstoffmobil"]
    restmuell = parsed["Restmüll"]
    schadstoff_collection = _collection(schadstoff)
    restmuell_collection = _collection(restmuell)

    assert set(parsed) == {"Restmüll", "Schadstoffmobil"}
    assert schadstoff.date == DAY
    assert restmuell.date == DAY
    assert schadstoff.location == PLAIN_LOCATION
    assert schadstoff.description == PLAIN_DESCRIPTION
    assert restmuell.location is None
    assert restmuell.description is None
    assert schadstoff_collection.location == PLAIN_LOCATION
    assert schadstoff_collection.description == PLAIN_DESCRIPTION
    assert restmuell_collection.location is None
    assert restmuell_collection.description is None


@freeze_time("2026-07-01")
def test_same_day_three_events_keep_schadstoff_metadata_isolated() -> None:
    """Restmüll and Gelber Sack share the day; only Schadstoffmobil has metadata."""
    body = _calendar(
        _vevent(uid="rest", summary="Restmüll"),
        _vevent(uid="gelb", summary="Gelber Sack"),
        _vevent(
            uid="schadstoff",
            summary="Schadstoffmobil",
            location=ESCAPED_LOCATION,
            description=SCHADSTOFF_TIME,
        ),
    )
    parsed = _parsed_by_title(body)
    schadstoff = parsed["Schadstoffmobil"]
    restmuell = parsed["Restmüll"]
    gelber_sack = parsed["Gelber Sack"]
    schadstoff_collection = _collection(schadstoff)
    restmuell_collection = _collection(restmuell)
    gelber_sack_collection = _collection(gelber_sack)

    assert set(parsed) == {"Restmüll", "Gelber Sack", "Schadstoffmobil"}
    assert schadstoff.date == DAY
    assert restmuell.date == DAY
    assert gelber_sack.date == DAY
    assert schadstoff.location == PLAIN_LOCATION
    assert schadstoff.description == SCHADSTOFF_TIME
    assert restmuell.location is None
    assert restmuell.description is None
    assert gelber_sack.location is None
    assert gelber_sack.description is None
    assert schadstoff_collection.location == PLAIN_LOCATION
    assert schadstoff_collection.description == SCHADSTOFF_TIME
    assert restmuell_collection.location is None
    assert restmuell_collection.description is None
    assert gelber_sack_collection.location is None
    assert gelber_sack_collection.description is None
