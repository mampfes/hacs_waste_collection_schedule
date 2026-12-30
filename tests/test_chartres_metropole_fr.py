"""Corner-case tests for the Chartres Métropole source.

The recorded cassettes under ``tests/fixtures/chartres_metropole_fr`` cover the
HTTP round-trip, but they can only assert that the replay yields *valid*
collections. The date arithmetic the provider's prose implies — ISO-week parity,
the April-November garden window, "Nth weekday of even months" and the
bank-holiday shift — is exercised here instead, with no network access.

This file is intentionally not added to pytest.ini; run it explicitly with:

    python -m pytest tests/test_chartres_metropole_fr.py -q
"""

import os
import sys
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, PropertyMock, patch

import pytest
from bs4 import BeautifulSoup
from freezegun import freeze_time

sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(__file__),
        "..",
        "custom_components",
        "waste_collection_schedule",
    ),
)

from waste_collection_schedule import recurrence
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.source import chartres_metropole_fr as cm

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

LEVES_PARAGRAPHS = [
    "Ordures ménagères - (secteur bacs) : mardi matin (sortie des déchets : la veille après 19h)",
    "Ordures ménagères - (secteur sacs) : mardi et vendredi (sortie des déchets : la veille après 19h)",
    "Emballages ménagers et papiers (bacs et sacs) : mercredi matin (sortie des déchets : la veille après 19h)",
    (
        "Encombrants : Le 2ème jeudi des mois pairs : jeudi 12 février, jeudi 9 avril, "
        "jeudi 11 juin, jeudi 13 août, jeudi 8 octobre et jeudi 10 décembre 2026 "
        "(sortie des déchets : la veille après 19h)."
    ),
    (
        "Déchets végétaux : jeudi (sortie des déchets : la veille après 19h) "
        "uniquement d’avril à fin novembre."
    ),
]

FROZEN_DAY = "2026-10-01"

# A representative snapshot of the page after the 2027 transition announcement:
# the old schedule (old colon format) followed by the new schedule (`<br>`-based
# format), each under its own validity heading.
LEVES_TRANSITION_PARAGRAPHS = [
    "<strong>Consignes de collecte applicables JUSQU'AU 4 janvier 2027</strong>",
    (
        "<strong>Ordures ménagères - (secteur bacs) : </strong>mardi matin "
        "(sortie des déchets : la veille après 19h)"
    ),
    (
        "<strong>Ordures ménagères - (secteur sacs) : </strong>mardi et vendredi "
        "(sortie des déchets : la veille après 19h)"
    ),
    (
        "<strong>Emballages ménagers et papiers (bacs et sacs) : </strong>"
        "mercredi matin (sortie des déchets : la veille après 19h)"
    ),
    (
        "<strong>Encombrants : </strong>Le 2ème jeudi des mois pairs : jeudi 12 "
        "février, jeudi 9 avril, jeudi 11 juin, jeudi 13 août, jeudi 8 octobre et "
        "jeudi 10 décembre 2026 (sortie des déchets : la veille après 19h)."
    ),
    (
        "<strong>Déchets végétaux : </strong>jeudi (sortie des déchets : la veille "
        "après 19h) uniquement d’avril à fin novembre."
    ),
    ("<strong>Consignes de collecte applicables À PARTIR DU 4 janvier 2027</strong>"),
    (
        "<strong><br/> Ordures ménagères (secteur bacs)</strong><br/> Lundi matin"
        "<br/> Sortie des déchets : la veille après 19h"
    ),
    (
        "<strong><br/> Ordures ménagères (secteur sacs)</strong><br/> Lundi et "
        "jeudi matin<br/> Sortie des déchets : la veille après 19h"
    ),
    (
        "<strong><br/> Emballages ménagers et papiers</strong><br/> Mercredi matin"
        "<br/> Sortie des déchets : la veille après 19h"
    ),
    (
        "<strong><br/> Encombrants</strong><br/> Les jeudis 11 mars, 17 juin, "
        "9 septembre et 16 décembre 2027<br/> Sortie des déchets : la veille "
        "après 19h"
    ),
    (
        "<strong><br/> Déchets végétaux</strong><br/> Jeudi matin, une semaine sur "
        "deux | en avril, mai, juin, septembre, octobre, novembre<br/> Sortie des "
        "déchets : la veille après 19h"
    ),
]

# Future page once the old block is gone: only the new instructions remain.
LEVES_NEW_ONLY_PARAGRAPHS = LEVES_TRANSITION_PARAGRAPHS[7:]

# Chartres' new garden round is on Monday, so its fortnightly phase starts on
# the first Monday of April (2027-04-05) rather than Lèves' first Thursday.
CHARTRES_NEW_ONLY_PARAGRAPHS = [
    (
        "<strong><br/> Ordures ménagères (secteur bacs)</strong><br/> Jeudi matin"
        "<br/> Sortie des déchets : la veille après 19h"
    ),
    (
        "<strong><br/> Ordures ménagères (secteur sacs)</strong><br/> Lundi et "
        "jeudi matin<br/> Sortie des déchets : la veille après 19h"
    ),
    (
        "<strong><br/> Emballages ménagers et papiers</strong><br/> Mercredi matin"
        "<br/> Sortie des déchets : la veille après 19h"
    ),
    (
        "<strong><br/> Encombrants</strong><br/> Les mardis 9 mars, 15 juin, "
        "7 septembre et 14 décembre 2027<br/> Sortie des déchets : la veille "
        "après 19h"
    ),
    (
        "<strong><br/> Déchets végétaux</strong><br/> Lundi matin, une semaine sur "
        "deux | en avril, mai, juin, septembre, octobre, novembre<br/> Sortie des "
        "déchets : la veille après 19h"
    ),
]


def _tag(text: str):
    return BeautifulSoup(f"<p>{text}</p>", "html.parser").p


def _container(paragraphs):
    return BeautifulSoup(_html(paragraphs), "html.parser").select_one(
        ".fiche-description"
    )


def _schedules(text: str, **params):
    source = cm.Source(commune=params.pop("commune", "Lèves"), **params)
    return list(cm._describe(_tag(text), source))


class FakeResponse:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass


def _html(paragraphs):
    body = "".join(f"<p>{p}</p>" for p in paragraphs)
    return f'<html><body><div class="fiche-description my-4">{body}</div></body></html>'


def _fetch_html(html: str, commune: str = "Lèves", **params):
    session = MagicMock()
    session.get.return_value = FakeResponse(html)
    with patch.object(
        cm.Source, "session", new_callable=PropertyMock, return_value=session
    ):
        return cm.Source(commune=commune, **params).fetch()


# ---------------------------------------------------------------------------
# Normalisation / validation helpers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Bailleau-L’Évêque", "bailleau l eveque"),
        ("Ollé", "olle"),
        ("  Chartres   hypercentre  ", "chartres hypercentre"),
        ("Saint-Léger-des-Aubées", "saint leger des aubees"),
    ],
)
def test_normalize(value, expected):
    assert cm._normalize(value) == expected


def test_secteur_is_an_optional_dropdown():
    (param,) = [p for p in cm.Source.PARAMS if "secteur" in p.fields]
    assert param.widget == "select"
    assert param.options == ["bacs", "sacs"]
    assert param.required is False


@pytest.mark.parametrize("value", ["bacs", "BACS", "bacs "])
def test_describe_normalises_secteur(value):
    assert {s.key for s in _schedules(LEVES_PARAGRAPHS[0], secteur=value)} == {
        "Ordures ménagères (bacs)"
    }


def test_weekdays_preserve_order_and_deduplicate():
    assert cm._weekdays("mardi et vendredi matin") == [
        recurrence.WEEKDAYS["mardi"],
        recurrence.WEEKDAYS["vendredi"],
    ]
    assert cm._weekdays("jeudi jeudi") == [recurrence.WEEKDAYS["jeudi"]]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("encombrants : 2eme jeudi des mois pairs", (2, recurrence.WEEKDAYS["jeudi"])),
        (
            "encombrants : 1er vendredi des mois pairs",
            (1, recurrence.WEEKDAYS["vendredi"]),
        ),
        ("encombrants : 4eme mardi des mois pairs", (4, recurrence.WEEKDAYS["mardi"])),
        (
            "encombrants : 3ème vendredi des mois pairs",
            (3, recurrence.WEEKDAYS["vendredi"]),
        ),
    ],
)
def test_encombrants_rule(text, expected):
    assert cm._encombrants_rule(cm._normalize(text)) == expected


def test_encombrants_rule_absent():
    assert cm._encombrants_rule(cm._normalize("mardi 27 janvier 2026")) is None


def test_explicit_dates_share_year():
    body = cm._normalize("mardi 27 janvier et jeudi 9 juillet 2026")
    assert cm._explicit_dates(body, date(2026, 7, 29)) == [
        date(2026, 1, 27),
        date(2026, 7, 9),
    ]


def test_explicit_dates_infer_year():
    body = cm._normalize("jeudi 12 février et jeudi 9 avril")
    assert cm._explicit_dates(body, date(2026, 7, 29)) == [
        date(2027, 2, 12),
        date(2027, 4, 9),
    ]


def test_page_url_accepts_display_name():
    assert cm._page_url("Lèves").endswith("/leves-collecte")  # codespell:ignore leves


def test_page_url_unknown_commune_raises_with_suggestions():
    with pytest.raises(SourceArgumentNotFoundWithSuggestions) as exc:
        cm._page_url("Nowhere")
    assert "Lèves" in list(exc.value.suggestions)


# ---------------------------------------------------------------------------
# Schedule projection
# ---------------------------------------------------------------------------


@freeze_time(FROZEN_DAY)
def test_describe_household_weekly_single_sector():
    schedules = _schedules("Ordures ménagères : lundi matin (sortie des déchets)")
    assert len(schedules) == 1
    schedule = schedules[0]
    assert schedule.key == cm.GENERAL_KEY
    assert schedule.iso_week_parity is None
    assert schedule.start == date(2026, 10, 5)  # the next Monday


@freeze_time(FROZEN_DAY)
def test_describe_household_dual_sector_labels():
    schedules = _schedules(LEVES_PARAGRAPHS[0])
    schedules += _schedules(LEVES_PARAGRAPHS[1])
    keys = {s.key for s in schedules}
    assert keys == {"Ordures ménagères (bacs)", "Ordures ménagères (sacs)"}


@freeze_time(FROZEN_DAY)
def test_describe_secteur_filter():
    schedules = _schedules(LEVES_PARAGRAPHS[0], secteur="sacs")
    schedules += _schedules(LEVES_PARAGRAPHS[1], secteur="sacs")
    keys = {s.key for s in schedules}
    assert keys == {"Ordures ménagères (sacs)"}


@freeze_time(FROZEN_DAY)
def test_describe_container_household_waste_skipped():
    assert _schedules("Ordures ménagères : dépôt en conteneur") == []


@freeze_time(FROZEN_DAY)
def test_describe_packaging_even_week():
    schedules = _schedules(
        "Emballages ménagers et papiers : vendredi après-midi - semaine paire "
        "(sortie des déchets : avant 13h)"
    )
    assert schedules[0].iso_week_parity == "even"


@freeze_time(FROZEN_DAY)
def test_describe_packaging_odd_week():
    schedules = _schedules(
        "Emballages ménagers et papiers : mardi après-midi - semaine impaire "
        "(sortie des déchets : avant 13h)"
    )
    assert schedules[0].iso_week_parity == "odd"


@freeze_time(FROZEN_DAY)
def test_describe_garden_window_is_april_to_november():
    schedules = _schedules(
        "Déchets végétaux : jeudi (sortie des déchets : la veille après 19h) "
        "uniquement d’avril à fin novembre."
    )
    assert schedules
    for schedule in schedules:
        assert schedule.step == recurrence.WEEKLY
        assert schedule.start.weekday() == recurrence.WEEKDAYS["jeudi"]
        # The window never leaves April-November; the 26-week horizon may cap it.
        assert 4 <= schedule.not_before.month <= 11
        assert 4 <= schedule.until.month <= 11
        assert schedule.not_before <= schedule.until


@freeze_time(FROZEN_DAY)
def test_describe_garden_point_apport_skipped():
    assert (
        _schedules(
            "Déchets végétaux : dépôt en point d'apport volontaire uniquement "
            "d'avril à fin novembre ."
        )
        == []
    )


@freeze_time(FROZEN_DAY)
def test_describe_encombrants_rule_is_even_months_only():
    schedules = _schedules(
        "Encombrants : Le 2ème jeudi des mois pairs (sortie des déchets : la veille "
        "après 19h)."
    )
    assert len(schedules) == 1
    extra = schedules[0].extra
    assert extra
    assert all(d.month in {2, 4, 6, 8, 10, 12} for d in extra)
    assert all(d.weekday() == recurrence.WEEKDAYS["jeudi"] for d in extra)


@freeze_time(FROZEN_DAY)
def test_describe_encombrants_explicit_dates_only():
    schedules = _schedules(
        "Encombrants : mardi 1 décembre 2026 (sortie des déchets : la veille)"
    )
    assert schedules[0].extra == (date(2026, 12, 1),)


# ---------------------------------------------------------------------------
# 2027 schedule transition and new page format
# ---------------------------------------------------------------------------


def test_parse_period_heading():
    assert cm._parse_period_heading(
        cm._normalize("Consignes de collecte applicables JUSQU'AU 4 janvier 2027")
    ) == ("until", date(2027, 1, 4))
    assert cm._parse_period_heading(
        cm._normalize("Consignes de collecte applicables À PARTIR DU 4 janvier 2027")
    ) == ("from", date(2027, 1, 4))


def test_sections_split_old_and_new_periods():
    sections = cm._sections(_container(LEVES_TRANSITION_PARAGRAPHS))
    assert [(start, end) for start, end, _ in sections] == [
        (None, date(2027, 1, 3)),
        (date(2027, 1, 4), None),
    ]


def test_unheaded_old_block_ends_before_new_heading():
    # Mainvilliers and Morancez currently omit the "JUSQU'AU" heading even
    # though their old block still precedes the new one.
    sections = cm._sections(
        _container(
            [
                "Ordures ménagères : vendredi après-midi",
                *LEVES_TRANSITION_PARAGRAPHS[6:],
            ]
        )
    )
    assert [(start, end) for start, end, _ in sections] == [
        (None, date(2027, 1, 3)),
        (date(2027, 1, 4), None),
    ]


def test_new_format_paragraph_without_colon_is_parsed():
    with freeze_time("2027-01-04"):
        schedules = _schedules(
            "<strong><br/> Ordures ménagères (secteur bacs)</strong><br/> "
            "Lundi matin<br/> Sortie des déchets : la veille après 19h"
        )
    assert len(schedules) == 1
    assert schedules[0].key == "Ordures ménagères (bacs)"
    assert schedules[0].start == date(2027, 1, 4)


@freeze_time("2027-01-04")
@pytest.mark.parametrize(
    ("instructions", "expected_parity"),
    [
        ("Vendredi matin │semaine impaire", "odd"),
        ("Vendredi matin │semaine paire", "even"),
        ("Mercredi après-midi │semaine paire", "even"),
    ],
)
def test_new_format_packaging_parity_with_bar_separator(instructions, expected_parity):
    (schedule,) = _schedules(
        "<strong><br/> Emballages ménagers et papiers</strong><br/> "
        f"{instructions}<br/> Sortie des déchets : avant 13h"
    )
    assert schedule.key == cm.PACKAGING_KEY
    assert schedule.iso_week_parity == expected_parity


@freeze_time("2027-01-04")
def test_new_format_multiple_weekdays_without_matin():
    schedules = _schedules(
        "<strong><br/> Ordures ménagères</strong><br/> Lundi et jeudi"
        "<br/> Sortie des déchets : avant 13h"
    )
    assert [schedule.start for schedule in schedules] == [
        date(2027, 1, 4),
        date(2027, 1, 7),
    ]
    assert {schedule.key for schedule in schedules} == {cm.GENERAL_KEY}


@freeze_time("2027-01-04")
def test_new_format_container_household_waste_skipped():
    assert (
        _schedules("<strong><br/> Ordures ménagères</strong><br/> Dépôt en conteneur")
        == []
    )


@freeze_time("2027-01-04")
def test_new_format_garden_point_apport_skipped():
    assert (
        _schedules(
            "<strong><br/> Déchets végétaux</strong><br/> Dépôt en point "
            "d'apport volontaire Du 1er avril au 30 novembre 2027"
        )
        == []
    )


@freeze_time("2027-01-04")
def test_new_format_single_bulky_date():
    schedules = _schedules(
        "<strong><br/> Encombrants</strong><br/> Jeudi 3 juin 2027"
        "<br/> Sortie des déchets : la veille après 19h"
    )
    assert schedules[0].extra == (date(2027, 6, 3),)


@freeze_time("2026-12-15")
def test_from_only_section_does_not_project_before_boundary():
    entries = _fetch_html(
        _html(
            [
                (
                    "<strong>Consignes de collecte applicables À PARTIR DU "
                    "4 janvier 2027</strong>"
                ),
                (
                    "<strong><br/> Ordures ménagères</strong><br/> Lundi matin"
                    "<br/> Sortie des déchets : la veille après 19h"
                ),
            ]
        )
    )
    assert entries
    assert min(entry.date for entry in entries) == date(2027, 1, 4)


@freeze_time("2026-12-15")
def test_transition_respects_both_section_windows():
    entries = _fetch_html(_html(LEVES_TRANSITION_PARAGRAPHS))
    dates_by_type: dict[str, set[date]] = {}
    for entry in entries:
        dates_by_type.setdefault(entry.type, set()).add(entry.date)

    general = dates_by_type["General Waste"]
    # Old Tuesday rounds stop before 4 January; the new Monday round starts on
    # 4 January and Tuesday is no longer a collection day.
    assert date(2026, 12, 15) in general
    assert date(2026, 12, 29) in general
    assert date(2027, 1, 4) in general
    assert date(2027, 1, 5) not in general
    assert date(2027, 1, 7) in general
    assert date(2027, 1, 8) not in general  # old Friday sacs round is gone

    # Wednesday packaging runs continuously across the change.
    assert {date(2026, 12, 30), date(2027, 1, 6)} <= dates_by_type["Recycling"]

    # New fortnightly garden round starts on the first Thursday of April.
    assert date(2027, 4, 1) in dates_by_type["Garden Waste"]
    assert date(2027, 4, 15) in dates_by_type["Garden Waste"]
    assert date(2027, 4, 8) not in dates_by_type["Garden Waste"]


@freeze_time("2027-01-05")
def test_transition_page_after_change_ignores_expired_section():
    entries = _fetch_html(_html(LEVES_TRANSITION_PARAGRAPHS))
    assert entries
    assert min(entry.date for entry in entries) >= date(2027, 1, 5)

    general = {entry.date for entry in entries if entry.type == "General Waste"}
    # The old Tuesday/Friday rounds are no longer projected after 4 January;
    # only the new Monday/Thursday rounds remain.
    assert date(2027, 1, 5) not in general
    assert date(2027, 1, 7) in general
    assert date(2027, 1, 8) not in general

    garden = {entry.date for entry in entries if entry.type == "Garden Waste"}
    assert date(2027, 4, 1) in garden


@freeze_time("2026-10-01")
def test_legacy_single_block_page_without_headings_still_parses():
    # Pre-transition pages had one unheaded block in the old colon format.
    assert [
        (start, end) for start, end, _ in cm._sections(_container(LEVES_PARAGRAPHS))
    ] == [(None, None)]

    entries = _fetch_html(_html(LEVES_PARAGRAPHS))
    dates_by_type: dict[str, set[date]] = {}
    for entry in entries:
        dates_by_type.setdefault(entry.type, set()).add(entry.date)

    assert date(2026, 10, 6) in dates_by_type["General Waste"]
    assert date(2026, 10, 7) in dates_by_type["Recycling"]
    assert date(2026, 10, 8) in dates_by_type["Garden Waste"]
    assert date(2026, 12, 10) in dates_by_type["Bulky Waste"]


@freeze_time("2027-01-04")
def test_future_single_entry_page_without_heading_parses_new_format():
    # Once the "À PARTIR DU" heading disappears, the page is one unheaded
    # block again, just using the new `<br>` paragraph format.
    assert [
        (start, end)
        for start, end, _ in cm._sections(_container(LEVES_NEW_ONLY_PARAGRAPHS))
    ] == [(None, None)]

    entries = _fetch_html(_html(LEVES_NEW_ONLY_PARAGRAPHS))
    dates_by_type: dict[str, set[date]] = {}
    for entry in entries:
        dates_by_type.setdefault(entry.type, set()).add(entry.date)

    assert date(2027, 1, 4) in dates_by_type["General Waste"]
    assert date(2027, 1, 7) in dates_by_type["General Waste"]
    assert date(2027, 1, 6) in dates_by_type["Recycling"]
    assert date(2027, 3, 11) in dates_by_type["Bulky Waste"]
    assert date(2027, 6, 17) in dates_by_type["Bulky Waste"]

    garden = dates_by_type["Garden Waste"]
    assert date(2027, 4, 1) in garden
    assert date(2027, 4, 15) in garden
    assert not any(d.month in {7, 8} for d in garden)


@freeze_time("2027-01-04")
def test_chartres_new_fortnightly_phase_starts_first_monday_of_april():
    entries = _fetch_html(_html(CHARTRES_NEW_ONLY_PARAGRAPHS), commune="Chartres")
    garden = {e.date for e in entries if e.type == "Garden Waste"}
    assert {date(2027, 4, 5), date(2027, 4, 19), date(2027, 5, 3)} <= garden
    assert date(2027, 4, 12) not in garden


def test_garden_parses_explicit_month_list_and_fortnightly_step():
    with freeze_time("2027-01-04"):
        (schedule,) = _schedules(LEVES_NEW_ONLY_PARAGRAPHS[-1])
    assert schedule.key == cm.GARDEN_KEY
    assert schedule.step == recurrence.FORTNIGHTLY
    assert cm._garden_months(
        cm._normalize(
            "Jeudi matin, une semaine sur deux | en avril, mai, juin, septembre, "
            "octobre, novembre"
        )
    ) == [4, 5, 6, 9, 10, 11]


# ---------------------------------------------------------------------------
# Bank-holiday shift
# ---------------------------------------------------------------------------


def _adjust(day: date, key: str = cm.GENERAL_KEY) -> date | None:
    return cm._adjust(day, key, SimpleNamespace())


def test_adjust_normal_week_unchanged():
    assert _adjust(date(2026, 7, 7)) == date(2026, 7, 7)
    assert _adjust(date(2026, 7, 10)) == date(2026, 7, 10)


def test_adjust_holiday_on_collection_day():
    # 2026-11-11 is a Wednesday (Armistice).
    assert _adjust(date(2026, 11, 11)) == date(2026, 11, 12)


def test_adjust_collection_after_holiday_in_same_week():
    assert _adjust(date(2026, 11, 12)) == date(2026, 11, 13)
    assert _adjust(date(2026, 11, 13)) == date(2026, 11, 14)


def test_adjust_collection_before_holiday_is_untouched():
    # Tuesday 2026-11-10 precedes the 11th holiday in the same week.
    assert _adjust(date(2026, 11, 10)) == date(2026, 11, 10)


def test_adjust_monday_holiday_moves_whole_working_week():
    # Lundi de Pâques 2026-04-06.
    assert _adjust(date(2026, 4, 7)) == date(2026, 4, 8)
    assert _adjust(date(2026, 4, 8)) == date(2026, 4, 9)
    assert _adjust(date(2026, 4, 9)) == date(2026, 4, 10)
    assert _adjust(date(2026, 4, 10)) == date(2026, 4, 11)


def test_adjust_friday_holiday_only_moves_that_day():
    # Fête du Travail 2026-05-01 (Friday).
    assert _adjust(date(2026, 4, 30)) == date(2026, 4, 30)
    assert _adjust(date(2026, 5, 1)) == date(2026, 5, 2)


def test_adjust_ascension_thursday():
    assert _adjust(date(2026, 5, 13)) == date(2026, 5, 13)
    assert _adjust(date(2026, 5, 14)) == date(2026, 5, 15)
    assert _adjust(date(2026, 5, 15)) == date(2026, 5, 16)


def test_adjust_weekend_holiday_does_not_move_weekday_collection():
    # Assomption 2026-08-15 (Saturday) and Toussaint 2026-11-01 (Sunday).  # codespell:ignore assomption
    assert _adjust(date(2026, 8, 14)) == date(2026, 8, 14)
    assert _adjust(date(2026, 8, 17)) == date(2026, 8, 17)
    assert _adjust(date(2026, 10, 30)) == date(2026, 10, 30)


def test_adjust_across_year_boundary():
    # 2027-01-01 (Friday) is in the ISO week starting 2026-12-28.
    assert _adjust(date(2027, 1, 1)) == date(2027, 1, 2)


def test_adjust_bulky_waste_is_never_shifted():
    # 2nd Thursday of April 2026 is 2026-04-09, inside the Easter week.
    assert _adjust(date(2026, 4, 9), key=cm.BULKY_KEY) == date(2026, 4, 9)


def test_adjust_new_rule_keeps_collections_on_holidays():
    # Easter Monday 2027-03-29: Tuesday's collection is not shifted.
    assert _adjust(date(2027, 3, 30)) == date(2027, 3, 30)
    # Ascension 2027-05-06 (Thursday): the Thursday collection stays put.
    assert _adjust(date(2027, 5, 6)) == date(2027, 5, 6)
    # Pentecost Monday 2027-05-17 and Armistice 2027-11-11 are also kept.
    assert _adjust(date(2027, 5, 17)) == date(2027, 5, 17)
    assert _adjust(date(2027, 11, 11)) == date(2027, 11, 11)


def test_adjust_old_rule_applies_until_4_january_2027():
    # New Year's Day 2027 (Friday) is still under the old week-shift rule.
    assert _adjust(date(2027, 1, 1)) == date(2027, 1, 2)


def test_adjust_still_reports_on_new_year_and_labour_day():
    # 1 May 2028 is a Monday, inside the new-rule period but still reported.
    assert _adjust(date(2028, 5, 1)) == date(2028, 5, 2)


# ---------------------------------------------------------------------------
# End-to-end pipeline (mocked transport)
# ---------------------------------------------------------------------------


@freeze_time(FROZEN_DAY)
def test_fetch_honours_bank_holidays_and_parity():
    session = MagicMock()
    session.get.return_value = FakeResponse(_html(LEVES_PARAGRAPHS))
    with patch.object(
        cm.Source, "session", new_callable=PropertyMock, return_value=session
    ):
        entries = cm.Source(commune="Lèves").fetch()

    dates_by_type: dict[str, set[date]] = {}
    for entry in entries:
        dates_by_type.setdefault(entry.type, set()).add(entry.date)

    # Tuesday household waste precedes the 11 Nov holiday in the same week.
    assert date(2026, 11, 10) in dates_by_type["General Waste"]
    # Wednesday packaging -> Thursday.
    assert date(2026, 11, 12) in dates_by_type["Recycling"]
    assert date(2026, 11, 11) not in dates_by_type["Recycling"]
    # Thursday garden waste -> Friday.
    assert date(2026, 11, 13) in dates_by_type["Garden Waste"]
    # 2nd Thursday of even months is not shifted.
    assert date(2026, 12, 10) in dates_by_type["Bulky Waste"]


@freeze_time(FROZEN_DAY)
def test_fetch_rejects_unknown_commune_without_network():
    session = MagicMock()
    with patch.object(
        cm.Source, "session", new_callable=PropertyMock, return_value=session
    ):
        with pytest.raises(SourceArgumentNotFoundWithSuggestions):
            cm.Source(commune="Nowhere").fetch()
    session.get.assert_not_called()
