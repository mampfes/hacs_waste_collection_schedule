import os
import sqlite3
import sys
from collections.abc import Iterable
from datetime import date, timedelta
from functools import cache
from importlib import import_module
from inspect import Parameter, signature
from types import GeneratorType, ModuleType
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import yaml

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))  # isort:skip
from update_docu_links import (  # isort:skip
    BLACK_LIST,
    COUNTRYCODES,
    LANGUAGES,
)

SOURCES_NO_COUNTRY = [g.split("/")[-1].removesuffix(".md") for g in BLACK_LIST]
SOURCES_TO_EXCLUDE = ["__init__.py", "example.py"]
SOURCES_EXCLUDE_TEST_CASE_CHECK = ["multiple"]


def test_taiwan_trucks_skip_only_the_first_three_days_of_chinese_new_year():
    from waste_collection_schedule.service.TaiwanGarbageTruck import _new_year

    # February 9 and 10 are substitute holidays for the weekend in 2027.
    assert _new_year([2027]) == {date(2027, 2, day) for day in (6, 7, 8)}


def test_awlneuss_maps_colour_objects_across_the_new_year():
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule import waste_types as wt
    from waste_collection_schedule.source.awlneuss_de import Source

    case = "Neuss, Niederstrasse 42"
    with cassette.replaying(fixture_path("awlneuss_de", case)):
        entries = Source(**Source.TEST_CASES[case]).fetch()

    assert [(e.date, e.waste_type, e.description) for e in entries[:5]] == [
        (date(2026, 12, 29), wt.GENERAL_WASTE, "grau"),
        (date(2026, 12, 29), wt.GENERAL_WASTE, "pink"),
        (date(2026, 12, 30), wt.RECYCLABLES, "gelb"),
        (date(2027, 1, 5), wt.GENERAL_WASTE, "grau"),
        (date(2027, 1, 5), wt.GENERAL_WASTE, "pink"),
    ]


def test_bohdanec_replays_current_and_next_year_calendars():
    import cassette
    from fixtures_support import fixture_path
    from freezegun import freeze_time
    from waste_collection_schedule.source.laznebohdanec_cz import Source

    case = "Lázně Bohdaneč"
    with (
        cassette.replaying(fixture_path("laznebohdanec_cz", case)),
        freeze_time("2026-12-25"),
    ):
        entries = Source(**Source.TEST_CASES[case]).fetch()

    assert len(entries) == 131
    assert {entry.date.year for entry in entries} == {2026, 2027}


def test_avfallsapp_temab_config_flow_searches_addresses_after_device_registration() -> (
    None
):
    from waste_collection_schedule.exceptions import (
        SourceArgumentNotFoundWithSuggestions,
        SourceArgumentRequiredWithSuggestions,
    )
    from waste_collection_schedule.source.avfallsapp_se import Source

    register_response = MagicMock(ok=True, text="")
    source = Source("temab", street_address="Palmgatan")
    with (
        patch(
            "waste_collection_schedule.source.avfallsapp_se.requests.post",
            return_value=register_response,
        ) as post,
        pytest.raises(SourceArgumentRequiredWithSuggestions) as device_error,
    ):
        source.fetch_for_config_flow()

    device_id = next(iter(device_error.value.suggestions))
    assert device_error.value.argument == "api_key"
    assert post.call_count == 1

    search_response = MagicMock()
    search_response.json.return_value = {
        "Stockholm": [
            {
                "address": "Palmgatan 16",
                "zip_city": "Tierp",
                "plant_number": "123",
            }
        ]
    }
    source = Source(
        "temab",
        api_key=device_id,
        street_address="Palmgatan",
    )
    with (
        patch(
            "waste_collection_schedule.source.avfallsapp_se.requests.get",
            return_value=search_response,
        ) as get,
        pytest.raises(SourceArgumentNotFoundWithSuggestions) as address_error,
    ):
        source.fetch_for_config_flow()

    assert address_error.value.argument == "street_address"
    assert list(address_error.value.suggestions) == ["Palmgatan 16"]
    assert get.call_args.kwargs["params"] == {"address": "Palmgatan"}
    assert get.call_args.kwargs["headers"]["X-App-Identifier"] == device_id


def test_avfallsapp_temab_rejects_too_short_address_search_without_request() -> None:
    from waste_collection_schedule.exceptions import SourceArgumentException
    from waste_collection_schedule.source.avfallsapp_se import Source

    source = Source(
        "temab",
        api_key="device-id",
        street_address="Pa",
    )
    with (
        patch("waste_collection_schedule.source.avfallsapp_se.requests.get") as get,
        pytest.raises(SourceArgumentException, match="at least 3 characters"),
    ):
        source._register_address()

    get.assert_not_called()


def test_avfallsapp_temab_config_flow_registers_selected_address() -> None:
    from waste_collection_schedule.source.avfallsapp_se import Source

    address_response = MagicMock()
    address_response.json.return_value = {
        "Stockholm": [
            {
                "address": "Palmgatan 16",
                "zip_city": "Tierp",
                "plant_number": "123",
            }
        ]
    }
    empty_list_response = MagicMock()
    empty_list_response.json.return_value = []
    fetch_response = MagicMock()
    fetch_response.json.return_value = [{"bins": []}]
    set_status_response = MagicMock(ok=True, text="")
    source = Source(
        "temab",
        api_key="device-id",
        street_address="Palmgatan 16",
    )

    with (
        patch(
            "waste_collection_schedule.source.avfallsapp_se.requests.get",
            side_effect=[
                address_response,
                empty_list_response,
                empty_list_response,
                fetch_response,
            ],
        ),
        patch(
            "waste_collection_schedule.source.avfallsapp_se.requests.post",
            return_value=set_status_response,
        ) as post,
    ):
        assert source.fetch_for_config_flow() == []
        assert source.fetch() == []

    assert post.call_count == 1
    assert post.call_args.kwargs["json"] == {
        "plant_id": "123",
        "address_enabled": True,
        "notification_enabled": False,
    }


def test_anne_arundel_normalizes_direction_suffix_and_zip():
    from waste_collection_schedule.source.anne_arundel_county_md_us import (
        _parcel_filter,
    )

    first = _parcel_filter("12A N. Example Road, 01234")
    second = _parcel_filter("12a Example Rd North, Example City, MD 01234-5678")
    for where in (first, second):
        assert "ASST_HOUSE_NO=12" in where
        assert "ASST_HOUSE_NO_SUF='A'" in where
        assert "ASST_STREET_DIR='N' AND ASST_STREET_NAME='EXAMPLE'" in where
        assert "ASST_STREET_TYPE='RD'" in where
        assert "ASST_ZIP_CODE='01234'" in where


@pytest.mark.parametrize(
    ("street", "name", "street_type", "direction"),
    [
        ("Wilson Boulevard", "WILSON", "BLV", ""),
        ("Wilson Blvd", "WILSON", "BLV", ""),
        ("Wilson Blv", "WILSON", "BLVD", ""),
        ("Scorton Harbour", "SCORTON HARBOUR", None, ""),
        ("Sudlersville South", "SUDLERSVILLE SOUTH", " ", ""),
        ("S Sudlersville", "SUDLERSVILLE", None, "S"),
        ("Sudlersville South", "SUDLERSVILLE", "", "S"),
        ("SE Greenway", "GREENWAY", " ", "SE"),
        ("Greenway NW", "GREENWAY", None, "NW"),
        ("Coachway", "COACHWAY", "", ""),
        ("W B & A Road", "W B & A", "RD", ""),
        ("Ritchie Highway", "RITCHIE", "HWY", ""),
        ("N. Example Road", "EXAMPLE", "RD", "N"),
        ("O'Connor Road", "O'CONNOR", "RD", ""),
    ],
)
def test_anne_arundel_matches_county_street_fields(
    street, name, street_type, direction
):
    from contextlib import closing

    from waste_collection_schedule.source.anne_arundel_county_md_us import (
        _parcel_filter,
    )

    with closing(sqlite3.connect(":memory:")) as parcels:
        parcels.execute(
            """CREATE TABLE parcels (
                id INTEGER, ASST_HOUSE_NO INTEGER, ASST_HOUSE_NO_SUF TEXT,
                ASST_ZIP_CODE TEXT, ASST_STREET_DIR TEXT,
                ASST_STREET_NAME TEXT, ASST_STREET_TYPE TEXT
            )"""
        )
        parcels.executemany(
            "INSERT INTO parcels VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (1, 12, "A", "01234", direction, name, street_type),
                (2, 13, "A", "01234", direction, name, street_type),
                (3, 12, "B", "01234", direction, name, street_type),
                (4, 12, "A", "01235", direction, name, street_type),
                (5, 12, "A", "01234", "SW", name, street_type),
                (6, 12, "A", "01234", direction, name, "CT"),
            ],
        )

        where = _parcel_filter(f"12A {street}, 01234")
        matches = parcels.execute(f"SELECT id FROM parcels WHERE {where}").fetchall()  # nosec B608
    assert matches == [(1,)]


def test_anne_arundel_preserves_direction_words_in_street_names():
    from waste_collection_schedule.source.anne_arundel_county_md_us import (
        _parcel_filter,
    )

    where = _parcel_filter("12 North Example Road, 01234")
    assert "ASST_STREET_DIR IS NULL" in where
    assert "ASST_STREET_NAME='NORTH EXAMPLE'" in where


@pytest.mark.parametrize("zipcode", ["012345", "01234-567", "01234-56789"])
def test_anne_arundel_rejects_malformed_zip(zipcode):
    from waste_collection_schedule.exceptions import SourceArgumentException
    from waste_collection_schedule.source.anne_arundel_county_md_us import (
        _parcel_filter,
    )

    with pytest.raises(SourceArgumentException, match="ZIP code"):
        _parcel_filter(f"12 Example Road, {zipcode}")


def test_anne_arundel_prefers_serviced_parcels(caplog):
    import logging

    from waste_collection_schedule.source import anne_arundel_county_md_us as county

    record = {
        "parcels": [
            {"COLLECTION_DAY": " not serviced ", "SERVICE_AREA": None},
            {"COLLECTION_DAY": "Monday", "SERVICE_AREA": "2"},
        ],
        "holidays": [],
    }
    with (
        patch.object(county, "_holiday_adjustments", return_value=({}, set())),
        caplog.at_level(logging.INFO, logger=county.__name__),
    ):
        records = county._collection_records(record, None)
    assert {row["location"] for row in records} == {"Service Area 2"}
    assert all(row["date"].weekday() == 0 for row in records)
    assert any(
        log.levelno == logging.INFO and "provisional" in log.getMessage()
        for log in caplog.records
    )


@pytest.mark.parametrize(
    ("day", "area", "message"),
    [
        ("NOT SERVICED", "", "does not collect"),
        ("Tuesday", "2", "different collection details"),
        ("Monday", "3", "different collection details"),
        (None, "2", "different collection details"),
    ],
)
def test_anne_arundel_rejects_unserved_or_conflicting_parcels(day, area, message):
    from waste_collection_schedule.exceptions import SourceArgumentException
    from waste_collection_schedule.source.anne_arundel_county_md_us import (
        _collection_records,
    )

    parcels = [{"COLLECTION_DAY": "NOT SERVICED", "SERVICE_AREA": ""}]
    if day != "NOT SERVICED":
        parcels.append({"COLLECTION_DAY": "Monday", "SERVICE_AREA": "2"})
    parcels.append({"COLLECTION_DAY": day, "SERVICE_AREA": area})
    with pytest.raises(SourceArgumentException, match=message):
        _collection_records({"parcels": parcels}, None)


def test_anne_arundel_rolls_published_holiday_move_into_new_year():
    from bs4 import BeautifulSoup
    from waste_collection_schedule.source.anne_arundel_county_md_us import (
        _collection_dates,
        _holiday_adjustments,
    )

    tables = BeautifulSoup(
        """
        <h2>2026 collection schedule</h2>
        <table>
            <tr><th>Holidays</th><th>Curbside Collection</th></tr>
            <tr><td>Example Holiday DEC 31</td><td>Thursday collections occur Friday</td></tr>
        </table>
        <h2>2027 collection schedule</h2>
        <table>
            <tr><th>Holidays</th><th>Curbside Collection</th></tr>
            <tr><td>Example Holiday JAN 1</td><td>Normal collections will occur</td></tr>
        </table>
        """,
        "html.parser",
    ).select("table")
    shifts, years = _holiday_adjustments(tables)
    assert shifts == {date(2026, 12, 31): date(2027, 1, 1)}
    assert years == {2026, 2027}
    dates = _collection_dates(3, date(2027, 1, 1), shifts)
    assert dates[0] == date(2027, 1, 1)
    assert dates[-1] == date(2027, 3, 25)


def test_anne_arundel_clips_the_window_after_moves():
    from waste_collection_schedule.source.anne_arundel_county_md_us import (
        _collection_dates,
    )

    dates = _collection_dates(
        4,
        date(2026, 10, 9),
        {
            date(2026, 10, 2): date(2026, 10, 9),
            date(2026, 12, 25): date(2027, 1, 1),
            date(2027, 1, 1): date(2026, 12, 31),
        },
    )
    assert len(dates) == 12
    assert dates[0] == date(2026, 10, 9)
    assert dates[-1] == date(2026, 12, 31)
    assert date(2026, 12, 25) not in dates


_CHARLOTTE_HOLIDAYS = """
<h1>2026 Holiday Collection Schedule</h1>
<div class="tile-menu-item"><h3>Labor Day</h3><ul>
<li>The city will be closed Monday, Sept. 7, and there will be no collection</li>
<li>Crews will begin collecting Monday and Tuesday routes starting Tuesday, Sept. 8,
and continue through the week until all routes are complete</li>
<li>Collection will occur from Tuesday through Friday, and there is no Saturday collection</li>
<li>No yard waste will be collected this week</li></ul></div>
<div class="tile-menu-item"><h3>Thanksgiving</h3><ul>
<li>The city will be closed Thursday, Nov. 26, and there will be no collection</li>
<li>Service will operate on a one-day delay for Thursday and Friday routes with
Friday collections occurring on Saturday, Nov. 28</li></ul></div>
"""


def _charlotte_tags(html, selector):
    from bs4 import BeautifulSoup

    return BeautifulSoup(html, "html.parser").select(selector)


def test_charlotte_reads_published_holiday_rules():
    from waste_collection_schedule.source.charlotte_nc_us import _holiday_rules

    rules = _holiday_rules(_charlotte_tags(_CHARLOTTE_HOLIDAYS, "h1, .tile-menu-item"))
    assert rules.year == 2026
    assert rules.shifts == {
        date(2026, 9, 7): date(2026, 9, 8),
        date(2026, 11, 26): date(2026, 11, 27),
        date(2026, 11, 27): date(2026, 11, 28),
    }
    assert rules.no_yard_waste == {date(2026, 9, 7)}


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("No yard waste will be collected this week", "Yard waste is on Sunday"),
        ("closed Monday, Sept. 7", "closed Monday, Sept. 8"),
        ("one-day delay", "two-day delay"),
        ("2026 Holiday", "Holiday"),
        ("tile-menu-item", "other"),
    ],
)
def test_charlotte_rejects_holiday_rules_it_cannot_read(old, new):
    from waste_collection_schedule.response_shape import ResponseShapeError
    from waste_collection_schedule.source.charlotte_nc_us import _holiday_rules

    html = _CHARLOTTE_HOLIDAYS.replace(old, new)
    with pytest.raises(ResponseShapeError):
        _holiday_rules(_charlotte_tags(html, "h1, .tile-menu-item"))


def test_charlotte_applies_color_weeks_and_holidays():
    from freezegun import freeze_time
    from waste_collection_schedule.source.charlotte_nc_us import _collection_records

    months = _charlotte_tags(
        """<div class="month"><h3>September 2026</h3>
        <div class="week green">Sept. 1-5 : Green Week</div>
        <div class="week orange">Sept. 6-12* : Orange Week</div>
        <div class="week green">Sept. 13-19: Green Week</div></div>""",
        ".month",
    )
    record = {
        "routes": [
            {"WORK_ZONE": "GARBAGE", "WORK_DAY": "MON"},
            {"WORK_ZONE": "YARD WASTE", "WORK_DAY": "MON"},
            {
                "WORK_ZONE": "RECYCLING",
                "WORK_DAY": "MON",
                "ROUTE_NOTE": "MON Collection for Recycling on ORANGE week",
            },
        ],
        "recycling": months,
        "holidays": _charlotte_tags(_CHARLOTTE_HOLIDAYS, "h1, .tile-menu-item"),
    }
    # The delayed pickup is still ahead on the day after the holiday.
    with freeze_time("2026-09-08"):
        pickups = _collection_records(record, None)
    dates = {
        zone: [p["date"] for p in pickups if p["zone"] == zone]
        for zone in ("GARBAGE", "YARD WASTE", "RECYCLING")
    }
    assert dates["GARBAGE"][:2] == [date(2026, 9, 8), date(2026, 9, 14)]
    assert dates["YARD WASTE"][0] == date(2026, 9, 14)
    # Nothing is projected past the last week the city lists.
    assert dates["RECYCLING"] == [date(2026, 9, 8)]


def test_avfallsapp_tyreso_config_flow_and_waste_type_icons() -> None:
    from waste_collection_schedule import Icons
    from waste_collection_schedule.exceptions import (
        SourceArgumentNotFound,
        SourceArgumentRequiredWithSuggestions,
    )
    from waste_collection_schedule.source.avfallsapp_se import SERVICE_PROVIDERS, Source

    expected_token = SERVICE_PROVIDERS["tyreso"]["app_token"]

    register_response = MagicMock(ok=True, text="")
    source = Source("tyreso", street_address="Bollmoravägen")
    with (
        patch(
            "waste_collection_schedule.source.avfallsapp_se.requests.post",
            return_value=register_response,
        ) as post,
        pytest.raises(SourceArgumentRequiredWithSuggestions) as device_error,
    ):
        source.fetch_for_config_flow()

    device_id = next(iter(device_error.value.suggestions))
    assert post.call_args.args[0] == "https://tyreso.avfallsapp.se/api/nova/v1/register"
    assert (
        post.call_args.kwargs["headers"]["Authorization"] == f"Bearer {expected_token}"
    )
    assert post.call_args.kwargs["headers"]["X-App-Version"] == "1.0.4"

    # Empty list response (no matching address) raises SourceArgumentNotFound
    empty_search = MagicMock()
    empty_search.json.return_value = []
    source_no_match = Source("tyreso", api_key=device_id, street_address="NoSuchStreet")
    with (
        patch(
            "waste_collection_schedule.source.avfallsapp_se.requests.get",
            return_value=empty_search,
        ),
        pytest.raises(SourceArgumentNotFound) as no_match_error,
    ):
        source_no_match.fetch_for_config_flow()
    assert no_match_error.value.argument == "street_address"

    # Fetch parses Tyresö bin types with canonical icons
    list_response = MagicMock()
    list_response.json.return_value = [
        {
            "address": "Bollmoravägen 10 -12",
            "city": "Tyresö",
            "bins": [
                {"type": "Matavfall", "pickup_date": "2026-12-21"},
                {"type": "Restavfall", "pickup_date": "2026-12-17"},
                {"type": "Mat/Rest", "pickup_date": "2026-12-22"},
                {"type": "Plast/Papper", "pickup_date": "2026-12-23"},
                {"type": "Glas OF/FG", "pickup_date": "2026-12-24"},
            ],
        }
    ]
    source_fetch = Source("tyreso", api_key=device_id)
    with patch(
        "waste_collection_schedule.source.avfallsapp_se.requests.get",
        return_value=list_response,
    ) as get:
        collections = source_fetch.fetch()

    assert (
        get.call_args.args[0]
        == "https://tyreso.avfallsapp.se/api/nova/v1/next-pickup/list"
    )
    assert (
        get.call_args.kwargs["headers"]["Authorization"] == f"Bearer {expected_token}"
    )
    assert get.call_args.kwargs["headers"]["X-App-Identifier"] == device_id
    assert [(c.type, c.date, c.icon) for c in collections] == [
        ("Matavfall", date(2026, 12, 21), Icons.BIO_KITCHEN),
        ("Restavfall", date(2026, 12, 17), Icons.GENERAL_WASTE),
        ("Mat/Rest", date(2026, 12, 22), Icons.GENERAL_WASTE),
        ("Plast/Papper", date(2026, 12, 23), Icons.RECYCLING),
        ("Glas OF/FG", date(2026, 12, 24), Icons.GLASS),
    ]


@pytest.mark.parametrize(
    ("entered", "stored"),
    [
        ("Example Square", "EXAMPLE SQ"),
        ("Example Ridge", "EXAMPLE RDG"),
        ("Example Ridge", "EXAMPLE RIDGE"),
        ("Example Ridge SE", "EXAMPLE RIDGE SE"),
        ("Example Alley", "EXAMPLE ALY"),
        ("Example Square NW", "EXAMPLE SQ NW"),
        ("University Boulevard", "UNIVERSITY BLV"),
        ("University Blvd.", "UNIVERSITY BLV"),
        ("University Blv", "UNIVERSITY BLVD"),
        ("University Blvd W", "UNIVERSITY BLVD W"),
        ("University Boulevard", "UNIVERSITY BLVD"),
        ("Coachway", "COACHWAY"),
        ("Scorton Harbour", "SCORTON HARBOUR"),
        ("Sudlersville South", "SUDLERSVILLE SOUTH"),
        ("Highway", "HIGHWAY"),
        ("W B & A Road", "W B & A RD"),
        ("Ritchie Highway", "RITCHIE HWY"),
        ("Ritchie Hwy", "RITCHIE HWY"),
    ],
)
def test_howard_county_street_names(entered, stored):
    from waste_collection_schedule.source.howard_county_md_us import (
        _lookup_payload,
        _pick_address,
    )

    address = f"12 {entered}, 01234"
    street = f"12 {stored}"
    # The county filters by prefix before we can compare exact matches.
    assert street.startswith(_lookup_payload({}, address=address)["prefix"])
    response = MagicMock()
    response.json.return_value = {"d": [f"{street}-EXAMPLE CITY-01234-100-0-0-0-0"]}
    assert _pick_address(response, {}, address=address).street == street


def test_howard_county_address_lookup_requires_an_exact_unambiguous_match():
    from waste_collection_schedule.exceptions import (
        SourceArgAmbiguousWithSuggestions,
        SourceArgumentException,
        SourceArgumentNotFound,
        SourceArgumentNotFoundWithSuggestions,
    )
    from waste_collection_schedule.source.howard_county_md_us import (
        _lookup_payload,
        _pick_address,
    )

    response = MagicMock()
    response.json.return_value = {
        "d": [
            "12 EXAMPLE RD-EXAMPLE CITY-01234-100-0-0-0-0",
            "12 EXAMPLE RD-OTHER CITY-05678-101-0-0-0-0",
            "123 EXAMPLE RD-EXAMPLE CITY-01234-102-0-0-0-0",
        ]
    }
    address = "12 Example Road, Example City, MD 01234-5678"
    assert _lookup_payload({}, address=address) == {"prefix": "12 EXAMPLE RD"}
    assert _pick_address(response, {}, address=address).key == "100"
    with pytest.raises(SourceArgumentException, match="ZIP code"):
        _lookup_payload({}, address="12 Example Road, 012345")
    for invalid in (
        "1 Example Road",
        "12 Example Road, 99999",
        "12 Example Road, Wrong City",
    ):
        with pytest.raises(SourceArgumentNotFoundWithSuggestions):
            _pick_address(response, {}, address=invalid)
    with pytest.raises(SourceArgAmbiguousWithSuggestions) as error:
        _pick_address(response, {}, address="12 Example Road")
    assert list(error.value.suggestions) == [
        "12 EXAMPLE RD, EXAMPLE CITY, 01234",
        "12 EXAMPLE RD, OTHER CITY, 05678",
    ]
    response.json.return_value = {"d": []}
    with pytest.raises(SourceArgumentNotFound):
        _pick_address(response, {}, address=address)


def test_howard_county_duplicate_labels_offer_distinct_validated_choices():
    from waste_collection_schedule.exceptions import (
        SourceArgAmbiguousWithSuggestions,
        SourceArgumentNotFoundWithSuggestions,
    )
    from waste_collection_schedule.source.howard_county_md_us import (
        _lookup_payload,
        _pick_address,
    )

    response = MagicMock()
    response.json.return_value = {
        "d": [
            "12 EXAMPLE RD-CITY-01234-100-0-0-0-0",
            "12 EXAMPLE RD-CITY-01234-101-0-0-0-0",
            "12 EXAMPLE RD-OTHER-05678-102-0-0-0-0",
        ]
    }
    with pytest.raises(SourceArgAmbiguousWithSuggestions) as error:
        _pick_address(response, {}, address="12 Example Rd, 01234")
    choices = list(error.value.suggestions)
    assert len(choices) == 2
    response.json.return_value["d"].reverse()
    for choice, key in zip(choices, ("100", "101"), strict=True):
        assert _lookup_payload({}, address=choice) == {"prefix": "12 EXAMPLE RD"}
        assert _pick_address(response, {}, address=choice).key == key

    with pytest.raises(SourceArgumentNotFoundWithSuggestions):
        _pick_address(response, {}, address=choices[0].replace("100", "102"))


def test_howard_county_uses_separate_trash_and_recycling_days():
    import cassette
    from fixtures_support import fixture_path
    from freezegun import freeze_time
    from waste_collection_schedule.source.howard_county_md_us import Source

    case = "Cherry Brae sales model"
    with (
        cassette.replaying(fixture_path("howard_county_md_us", case)),
        freeze_time("2026-12-15"),
    ):
        entries = Source(**Source.TEST_CASES[case]).fetch()

    assert len(entries) == 24
    assert sorted((entry.date, entry.waste_type.id) for entry in entries)[:2] == [
        (date(2026, 12, 15), "general_waste"),
        (date(2026, 12, 17), "recyclables"),
    ]


def test_howard_county_applies_holiday_shifts_to_each_original_pickup():
    import cassette
    from fixtures_support import fixture_path
    from freezegun import freeze_time
    from waste_collection_schedule.source.howard_county_md_us import Source

    case = "Historic Ellicott City bookstore"
    with (
        cassette.replaying(fixture_path("howard_county_md_us", case)),
        freeze_time("2026-11-25"),
    ):
        entries = Source(**Source.TEST_CASES[case]).fetch()

    trash = {entry.date for entry in entries if entry.waste_type.id == "general_waste"}
    recycling = {
        entry.date for entry in entries if entry.waste_type.id == "recyclables"
    }
    assert date(2026, 11, 26) not in trash
    assert {date(2026, 11, 27), date(2026, 11, 28)} <= trash
    assert {date(2026, 11, 27), date(2026, 12, 25), date(2027, 1, 1)}.isdisjoint(
        recycling
    )
    assert {date(2026, 11, 28), date(2026, 12, 26), date(2027, 1, 2)} <= recycling


def test_howard_county_keeps_sunday_holiday_shift_across_week_boundary():
    from bs4 import BeautifulSoup
    from freezegun import freeze_time
    from waste_collection_schedule.source.howard_county_md_us import _holiday_shifts

    tables = BeautifulSoup(
        """
        <table>
            <tr><th>Holiday</th><th>Curbside Collections</th></tr>
            <tr><td>July 4, 2027</td><td>Monday collections slide to Tuesday</td></tr>
        </table>
        """,
        "html.parser",
    ).select("table")
    for today in ("2027-07-04", "2027-07-05", "2027-07-06"):
        with freeze_time(today):
            assert _holiday_shifts(tables) == {date(2027, 7, 5): date(2027, 7, 6)}


def test_howard_county_ignores_obsolete_rules_but_keeps_current_slides():
    from bs4 import BeautifulSoup
    from freezegun import freeze_time
    from waste_collection_schedule.response_shape import ResponseShapeError
    from waste_collection_schedule.source.howard_county_md_us import _holiday_shifts

    tables = BeautifulSoup(
        """
        <table>
            <tr><th>Holiday</th><th>Curbside Collections</th></tr>
            <tr><td>May 25, 2026</td><td>No collections</td></tr>
            <tr><td>September 7, 2026</td><td>Friday collections slide to Saturday</td></tr>
        </table>
        """,
        "html.parser",
    ).select("table")
    for today in ("2026-09-12", "2026-09-14"):
        with freeze_time(today):
            assert _holiday_shifts(tables) == {date(2026, 9, 11): date(2026, 9, 12)}
    with freeze_time("2026-09-15"):
        assert _holiday_shifts(tables) == {}
    with (
        freeze_time("2026-05-25"),
        pytest.raises(ResponseShapeError, match="holiday rule"),
    ):
        _holiday_shifts(tables)


def test_howard_county_reports_addresses_without_curbside_service():
    import cassette
    from fixtures_support import error_fixture_path
    from waste_collection_schedule.exceptions import SourceArgumentException
    from waste_collection_schedule.source.howard_county_md_us import Source

    case = "County office without curbside service"
    with (
        cassette.replaying(error_fixture_path("howard_county_md_us", case)),
        pytest.raises(
            SourceArgumentException, match="no curbside trash or recycling"
        ) as error,
    ):
        Source(**Source.ERROR_TEST_CASES[case]).fetch()
    assert error.value.argument == "address"


@pytest.mark.parametrize("case", ["Unknown address", "Uncovered apartment address"])
def test_stockholm_address_errors_blame_the_entered_address(case):
    import cassette
    from fixtures_support import error_fixture_path
    from waste_collection_schedule.exceptions import SourceArgumentNotFound
    from waste_collection_schedule.source.stockholmvattenochavfall_se import Source

    args = Source.ERROR_TEST_CASES[case]
    with (
        cassette.replaying(error_fixture_path("stockholmvattenochavfall_se", case)),
        pytest.raises(SourceArgumentNotFound) as error,
    ):
        Source(street="Drottninggatan", **args).fetch()
    assert type(error.value) is SourceArgumentNotFound
    assert error.value.argument == "address"
    assert args["address"] in str(error.value)
    if case == "Uncovered apartment address":
        assert "villa och radhus" in str(error.value)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Storsvängen 1, Hägersten, 12941", "Storsvängen 1, Hägersten, 129 41"),
        ("Storsvängen 1, Hägersten, 129 41", "Storsvängen 1, Hägersten, 129 41"),
        ("Storsvängen 1, Hägersten", "Storsvängen 1, Hägersten"),
        ("Daltorpsvägen 28, Vällingby, 16244", "Daltorpsvägen 28, Vällingby, 162 44"),
        ("Hjortronvägen 3, Bromma", "Hjortronvägen 3, Bromma"),
        ("Gamla Tyresövägen 305, Enskededalen", "Gamla Tyresövägen 305, Enskededalen"),
        ("Storsvängen 1, Hägersten,12941", "Storsvängen 1, Hägersten,129 41"),
        ("", ""),
        (None, ""),
    ],
)
def test_stockholm_unspaced_postcode_is_normalised(value, expected):
    from waste_collection_schedule.source.stockholmvattenochavfall_se import (
        _space_swedish_postcode,
    )

    assert _space_swedish_postcode(value) == expected


@pytest.mark.parametrize("area_name", [None, ""])
def test_threer_empty_area_offers_the_top_level(area_name):
    from waste_collection_schedule.exceptions import (
        SourceArgumentRequiredWithSuggestions,
    )
    from waste_collection_schedule.service import ThreeR
    from waste_collection_schedule.source.delight_system_com import Source

    args = {"language_code": "en", "municipality": "Shinjuku City"}
    if area_name is not None:
        args["area_name"] = area_name
    with (
        patch.object(ThreeR, "_resolve_municipality", return_value="shinjukuku"),
        patch.object(
            ThreeR,
            "_fetch_area_list",
            return_value=[{"area_name": "Aizumi-cho", "area_id": "42"}],
        ),
        pytest.raises(SourceArgumentRequiredWithSuggestions) as error,
    ):
        Source(**args).fetch()
    assert error.value.argument == "area_name"
    assert list(error.value.suggestions) == ["Aizumi-cho"]


@pytest.mark.parametrize("failure", ["timeout", "http", "json"])
def test_threer_registration_failure_is_not_an_address_error(failure):
    from curl_cffi.requests.exceptions import HTTPError, Timeout
    from waste_collection_schedule.service import ThreeR
    from waste_collection_schedule.source.delight_system_com import Source

    error = {
        "timeout": Timeout("upstream timed out"),
        "http": HTTPError("503 Service Unavailable"),
        "json": ValueError("invalid JSON response"),
    }[failure]
    with (
        patch.object(ThreeR, "_resolve_municipality", return_value="shinjukuku"),
        patch.object(ThreeR, "_resolve_area_id", return_value="42"),
        patch.object(ThreeR, "_api_get", side_effect=error),
        pytest.raises(type(error)) as raised,
    ):
        Source(
            language_code="en", municipality="Shinjuku City", area_name="Aizumi-cho"
        ).fetch()
    assert raised.value is error


def test_threer_registration_area_rejection_still_names_the_argument():
    from waste_collection_schedule.exceptions import SourceArgumentNotFound
    from waste_collection_schedule.service import ThreeR
    from waste_collection_schedule.source.delight_system_com import Source

    with (
        patch.object(ThreeR, "_resolve_municipality", return_value="shinjukuku"),
        patch.object(ThreeR, "_resolve_area_id", return_value="42"),
        patch.object(
            ThreeR, "_api_get", side_effect=ThreeR.ThreeRError("invalid area")
        ),
        pytest.raises(SourceArgumentNotFound) as error,
    ):
        Source(
            language_code="en", municipality="Shinjuku City", area_name="Aizumi-cho"
        ).fetch()
    assert error.value.argument == "area_name"


def _uses_base_source_init(source_cls: type) -> bool:
    """Return True for new-style sources relying on BaseSource.__init__(**kwargs).

    Such sources accept their constructor kwargs through the inherited base
    __init__, so the valid/mandatory parameter names come from PARAMS rather
    than the (``**kwargs``-only) signature.
    """
    try:
        from waste_collection_schedule.base_source import BaseSource
    except Exception:
        return False
    return (
        isinstance(source_cls, type)
        and issubclass(source_cls, BaseSource)
        and getattr(source_cls, "__init__", None) is BaseSource.__init__
    )


EXTRA_INFO_TYPES: dict[str, type] = {
    "title": str,
    "url": str,
    "country": str,
    "default_params": dict,
}
EXTRA_INFO_KEYS = list(EXTRA_INFO_TYPES.keys())


SOURCE_PATH = os.path.join(
    os.path.dirname(__file__),
    "../custom_components/waste_collection_schedule/waste_collection_schedule/source",
)
SOURCE_MD_PATH = os.path.join(os.path.dirname(__file__), "../doc/source/")
ICS_YAML_PATH = os.path.join(os.path.dirname(__file__), "../doc/ics/yaml")
ICS_MD_PATH = os.path.join(os.path.dirname(__file__), "../doc/ics")


def _get_module(source: str) -> ModuleType:
    sys.path.append(
        os.path.join(
            os.path.dirname(__file__), "../custom_components/waste_collection_schedule"
        )
    )
    return import_module(f"waste_collection_schedule.source.{source}")


ICS_MODULE = _get_module("ics")


@cache
def _get_sources() -> list[str]:
    sources = []
    for file in os.listdir(SOURCE_PATH):
        if file.endswith(".py") and file not in SOURCES_TO_EXCLUDE:
            sources.append(file[:-3])
            print(file)
    return sources


@cache
def _get_source_md() -> list[str]:
    sources = []
    for file in os.listdir(SOURCE_MD_PATH):
        if file.endswith(".md"):
            sources.append(file[:-3])
    return sources


@cache
def _get_ics_sources() -> list[str]:
    sources = []
    for file in os.listdir(ICS_YAML_PATH):
        if file.endswith(".yaml"):
            sources.append(file[:-5])
    return sources


@cache
def _get_ics_md() -> list[str]:
    sources = []
    for file in os.listdir(ICS_MD_PATH):
        if file.endswith(".md"):
            sources.append(file[:-3])
    return sources


@cache
def _load_ics_yaml(source: str) -> Any:
    with open(os.path.join(ICS_YAML_PATH, f"{source}.yaml"), encoding="utf-8") as file:
        return yaml.safe_load(file)


_SENTINEL = object()


def _source_meta(module: ModuleType, name: str, default=_SENTINEL):
    """Resolve a source's metadata attribute.

    Legacy sources declare metadata (TITLE, URL, TEST_CASES, ...) at module
    level. New-style (BaseSource) sources declare it on the ``Source`` class.
    Look at the module first, then fall back to the class.
    """
    if hasattr(module, name):
        return getattr(module, name)
    source_cls = getattr(module, "Source", None)
    if source_cls is not None and getattr(source_cls, name, None):
        return getattr(source_cls, name)
    if default is _SENTINEL:
        raise AttributeError(name)
    return default


def _has_source_meta(module: ModuleType, name: str) -> bool:
    # A module-level declaration counts even when falsy: a deliberate
    # ``TITLE = None`` marks a deprecated legacy source and must still pass.
    # New-style sources declare metadata on the Source class.
    if hasattr(module, name):
        return True
    return bool(getattr(getattr(module, "Source", None), name, None))


def _is_supported_country_code(code: str) -> bool:
    return any(code == country["code"] for country in COUNTRYCODES)


def _has_supported_country_code(file: str) -> bool:
    if file.endswith(".py"):
        file.removesuffix(".py")
    code = file.split("_")[-1]
    return _is_supported_country_code(code)


def test_no_extra_source_mds() -> None:
    sources = _get_sources()
    source_md = _get_source_md()
    for source in source_md:
        assert source in sources, f"found orphaned source markdown file: {source}.md"


def test_no_extra_ics_mds() -> None:
    sources = _get_ics_sources()
    source_md = _get_ics_md()
    for source in source_md:
        assert source in sources, f"found orphaned ics markdown file: {source}.md"


def _pendle_parse_on(first_date, title="Blue Collection", future=False, garden=True):
    from waste_collection_schedule.service.PendleCalendar import _CalendarClient

    client = _CalendarClient(
        postcode="BB9 7LJ",
        address="Test address",
        garden_waste_bin=garden,
        future_collection_dates=future,
    )
    item = {"title": title, "frequency": 2}
    with patch.object(client, "_resolve_next_collection_date", return_value=first_date):
        return client.parse([item])


@pytest.mark.parametrize(
    "title", ["Blue Collection", "Brown Collection", "Green Collection"]
)
@pytest.mark.parametrize(
    ("day", "active"),
    [
        (date(2026, 11, 30), True),
        (date(2026, 12, 1), False),
        (date(2027, 1, 1), False),
        (date(2027, 2, 28), False),
        (date(2028, 2, 29), False),
        (date(2027, 3, 1), True),
    ],
)
def test_pendle_garden_waste_is_skipped_in_winter(day, active, title):
    entries = _pendle_parse_on(day, title)
    assert any(entry["type"] == "Green Collection" for entry in entries) == active
    if title != "Green Collection":
        assert [
            (entry["date"], entry["type"])
            for entry in entries
            if entry["type"] == title
        ] == [(day, title)]


@pytest.mark.parametrize("first_date", [date(2026, 11, 20), date(2027, 2, 19)])
def test_pendle_future_dates_omit_winter_garden_waste(first_date):
    from waste_collection_schedule.service.PendleCalendar import _CalendarClient

    entries = _pendle_parse_on(first_date, future=True)
    expected_dates = _CalendarClient._expand_dates(first_date, 2)
    assert [
        entry["date"] for entry in entries if entry["type"] == "Blue Collection"
    ] == expected_dates
    assert [
        entry["date"] for entry in entries if entry["type"] == "Green Collection"
    ] == [day for day in expected_dates if 3 <= day.month <= 11]


def test_pendle_garden_waste_remains_optional():
    assert {
        entry["type"] for entry in _pendle_parse_on(date(2027, 3, 1), garden=False)
    } == {"Blue Collection"}


@pytest.mark.parametrize(
    "title", ["Grey Collection", "Food Collection", "Food Waste Collection"]
)
def test_pendle_other_collections_continue_in_winter(title):
    from waste_collection_schedule.service.PendleCalendar import _CalendarClient

    entries = _pendle_parse_on(date(2027, 1, 1), title, future=True)
    expected_dates = _CalendarClient._expand_dates(date(2027, 1, 1), 2)
    assert {entry["type"] for entry in entries} == {title}
    assert [entry["date"] for entry in entries] == expected_dates


@pytest.mark.parametrize(
    ("area", "expected"),
    [
        (
            "Friday2",
            [
                # New Year's Day: Friday Jan 2 moved to Saturday Jan 3.
                (date(2026, 1, 3), "GreenBin"),
                (date(2026, 1, 9), "GreenBin"),
                (date(2026, 1, 9), "Garbage"),
                (date(2026, 1, 9), "ChristmasTree"),
                # Christmas Day: Friday Dec 25 moved to Saturday Dec 26.
                (date(2026, 12, 26), "GreenBin"),
                (date(2026, 12, 26), "Garbage"),
            ],
        ),
        (
            "Thursday1",
            [
                # New Year's Day: Thursday Jan 1 moved to Friday Jan 2.
                (date(2026, 1, 2), "GreenBin"),
                (date(2026, 1, 2), "Garbage"),
                (date(2026, 1, 8), "GreenBin"),
                (date(2026, 1, 8), "Recycling"),
            ],
        ),
    ],
)
def test_toronto_holiday_shifted_pickups_stay_off_the_holiday(area, expected) -> None:
    """WeekStarting holds the shifted date; the cells keep the usual weekday."""
    module = import_module("waste_collection_schedule.service.TorontoSwms")
    source = MagicMock()
    response = MagicMock(
        text=(
            "_id,Calendar,WeekStarting,GreenBin,Garbage,Recycling,YardWaste,"
            " ChristmasTree\n"
            "209,Thursday1,2026-01-02,R,R,0,0,0\n"
            "210,Thursday1,2026-01-08,R,0,R,0,0\n"
            "367,Friday2,2026-01-03,F,0,0,0,0\n"
            "368,Friday2,2026-01-09,F,F,0,0,F\n"
            "418,Friday2,2026-12-26,F,F,0,0,0\n"
        )
    )
    with patch.dict(module._AREAS, {source: area}):
        assert module.TorontoSwmsParser()(response, source) == expected


def test_enfield_address_match_uses_whole_house_number() -> None:
    module = import_module("waste_collection_schedule.service.EnfieldCalendar")
    normalized_input = module._CalendarClient._normalize_address(
        "51 Example Road AB1 2CD"
    )

    correct_candidate = {
        "ADDRESS": "51, EXAMPLE ROAD, EXAMPLE, AB1 2CD",
        "PAO_START_NUMBER": "51",
        "STREET_DESCRIPTION": "EXAMPLE ROAD",
        "POSTCODE_LOCATOR": "AB1 2CD",
    }
    embedded_candidate = {
        "ADDRESS": "1, EXAMPLE ROAD, EXAMPLE, AB1 2CD",
        "PAO_START_NUMBER": "1",
        "STREET_DESCRIPTION": "EXAMPLE ROAD",
        "POSTCODE_LOCATOR": "AB1 2CD",
    }

    assert module._CalendarClient._matches_address(normalized_input, correct_candidate)
    assert not module._CalendarClient._matches_address(
        normalized_input, embedded_candidate
    )


def _param_translation_check(
    source: str,
    translations: Any,
    init_params_names: Iterable[str],
    source_param_to_test: str = "translations",
) -> None:
    assert isinstance(translations, dict), (
        f"{source_param_to_test} must be a dictionary in {source}"
    )
    for lang, lang_translations in translations.items():
        assert lang in LANGUAGES, (
            f"unknown/unsupported language code {lang} in {source} {source_param_to_test}, must be one of {LANGUAGES}"
        )
        assert isinstance(lang_translations, dict), (
            f"{source_param_to_test} must be a dictionary in {source}"
        )
        for argument, argument_translation in lang_translations.items():
            assert isinstance(argument, str), (
                f"{source_param_to_test} keys must be strings in {source} for language {lang}"
            )
            assert isinstance(argument_translation, str), (
                f"{source_param_to_test} values must be strings in {source} for language {lang}"
            )
            assert argument in init_params_names, (
                f"{source_param_to_test} key {argument} for language {lang} not a valid parameter in Source class in {source}"
            )


def _test_case_check(
    name: Any,
    test_case: Any,
    source: str,
    init_params_names: Iterable[str],
    mandatory_init_params_names: Iterable[str],
) -> None:
    assert isinstance(name, str), f"test_case key must be a string in source {source}"
    assert isinstance(test_case, dict), (
        f"test_case value must be a dictionary in source {source}"
    )
    for test_case_param in test_case.keys():
        assert isinstance(test_case_param, str), (
            f"test_case keys must be strings in source {source}"
        )
        assert test_case_param in init_params_names, (
            f"test_case key {test_case_param} not a valid parameter in Source class in source {source}"
        )

    for param in mandatory_init_params_names:
        assert param in test_case.keys(), (
            f"missing mandatory parameter ({param}) in test_case '{name}' in source {source}"
        )


def _test_source_has_necessary_parameters_test_cases(
    module: ModuleType,
    source: str,
    init_params_names: Iterable[str],
    mandatory_init_params_names: Iterable[str],
) -> None:
    assert _has_source_meta(module, "TEST_CASES"), (
        f"missing test_cases in source {source}"
    )
    test_cases = _source_meta(module, "TEST_CASES")
    assert isinstance(test_cases, dict), (
        f"test_cases must be a dictionary in source {source}"
    )
    assert len(test_cases) > 0, f"test_cases must not be empty in source {source}"

    if source not in SOURCES_EXCLUDE_TEST_CASE_CHECK:
        for name, test_case in test_cases.items():
            _test_case_check(
                name, test_case, source, init_params_names, mandatory_init_params_names
            )


def _test_source_has_necessary_parameters_extra_info(
    extra_info: dict, source: str, init_params_names: Iterable[str]
) -> None:
    # check if callable

    if callable(extra_info):
        try:
            extra_info = extra_info()
        except Exception as e:
            raise AssertionError(
                f"EXTRA_INFO() function in source {source} failed with {e}"
            ) from e

        # check if is iterable (list, tupüle, set)
        assert isinstance(extra_info, (list, tuple, set, GeneratorType)), (
            f"EXTRA_INFO in source {source}, must be or return an iterable"
        )
        # check if all items are dictionaries
        for item in extra_info:
            assert isinstance(item, dict), (
                f"EXTRA_INFO in source {source}, must return a list of dictionaries, but at least one is not a dict"
            )
            assert "title" in item, (
                f"EXTRA_INFO in source {source}, must have a new title key in each dictionary"
            )
            assert isinstance(item["title"], str), (
                f"EXTRA_INFO in source {source}, must have a string title key in each dictionary"
            )

            for key in item.keys():
                assert isinstance(key, str), (
                    f"EXTRA_INFO in source {source}, must only have string keys in each dictionary"
                )
                assert key in EXTRA_INFO_KEYS, (
                    f"Found unknown key {key} in source {source}, must have only the following keys: {EXTRA_INFO_KEYS}"
                )
                assert isinstance(item[key], EXTRA_INFO_TYPES[key]), (
                    f"EXTRA_INFO in source {source}, key {key} must have type {EXTRA_INFO_TYPES[key]}"
                )

            if "country" in item:
                assert _is_supported_country_code(item["country"]), (
                    f"unsupported country code in source {source} in EXTRA_INFO"
                )
            if "default_params" in item:
                for key in item["default_params"].keys():
                    assert isinstance(key, str), (
                        f"EXTRA_INFO in source {source}, default_params keys must be strings"
                    )
                    assert key in init_params_names, (
                        f"EXTRA_INFO in source {source}, default_params key {key} not a valid parameter in Source class"
                    )


def test_source_has_necessary_parameters() -> None:
    sources = _get_sources()
    for source in sources:
        module = _get_module(source)
        assert hasattr(module, "Source"), f"missing Source class in source {source}"
        init_params = signature(module.Source.__init__).parameters
        if _uses_base_source_init(module.Source):
            # New-style source relying on BaseSource.__init__(**kwargs): the
            # accepted kwargs are the fields declared in PARAMS, and the
            # mandatory ones are those on required ConfigParams.
            init_params_names = set()
            mandatory_init_params_names = set()
            for cfg_param in getattr(module.Source, "PARAMS", []):
                init_params_names.update(cfg_param.fields.keys())
                if getattr(cfg_param, "required", True):
                    mandatory_init_params_names.update(cfg_param.fields.keys())
        else:
            init_params_names = set(init_params.keys()) - {"self"}
            mandatory_init_params_names = {
                name
                for name, param in init_params.items()
                if param.default is Parameter.empty
            } - {"self"}
        assert _has_source_meta(module, "TITLE"), f"missing TITLE in source {source}"
        assert _has_source_meta(module, "DESCRIPTION"), (
            f"missing DESCRIPTION in source {source}"
        )
        assert _has_source_meta(module, "URL"), f"missing URL in source {source}"

        _test_source_has_necessary_parameters_test_cases(
            module, source, init_params_names, mandatory_init_params_names
        )

        assert hasattr(module.Source, "fetch"), (
            f"missing fetch method in Source class of source {source}"
        )

        # If COUNTRY is declared it must be a valid code — update_docu_links.py uses
        # this value directly and silently orphans the source if it doesn't match.
        # New-style (BaseSource) sources declare COUNTRY on the class; legacy sources
        # declare it at module level. Validate whichever is present.
        declared_country = getattr(module, "COUNTRY", None) or getattr(
            module.Source, "COUNTRY", None
        )
        if declared_country:
            assert _is_supported_country_code(declared_country), (
                f"unsupported country code {declared_country!r} in source {source}"
            )

        if source not in SOURCES_NO_COUNTRY and not _has_supported_country_code(source):
            assert declared_country, (
                f"missing COUNTRY in source {source} or supported countrycode in filename"
            )

        # A source covers one or more regions. The typed REGIONS list is
        # canonical; a legacy EXTRA_INFO (class or module level) is adapted into
        # Regions at the boundary so validation works in Region terms only.
        from waste_collection_schedule.regions import from_extra_info

        region_list = getattr(module.Source, "REGIONS", None)
        if region_list:
            region_list = list(region_list() if callable(region_list) else region_list)
        else:
            legacy = getattr(module.Source, "EXTRA_INFO", None)
            if legacy is None:
                legacy = getattr(module, "EXTRA_INFO", None)
            region_list = from_extra_info(legacy) if legacy is not None else []
        for r in region_list:
            assert isinstance(r.title, str) and r.title, (
                f"a REGION in source {source} must have a non-empty string title"
            )
            assert isinstance(r.params, dict), (
                f"a REGION in source {source} must have a dict of params"
            )
            for key in r.params:
                assert key in init_params_names, (
                    f"REGION in source {source}: param {key} is not a valid Source parameter"
                )
            if r.country:
                assert _is_supported_country_code(r.country), (
                    f"unsupported country code in source {source} REGION"
                )

        if hasattr(module, "HOW_TO_GET_ARGUMENTS_DESCRIPTION"):
            assert isinstance(module.HOW_TO_GET_ARGUMENTS_DESCRIPTION, dict), (
                f"HOW_TO_GET_ARGUMENTS_DESCRIPTION must be a dictionary in {source}"
            )
            for key, value in module.HOW_TO_GET_ARGUMENTS_DESCRIPTION.items():
                assert key in LANGUAGES, (
                    f"HOW_TO_GET_ARGUMENTS_DESCRIPTION key {key} must be a valid/supported language code in {source}, must be one of {LANGUAGES}"
                )
                assert isinstance(value, str), (
                    f"HOW_TO_GET_ARGUMENTS_DESCRIPTION values must be strings in {source}"
                )

        if hasattr(module, "PARAM_TRANSLATIONS"):
            _param_translation_check(
                source,
                module.PARAM_TRANSLATIONS,
                init_params_names,
                "PARAM_TRANSLATIONS",
            )
        if hasattr(module, "PARAM_DESCRIPTIONS"):
            _param_translation_check(
                source,
                module.PARAM_DESCRIPTIONS,
                init_params_names,
                "PARAM_DESCRIPTIONS",
            )

        # SOURCE_CODEOWNERS lives at module level (legacy) or on the Source
        # class (pipeline sources). Validate whichever is present.
        source_cls = getattr(module, "Source", None)
        if hasattr(module, "SOURCE_CODEOWNERS") or hasattr(
            source_cls, "SOURCE_CODEOWNERS"
        ):
            owners = getattr(module, "SOURCE_CODEOWNERS", None)
            if owners is None:
                owners = getattr(source_cls, "SOURCE_CODEOWNERS", None)
            assert isinstance(owners, list), (
                f"SOURCE_CODEOWNERS must be a list in {source}, got {type(owners).__name__}"
            )
            for i, handle in enumerate(owners):
                assert isinstance(handle, str) and handle.strip(), (
                    f"SOURCE_CODEOWNERS[{i}] in {source} must be a non-empty string"
                )
                assert handle.strip().startswith("@"), (
                    f"SOURCE_CODEOWNERS[{i}] in {source} must start with '@' "
                    f"(got {handle!r}). Use the canonical @handle format."
                )


def test_ics_source_has_necessary_parameters():
    sources = _get_ics_sources()
    # ics.py is a BaseSource pipeline source relying on BaseSource.__init__
    # (**kwargs): its accepted/mandatory parameter names come from PARAMS, the
    # same fallback test_source_components.py's own structural test uses (see
    # _uses_base_source_init above).
    if _uses_base_source_init(ICS_MODULE.Source):
        init_params_names = set()
        mandatory_init_params_names = set()
        for cfg_param in getattr(ICS_MODULE.Source, "PARAMS", []):
            init_params_names.update(cfg_param.fields.keys())
            if getattr(cfg_param, "required", True):
                mandatory_init_params_names.update(cfg_param.fields.keys())
    else:
        init_params = signature(ICS_MODULE.Source.__init__).parameters
        init_params_names = set(init_params.keys()) - {"self"}
        mandatory_init_params_names = {
            name
            for name, param in init_params.items()
            if param.default is Parameter.empty
        } - {"self"}
    for source in sources:
        data = _load_ics_yaml(source)
        assert isinstance(data, dict), f"yaml file {source}.yaml must be a dictionary"
        assert "title" in data, f"missing title in yaml file {source}.yaml"
        assert "url" in data, f"missing url in yaml file {source}.yaml"
        assert "howto" in data, f"missing howto in yaml file {source}.yaml"
        assert isinstance(data["howto"], dict), (
            f"howto must be a dictionary in yaml file {source}.yaml"
        )
        assert "en" in data["howto"], (
            f"missing english howto translation in {source}.yaml"
        )
        for key, value in data["howto"].items():
            assert isinstance(key, str), f"howto keys must be strings in {source}.yaml"
            assert key in LANGUAGES, (
                f"howto key {key} must be a valid/supported language code in {source}.yaml, must be one of {LANGUAGES}"
            )
            assert isinstance(value, str), (
                f"howto values must be strings in {source}.yaml"
            )

        assert "test_cases" in data, f"missing test_cases in yaml file {source}.yaml"
        assert isinstance(data["test_cases"], dict), (
            f"test_cases must be a dictionary in yaml file {source}.yaml"
        )
        for name, test_case in data["test_cases"].items():
            _test_case_check(
                name,
                test_case,
                f"ICS:{source}",
                init_params_names,
                mandatory_init_params_names,
            )
        if "extra_info" in data:
            _test_source_has_necessary_parameters_extra_info(
                data["extra_info"], f"ICS:{source}", init_params_names
            )

        if "codeowners" in data:
            ics_owners = data["codeowners"]
            assert isinstance(ics_owners, list), (
                f"codeowners must be a list in ICS yaml {source}.yaml, got {type(ics_owners).__name__}"
            )
            for i, handle in enumerate(ics_owners):
                assert isinstance(handle, str) and handle.strip(), (
                    f"codeowners[{i}] in ICS yaml {source}.yaml must be a non-empty string"
                )
                assert handle.strip().startswith("@"), (
                    f"codeowners[{i}] in ICS yaml {source}.yaml must start with '@' "
                    f"(got {handle!r}). Use the canonical @handle format."
                )


# Sources permitted to use raw `mdi:*` string literals in their ICON_MAP.
# Every other source must use the `Icons` enum from `waste_collection_schedule`
# (see issue #2813 / canonical icon catalogue). The allowlist below is for
# sources whose ICON_MAP isn't a simple ``str -> str`` static dict — they build
# the mapping programmatically, use integer keys, nest dicts per region, etc.
# and the canonical-icons test skips them. Future contributors of such sources
# should add themselves here and explain why.
SOURCES_ALLOWED_RAW_ICONS: set[str] = {
    "api_golemio_cz",  # integer keys (Czech API trash-type IDs)
    "insert_it_de",  # nested {region: {waste_type: {icon, name}}} structure
    "landkreis_helmstedt_de",  # computed keys
    "potsdam_de",  # integer keys
    "wermelskirchen_de",  # dynamic ICON_MAP construction
    "woollahra_nsw_gov_au",  # dynamic ICON_MAP construction
}


def test_icon_map_uses_canonical_icons() -> None:
    """ICON_MAP values must be ``Icons`` enum members, not raw ``mdi:*`` strings.

    Sources in :data:`SOURCES_ALLOWED_RAW_ICONS` are exempt because they build
    ICON_MAP dynamically and the runtime values can't be statically classified.
    """
    from waste_collection_schedule import Icons

    sources = _get_sources()
    for source in sources:
        if source in SOURCES_ALLOWED_RAW_ICONS:
            continue
        module = _get_module(source)
        icon_map = getattr(module, "ICON_MAP", None)
        if icon_map is None:
            continue
        if not isinstance(icon_map, dict):
            continue
        for key, value in icon_map.items():
            assert isinstance(value, Icons), (
                f"ICON_MAP value for {key!r} in source {source} is "
                f"{value!r}, expected an Icons enum member. "
                "Use `from waste_collection_schedule import Icons` and "
                "reference e.g. Icons.GENERAL_WASTE — see "
                "custom_components/waste_collection_schedule/waste_collection_schedule/icons.py"
            )


def test_uk_cloud9_retriever_falls_back_to_secondary_domain() -> None:
    module = import_module("waste_collection_schedule.service.uk_cloud9_apps")
    requested_urls: list[str] = []

    class _Response:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, dict]:
            return {"wasteCollectionDates": {}}

    class _Session:
        def get(self, url: str, **kwargs) -> _Response:
            requested_urls.append(url)
            if "primary.example.invalid" in url:
                raise ConnectionError("SSL host mismatch")
            return _Response()

    class _Source:
        def __init__(self) -> None:
            self.params = {"uprn": "100070200377"}
            self.session = _Session()

    retriever = module.Cloud9Retriever(
        "rugby",
        uprn_field="uprn",
        api_domains=("https://primary.example.invalid", "https://secondary.example"),
    )
    payload = retriever(_Source())

    assert payload == {"wasteCollectionDates": {}}
    assert requested_urls == [
        "https://primary.example.invalid/rugby/citizenmobile/mobileapi/wastecollections/100070200377",
        "https://secondary.example/rugby/citizenmobile/mobileapi/wastecollections/100070200377",
    ]


def test_uk_cloud9_retriever_requires_api_domains() -> None:
    module = import_module("waste_collection_schedule.service.uk_cloud9_apps")

    try:
        module.Cloud9Retriever("rugby", api_domains=())
        raise AssertionError("Expected ValueError when no API domains are configured")
    except ValueError as err:
        assert "At least one API domain" in str(err)


@pytest.mark.parametrize(
    ("today", "case", "next_year"),
    [
        ("2026-11-30", "AugsburgLand", None),
        ("2026-12-29", "AugsburgLand", "published"),
        ("2026-12-29", "AugsburgLand", "unavailable"),
        ("2026-12-29", "AugsburgLand", "html"),
        ("2026-12-29", "Bremen", None),
    ],
)
def test_c_trace_fetches_augsburgs_next_calendar_in_december(today, case, next_year):
    from freezegun import freeze_time
    from waste_collection_schedule.source.c_trace_de import Source

    def calendar(day):
        return MagicMock(
            status_code=200,
            text=(
                "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:test\nBEGIN:VEVENT\n"
                f"UID:{day}\nDTSTART;VALUE=DATE:{day}\nSUMMARY:Abfuhr: Papier\n"
                "END:VEVENT\nEND:VCALENDAR\n"
            ),
        )

    replies = [MagicMock(headers={}), calendar("20261230")]
    if next_year == "published":
        replies.append(calendar("20270104"))
    elif next_year == "unavailable":
        replies.append(TimeoutError())
    elif next_year == "html":
        replies.append(MagicMock(status_code=200, text="<html>No calendar</html>"))

    source = Source(**Source.TEST_CASES[case])
    with (
        freeze_time(today),
        patch.object(source.session, "get", side_effect=replies) as get,
    ):
        entries = source.fetch()

    expected = [date(2026, 12, 30)]
    if next_year == "published":
        expected.append(date(2027, 1, 4))
    assert [entry.date for entry in entries] == expected
    assert get.call_count == len(replies)
    current = get.call_args_list[1]
    assert "Jahr" not in current.kwargs["params"]
    if next_year:
        following = get.call_args_list[2]
        assert following.args == current.args
        assert following.kwargs["params"] == {
            **current.kwargs["params"],
            "Jahr": "2027",
        }


def test_umweltverbaende_overlapping_fetches_keep_their_own_calendar() -> None:
    """Two entries share one retriever, and Home Assistant may run both at once."""
    from waste_collection_schedule.service.Umweltverbaende import (
        Schedule,
        UmweltverbaendeRetriever,
    )

    day = date.today() + timedelta(days=7)
    page = "".join(
        f'<div class="el-item"><a class="el-title">{name}</a>'
        f'<a href="/{name}.ics">{name}</a></div>'
        for name in ("Alland", "Berndorf")
    )

    def get(url: str) -> MagicMock:
        name = url.rsplit("/", 1)[1].removesuffix(".ics")
        text = (
            "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:test\nBEGIN:VEVENT\n"
            f"UID:{name}\nDTSTART;VALUE=DATE:{day:%Y%m%d}\nSUMMARY:{name}\n"
            "END:VEVENT\nEND:VCALENDAR\n"
            if url.endswith(".ics")
            else page
        )
        return MagicMock(status_code=200, url=url, text=text)

    retrieve = UmweltverbaendeRetriever(fixed_district="baden")

    def source(municipal: str, session: MagicMock) -> MagicMock:
        return MagicMock(params={"municipal": municipal}, session=session)

    inner: list[Schedule] = []

    def get_while_another_entry_fetches(url: str) -> MagicMock:
        if not inner:
            inner.append(retrieve(source("Berndorf", MagicMock(get=get))))
        return get(url)

    outer = retrieve(source("Alland", MagicMock(get=get_while_another_entry_fetches)))

    assert inner[0].rows == [(day, "Berndorf")]
    assert outer.rows == [(day, "Alland")]


def test_mzv_rotenburg_route_filter_without_location() -> None:
    """Route filtering works when the route label is only in the ICS summary.

    The BaseSource conversion uses parsers.ics_events + classify(); route info
    here lives in the summary (LOCATION is empty), so route_context falls back
    to the summary text. convert_events is patched to avoid the wall-clock
    (now .. now+365) event window — this exercises classify(), not icalevents.
    """
    import datetime

    from waste_collection_schedule.service.ICS import IcsEvent

    module = _get_module("mzv_rotenburg_bebra_de")

    events = [
        IcsEvent(datetime.date(2026, 1, 1), "Entsorgung Gelbe Tonne Route 1"),
        IcsEvent(datetime.date(2026, 1, 2), "Entsorgung Gelbe Tonne Route 2"),
        IcsEvent(datetime.date(2026, 1, 3), "Entsorgung Papier Route West"),
        IcsEvent(datetime.date(2026, 1, 4), "Entsorgung Papier Route Ost"),
        IcsEvent(datetime.date(2026, 1, 5), "Entsorgung Restabfall"),
    ]

    response = MagicMock()
    # parse() guards against a non-ICS body (unknown city); give it a valid feed.
    response.text = "BEGIN:VCALENDAR\nEND:VCALENDAR"
    with (
        patch.object(module.Source, "retrieve", return_value=response),
        patch(
            "waste_collection_schedule.service.ICS.ICS.convert_events",
            return_value=events,
        ),
    ):
        entries = module.Source(
            city="rote", yellow_route="2", paper_route="Ost"
        ).fetch()

    assert [(entry.date.isoformat(), entry.waste_type.id) for entry in entries] == [
        ("2026-01-02", "recyclables"),
        ("2026-01-04", "paper"),
        ("2026-01-05", "general_waste"),
    ]


class _OpenCitiesResponse:
    def __init__(self, *, json_data=None, text="", json_error=False):
        self._json_data = json_data
        self.text = text
        self._json_error = json_error

    def raise_for_status(self) -> None:
        return None

    def json(self):
        if self._json_error:
            raise ValueError("invalid json")
        return self._json_data


class _OpenCitiesSession:
    def __init__(self, responder) -> None:
        self.calls: list[tuple[str, dict | None]] = []
        self.headers_sent: list[dict | None] = []
        self._responder = responder

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, params))
        self.headers_sent.append(headers)
        return self._responder(url, params)


class _OpenCitiesSource:
    """The slice of a BaseSource the OpenCities components touch."""

    def __init__(self, responder, **params) -> None:
        self.session = _OpenCitiesSession(responder)
        self.params = params


def _opencities_module():
    return import_module("waste_collection_schedule.service.OpenCities")


def _services(html: str) -> _OpenCitiesResponse:
    return _OpenCitiesResponse(json_data={"success": True, "responseContent": html})


def _one_hit(hit_id: str = "abc") -> _OpenCitiesResponse:
    return _OpenCitiesResponse(json_data={"Items": [{"Id": hit_id}]})


def _oc_responder(items_response, services_response):
    """Answer the search with one response and wasteservices with another."""

    def responder(url, params):
        if "myarea/search" in url:
            return items_response
        return services_response

    return responder


def _oc_parse(html: str, **parser_args):
    module = _opencities_module()
    raw = module.OpenCitiesResult(_services(html), "address", "1 Main St")
    return module.OpenCitiesParser(**parser_args)(raw)


def _oc_geolocation_ids(source) -> list[str]:
    return [
        params["geolocationid"]
        for url, params in source.session.calls
        if "wasteservices" in url
    ]


def test_opencities_retriever_resolves_single_address_result() -> None:
    module = _opencities_module()
    source = _OpenCitiesSource(
        _oc_responder(
            _OpenCitiesResponse(
                json_data={
                    "Items": [{"Id": "abc-123", "AddressSingleLine": "1 Main St"}]
                }
            ),
            _services("<p>none</p>"),
        ),
        address="1 Main St",
    )

    module.OpenCitiesRetriever("https://example.invalid")(source)

    assert _oc_geolocation_ids(source) == ["abc-123"]


def test_opencities_retriever_raises_ambiguous_with_suggestions_on_multiple_matches() -> (
    None
):
    module = _opencities_module()
    source = _OpenCitiesSource(
        lambda url, params: _OpenCitiesResponse(
            json_data={
                "Items": [
                    {"Id": "a", "AddressSingleLine": "1 Main St, Northtown"},
                    {"Id": "b", "AddressSingleLine": "1 Main St, Southtown"},
                ]
            }
        ),
        address="1 Main St",
    )
    retriever = module.OpenCitiesRetriever(
        "https://example.invalid", strict_address_matching=True
    )

    try:
        retriever(source)
        raise AssertionError("Expected SourceArgAmbiguousWithSuggestions")
    except module.SourceArgAmbiguousWithSuggestions as err:
        assert list(err.suggestions) == [
            "1 Main St, Northtown",
            "1 Main St, Southtown",
        ]


def test_opencities_retriever_selects_exact_match_among_multiple_results() -> None:
    module = _opencities_module()
    source = _OpenCitiesSource(
        _oc_responder(
            _OpenCitiesResponse(
                json_data={
                    "Items": [
                        {"Id": "a", "AddressSingleLine": "5 Other St, Southtown"},
                        {"Id": "b", "AddressSingleLine": "  1 main st, northtown  "},
                    ]
                }
            ),
            _services("<p>none</p>"),
        ),
        address="1 main st, northtown",
    )

    module.OpenCitiesRetriever("https://example.invalid", strict_address_matching=True)(
        source
    )

    assert _oc_geolocation_ids(source) == ["b"]


def test_opencities_retriever_trusts_top_search_result_by_default() -> None:
    module = _opencities_module()
    source = _OpenCitiesSource(
        _oc_responder(
            _OpenCitiesResponse(
                json_data={
                    "Items": [
                        {"Id": "a", "AddressSingleLine": "1 Main St, Northtown"},
                        {"Id": "b", "AddressSingleLine": "1 Main St, Southtown"},
                    ]
                }
            ),
            _services("<p>none</p>"),
        ),
        address="1 Main St, Somewhere Else",
    )

    module.OpenCitiesRetriever("https://example.invalid")(source)

    # With strict_address_matching left at its default (False), the
    # highest-ranked result is used even though it doesn't textually match
    # the query -- avoids turning normal fuzzy-search hits (e.g. missing a
    # state abbreviation) into a hard "ambiguous" failure.
    assert _oc_geolocation_ids(source) == ["a"]


def test_opencities_retriever_holds_a_lone_hit_to_exact_match_when_asked() -> None:
    module = _opencities_module()
    source = _OpenCitiesSource(
        lambda url, params: _OpenCitiesResponse(
            json_data={"Items": [{"Id": "a", "AddressSingleLine": "2 Lake Ridge Lane"}]}
        ),
        address="2 Wallarah Rd",
    )
    retriever = module.OpenCitiesRetriever(
        "https://example.invalid",
        strict_address_matching=True,
        strict_single_result=True,
    )

    try:
        retriever(source)
        raise AssertionError("Expected SourceArgAmbiguousWithSuggestions")
    except module.SourceArgAmbiguousWithSuggestions as err:
        assert list(err.suggestions) == ["2 Lake Ridge Lane"]


def test_opencities_retriever_raises_not_found_on_empty_search() -> None:
    module = _opencities_module()
    source = _OpenCitiesSource(
        lambda url, params: _OpenCitiesResponse(json_data={"Items": []}),
        street_address="nowhere",
    )
    retriever = module.OpenCitiesRetriever(
        "https://example.invalid", address="street_address"
    )

    try:
        retriever(source)
        raise AssertionError("Expected SourceArgumentNotFound")
    except module.SourceArgumentNotFound as err:
        assert err.argument == "street_address"


def test_opencities_retriever_uses_searchfuzzy_and_maxresults_when_configured() -> None:
    module = _opencities_module()
    source = _OpenCitiesSource(
        _oc_responder(_one_hit(), _services("<p>none</p>")), address="1 Main St"
    )

    module.OpenCitiesRetriever(
        "https://example.invalid", search_fuzzy=True, max_results=1
    )(source)

    url, params = source.session.calls[0]
    assert url == "https://example.invalid/api/v1/myarea/searchfuzzy"
    assert params == {"keywords": "1 Main St", "maxresults": 1}


def test_opencities_retriever_includes_page_link_param_when_configured() -> None:
    module = _opencities_module()
    source = _OpenCitiesSource(
        _oc_responder(_one_hit(), _services("<p>none</p>")), address="1 Main St"
    )

    module.OpenCitiesRetriever("https://example.invalid", page_link="/some/page")(
        source
    )

    _, params = source.session.calls[-1]
    assert params is not None
    assert params["pageLink"] == "/some/page"


def test_opencities_retriever_composes_the_address_from_a_template() -> None:
    module = _opencities_module()
    source = _OpenCitiesSource(
        _oc_responder(_one_hit(), _services("<p>none</p>")),
        street_number="13-15",
        street_name="Learmonth  St",
        suburb="Rooty Hill",
        post_code=2766,
    )
    retriever = module.OpenCitiesRetriever(
        "https://example.invalid",
        address=None,
        address_template="{street_number} {street_name}, {suburb} NSW {post_code}",
        argument="street_name",
    )

    result = retriever(source)

    _, params = source.session.calls[0]
    assert params == {"keywords": "13-15 Learmonth St, Rooty Hill NSW 2766"}
    assert result.argument == "street_name"
    assert result.value == "13-15 Learmonth St, Rooty Hill NSW 2766"


def test_opencities_retriever_applies_normalise_before_searching() -> None:
    module = _opencities_module()
    source = _OpenCitiesSource(
        _oc_responder(_one_hit(), _services("<p>none</p>")),
        address="19 Potter Street, Craigieburn",
    )

    module.OpenCitiesRetriever(
        "https://example.invalid", normalise=lambda text: text.replace(",", "")
    )(source)

    assert source.session.calls[0][1] == {"keywords": "19 Potter Street Craigieburn"}


def test_opencities_retriever_sends_json_accept_unless_the_source_names_one() -> None:
    module = _opencities_module()

    default = module.OpenCitiesRetriever("https://example.invalid")
    named = module.OpenCitiesRetriever(
        "https://example.invalid", headers={"accept": "text/plain, */*"}
    )

    assert default.headers == {"Accept": "application/json"}
    assert named.headers == {"accept": "text/plain, */*"}


def test_opencities_retriever_sends_its_headers_on_every_request() -> None:
    module = _opencities_module()
    source = _OpenCitiesSource(
        _oc_responder(_one_hit(), _services("<p>none</p>")), address="1 Main St"
    )

    module.OpenCitiesRetriever(
        "https://example.invalid", headers={"Referer": "https://example.invalid/page"}
    )(source)

    assert len(source.session.headers_sent) == 2
    for headers in source.session.headers_sent:
        assert headers is not None
        assert headers["Referer"] == "https://example.invalid/page"
        assert headers["Accept"] == "application/json"


def test_opencities_retriever_retries_once_on_stale_cached_geolocation_id() -> None:
    module = _opencities_module()
    html = (
        "<article><h3>General Waste</h3>"
        '<div class="next-service">Mon 01/02/2027</div></article>'
    )
    search_calls = {"count": 0}

    def responder(url, params):
        if "myarea/search" in url:
            search_calls["count"] += 1
            return _OpenCitiesResponse(json_data={"Items": [{"Id": "fresh-id"}]})
        # wasteservices: fail for the stale cached id, succeed for the fresh one
        if params.get("geolocationid") == "stale-id":
            return _OpenCitiesResponse(json_data={"success": False})
        return _services(html)

    source = _OpenCitiesSource(responder, address="1 Main St")
    retriever = module.OpenCitiesRetriever("https://example.invalid")
    retriever._resolved[source] = "stale-id"

    result = retriever(source)

    assert search_calls["count"] == 1
    assert _oc_geolocation_ids(source) == ["stale-id", "fresh-id"]
    assert [r["type"] for r in module.OpenCitiesParser()(result)] == ["General Waste"]
    assert retriever._resolved[source] == "fresh-id"


def test_opencities_retriever_searches_once_across_repeated_fetches() -> None:
    module = _opencities_module()
    source = _OpenCitiesSource(
        _oc_responder(_one_hit(), _services("<p>none</p>")), address="1 Main St"
    )
    retriever = module.OpenCitiesRetriever("https://example.invalid")

    retriever(source)
    retriever(source)

    searches = [url for url, _ in source.session.calls if "myarea/search" in url]
    assert len(searches) == 1
    assert _oc_geolocation_ids(source) == ["abc", "abc"]


def test_opencities_retriever_bypasses_search_when_geolocation_id_given_directly() -> (
    None
):
    module = _opencities_module()
    source = _OpenCitiesSource(
        lambda url, params: _services("<p>none</p>"), geolocation_id="abc"
    )

    result = module.OpenCitiesRetriever(
        "https://example.invalid", address=None, geolocation_id="geolocation_id"
    )(source)

    assert all("myarea/search" not in url for url, _ in source.session.calls)
    assert (result.argument, result.value) == ("geolocation_id", "abc")


def test_opencities_retriever_prefers_a_geolocation_id_over_the_address() -> None:
    module = _opencities_module()
    source = _OpenCitiesSource(
        lambda url, params: _services("<p>none</p>"),
        street_address="1 Main St",
        geolocation_id="abc",
    )

    module.OpenCitiesRetriever(
        "https://example.invalid",
        address="street_address",
        geolocation_id="geolocation_id",
    )(source)

    assert all("myarea/search" not in url for url, _ in source.session.calls)
    assert _oc_geolocation_ids(source) == ["abc"]


def test_opencities_retriever_needs_an_address_or_a_geolocation_id() -> None:
    module = _opencities_module()
    source = _OpenCitiesSource(
        lambda url, params: _services("<p>none</p>"),
        street_address=None,
        geolocation_id=None,
    )
    retriever = module.OpenCitiesRetriever(
        "https://example.invalid",
        address="street_address",
        geolocation_id="geolocation_id",
    )

    try:
        retriever(source)
        raise AssertionError("Expected SourceArgumentExceptionMultiple")
    except module.SourceArgumentExceptionMultiple as err:
        assert list(err.arguments) == ["street_address", "geolocation_id"]


def test_opencities_retriever_fires_warm_up_url_once_before_wasteservices_when_configured() -> (
    None
):
    module = _opencities_module()
    source = _OpenCitiesSource(
        lambda url, params: _services("<p>none</p>"), geolocation_id="abc"
    )
    retriever = module.OpenCitiesRetriever(
        "https://example.invalid",
        address=None,
        geolocation_id="geolocation_id",
        warm_up_url="https://example.invalid/warm",
        warm_up_before="wasteservices",
    )

    retriever(source)
    retriever(source)

    warm_up_calls = [url for url, _ in source.session.calls if url.endswith("/warm")]
    assert len(warm_up_calls) == 1
    assert source.session.calls[0][0].endswith("/warm")


def test_opencities_retriever_fires_warm_up_url_before_search_by_default() -> None:
    module = _opencities_module()
    source = _OpenCitiesSource(
        _oc_responder(_one_hit(), _services("<p>none</p>")), address="1 Main St"
    )

    module.OpenCitiesRetriever(
        "https://example.invalid", warm_up_url="https://example.invalid/warm"
    )(source)

    assert source.session.calls[0][0] == "https://example.invalid/warm"


def test_opencities_retriever_does_not_warm_up_before_wasteservices_by_default() -> (
    None
):
    module = _opencities_module()
    source = _OpenCitiesSource(
        lambda url, params: _services("<p>none</p>"), geolocation_id="abc"
    )

    module.OpenCitiesRetriever(
        "https://example.invalid",
        address=None,
        geolocation_id="geolocation_id",
        warm_up_url="https://example.invalid/warm",
    )(source)

    assert all("/warm" not in url for url, _ in source.session.calls)


def test_opencities_retriever_falls_back_from_json_to_xml_search_response() -> None:
    module = _opencities_module()
    xml = (
        "<Results><PhysicalAddressSearchResult>"
        "<Id>xml-id</Id><AddressSingleLine>1 Main St</AddressSingleLine>"
        "</PhysicalAddressSearchResult></Results>"
    )
    source = _OpenCitiesSource(
        _oc_responder(
            _OpenCitiesResponse(json_error=True, text=xml), _services("<p>none</p>")
        ),
        address="1 Main St",
    )

    module.OpenCitiesRetriever("https://example.invalid")(source)

    assert _oc_geolocation_ids(source) == ["xml-id"]


def test_opencities_parser_parses_wasteservices_html_into_records() -> None:
    records = _oc_parse(
        "<article><h3>General Waste</h3>"
        '<div class="next-service">Mon 01/02/2027</div>'
        '<div class="note">Collected fortnightly</div></article>'
        "<article><h3>Recycling</h3>"
        '<div class="next-service">Tue 02/02/2027</div></article>'
    )

    assert [(r["date"].isoformat(), r["type"], r["note"]) for r in records] == [
        ("2027-02-01", "General Waste", "Collected fortnightly"),
        ("2027-02-02", "Recycling", None),
    ]


def test_opencities_parser_does_not_double_count_nested_article_in_result_div() -> None:
    records = _oc_parse(
        '<div class="waste-services-result"><article><h3>General Waste</h3>'
        '<div class="next-service">Mon 01/02/2027</div></article></div>'
    )

    assert len(records) == 1


def test_pgh_st_skips_unscheduled_yard_waste() -> None:
    """A 'Not yet scheduled' field must be skipped without dropping valid pickups."""
    import json
    from types import SimpleNamespace

    from waste_collection_schedule import waste_types as wt

    source_module = _get_module("pgh_st")
    payload = [
        {
            "next_pickup_date": "01-15-2026",
            "next_recycling_date": "01-22-2026",
            "next_yard_date": "Not yet scheduled",
        }
    ]
    source = source_module.Source(house_number=800, street_name="Negley", zipcode=15232)
    source.retrieve = lambda _source: SimpleNamespace(
        json=lambda: payload, text=json.dumps(payload)
    )
    entries = source.fetch()

    assert [(e.date, e.waste_type) for e in entries] == [
        (date(2026, 1, 15), wt.GENERAL_WASTE),
        (date(2026, 1, 22), wt.RECYCLABLES),
    ]


def test_opencities_parser_skips_entries_missing_next_service_date() -> None:
    records = _oc_parse(
        '<article><h3>General Waste</h3><div class="next-service"></div></article>'
        "<article><h3>Recycling</h3>"
        '<div class="next-service">Tue 02/02/2027</div></article>'
    )

    assert [r["type"] for r in records] == ["Recycling"]


def test_opencities_parser_filters_by_date_precise_class_when_configured() -> None:
    records = _oc_parse(
        '<div class="waste-services-result date-precise"><h3>General Waste</h3>'
        '<div class="next-service">Mon 01/02/2027</div></div>'
        '<div class="waste-services-result"><h3>Recycling</h3>'
        '<div class="next-service">Every fortnight</div></div>',
        require_date_precise=True,
    )

    assert [r["type"] for r in records] == ["General Waste"]


def test_opencities_parser_drops_excluded_type_prefixes() -> None:
    records = _oc_parse(
        "<article><h3>Calendar - GlassZone 8</h3>"
        '<div class="next-service">Mon 01/02/2027</div></article>'
        "<article><h3>General Waste</h3>"
        '<div class="next-service">Tue 02/02/2027</div></article>',
        exclude_type_prefixes=("Calendar",),
    )

    assert [r["type"] for r in records] == ["General Waste"]


@pytest.mark.parametrize(
    ("year", "updated", "expected"),
    [
        (2027, "17-12-2026 12:54", [date(2027, 1, 15), date(2027, 12, 3)]),
        (2026, "09-11-2026 14:47", [date(2026, 1, 15), date(2026, 12, 3)]),
        # an unpublished year is answered with the schedule of 2023
        (2028, "05-12-2023 12:03", None),
    ],
)
def test_sita_schedule_rejects_the_old_schedule_of_an_unpublished_year(
    year, updated, expected
):
    from types import SimpleNamespace

    from waste_collection_schedule.service.SitaSchedule import SitaScheduleParser

    response = SimpleNamespace(
        url=f"https://example.org/index.php?view=daty&rok={year}",  # codespell:ignore daty
        text=(
            'eval({"dane": [{"data_m": "01","data_d": "15","rodzaj": "mix"},'
            '{"data_m": "12","data_d": "3","rodzaj": "mix"},],'
            f'"data_akt": "{updated}"}})'
        ),
    )
    if expected is None:
        with pytest.raises(ValueError, match="2028 schedule is not published"):
            SitaScheduleParser()(response)
    else:
        assert [row["date"] for row in SitaScheduleParser()(response)] == expected


def test_opencities_parser_reads_a_custom_date_format() -> None:
    records = _oc_parse(
        "<article><h3>General Waste</h3>"
        '<div class="next-service">Monday 01 February 2027</div></article>',
        date_format="%A %d %B %Y",
    )

    assert records[0]["date"].isoformat() == "2027-02-01"


def test_opencities_parser_resolves_every_weekday_recurring_text() -> None:
    from datetime import date as _date

    records = _oc_parse(
        "<article><h3>General Waste</h3>"
        '<div class="next-service">Every Monday</div></article>'
    )

    assert len(records) == 1
    assert records[0]["date"].weekday() == 0  # Monday
    assert records[0]["date"] >= _date.today()


def test_opencities_parser_reads_a_date_window_only_when_asked() -> None:
    html = (
        "<article><h3>Verge Collection</h3>"
        '<div class="next-service">5th Oct - 13th Oct.</div>'
        '<div class="note">Verge Collection 2027</div></article>'
    )

    assert _oc_parse(html) == []
    records = _oc_parse(html, approximate_dates=True)
    # The note names one year, so the window is taken in that year even though
    # it may already have passed.
    assert [r["date"].isoformat() for r in records] == ["2027-10-05"]


def test_opencities_parser_reports_a_property_with_no_service_by_argument() -> None:
    module = _opencities_module()
    raw = module.OpenCitiesResult(
        _OpenCitiesResponse(json_data={"success": False}), "street_address", "1 Main St"
    )

    try:
        module.OpenCitiesParser()(raw)
        raise AssertionError("Expected SourceArgumentNotFound")
    except module.SourceArgumentNotFound as err:
        assert err.argument == "street_address"
        assert "'1 Main St'" in err.message


def test_opencities_parser_flags_a_reply_that_is_not_json() -> None:
    module = _opencities_module()
    raw = module.OpenCitiesResult(
        _OpenCitiesResponse(json_error=True, text="<html>blocked</html>"),
        "address",
        "1 Main St",
    )

    try:
        module.OpenCitiesParser()(raw)
        raise AssertionError("Expected ResponseShapeError")
    except module.response_shape.ResponseShapeError:
        pass


def _oc_projection(note, **projection_args):
    from datetime import date as _date

    module = _opencities_module()
    source = _OpenCitiesSource(lambda url, params: None, predict=True)
    records = [{"type": "General Waste", "date": _date(2027, 2, 1), "note": note}]
    result = module.OpenCitiesProjection(**projection_args)(records, source)
    return [r["date"].isoformat() for r in result]


def test_opencities_projection_projects_a_fortnightly_note_over_four_weeks() -> None:
    assert _oc_projection("Collected fortnightly") == ["2027-02-01", "2027-02-15"]


def test_opencities_projection_projects_a_weekly_note_over_four_weeks() -> None:
    assert _oc_projection("Same day each week") == [
        "2027-02-01",
        "2027-02-08",
        "2027-02-15",
        "2027-02-22",
    ]


def test_opencities_projection_reads_collected_weekly_as_weekly() -> None:
    assert _oc_projection("Collected Weekly. Place bin on verge.") == [
        "2027-02-01",
        "2027-02-08",
        "2027-02-15",
        "2027-02-22",
    ]
    # "bi-weekly" is not a weekly cadence
    assert _oc_projection("Collected bi-weekly") == ["2027-02-01"]


def test_opencities_projection_leaves_a_note_without_a_cadence_alone() -> None:
    assert _oc_projection("Place bin on the kerb") == ["2027-02-01"]
    assert _oc_projection(None) == ["2027-02-01"]


def test_opencities_projection_is_off_unless_its_switch_param_is_set() -> None:
    from datetime import date as _date

    module = _opencities_module()
    records = [
        {"type": "General Waste", "date": _date(2027, 2, 1), "note": "fortnightly"}
    ]
    off = _OpenCitiesSource(lambda url, params: None, predict=False)
    on = _OpenCitiesSource(lambda url, params: None, predict=True)
    projection = module.OpenCitiesProjection(when="predict")

    assert len(list(projection(records, off))) == 1
    assert len(list(projection(records, on))) == 2


def test_wm_com_parses_service_date_delay() -> None:
    module = import_module("waste_collection_schedule.service.WasteManagementCalendar")

    result = module._parse_holiday_message(
        "Due to the Thanksgiving holiday, your service on 11/24/2026 will be on "
        "a 1 day delay.",
    )

    assert result == {
        module.datetime.datetime(2026, 11, 24): module.datetime.datetime(2026, 11, 25)
    }

    two_digit_year = module._parse_holiday_message(
        "Due to the Thanksgiving holiday, your service on 11/24/26 will be on "
        "a 1 day delay.",
    )

    assert two_digit_year == {
        module.datetime.datetime(2026, 11, 24): module.datetime.datetime(2026, 11, 25)
    }


def test_wm_com_keeps_no_year_holiday_on_today() -> None:
    from datetime import date as _date

    module = import_module("waste_collection_schedule.service.WasteManagementCalendar")

    result = module._parse_holiday_message(
        "Labor Day is on Monday, September 7th. Weekday collections will "
        "experience a delay of one day.",
        today=_date(2026, 9, 7),
    )

    assert result == {
        module.datetime.datetime(2026, 9, day): module.datetime.datetime(
            2026, 9, day + 1
        )
        for day in range(7, 12)
    }


def test_wm_com_keeps_recent_no_year_holiday_in_current_year() -> None:
    from datetime import date as _date

    module = import_module("waste_collection_schedule.service.WasteManagementCalendar")

    result = module._parse_holiday_message(
        "Labor Day is on Monday, September 7th. Weekday collections will "
        "experience a delay of one day.",
        today=_date(2026, 9, 8),
    )

    assert result == {
        module.datetime.datetime(2026, 9, day): module.datetime.datetime(
            2026, 9, day + 1
        )
        for day in range(7, 12)
    }


def test_wm_com_rolls_stale_no_year_holiday_into_next_year() -> None:
    from datetime import date as _date

    module = import_module("waste_collection_schedule.service.WasteManagementCalendar")

    # Once the delayed collection week has fully passed, a year-less notice
    # refers to next year's occurrence rather than the one just gone.
    result = module._parse_holiday_message(
        "Labor Day is on Monday, September 7th. Weekday collections will "
        "experience a delay of one day.",
        today=_date(2026, 9, 20),
    )

    assert result == {
        module.datetime.datetime(2027, 9, day): module.datetime.datetime(
            2027, 9, day + 1
        )
        for day in range(7, 11)
    }


def test_wm_com_parses_weekday_collection_delays() -> None:
    module = import_module("waste_collection_schedule.service.WasteManagementCalendar")

    labor_day = module._parse_holiday_message(
        "Residential: Labor Day is on Monday, September 7th, 2026, and we will be "
        "closed. Weekday collections will experience a delay of one day. "
        "Commercial: Labor Day is on Monday, September 7th, 2026, and we will be "
        "closed. Weekday collections may experience a delay of up to one day.",
    )
    assert labor_day == {
        module.datetime.datetime(2026, 9, day): module.datetime.datetime(
            2026, 9, day + 1
        )
        for day in range(7, 12)
    }

    thanksgiving = module._parse_holiday_message(
        "Thanksgiving is on Thursday, November 26th, 2026. Weekday collections "
        "will experience a delay of one day.",
    )
    assert thanksgiving == {
        module.datetime.datetime(2026, 11, 26): module.datetime.datetime(2026, 11, 27),
        module.datetime.datetime(2026, 11, 27): module.datetime.datetime(2026, 11, 28),
    }


def test_wm_com_anchors_weekend_holiday_to_observed_weekday() -> None:
    module = import_module("waste_collection_schedule.service.WasteManagementCalendar")

    # 2026-11-01 is a Sunday, observed on Monday the 2nd: the whole of that
    # week's weekday collections shift.
    sunday = module._parse_holiday_message(
        "The holiday is on Sunday, November 1st, 2026. Weekday collections "
        "will experience a delay of one day.",
    )
    assert sunday == {
        module.datetime.datetime(2026, 11, day): module.datetime.datetime(
            2026, 11, day + 1
        )
        for day in range(2, 7)
    }

    # 2026-11-07 is a Saturday, observed on Friday the 6th: only that Friday
    # is left in the week, so it is the only collection that shifts.
    saturday = module._parse_holiday_message(
        "The holiday is on Saturday, November 7th, 2026. Weekday collections "
        "will experience a delay of one day.",
    )
    assert saturday == {
        module.datetime.datetime(2026, 11, 6): module.datetime.datetime(2026, 11, 7)
    }


def test_wm_com_parses_delay_length_after_the_word_delay() -> None:
    module = import_module("waste_collection_schedule.service.WasteManagementCalendar")

    numeric_after = module._parse_holiday_message(
        "Due to the holiday, your service on 11/24/2026 will be on a delay of 2 days.",
    )
    assert numeric_after == {
        module.datetime.datetime(2026, 11, 24): module.datetime.datetime(2026, 11, 26)
    }

    spelled_out = module._parse_holiday_message(
        "Due to the holiday, your service on 11/24/2026 will experience a "
        "delay of two days.",
    )
    assert spelled_out == numeric_after

    up_to = module._parse_holiday_message(
        "Due to the holiday, your service on 11/24/2026 may be on a delay of "
        "up to 3 days.",
    )
    assert up_to == {
        module.datetime.datetime(2026, 11, 24): module.datetime.datetime(2026, 11, 27)
    }

    # The original "<n> day delay" ordering must keep working.
    numeric_before = module._parse_holiday_message(
        "Due to the holiday, your service on 11/24/2026 will be on a 2 day delay.",
    )
    assert numeric_before == numeric_after

    # A notice with no delay length at all still yields no adjustment.
    assert (
        module._parse_holiday_message(
            "Due to the holiday, your service on 11/24/2026 may be affected.",
        )
        == {}
    )


def _wm_source(get: Any) -> Any:
    source_cls = import_module("waste_collection_schedule.source.wm_com").Source
    source = source_cls(**source_cls.TEST_CASES["Example Address"])
    source._session = MagicMock(get=get)
    return source


def _wm_response(status: int, body: dict | None = None) -> MagicMock:
    response = MagicMock(status_code=status, content=b"{}")
    response.json.return_value = body
    if status >= 400:
        response.raise_for_status.side_effect = RuntimeError(status)
    return response


def test_wm_com_repeats_every_request_after_a_gateway_error(monkeypatch) -> None:
    """WM answers 502/503/504 under load, which must not fail the whole fetch."""
    monkeypatch.setattr("time.sleep", lambda _: None)
    bodies = {
        "account/search": {"accounts": [{"ezpayId": "a"}]},
        "account/a/services": {"services": [{"serviceId": "1"}]},
        "account/a/services/1/pickupinfo": {},
        "holidays": {},
    }
    failed = set()

    def get(url: str, **_: Any) -> MagicMock:
        path = url.removeprefix("https://rest-api.wm.com/")
        if path not in failed:
            failed.add(path)
            return _wm_response(504)
        return _wm_response(200, bodies[path])

    source = _wm_source(get)
    source.retrieve(source)
    assert failed == set(bodies)


@pytest.mark.parametrize("status,requests", [(504, 4), (403, 1)])
def test_wm_com_reports_an_error_that_lasts(monkeypatch, status, requests) -> None:
    monkeypatch.setattr("time.sleep", lambda _: None)
    get = MagicMock(return_value=_wm_response(status))

    source = _wm_source(get)
    with pytest.raises(RuntimeError):
        source.retrieve(source)
    assert get.call_count == requests


# Zone names as Junker publishes them for CIDIU towns, including the shapes that
# are not a plain "street + range": dedicated single-number zones, parity-only
# zones and streets whose name contains "da" or a number.
_CIDIU_ZONES = [
    ("VIA CONDOVE da civico 2 a civico 124 e da civico 1 a civico 123", 1),
    ("CORSO SUSA da 1 a 15", 2),
    ("CORSO SUSA pari da 2 a 314 dispari da 17 a 315", 3),
    ("Viale Antonio Gramsci", 4),
    ("VIA ROMA da civico 1 a civico 99 (tranne civico 51)", 5),
    ("VIA ROMA da civico 51 a civico 51", 6),
    ("Viale Bruno Radich", 7),
    ("Viale Bruno Radich 11", 8),
    ("Via Ettore Montanaro 17", 9),
    ("Via Ettore Montanaro 20", 10),
    ("Via Pietro Micca da civico 1 a civico 32", 11),
    ("Via Pietro Micca 33", 12),
    ("Via Torino civici pari", 13),
    ("Via Torino civici dispari", 14),
    ("VIA LEONARDO DA VINCI", 15),
    ("Piazza 66 Martiri", 16),
]


def _cidiu_zone(street, number):
    from waste_collection_schedule.service.junker_street import find_zone

    return {i: n for n, i in _CIDIU_ZONES}[find_zone(street, number, _CIDIU_ZONES)]


def test_cidiu_it_matches_zone_by_range_parity_and_exception() -> None:
    assert _cidiu_zone("via condove", 2).startswith("VIA CONDOVE")
    assert _cidiu_zone("CORSO SUSA", 7) == "CORSO SUSA da 1 a 15"
    assert _cidiu_zone("CORSO SUSA", 124).startswith("CORSO SUSA pari")
    assert _cidiu_zone("CORSO SUSA", "17").startswith("CORSO SUSA pari")
    assert _cidiu_zone("VIA ROMA", 50).startswith("VIA ROMA da civico 1")
    assert _cidiu_zone("VIA ROMA", 51) == "VIA ROMA da civico 51 a civico 51"
    # Junker spells the street out where the old calendar abbreviated it.
    assert _cidiu_zone("VIALE GRAMSCI", "18") == "Viale Antonio Gramsci"


def test_cidiu_it_prefers_the_most_specific_zone() -> None:
    assert _cidiu_zone("Viale Bruno Radich", 11) == "Viale Bruno Radich 11"
    assert _cidiu_zone("Viale Bruno Radich", 5) == "Viale Bruno Radich"
    assert _cidiu_zone("Via Ettore Montanaro", 17) == "Via Ettore Montanaro 17"
    assert _cidiu_zone("Via Ettore Montanaro", 20) == "Via Ettore Montanaro 20"
    assert _cidiu_zone("Via Pietro Micca", 33) == "Via Pietro Micca 33"
    assert _cidiu_zone("Via Pietro Micca", 5).startswith("Via Pietro Micca da")


def test_cidiu_it_handles_parity_only_zones_and_street_names_with_da() -> None:
    assert _cidiu_zone("Via Torino", 4) == "Via Torino civici pari"
    assert _cidiu_zone("Via Torino", 5) == "Via Torino civici dispari"
    assert _cidiu_zone("Via Leonardo da Vinci", 3) == "VIA LEONARDO DA VINCI"
    assert _cidiu_zone("Piazza 66 Martiri", 1) == "Piazza 66 Martiri"


def test_cidiu_it_reports_unmatched_addresses() -> None:
    from waste_collection_schedule.exceptions import (
        SourceArgAmbiguousWithSuggestions,
        SourceArgumentNotFoundWithSuggestions,
    )
    from waste_collection_schedule.service.junker_street import find_zone

    with pytest.raises(SourceArgumentNotFoundWithSuggestions):
        _cidiu_zone("VIA INESISTENTE", 1)
    with pytest.raises(SourceArgumentNotFoundWithSuggestions):
        _cidiu_zone("CORSO SUSA", 400)
    with pytest.raises(SourceArgAmbiguousWithSuggestions):
        find_zone(
            "VIA VERDI", 7, [("VIA VERDI da 1 a 10", 1), ("VIA VERDI da 5 a 15", 2)]
        )


def test_tommekalender_parser_uses_upstream_year_across_new_year() -> None:
    from datetime import date
    from types import SimpleNamespace

    from waste_collection_schedule.service.Tommekalender import TommekalenderParser

    response = SimpleNamespace(
        text=(
            '<tbody data-month="12-2026">'
            '<tr class="waste-calendar__item"><td>30.12 - onsdag</td>'
            '<td><img title="Restavfall"></td></tr></tbody>'
            '<tbody data-month="1-2027">'
            '<tr class="waste-calendar__item"><td>06.01 - onsdag</td>'
            '<td><img title="Papp/papir"></td></tr></tbody>'
        ),
        raise_for_status=lambda: None,
    )

    assert TommekalenderParser()(response) == [
        (date(2026, 12, 30), "Restavfall"),
        (date(2027, 1, 6), "Papp/papir"),
    ]


def test_date_fields_reads_a_single_record_and_list_values() -> None:
    from datetime import date

    from waste_collection_schedule import date_parsers
    from waste_collection_schedule.preprocessors import DateFields

    preprocess = DateFields(
        fields={"refuse": "Refuse", "garden": "Garden"},
        parse_date=date_parsers.for_format("%Y-%m-%d"),
    )

    assert list(
        preprocess({"refuse": "2026-10-01", "garden": ["2026-10-02", "2026-10-16"]})
    ) == [
        (date(2026, 10, 1), "Refuse"),
        (date(2026, 10, 2), "Garden"),
        (date(2026, 10, 16), "Garden"),
    ]


def test_deduplicate_key_collapses_unhashable_repeats() -> None:
    from waste_collection_schedule.preprocessors import Deduplicate

    jobs = [
        {"id": 1, "day": "2026-10-01", "bin": "BLACK"},
        {"id": 2, "day": "2026-10-01", "bin": "BLACK"},
        {"id": 3, "day": "2026-10-01", "bin": "BLUE"},
    ]

    kept = list(Deduplicate(key=lambda job: (job["day"], job["bin"]))(jobs))

    assert [job["id"] for job in kept] == [1, 3]


@pytest.mark.parametrize("fixed_app_id", [None, "de.abfallplus.ahe"])
def test_abfallplus_retriever_binds_app_without_mutating_source(fixed_app_id):
    from types import SimpleNamespace

    from waste_collection_schedule.service.AppAbfallplusDe import AppAbfallplusRetriever

    params = {"app_id": "generic.app", "city": "Wetter", "hnr": 1}
    source = SimpleNamespace(params=params.copy())
    with patch(
        "waste_collection_schedule.service.AppAbfallplusDe._client_from_params"
    ) as factory:
        client = factory.return_value
        response = AppAbfallplusRetriever(app_id=fixed_app_id)(source)

    factory.assert_called_once_with({**params, "app_id": fixed_app_id or "generic.app"})
    assert source.params == params
    assert source._appabfallplus_client is client
    assert response is client.walk_to_struktur.return_value


def test_doncaster_gov_uk_picks_address_and_parses_collections() -> None:
    module = _get_module("doncaster_gov_uk")
    from waste_collection_schedule.exceptions import (
        SourceArgAmbiguousWithSuggestions,
        SourceArgumentNotFound,
        SourceArgumentNotFoundWithSuggestions,
    )

    class _Response:
        def __init__(self, payload) -> None:
            self._payload = payload

        def json(self):
            return {"data": self._payload}

    form = module._form(
        _Response(
            '<form class="page_widget_group" data-submit_destination='
            '"/w/webpage/bin-query?webpage_subpage_id=PAG1&amp;webpage_token=abc">'
            '<input type="hidden" name="form_check" value="check1" />'
            '<label for="field_prop">Property Number or Name</label>'
            '<input name="field_prop" id="field_prop" />'
            '<label for="field_pc">Postcode</label>'
            '<input name="field_pc" id="field_pc" />'
            '<input type="submit" name="field_btn" value="Search" />'
            "</form>"
        )
    )
    assert form["action"] == (
        module._BASE_URL
        + "/w/webpage/bin-query?webpage_subpage_id=PAG1&webpage_token=abc"
    )
    # The boxes are found by their labels and the postcode is normalised.
    assert module._postcode("dn11aa") == "DN1 1AA"
    data = module._search_data(form, module._postcode("dn11aa"), "")
    assert data == {
        "form_check": "check1",
        "field_btn": "Search",
        "field_pc": "DN1 1AA",
        "field_prop": "",
    }

    results = module._results(
        _Response(
            '<a href="/w/webpage/address-collections?id=10&amp;auth=a" '
            'aria-label="View collection details, 10 High Street Doncaster DN1 1AA">x</a>'
            '<a href="/w/webpage/address-collections?id=1&amp;auth=b" '
            'aria-label="View collection details, 1 High Street Doncaster DN1 1AA">x</a>'
            '<a href="/w/webpage/address-collections?id=20&amp;auth=c" '
            'aria-label="View collection details, Rose Cottage, High Street Doncaster DN1 1AA">x</a>'
            '<a href="/w/webpage/address-collections?id=31&amp;auth=d" '
            'aria-label="View collection details, Flat 1, 5 High Street Doncaster DN1 1AA">x</a>'
            '<a href="/w/webpage/address-collections?id=32&amp;auth=e" '
            'aria-label="View collection details, Flat 2, 5 High Street Doncaster DN1 1AA">x</a>'
            "<li><a>Results 1-5 of 5 found</a></li>"
        )
    )
    assert results["total"] == 5 and len(results["addresses"]) == 5

    def link(address: str, filtered=None) -> str:
        return module._collection_link((None, form, results, None, filtered), address)

    # "1" must pick "1 High Street", not "10 High Street".
    assert link("1") == "/w/webpage/address-collections?id=1&auth=b"
    # House names work with different case and with or without commas.
    assert link("rose cottage").endswith("id=20&auth=c")
    assert link("flat 1 5 high street").endswith("id=31&auth=d")
    # An address matching several properties lists them instead of guessing.
    with pytest.raises(SourceArgAmbiguousWithSuggestions):
        link("Flat")
    # An address that matches nothing lists the properties of the postcode.
    with pytest.raises(SourceArgumentNotFoundWithSuggestions):
        link("High")

    # A search filtered by name replaces the first page when it found something,
    # and the first page is used when it found nothing.
    filtered = {"addresses": [("Flat 1, 5 High Street", "/x?id=99")], "total": 1}
    assert link("Flat 1, 5 High Street", filtered) == "/x?id=99"
    empty = {"addresses": [], "total": 0}
    assert link("Flat 1, 5 High Street", empty).endswith("id=31&auth=d")
    with pytest.raises(SourceArgumentNotFoundWithSuggestions):
        link("Flat 999, Tower", empty)

    # More properties than one page holds trigger the name search.
    assert module._too_many(None, form, {"addresses": [("a", "b")], "total": 40})
    assert not module._too_many(None, form, results)

    # A postcode with no properties is reported against the postcode.
    with pytest.raises(SourceArgumentNotFound):
        module._first_search(
            _Response("<li><a>Results 1-0 of 0 found</a></li>"), postcode="DN1 1AA"
        )

    # The collection page carries its events as JSON in an attribute.
    params = (
        '{"template_data":{"events":['
        '{"id":1,"title":"Refuse","date":"2026-10-15"},'
        '{"id":2,"title":"Recycling","date":"2026-10-08"},'
        '{"id":3,"title":"Green Garden Waste Collection Service","date":"2026-10-22"}'
        "]}}"
    )
    events = module.Source.parse(_Response(f"<div data-params='{params}'></div>"))
    assert [(e["date"], e["title"]) for e in events] == [
        ("2026-10-15", "Refuse"),
        ("2026-10-08", "Recycling"),
        ("2026-10-22", "Green Garden Waste Collection Service"),
    ]


def test_aregion_district_accepts_one_name_semicolons_or_a_list() -> None:
    from waste_collection_schedule.service.A_region_ch import _requested_districts

    assert _requested_districts(None) is None
    assert _requested_districts("Unteres Stadtgebiet") == ["Unteres Stadtgebiet"]
    # District names contain commas, so only semicolons separate them.
    assert _requested_districts(
        "Papier und Karton Bronschhofen, Maugwil; Metall Wil Nord ;"
    ) == ["Papier und Karton Bronschhofen, Maugwil", "Metall Wil Nord"]
    assert _requested_districts(["Bioabfuhr Wil Nord", " Metall Wil Nord "]) == [
        "Bioabfuhr Wil Nord",
        "Metall Wil Nord",
    ]
    assert _requested_districts(" ; ") is None


def test_aregion_labels_events_by_their_tour() -> None:
    from waste_collection_schedule.service.A_region_ch import _tour_label

    assert _tour_label("Kehrichtsammlung Wil Nord", "Kehrichtsammlung ") == (
        "Kehrichtsammlung"
    )
    assert (
        _tour_label("Hauskehricht: Unteres Stadtgebiet", "Hauskehricht, Sperrgut")
        == "Hauskehricht, Sperrgut"
    )
    # A SUMMARY unrelated to its tour stays as printed.
    assert _tour_label("Grünabfuhr", "Häckseldienst") == "Grünabfuhr"
    assert _tour_label("Altmetall", "Altmetall") == "Altmetall"


def _aregion_site(pages: dict[str, str]):
    class Response:
        def __init__(self, text):
            self.text = text

        def raise_for_status(self):
            pass

    class Session:
        def __init__(self):
            self.requested: list[str] = []

        def get(self, url, **_):
            self.requested.append(url)
            return Response(pages[url.replace("https://zab.citymobile.ch", "")])

    return Session()


def _aregion_tile(href: str, title: str) -> str:
    return (
        f'<a href="{href}"><div class="badgeIcon"></div>'
        f'<div class="title">{title}</div></a>'
    )


_AREGION_ICS = "BEGIN:VCALENDAR\nEND:VCALENDAR\n"


def _aregion_pages() -> dict[str, str]:
    return {
        "/region": _aregion_tile("/t1?apparentid=1", "Kehrichtsammlung")
        + _aregion_tile("/t2?apparentid=1", "Papier und Karton"),
        "/t1?apparentid=1": _aregion_tile("/d1?apparentid=2", "Kehrichtsammlung Nord")
        + _aregion_tile("/d2?apparentid=2", "Kehrichtsammlung Süd"),
        "/t2?apparentid=1": _aregion_tile("/d3?apparentid=2", "Papier Nord, Ost")
        + _aregion_tile("/d4?apparentid=2", "Papier Süd"),
        **{
            f"/d{n}?apparentid=2": f'<a href="webcal://zab.citymobile.ch/ical.php?{n}">x</a>'
            for n in range(1, 5)
        },
        **{f"/ical.php?{n}": f"{_AREGION_ICS}{n}" for n in range(1, 5)},
    }


def _aregion_fetch(district):
    from waste_collection_schedule.service.A_region_ch import ARegionRetriever

    session = _aregion_site(_aregion_pages())
    session.requested = []
    source = MagicMock(session=session, params={"m": "W", "district": district})
    retriever = ARegionRetriever(
        service="zab", municipalities={"W": "/region"}, municipality="m"
    )
    return retriever(source), session.requested


def test_aregion_reads_one_requested_district_per_tour() -> None:
    calendars, _ = _aregion_fetch("Kehrichtsammlung Süd; Papier Nord, Ost")
    assert [(c.tour, c.ics[-1]) for c in calendars] == [
        ("Kehrichtsammlung", "2"),
        ("Papier und Karton", "3"),
    ]
    # A tour none of whose districts was asked for is left out.
    calendars, _ = _aregion_fetch(["Papier Süd"])
    assert [(c.tour, c.ics[-1]) for c in calendars] == [("Papier und Karton", "4")]


def test_aregion_reports_the_districts_of_all_tours() -> None:
    from waste_collection_schedule.exceptions import (
        SourceArgumentNotFoundWithSuggestions,
        SourceArgumentRequiredWithSuggestions,
    )

    everything = [
        "Kehrichtsammlung Nord",
        "Kehrichtsammlung Süd",
        "Papier Nord, Ost",
        "Papier Süd",
    ]
    with pytest.raises(SourceArgumentRequiredWithSuggestions) as required:
        _aregion_fetch(None)
    assert required.value.suggestions == everything
    with pytest.raises(SourceArgumentNotFoundWithSuggestions) as missing:
        _aregion_fetch("Kehrichtsammlung Nord; Papier West")
    assert missing.value.suggestions == everything
    assert "Papier West" in str(missing.value)


def test_aregion_warns_about_a_tour_none_of_whose_districts_was_requested(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level("WARNING"):
        _aregion_fetch("Kehrichtsammlung Nord")
    skipped = [r.getMessage() for r in caplog.records if "skipped" in r.getMessage()]
    assert len(skipped) == 1
    assert "Papier" in skipped[0]
    assert "Papier Nord, Ost; Papier Süd" in skipped[0]


def test_aregion_keeps_only_the_tours_of_the_chosen_sector() -> None:
    from waste_collection_schedule.exceptions import (
        SourceArgumentNotFoundWithSuggestions,
        SourceArgumentRequiredWithSuggestions,
    )
    from waste_collection_schedule.service.A_region_ch import ARegionRetriever

    retriever = ARegionRetriever(
        service="gaf",
        municipalities={"R": "/region"},
        sectors={"R": {"A": r"\bSektor A\b", "B": r"\bSektor B\b"}},
    )
    tours = {
        "Kehrichtsammlung Sektor A": "/a",
        "Kehrichtsammlung Sektor B & Augarten": "/b",
        "Grünguttour Alle Sektoren": "/g",
        "Papiersammlung": "/p",
    }

    def kept(municipality, requested):
        return list(retriever._select_sector(tours, municipality, requested)[0])

    assert kept("R", ["A"]) == [
        "Kehrichtsammlung Sektor A",
        "Grünguttour Alle Sektoren",
        "Papiersammlung",
    ]
    assert kept("R", ["B"]) == [
        "Kehrichtsammlung Sektor B & Augarten",
        "Grünguttour Alle Sektoren",
        "Papiersammlung",
    ]
    # Both sectors asked for: both tours, the shared ones once.
    assert len(kept("R", ["A", "B"])) == 4
    # A municipality without sectors is untouched, and needs no district.
    assert kept("Other", None) == list(tours)
    with pytest.raises(SourceArgumentRequiredWithSuggestions) as required:
        kept("R", None)
    assert required.value.suggestions == ["A", "B"]
    with pytest.raises(SourceArgumentNotFoundWithSuggestions) as missing:
        kept("R", ["C"])
    assert missing.value.suggestions == ["A", "B"]
    # The sector names are used up; other names go on to the district matching.
    assert retriever._select_sector(tours, "R", ["A"])[1] is None
    assert retriever._select_sector(tours, "R", ["A", "Ost"])[1] == ["Ost"]
    assert retriever._select_sector(tours, "Other", ["Ost"])[1] == ["Ost"]


def test_aregion_maps_a_known_tour_name_followed_by_a_place() -> None:
    from waste_collection_schedule.service.A_region_ch import _known_label

    assert _known_label("Schredderdienst Liebefeld") == "Schredderdienst"
    assert (
        _known_label("Schredderdienst Köniz (nur Ortsteil Köniz)") == "Schredderdienst"
    )
    assert _known_label("Metall Sirnach/Wiezikon/Busswil") == "Metall"
    # The longest known name wins: "Papier und Karton", not a shorter one.
    assert _known_label("Papier und Karton Wil Nord") == "Papier und Karton"
    # Word boundary only: no substring or mid-word matches.
    assert _known_label("Metallware Wil") == "Metallware Wil"
    assert _known_label("Altes Metall Wil") == "Altes Metall Wil"
    # Exact and unknown labels are untouched.
    assert _known_label("Grüntour") == "Grüntour"
    assert _known_label("Kompostplatz Schönenberg") == "Kompostplatz"
    assert _known_label("Sammelstelle Schönenberg") == "Sammelstelle Schönenberg"


def test_aregion_drops_cancelled_and_replaced_holiday_dates() -> None:
    import datetime

    from bs4 import BeautifulSoup
    from waste_collection_schedule.service.A_region_ch import (
        ARegionIcsParser,
        TourCalendar,
        _cancelled_dates,
    )

    html = """
    <div class='elementEventDates'>
      <div class='theRow'>
        <span class='theDate'>27. Mär 2027, 07:00 </span>
        <div class='exceptionNoteText'>Magden: Ersatzsammlung für Ostermontag, 29.03.2027 findet am Samstag, 27.03.2027 statt.</div>
      </div>
      <div class='theRow'>
        <span class='theDate'>29. Mär 2027, 07:00 </span>
        <div class='exceptionNoteText'>Magden: Ersatzsammlung für Ostermontag, 29.03.2027 findet am Samstag, 27.03.2027 statt.</div>
      </div>
      <div class='theRow'>
        <span class='theDate'>01. Nov 2027, 07:00 </span>
        <div class='exceptionNoteText'>Magden: die Sammlung vom 01.11.2027 entfällt.</div>
      </div>
      <div class='theRow'>
        <span class='theDate'>02. Nov 2027, 07:00 </span>
        <div class='exceptionNoteText'>Magden: Ersatzsammlung für Pfingstmontag, 17.05.2027 findet am Dienstag, 18.05.2027 statt.</div>
      </div>
      <div class='theRow'>
        <span class='theDate'>25. Dez 2026, 07:00 </span>
        <div class='exceptionNoteText'>Arisdorf: Die Grüngutsammlung für den Weihnachtstag entfällt.</div>
      </div>
      <div class='theRow'>
        <span class='theDate'>25. Dez 2027, 07:00 </span>
        <div class='exceptionNoteText'>Hellikon: Die Ersatzsammlung für Weihnachten, Freitag, 25.12.12.2027 findet am Donnerstag, 24.12.2027 statt.</div>
      </div>
      <div class='theRow'>
        <span class='theDate'>24. Dez 2027, 07:00 </span>
        <div class='exceptionNoteText'>Hellikon: Die Ersatzsammlung für Weihnachten, Freitag, 25.12.12.2027 findet am Donnerstag, 24.12.2027 statt.</div>
      </div>
    </div>
    """
    cancelled = _cancelled_dates(BeautifulSoup(html, "html.parser"))
    assert cancelled == frozenset(
        {
            datetime.date(2027, 3, 29),
            datetime.date(2027, 11, 1),
            datetime.date(2026, 12, 25),
            datetime.date(2027, 12, 25),
        }
    )

    ics = "\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "BEGIN:VEVENT",
            "SUMMARY:Grüntour",
            "DTSTART:20270327T070000",
            "DTEND:20270327T073000",
            "END:VEVENT",
            "BEGIN:VEVENT",
            "SUMMARY:Grüntour",
            "DTSTART:20270329T070000",
            "DTEND:20270329T073000",
            "END:VEVENT",
            "BEGIN:VEVENT",
            "SUMMARY:Grüntour",
            "DTSTART:20271101T070000",
            "DTEND:20271101T073000",
            "END:VEVENT",
            "END:VCALENDAR",
        ]
    )
    rows = ARegionIcsParser()([TourCalendar("Grüntour", ics, cancelled)])
    assert rows == [(datetime.date(2027, 3, 27), "Grüntour")]


def test_gaf_fricktal_merges_same_day_garden_waste_and_carries_raw_labels() -> None:
    import datetime

    from waste_collection_schedule.collection_aggregator import CollectionAggregator
    from waste_collection_schedule.source.gaf_fricktal_ch import Source as GafSource
    from waste_collection_schedule.source_shell import SourceShell

    assert GafSource.IGNORE_DUPLICATES_DEFAULT is True

    class _StubGaf(GafSource):
        def fetch(self):
            return [
                self.transform((datetime.date(2099, 1, 4), "Grüntour")),
                self.transform((datetime.date(2099, 1, 4), "Weihnachtsbäume")),
                self.transform((datetime.date(2099, 1, 11), "Grüntour")),
            ]

    shell = SourceShell(
        source=_StubGaf(municipality="Magden"),
        title="GAF Fricktal",
        description="",
        url=None,
        calendar_title=None,
        unique_id="gaf-test",
        day_offset=0,
        customize={},
        ignore_duplicates=GafSource.IGNORE_DUPLICATES_DEFAULT,
    )
    shell.fetch()
    # Calendar merges same-day Grüntour + Weihnachtsbäume into one GARDEN_WASTE event
    # with both provider labels preserved in the description.
    aggregator = CollectionAggregator([shell])
    jan4 = [e for e in aggregator.get_upcoming() if e.date == datetime.date(2099, 1, 4)]
    assert len(jan4) == 1
    assert jan4[0].waste_type.id == "garden_waste"
    assert jan4[0].description == "Grüntour, Weihnachtsbäume"

    # Sensors still see Weihnachtsbäume as a distinct bin via original_label.
    trees = aggregator.get_upcoming(include_types=["Weihnachtsbäume"])
    assert [(c.date, c.original_label) for c in trees] == [
        (datetime.date(2099, 1, 4), "Weihnachtsbäume")
    ]


@pytest.mark.parametrize("lookup_status", [200, 500])
@pytest.mark.parametrize(
    "address",
    [
        "Bragernes Torg 13, Lier",
        "Bragernes Torg 13, 3414 Drammen",
        "Lierstranda 78 C, 3414 Lierstranda",
        "Lierstranda 78",
    ],
)
def test_rfd_calendar_fallback_rejects_mismatched_address(
    address: str, lookup_status: int
) -> None:
    from curl_cffi.requests import Response
    from waste_collection_schedule.exceptions import (
        SourceArgumentNotFoundWithSuggestions,
    )
    from waste_collection_schedule.service.RfdCalendar import _CalendarClient

    class _SearchResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "suggestions": [
                    {
                        "street": "Bragernes Torg",
                        "number": "13",
                        "postalCode": "3017",
                        "city": "Drammen",
                        "label": "Bragernes Torg 13, 3017 Drammen",
                        "url": "?gate=Bragernes%20Torg&nr=13&postnr=3017",
                    },
                    {
                        "street": "Lierstranda",
                        "number": "78 A",
                        "postalCode": "3414",
                        "city": "Lierstranda",
                        "label": "Lierstranda 78 A, 3414 Lierstranda",
                        "url": "?gate=Lierstranda&nr=78A&postnr=3414",
                    },
                ]
            }

    client = _CalendarClient(address)
    lookup = Response()
    lookup.status_code = lookup_status
    if lookup_status == 200:
        lookup.content = b'{"addresses": []}'
    client._session = MagicMock()
    client._session.get.side_effect = [lookup, _SearchResponse()]
    with pytest.raises(SourceArgumentNotFoundWithSuggestions):
        client.retrieve()
    assert client._session.get.call_count == 2


@pytest.mark.parametrize("lookup_status", [200, 500])
@pytest.mark.parametrize(
    ("address", "result_number", "expected_query"),
    [
        (
            "Lierstranda 112 A og B, 3414 Lierstranda",
            "112 A og B",
            "Lierstranda 112a og b",
        ),
        ("Lierstranda 112, 3414 Drammen", "112", "Lierstranda 112"),
        (
            "Lierstranda 1 og 2 v/teknisk etat, 3414 Lierstranda",
            "1 og 2 v/teknisk etat",
            "Lierstranda 1 og 2 v/teknisk etat",
        ),
        (
            "Lierstranda 8 - Vektergården, 3414 Lierstranda",
            "8 - Vektergården",
            "Lierstranda 8 - vektergården",
        ),
        (
            "Lierstranda 25 B, C, 3414 Lierstranda",
            "25 B, C",
            "Lierstranda 25b",
        ),
        (
            "Lierstranda 34 og 40, 3414 Lierstranda",
            "34 og 40",
            "Lierstranda 34 og 40",
        ),
    ],
)
def test_rfd_calendar_fallback_matches_number_and_prefers_postcode(
    address: str, result_number: str, expected_query: str, lookup_status: int
) -> None:
    from curl_cffi.requests import Response
    from waste_collection_schedule.service.RfdCalendar import (
        SEARCH_URL,
        _CalendarClient,
    )

    class _SearchResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "suggestions": [
                    {
                        "street": "Lierstranda",
                        "number": result_number,
                        "postalCode": "3414",
                        "city": "Lierstranda",
                        "label": f"Lierstranda {result_number}, 3414 Lierstranda",
                        "url": f"?gate=Lierstranda&nr={result_number}&postnr=3414",
                    }
                ]
            }

    class _PrintResponse:
        text = (
            '<ul class="navigationlist--pickup">'
            '<li class="navigationlist__item--title">Restavfall</li>'
            '<li class="navigationlist__item--pickup">7. desember 2026</li>'
            "</ul>"
        )

        def raise_for_status(self):
            return None

    client = _CalendarClient(address)
    lookup = Response()
    lookup.status_code = lookup_status
    if lookup_status == 200:
        lookup.content = b'{"addresses": []}'
    client._session = MagicMock()
    client._session.get.side_effect = [lookup, _SearchResponse(), _PrintResponse()]

    mode, raw = client.retrieve()
    assert mode == "html"
    entries = client.parse((mode, raw))

    assert [entry["type"] for entry in entries] == ["Restavfall"]
    search_call = client._session.get.call_args_list[1]
    assert search_call.args == (SEARCH_URL,)
    assert search_call.kwargs["params"] == {"q": expected_query}


def _hastings_hit(location: str, hit_id: int) -> dict:
    return {
        "id": hit_id,
        "property_location": location,
        "value": f"{location} ({hit_id})",
        "valuation_id": f"v{hit_id}",
        "sufi_id": hit_id,
        "ra_unique_id": hit_id,
    }


def _hastings_parse(day: str):
    from waste_collection_schedule.service.HastingsCollectionCalendar import (
        CalendarParser,
    )

    html = (
        "<table><tr><th>Rubbish collection</th></tr>"
        f"<tr><td>{day}. Every Week - Out by 7:00am</td></tr></table>"
    )
    response = _OpenCitiesResponse(json_data={"success": True, "html": html})
    return CalendarParser()(response, _OpenCitiesSource(None, address="1 Main St"))


@pytest.mark.parametrize(
    ("day", "weekdays"),
    [("THURSDAY", [3]), ("MONDAY/THURSDAY", [0, 3])],
)
def test_hastings_parser_uses_the_collection_weekday(day, weekdays) -> None:
    schedules = _hastings_parse(day)

    assert [schedule.start.weekday() for schedule in schedules] == weekdays


def test_hastings_parser_rejects_an_unknown_day_name() -> None:
    with pytest.raises(ValueError, match="Unknown collection day: SOMEDAY"):
        _hastings_parse("SOMEDAY")


def _hastings_retrieve(address: str, *locations: str) -> _OpenCitiesSource:
    from waste_collection_schedule.service.HastingsCollectionCalendar import (
        CalendarRetriever,
    )

    hits = [_hastings_hit(location, i) for i, location in enumerate(locations, 1)]

    def responder(url, params):
        if "do_search" in url:
            return _OpenCitiesResponse(json_data=hits)
        return _OpenCitiesResponse(json_data={"success": True, "html": "<table/>"})

    source = _OpenCitiesSource(responder, address=address)
    CalendarRetriever()(source)
    return source


def test_hastings_retriever_selects_exact_address_among_multiple_results() -> None:
    source = _hastings_retrieve(
        "200  heretaunga street east",
        "1200 Heretaunga Street East HASTINGS 4122",
        "200 Heretaunga Street East HASTINGS 4122",
    )

    assert source.session.calls[-1][1] == {"v": "v2", "s": 2, "r": 2}


def test_hastings_retriever_raises_ambiguous_without_a_single_exact_match() -> None:
    from waste_collection_schedule.exceptions import (
        SourceArgAmbiguousWithSuggestions,
    )

    with pytest.raises(SourceArgAmbiguousWithSuggestions) as error:
        _hastings_retrieve(
            "1 Main Street",
            "1 Main Street HASTINGS 4122",
            "1 Main Street HAVELOCK NORTH 4130",
        )

    assert list(error.value.suggestions) == [
        "1 Main Street HASTINGS 4122 (1)",
        "1 Main Street HAVELOCK NORTH 4130 (2)",
    ]


@pytest.mark.parametrize(
    ("address", "locations", "picked"),
    [
        (
            "2 Main Street",
            ("2 Main Street East HASTINGS 4122", "2 Main Street HASTINGS 4122"),
            2,
        ),
        (
            "2 Main Street",
            ("12 Main Street HAVELOCK NORTH 4130", "2 Main Street HAVELOCK NORTH 4130"),
            2,
        ),
        (
            "2 Main Street",
            ("12 Main Street 4122", "2 Main Street 4122"),
            2,
        ),
        (
            "2 main street hastings 4122",
            ("12 Main Street HASTINGS 4122", "2 Main Street HASTINGS 4122"),
            2,
        ),
    ],
    ids=["street qualifier", "multi-word town", "no town", "full location"],
)
def test_hastings_retriever_matches_the_whole_street_address(
    address, locations, picked
) -> None:
    source = _hastings_retrieve(address, *locations)

    assert source.session.calls[-1][1] == {"v": f"v{picked}", "s": picked, "r": picked}


def test_hastings_retriever_does_not_pick_a_qualified_street() -> None:
    from waste_collection_schedule.exceptions import (
        SourceArgAmbiguousWithSuggestions,
    )

    with pytest.raises(SourceArgAmbiguousWithSuggestions):
        _hastings_retrieve(
            "2 Main Street",
            "12 Main Street HASTINGS 4122",
            "2 Main Street East HASTINGS 4122",
        )


# --- WasteCalendarRetriever (bw_wastecalendar TYPO3 plugin) ---

_BW_PAGE = "https://example.invalid/kalender.html"
_BW_Q = "tx_bwwastecalendar_pi1"


class _BwResponse:
    def __init__(self, text: str = "", data: Any = None) -> None:
        self.text = text
        self._data = data

    def json(self) -> Any:
        return self._data

    def raise_for_status(self) -> None:
        return None


def _bw_link(label: str, **query: str) -> str:
    args = "&".join(f"{_BW_Q}[{k}]={v}" for k, v in query.items())
    return f'<a href="/kalender.html?{args}&amp;cHash=x">{label}</a>'


def _bw_page(*links: str) -> str:
    return f"<html><body>{''.join(links)}</body></html>"


_BW_FORM = (
    "<html><body><form name='demand' action='/kalender.html?post=1'>"
    "<input name='__trustedProperties' value='tp'>"
    "</form></body></html>"
)


def _bw_street_link(name: str) -> str:
    return _bw_link(
        name, action="street", controller="Calendar", **{"demand][streetname": name}
    )


def _bw_number_link(label: str, ident: str) -> str:
    return _bw_link(label, action="list", controller="Calendar", streetname=ident)


def _bw_feed_link(ident: str) -> str:
    return _bw_link(
        "für 2026 als iCal", action="ics", controller="Calendar", streetname=ident
    )


class _BwSession:
    def __init__(self, autocomplete: list[str], results: str, pages: dict[str, str]):
        self.autocomplete = autocomplete
        self.results = results
        self.pages = pages
        self.requests: list[str] = []

    def get(self, url, params=None, headers=None):
        self.requests.append(f"GET {url}")
        if params and "term" in params:
            return _BwResponse(data=self.autocomplete)
        if url == _BW_PAGE:
            return _BwResponse(_BW_FORM)
        return _BwResponse(self.pages[url])

    def post(self, url, data=None, headers=None):
        self.requests.append(f"POST {url}")
        return _BwResponse(self.results)


def _bw_run(session: _BwSession, street: str, house_number: str | None = None):
    from types import SimpleNamespace

    from waste_collection_schedule.service.BwWasteCalendar import (
        WasteCalendarRetriever,
    )

    params = {"street": street}
    if house_number is not None:
        params["house_number"] = house_number
    source = SimpleNamespace(session=session, params=params)
    retriever = WasteCalendarRetriever(
        url=_BW_PAGE,
        base_url="https://example.invalid",
        house_number_argument="house_number",
    )
    return retriever(source)  # type: ignore[arg-type]


def _bw_url(**query: str) -> str:
    args = "&".join(f"{_BW_Q}[{k}]={v}" for k, v in query.items())
    return f"https://example.invalid/kalender.html?{args}&cHash=x"


def _bw_similar_streets_session(followed: str) -> _BwSession:
    names = ["Briller Höhe", "Höhe", "Höhenstraße"]
    results = _bw_page(*[_bw_street_link(n) for n in names])
    pages = {
        _bw_url(action="street", controller="Calendar", **{"demand][streetname": n}): (
            followed
            if n == "Höhe"
            else _bw_page(_bw_number_link("2", "1"))  # a different street's picker
        )
        for n in names
    }
    pages[_bw_url(action="ics", controller="Calendar", streetname="814")] = "ICS"
    return _BwSession(["Höhe"], results, pages)


def test_bw_retriever_feeds_on_first_page_cause_no_extra_request() -> None:
    session = _BwSession(["Höhe"], _bw_page(_bw_feed_link("814")), {})
    session.pages[_bw_url(action="ics", controller="Calendar", streetname="814")] = "I"

    responses = _bw_run(session, "Höhe")

    assert [r.text for r in responses] == ["I"]
    assert not any(
        "action]=street" in r or "action=street" in r for r in session.requests
    )
    assert len(session.requests) == 4  # autocomplete, form, post, one feed


def test_bw_retriever_street_list_follows_only_the_exact_match() -> None:
    session = _bw_similar_streets_session(_bw_page(_bw_feed_link("814")))

    responses = _bw_run(session, "höhe")

    assert [r.text for r in responses] == ["ICS"]
    followed = [r for r in session.requests if "demand][streetname]" in r]
    url = _bw_url(
        action="street", controller="Calendar", **{"demand][streetname": "Höhe"}
    )
    assert followed == [f"GET {url}"]


def test_bw_retriever_street_list_without_exact_match_raises_with_suggestions() -> None:
    from waste_collection_schedule.exceptions import (
        SourceArgumentNotFoundWithSuggestions,
    )

    results = _bw_page(_bw_street_link("Briller Höhe"), _bw_street_link("Höhenstraße"))
    session = _BwSession(["Höhe"], results, {})

    with pytest.raises(SourceArgumentNotFoundWithSuggestions) as error:
        _bw_run(session, "Höhe")

    assert error.value.argument == "street"
    assert list(error.value.suggestions) == ["Briller Höhe", "Höhenstraße"]
    # Nothing similar was followed.
    assert not any("demand][streetname]" in r for r in session.requests)


@pytest.mark.parametrize(
    ("house_number", "expected"), [("2a", "ICS-2a"), ("2A", "ICS-2a")]
)
def test_bw_retriever_followed_street_page_may_show_a_house_number_picker(
    house_number, expected
) -> None:
    picker = _bw_page(_bw_number_link("2", "10"), _bw_number_link("2a", "11"))
    session = _bw_similar_streets_session(picker)
    session.pages[_bw_url(action="list", controller="Calendar", streetname="11")] = (
        _bw_page(_bw_feed_link("11"))
    )
    session.pages[_bw_url(action="ics", controller="Calendar", streetname="11")] = (
        "ICS-2a"
    )

    responses = _bw_run(session, "Höhe", house_number)

    assert [r.text for r in responses] == [expected]


def test_bw_retriever_followed_picker_without_house_number_raises() -> None:
    from waste_collection_schedule.exceptions import (
        SourceArgumentNotFoundWithSuggestions,
    )

    picker = _bw_page(_bw_number_link("2", "10"), _bw_number_link("2a", "11"))
    session = _bw_similar_streets_session(picker)

    with pytest.raises(SourceArgumentNotFoundWithSuggestions) as error:
        _bw_run(session, "Höhe")

    assert error.value.argument == "house_number"
    assert list(error.value.suggestions) == ["2", "2a"]


def test_bw_retriever_direct_house_number_picker_is_unchanged() -> None:
    results = _bw_page(_bw_number_link("2", "10"), _bw_number_link("2a", "11"))
    session = _BwSession(
        ["Briller Höhe"],
        results,
        {
            _bw_url(action="list", controller="Calendar", streetname="11"): _bw_page(
                _bw_feed_link("11")
            ),
            _bw_url(action="ics", controller="Calendar", streetname="11"): "ICS-2a",
        },
    )

    responses = _bw_run(session, "Briller Höhe", "2a")

    assert [r.text for r in responses] == ["ICS-2a"]
    assert not any("action]=street" in r for r in session.requests)


# --- SitevisionGarbageCalendar (vattenmiljoresurs_se) ------------------------

_SITEVISION_ROWS = [
    {
        "hamtstalle": address,
        "ort": town,
        "tbfurenhkorlistarad_strtomningsfrekvenskod": code,
    }
    for address, town, code in (
        ("byvägen 3", "åsarna", "h221"),
        ("byvägen 3 a", "klövsjö", "h222"),
        ("gränsgatan 24 -26", "sveg", "h223"),
        ("gränsgatan 25", "sveg", "h211"),
        ("gränsgatan 40", "sveg", "h211"),
        # The provider lists some towns both with and without a trailing space.
        ("kyrkvägen 1", "hede", "h211"),
        ("kyrkvägen 1 a", "hede  ", "h212"),
    )
]


@pytest.mark.parametrize(
    ("search", "code"),
    [
        ("Gränsgatan 25", "h211"),
        ("gränsgatan  25, Sveg", "h211"),
        ("Gränsgatan 25 Sveg", "h211"),
        ("Byvägen 3A, Klövsjö", "h222"),
        ("Byvägen 3, Åsarna", "h221"),
        ("Kyrkvägen 1", "h211"),
        ("Kyrkvägen 1, Hede", "h211"),
        ("Kyrkvägen 1A, Hede", "h212"),
        # Not listed verbatim, but every entry for the house agrees.
        ("Byvägen 3, Klövsjö", "h222"),
        ("Gränsgatan 26", "h223"),
    ],
)
def test_sitevision_address_gets_its_own_schedule(search, code):
    from waste_collection_schedule.service import SitevisionGarbageCalendar as sv

    assert sv._find_entry(search, _SITEVISION_ROWS)[sv._FREQUENCY_KEY] == code


@pytest.mark.parametrize(
    ("search", "error", "first_suggestion"),
    [
        # Two towns share the address with different schedules.
        ("Byvägen 3", "SourceArgAmbiguousWithSuggestions", "byvägen 3, åsarna"),
        # An unlisted address never falls back to another town or house number.
        (
            "Gränsgatan 25, Åsarna",
            "SourceArgumentNotFoundWithSuggestions",
            "gränsgatan 25, sveg",
        ),
        (
            "Gränsgatan 39",
            "SourceArgumentNotFoundWithSuggestions",
            "gränsgatan 40, sveg",
        ),
        # A misspelled street still finds its closest listed addresses.
        (
            "Gransgatan 25",
            "SourceArgumentNotFoundWithSuggestions",
            "gränsgatan 25, sveg",
        ),
    ],
)
def test_sitevision_unclear_address_raises_suggestions(search, error, first_suggestion):
    from waste_collection_schedule import exceptions
    from waste_collection_schedule.service import SitevisionGarbageCalendar as sv

    with pytest.raises(getattr(exceptions, error)) as err:
        sv._find_entry(search, _SITEVISION_ROWS)
    assert next(iter(err.value.suggestions)) == first_suggestion


@pytest.mark.parametrize(
    ("today", "code", "expected", "count"),
    [
        # 2026 has an ISO week 53, so two odd weeks follow each other.
        ((2026, 12, 22), "h222", [(2026, 12, 22), (2027, 1, 12), (2027, 1, 26)], 26),
        ((2026, 12, 29), "h213", [(2026, 12, 30), (2027, 1, 6), (2027, 1, 20)], 27),
        ((2026, 12, 18), "h114", [(2026, 12, 24), (2026, 12, 31)], 52),
    ],
)
def test_sitevision_collection_dates(monkeypatch, today, code, expected, count):
    import datetime as dt

    from waste_collection_schedule.service import SitevisionGarbageCalendar as sv

    class FixedDate(dt.date):
        @classmethod
        def today(cls):
            return cls(*today)

    monkeypatch.setattr(sv, "date", FixedDate)
    dates = sv._collection_dates(code)
    assert dates[: len(expected)] == [dt.date(*day) for day in expected]
    assert len(dates) == count


@pytest.mark.parametrize("code", ["bud", ""])
def test_sitevision_unknown_code_is_not_guessed(code):
    from waste_collection_schedule.service import SitevisionGarbageCalendar as sv

    with pytest.raises(ValueError, match="does not describe a weekly pattern"):
        sv._collection_dates(code)


@pytest.mark.parametrize(
    ("street", "expected"),
    [("Ackerstraße", 2), ("ACKERSTRAßE", 2), ("minoritenplatz", 3)],
)
def test_buergerportal_street_ignores_case(street, expected):
    from waste_collection_schedule.service import Buergerportal

    source = MagicMock()
    source.params = {"operator": "klevestadt", "district": "Kleve", "street": street}
    source.session.get.return_value.json.return_value = {
        "d": [
            {"Name": "ACKERSHEIDE", "StrassenId": 1},
            {"Name": "ACKERSTRAßE", "StrassenId": 2},
            {"Name": "Minoritenplatz", "StrassenId": 3},
        ]
    }
    assert Buergerportal.resolve_street(source, 1) == expected


def _brighton_hove_fetch(rows, **params):
    """Brighton & Hove collections for a jobs reply holding ``rows``.

    Each row is ``(Collection_type, BartecStatus, BartecJobID, IsPast, date)``,
    shaped like the portal's ``Collections.CollectionsReturned`` objects; a
    ``None`` date leaves ``collectionDateParse`` empty.
    """
    import datetime as dt
    from types import SimpleNamespace

    from waste_collection_schedule.source.brighton_hove_gov_uk import Source

    def stamp(day):
        moment = dt.datetime.combine(day, dt.time(), dt.UTC)
        return int(moment.timestamp() * 1000)

    objects = [
        {
            "objectType": "Collections.CollectionsReturned",
            "guid": str(n),
            "attributes": {
                "Collection_type": {"value": kind},
                "BartecStatus": {"value": status},
                "BartecJobID": {"value": job},
                "IsPast": {"value": past},
                "collectionDateParse": {"value": stamp(day) if day else None},
            },
        }
        for n, (kind, status, job, past, day) in enumerate(rows)
    ]
    reply = SimpleNamespace(json=lambda: {"objects": objects, "changes": {}})
    source = Source(postcode="BN2 0GD", uprn="000022064770", **params)
    source.retrieve = lambda _source: reply
    return sorted((c.date, c.type) for c in source.fetch())


_BRIGHTON_NOT_SUBSCRIBED = "You are not currently subscribed to garden waste"
_BRIGHTON_ROWS = [
    ("Refuse", "Not Started", "23448542", False, date(2027, 1, 5)),
    ("Garden Waste", _BRIGHTON_NOT_SUBSCRIBED, None, False, date(2027, 1, 8)),
    ("Garden Waste", _BRIGHTON_NOT_SUBSCRIBED, None, True, date(2026, 12, 25)),
]


def test_brighton_hove_leaves_out_garden_waste_without_a_subscription():
    assert _brighton_hove_fetch(_BRIGHTON_ROWS) == [(date(2027, 1, 5), "General Waste")]


def test_brighton_hove_can_show_garden_waste_without_a_subscription():
    assert _brighton_hove_fetch(
        _BRIGHTON_ROWS, show_unsubscribed_garden_waste=True
    ) == [
        (date(2027, 1, 5), "General Waste"),
        (date(2027, 1, 8), "Garden Waste (not subscribed)"),
    ]


def _memotri_dates(case: str, today: str) -> dict[str, set[date]]:
    """The dates per waste type of one recorded Mémotri page, seen on ``today``."""
    import cassette
    from fixtures_support import fixture_path
    from freezegun import freeze_time
    from waste_collection_schedule.source.memotri_agglo_pau_fr import Source

    with (
        cassette.replaying(fixture_path("memotri_agglo_pau_fr", case)),
        freeze_time(today),
    ):
        entries = Source(**Source.TEST_CASES[case]).fetch()
    dates: dict[str, set[date]] = {}
    for entry in entries:
        dates.setdefault(entry.waste_type.id, set()).add(entry.date)
    return dates


def test_memotri_catches_up_a_weekly_round_on_the_saturday_after_a_holiday():
    """Friday rounds move as announced for Christmas 2026 and New Year 2027."""
    general = _memotri_dates("Idron - Rue de l'Industrie", "2026-12-21")[
        "general_waste"
    ]
    assert {date(2026, 12, 26), date(2027, 1, 2), date(2027, 1, 8)} <= general
    assert {date(2026, 12, 25), date(2027, 1, 1)}.isdisjoint(general)


def test_memotri_keeps_a_caught_up_collection_on_the_day_itself():
    general = _memotri_dates("Idron - Rue de l'Industrie", "2026-12-26")[
        "general_waste"
    ]
    assert min(general) == date(2026, 12, 26)


def test_memotri_fortnightly_round_keeps_its_rhythm_after_a_53_week_year():
    """Weeks 53 and 1 are both odd, but the round does not run in both.

    Idron was recorded with the 2026 calendar ("semaine impaire"), Billère with
    the 2027 one ("semaine paire"); it is the same Tuesday round.
    """
    expected = {date(2026, 12, 29), date(2027, 1, 12), date(2027, 1, 26)}
    for case in ("Idron - Rue de l'Industrie", "Billère - Mairie"):
        recyclables = _memotri_dates(case, "2026-12-21")["recyclables"]
        assert {day for day in recyclables if day < date(2027, 2, 1)} == expected


def test_memotri_collects_compostables_monthly_in_winter():
    organic = _memotri_dates("Idron - Rue de l'Industrie", "2026-12-07")["organic"]
    assert sorted(day for day in organic if day < date(2027, 4, 6)) == [
        date(2026, 12, 7),
        date(2027, 1, 4),
        date(2027, 2, 1),
        date(2027, 3, 1),
        date(2027, 3, 15),
        date(2027, 3, 22),
        # Easter Monday (29 March) is not caught up for this bin.
        date(2027, 4, 5),
    ]


def test_memotri_drops_the_holiday_of_a_round_collected_twice_a_week():
    general = _memotri_dates("Billère - Mairie", "2026-12-21")["general_waste"]
    assert sorted(general)[:5] == [
        date(2026, 12, 21),
        date(2026, 12, 28),
        date(2027, 1, 4),
        date(2027, 1, 8),
        date(2027, 1, 11),
    ]


@pytest.mark.parametrize(
    "schedule,weekdays,parity",
    [
        ("mercredi matin", (2,), None),
        ("lundi, vendredi matin", (0, 4), None),
        ("tous les matins", (0, 1, 2, 3, 4, 5), None),
        ("vendredi matin semaine impaire", (4,), "odd"),
        ("lundi après-midi semaine paire", (0,), "even"),
    ],
)
def test_memotri_reads_every_schedule_wording(schedule, weekdays, parity):
    from types import SimpleNamespace

    from waste_collection_schedule.service.MemotriPau import CalendarParser

    page = (
        '<div class="memotri"><b>Ordures ménagères</b>'
        f'<p class="chapo"> {schedule} <br><span>Cette semaine est paire !</span></p>'
        '</div><div class="memotri"><b>Matières compostables</b>'
        '<p class="chapo">Optez pour un composteur</p></div>'
    )
    (round_,) = CalendarParser()(SimpleNamespace(text=page))
    assert (round_.weekdays, round_.parity) == (weekdays, parity)


def test_brighton_hove_skips_an_unsubscribed_row_without_a_date():
    """A placeholder with no date is left out; a dateless job still fails loudly."""
    from waste_collection_schedule.response_shape import ResponseShapeError

    dateless = ("Garden Waste", _BRIGHTON_NOT_SUBSCRIBED, None, False, None)
    assert _brighton_hove_fetch(
        [*_BRIGHTON_ROWS, dateless], show_unsubscribed_garden_waste=True
    ) == [
        (date(2027, 1, 5), "General Waste"),
        (date(2027, 1, 8), "Garden Waste (not subscribed)"),
    ]
    with pytest.raises(ResponseShapeError):
        _brighton_hove_fetch(
            [*_BRIGHTON_ROWS, ("Refuse", "Not Started", "23448543", False, None)]
        )


_BADEN_LINKS = {
    "Abfuhrbereich I ICS 2026": "1_26.ics",
    "Abfuhrbereich II ICS 2026": "2_26.ics",
    "Abfuhrbereich III ICS 2026": "3_26.ics",
    "Abfuhrbereich I ICS 2027": "1_27.ics",
    "Abfuhrbereich II ICS 2027": "2_27.ics",
    "Abfuhrbereich III ICS 2027": "3_27.ics",
}


def _umweltverbaende_links(links, calendars, *, section=True):
    """The files ``choose_ics_links`` picks for Berndorf from a page with ``links``."""
    from bs4 import BeautifulSoup
    from waste_collection_schedule.service.Umweltverbaende import choose_ics_links

    anchors = "".join(f'<a href="/{url}">{name}</a>' for name, url in links.items())
    if section:
        anchors = (
            f'<div class="el-item"><a class="el-title">Berndorf</a>{anchors}</div>'
        )
    soup = BeautifulSoup(anchors, "html.parser")
    chosen = choose_ics_links(soup, "https://example.org/", "Berndorf", calendars)
    return [url.rsplit("/", 1)[1] for url in chosen]


@pytest.mark.parametrize(
    "calendars",
    [
        ["abfuhrbereich ii"],
        ["ics abfuhrbereich ii"],
        ["abfuhrbereich ii ics 2026"],
        ["abfuhrbereich ii ics 2026", "abfuhrbereich ii ics 2027"],
    ],
)
def test_umweltverbaende_reads_every_year_of_a_calendar_once(calendars):
    assert _umweltverbaende_links(_BADEN_LINKS, calendars) == ["2_26.ics", "2_27.ics"]


@pytest.mark.parametrize("section", [True, False])
def test_umweltverbaende_single_calendar_needs_no_calendar_argument(section):
    links = {"Berndorf ICS 2026": "26.ics", "Berndorf ICS 2027": "27.ics"}
    assert _umweltverbaende_links(links, None, section=section) == ["26.ics", "27.ics"]


def test_umweltverbaende_suggests_each_calendar_without_its_years():
    from waste_collection_schedule.exceptions import (
        SourceArgumentRequiredWithSuggestions,
    )

    with pytest.raises(SourceArgumentRequiredWithSuggestions) as error:
        _umweltverbaende_links(_BADEN_LINKS, None)
    assert list(error.value.suggestions) == [
        "Abfuhrbereich I",
        "Abfuhrbereich II",
        "Abfuhrbereich III",
    ]


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        (["One Day Delay"], date(2026, 12, 26)),
        (["One Day Delay", "One Day Delay"], date(2026, 12, 27)),
        (["Not Running"], None),
        (["One Day Delay", "Not Running"], date(2026, 12, 26)),
        (["Service Moved", "One Day Delay"], date(2026, 12, 26)),
        (["One Day Delay", "Service Moved"], date(2026, 12, 28)),
    ],
)
def test_republic_services_holiday_before_next_service_day(statuses, expected):
    """A Friday can still be due this week when the API points to next Friday."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from waste_collection_schedule.service.RepublicServicesCalendar import _schedule

    now = datetime(2026, 12, 25, 8, 30, tzinfo=ZoneInfo("America/Los_Angeles"))
    cart = {
        "containerCategory": "Residential",
        "productDescription": "WASTE CART",
        "serviceStartDate": "2021-07-16",
        "fridayPickups": 1,
        "numberOfPickupsPeriodUnit": "W",
        "numberOfPickupsPeriodLength": 1,
        "nextServiceDays": ["2027-01-01"],
    }
    holidays = [
        {
            "date": f"2026-12-{25 + i}T00:00:00.000Z",
            "LOB": "Residential",
            "description": status,
            "serviceImpacted": True,
            "altPickUpDate": ["2026-12-26", "2026-12-28"][i],
        }
        for i, status in enumerate(statuses)
    ]
    # The API may repeat a holiday or return it out of order.
    holidays.extend([holidays[0], dict(holidays[0], LOB="Commercial")])
    dates = [
        day
        for day, _ in _schedule({"residential": [cart]}, holidays[::-1], now)
        if day.year == 2026
    ]
    assert dates == ([expected] if expected else [])


def test_republic_services_adjusts_new_year_and_filters_carts():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from waste_collection_schedule.service.RepublicServicesCalendar import _schedule

    now = datetime(2026, 12, 25, 8, 30, tzinfo=ZoneInfo("America/Los_Angeles"))
    weekly = {
        "containerCategory": "Residential",
        "productDescription": "WASTE CART",
        "fridayPickups": 1,
        "numberOfPickupsPeriodUnit": "W",
        "numberOfPickupsPeriodLength": 1,
        "nextServiceDays": ["2027-01-01"],
        "serviceCloseDate": "2027-01-05",
    }
    carts = [
        weekly,
        dict(weekly, productDescription="On call", onCallInd=True),
        dict(weekly, productDescription="Hidden", linkedEligibilityFlag="X"),
        dict(weekly, productDescription="No service", nextServiceDays=[]),
        dict(weekly, productDescription="Future", serviceStartDate="2027-02-01"),
        dict(
            weekly,
            productDescription="RECYCLE CART",
            numberOfPickupsPeriodLength=2,
            pickups={"tuesdayPickups": 1, "fridayPickups": 1},
        ),
    ]
    holiday = {
        "date": "2027-01-01",
        "LOB": "Residential",
        "serviceImpacted": True,
        "description": "One Day Delay",
    }
    events = _schedule({"residential": carts}, [holiday], now)
    assert sorted((day, cart["productDescription"]) for day, cart in events) == [
        (date(2026, 12, 25), "WASTE CART"),
        (date(2026, 12, 29), "RECYCLE CART"),
        (date(2027, 1, 2), "RECYCLE CART"),
        (date(2027, 1, 2), "WASTE CART"),
    ]


@pytest.mark.parametrize(
    ("today", "last"),
    [
        ("2026-07-23", date(2026, 12, 29)),
        ("2026-12-24", date(2027, 1, 19)),
    ],
)
def test_phila_gov_keeps_listing_collections_across_the_new_year(today, last):
    import cassette
    from fixtures_support import fixture_path
    from freezegun import freeze_time
    from waste_collection_schedule.source.phila_gov import Source

    case = "Test_001"
    with (
        cassette.replaying(fixture_path("phila_gov", case)),
        freeze_time(today),
    ):
        entries = Source(**Source.TEST_CASES[case]).fetch()

    assert max(entry.date for entry in entries) == last


@pytest.mark.parametrize(
    ("today", "weekday", "seed", "period", "unit", "holiday", "move", "expected"),
    [
        (
            "2026-12-20",
            "saturday",
            "2026-12-26",
            1,
            "W",
            "2027-01-01",
            None,
            ["2026-12-26", "2027-01-03", "2027-01-09"],
        ),
        (
            "2026-06-20",
            "monday",
            "2026-06-22",
            1,
            "W",
            "2026-07-04",
            None,
            ["2026-06-22", "2026-06-29", "2026-07-06"],
        ),
        (
            "2027-08-20",
            "monday",
            "2027-08-23",
            1,
            "W",
            "2027-09-06",
            "2027-09-04",
            ["2027-08-23", "2027-08-30", "2027-09-04"],
        ),
        (
            "2026-12-07",
            "monday",
            "2026-12-07",
            3,
            "Week",
            None,
            None,
            ["2026-12-07", "2026-12-28", "2027-01-18"],
        ),
        (
            "2027-03-01",
            "sunday",
            "2027-03-07",
            2,
            "W",
            None,
            None,
            ["2027-03-07", "2027-03-21"],
        ),
        ("2027-03-01", "sunday", "2027-03-07", 1, "M", None, None, ["2027-03-07"]),
        (
            "2027-01-03",
            "saturday",
            "2027-01-09",
            1,
            "W",
            "2027-01-01",
            None,
            ["2027-01-03", "2027-01-09"],
        ),
    ],
)
def test_republic_services_week_boundaries(
    today, weekday, seed, period, unit, holiday, move, expected
):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from waste_collection_schedule.service.RepublicServicesCalendar import _schedule

    now = datetime.fromisoformat(today).replace(tzinfo=ZoneInfo("America/Los_Angeles"))
    cart = {
        "nextServiceDays": [seed],
        "numberOfPickupsPeriodLength": period,
        "numberOfPickupsPeriodUnit": unit,
        weekday + "Pickups": 1,
    }
    rows = []
    if holiday:
        rows.append(
            {
                "date": holiday,
                "LOB": "Residential",
                "description": "Service Moved" if move else "One Day Delay",
                "serviceImpacted": True,
                "altPickUpDate": move,
            }
        )
    dates = sorted(
        day.isoformat() for day, _ in _schedule({"residential": [cart]}, rows, now)
    )
    assert dates[: len(expected)] == expected
    if unit == "M":
        assert dates == expected


def test_republic_services_move_into_last_day_of_forecast():
    from datetime import datetime, timedelta

    from waste_collection_schedule.service.RepublicServicesCalendar import _schedule

    cart = {
        "nextServiceDays": ["2027-03-08"],
        "numberOfPickupsPeriodUnit": "W",
        "numberOfPickupsPeriodLength": 1,
        "mondayPickups": 1,
    }
    holiday = {
        "date": "2027-09-06",
        "LOB": "Residential",
        "description": "Service Moved",
        "serviceImpacted": True,
        "altPickUpDate": "2027-09-04",
    }
    events = _schedule({"residential": [cart]}, [holiday], datetime(2027, 3, 6))
    mondays = [date(2027, 3, 8) + timedelta(weeks=i) for i in range(26)]
    assert sorted(day for day, _ in events) == [*mondays, date(2027, 9, 4)]


@pytest.mark.parametrize("text", ["", "<html><body>Error 500</body></html>"])
def test_okp_reports_a_page_that_is_not_the_overview(text):
    from types import SimpleNamespace

    from waste_collection_schedule.response_shape import ResponseShapeError
    from waste_collection_schedule.service.OkpSi import OverviewParser

    with pytest.raises(ResponseShapeError, match="Koledar za leto"):
        OverviewParser()(SimpleNamespace(text=text))


def test_tommekalender_parser_explains_underground_containers() -> None:
    from types import SimpleNamespace

    from waste_collection_schedule.exceptions import SourceArgumentException
    from waste_collection_schedule.service.Tommekalender import TommekalenderParser

    response = SimpleNamespace(
        text=(
            "<p>Denne adressen er tilknyttet nedgravd avfallscontainer og "
            "trenger derfor ikke t&oslash;mmekalender.</p>"
        ),
        raise_for_status=lambda: None,
    )

    with pytest.raises(SourceArgumentException, match="underground") as error:
        TommekalenderParser()(response)
    assert error.value.argument == "address"


class _TommekalenderSite:
    """A municipality site: literal address search plus one page per unit."""

    def __init__(self, units, with_calendar=()):
        self.units = [
            dict(zip(("adresse", "gNr", "bNr", "sNr", "id"), unit, strict=True))
            for unit in units
        ]
        self.with_calendar = with_calendar
        self.pages: list[dict] = []

    def get(self, url, params, timeout):
        from types import SimpleNamespace

        if url == "search":
            term = params["address"].casefold()
            hits = [u for u in self.units if term in u["adresse"].casefold()]
            return SimpleNamespace(json=lambda: hits, raise_for_status=lambda: None)
        self.pages.append(params)
        row = '<tr class="waste-calendar__item">'
        text = row if params.get("id") in self.with_calendar else "fant ingen"
        return SimpleNamespace(text=text, raise_for_status=lambda: None)

    def fetch(self, **params):
        from types import SimpleNamespace

        from waste_collection_schedule.service.Tommekalender import (
            TommekalenderRetriever,
        )

        retrieve = TommekalenderRetriever(
            calendar_url="page",
            search_url="search",
            municipality_number="1103",
            property_params=("gnumber", "bnumber"),
        )
        return retrieve(SimpleNamespace(params=params, session=self))


@pytest.mark.parametrize("typed", ["Gata 26a", "gata 26 A", "Gata 26A, 4020 Byen"])
def test_tommekalender_address_uses_the_first_flat_with_a_calendar(typed) -> None:
    site = _TommekalenderSite(
        [
            ("Gata 26A", "5", "7", "1", "shop"),
            ("Gata 26A", "5", "7", "2", "flat"),
            ("Gata 26A", "5", "7", "3", "other flat"),
            ("Gata 26 B", "5", "7", "4", "next door"),
        ],
        with_calendar=("flat", "other flat", "next door"),
    )

    site.fetch(address=typed)

    assert [page["id"] for page in site.pages] == ["shop", "flat"]
    assert site.pages[-1] == {
        "id": "flat",
        "municipality": "1103",
        "gnumber": "5",
        "bnumber": "7",
        "snumber": "2",
    }


def test_tommekalender_address_shared_by_properties_has_to_be_picked() -> None:
    from waste_collection_schedule.exceptions import SourceArgAmbiguousWithSuggestions

    site = _TommekalenderSite(
        [("SOLHEIM", "218", "10", "0", "a"), ("SOLHEIM", "233", "15", "0", "b")],
        with_calendar=("a", "b"),
    )

    with pytest.raises(SourceArgAmbiguousWithSuggestions) as error:
        site.fetch(address="Solheim")
    assert error.value.suggestions == ["SOLHEIM (218/10)", "SOLHEIM (233/15)"]

    site.fetch(address="SOLHEIM (233/15)")
    assert [page["id"] for page in site.pages] == ["b"]


def test_tommekalender_unknown_number_suggests_the_street() -> None:
    from waste_collection_schedule.exceptions import (
        SourceArgumentNotFoundWithSuggestions,
    )

    site = _TommekalenderSite(
        [("Gata 1", "5", "7", "0", "a"), ("Gata 2", "5", "8", "0", "b")]
    )

    with pytest.raises(SourceArgumentNotFoundWithSuggestions) as error:
        site.fetch(address="Gata 99")
    assert error.value.suggestions == ["Gata 1", "Gata 2"]


@pytest.mark.parametrize(
    ("stem", "sent"),
    [
        (
            "stavanger_no",
            {"municipality": "1103", "gnumber": 57, "bnumber": 922, "snumber": 0},
        ),
        ("sandnes_no", {"municipality": "1108", "id": "181e5aac"}),
    ],
)
def test_tommekalender_sources_accept_the_params_that_predate_the_address(
    stem, sent
) -> None:
    from waste_collection_schedule.exceptions import SourceArgumentRequired

    source_class = import_module(f"waste_collection_schedule.source.{stem}").Source
    source = source_class(
        id="181e5aac", municipality="Stavanger", gnumber=57, bnumber=922, snumber=0
    )
    source._session = site = _TommekalenderSite([])
    source.retrieve(source)
    assert site.pages == [sent]

    source = source_class(municipality="Stavanger")
    with pytest.raises(SourceArgumentRequired) as error:
        source.retrieve(source)
    assert error.value.argument == "address"


def test_recurring_from_anchor_advances_the_anchor_to_after() -> None:
    from waste_collection_schedule import recurrence

    dates = recurrence.recurring_from_anchor(
        date(2026, 1, 1), timedelta(days=14), 3, after=date(2026, 12, 30)
    )

    assert dates == [date(2026, 12, 31), date(2027, 1, 14), date(2027, 1, 28)]


def test_recurring_from_anchor_keeps_an_anchor_already_past_after() -> None:
    from waste_collection_schedule import recurrence

    dates = recurrence.recurring_from_anchor(
        date(2026, 6, 1), timedelta(weeks=1), 2, after=date(2026, 1, 1)
    )

    assert dates == [date(2026, 6, 1), date(2026, 6, 8)]


@pytest.mark.parametrize(
    "step", [timedelta(0), timedelta(days=-14)], ids=["zero", "negative"]
)
def test_recurring_from_anchor_rejects_a_step_that_never_advances(
    step: timedelta,
) -> None:
    """A zero step used to loop forever and a negative one raised
    OverflowError after walking the date range backwards."""
    from waste_collection_schedule import recurrence

    with pytest.raises(ValueError, match="step must be positive"):
        recurrence.recurring_from_anchor(
            date(2026, 1, 1), step, 3, after=date(2026, 6, 1)
        )


def test_app_abfallplus_de_initializes_hnrs_when_no_streets_found() -> None:
    """AppAbfallplusDe must not raise AttributeError for _hnrs if select_street skips."""
    from waste_collection_schedule.service.AppAbfallplusDe import AppAbfallplusDe

    class EmptyStreetApp(AppAbfallplusDe):
        def init_connection(self):
            return None

        def get_streets(self, search=None):
            return []

        def select_all_waste_types(self):
            return None

        def validate(self):
            return None

        def fetch_struktur(self):
            return []

    app = EmptyStreetApp("de.k4systems.abfallinfoapp")
    assert app.get_hrn_needed() is False
    assert app.walk_to_struktur() == []


@pytest.mark.parametrize("has_search_box", [True, False])
def test_app_abfallplus_de_unlistable_streets_are_not_skipped(
    monkeypatch: pytest.MonkeyPatch, has_search_box: bool
) -> None:
    """A search box without streets asks for a street instead of skipping the level."""
    import requests
    from waste_collection_schedule.exceptions import SourceArgumentRequired
    from waste_collection_schedule.service import AppAbfallplusDe as service

    page = '<input name="strasse_qry">' if has_search_box else "<ul></ul>"

    class App(service.AppAbfallplusDe):
        def init_connection(self):
            return None

        def get_kommunen(self):
            return [{"name": "Town"}]

        def select_kommune(self):
            return None

        def _request(self, *args, **kwargs):
            response = requests.Response()
            response.status_code = 200
            response.encoding = "utf-8"
            response._content = page.encode()
            return response

    monkeypatch.setattr(service, "_client_from_params", lambda params: App("app"))

    if has_search_box:
        with pytest.raises(SourceArgumentRequired) as error:
            service.discover_choices("app", "strasse", {"city": "Town"})
        assert error.value.argument == "strasse"
    else:
        assert service.discover_choices("app", "strasse", {"city": "Town"}) == []


def test_app_abfallplus_de_district_labels(caplog):
    from datetime import date

    from waste_collection_schedule import waste_types as wt
    from waste_collection_schedule.source.app_abfallplus_de import Source

    for label, expected in (
        ("Grünschnittsammlung Rheindorf", wt.GARDEN_WASTE),
        ("Grünschnittsammlung Schlebusch", wt.GARDEN_WASTE),
        ("Grünschnittsammlung Hitdorf", wt.GARDEN_WASTE),
        ("Schadstoffmobil Bürrig - ", wt.HAZARDOUS),
        ("Schadstoffmobil Rheindorf - ", wt.HAZARDOUS),
        ("Restabfall 4wö 1100", wt.GENERAL_WASTE),
    ):
        event = Source.transform({"category": label, "date": date(2027, 1, 2)})
        assert event.waste_type == expected
        assert event.original_label == label.strip()
    assert "Unresolved waste type" not in caplog.text
    event = Source.transform(
        {"category": "Schadstoffmobilität Test", "date": date(2027, 1, 2)}
    )
    assert event.waste_type.id.startswith("preserved:")


def test_avea_same_day_districts():
    from datetime import date
    from types import SimpleNamespace

    from waste_collection_schedule.source.app_abfallplus_de import Source
    from waste_collection_schedule.source_shell import SourceShell

    labels = ["Grünschnittsammlung Rheindorf", "Grünschnittsammlung Schlebusch"]
    events = [
        Source.transform({"category": label, "date": date(2027, 1, 4)})
        for label in labels
    ]
    shell = SimpleNamespace(_sensor_entries=events, _ignore_duplicates=True)
    merged = SourceShell._calendar_entries(shell)
    assert len(merged) == 1
    assert merged[0].description == ", ".join(labels)
    assert [event.original_label for event in events] == labels
    assert [event._bin_identity for event in events] == labels
