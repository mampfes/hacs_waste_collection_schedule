"""Offline tests for the montreal_ca seasonal schedule parser.

Montreal publishes its collection schedule as English prose in the
Info-Collecte GeoJSON feeds, so the whole source hinges on
``MontrealCollectes.parse_collection``. The MESSAGE_EN strings below are verbatim
captures from the live feeds for the 2026 season, which lets these run
without touching the network.
"""

import calendar  # noqa: F401 - load stdlib before adding the integration path
import os
import sys
from datetime import date, timedelta

import pytest
from freezegun import freeze_time

sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(__file__), "../custom_components/waste_collection_schedule"
    ),
)

from waste_collection_schedule.service.MontrealCollectes import (
    apply_seasonal_biweekly,
    parse_collection,
    schedule_rows,
    seasonal_biweekly_season,
)

# Anjou sector ANJ-1: seasonal ranges either side of a biweekly summer list.
ANJ1_GREEN = " Collection days in 2026 :   \n  - Spring : from April 1 to May 27, every week on Wednesday  \n  -  Summer : June 10 and 24; July 8 and 22; August 5 and 19; September 2 and 16 (every two weeks on Wednesday)  - Autumn: from September 30 to November 25, every week on Wednesday  \n   \n Hours :  Take out containers between 7 p.m. the evening before and 7 a.m. the day of collection  \nContainers accepted : \n - Reusable rigid containers \n - Paper bags \n - Cardboard boxes\n *The use of plastic bags as containers is prohibited"

# Rosemont sector RPP-RE-22-RV: same shape, but the biweekly season is
# phrased "every second week" and the list ends at a line break.
RPP_GREEN = " Collection days in 2026  : \n - Spring : from April 8 to May 27, every week on Wednesday\n -  Summer, every second week : June 3 and 17; July 1, 15 and 29; August 12 and 26; September 9 and 23\n - Autumn : from September 30 to November 25, every week on Wednesday\n\nDeposit place: See instructions for Waste collection \nHours :  Take out containers between 5 a.m. and 8 a.m. the day of collection \nContainers accepted : \n - Reusable rigid containers \n - Paper bags \n - Cardboard boxes \n - Plastic bags are PROHIBITED"

# Lasalle sector LSL4: biweekly summer dates written with an Oxford comma,
# and a leading day carrying an ordinal suffix.
LSL4_GREEN = "Collection day(s) in 2026 :  Every Wednesday from April 15, 2026 to December 2, 2026.\n* Exception: During the months of July and August, collections take place once every two weeks :\n - July 1st, 15, and 29;\n - August 12 and 26. \nHours : Take out containers between 7 p.m. the evening before and 7 a.m. the day of collection \nContainers accepted : \n - Reusable rigid containers \n - Paper bags \n - Cardboard boxes \nPlastic bags are not accepted."

# Villeray sector VSMPE-2a: an ordinal appearing inside a sentence that
# denies a collection on that date.
VSMPE2A_WASTE = "Collection day(s) :  Thursday\nHours :  Take out containers between 8 p.m. the evening before and 7 a.m. the day of collection\n\n\n  Important  - Starting September 24, household garbage will be collected every other week in your area. This means there will be a collection on September 24, but there will be no collection on October 1st, and so on.\n\n\n\n  No changes are planned for the collection of recyclable materials, food scraps, bulky items, or construction, renovation and demolition debris.\n\nFor more information, please visit montreal.ca\n\n"

# Ahuntsic sector AC-2: an explicit list of collection days, one bulleted
# line per month, with no "every ... week" phrasing anywhere.
AC2_GREEN = "Collection day(s) in 2026 :  Thursday\n - April 9, 16, 23 and 30;\n - May 7, 14, 21 and 28;\n - June 4, 11, 18 and 25;\n - July 9 and 23;\n - August 6 and 20;\n - September 3, 10, 17 and 24;\n - October 1, 8, 15, 22 and 29;\n - November 5, 12, 19 and 26.\nHours :  Take out containers between 7 p.m. the evening before and 7 a.m. the day of collection \nContainers accepted :\n - paper bag weighing no more than 25 kg when full.\nPlastic bags are not accepted."

# Saint-Leonard sector SLE-1: the same shape, but written on one line, so
# the final month's list runs straight into prose containing clock times.
SLE1_GREEN = "Collection day(s) in 2026 :  Wednesday  - April 22 and 29;  - May 6, 13, 20 and 27;  - June 3, 10, 17 and 24;  - July 8, 15, 22 and 29; - August 5, 12, 19 and 26;  - September 2, 9, 16, 23 and 30;  - October 7, 14, 21  and 28;  - November 4, 11 and 18. Hours :  Take out containers between 7 p.m. the evening before and 7 a.m. the day of collection Containers accepted :  - Reusable rigid containers  - Paper bags - Cardboard boxes\n"

# Montreal-Nord sector MTN-1: an explicit list too, but it contains no
# hyphen at all, so the date parser would see nothing.
MTN1_GREEN = "Collection day(s) in 2026 :  Friday April 10, 17 et 24;\nMay 1, 8, 15, 22 et 29; \nJune 5 et 19; \nJuly 3, 17 et 31; \nAugust 7 et 21; \nSeptember 4 et 18; \nOctober 2, 9, 16, 23 et 30; \nNovember 6, 13, 20 et 27. \n\nHours :  Take out containers between 7 p.m. the evening before and 7 a.m. the day of collection"

# Mercier-Hochelaga sector MHM-42-S: plain per-month date lists, no seasons.
MHM_GREEN = "Collection day(s) 2026 :  the following tuesdays :\n - April 21 and 28;\n - May 5, 12, 19 and 26 ; \n - June 2, 9 and 23;\n - July 7 and 21;\n - August 4, 18 and 25;\n - September 1, 8, 15, 22 and 29; \n - October 6, 13, 20 and 27;\n - November 3, 10 and 17. \nHours : Take out containers between 7 p.m. the evening before and 7 a.m. the day of collection. \nContainers accepted : \n - Reusable rigid containers \n - Paper bags \n - Cardboard boxes \nPlastic bags are not accepted."


def parse(message):
    """Return the set of dates the parser produces for a MESSAGE_EN string."""
    return {day for day, _ in parse_collection("Green", message)}


@pytest.fixture
def anj1():
    return parse(ANJ1_GREEN)


@pytest.fixture
def rpp():
    return parse(RPP_GREEN)


def test_anj1_matches_published_schedule(anj1):
    """ANJ-1 spells out every collection day; parse all of them, and only them."""
    expected = (
        {date(2026, 4, d) for d in (1, 8, 15, 22, 29)}
        | {date(2026, 5, d) for d in (6, 13, 20, 27)}
        | {date(2026, 6, d) for d in (10, 24)}
        | {date(2026, 7, d) for d in (8, 22)}
        | {date(2026, 8, d) for d in (5, 19)}
        | {date(2026, 9, d) for d in (2, 16, 30)}
        | {date(2026, 10, d) for d in (7, 14, 21, 28)}
        | {date(2026, 11, d) for d in (4, 11, 18, 25)}
    )
    assert anj1 == expected


def test_range_starting_on_a_two_digit_day(anj1):
    """A range starting on a two-digit day must arm on that day.

    A greedy ``.*(\\d+).*`` captured only the trailing "0" of "September 30",
    so day_start was 0, never matched a real day, and the whole autumn range
    produced nothing.
    """
    assert date(2026, 9, 30) in anj1
    assert date(2026, 10, 7) in anj1


def test_final_month_of_a_range_is_kept(anj1):
    """The stop month must be collected up to and including the stop day.

    ``day_stop >= day`` was already true on the 1st of the stop month, which
    cleared the range before any date in it could be emitted.
    """
    assert {date(2026, 11, d) for d in (4, 11, 18, 25)} <= anj1
    assert date(2026, 12, 2) not in anj1


def test_biweekly_summer_is_not_expanded_to_weekly(anj1):
    """A biweekly line contains "week" but must not take the weekly branch."""
    june = {d.day for d in anj1 if d.month == 6}
    assert june == {10, 24}


def test_no_dates_bleed_between_months(anj1):
    """A greedy capture ran to the last month name in the line.

    June inherited the day numbers of July, August and September, inventing
    June 19 and June 22.
    """
    assert date(2026, 6, 19) not in anj1
    assert date(2026, 6, 22) not in anj1


def test_every_second_week_phrasing(rpp):
    """Rosemont writes "every second week" rather than "every two weeks"."""
    assert {d.day for d in rpp if d.month == 6} == {3, 17}
    assert {d.day for d in rpp if d.month == 7} == {1, 15, 29}
    assert {d.day for d in rpp if d.month == 8} == {12, 26}


def test_last_month_before_a_line_break(rpp):
    """September ends the biweekly list and is followed by a newline."""
    assert {date(2026, 9, 9), date(2026, 9, 23)} <= rpp


def test_plain_date_lists_are_unaffected():
    """Sectors without seasons must keep parsing exactly as before."""
    parsed = parse(MHM_GREEN)
    assert parsed
    assert all(d.weekday() == 1 for d in parsed)


def test_oxford_comma_keeps_the_final_date():
    """The 29 in "July 1st, 15, and 29" must survive.

    Splitting on ", " before " and " leaves "and 29" as a token, whose
    first word is "and" -- not numeric, so the date was dropped.
    """
    parsed = parse(LSL4_GREEN)
    assert date(2026, 7, 29) in parsed
    assert {date(2026, 7, 15), date(2026, 8, 12), date(2026, 8, 26)} <= parsed


def test_ordinal_day_numbers_are_deliberately_not_parsed():
    """ "July 1st" is a real collection, but parsing ordinals is unsafe.

    The same token shape appears in prose denying a collection -- see
    test_a_denied_date_is_not_emitted -- and in "1st and 3rd Wednesday of
    the month", where it is an ordinal week rather than a day. Telling
    those apart needs more than tokenising, so the day is knowingly left
    on the floor rather than risk inventing collections.
    """
    assert date(2026, 7, 1) not in parse(LSL4_GREEN)


def test_a_denied_date_is_not_emitted():
    """ "no collection on October 1st" must not produce a collection."""
    assert date(2026, 10, 1) not in parse(VSMPE2A_WASTE)
    assert date(2026, 9, 24) in parse(VSMPE2A_WASTE)


def test_explicit_date_list_is_not_expanded_to_the_whole_year():
    """AC-2 lists its collection days, so only those may be emitted.

    Without "every ... week" or "of the month" the message used to take
    the whole-year weekday branch, which returned all 53 Thursdays of
    2026 and ignored the list entirely. January to March and December
    have no green collection at all.
    """
    parsed = parse(AC2_GREEN)
    expected = (
        {date(2026, 4, d) for d in (9, 16, 23, 30)}
        | {date(2026, 5, d) for d in (7, 14, 21, 28)}
        | {date(2026, 6, d) for d in (4, 11, 18, 25)}
        | {date(2026, 7, d) for d in (9, 23)}
        | {date(2026, 8, d) for d in (6, 20)}
        | {date(2026, 9, d) for d in (3, 10, 17, 24)}
        | {date(2026, 10, d) for d in (1, 8, 15, 22, 29)}
        | {date(2026, 11, d) for d in (5, 12, 19, 26)}
    )
    assert parsed == expected


def test_day_list_stops_where_prose_begins():
    """SLE-1 continues in prose on the same line as its last month.

    "November 4, 11 and 18. Hours : ... between 7 p.m. ... and 7 a.m."
    must not contribute a November 7, which is a Saturday and not a
    collection day.
    """
    parsed = parse(SLE1_GREEN)
    assert {d.day for d in parsed if d.month == 11} == {4, 11, 18}
    assert date(2026, 11, 7) not in parsed


def test_reroute_requires_dates_the_parser_can_reach():
    """MTN-1 lists days but has no hyphen, so the parser cannot see them.

    Rerouting on the strength of the raw message would hand it to a
    parser that reads only the hyphen-delimited body, and it would
    produce nothing at all. Better to leave it on the existing branch
    than to trade wrong dates for no dates.
    """
    parsed = parse(MTN1_GREEN)
    assert len(parsed) > 40
    assert all(d.weekday() == 4 for d in parsed)


# Mercier-Hochelaga-Maisonneuve: a weekday-only message, with the winter
# biweekly season stated in EXCEPTION_EN (MHM_43E_A) or appended to the
# message itself (MHM_44_A). Verbatim from the 2026-11 Waste feed.
MHM_43E_A_WASTE = "Collection day :  Thursday\n Hours :  Take out containers between 7 p.m. the evening before and 7 a.m. on collection day. \n\nTo view collection schedule,  click here."
MHM_WINTER_NOTE = "Note: From November 1 to April 30, household waste is collected once every two weeks."
MHM_44_A_WASTE = "Collection day :  Friday\n Hours :  Take out containers between 7 p.m. the evening before and 7 a.m. on collection day. \n\nTo view collection schedule,  click here.Note: From November 1 to April 30, household waste is collected once every two weeks."
WINTER = ((11, 1), (4, 30))


def _feature(sector, message, exception=None):
    return {
        "properties": {
            "SECTEUR": sector,
            "JOUR": None,
            "FREQUENCE": None,  # codespell:ignore frequence
            "MESSAGE_EN": message,
            "EXCEPTION_EN": exception,
        }
    }


def _waste(sector, message, exception=None):
    features = [_feature(sector, message, exception)]
    return sorted(day for day, _ in schedule_rows("Waste", features, sector, None))


def _weekly(start, stop):
    rows, day = [], start
    while day <= stop:
        rows.append((day, "Waste"))
        day += timedelta(days=7)
    return rows


def test_winter_note_is_read_as_a_season():
    assert seasonal_biweekly_season(MHM_WINTER_NOTE) == WINTER
    assert seasonal_biweekly_season(MHM_44_A_WASTE) == WINTER
    assert seasonal_biweekly_season(MHM_43E_A_WASTE) is None
    assert seasonal_biweekly_season(VSMPE2A_WASTE) is None


@freeze_time("2026-11-14")
def test_exception_note_makes_winter_biweekly():
    """#8193: MHM_43E_A is collected on Nov 5 and 19, not Nov 12.

    Expected dates are the borough's own calendar for the sector (Mercier-Est,
    green sector), weekly until October 31 and every other Thursday after.
    """
    dates = _waste("MHM_43E_A", MHM_43E_A_WASTE, MHM_WINTER_NOTE)
    assert [d for d in dates if d >= date(2026, 10, 15)] == [
        date(2026, 10, 15),
        date(2026, 10, 22),
        date(2026, 10, 29),
        date(2026, 11, 5),
        date(2026, 11, 19),
        date(2026, 12, 3),
        date(2026, 12, 17),
        date(2026, 12, 31),
    ]
    assert {date(2026, 4, 9), date(2026, 4, 23)} <= set(dates)
    assert date(2026, 4, 16) not in dates
    assert {date(2026, 5, d) for d in (7, 14, 21, 28)} <= set(dates)


@freeze_time("2026-11-14")
def test_b_sector_takes_the_other_week():
    """MHM_43O_B (Mercier-Ouest, pink sector): Nov 12 and 26."""
    dates = _waste("MHM_43O_B", MHM_43E_A_WASTE, MHM_WINTER_NOTE)
    assert [d.day for d in dates if d.month == 11] == [12, 26]


@freeze_time("2026-11-14")
def test_note_inside_the_message_no_longer_empties_the_schedule():
    """MHM_44_A's note sits in MESSAGE_EN and used to yield no dates at all."""
    dates = _waste("MHM_44_A", MHM_44_A_WASTE)
    assert [d.day for d in dates if d.month == 11] == [6, 20]
    assert {date(2026, 10, d) for d in (2, 9, 16, 23, 30)} <= set(dates)


def test_season_wraps_into_the_next_year():
    """January to April belong to the season that began the November before.

    In 2025 November 1 was a Saturday, so the first full week starts on
    November 3, and the A Thursdays of spring 2026 are April 9 and 23.
    """
    rows = _weekly(date(2026, 3, 26), date(2026, 5, 14))
    kept = [d for d, _ in apply_seasonal_biweekly(rows, WINTER, "MHM_43E_A")]
    assert kept == [
        date(2026, 3, 26),
        date(2026, 4, 9),
        date(2026, 4, 23),
        date(2026, 5, 7),
        date(2026, 5, 14),
    ]
    rows = _weekly(date(2026, 12, 31), date(2027, 1, 28))
    kept = [d for d, _ in apply_seasonal_biweekly(rows, WINTER, "MHM_43E_A")]
    assert kept == [date(2026, 12, 31), date(2027, 1, 14), date(2027, 1, 28)]


def test_sector_without_phase_stays_weekly():
    """No A/B suffix: keep every week rather than guess which ones to drop."""
    rows = _weekly(date(2026, 11, 5), date(2026, 11, 26))
    assert apply_seasonal_biweekly(rows, WINTER, "XYZ-1") == rows


@pytest.mark.parametrize(
    ("today", "last"),
    [
        ("2026-07-23", date(2026, 12, 31)),
        ("2026-12-24", date(2027, 1, 21)),
    ],
)
def test_undated_weekly_message_runs_at_least_four_weeks_ahead(today, last):
    """The feed states no end date, so January must not be empty on 24 December."""
    with freeze_time(today):
        assert max(parse(MHM_43E_A_WASTE)) == last


@freeze_time("2026-12-24")
def test_winter_biweekly_carries_on_over_new_year():
    """The added weeks of 2027 stay on the season's every-other-week rhythm."""
    dates = _waste("MHM_43E_A", MHM_43E_A_WASTE, MHM_WINTER_NOTE)
    assert [d for d in dates if d >= date(2026, 12, 1)] == [
        date(2026, 12, 3),
        date(2026, 12, 17),
        date(2026, 12, 31),
        date(2027, 1, 14),
    ]


@freeze_time("2026-12-24")
@pytest.mark.parametrize(
    "message",
    [
        ANJ1_GREEN,
        LSL4_GREEN,
        MTN1_GREEN,
        "Collection day(s) in 2026 :  Wednesday from April 22 to November 25",
    ],
)
def test_message_for_a_named_year_is_not_carried_over(message):
    """MTN-1 and the last message take the weekly branch but are headed 2026."""
    assert {d.year for d in parse(message)} == {2026}
