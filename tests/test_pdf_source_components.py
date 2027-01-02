"""Offline tests for the components the 2026 PDF sources added.

``PdfMonthRows``, ``retrievers.yearly_links``, ``lookups.normalize_loose``,
``TextGroupedDates(end_pattern=...)``, ``EachResponse(then=...)`` and the
``codes`` / ``weekday_order`` options of ``DayGridCalendarParser`` and
``PdfRoundMonthGrid``.
"""

import base64
import datetime
import json
import os
import re
import sys
from html import escape
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar
from zipfile import ZipFile

import pytest
from freezegun import freeze_time

sys.path.append(
    os.path.join(
        os.path.dirname(__file__), "../custom_components/waste_collection_schedule"
    )
)

from waste_collection_schedule import (
    lookups,
    parsers,
    preprocessors,
    retrievers,
)
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import PdfRow, PdfWord
from waste_collection_schedule.response_shape import ResponseShapeError
from waste_collection_schedule.service.EastLindseyCalendar import (
    GardenCalendarParser,
    garden_calendar_urls,
)
from waste_collection_schedule.service.PdfTextCalendar import (
    GERMAN_WEEKDAY_ORDER,
    DayGridCalendarParser,
)

D = datetime.date


def test_marked_pdf_distinguishes_stroke_and_fill_palettes():
    response = SimpleNamespace(content=_marked_calendar_pdf())
    rows = _marked_parser(stroke_colors={"outlined": ((1, 0, 0),)})(response)
    assert {(r["date"], r["type"]) for r in rows} == {
        (D(2026, 1, 26), "general"),
        (D(2026, 1, 26), "outlined"),
    }


def test_marked_pdf_duplicate_day_repair_requires_an_explicit_limit_and_a_missing_number():
    response = SimpleNamespace(
        content=_marked_calendar_pdf(marked_day=(1, 16), duplicate_days={(1, 16): 17})
    )
    with pytest.raises(ValueError, match="differs from grid"):
        _marked_parser()(response)
    rows = _marked_parser(max_duplicate_day_repairs=1)(response)
    assert {r["date"] for r in rows} == {D(2026, 1, 16)}
    two_errors = SimpleNamespace(
        content=_marked_calendar_pdf(duplicate_days={(1, 16): 17, (2, 10): 11})
    )
    with pytest.raises(ValueError, match="differs from grid"):
        _marked_parser(max_duplicate_day_repairs=1)(two_errors)
    with pytest.raises(ValueError, match="Incomplete printed grid"):
        _marked_parser(max_duplicate_day_repairs=1)(
            SimpleNamespace(content=_marked_calendar_pdf(bad_day=(1, 16)))
        )


@freeze_time("2026-12-29")
def test_newest_link_is_not_told_by_a_record_number_in_the_url() -> None:
    from waste_collection_schedule import lookups

    page = (
        '<a href="/dl/city/2094/1049_Solt_Hulladeknaptar2025.pdf">Solt 2026</a>'
        '<a href="/dl/city/2714/6320_Solt_Hulladéknaptár2027.pdf">Solt 2027</a>'
        '<a href="/dl/city/2050/Pilis_2027.pdf">Pilis</a>'
        '<a href="/dl/city/2760/Pilis_2026.pdf">Pilis</a>'
    )
    pick = lookups.link_pick(
        "town", newest=True, label=lambda tag: tag.get_text().split()[0]
    )
    response = SimpleNamespace(text=page, url="https://example.com/")
    assert "Solt_Hulladéknaptár2027" in pick(response, town="Solt")
    assert "Pilis_2027" in pick(response, town="Pilis")


def test_month_grid_reads_carelessly_typed_days() -> None:
    from waste_collection_schedule.parsers import PdfTextFragment, PdfWordLayout
    from waste_collection_schedule.preprocessors import PdfRoundMonthGrid

    months = "Január Február Március Április Május Június Július Augusztus".split()
    months += ["Szeptember", "Október", "November", "December"]
    cells = {1: "4.18", 2: "2", 3: "5,12,,19", 4: "2,3O", 5: "2027."}
    words = [PdfTextFragment(0, m, 100 + 50 * n, 500) for n, m in enumerate(months, 1)]
    words += [PdfTextFragment(0, c, 100 + 50 * n, 480) for n, c in cells.items()]
    words.append(PdfTextFragment(0, ",16", 206, 480))
    lines = [
        PdfTextFragment(0, "2027. évi", 300, 520),
        PdfTextFragment(0, "Szelektív", 90, 480),
    ]

    def read(**options: Any) -> list[str]:
        grid = PdfRoundMonthGrid(
            labels={"Szelektív": "S"},
            block_start="S",
            year_pattern=r"(20\d\d)\. évi",
            **options,
        )
        [block] = grid([PdfWordLayout(lines, words, [])])
        return [f"{date:%m-%d}" for date, _label in block.rows]

    assert sorted(read(loose_days=True)) == [
        *("01-04", "01-18", "02-02", "02-16", "03-05", "03-12", "03-19"),
        *("04-02", "04-30"),
    ]
    assert read() == ["02-02"]


def test_edinburgh_printed_markers_keep_christmas_shift_and_the_january_grid_date():
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule import waste_types as wt
    from waste_collection_schedule.source.edinburgh_gov_uk import Source

    case = "Princess Mary Road"
    with cassette.replaying(fixture_path("edinburgh_gov_uk", case)):
        rows = Source(**Source.TEST_CASES[case]).fetch()
    pairs = {(r.date, r.waste_type.id) for r in rows}
    assert len(rows) == 78
    assert (D(2026, 1, 16), wt.RECYCLABLES.id) in pairs
    assert (D(2026, 1, 16), wt.GLASS.id) in pairs
    assert not any(day == D(2026, 1, 17) for day, _ in pairs)
    assert (D(2026, 12, 26), wt.GENERAL_WASTE.id) in pairs
    assert (D(2026, 12, 25), wt.GENERAL_WASTE.id) not in pairs


def test_edinburgh_rejects_an_expired_calendar():
    from waste_collection_schedule.source.edinburgh_gov_uk import _current_year

    with freeze_time("2027-01-01"), pytest.raises(ValueError, match="this year"):
        list(_current_year([{"date": D(2026, 12, 26)}], None))


def _grand_lieu_calendar():
    """A complete synthetic published table, with a retained holiday pickup."""
    import calendar

    from waste_collection_schedule.parsers import (
        PdfTextFragment,
        PdfVector,
        PdfWordLayout,
    )
    from waste_collection_schedule.service.FrenchColourCalendar import _MONTHS

    line = PdfTextFragment
    colours = ((0.98, 0.84, 0.79), (0.86, 0.89, 0.93))
    lines = [line(0, "2026", 5, 600), line(0, "Jours fériés : samedi suivant", 5, 580)]
    vectors, words = [], []
    for index, (name, day, parity) in enumerate(
        [
            ("GENESTON", "Lundi", 0),
            ("LE BIGNON", "Lundi", 1),
            ("MONTBERT", "Vendredi", 1),
            ("SAINT LUMINE", "Vendredi", 0),
        ]
    ):
        y = 400 - index * 30
        lines.append(line(0, name, 20, y))
        weekday = line(0, day, 70, y)
        words.append(weekday)
        vectors.append(PdfVector(0, 60, y - 5, 80, y + 5, None, colours[parity]))
    for month, name in enumerate(_MONTHS, 1):
        x = 130 + month * 60
        words.append(line(0, name.upper(), x, 550))
        for day in range(1, calendar.monthrange(2026, month)[1] + 1):
            d = D(2026, month, day)
            y = 530 - day * 10
            p = line(0, f"{'LMMJVSD'[d.weekday()]} {day}", x, y)
            lines.append(p)
            vectors.append(
                PdfVector(
                    0,
                    x - 25,
                    y - 4,
                    x + 25,
                    y + 4,
                    None,
                    colours[d.isocalendar().week % 2],
                )
            )
            if d in {D(2026, 4, 6), D(2026, 5, 8), D(2026, 12, 25)}:
                lines.append(line(0, "Férié", x + 10, y))
    return PdfWordLayout(lines, words, vectors)


@pytest.mark.parametrize(
    "commune,expected,absent",
    [
        ("Geneston", D(2026, 5, 25), D(2026, 5, 30)),
        ("Le Bignon", D(2026, 4, 11), D(2026, 4, 6)),
        ("Montbert", D(2026, 5, 9), D(2026, 5, 8)),
        ("Saint Lumine de Coutais", D(2026, 12, 26), D(2026, 12, 25)),
    ],
)
def test_french_calendar_holiday_replacements_and_retained_collections(
    commune, expected, absent
):
    from waste_collection_schedule.service.FrenchColourCalendar import grand_lieu_rows

    rows = grand_lieu_rows(
        [_grand_lieu_calendar()], SimpleNamespace(params={"municipality": commune})
    )
    assert (expected, "general") in rows
    assert (expected, "recycling") in rows
    assert (absent, "general") not in rows


def test_french_calendar_rejects_missing_printed_dates():
    from waste_collection_schedule.service.FrenchColourCalendar import grand_lieu_rows

    document = _grand_lieu_calendar()
    document.lines.remove(next(p for p in document.lines if p.text == "J 1"))
    with pytest.raises(ResponseShapeError, match="incomplete day grid"):
        grand_lieu_rows(
            [document], SimpleNamespace(params={"municipality": "Geneston"})
        )


def test_french_calendar_area_matching_uses_polygon_not_overlapping_bounds():
    from waste_collection_schedule.parsers import PdfPolygon, PdfTextFragment
    from waste_collection_schedule.service.FrenchColourCalendar import (
        _contains,
        _normalise,
    )

    area = PdfPolygon(
        0, 0, 0, 10, 10, None, (1, 0, 0), points=((0, 0), (10, 0), (0, 10), (0, 0))
    )
    assert _contains(area, PdfTextFragment(0, "A", 2, 2))
    assert not _contains(area, PdfTextFragment(0, "B", 8, 8))
    assert _normalise("Beillé") == "beille"


def test_french_calendar_year_does_not_treat_an_address_number_as_a_year():
    from waste_collection_schedule.parsers import PdfTextFragment
    from waste_collection_schedule.service.FrenchColourCalendar import _year

    document = _grand_lieu_calendar()
    document.lines.append(PdfTextFragment(0, "2033 Route de Connerré", 50, 20))
    document.words.append(PdfTextFragment(0, "2033", 50, 20))
    assert _year(document) == 2026


def test_pdf_word_layout_can_retain_service_area_polygon_vertices():
    from io import BytesIO

    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=30, height=30)
    stream = DecodedStreamObject()
    stream.set_data(b"1 0 0 rg 0 0 m 10 0 l 0 10 l h f")
    page[NameObject("/Contents")] = writer._add_object(stream)
    out = BytesIO()
    writer.write(out)
    response = SimpleNamespace(content=out.getvalue())
    ordinary = parsers.PdfWordLayoutParser(min_words=0)(response)[0]
    polygons = parsers.PdfWordLayoutParser(min_words=0, include_points=True)(response)[
        0
    ]
    assert len(ordinary.vectors[0]) == 7
    assert not hasattr(ordinary.vectors[0], "points")
    assert polygons.vectors[0].points[:3] == ((0, 0), (10, 0), (0, 10))


def _page(html: str, url: str = "https://example.org/waste/") -> SimpleNamespace:
    return SimpleNamespace(text=html, url=url)


def _fiscal_week_grid():
    """Two dated years and seven printed day columns, with no PDF dependency."""
    import calendar

    from waste_collection_schedule.parsers import (
        PdfTextFragment,
        PdfVector,
        PdfWordLayout,
    )

    lines, words, vectors = [], [], []
    for index in range(12):
        year, month = 2026 + (index + 6) // 12, (index + 6) % 12 + 1
        cx, cy = 100 + index % 3 * 100, 600 - index // 3 * 120
        lines.append(PdfTextFragment(0, f"{calendar.month_name[month]} {year}", cx, cy))
        for day in range(1, calendar.monthrange(year, month)[1] + 1):
            date = D(year, month, day)
            x = cx - 30 + date.weekday() * 10
            y = cy - 20 - ((D(year, month, 1).weekday() + day - 1) // 7) * 10
            words.append(PdfTextFragment(0, str(day), x, y))
            if date.weekday() < 5:
                vectors.append(
                    PdfVector(0, x - 4, y - 4, x + 4, y + 4, None, (1.0, 0.0, 0.0))
                )
    return PdfWordLayout(lines, words, vectors)


@pytest.mark.parametrize("fault", [None, "missing_day", "wrong_column", "wrong_year"])
def test_dardanup_fiscal_grid_validates_printed_dates(fault):
    from waste_collection_schedule.service.DardanupCalendar import month_cells

    layout = _fiscal_week_grid()
    if fault == "missing_day":
        layout.words.pop(0)
    elif fault == "wrong_column":
        layout.words[0] = layout.words[0]._replace(x=layout.words[0].x + 10)
    elif fault == "wrong_year":
        layout.lines[0] = layout.lines[0]._replace(text="July 2025")
    if fault:
        with pytest.raises(ValueError):
            month_cells(layout, 0)
    else:
        cells = month_cells(layout, 0)
        assert len(cells) == 365
        assert min(cells) == D(2026, 7, 1)
        assert max(cells) == D(2027, 6, 30)
        assert cells[D(2026, 12, 31)] == "general"


@pytest.mark.parametrize(
    "case,key,day",
    [
        ("Hale Street (Area 1, Tuesday)", "recycling", D(2027, 1, 5)),
        ("Hale Street Area 2", "general", D(2027, 1, 5)),
        ("Burekup", "recycling", D(2027, 1, 7)),
    ],
)
def test_dardanup_published_phase_survives_iso_week_53(case, key, day):
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule import waste_types as wt
    from waste_collection_schedule.source.dardanup_wa_gov_au import Source

    expected = wt.RECYCLABLES if key == "recycling" else wt.GENERAL_WASTE
    with (
        cassette.replaying(fixture_path("dardanup_wa_gov_au", case)),
        freeze_time("2027-01-04"),
    ):
        entries = Source(**Source.TEST_CASES[case]).fetch()
    assert any(e.date == day and e.type == wt.display_name(expected) for e in entries)


@pytest.mark.parametrize("holiday", [D(2026, 12, 25), D(2027, 1, 1), D(2027, 3, 26)])
def test_dardanup_guide_moves_cancelled_friday_to_saturday(holiday):
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule.source.dardanup_wa_gov_au import Source

    case = "Hale Street (Area 1, Tuesday)"
    with (
        cassette.replaying(fixture_path("dardanup_wa_gov_au", case)),
        freeze_time(holiday),
    ):
        entries = Source(service_area="Area 1", collection_day="Friday").fetch()
    assert not any(e.date == holiday for e in entries)
    assert sum(e.date == holiday + datetime.timedelta(days=1) for e in entries) == 2
    assert all(e.date <= D(2027, 6, 30) for e in entries)


def test_dardanup_rural_service_has_separate_weekdays_and_no_fogo():
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule import waste_types as wt
    from waste_collection_schedule.source.dardanup_wa_gov_au import Source

    case = "Rural Ferguson Valley split weekdays"
    with cassette.replaying(fixture_path("dardanup_wa_gov_au", case)):
        entries = Source(**Source.TEST_CASES[case]).fetch()
    assert {
        e.date.weekday() for e in entries if e.type == wt.display_name(wt.GENERAL_WASTE)
    } == {0}
    assert {
        e.date.weekday() for e in entries if e.type == wt.display_name(wt.RECYCLABLES)
    } == {3}
    assert not any(e.type == wt.display_name(wt.ORGANIC) for e in entries)


def test_normalize_loose_drops_accents_case_and_punctuation():
    assert lookups.normalize_loose("OSIEDLE JAMNO-ŁABUSZ") == "osiedle jamno labusz"
    assert lookups.normalize_loose(" Pérouges  hors cité ") == "perouges hors cite"


@pytest.mark.parametrize("case", ["Bannockburn, Monday A", "Bannockburn, Tuesday B"])
def test_lrs_shared_event_cells_keep_both_collections(case):
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule.source.lrsrecycles_com import (
        E_WASTE,
        RECYCLING,
        WASTE,
        Source,
    )

    source = Source(**Source.TEST_CASES[case])
    with cassette.replaying(fixture_path("lrsrecycles_com", case)):
        rows = list(
            source.preprocess(source.parse(source.retrieve(source), source), source)
        )

    assert sum(label == RECYCLING for _, label in rows) == 26
    assert sum(label == WASTE for _, label in rows) == 52
    assert sum(label == E_WASTE for _, label in rows) == 20
    assert (D(2026, 2, 23), E_WASTE) in rows
    assert (D(2026, 2, 24), E_WASTE) in rows


class TestYearlyLinks:
    HTML = """
        <a href="/files/cal_2025.pdf">2025</a>
        <a href="/files/cal_2026.pdf">2026</a>
        <a href="/files/cal_2026_corr.pdf">2026 (again)</a>
        <a href="https://cdn.example.org/cal_2027.pdf">2027</a>
        <a href="/files/flyer.pdf">flyer</a>
    """

    @freeze_time("2026-10-11")
    def test_keeps_this_year_on_one_link_per_year(self):
        pick = retrievers.yearly_links(r"cal_(20\d\d)[^/]*\.pdf$")
        assert pick(_page(self.HTML)) == [
            "https://example.org/files/cal_2026.pdf",
            "https://cdn.example.org/cal_2027.pdf",
        ]

    @freeze_time("2028-02-01")
    def test_falls_back_to_the_newest_when_none_is_current(self):
        pick = retrievers.yearly_links(r"cal_(20\d\d)[^/]*\.pdf$")
        assert pick(_page(self.HTML)) == ["https://cdn.example.org/cal_2027.pdf"]

    def test_no_matching_link_fails_loudly(self):
        with pytest.raises(ValueError, match="page layout may have changed"):
            retrievers.yearly_links(r"nothing_(20\d\d)\.pdf$")(_page(self.HTML))

    @freeze_time("2026-10-11")
    def test_relative_links_resolve_against_the_base_href(self):
        html = (
            '<base href="https://example.org/" /><a href="uploads/cal_2026.pdf">x</a>'
        )
        pick = retrievers.yearly_links(r"cal_(20\d\d)[^/]*\.pdf$")
        assert pick(_page(html, url="https://example.org/waste/page/")) == [
            "https://example.org/uploads/cal_2026.pdf"
        ]

    def test_a_pattern_without_a_year_group_is_rejected(self):
        with pytest.raises(ValueError, match="no group for the year"):
            retrievers.yearly_links(r"cal_20\d\d\.pdf$")(_page(self.HTML))

    @freeze_time("2026-10-11")
    def test_argument_matches_the_link_text(self):
        html = """
            <a href="/a_2026.pdf">Pérouges hors cité</a>
            <a href="/b_2026.pdf">Meximieux OUEST</a>
        """
        pick = retrievers.yearly_links(r"_(20\d\d)\.pdf$", argument="commune")
        assert pick(_page(html), commune="perouges HORS-cite") == [
            "https://example.org/a_2026.pdf"
        ]
        with pytest.raises(SourceArgumentNotFoundWithSuggestions):
            pick(_page(html), commune="Meximieux")

    @freeze_time("2026-10-11")
    def test_callable_pattern_and_the_year_in_either_place(self):
        html = """
            <a href="/KOLEDAR-TOREK-2025.pdf">old</a>
            <a href="/KOLEDAR-2026-TOREK.pdf">new</a>
            <a href="/KOLEDAR-2026-SREDA.pdf">other</a>
        """
        pick = retrievers.yearly_links(
            lambda day, **_: rf"/KOLEDAR-(?:(20\d\d)-)?{day}(?:-(20\d\d))?\.pdf$"
        )
        assert pick(_page(html), day="TOREK") == [
            "https://example.org/KOLEDAR-2026-TOREK.pdf"
        ]


def _row(page, y, *words):
    return PdfRow(page, y, tuple(PdfWord(text, x0, x1) for text, x0, x1 in words))


def test_tamax_janow_reads_independent_recycling_and_bio_dates():
    from waste_collection_schedule.source.tamax_janow_pl import Source

    response = _recorded_pdf_response("tamax_janow_pl", "Janów")
    with freeze_time("2026-10-31"):
        rows = set(Source.preprocess(Source.parse(response)))
    assert len(rows) == 36
    assert (D(2026, 5, 28), "komunalne") in rows
    assert (D(2026, 5, 28), "segregowane") in rows
    assert (D(2026, 5, 22), "biodegradowalne") in rows
    assert (D(2026, 12, 21), "komunalne") in rows
    assert (D(2026, 12, 23), "biodegradowalne") in rows
    with freeze_time("2027-01-01"), pytest.raises(ValueError, match="current year"):
        Source.preprocess(Source.parse(response))


def test_tamax_route_discovery_keeps_identical_filenames_in_their_municipality():
    from waste_collection_schedule.service.Tamax import CalendarLink

    response = _page(
        '<div class="elementor-tab-title" aria-controls="janow">Gmina Janów (mieszkańcy)</div>'
        '<div id="janow"><p>2026 <a href="/a/2026-TRUDNE-WJAZDY.pdf">PDF</a></p></div>'
        '<div class="elementor-tab-title" aria-controls="lelow">Gmina Lelów (mieszkańcy)</div>'
        '<div id="lelow"><p>2026 <a href="/b/2026-TRUDNE-WJAZDY.pdf">PDF</a></p></div>'
    )
    selector = CalendarLink("Janów", {"Difficult access": "-TRUDNE-WJAZDY.pdf"})
    with freeze_time("2026-10-31"):
        assert (
            selector(response, area="Difficult access")
            == "https://example.org/a/2026-TRUDNE-WJAZDY.pdf"
        )
    with freeze_time("2027-01-01"), pytest.raises(ValueError, match="current-year"):
        selector(response, area="Difficult access")


def test_tamax_route_discovery_refuses_the_stale_overview_page():
    from waste_collection_schedule.service.Tamax import CalendarLink

    html = (
        '<div class="elementor-tab-title" aria-controls="j">Gmina Janów (mieszkańcy)</div>'
        '<div id="j"><p>2026 <a href="/a/2026-Janow.pdf">PDF</a></p></div>'
    )
    selector = CalendarLink("Janów", {"Janów": "-Janow.pdf"})
    with freeze_time("2026-10-31"):
        with pytest.raises(ValueError, match="overview"):
            selector(
                _page(html, url="https://www.tamax.net.pl/harmonogramy/"),
                area="Janów",
            )
        assert (
            selector(
                _page(
                    html,
                    url="https://www.tamax.net.pl/harmonogramy/slaskie/gmina-janow/",
                ),
                area="Janów",
            )
            == "https://www.tamax.net.pl/a/2026-Janow.pdf"
        )


def test_tamax_sources_look_up_their_municipality_page():
    import importlib
    import pkgutil

    import waste_collection_schedule.source as sources

    names = [
        m.name
        for m in pkgutil.iter_modules(sources.__path__)
        if m.name.startswith("tamax_")
    ]
    assert len(names) >= 11
    for name in names:
        module = importlib.import_module(f"waste_collection_schedule.source.{name}")
        # The /harmonogramy/ overview lags behind the municipality pages.
        assert re.fullmatch(
            r"https://www\.tamax\.net\.pl/harmonogramy/[a-z]+/[a-z-]+/", module._PAGE
        ), (name, module._PAGE)
        assert '/harmonogramy/"' not in Path(module.__file__).read_text(), name


class TestPdfMonthRows:
    LABELS: ClassVar[dict] = {"zmieszane": 1, "metale": 1, "szkło": 1, "bio": 1}

    def rows(self):
        return [
            _row(0, 800, ("Harmonogram w roku 2026", 100, 300)),
            _row(0, 760, ("metale i tworzywa", 190, 260)),
            _row(
                0, 750, ("zmieszane", 150, 190), ("szkło", 320, 340), ("bio", 380, 390)
            ),
            # One cell across the first two columns; then two cells merged
            # into one run by extraction ("3,17,31 3,10,17,24,31").
            _row(
                0,
                700,
                ("tel. 943, 26", 10, 60),
                ("sierpień", 100, 130),
                ("3,10,17,24,31", 160, 250),
                ("3,17,31 3,10,17,24,31", 316, 411),
            ),
            _row(0, 680, ("lipiec", 100, 130), ("6", 320, 330)),
        ]

    def test_reads_cells_by_position(self):
        pre = preprocessors.PdfMonthRows(
            labels=self.LABELS, year_pattern=r"w roku\s+(20\d\d)"
        )
        found = set(pre(self.rows(), None))
        august = [3, 10, 17, 24, 31]
        assert found == (
            {(D(2026, 8, d), "zmieszane") for d in august}
            | {(D(2026, 8, d), "metale") for d in august}
            | {(D(2026, 8, d), "szkło") for d in (3, 17, 31)}
            | {(D(2026, 8, d), "bio") for d in august}
            | {(D(2026, 7, 6), "szkło")}
        )

    def test_applies_holiday_moves(self):
        rows = [
            *self.rows(),
            _row(0, 100, ("17. avgust se nadomešča 18. avgusta", 10, 300)),
        ]
        pre = preprocessors.PdfMonthRows(
            labels=self.LABELS,
            year_pattern=r"w roku\s+(20\d\d)",
            moved_pattern=r"(?P<from_day>\d{1,2})\.\s*(?P<from_month>[^\W\d_]+)\s+se\s+"
            r"nadomešča\s+(?P<to_day>\d{1,2})\.\s*(?P<to_month>[^\W\d_]+)",
        )
        found = set(pre(rows, None))
        assert (D(2026, 8, 18), "bio") in found
        assert (D(2026, 8, 17), "bio") not in found

    def test_layout_changes_fail_loudly(self):
        pre = preprocessors.PdfMonthRows(
            labels=self.LABELS, year_pattern=r"w roku\s+(20\d\d)"
        )
        with pytest.raises(ResponseShapeError):
            list(pre(self.rows()[1:], None))  # no year
        with pytest.raises(ResponseShapeError):
            list(pre([self.rows()[0], self.rows()[3]], None))  # no headings


@pytest.mark.parametrize(
    ("dated", "year"),
    [
        # Végegyháza 2027, titled "2026. évi hulladéknaptár".
        (
            "2027. 01. 01., péntek ÁTTÉVE 2027. 01. 02. szombatra\n"
            "2027. 12. 24. péntek ÁTTÉVE 2027. 12. 22., szerdára",
            2027,
        ),
        ("2027. 01. 01., péntek ÁTTÉVE 2027. 01. 02. szombatra", 2026),
        ("2026. 12. 25. péntek ÁTTÉVE 2027. 02. 01. hétfőre", 2026),
        ("2027. 12. 24. csütörtök ÁTTÉVE 2027. 12. 22. szerdára", 2026),
        ("2027. 13. 24. péntek", 2026),
        ("", 2026),
    ],
)
def test_a_hungarian_calendar_titled_with_the_year_before(dated, year):
    from waste_collection_schedule.service import HuCalendarGrid as grid

    assert grid._calendar_year(dated, 2026) == year


def test_marion_new_year_thursday_is_collected_on_january_second():
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule.source.marion_sa_gov_au import (
        ORGANICS,
        WASTE,
        Source,
    )

    case = "Marion (A, Thursday)"
    source = Source(**Source.TEST_CASES[case])
    with cassette.replaying(fixture_path("marion_sa_gov_au", case)):
        rows = list(
            source.preprocess(source.parse(source.retrieve(source), source), source)
        )

    assert (D(2026, 1, 2), WASTE) in rows
    assert (D(2026, 1, 2), ORGANICS) in rows
    assert sum(label == WASTE for _, label in rows) == 53
    assert not any(day == D(2026, 1, 1) for day, _ in rows)


class TestTextGroupedDatesEnd:
    TEXT = (
        "Wola 2026 Odpady segregowane 5.01 3.02 Popiół 16.01 "
        "Kontakt z biurem 7.00-15.00, 6.30 "
        "Wola 2026 Odpady segregowane 5.01 9.02 Popiół 16.01"
    )

    def make(self, end):
        return preprocessors.TextGroupedDates(
            keys=["Odpady segregowane", "Popiół"],
            date_pattern=r"\b(?P<day>\d{1,2})\.(?P<month>\d{2})\b",
            year_pattern=r"(20\d\d)",
            end_pattern=end,
        )

    def test_reads_only_up_to_the_end(self):
        assert list(self.make(r"Kontakt z biurem")(self.TEXT, None)) == [
            (D(2026, 1, 5), "Odpady segregowane"),
            (D(2026, 2, 3), "Odpady segregowane"),
            (D(2026, 1, 16), "Popiół"),
        ]

    def test_a_missing_end_fails_loudly(self):
        with pytest.raises(ResponseShapeError):
            list(self.make(r"Contact us")(self.TEXT, None))


def test_each_response_then_preprocesses_each_document_on_its_own():
    class Text:
        def __call__(self, response, source=None):
            return response.content

    responses = [
        SimpleNamespace(content="Calendar 2026 Bio 30.12", status_code=200),
        SimpleNamespace(content="Calendar 2027 Bio 6.01", status_code=200),
    ]
    parse = parsers.EachResponse(
        Text(),
        then=preprocessors.TextGroupedDates(
            keys=["Bio"],
            date_pattern=r"\b(?P<day>\d{1,2})\.(?P<month>\d{2})\b",
            year_pattern=r"Calendar (20\d\d)",
        ),
    )
    assert parse(responses) == [(D(2026, 12, 30), "Bio"), (D(2027, 1, 6), "Bio")]


class _FailsAfter:
    """Parses a response's content, unless that is ``"bad"``."""

    def __call__(self, response, source=None):
        if response.content == "bad":
            raise ValueError("not a calendar")
        return [(D(2026, 1, 1), response.content)]


def _responses(*contents):
    return [SimpleNamespace(content=c, status_code=200) for c in contents]


def test_each_response_raises_on_a_failing_response_by_default():
    parse = parsers.EachResponse(_FailsAfter())
    with pytest.raises(ValueError, match="not a calendar"):
        parse(_responses("a", "bad"))
    with pytest.raises(ValueError, match="not a calendar"):
        parse(_responses("bad", "a"))


def test_each_response_skip_failures_from_spares_only_the_later_responses():
    parse = parsers.EachResponse(_FailsAfter(), skip_failures_from=1)
    assert parse(_responses("a", "bad")) == [(D(2026, 1, 1), "a")]
    assert parse(_responses("a", "b", "bad")) == [
        (D(2026, 1, 1), "a"),
        (D(2026, 1, 1), "b"),
    ]
    with pytest.raises(ValueError, match="not a calendar"):
        parse(_responses("bad", "a"))
    # A lone response is the first one.
    with pytest.raises(ValueError, match="not a calendar"):
        parse(_responses("bad")[0])


def test_each_response_skip_failures_from_applies_to_the_preprocessor_too():
    def then(parsed, source):
        raise ValueError("preprocessor failed")

    parse = parsers.EachResponse(_FailsAfter(), skip_failures_from=1, then=then)
    with pytest.raises(ValueError, match="preprocessor failed"):
        parse(_responses("a", "b"))
    assert (
        parsers.EachResponse(_FailsAfter(), skip_failures=True, then=then)(
            _responses("a")
        )
        == []
    )


def _split_cell_calendar(monkeypatch, colours, **parser_params):
    """January 2026 whose 5th carries one picture per colour in ``colours``."""
    from waste_collection_schedule.parsers import (
        PdfTextFragment,
        PdfVector,
        PdfWordLayout,
    )
    from waste_collection_schedule.service import PdfMarkerCalendar
    from waste_collection_schedule.service.PdfMarkerCalendar import (
        Marker,
        MarkerCalendarParser,
    )

    words = [PdfTextFragment(0, str(day), 60, 900 - 25 * day) for day in range(1, 32)]
    vectors = [
        PdfVector(0, 50, 900 - 25 * 5 - 5, 62, 900 - 25 * 5 + 7, None, colour)
        for colour in colours
    ]
    layout = PdfWordLayout(lines=[], words=words, vectors=vectors)
    seen: dict = {}

    class _Layout:
        def __init__(self, **kwargs):
            seen.update(kwargs)

        def __call__(self, *_):
            return [layout]

    monkeypatch.setattr(PdfMarkerCalendar, "PdfWordLayoutParser", _Layout)
    parser = MarkerCalendarParser(
        [Marker("Blue", (0, 0, 1)), Marker("Yellow", (1, 1, 0))],
        placement="cell",
        read_headings=False,
        min_markers=1,
        **parser_params,
    )
    response = SimpleNamespace(url="https://example.org/calendar_2026.pdf")
    return parser(response, SimpleNamespace(params={})), seen


def test_marker_calendar_include_images_is_passed_on_and_off_by_default(monkeypatch):
    _, seen = _split_cell_calendar(monkeypatch, [(0, 0, 1)])
    assert seen["include_images"] is False
    _, seen = _split_cell_calendar(monkeypatch, [(0, 0, 1)], include_images=True)
    assert seen["include_images"] is True


def test_marker_calendar_split_cell_gives_two_markers_on_one_day(monkeypatch):
    rows, _ = _split_cell_calendar(
        monkeypatch, [(0, 0, 1), (1, 1, 0)], include_images=True
    )
    assert sorted(rows) == [(D(2026, 1, 5), "Blue"), (D(2026, 1, 5), "Yellow")]
    rows, _ = _split_cell_calendar(monkeypatch, [(0, 0, 1)], include_images=True)
    assert rows == [(D(2026, 1, 5), "Blue")]


def test_lorient_calendar_reads_split_cells_and_skips_an_unpublished_next_year():
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule.source.lorient_agglo_bzh import Source

    data = json.loads(
        Path(
            fixture_path("lorient_agglo_bzh", "Calan, 2 place de l'Église")
        ).read_text()
    )
    pdf = cassette.CassetteResponse(
        next(i for i in data["interactions"] if "annee=2026" in i["final_url"])
    )
    # A year the provider cannot generate yet: an HTML error page, status 200.
    unpublished = SimpleNamespace(
        content=b"<br /><b>Fatal error</b>: Uncaught Exception",
        text="<br /><b>Fatal error</b>: Uncaught Exception",
        status_code=200,
        headers={"content-type": "text/html; charset=UTF-8"},
        url=str(pdf.url).replace("annee=2026", "annee=2028"),
    )
    source = SimpleNamespace(params={})
    rows = Source.parse([pdf, unpublished], source)
    assert rows == Source.parse(pdf, source)
    # The town hall's Fridays carry two collections in one split cell.
    assert (D(2026, 1, 2), "Non-recyclables") in rows
    assert (D(2026, 1, 2), "Biodéchets") in rows
    assert (D(2026, 1, 9), "Emballages") in rows
    assert (D(2026, 1, 9), "Biodéchets") in rows
    # The first calendar failing is not forgiven.
    with pytest.raises(Exception):  # noqa: B017
        Source.parse([unpublished, pdf], source)


def test_tamax_szczekociny_retains_wrapped_month_rows_and_seasonal_bio():
    from waste_collection_schedule.source.tamax_szczekociny_pl import Source

    response = _recorded_pdf_response(
        "tamax_szczekociny_pl", "Rokitno, Ołudza, Wólka Ołudzka, Grabiec"
    )
    with freeze_time("2026-10-31"):
        rows = set(Source.preprocess(Source.parse(response)))
    assert len(rows) == 49
    for day in (3, 17, 30):
        assert (D(2026, 4, day), "komunalne") in rows
    assert (D(2026, 4, 3), "segregowane") in rows
    assert (D(2026, 4, 11), "biodegradowalne") in rows
    assert (D(2026, 4, 20), "biodegradowalne") in rows
    assert not any(
        d.month in (1, 3, 11) and label == "biodegradowalne" for d, label in rows
    )
    assert (D(2026, 12, 7), "biodegradowalne") in rows


class TestDayGridCodesAndWeekdays:
    CODES: ClassVar[dict] = {
        "B": "Bio",
        "B1": "Bio4",
        "GB": "Clean",
        "P": "Paper",
        "PS": "Haz",
        "SM": "Bulky",
    }

    def parser(self, months_per_page=2):
        return DayGridCalendarParser(
            labels=[],
            codes=self.CODES,
            months_per_page=months_per_page,
            line_pattern=r"^(\d{1,2})\s+([A-Za-z]{2})\b\s*(.*)",
            weekday_order=GERMAN_WEEKDAY_ORDER,
        )

    def test_splits_glued_codes_and_dates_blocks_by_weekday(self):
        # February's block is extracted before January's.
        page = "1 SO\n2 MO BB1GB\n1 DO\n2 FR PSMPS\n"
        assert sorted(self.parser()._grid_records([page], 2026)) == sorted(
            [
                (D(2026, 2, 2), "Bio"),
                (D(2026, 2, 2), "Bio4"),
                (D(2026, 2, 2), "Clean"),
                (D(2026, 1, 2), "Paper"),
                (D(2026, 1, 2), "Bulky"),
                (D(2026, 1, 2), "Haz"),
            ]
        )

    def test_a_block_fitting_no_month_fails_loudly(self):
        with pytest.raises(ResponseShapeError):
            self.parser()._grid_records(["1 MO B\n"], 2026)  # 1 Jan/Feb 2026: Thu/Sun

    def test_an_unknown_code_is_kept_verbatim(self):
        # 2 Jan 2026 is a Friday; "XY" is not in the legend.
        records = self.parser()._grid_records(["1 DO\n2 FR XY\n"], 2026)
        assert records == [(D(2026, 1, 2), "XY")]

    def test_more_blocks_than_months_fails_loudly(self):
        # Jan, Feb and Mar 2026 blocks on a page covering two months.
        page = "1 DO P\n1 SO P\n2 MO P\n1 SO P\n"
        with pytest.raises(ResponseShapeError):
            self.parser()._grid_records([page], 2026)

    def test_codes_or_labels_are_required(self):
        with pytest.raises(ValueError):
            DayGridCalendarParser(labels=[])


class TestYearlyLinksNamesAndLookback:
    HTML = """
        <a href="/download/ameno-2025-uff-1">Ameno 2025 (UFF.)</a>
        <a href="/download/ameno-2026-uff-2">Ameno 2026 (UFF.)</a>
        <a href="/download/arona-zona-c-2026-uff-3">Arona (zona C) 2026 (UFF.)</a>
    """

    @freeze_time("2027-01-15")
    def test_link_name_drops_the_year_and_lookback_keeps_last_year(self):
        pick = retrievers.yearly_links(
            r"/download/[^/]*-(20\d\d)-uff-",
            argument="municipality",
            link_name=lambda text: text.split(" 20")[0],
            lookback=1,
        )
        assert pick(_page(self.HTML), municipality="ameno") == [
            "https://example.org/download/ameno-2026-uff-2"
        ]
        assert pick(_page(self.HTML), municipality="Arona zona C") == [
            "https://example.org/download/arona-zona-c-2026-uff-3"
        ]


def test_tamax_imielno_matches_every_village_across_both_tables_and_preserves_holidays():
    from waste_collection_schedule.source.tamax_imielno_pl import _AREAS, Source

    response = _recorded_pdf_response("tamax_imielno_pl", "Imielno")
    parsed = Source.parse(response)
    with freeze_time("2026-10-31"):
        outputs = {v: set(Source.preprocess(parsed, Source(area=v))) for v in _AREAS}
    assert all(len(rows) == 28 for rows in outputs.values())
    assert (D(2026, 1, 5), "Zmieszane i bio") in outputs["Borszowice"]
    assert (D(2026, 6, 6), "Zmieszane i bio") in outputs["Borszowice"]
    assert (D(2026, 12, 29), "Zmieszane i bio") in outputs["Imielno"]
    assert (D(2026, 5, 9), "Segregowane") in outputs["Imielno"]
    assert (D(2026, 5, 8), "Segregowane") in outputs["Borszowice"]
    assert (D(2026, 12, 10), "Zmieszane i bio") in outputs["Opatkowice Murowane"]
    assert (D(2026, 11, 30), "Wielkogabarytowe") in outputs["Karczunek"]
    with freeze_time("2027-01-01"), pytest.raises(ValueError, match="current year"):
        Source.preprocess(parsed, Source(area="Imielno"))


class TestPdfMonthBlocks:
    LABELS: ClassVar[dict] = {"SECCO": 1, "UMIDO": 1, "VERDE": 1}

    @staticmethod
    def month(page, heading_x, name, year, month, y_top=500.0, pitch=20.0):
        """Rows of one month block: heading, then days 1-15 and 16-end in two columns."""
        names = ("lun", "Mar", "MER", "Giov", "Ven", "Sab", "DOM")
        rows = [(heading_x, y_top + 30, name)]
        last = (D(year + month // 12, month % 12 + 1, 1) - D(year, month, 1)).days
        for day in range(1, last + 1):
            column, line = divmod(day - 1, 15)
            x = heading_x + column * 110
            y = y_top - line * pitch
            weekday = D(year, month, day).weekday()
            label = {0: "SECCO", 3: "UMIDO - VERDE*"}.get(weekday, "")
            rows.append((x, y, f"{day}"))
            rows.append((x + 12, y, f"{names[weekday]} {label}".strip()))
        return rows

    def build(self, *pages):
        out = []
        for page, words in enumerate(pages):
            by_y: dict[float, list] = {}
            for x, y, text in words:
                by_y.setdefault(y, []).append(PdfWord(text, x, x + 6 * len(text)))
            out += [
                PdfRow(page, y, tuple(sorted(w, key=lambda w: w.x0)))
                for y, w in by_y.items()
            ]
        return out

    @freeze_time("2026-10-11")
    def test_dates_a_march_to_february_leaflet_by_its_weekdays(self):
        cover = [(50, 500, "Raccolta differenziata 2026")]
        page1 = [
            *self.month(1, 30, "Dicembre", 2026, 12),
            # A drop cap printed apart from the rest of the heading.
            (300, 530, "G"),
            (307, 530, "ennaio 2027"),
            *self.month(1, 300, "x", 2027, 1)[1:],
        ]
        found = set(
            preprocessors.PdfMonthBlocks(labels=self.LABELS)(self.build(cover, page1))
        )
        assert (D(2026, 12, 7), "SECCO") in found
        assert (D(2026, 12, 3), "VERDE") in found
        assert (D(2027, 1, 4), "SECCO") in found
        assert (D(2027, 1, 7), "UMIDO") in found
        assert all(date.weekday() in (0, 3) for date, _ in found)

    @freeze_time("2026-10-11")
    def test_a_month_misread_from_the_layout_fails_loudly(self):
        # December's days printed under a "Novembre" heading: weekdays don't fit.
        page = [(30, 530, "Novembre"), *self.month(0, 30, "x", 2026, 12)[1:]]
        with pytest.raises(ResponseShapeError):
            list(preprocessors.PdfMonthBlocks(labels=self.LABELS)(self.build(page)))

    @freeze_time("2026-10-11")
    def test_any_order_reads_a_fold_out_sheet_but_rejects_repeats(self):
        # A fold-out sheet printing October-December before January-March.
        page1 = [
            *self.month(0, 30, "Ottobre", 2026, 10),
            *self.month(0, 300, "Gennaio", 2026, 1),
        ]
        with pytest.raises(ResponseShapeError, match="out of order"):
            list(preprocessors.PdfMonthBlocks(labels=self.LABELS)(self.build(page1)))
        found = set(
            preprocessors.PdfMonthBlocks(labels=self.LABELS, any_order=True)(
                self.build(page1)
            )
        )
        assert (D(2026, 10, 5), "SECCO") in found
        assert (D(2026, 1, 5), "SECCO") in found
        twice = [*page1, *self.month(0, 570, "Ottobre", 2026, 10)]
        with pytest.raises(ResponseShapeError, match="repeated"):
            list(
                preprocessors.PdfMonthBlocks(labels=self.LABELS, any_order=True)(
                    self.build(twice)
                )
            )

    def test_day_cells_without_a_heading_fail_loudly(self):
        page = self.month(0, 30, "x", 2026, 12)[1:]
        with pytest.raises(ResponseShapeError):
            list(preprocessors.PdfMonthBlocks(labels=self.LABELS)(self.build(page)))


_EAST_LINDSEY_FIXTURE = (
    Path(__file__).parent / "fixtures/e_lindsey_gov_uk/13_firbeck_avenue_skegness.json"
)


def test_icon_calendar_matches_resized_legend_items_and_rejects_unknown_or_ambiguous_images():
    from PIL import Image
    from waste_collection_schedule.service.PdfIconCalendar import (
        _thumbnail,
        match_image,
    )

    red = _thumbnail(Image.new("RGB", (60, 80), "red"))
    blue = _thumbnail(Image.new("RGB", (60, 80), "blue"))
    smaller_blue = _thumbnail(Image.new("RGB", (15, 20), "blue"))
    assert match_image(smaller_blue, {"paper": blue, "garbage": red}) == "paper"
    with pytest.raises(ValueError, match="Unrecognised"):
        match_image(
            _thumbnail(Image.new("RGB", (60, 80), "green")),
            {"paper": blue, "garbage": red},
        )
    with pytest.raises(ValueError, match="ambiguous"):
        match_image(blue, {"paper": blue, "garbage": blue})


def test_icon_calendar_cache_is_bounded_to_one_response_and_returns_copies(monkeypatch):
    from waste_collection_schedule.service.PdfIconCalendar import IconMonthGridParser

    parser = IconMonthGridParser(page=0, legend={})
    calls = []

    def parse(content):
        calls.append(content)
        return ((D(2026, 7, 4), "Paper"),)

    monkeypatch.setattr(parser, "_parse", parse)
    first = parser(SimpleNamespace(content=b"one"))
    first.clear()
    assert parser(SimpleNamespace(content=b"one")) == [(D(2026, 7, 4), "Paper")]
    parser(SimpleNamespace(content=b"two"))
    parser(SimpleNamespace(content=b"one"))
    assert calls == [b"one", b"two", b"one"]


def test_icon_calendar_selects_the_printed_holiday_replacement_and_requires_complete_weeks():
    from waste_collection_schedule.service.PdfIconCalendar import CollectionWeekday

    source = SimpleNamespace(params={"day": "Friday"})
    rows = [
        (D(2026, 4, 1), "Paper"),
        (D(2026, 4, 2), "Paper"),
        (D(2026, 4, 4), "Paper"),
    ]
    select = CollectionWeekday()
    with freeze_time("2026-04-01"):
        result = list(select(rows, source))
        assert [r["date"] for r in result] == [D(2026, 4, 4)]
        with pytest.raises(ValueError, match="Incomplete printed collection week"):
            list(select(rows[:1] + rows[2:], source))
        with pytest.raises(ValueError, match="week is missing"):
            list(
                select(
                    rows
                    + [
                        (day + datetime.timedelta(days=14), label)
                        for day, label in rows
                    ],
                    source,
                )
            )


def test_petawawa_does_not_select_a_future_calendar_before_it_starts():
    import re

    from waste_collection_schedule.source.ovwrc_com import _current_calendar

    matches = [re.search(r"(20\d{2})", year) for year in ("2025", "2026", "2027")]
    with freeze_time("2026-12-20"):
        assert _current_calendar(matches)[1] == "2026"
    with freeze_time("2027-01-02"):
        assert _current_calendar(matches)[1] == "2027"


def _east_lindsey_pdf():
    recording = json.loads(_EAST_LINDSEY_FIXTURE.read_text(encoding="utf-8"))
    return SimpleNamespace(
        content=base64.b64decode(recording["interactions"][2]["content_b64"])
    )


def test_east_lindsey_reads_the_published_winter_dates_and_printed_years():
    # Use the real public Tuesday A PDF, even when the system year changes.
    with freeze_time("2028-01-01"):
        dates = GardenCalendarParser()(_east_lindsey_pdf())
    assert len(dates) == 21
    assert dates[0] == D(2026, 3, 31)
    assert min(day for day in dates if day > D(2026, 10, 13)) == D(2026, 10, 27)
    assert [day for day in dates if day >= D(2026, 11, 1)] == [
        D(2026, 11, 10),
        D(2026, 12, 8),
        D(2027, 1, 19),
        D(2027, 2, 16),
        D(2027, 3, 16),
    ]
    assert D(2026, 11, 24) not in dates  # no projected fortnightly winter date
    assert D(2027, 1, 5) not in dates  # extended Christmas gap in the PDF


def test_east_lindsey_replays_the_complete_lookup_and_calendar_download():
    import cassette
    from waste_collection_schedule.source.e_lindsey_gov_uk import Source

    with cassette.replaying(str(_EAST_LINDSEY_FIXTURE)):
        entries = Source(uprn="100030786099").fetch()
    first = sorted(
        (entry for entry in entries if entry.type != "Garden Waste"),
        key=lambda entry: entry.date,
    )
    assert [(entry.date, entry.type) for entry in first] == [
        (D(2026, 10, 14), "General Waste"),
        (D(2026, 10, 21), "Paper & Cardboard"),
        (D(2026, 11, 4), "Recycling"),
    ]
    garden = [entry for entry in entries if entry.type == "Garden Waste"]
    assert len(garden) == 21
    assert max(entry.date for entry in garden) == D(2027, 3, 16)


def test_east_lindsey_reads_food_waste_from_wastenextfood(tmp_path):
    """``wastenextfood`` is the next food-waste collection (port of #8024).

    The recorded cassette predates that field, so this copies it and adds a
    ``wastenextfood`` value in the same shape as the other ``wastenext*`` dates.
    """
    recording = json.loads(_EAST_LINDSEY_FIXTURE.read_text(encoding="utf-8"))
    html = base64.b64decode(recording["interactions"][1]["content_b64"]).decode()
    match = re.search(r'([A-Z0-9_]+FormData\s*=\s*")([^"]+)(")', html)
    assert match is not None
    payload = json.loads(base64.b64decode(match.group(2)))
    payload["RESULTS_1"]["FIELD12"]["result"][0]["wastenextfood"] = (
        "Wednesday 28th October 2026"
    )
    encoded = base64.b64encode(json.dumps(payload).encode()).decode()
    html = html[: match.start(2)] + encoded + html[match.end(2) :]
    recording["interactions"][1]["content_b64"] = base64.b64encode(
        html.encode()
    ).decode()
    path = tmp_path / "with_food.json"
    path.write_text(json.dumps(recording), encoding="utf-8")

    import cassette
    from waste_collection_schedule.source.e_lindsey_gov_uk import Source

    with cassette.replaying(str(path)):
        entries = Source(uprn="100030786099").fetch()
    non_garden = sorted(
        (entry for entry in entries if entry.type != "Garden Waste"),
        key=lambda entry: entry.date,
    )
    assert [(entry.date, entry.type, entry.icon) for entry in non_garden] == [
        (D(2026, 10, 14), "General Waste", "mdi:trash-can"),
        (D(2026, 10, 21), "Paper & Cardboard", "mdi:package-variant"),
        (D(2026, 10, 28), "Food Waste", "mdi:food-apple"),
        (D(2026, 11, 4), "Recycling", "mdi:recycle"),
    ]


@pytest.mark.parametrize("layout", ["normal", "december", "both"])
def test_east_lindsey_lookup_layouts_and_overlapping_calendars(tmp_path, layout):
    """Both layouts resolve the same dates, and overlapping PDFs are deduplicated."""
    import cassette
    from waste_collection_schedule.source.e_lindsey_gov_uk import Source

    recording = json.loads(_EAST_LINDSEY_FIXTURE.read_text(encoding="utf-8"))
    html = base64.b64decode(recording["interactions"][1]["content_b64"]).decode()
    match = re.search(r'([A-Z0-9_]+FormData\s*=\s*")([^"]+)(")', html)
    assert match is not None
    payload = json.loads(base64.b64decode(match.group(2)))
    result = payload["RESULTS_1"]["FIELD12"]["result"][0].copy()
    result["wastenextfood"] = result["wastenextrec"]
    # Simulate the changeover: the new season has not started, so the previous
    # calendar is still needed. The PDF replies are deliberately identical to
    # exercise deduplication without inventing a second recorded council PDF.
    result["greenfirst"] = "Tuesday 30th March 2027"
    if layout in ("december", "both"):
        payload["RESULTSDEC_1"] = {"FIELD24": {"result": [result]}}
        if layout == "both":
            # A populated normal layout must not override the Christmas layout.
            payload["RESULTS_1"]["FIELD12"]["result"][0]["wastenextref"] = (
                "Wednesday 7th October 2026"
            )
        else:
            del payload["RESULTS_1"]
    else:
        payload["RESULTSDEC_1"] = {"FIELD24": {"result": []}}
        payload["RESULTS_1"]["FIELD12"]["result"] = [result]
    encoded = base64.b64encode(json.dumps(payload).encode()).decode()
    html = html[: match.start(2)] + encoded + html[match.end(2) :]
    recording["interactions"][1]["content_b64"] = base64.b64encode(
        html.encode()
    ).decode()
    old_pdf = recording["interactions"][2].copy()
    for field in ("key", "url", "final_url"):
        old_pdf[field] = old_pdf[field].replace("/28909/", "/26991/")
    recording["interactions"].append(old_pdf)
    path = tmp_path / "overlapping_calendars.json"
    path.write_text(json.dumps(recording), encoding="utf-8")

    with cassette.replaying(str(path)):
        entries = Source(uprn="100030786099").fetch()
    actual = [(entry.date, entry.type) for entry in entries]
    assert len(actual) == len(set(actual)) == 25
    assert (D(2026, 10, 14), "General Waste") in actual
    assert (D(2026, 11, 4), "Recycling") in actual
    assert (D(2026, 11, 4), "Food Waste") in actual
    assert (D(2027, 3, 16), "Garden Waste") in actual


@pytest.mark.parametrize(
    "recording_date, expected_count",
    [("2026-03-30", 2), ("2026-03-31", 2), ("2026-04-01", 1)],
)
def test_east_lindsey_previous_calendar_only_around_changeover(
    recording_date, expected_count
):
    result = {
        "greenpdfid": "28909",
        "greenday": "Tuesday",
        "greenweek": "A",
        "greenfirst": "Tuesday 31st March 2026",
        "greenoldpdfid": "26991",
        "greenoldday": "Friday",
        "greenoldweek": "B",
    }
    payload = {"RESULTSDEC_1": {"FIELD24": {"result": [result]}}}
    encoded = base64.b64encode(json.dumps(payload).encode()).decode()
    response = SimpleNamespace(text=f'var XFormData = "{encoded}";')
    with freeze_time(recording_date):
        urls = garden_calendar_urls(None, response)
    assert (
        urls
        == [
            "https://www.e-lindsey.gov.uk/media/28909/file/PDF/TuesdayA.pdf",
            "https://www.e-lindsey.gov.uk/media/26991/file/PDF/FridayB.pdf",
        ][:expected_count]
    )


def test_east_lindsey_without_a_garden_subscription_does_not_fetch_a_pdf():
    for pdf_id in (None, "", "null"):
        payload = {"RESULTS_1": {"FIELD12": {"result": [{"greenpdfid": pdf_id}]}}}
        encoded = base64.b64encode(json.dumps(payload).encode()).decode()
        response = SimpleNamespace(text=f'var XFormData = "{encoded}";')
        assert garden_calendar_urls(None, response) == []


def test_tamax_lelow_reads_iso_month_colours_ash_and_the_dated_bulky_notice():
    from waste_collection_schedule.source.tamax_lelow_pl import Source

    response = _recorded_pdf_response(
        "tamax_lelow_pl", "Lelów (bez ul. Spacerowej), Lgota Błotna, Lgota Gawronna"
    )
    with freeze_time("2026-10-31"):
        rows = {(r["date"], r["type"]) for r in Source.parse(response)}
    assert len(rows) == 51
    assert (D(2026, 1, 12), "Popiół") in rows
    assert (D(2026, 1, 20), "Zmieszane") in rows
    assert (D(2026, 1, 20), "Segregowane") in rows
    assert (D(2026, 1, 20), "Bio") not in rows
    assert (D(2026, 4, 7), "Bio") in rows
    assert (D(2026, 7, 30), "Wielkogabarytowe") in rows
    with freeze_time("2027-01-01"), pytest.raises(ValueError, match="this year"):
        Source.parse(response)


def test_iso_pdf_month_headings_must_agree_with_the_printed_year(monkeypatch):
    from waste_collection_schedule.service import MarkedPdfCalendar
    from waste_collection_schedule.source.tamax_lelow_pl import Source

    response = _recorded_pdf_response(
        "tamax_lelow_pl", "Lelów (bez ul. Spacerowej), Lgota Błotna, Lgota Gawronna"
    )
    normal = MarkedPdfCalendar._normal
    monkeypatch.setattr(
        MarkedPdfCalendar,
        "_normal",
        lambda value: "2027-02" if value.strip() == "2026-02" else normal(value),
    )
    with (
        freeze_time("2026-10-31"),
        pytest.raises(ValueError, match="headings disagree"),
    ):
        Source.parse(response)


def test_fan_out_can_return_the_prepared_response_first():
    prepared = SimpleNamespace(name="lookup")
    retrieve = retrievers.FanOutRetriever(
        prepare=lambda source: prepared,
        targets=lambda source, context: ["a", "b"],
        fetch=lambda source, target, context: target,
        include_prepared=True,
    )
    assert retrieve(None) == [prepared, "a", "b"]


def test_east_lindsey_calendar_http_error_is_not_hidden_by_a_season_anchor(tmp_path):
    import cassette
    from waste_collection_schedule.source.e_lindsey_gov_uk import Source

    recording = json.loads(_EAST_LINDSEY_FIXTURE.read_text(encoding="utf-8"))
    recording["interactions"][2]["status"] = 503
    path = tmp_path / "unavailable_calendar.json"
    path.write_text(json.dumps(recording), encoding="utf-8")
    with cassette.replaying(str(path)), pytest.raises(OSError, match="503"):
        Source(uprn="100030786099").fetch()


@pytest.mark.parametrize("change", ["headers", "legend", "highlight", "no_dates"])
def test_east_lindsey_changed_calendar_layout_fails_loudly(monkeypatch, change):
    layout = parsers.PdfWordLayoutParser(include_form_text=True)(_east_lindsey_pdf())[0]
    if change == "headers":
        layout.lines[:] = [line for line in layout.lines if "2026" not in line.text]
    elif change == "legend":
        layout.lines[:] = [line for line in layout.lines if line.text != "Green Waste"]
    else:
        matches = [v for v in layout.vectors if v.fill_color == (0.573, 0.816, 0.314)]
        if change == "highlight":
            marker = next(v for v in matches if v.x1 - v.x0 > 10)
            layout.words[:] = [
                w
                for w in layout.words
                if not (marker.x0 <= w.x <= marker.x1 and marker.y0 <= w.y <= marker.y1)
            ]
        else:
            layout.vectors[:] = [
                v for v in layout.vectors if v not in matches or v.x1 - v.x0 < 10
            ]
    monkeypatch.setattr(parsers.PdfWordLayoutParser, "__call__", lambda *args: [layout])
    with pytest.raises(ResponseShapeError):
        GardenCalendarParser()(_east_lindsey_pdf())


def _dunanett_recording(case: str = "pusztaszabolcs") -> dict[str, Any]:
    path = Path(__file__).parent / f"fixtures/dunanett_hu/{case}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _dunanett_pdf() -> SimpleNamespace:
    recorded = _dunanett_recording()["interactions"][1]
    return SimpleNamespace(
        content=base64.b64decode(recorded["content_b64"]),
        url=recorded["final_url"],
        text=base64.b64decode(recorded["content_b64"]).decode(
            "utf-8", errors="replace"
        ),
    )


@pytest.mark.parametrize(
    "case,town,weekday,garden",
    [
        (
            "pusztaszabolcs",
            "Pusztaszabolcs",
            3,
            [
                [9, 23],
                [],
                [6, 20],
                [3, 17],
                [1, 15, 29],
                [12, 26],
                [10, 24],
                [7, 21],
                [4, 18],
                [2, 16, 30],
                [13, 27],
                [],
            ],
        ),
        (
            "r_calm_s",
            "Rácalmás",
            1,
            [[8, 23], [], [], [30], [28], [25], [23], [20], [17], [15], [12], []],
        ),
    ],
)
def test_dunanett_complete_annual_dates_and_tree_descriptions(
    case: str, town: str, weekday: int, garden: list[list[int]]
) -> None:
    import cassette
    from waste_collection_schedule.source.dunanett_hu import Source

    path = Path(__file__).parent / f"fixtures/dunanett_hu/{case}.json"
    with cassette.replaying(str(path)):
        entries = Source(municipality=town).fetch()
    # Transcribed from the official annual PDFs, not inferred from a cadence.
    recycling = [
        [16, 30],
        [13, 27],
        [13, 27],
        [10, 24],
        [8, 22],
        [5, 19],
        [3, 17, 31],
        [14, 28],
        [11, 25],
        [9, 23],
        [6, 20],
        [4, 18],
    ]
    expected = {
        (D(2026, month, day), label)
        for label, months in (("Recycling", recycling), ("Garden Waste", garden))
        for month, days in enumerate(months, 1)
        for day in days
    }
    expected |= {
        (day, "General Waste")
        for offset in range(365)
        if (day := D(2026, 1, 1) + datetime.timedelta(days=offset)).weekday() == weekday
    }
    assert len(entries) == len(expected)
    assert {(entry.date, entry.type) for entry in entries} == expected
    trees = [e for e in entries if e.type == "Garden Waste" and e.date.month == 1]
    assert len(trees) == 2
    assert all(e.description and "Christmas trees only" in e.description for e in trees)
    assert all(e.description is None for e in entries if e not in trees)


@pytest.mark.parametrize(
    "change", ["town", "year", "row", "cell", "invalid_date", "weekly", "months"]
)
def test_hu_calendar_strict_rejects_wrong_or_incomplete_documents(
    monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    from pypdf import PdfReader
    from waste_collection_schedule.source.dunanett_hu import Source

    response = _dunanett_pdf()
    page = PdfReader(BytesIO(response.content)).pages[0]
    layout = page.extract_text(extraction_mode="layout")
    plain = page.extract_text()
    if change == "town":
        layout = layout.replace("Pusztaszabolcs", "Other town")
    elif change == "year":
        response.url = response.url.replace("2026.pdf", "2027.pdf")
    elif change in ("row", "cell", "invalid_date"):
        row = next(line for line in layout.splitlines() if "16,30" in line)
        replacement = {
            "row": "",
            "cell": row.replace("16,30", ""),
            "invalid_date": row.replace("13,27", "31,32", 1),
        }[change]
        layout = layout.replace(row, replacement)
    elif change == "weekly":
        layout = layout.replace("Csütörtök", "unknown")
        plain = plain.replace("Csütörtök", "unknown")
    else:
        layout = layout.replace("Február", "unknown")
    monkeypatch.setattr(
        "pypdf.PdfReader",
        lambda _: SimpleNamespace(
            pages=[
                SimpleNamespace(
                    extract_text=lambda **kwargs: layout if kwargs else plain
                )
            ]
        ),
    )
    with pytest.raises(ResponseShapeError):
        Source.parse.parser([response], Source(municipality="Pusztaszabolcs"))


def test_hu_calendar_tree_restriction_is_detected_and_opt_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pypdf import PdfReader
    from waste_collection_schedule.service import HuWasteCalendar as hu
    from waste_collection_schedule.source.dunanett_hu import Source

    response = _dunanett_pdf()
    types = {"szelektív": "szelektív", "zöldhulladék": "zöldhulladék"}
    default = hu.CalendarParser(types=types)(response)
    assert (D(2026, 1, 9), "zöldhulladék") in default
    assert not any(label == hu.CHRISTMAS_TREES for _, label in default)
    page = PdfReader(BytesIO(response.content)).pages[0]
    # Remove the actual upstream restriction from both extraction modes.
    layout = re.sub(r"A januári[^\n]+", "", page.extract_text(extraction_mode="layout"))
    plain = re.sub(r"A januári.*?szállítjuk el\.", "", page.extract_text(), flags=re.S)
    monkeypatch.setattr(
        "pypdf.PdfReader",
        lambda _: SimpleNamespace(
            pages=[
                SimpleNamespace(
                    extract_text=lambda **kwargs: layout if kwargs else plain
                )
            ]
        ),
    )
    rows = Source.parse.parser([response], Source(municipality="Pusztaszabolcs"))
    assert (D(2026, 1, 9), "zöldhulladék") in rows
    assert not any(label == hu.CHRISTMAS_TREES for _, label in rows)


@freeze_time("2026-10-15")
def test_dunanett_discovery_uses_latest_correction_and_all_published_future_years() -> (
    None
):
    from waste_collection_schedule.source.dunanett_hu import _calendar_urls

    record = json.loads(
        base64.b64decode(_dunanett_recording()["interactions"][0]["content_b64"])
    )[0]
    corrected = {
        **record,
        "date": "2026-02-01T12:00:00",
        "source_url": record["source_url"].replace("2026.pdf", "2026-javitott.pdf"),
        "title": {"rendered": record["title"]["rendered"] + "-javitott"},
    }
    future = json.loads(json.dumps(record).replace("2026", "2027"))
    stale = json.loads(json.dumps(record).replace("2026", "2025"))
    other = json.loads(json.dumps(record).replace("Pusztaszabolcs", "OtherTown"))
    response = SimpleNamespace(
        json=lambda: [future, record, stale, corrected, other],
        headers={"X-WP-TotalPages": "1"},
    )
    assert _calendar_urls(response, municipality="Pusztaszabolcs") == [
        corrected["source_url"],
        future["source_url"],
    ]


@freeze_time("2026-12-29")
def test_dunanett_discovery_finds_racalmas_calendar_of_next_year() -> None:
    """Rácalmás names it the other way round, and removed this year's by then."""
    from waste_collection_schedule.source.dunanett_hu import _calendar_urls

    url = "https://racalmas.hu/wp-content/uploads/2026/12/hulladeknaptar-2027-racalmas"
    records = [
        {
            "date": "2026-12-17T10:21:01",
            "title": {"rendered": "2027. évi hulladéknaptár, Rácalmás (PDF)"},
            "source_url": f"{url}.pdf",
        },
        {
            "date": "2026-12-17T10:20:58",
            "title": {"rendered": "2027. évi hulladéknaptár, Rácalmás"},
            "source_url": f"{url}.jpg",
        },
    ]
    response = SimpleNamespace(json=lambda: records, headers={"X-WP-TotalPages": "1"})
    assert _calendar_urls(response, municipality="Rácalmás") == [f"{url}.pdf"]


@pytest.mark.parametrize(
    "page",
    [
        '<ul id="osszes"><li><b>Mád</b><a href="{0}">2027</a><a href="{1}">2026</a></li>'
        '<li><b>Monok</b><a href="{2}">2027</a></li></ul>',
        '<select><option value="{1}">Mád"</option></select>'
        '<select><option value="{0}">Mád</option><option value="{2}">Monok</option></select>',
    ],
    ids=["list", "drop-down"],
)
@freeze_time("2026-12-31")
def test_zhk_discovery_reads_both_page_layouts(page: str) -> None:
    from waste_collection_schedule.source.zhk_hu import _calendars

    urls = [
        f"https://zhk.hu/{year}HULLNAP/{name}.pdf"
        for year, name in ((2027, "Mad"), (2026, "Mad"), (2027, "Monok"))
    ]
    response = SimpleNamespace(text=page.format(*urls), url="https://zhk.hu/")
    assert _calendars(response, municipality="mad") == [urls[1], urls[0]]


@freeze_time("2027-01-01")
def test_dunanett_discovery_never_reuses_an_expired_calendar() -> None:
    from waste_collection_schedule.source.dunanett_hu import _calendar_urls

    records = json.loads(
        base64.b64decode(_dunanett_recording()["interactions"][0]["content_b64"])
    )
    response = SimpleNamespace(json=lambda: records, headers={"X-WP-TotalPages": "1"})
    with pytest.raises(ResponseShapeError, match="no current annual calendar"):
        _calendar_urls(response, municipality="Pusztaszabolcs")


@pytest.mark.parametrize(
    "change", ["pagination", "headers", "shape", "year", "host", "date"]
)
@freeze_time("2026-10-15")
def test_dunanett_discovery_rejects_malformed_or_truncated_media(change: str) -> None:
    from waste_collection_schedule.source.dunanett_hu import _calendar_urls

    records = json.loads(
        base64.b64decode(_dunanett_recording()["interactions"][0]["content_b64"])
    )
    headers = {"X-WP-TotalPages": "1"}
    if change == "pagination":
        headers["X-WP-TotalPages"] = "2"
    elif change == "headers":
        headers = {}
    elif change == "shape":
        del records[0]["title"]
    elif change == "year":
        records[0]["title"]["rendered"] = records[0]["title"]["rendered"].replace(
            "2026", "2027"
        )
    elif change == "host":
        records[0]["source_url"] = records[0]["source_url"].replace(
            "pusztaszabolcs.hu", "other.hu"
        )
    else:
        records[0]["date"] = "not a timestamp"
    response = SimpleNamespace(json=lambda: records, headers=headers)
    with pytest.raises(ResponseShapeError):
        _calendar_urls(response, municipality="Pusztaszabolcs")


def test_dunanett_unsupported_municipality_has_argument_suggestions() -> None:
    from waste_collection_schedule.source.dunanett_hu import Source

    with pytest.raises(SourceArgumentNotFoundWithSuggestions) as error:
        Source(municipality="Mezőfalva").fetch()
    assert error.value.argument == "municipality"
    assert error.value.suggestions == [
        "Pusztaszabolcs",
        "Rácalmás",
        "Perkáta",
        "Nagyvenyim",
        "Dunaföldvár",
    ]


@pytest.mark.parametrize("interaction", [0, 1], ids=["media_lookup", "calendar_pdf"])
def test_dunanett_http_failures_propagate(tmp_path: Path, interaction: int) -> None:
    import cassette
    from waste_collection_schedule.source.dunanett_hu import Source

    recording = _dunanett_recording()
    recording["interactions"][interaction]["status"] = 503
    path = tmp_path / "unavailable.json"
    path.write_text(json.dumps(recording), encoding="utf-8")
    with cassette.replaying(str(path)), pytest.raises(OSError, match="503"):
        Source(municipality="Pusztaszabolcs").fetch()


@pytest.mark.parametrize("change", ["empty_row", "duplicate_row", "next_year"])
def test_hu_calendar_empty_rows_duplicates_and_year_boundaries(
    monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    from pypdf import PdfReader
    from waste_collection_schedule.service import HuWasteCalendar as hu
    from waste_collection_schedule.source.dunanett_hu import Source

    response = _dunanett_pdf()
    page = PdfReader(BytesIO(response.content)).pages[0]
    layout = page.extract_text(extraction_mode="layout")
    plain = page.extract_text()
    row = next(
        line
        for line in layout.splitlines()
        if "zöldhulladék" in line and "9,23" in line
    )
    if change == "empty_row":
        # A complete all-dash row is different from a missing or unreadable row.
        empty_row = re.sub(r"\d[\d,]*", lambda m: "-".ljust(len(m[0])), row)
        layout = layout.replace(row, empty_row)
    elif change == "duplicate_row":
        layout = layout.replace(row, f"{row}\n{row}")
    else:
        layout, plain = layout.replace("2026", "2027"), plain.replace("2026", "2027")
        response.url = response.url.replace("2026", "2027")
    monkeypatch.setattr(
        "pypdf.PdfReader",
        lambda _: SimpleNamespace(
            pages=[SimpleNamespace(extract_text=lambda **kw: layout if kw else plain)]
        ),
    )
    rows = Source.parse.parser([response], Source(municipality="Pusztaszabolcs"))
    assert len(rows) == len(set(rows))
    if change == "empty_row":
        assert {label for _, label in rows} == {hu.GENERAL, "szelektív"}
    elif change == "duplicate_row":
        assert len(rows) == 100
    else:
        assert {when.year for when, _ in rows} == {2027}
        weekly = [when for when, label in rows if label == hu.GENERAL]
        assert weekly[0] == D(2027, 1, 7)
        assert weekly[-1] == D(2027, 12, 30)


_HU_MONTH_HEADER = "".join(
    name.ljust(14)
    for name in (
        "Január Február Március Április Május Június Július Augusztus "
        "Szeptember Október November December"
    ).split()
)


def _hu_table_line(label: str, cells: dict[int, str]) -> str:
    """A layout-text line with each cell under the header of its month."""
    line = label.ljust(24)
    for month, cell in sorted(cells.items()):
        line = line.ljust(24 + (month - 1) * 14) + cell
    return line


def _hu_calendar(monkeypatch: pytest.MonkeyPatch, lines: list[str], text: str) -> None:
    table = [" " * 24 + _HU_MONTH_HEADER, *lines]
    layout = "\n".join(["2027. évi hulladéknaptár- Tamási", *table])
    monkeypatch.setattr(
        "pypdf.PdfReader",
        lambda _: SimpleNamespace(
            pages=[SimpleNamespace(extract_text=lambda **kw: layout if kw else text)]
        ),
    )


@pytest.mark.parametrize(
    ("cells", "rows", "expected"),
    [
        # A two-line cell ends in a comma; the next cell starts two spaces on.
        (
            "PLAIN_CELLS",
            [
                _hu_table_line("szelektív", {6: "16, 23,", 7: "7, 14,"}).replace(
                    "23,       ", "23,  "
                ),
                _hu_table_line("Balatonvilágos", {6: "30", 7: "28"}),
            ],
            ["06-16", "06-23", "06-30", "07-07", "07-14", "07-28"],
        ),
        # A comma with nothing below it must not reach into the next cell.
        (
            "PLAIN_CELLS",
            [_hu_table_line("szelektív", {6: "3, 17,", 7: "1, 15, 29"})],
            ["06-03", "06-17", "07-01", "07-15", "07-29"],
        ),
        # A space after each comma of a dotted list keeps it one cell.
        (
            "DOTTED_CELLS",
            [_hu_table_line("szelektív", {3: "2., 16., 30.", 4: "13., 27."})],
            ["03-02", "03-16", "03-30", "04-13", "04-27"],
        ),
    ],
    ids=["wrapped_cells", "trailing_comma", "spaced_dotted_list"],
)
def test_hu_calendar_reads_every_day_of_a_cell_under_its_month(
    monkeypatch: pytest.MonkeyPatch, cells: str, rows: list[str], expected: list[str]
) -> None:
    from waste_collection_schedule.service import HuWasteCalendar as hu

    _hu_calendar(monkeypatch, rows, "")
    parser = hu.CalendarParser(
        types={"szelektív": "szelektív"}, cells=getattr(hu, cells)
    )
    dated = parser(SimpleNamespace(content=b"", url="https://example.test/a.pdf"))
    assert [f"{when:%m-%d}" for when, _ in dated] == expected


@pytest.mark.parametrize(
    ("area", "weekday", "green"),
    [
        ("Tamási DNY-ÉNY", 0, [D(2027, 1, 8), D(2027, 1, 22)]),
        ("tamasi dk - ek", 1, [D(2027, 1, 8), D(2027, 1, 22)]),
        ("Tamási-Fornád", 4, [D(2027, 1, 12), D(2027, 1, 19)]),
    ],
)
def test_siokom_tamasi_district_gets_its_own_rows_and_weekday(
    monkeypatch: pytest.MonkeyPatch, area: str, weekday: int, green: list[datetime.date]
) -> None:
    from waste_collection_schedule.source.siokom_hu import Source

    _hu_calendar(
        monkeypatch,
        [
            _hu_table_line("szelektív", {1: "6, 20"}),
            "Tamási",
            _hu_table_line("zöldhulladék", {1: "8, 22"}),
            _hu_table_line("Tamási-    szelektív", {1: "6, 20"}),
            _hu_table_line("Fornád     zöldhulladék", {1: "12, 19"}),
        ],
        "Vegyes hulladékgyűjtési nap:\nTamási DNY-ÉNY terület: HÉTFŐ\n"
        "Tamási DK- ÉK terület: KEDD\nTamási-Fornád:  PÉNTEK\n",
    )
    dated = Source.parse(
        SimpleNamespace(content=b"", url="https://example.test/tamasi.pdf"),
        Source(area=area),
    )
    assert [when for when, label in dated if label == "zöldhulladék"] == green
    assert {when.weekday() for when, label in dated if label == "vegyes"} == {weekday}


def test_siokom_lists_bulleted_settlements_by_their_captioned_link() -> None:
    from waste_collection_schedule.source.siokom_hu import _calendars

    folder = "/files/images/Járatnaptárak 2027"
    html = (
        f'<ul><li><a href="{folder}/balatonoszod.pdf"></a>'
        f'<a href="{folder}/ozora.pdf">Ozora</a></li>'
        f'<li><a href="{folder}/tamasi.pdf">Tamási</a></li></ul>'
    )
    found = {label: url.rsplit("/", 1)[-1] for label, url in _calendars(html)}
    assert found == {
        "Ozora": "ozora.pdf",
        "Tamási DNY-ÉNY": "tamasi.pdf",
        "Tamási DK-ÉK": "tamasi.pdf",
        "Tamási-Fornád": "tamasi.pdf",
    }


_DUNANETT_NEW_TOWNS = [
    ("perk_ta", "Perkáta", 3),
    ("_html_2026", "Nagyvenyim", 0),
    ("dunaf_ldv_r", "Dunaföldvár", None),
]


@pytest.mark.parametrize("case,town,weekday", _DUNANETT_NEW_TOWNS)
@freeze_time("2026-10-16")
def test_dunanett_new_towns_complete_published_dates(
    case: str, town: str, weekday: int | None
) -> None:
    import cassette
    from waste_collection_schedule.source.dunanett_hu import Source

    # Independently transcribed from the official PDF, article and DOCX.
    recycling, garden = {
        "Perkáta": (
            [
                [9, 23],
                [6, 20],
                [6, 20],
                [3, 17],
                [1, 15, 29],
                [12, 26],
                [10, 24],
                [7, 21],
                [4, 18],
                [2, 16, 30],
                [13, 27],
                [11, 25],
            ],
            [[12, 29], [], [], [6], [4], [1], [27], [24], [21], [19], [16], []],
        ),
        "Nagyvenyim": (
            [
                [14, 28],
                [11, 25],
                [11, 25],
                [8, 22],
                [6, 20],
                [3, 17],
                [1, 15, 29],
                [12, 26],
                [9, 23],
                [7, 21],
                [4, 18],
                [2, 16, 30],
            ],
            [[9, 22], [], [], [16], [14], [11], [9], [6], [3], [1], [26], []],
        ),
        "Dunaföldvár": (
            [
                [15, 29],
                [12, 26],
                [12, 26],
                [9, 23],
                [7, 21],
                [4, 18],
                [2, 16, 30],
                [13, 27],
                [10, 24],
                [8, 22],
                [5, 19],
                [3, 17, 31],
            ],
            [
                [10, 24],
                [],
                [12, 26],
                [9, 23],
                [7, 21],
                [4, 18],
                [2, 16, 30],
                [13, 27],
                [10, 24],
                [8, 22],
                [5, 19],
                [],
            ],
        ),
    }[town]
    expected = {
        (D(2026, month, day), label)
        for label, months in (("Recycling", recycling), ("Garden Waste", garden))
        for month, days in enumerate(months, 1)
        for day in days
    }
    if weekday is not None:
        expected |= {
            (day, "General Waste")
            for offset in range(365)
            if (day := D(2026, 1, 1) + datetime.timedelta(days=offset)).weekday()
            == weekday
        }
    path = Path(__file__).parent / f"fixtures/dunanett_hu/{case}.json"
    with cassette.replaying(str(path)):
        entries = Source(municipality=town).fetch()
    assert len(entries) == len(expected)
    assert {(entry.date, entry.type) for entry in entries} == expected
    for entry in entries:
        tree = entry.type == "Garden Waste" and entry.date.month == 1
        assert bool(entry.description) == tree
        if tree:
            assert "Christmas trees only" in entry.description


def _dunanett_response(case: str, interaction: int = -1) -> SimpleNamespace:
    recorded = _dunanett_recording(case)["interactions"][interaction]
    content = base64.b64decode(recorded["content_b64"])
    return SimpleNamespace(
        content=content,
        text=content.decode("utf-8", errors="replace"),
        url=recorded["final_url"],
        status_code=recorded["status"],
    )


@pytest.mark.parametrize("case,town,weekday", _DUNANETT_NEW_TOWNS)
@freeze_time("2027-01-01")
def test_dunanett_new_indices_reject_expired_calendars(
    case: str, town: str, weekday: int | None
) -> None:
    from waste_collection_schedule.source.dunanett_hu import _annual_targets

    with pytest.raises(ResponseShapeError, match="no current annual calendar"):
        _annual_targets(_dunanett_response(case, 0), municipality=town)


def _annual_index(town: str, years: list[int]) -> SimpleNamespace:
    """Small real-shaped indices, with distinct links even within one year."""
    if town == "Perkáta":
        links = "".join(
            f'<a href="https://cdn.example/{i}.pdf">2431_Perkáta_Hulladéknaptár{year}.pdf</a>'
            for i, year in enumerate(years)
        )
        text = f'<custom-page-description description="{escape(links, quote=True)}"></custom-page-description>'
    elif town == "Nagyvenyim":
        text = (
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(
                f"<url><loc>https://nagyvenyim.hu/{year}/01/{i + 1:02}/tajekoztato-a-hulladekszallitas-{year}-evi-rendjerol/</loc></url>"
                for i, year in enumerate(years)
            )
            + "</urlset>"
        )
    else:
        text = (
            '<div class="list">'
            + "".join(
                f'<div class="item"><a href="/{i}/" title="Szelektív és zöld hulladékgyűjtés {year}. évben"></a><div class="name">Szelektív és zöld hulladékgyűjtés {year}. évben</div></div>'
                for i, year in enumerate(years)
            )
            + "</div>"
        )
    return SimpleNamespace(
        text=text,
        content=text.encode(),
        url=f"https://{'dunafoldvar.hu' if town == 'Dunaföldvár' else 'example.org'}/",
    )


@pytest.mark.parametrize("case,town,weekday", _DUNANETT_NEW_TOWNS)
@freeze_time("2026-10-16")
def test_dunanett_indices_keep_future_years_and_reject_competing_links(
    case: str, town: str, weekday: int | None
) -> None:
    from waste_collection_schedule.source.dunanett_hu import _annual_targets

    targets = _annual_targets(
        _annual_index(town, [2027, 2025, 2026]), municipality=town
    )
    assert [year for _, year in targets] == [2026, 2027]
    with pytest.raises(ResponseShapeError, match="ambiguous"):
        _annual_targets(_annual_index(town, [2026, 2026]), municipality=town)


@pytest.mark.parametrize("case,town,weekday", _DUNANETT_NEW_TOWNS)
@freeze_time("2026-10-16")
def test_dunanett_download_year_must_match_published_link(
    case: str, town: str, weekday: int | None
) -> None:
    from waste_collection_schedule.source.dunanett_hu import Source

    # The current document cannot stand in for the next year's publication,
    # even when its URL is a UUID or a yearless file overwritten in place.
    index = _annual_index(town, [2026, 2027])
    with pytest.raises(ResponseShapeError, match="heading year disagrees"):
        Source.parse(
            [index, _dunanett_response(case), _dunanett_response(case)],
            Source(municipality=town),
        )


@pytest.mark.parametrize(
    "change",
    ["heading", "city", "label", "month", "cell", "date", "row", "weekly", "areas"],
)
def test_hu_html_calendar_rejects_incomplete_or_changed_rules(change: str) -> None:
    from bs4 import BeautifulSoup
    from waste_collection_schedule.service import HuWasteCalendar as hu
    from waste_collection_schedule.source.dunanett_hu import Source

    response = _dunanett_response("_html_2026")
    soup = BeautifulSoup(response.text, "html.parser")
    if change == "heading":
        soup.h1.string = "Other title"
    elif change == "city":
        response.text = response.text.replace("Nagyvenyim", "OtherTown")
    elif change == "label":
        for p in soup.select(".entry-content p"):
            if (
                "Biológiailag lebomló hulladék elszállításának időpontjai"
                in p.get_text()
            ):
                p.decompose()
    elif change in ("month", "cell", "date", "row"):
        rows = soup.select(".entry-content table tr")
        if change == "month":
            rows[0].td.string = "XIII."
        elif change == "cell":
            rows[1].td.decompose()
        elif change == "date":
            rows[1].td.string = "32/33"
        else:
            rows[1].decompose()
    else:
        paragraph = soup.select_one(".entry-content p")
        paragraph.string = paragraph.get_text(" ", strip=True).replace(
            "HÉTFŐI" if change == "areas" else "helyett",
            "KEDDI" if change == "areas" else "and",
        )
    if change != "city":
        response.text = str(soup)
    with pytest.raises(ResponseShapeError):
        hu.MonthTableCalendarParser()(response, Source(municipality="Nagyvenyim"))


@pytest.mark.parametrize("change", ["truncated", "day_row", "date", "heading", "city"])
def test_hu_pdf_month_tables_reject_incomplete_or_invalid_documents(
    monkeypatch, change
):
    from waste_collection_schedule.service import HuWasteCalendar as hu
    from waste_collection_schedule.source.dunanett_hu import Source

    response = _dunanett_response("dunaf_ldv_r")
    rows = parsers.PdfTableParser(char_margin=1)(response)
    last_header = max(
        i
        for i, row in enumerate(rows)
        if "December" in " ".join(word.text for word in row.words)
    )
    if change == "truncated":
        del rows[last_header : last_header + 2]
    elif change == "day_row":
        del rows[last_header + 1]
    elif change == "date":
        row = rows[last_header + 1]
        rows[last_header + 1] = row._replace(
            words=(row.words[0]._replace(text="32."), *row.words[1:])
        )
    else:
        old = "2026" if change == "heading" else "Dunaföldvár"
        rows = [
            row._replace(
                words=tuple(
                    word._replace(text=word.text.replace(old, "unknown"))
                    for word in row.words
                )
            )
            for row in rows
        ]
    monkeypatch.setattr(parsers.PdfTableParser, "__call__", lambda *args: rows)
    with pytest.raises(ResponseShapeError):
        hu.MonthTableCalendarParser(pdf=True)(
            response, Source(municipality="Dunaföldvár")
        )


def test_dunanett_still_supports_the_previous_docx_publication():
    import cassette
    from waste_collection_schedule.source.dunanett_hu import Source

    path = Path(__file__).parent / "fixtures/dunanett_hu/_docx_2026.json"
    with freeze_time("2026-10-16"), cassette.replaying(str(path)):
        entries = Source(municipality="Dunaföldvár").fetch()
    assert len(entries) == 47
    assert sum(entry.type == "Garden Waste" for entry in entries) == 21


@pytest.mark.parametrize("table_index", [0, 1], ids=["recycling", "garden"])
def test_hu_docx_requires_all_months_in_every_table(table_index: int) -> None:
    from xml.etree import ElementTree

    from waste_collection_schedule.service import HuWasteCalendar as hu
    from waste_collection_schedule.source.dunanett_hu import Source

    response = _dunanett_response("_docx_2026")
    output = BytesIO()
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with (
        ZipFile(BytesIO(response.content)) as original,
        ZipFile(output, "w") as changed,
    ):
        for entry in original.infolist():
            content = original.read(entry.filename)
            if entry.filename == "word/document.xml":
                # Parse only the checked-in fixture to simulate a truncated document.
                root = ElementTree.fromstring(content)  # nosec B314
                table = root.findall(".//w:tbl", ns)[table_index]
                rows = table.findall("w:tr", ns)
                assert len(rows) == 4
                for row in rows[-2:]:
                    table.remove(row)
                content = ElementTree.tostring(root)
            changed.writestr(entry, content)
    response.content = output.getvalue()
    with pytest.raises(ResponseShapeError, match="month columns"):
        hu.MonthTableCalendarParser(docx=True)(
            response, Source(municipality="Dunaföldvár")
        )


def _changed_docx(response: SimpleNamespace, old: str, new: str) -> SimpleNamespace:
    output = BytesIO()
    with (
        ZipFile(BytesIO(response.content)) as original,
        ZipFile(output, "w") as changed,
    ):
        for entry in original.infolist():
            content = original.read(entry.filename)
            if entry.filename == "word/document.xml":
                assert old in content.decode()
                content = content.decode().replace(old, new).encode()
            changed.writestr(entry, content)
    response.content = output.getvalue()
    return response


@pytest.mark.parametrize(
    "change", ["zip", "xml", "city", "heading", "label", "month", "date", "rows"]
)
def test_hu_docx_calendar_rejects_malformed_documents(change: str) -> None:
    from waste_collection_schedule.service import HuWasteCalendar as hu
    from waste_collection_schedule.source.dunanett_hu import Source

    response = _dunanett_response("_docx_2026")
    if change == "zip":
        response.content = b"PK not a DOCX"
    else:
        old, new = {
            "xml": ("</w:document>", ""),
            "city": ("unaföldvár", "OtherTown"),
            "heading": ("2026", "unknown"),
            "label": ("Szelektív", "Other"),
            "month": ("Február", "OtherMonth"),
            "date": ("15.", "32."),
            "rows": ("w:tr", "w:row"),
        }[change]
        response = _changed_docx(response, old, new)
    with pytest.raises(ResponseShapeError):
        hu.MonthTableCalendarParser(docx=True)(
            response, Source(municipality="Dunaföldvár")
        )


@pytest.mark.parametrize(
    "case,town,docx",
    [("_html_2026", "Nagyvenyim", False), ("dunaf_ldv_r", "Dunaföldvár", True)],
)
def test_hu_month_tables_only_label_trees_when_published(
    case: str, town: str, docx: bool
) -> None:
    from waste_collection_schedule.service import HuWasteCalendar as hu
    from waste_collection_schedule.source.dunanett_hu import Source

    response = _dunanett_response("_docx_2026" if docx else case)
    if docx:
        response = _changed_docx(response, "fenyőfákat", "más hulladékot")
    else:
        response.text = response.text.replace(
            "Januárban csak karácsonyfát szállítanak el!", ""
        )
    records = hu.MonthTableCalendarParser(docx=docx)(
        response, Source(municipality=town)
    )
    assert not any(label == hu.CHRISTMAS_TREES for _, label in records)
    assert (
        len(
            [
                when
                for when, label in records
                if when.month == 1 and label == "zöldhulladék"
            ]
        )
        == 2
    )


@pytest.mark.parametrize("change", ["heading", "links"])
def test_dunanett_docx_article_must_match_index_and_have_one_download(
    change: str,
) -> None:
    from waste_collection_schedule.source.dunanett_hu import _document_url

    response = _dunanett_response("dunaf_ldv_r", 1)
    if change == "heading":
        response.text = response.text.replace("2026", "2025")
    else:
        response.text += '<a href="/other.docx">Naptár</a>'
    with pytest.raises(ResponseShapeError):
        _document_url(response, (response.url, 2026))


@pytest.mark.parametrize(
    "case,town,interaction",
    [
        (case, town, interaction)
        for case, town, _ in _DUNANETT_NEW_TOWNS
        for interaction in range(3 if town == "Dunaföldvár" else 2)
    ],
)
def test_dunanett_new_towns_http_errors_propagate(
    tmp_path: Path, case: str, town: str, interaction: int
) -> None:
    import cassette
    from waste_collection_schedule.source.dunanett_hu import Source

    recording = _dunanett_recording(case)
    recording["interactions"][interaction]["status"] = 503
    path = tmp_path / "unavailable.json"
    path.write_text(json.dumps(recording), encoding="utf-8")
    with cassette.replaying(str(path)), pytest.raises(OSError, match="503"):
        Source(municipality=town).fetch()


def test_gyor_mixed_key_is_general_waste_once_a_day() -> None:
    from waste_collection_schedule.source.gyhg_hu import Source

    source = Source(city="Test", street="Test utca", house_number=1)
    rows = [
        ("2027-01-07", "leftover"),
        ("2027-01-07", "mixed"),
        ("2027-01-14", "mixed"),
    ]
    got = [source.transform(row) for row in source.preprocess(rows, source)]
    assert [(c.date, c.type) for c in got] == [
        (D(2027, 1, 7), "General Waste"),
        (D(2027, 1, 14), "General Waste"),
    ]


@pytest.mark.parametrize("interstitials", [0, 1, 3, 4])
def test_ekoland_asks_again_after_the_one_moment_interstitial(
    monkeypatch, interstitials
):
    """The index page sometimes answers with a self-reloading interstitial.

    It is asked again up to three times, 5 s apart; a fourth interstitial is
    given up on and reported as a changed page.
    """
    from waste_collection_schedule.source import ekolandpolska_com_pl

    page = (
        '<a href="/assets/media/harmonogram-wilkolaz-2026.pdf">Wilkołaz</a>'
        '<a href="/assets/media/harmonogram-wilkolaz-2026-wielorodzinne.pdf">x</a>'
    )
    answers = iter(["<title>One moment, please...</title>"] * interstitials + [page])
    requested, slept = [], []

    def get(url, **_):
        requested.append(url)
        return SimpleNamespace(
            text=next(answers), url=url, status_code=200, raise_for_status=lambda: None
        )

    monkeypatch.setattr(retrievers.time, "sleep", slept.append)
    source = SimpleNamespace(
        session=SimpleNamespace(get=get),
        params={"municipality": "Wilkolaz", "street": "Ostrów"},
    )
    prepare = ekolandpolska_com_pl.Source.retrieve.prepare
    pdf = "https://www.ekolandpolska.com.pl/assets/media/harmonogram-wilkolaz-2026.pdf"
    with freeze_time("2026-10-24"):
        if interstitials > 3:
            with pytest.raises(ValueError, match="no link matching"):
                prepare(source)
        else:
            assert prepare(source) == [pdf]
    attempts = min(interstitials, 3) + 1
    assert len(requested) == attempts
    assert slept == [5] * (attempts - 1)


@pytest.mark.parametrize(
    ("args", "argument"),
    [
        ({"city": "Pisz"}, "street"),
        ({"city": "Pisz", "street": "  "}, "street"),
        (
            {"city": "Pisz", "street": "Lipowa", "building": "wielorodzinna"},
            "house_number",
        ),
    ],
)
def test_pisz_requires_the_address_fields_for_the_selected_building(args, argument):
    from waste_collection_schedule.exceptions import SourceArgumentRequired
    from waste_collection_schedule.source.pisz_pl import Source

    source = Source(**args)
    with pytest.raises(SourceArgumentRequired, match=argument):
        list(source.preprocess("", source))


def test_pisz_missing_flat_number_must_not_return_a_partial_calendar():
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule.exceptions import SourceArgumentRequired
    from waste_collection_schedule.source.pisz_pl import Source

    case = "Pisz, Lipowa 12 (flats)"
    args = {k: v for k, v in Source.TEST_CASES[case].items() if k != "house_number"}
    with cassette.replaying(fixture_path("pisz_pl", case)):
        with pytest.raises(SourceArgumentRequired, match="house_number"):
            Source(**args).fetch()


def test_tamax_wlodowice_includes_bio_and_ash_on_red_dates_and_single_digit_bulky_day():
    from waste_collection_schedule.source.tamax_wlodowice_pl import Source

    response = _recorded_pdf_response("tamax_wlodowice_pl", "Zdów, Hucisko")
    with freeze_time("2026-10-31"):
        rows = Source.parse(response)
    bulky = [r["date"] for r in rows if r["type"] == "Wielkogabarytowe"]
    assert bulky == [D(2026, 10, 2)]
    by_date = {}
    for row in rows:
        by_date.setdefault(row["date"], set()).add(row["type"])
    assert sum(r["type"] == "Popiół" for r in rows) == 12
    for types in by_date.values():
        if "Segregowane" in types:
            assert {"Zmieszane", "Segregowane", "Bio", "Popiół"} <= types
    assert len(rows) == 65


class TestPdfRoundMonthGrid:
    """One row per round, one column per month, blocks per area."""

    MONTHS = (
        "Styczeń Luty Marzec Kwiecień Maj Czerwiec Lipiec Sierpień Wrzesień "
        "Październik Listopad Grudzień"
    ).split()
    ROMAN = "I II III IV V VI VII VIII IX X XI XII".split()

    @staticmethod
    def layout(lines, words, page=0):
        frag = parsers.PdfTextFragment
        return parsers.PdfWordLayout(
            [frag(page, text, x, y) for text, x, y in lines],
            [frag(page, text, x, y) for text, x, y in words],
            [],
        )

    def table(self, header, *, extra_words=(), extra_lines=()):
        """Two blocks (Mixed + Paper rows each); month i's column at x=200+40i."""
        lines = [
            ("Harmonogram od 01.01.2026", 300, 800),
            ("Mixed", 150, 700),
            ("Paper", 150, 680),
            ("Mixed", 150, 600),
            ("Paper", 150, 580),
            ("Lipowa, Polna", 40, 705),
            ("1", 40, 690),
            ("3 Maja", 40, 605),
            *extra_lines,
        ]
        words = [(name, 200 + 40 * i, 750) for i, name in enumerate(header)]
        words += [
            ("5,", 200, 700),  # January, Mixed, block 0
            ("19", 212, 701),  # January, Mixed (second day in the cell)
            ("7", 241, 679),  # February, Paper, block 0
            ("3", 640, 603),  # December, Mixed, block 1
            ("9", 280, 645),  # 35pt from the nearest row label: dropped
            ("4", 100, 700),  # left of the table: not a day
            *extra_words,
        ]
        words += [(text, x, y) for text, x, y in lines if text == "3 Maja"]
        return self.layout(lines, words)

    def grid(self, **kwargs):
        options = {
            "labels": {"Mixed": "Mixed", "Paper": "Paper"},
            "block_start": "Mixed",
            "year_pattern": r"od 01\.01\.(20\d\d)",
        }
        options.update(kwargs)
        return preprocessors.PdfRoundMonthGrid(**options)

    def test_bins_days_into_blocks_rows_and_months(self):
        blocks = self.grid(side_margin=100)([self.table(self.MONTHS)])
        assert [(b.year, b.page, b.top) for b in blocks] == [
            (2026, 0, 700),
            (2026, 0, 600),
        ]
        assert blocks[0].rows == [
            (D(2026, 1, 5), "Mixed"),
            (D(2026, 1, 19), "Mixed"),
            (D(2026, 2, 7), "Paper"),
        ]
        assert blocks[1].rows == [(D(2026, 12, 3), "Mixed")]
        # Side text: the block's street cell, without the "lp." number; the
        # "3 Maja" street (a month name) is neither a header nor block 0's.
        assert blocks[0].side_text == "Lipowa, Polna"
        assert blocks[1].side_text == "3 Maja"

    def test_header_is_the_topmost_complete_row_of_months(self):
        stray = [("Maj", 300, 790)]  # a month name in the title, above the table
        blocks = self.grid()([self.table(self.MONTHS, extra_words=stray)])
        assert blocks[0].rows[0] == (D(2026, 1, 5), "Mixed")
        assert blocks[0].side_text == ""  # side_margin not set

    def test_roman_header_callable_labels_and_stop_pattern(self):
        layout = self.table(
            self.ROMAN,
            extra_lines=[("Zbiórka", 300, 640)],
            extra_words=[("Zbiórka", 300, 640)],
        )
        grid = self.grid(
            labels=lambda text: text if text in ("Mixed", "Paper") else None,
            roman_months=True,
            stop_pattern=r"^zbiorka$",
        )
        blocks = grid([layout])
        assert len(blocks) == 1  # the second block is below the stop word
        assert blocks[0].rows[-1] == (D(2026, 2, 7), "Paper")

    def test_cells_with_dotted_or_run_together_days(self):
        # Hungarian calendars print "12." and "2.,"; a narrow cell runs its
        # days together ("3,17,31"). A year or street number is not a day.
        cells = [("12.", 241, 700), ("3,17,31", 280, 680), ("2026", 320, 700)]
        blocks = self.grid()([self.table(self.MONTHS, extra_words=cells)])
        assert (D(2026, 2, 12), "Mixed") in blocks[0].rows
        assert [date for date, label in blocks[0].rows if date.month == 3] == [
            D(2026, 3, 3),
            D(2026, 3, 17),
            D(2026, 3, 31),
        ]
        assert not [date for date, _ in blocks[0].rows if date.month == 4]

    def test_row_tolerance_none_keeps_far_days(self):
        blocks = self.grid(row_tolerance=None)([self.table(self.MONTHS)])
        assert (D(2026, 3, 9), "Paper") in blocks[0].rows

    def test_changed_layout_raises(self):
        with pytest.raises(ResponseShapeError):
            self.grid()([self.table(self.MONTHS[:11])])
        with pytest.raises(ResponseShapeError):
            self.grid(year_pattern=r"rok (20\d\d)")([self.table(self.MONTHS)])
        impossible = [("31", 241, 680)]  # 31 February
        with pytest.raises(ResponseShapeError):
            self.grid()([self.table(self.MONTHS, extra_words=impossible)])


def _dtkh_layout(*texts, words=()):
    """A calendar page from (x, y, text) lines and (x, y, text) words."""
    fragment = parsers.PdfTextFragment
    return parsers.PdfWordLayout(
        [fragment(0, text, x, y) for x, y, text in texts],
        [fragment(0, text, x, y) for x, y, text in words],
        [],
    )


class TestDtkhNotes:
    def test_general_days_below_the_label_and_by_area(self):
        from waste_collection_schedule.source import dtkh_hu

        below = _dtkh_layout(
            (150, 143, "Vegyes hulladékgyűjtési nap:"),
            (98, 129, "CSÜTÖRTÖK"),
            (550, 143, "Kérjük, a hulladékokat"),
        )
        assert dtkh_hu._general_weekdays(below, {"city": "Decs"}) == {3}
        areas = _dtkh_layout(
            (150, 155, "Vegyes hulladékgyűjtési nap:"),
            (137, 143, "Kiskunlacháza belterület -"),
            (268, 143, "Szerda"),
            (136, 131, "Kiskunlacháza kertváros - Hétfő"),
        )
        town = {"city": "Kiskunlacháza"}
        assert dtkh_hu._general_weekdays(areas, town) == set()
        assert dtkh_hu._general_weekdays(areas, {**town, "district": "kertváros"}) == {
            0
        }
        rule = _dtkh_layout(
            (150, 180, "Vegyes hulladékgyűjtési nap"),
            (130, 168, "Belterület: Csütörtök"),
            (150, 156, "Zákányszék külterület I. KEDD"),
        )
        town = {"city": "Zákányszék"}
        assert dtkh_hu._general_weekdays(rule, town) == set()
        assert dtkh_hu._general_weekdays(rule, {**town, "district": "belterület"}) == {
            3
        }

    @pytest.mark.parametrize(
        "city, district, days",
        [
            ("Ruzsa", "külterület", [15, 29]),
            ("Ruzsa", "Külterület", [15, 29]),
            ("Forráskút", "külterület", [27]),
            ("Bordány", "Mező dűlő", [6]),
            ("Bordány", "Béke dűlő", [7]),
            ("Bordány", "külterület", []),
            ("Ásotthalom", "III.-IV. körzet", [11, 25]),
            ("Ásotthalom", "külterület: III.-IV. körzet", [11, 25]),
            ("Ruzsa", None, []),
        ],
    )
    def test_general_days_of_an_area_with_a_rule(self, city, district, days):
        from waste_collection_schedule.source import dtkh_hu

        label = "Vegyes hulladékgyűjtési nap külterület:"
        notes = {
            "Ruzsa": [f"{label} PÁROS HÉT PÉNTEK"],
            "Forráskút": [f"{label} MINDEN HÓNAP UTOLSÓ SZERDA"],
            "Bordány": [
                label,
                "• Minden hónap első szerda: Bordány dűlő, Mező dűlő",
                "• Minden hónap első csütörtök: Kiskertek, Béke dűlő",
            ],
            "Ásotthalom": [
                "Vegyes hulladékgyűjtési nap",
                "Ásotthalom külterület: III.-IV. körzet páros hét hétfő",
            ],
        }
        layout = _dtkh_layout(
            *((180, 160 - 12 * n, text) for n, text in enumerate(notes[city]))
        )
        dates = dtkh_hu._general_rule_dates(
            layout, 2027, {"city": city, "district": district}
        )
        assert [d.day for d in dates if d.month == 1] == days

    def test_general_days_added_to_the_district(self):
        from waste_collection_schedule.source import dtkh_hu

        def split(city, district):
            params, days = dtkh_hu._split_general_days(
                {"city": city, "district": district}
            )
            return params["district"], days

        assert split("Paks", "Hétfő (péntek)") == ("Hétfő", {4})
        assert split("Paks", "Hétfő") == ("Hétfő", set())
        assert split("Szekszárd", "(hétfő, csütörtök)") == (None, {0, 3})
        assert split("Tass", "Üdülő (Duna-part)") == ("Üdülő (Duna-part)", set())
        assert split("Vecsés", "Kék körzet (kedd)") == ("Kék körzet (kedd)", set())

        layout = _dtkh_layout(
            (150, 180, "Vegyes hulladékgyűjtési nap:"),
            (130, 168, "HÉTFŐ, KEDD, PÉNTEK"),
        )
        town = {"city": "Paks", "district": "Hétfő (szerda)"}
        dtkh_hu._check_general_days(layout, {4}, town)
        with pytest.raises(SourceArgumentNotFoundWithSuggestions) as error:
            dtkh_hu._check_general_days(layout, {2}, town)
        assert "Hétfő (péntek)" in str(error.value)

    def test_general_day_that_changes_during_the_year(self):
        from waste_collection_schedule.source import dtkh_hu

        layout = _dtkh_layout(
            (
                100,
                600,
                "2027. évi február hónaptól a kommunális hulladékszállítás napja "
                "keddi napról pénteki napra változik!",
            )
        )
        dates = dtkh_hu._general_dates(layout, 2027, 4)
        assert dates[3:5] == [datetime.date(2027, 1, 26), datetime.date(2027, 2, 5)]

    def test_both_printed_tree_dates_and_the_listed_weekday(self):
        from waste_collection_schedule.service.DtkhTownCalendar import tree_dates

        def read(days, weekday=None):
            line = f"Fenyőfa gyűjtés: {days}"
            return [d.day for d in tree_dates(_dtkh_layout((100, 500, line)), weekday)]

        assert read("2027. január 14. és 2027. január 28.") == [14, 28]
        listed = "2027. január 11 és 12, 2027. január 25 és 26."
        assert read(listed, 1) == [12, 26]
        assert read(listed) == []
        assert read("2027. január 4 - 8. és 2027. január 18 - 22.", 0) == []

    def test_morahalom_gives_each_side_its_own_dates(self):
        from waste_collection_schedule.service import DtkhTownCalendar as towns

        months = (
            "Január Február Március Április Május Június Július Augusztus "
            "Szeptember Október November December"
        ).split()
        words = [(150 + 40 * n, 300, name) for n, name in enumerate(months)]
        words += [(150, 280, "7"), (150, 265, "14"), (150, 250, "13")]
        layout = _dtkh_layout(
            (100, 600, "2027. évi hulladéknaptár - Mórahalom"),
            (50, 280, "Szelektív - Észak"),
            (50, 265, "Szelektív - Dél"),
            (50, 250, "Zöldhulladék"),
            (130, 200, "Északi oldal: HÉTFŐ"),
            (130, 188, "Déli oldal: KEDD"),
            words=words,
        )

        def read(district):
            rows = towns.town_rows(layout, {"city": "Mórahalom", "district": district})
            return {(kind, date.day) for date, kind in rows if date.month == 1}

        assert read(None) == {(towns.GREEN, 13)}
        north = read("Észak")
        assert (towns.SELECTIVE, 7) in north and (towns.SELECTIVE, 14) not in north
        assert (towns.MIXED, 4) in north
        assert (towns.SELECTIVE, 14) in read("Kedd")
        with pytest.raises(SourceArgumentNotFoundWithSuggestions):
            read("Nyugat")


class TestPdfMonthDayGrid:
    @staticmethod
    def layout(lines, words, page=0):
        fragment = parsers.PdfTextFragment
        return parsers.PdfWordLayout(
            [fragment(page, text, x, y) for text, x, y in lines],
            [fragment(page, text, x, y) for text, x, y in words],
            [],
        )

    def test_reads_three_month_columns_and_collects_the_row_label(self):
        layout = self.layout(
            [
                ("Calendar 2026", 300, 800),
                ("Nemėžis and nearby villages", 100, 700),
            ],
            [
                ("Spalis", 200, 750),
                ("Lapkritis", 250, 750),
                ("Gruodis", 300, 750),
                ("7,", 200, 700),
                ("21", 210, 700),
                ("4", 250, 700),
                ("2,16,30", 300, 700),
            ],
        )

        rows = preprocessors.PdfMonthDayGrid(
            year_pattern=r"\b(20\d{2})\b",
            month_locale="lt",
            column_counts=(3,),
        )([layout])

        assert len(rows) == 1
        assert rows[0].label == "Nemėžis and nearby villages"
        assert rows[0].column_count == 3
        assert rows[0].cells == [
            (0, D(2026, 10, 7)),
            (0, D(2026, 10, 21)),
            (1, D(2026, 11, 4)),
            (2, D(2026, 12, 2)),
            (2, D(2026, 12, 16)),
            (2, D(2026, 12, 30)),
        ]

    def test_keeps_repeated_month_headings_as_distinct_columns(self):
        layout = self.layout(
            [
                ("Calendar 2026", 300, 800),
                ("Location one", 100, 700),
                ("Location two", 100, 650),
            ],
            [
                ("Spalis", 200, 750),
                ("Lapkritis", 250, 750),
                ("Gruodis", 300, 750),
                ("Spalis", 350, 750),
                ("Lapkritis", 400, 750),
                ("Gruodis", 450, 750),
                ("9", 200, 700),
                ("1", 350, 700),
                ("11", 400, 700),
                ("8", 450, 650),
            ],
        )

        rows = preprocessors.PdfMonthDayGrid(
            year_pattern=r"\b(20\d{2})\b",
            month_locale="lt",
            column_counts=(6,),
        )([layout])

        assert [row.label for row in rows] == ["Location one", "Location two"]
        assert rows[0].cells == [
            (0, D(2026, 10, 9)),
            (3, D(2026, 10, 1)),
            (4, D(2026, 11, 11)),
        ]
        assert rows[1].cells == [(5, D(2026, 12, 8))]

    def test_changed_month_grid_shape_raises(self):
        layout = self.layout(
            [("Calendar 2026", 300, 800)],
            [("Spalis", 200, 750), ("Lapkritis", 250, 750)],
        )
        with pytest.raises(ResponseShapeError, match="month-heading"):
            preprocessors.PdfMonthDayGrid(
                year_pattern=r"\b(20\d{2})\b",
                month_locale="lt",
                column_counts=(3,),
            )([layout])


def test_marker_calendar_half_cell_bar_reaches_its_day_numbers():
    from waste_collection_schedule.parsers import PdfVector
    from waste_collection_schedule.service.PdfMarkerCalendar import (
        MarkerCalendarParser,
        _Anchor,
    )

    parser = MarkerCalendarParser([], placement="cell")
    bar = PdfVector(0, 172, 530, 206, 539, None, (0.4, 0.7, 0.3))
    days = [
        _Anchor(0, 16, 180, 547),
        _Anchor(0, 17, 197, 547),
        _Anchor(0, 23, 180, 528.7),
        _Anchor(0, 24, 197, 528.7),
        _Anchor(0, 25, 214, 528.7),
        _Anchor(1, 23, 180, 528.7),
    ]
    assert parser._anchors_of(bar, days) == days[2:4]


def test_marker_calendar_year_pattern_joins_a_year_printed_in_pieces():
    from waste_collection_schedule.service.PdfMarkerCalendar import (
        MarkerCalendarParser,
    )

    split = MarkerCalendarParser([], year_pattern=r"Giugno\s+(20)\s+(\d\d)\b")
    assert split._year("Maggio Giugno 20 26 1 GI 2 VE", "") == 2026
    whole = MarkerCalendarParser([], year_pattern=r"Calendar\s+(20\d\d)")
    assert whole._year("Collection Calendar 2027", "") == 2027


def test_marker_calendar_read_headings_off_numbers_columns_in_order(monkeypatch):
    import datetime

    from waste_collection_schedule.parsers import (
        PdfTextFragment,
        PdfVector,
        PdfWordLayout,
    )
    from waste_collection_schedule.service import PdfMarkerCalendar
    from waste_collection_schedule.service.PdfMarkerCalendar import (
        Marker,
        MarkerCalendarParser,
    )

    # Three day-row columns of 2026 whose headings sit unevenly (104, 246,
    # 396 over columns at 85, 222, 360), each 1st marked with a dot.
    words = [
        PdfTextFragment(0, name, x, 1057)
        for name, x in (("Gennaio", 104), ("Febbraio", 246), ("Marzo", 396))
    ]
    vectors = []
    for x, days in ((85, 31), (222, 28), (360, 31)):
        for day in range(1, days + 1):
            words.append(PdfTextFragment(0, str(day), x, 1030 - 27 * day))
        vectors.append(PdfVector(0, x + 20, 1000, x + 26, 1006, None, (1, 0, 0)))
    layout = PdfWordLayout(lines=[], words=words, vectors=vectors)

    class _Layout:
        def __init__(self, **_):
            pass

        def __call__(self, *_):
            return [layout]

    monkeypatch.setattr(PdfMarkerCalendar, "PdfWordLayoutParser", _Layout)
    response = type("R", (), {"url": "https://example.org/calendario_2026.pdf"})()
    markers = [Marker("Dot", (1, 0, 0))]

    rows = MarkerCalendarParser(markers, read_headings=False, min_markers=3)(response)
    assert rows == [(datetime.date(2026, month, 1), "Dot") for month in (1, 2, 3)]


def test_kozszolg_tries_next_years_file_name_and_keeps_only_a_pdf() -> None:
    from waste_collection_schedule.source.kozszolg_hu import _guessed, _if_published

    shown = ["https://example.org/8500_Papa_Hulladeknaptar2026v2.pdf"]
    wanted = "https://example.org/8500_Papa_Hulladeknaptar2027.pdf"
    with freeze_time("2026-12-31"):
        assert _guessed(shown, 0) is None
        assert _guessed(shown, 1) == wanted
        pick = _if_published(1).pick
        assert pick(SimpleNamespace(content=b"%PDF-1.7"), shown) == wanted
        assert pick(SimpleNamespace(content=b"<html>404</html>"), shown) is None
    with freeze_time("2027-01-02"):
        assert _guessed(shown, 0) == wanted


def test_marker_calendar_continuations_and_text_annotations(monkeypatch):
    from waste_collection_schedule.parsers import PdfTextFragment, PdfWordLayout
    from waste_collection_schedule.service import PdfMarkerCalendar

    words = [
        PdfTextFragment(0, name, x, 400) for name, x in (("Marzo", 60), ("Aprile", 250))
    ]
    words.extend(
        [
            PdfTextFragment(0, "6", 60, 350),
            PdfTextFragment(0, "A", 180, 350),
            PdfTextFragment(0, "3", 250, 350),
            PdfTextFragment(0, "B", 370, 350),
            PdfTextFragment(1, "20", 60, 390),
            PdfTextFragment(1, "A", 180, 390),
            PdfTextFragment(1, "17", 250, 390),
            PdfTextFragment(1, "B", 370, 390),
        ]
    )
    layout = PdfWordLayout(lines=[], words=words, vectors=[])

    class Layout:
        def __init__(self, **_):
            pass

        def __call__(self, *_):
            return [layout]

    monkeypatch.setattr(PdfMarkerCalendar, "PdfWordLayoutParser", Layout)
    response = SimpleNamespace(url="https://example.org/calendar_2026.pdf")
    parser = PdfMarkerCalendar.MarkerCalendarParser(
        [],
        continuation_pages=True,
        text_markers={"A": "Zone A", "B": "Zone B"},
        row_reach=160,
        min_markers=4,
    )
    assert parser(response) == [
        (D(2026, 3, 6), "Zone A"),
        (D(2026, 3, 20), "Zone A"),
        (D(2026, 4, 3), "Zone B"),
        (D(2026, 4, 17), "Zone B"),
    ]


def test_marker_calendar_accepts_a_stroked_icon_without_using_an_unpainted_fill():
    from waste_collection_schedule.parsers import PdfVector
    from waste_collection_schedule.service.PdfMarkerCalendar import Marker, _same_color

    marker = Marker("Paper", (0.145, 0.541, 0.753))
    assert _same_color(PdfVector(0, 0, 0, 12, 16, marker.color, None), marker)
    assert not _same_color(PdfVector(0, 0, 0, 12, 16, marker.color, (0, 0, 0)), marker)


def test_selargius_independent_zones_and_continuation_pages():
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule import waste_types as wt
    from waste_collection_schedule.source.selargiusostenibile_it import Source

    outputs = []
    for case, args in Source.TEST_CASES.items():
        with cassette.replaying(fixture_path("selargiusostenibile_it", case)):
            outputs.append({(r.date, r.waste_type.id) for r in Source(**args).fetch()})
    paese_a, paese_b, suplanu_a = outputs
    assert (D(2026, 3, 6), wt.GENERAL_WASTE.id) in paese_a
    assert (D(2026, 3, 6), wt.GENERAL_WASTE.id) not in paese_b
    assert (D(2026, 3, 13), wt.GENERAL_WASTE.id) in paese_b
    assert (D(2026, 3, 5), wt.PAPER.id) in paese_a
    assert (D(2026, 3, 5), wt.PAPER.id) not in suplanu_a
    assert (D(2026, 3, 6), wt.PAPER.id) in suplanu_a
    assert (D(2027, 2, 26), wt.PAPER.id) in suplanu_a
    assert (D(2027, 2, 27), wt.ORGANIC.id) in paese_a


class TestOutlinedDayRows:
    """Text labels dated by the outlined day rows and month headings."""

    TOP = 459.0
    PITCH = 13.7

    def layout(self, *, february_days=28):
        frag = parsers.PdfTextFragment
        vec = parsers.PdfVector
        black = (0.0, 0.0, 0.0)
        vectors = []
        # Outlined month names: a legend title on the left, then January and
        # February over their columns.
        for x0 in (120, 130, 140, 240, 250, 260, 345, 355, 365):
            vectors.append(vec(0, x0, 476, x0 + 6, 484, None, black))
        # Day number and weekday glyphs, one row per day.
        for x0, days in ((211, 31), (316, february_days)):
            for day in range(days):
                y = self.TOP - day * self.PITCH
                vectors.append(vec(0, x0, y - 4, x0 + 5, y + 4, None, black))
                vectors.append(vec(0, x0 + 12, y - 4, x0 + 16, y + 4, None, black))
        words = [
            frag(0, "GENNAIO - GIUGNO 2027", 580, 510),
            frag(0, "UMIDO", 255, self.TOP - 1.8),  # 1 January
            frag(0, "PLASTICA", 291, self.TOP - 1.8),
            frag(0, "VETRO VERDE", 273, self.TOP - 30 * self.PITCH - 1.8),
            frag(0, "CARTA", 378, self.TOP - self.PITCH - 1.8),  # 2 February
            frag(0, "SECCO", 160, self.TOP - 1.8),  # the legend
            frag(0, "Festività", 378, 20),
        ]
        return parsers.PdfWordLayout(words, words, vectors)

    def parser(self):
        from waste_collection_schedule.service.PdfOutlinedCalendar import (
            OutlinedDayRowsParser,
        )

        return OutlinedDayRowsParser(
            ["UMIDO", "PLASTICA", "VETRO", "VERDE", "CARTA", "SECCO"],
            year_pattern=r"GIUGNO (20\d\d)",
            min_labels=1,
        )

    def test_dates_labels_by_row_and_heading(self):
        assert self.parser().read(self.layout()) == [
            (D(2027, 1, 1), "PLASTICA"),
            (D(2027, 1, 1), "UMIDO"),
            (D(2027, 1, 31), "VERDE"),
            (D(2027, 1, 31), "VETRO"),
            (D(2027, 2, 2), "CARTA"),
        ]

    def test_a_column_running_past_its_month_raises(self):
        with pytest.raises(ResponseShapeError):
            self.parser().read(self.layout(february_days=29))


def test_halley_portal_attachment_conversation():
    from types import SimpleNamespace

    from waste_collection_schedule.service import HalleyPortal

    listing = SimpleNamespace(
        url="https://www.comune.example.it/novita/avvisi/avvisi.html",
        text=(
            '<a href="https://www.comune.example.it/novita/avvisi/novita_6.html">'
            "Calendario 2026 raccolta rifiuti</a>"
            '<a href="/novita/avvisi/novita_19.html">'
            "Calendario 2027 raccolta rifiuti differenziata</a>"
            '<a href="/novita/avvisi/novita_17.html">Scadenza carte</a>'
        ),
    )
    news = HalleyPortal.news_pick(r"calendario.*raccolta")(listing)
    assert news == "https://www.comune.example.it/novita/avvisi/novita_19.html"

    page = SimpleNamespace(
        url=news,
        text=(
            "<a href=\"javascript:SCHIOCCIOLA('en=eg696&MESSA=PUBBLICA&DSK=0000"
            "&NOME=Calendario rifiuti 2027.pdf&FORM=pdf','EG0/EGDOCVISJS.HBL')\">"
            "Calendario</a>"
        ),
    )
    attachment = HalleyPortal.attachment_pick(r"\.pdf")(page)
    assert HalleyPortal.download_body(attachment) == (
        # codespell:ignore-next-line ser
        '--AZazAZ\r\n&name="protocollo=https&ser=www.comune.example.it&'
        "en=eg696&MESSA=PUBBLICA&DSK=0000&NOME=Calendario rifiuti 2027.pdf"
        '&FORM=pdf&PAGINA="\r\n\n\r\n--AZazAZ--\r\n'
    )


def test_marker_calendar_below_binds_symbols_to_the_day_number_heading_the_cell():
    from waste_collection_schedule.parsers import PdfVector
    from waste_collection_schedule.service.PdfMarkerCalendar import (
        MarkerCalendarParser,
        _Anchor,
    )

    parser = MarkerCalendarParser([], placement="below", row_reach=40)
    # Monday 2 and Tuesday 3 head their cells at y=277; the week above
    # starts at y=327.
    days = [
        _Anchor(0, 1, 416, 327),
        _Anchor(0, 2, 37.6, 277),
        _Anchor(0, 16, 40.5, 226),
        _Anchor(0, 3, 100.6, 277),
    ]
    first = PdfVector(0, 31.3, 244, 40.2, 253.5, None, (0.9, 0.2, 0.1))
    last = PdfVector(0, 85.7, 249, 88.8, 251.4, None, (0.9, 0.2, 0.1))
    next_cell = PdfVector(0, 96, 244, 105, 253, None, (0.9, 0.2, 0.1))
    below_16 = PdfVector(0, 32.3, 193, 41.2, 202.5, None, (0.9, 0.2, 0.1))
    assert parser._anchors_of(first, days) == [days[1]]
    assert parser._anchors_of(last, days) == [days[1]]
    assert parser._anchors_of(next_cell, days) == [days[3]]
    assert parser._anchors_of(below_16, days) == [days[2]]
    # Nothing above within reach: not a day's symbol.
    legend = PdfVector(0, 31, 500, 40, 510, None, (0.9, 0.2, 0.1))
    assert parser._anchors_of(legend, days) == []


def _month_grid_with_week_numbers(x, y, first_column, days, first_week):
    """A month's day numbers, seven to a row, week numbers left of each row."""
    from waste_collection_schedule.service.PdfMarkerCalendar import _Anchor

    cells = [
        _Anchor(
            0,
            day,
            x + 26 * ((day - 1 + first_column) % 7 + 1),
            y - 17 * ((day - 1 + first_column) // 7),
        )
        for day in range(1, days + 1)
    ]
    weeks = [
        _Anchor(0, first_week + row, x, y - 17 * row)
        for row in range(5)
        if first_week + row <= 31
    ]
    return cells, weeks


def test_marker_calendar_binds_grids_with_uneven_headings_and_week_numbers():
    from waste_collection_schedule.parsers import PdfTextFragment
    from waste_collection_schedule.service.PdfMarkerCalendar import (
        MarkerCalendarParser,
        _Anchor,
    )

    # Week numbers up to 31 read as days and narrow the gap between the grids.
    july, july_weeks = _month_grid_with_week_numbers(20, 720, 3, 31, 26)
    august, august_weeks = _month_grid_with_week_numbers(240, 720, 6, 31, 30)
    margin = [_Anchor(0, 3, 466, 700), _Anchor(0, 21, 490, 700)]
    words = [
        PdfTextFragment(0, "JUILLET", 77, 757),
        PdfTextFragment(0, "AOÛT", 283, 762),  # set 5 points higher
    ]
    months, first = MarkerCalendarParser([], placement="cell")._months_from_headings(
        words, [*july, *july_weeks, *august, *august_weeks, *margin]
    )
    assert first == 7
    assert {months[a] for a in july} == {7}
    assert {months[a] for a in august} == {8}


def test_marker_calendar_reads_split_and_overpainted_cells(monkeypatch):
    from waste_collection_schedule.parsers import (
        PdfTextFragment,
        PdfVector,
        PdfWordLayout,
    )
    from waste_collection_schedule.service import PdfMarkerCalendar

    red, green, blue = (0.9, 0.1, 0.1), (0.1, 0.9, 0.1), (0.1, 0.1, 0.9)
    words = [
        PdfTextFragment(0, "2027", 20, 800),
        PdfTextFragment(0, "MARS", 60, 757),
        PdfTextFragment(0, "AVRIL", 280, 757),
    ]
    for x, first_column, days in ((20, 0, 31), (240, 3, 30)):
        cells, _ = _month_grid_with_week_numbers(x, 720, first_column, days, 40)
        words.extend(PdfTextFragment(0, str(a.day), a.x, a.y) for a in cells)

    def fill(x0, y0, x1, y1, color):
        return PdfVector(0, x0, y0, x1, y1, None, color)

    vectors = [
        # Mondays 1 to 22 March: two strips, the red one painted over on the 8th.
        fill(33, 661, 46, 728, red),
        fill(46, 661, 59, 728, green),
        fill(33, 695, 59, 711, green),
        # Thursday 4 March: three strips, one collection each.
        fill(111, 712, 119.7, 729, red),
        fill(119.7, 712, 128.4, 729, green),
        fill(128.4, 712, 137, 729, blue),
        # Neighbouring full cells stay two days: 9 and 10 March.
        fill(59, 695, 85, 711, blue),
        fill(85, 695, 111, 711, red),
    ]

    class _Layout:
        def __init__(self, **_kwargs):
            pass

        def __call__(self, _response, _source):
            return [PdfWordLayout(words, words, vectors)]

    monkeypatch.setattr(PdfMarkerCalendar, "PdfWordLayoutParser", _Layout)
    size = {"width": (1.0, 300.0), "height": (1.0, 300.0)}
    rows = PdfMarkerCalendar.MarkerCalendarParser(
        [
            PdfMarkerCalendar.Marker("red", red, **size),
            PdfMarkerCalendar.Marker("green", green, **size),
            PdfMarkerCalendar.Marker("blue", blue, **size),
        ],
        placement="cell",
        year_pattern=r"(20\d\d)",
        min_markers=1,
    )(type("Response", (), {"url": "x"})())
    found: dict[str, list[int]] = {}
    for day, label in rows:
        assert (day.year, day.month) == (2027, 3)
        found.setdefault(label, []).append(day.day)
    assert found == {
        "red": [1, 4, 10, 15, 22],
        "green": [1, 4, 8, 15, 22],
        "blue": [4, 9],
    }


def test_marker_calendar_page_headings_accept_a_lone_heading_over_a_month():
    from waste_collection_schedule.parsers import PdfTextFragment
    from waste_collection_schedule.service.PdfMarkerCalendar import (
        MarkerCalendarParser,
        _Anchor,
    )

    grid = [
        _Anchor(0, day, 40 + 60 * ((day - 1) % 7), 330 - 50 * ((day - 1) // 7))
        for day in range(1, 29)
    ]
    prose = [_Anchor(1, 16, 100, 300), _Anchor(1, 3, 120, 300)]
    words = [
        PdfTextFragment(0, "FEBBRAIO", 110, 380),
        PdfTextFragment(0, "26", 220, 380),
        PdfTextFragment(1, "maggio", 100, 320),  # "dal 3 maggio ... 16 kg"
    ]
    anchors = [*grid, *prose]

    months, first = MarkerCalendarParser([], placement="below")._months_from_headings(
        words, anchors
    )
    assert months == {}
    assert first is None

    months, first = MarkerCalendarParser(
        [], placement="below", page_headings=True
    )._months_from_headings(words, anchors)
    assert first == 2
    assert {months[a] for a in grid} == {2}
    assert not any(a in months for a in prose)


_MARKED_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
_MARKED_WEEKDAYS = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")


def _marked_calendar_pdf(
    *,
    year=2026,
    columns=7,
    omitted=None,
    duplicate_days=None,
    bad_day=None,
    year_label=True,
    hidden_blue=False,
    marked_day=(1, 26),
    cancelled=None,
    row_band=False,
    heading_year=False,
    stray_number=False,
    tiny_last_week=False,
):
    """A complete printed calendar; January 26 has fill and stroke markers."""
    import calendar
    from io import BytesIO

    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    for month, name in enumerate(_MARKED_MONTHS, 1):
        page = writer.add_blank_page(width=220, height=800)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        commands = []

        def text(value, x, y, color="0 0 0", size=9, output_commands=commands):
            output_commands.append(
                f"BT /F1 {size} Tf {color} rg {x} {y} Td ({value}) Tj ET"
            )

        if year_label:
            text(f"YEAR {year}", 20, 760)
        text(f"{name} {year}" if heading_year else name, 20, 700)
        if stray_number and month == 1:
            commands.append("BT /F1 8 Tf 1 1 1 rg 20 610 Td (22) Tj ET")
        for column, label in enumerate(_MARKED_WEEKDAYS[:columns]):
            text(label, 20 + 20 * column, 680)
        weeks = calendar.monthcalendar(year, month)
        for week, days in enumerate(weeks):
            for column, day in enumerate(days[:columns]):
                if not day:
                    continue
                x, y = 20 + 20 * column, 660 - 20 * week
                if (month, day) == cancelled:
                    commands.append(f"q 1 .11 .49 rg {x - 2} {y - 4} 16 14 re f Q")
                    continue
                marked = (month, day) == marked_day
                if marked and hidden_blue:
                    commands.append(f"q 0 0 1 rg {x + 1} {y - 1} 8 8 re f Q")
                if marked:
                    width = 136 if row_band else 16
                    commands.append(f"q 0 0 0 rg {x - 2} {y - 4} {width} 14 re f Q")
                    commands.append(f"q 1 0 0 RG 2 w {x - 2} {y - 4} {width} 14 re S Q")
                if (month, day) != omitted:
                    value = 32 if (month, day) == bad_day else day
                    if duplicate_days:
                        value = duplicate_days.get((month, day), value)
                    tiny = tiny_last_week and week == len(weeks) - 1
                    text(value, x, y, "1 1 1" if marked else "0 0 0", 8 if tiny else 9)
        stream = DecodedStreamObject()
        stream.set_data("\n".join(commands).encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def _marked_parser(**kwargs):
    from waste_collection_schedule.service.MarkedPdfCalendar import (
        MarkedPdfCalendarParser,
    )

    columns = kwargs.pop("columns", 7)
    return MarkedPdfCalendarParser(
        months=_MARKED_MONTHS,
        weekdays=_MARKED_WEEKDAYS[:columns],
        year_pattern=r"YEAR (20\d{2})",
        alignment="left",
        colors={
            "general": ((0, 0, 0),),
            "organic": ((1, 0, 0),),
            "recycling": ((0, 0, 1),),
        },
        **kwargs,
    )


@pytest.mark.parametrize("year,columns", [(2026, 7), (2027, 7), (2026, 5), (2027, 5)])
def test_marked_pdf_grid_reads_combined_fill_and_stroke_across_year_layouts(
    year, columns
):
    response = SimpleNamespace(content=_marked_calendar_pdf(year=year, columns=columns))
    rows = _marked_parser(columns=columns)(response)
    assert [(r["date"], r["type"]) for r in rows] == [
        (D(year, 1, 26), "general"),
        (D(year, 1, 26), "organic"),
    ]


@pytest.mark.parametrize("allow_missing", [False, True])
def test_marked_pdf_missing_unmarked_holiday_is_opt_in(allow_missing):
    response = SimpleNamespace(content=_marked_calendar_pdf(omitted=(1, 1)))
    if allow_missing:
        assert len(_marked_parser(allow_unmarked_missing_days=True)(response)) == 2
    else:
        with pytest.raises(ValueError, match="Incomplete printed grid"):
            _marked_parser()(response)


def _delkom_urls(day: str, municipality: str) -> list[str]:
    from waste_collection_schedule.source import delkom_hu

    base = "https://delkom.hu/letoltes/hulladeknaptar"
    links = (
        f"<a href='{base}/Kisdobsza.pdf'>Kisdobsza</a>"
        f"<a href='{base}-nov1/kisdobsza.pdf'>Kisdobsza – november 1-jétől</a>"
        f"<a href='{base}/2027/Kisdobsza.pdf'>Kisdobsza &#8211; 2027</a>"
        f"<a href='{base}/Kisdobsza-puszta.pdf'>Kisdobsza-puszta</a>"
        f"<a href='{base}/Szigetvar,Zsibot.pdf'>Szigetvár,Zsibót</a>"
        f"<a href='{base}/2027/Szigetvar_Zsibot.pdf'>Szigetvár, Zsibót &#8211; 2027</a>"
    )
    page = SimpleNamespace(
        url="https://delkom.hu/", json=lambda: [{"content": {"rendered": links}}]
    )
    with freeze_time(day):
        urls = delkom_hu._calendars(page, municipality=municipality)
    return [url.removeprefix(base) for url in urls]


def test_delkom_reads_next_year_beside_this_year_and_then_alone() -> None:
    notice = "-nov1/kisdobsza.pdf"
    assert _delkom_urls("2026-12-31", "Kisdobsza") == [
        "/Kisdobsza.pdf",
        "/2027/Kisdobsza.pdf",
        notice,
    ]
    assert _delkom_urls("2027-01-01", "kisdobsza") == ["/2027/Kisdobsza.pdf", notice]
    assert _delkom_urls("2027-01-01", "Kisdobsza-puszta") == ["/Kisdobsza-puszta.pdf"]


def test_delkom_joins_the_years_of_a_name_punctuated_differently() -> None:
    both = ["/Szigetvar,Zsibot.pdf", "/2027/Szigetvar_Zsibot.pdf"]
    assert _delkom_urls("2026-12-31", "Szigetvár, Zsibót") == both
    assert _delkom_urls("2027-01-01", "Szigetvár,Zsibót") == both[1:]


def test_pecs_star_marks_a_collection_point_and_not_a_part_of_the_street() -> None:
    from waste_collection_schedule.parsers import PdfVector, PdfWordLayout
    from waste_collection_schedule.service.HuCalendarGrid import _row_streets

    rows = [
        ("7628", ["KISKERTI DŰLŐ *", "(Gyűjtőpont: Pacca dűlő vége, konténer)"]),
        ("7691", ["BOGÁNCS DŰLŐ *", "Szőlőhegy egy része konténeres /7 db 1100"]),
        ("7635", ["ABALIGETI ÚT"]),
    ]
    lines, vectors = [], []
    for index, (code, names) in enumerate(rows):
        top = 500 - 40 * index
        lines.append(parsers.PdfTextFragment(0, code, 45, top - 20))
        lines.append(parsers.PdfTextFragment(0, "kedd, péntek", 300, top - 20))
        lines += [
            parsers.PdfTextFragment(0, name, 110, top - 12 - 10 * i)
            for i, name in enumerate(names)
        ]
    for y in range(500, 370, -40):
        vectors.append(PdfVector(0, 30, y, 800, y + 1, None, None))
    found = _row_streets(PdfWordLayout(lines, [], vectors))
    assert found is not None
    assert [(entry.name, entry.partial) for entry in found] == [
        ("KISKERTI DŰLŐ", False),
        ("BOGÁNCS DŰLŐ", True),
        ("ABALIGETI ÚT", False),
    ]


def test_marked_pdf_never_ignores_a_collection_marker_without_its_day_number():
    response = SimpleNamespace(content=_marked_calendar_pdf(omitted=(1, 26)))
    with pytest.raises(ValueError, match="Collection marker has no printed day"):
        _marked_parser(allow_unmarked_missing_days=True)(response)


def test_marked_pdf_rejects_invalid_printed_day():
    response = SimpleNamespace(content=_marked_calendar_pdf(bad_day=(1, 15)))
    with pytest.raises(ValueError, match="Incomplete printed grid"):
        _marked_parser()(response)


def test_marked_pdf_requires_a_published_year():
    with pytest.raises(ValueError, match="Printed calendar year not found"):
        _marked_parser()(
            SimpleNamespace(content=_marked_calendar_pdf(year_label=False))
        )


def test_marked_pdf_skips_small_last_week_numerals_when_the_cell_is_unmarked():
    response = SimpleNamespace(
        content=_marked_calendar_pdf(tiny_last_week=True, marked_day=(1, 13))
    )
    rows = _marked_parser(allow_unmarked_missing_days=True, day_font_size=(9, 14))(
        response
    )
    assert [(r["date"], r["type"]) for r in rows] == [
        (D(2026, 1, 13), "general"),
        (D(2026, 1, 13), "organic"),
    ]


def test_marked_pdf_still_reports_a_marker_in_a_week_without_readable_numerals():
    response = SimpleNamespace(content=_marked_calendar_pdf(tiny_last_week=True))
    with pytest.raises(ValueError, match="Collection marker has no printed day"):
        _marked_parser(allow_unmarked_missing_days=True, day_font_size=(9, 14))(
            response
        )


def _sunday_first_calendar_pdf(year=2026, marked=(1, 5)):
    """A complete calendar whose weekday columns start on Sunday."""
    import calendar
    from io import BytesIO

    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    for month, name in enumerate(_MARKED_MONTHS, 1):
        page = writer.add_blank_page(width=220, height=800)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        commands = []

        def text(value, x, y, color="0 0 0", output_commands=commands):
            output_commands.append(f"BT /F1 9 Tf {color} rg {x} {y} Td ({value}) Tj ET")

        text(f"YEAR {year}", 20, 760)
        text(name, 20, 700)
        for column, label in enumerate(("Su", "Mo", "Tu", "We", "Th", "Fr", "Sa")):
            text(label, 20 + 20 * column, 680)
        for week, days in enumerate(
            calendar.Calendar(6).monthdayscalendar(year, month)
        ):
            for column, day in enumerate(days):
                if not day:
                    continue
                x, y = 20 + 20 * column, 660 - 20 * week
                marked_here = (month, day) == marked
                if marked_here:
                    commands.append(f"q 0 0 0 rg {x - 2} {y - 4} 16 14 re f Q")
                    commands.append(f"q 1 0 0 RG 2 w {x - 2} {y - 4} 16 14 re S Q")
                text(day, x, y, "1 1 1" if marked_here else "0 0 0")
        stream = DecodedStreamObject()
        stream.set_data("\n".join(commands).encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_marked_pdf_reads_a_sunday_first_grid_when_the_offset_is_set():
    from waste_collection_schedule.service.MarkedPdfCalendar import (
        MarkedPdfCalendarParser,
    )

    parser = MarkedPdfCalendarParser(
        months=_MARKED_MONTHS,
        weekdays=("Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"),
        year_pattern=r"YEAR (20\d{2})",
        alignment="left",
        weekday_offset=1,
        colors={
            "general": ((0, 0, 0),),
            "organic": ((1, 0, 0),),
        },
    )
    response = SimpleNamespace(content=_sunday_first_calendar_pdf())
    rows = parser(response)
    assert [(r["date"], r["type"]) for r in rows] == [
        (D(2026, 1, 5), "general"),
        (D(2026, 1, 5), "organic"),
    ]


def _separation_pdf(alternate, c0, c1, exponent, commands):
    from io import BytesIO

    from pypdf import PdfWriter
    from pypdf.generic import (
        ArrayObject,
        DecodedStreamObject,
        DictionaryObject,
        FloatObject,
        NameObject,
        NumberObject,
    )

    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    function = DictionaryObject(
        {
            NameObject("/FunctionType"): NumberObject(2),
            NameObject("/Domain"): ArrayObject([NumberObject(0), NumberObject(1)]),
            NameObject("/C0"): ArrayObject([FloatObject(v) for v in c0]),
            NameObject("/C1"): ArrayObject([FloatObject(v) for v in c1]),
            NameObject("/N"): FloatObject(exponent),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/ColorSpace"): DictionaryObject(
                {
                    NameObject("/CS0"): ArrayObject(
                        [
                            NameObject("/Separation"),
                            NameObject("/Spot"),
                            NameObject(alternate),
                            function,
                        ]
                    )
                }
            )
        }
    )
    stream = DecodedStreamObject()
    stream.set_data(commands.encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def _content_operators(data):
    from io import BytesIO

    from pypdf import PdfReader

    page = PdfReader(BytesIO(data)).pages[0]
    return [
        (list(operands), operator)
        for operands, operator in page.get_contents().operations
    ]


def test_separation_colors_leave_a_non_cmyk_alternate_untouched():
    from waste_collection_schedule.service.SeparationColors import (
        resolve_separation_colors,
    )

    data = _separation_pdf("/DeviceRGB", [0.0] * 3, [1.0, 0.0, 0.0], 1, "/CS0 cs 1 scn")
    assert resolve_separation_colors(data) == data


def test_separation_colors_apply_the_tint_function_c0_and_exponent():
    from waste_collection_schedule.service.SeparationColors import (
        resolve_separation_colors,
    )

    data = _separation_pdf(
        "/DeviceCMYK", [0.1, 0.2, 0.3, 0.4], [0.5, 0.6, 0.7, 0.8], 2, "/CS0 cs 0.5 scn"
    )
    operators = _content_operators(resolve_separation_colors(data))
    cmyk = [operands for operands, operator in operators if operator == b"k"]
    assert len(cmyk) == 1
    assert [float(v) for v in cmyk[0]] == pytest.approx([0.2, 0.3, 0.4, 0.5])


def test_separation_colors_rewrite_every_tint_of_the_same_colour_space():
    from waste_collection_schedule.service.SeparationColors import (
        resolve_separation_colors,
    )

    data = _separation_pdf(
        "/DeviceCMYK", [0.0] * 4, [1.0, 0.5, 0.0, 0.25], 1, "/CS0 cs 1 scn 0.5 scn"
    )
    operators = _content_operators(resolve_separation_colors(data))
    assert not [operator for _, operator in operators if operator == b"scn"]
    cmyk = [
        [float(v) for v in operands]
        for operands, operator in operators
        if operator == b"k"
    ]
    assert cmyk == [
        pytest.approx([1.0, 0.5, 0.0, 0.25]),
        pytest.approx([0.5, 0.25, 0.0, 0.125]),
    ]


def test_separation_colors_stop_rewriting_tints_after_a_gray_or_rgb_fill():
    from waste_collection_schedule.service.SeparationColors import (
        resolve_separation_colors,
    )

    data = _separation_pdf(
        "/DeviceCMYK",
        [0.0] * 4,
        [1.0, 0.0, 0.0, 0.0],
        1,
        "/CS0 cs 1 scn 0 g 0.5 sc 0 0 1 rg 0.25 scn /CS0 CS 1 SCN 0 G 0.5 SC",
    )

    def operands_of(operands):
        try:
            return [float(v) for v in operands]
        except (TypeError, ValueError):
            return [str(v) for v in operands]

    pairs = [
        (operands_of(operands), operator)
        for operands, operator in _content_operators(resolve_separation_colors(data))
    ]
    assert pairs == [
        (["/CS0"], b"cs"),
        ([1.0, 0.0, 0.0, 0.0], b"k"),
        ([0.0], b"g"),
        ([0.5], b"sc"),
        ([0.0, 0.0, 1.0], b"rg"),
        ([0.25], b"scn"),
        (["/CS0"], b"CS"),
        ([1.0, 0.0, 0.0, 0.0], b"K"),
        ([0.0], b"G"),
        ([0.5], b"SC"),
    ]


def _recorded_pdf_response(module, case):
    import cassette
    from fixtures_support import fixture_path

    data = json.loads(Path(fixture_path(module, case)).read_text())
    item = next(item for item in data["interactions"] if ".pdf" in item["url"])
    return cassette.CassetteResponse(item)


def test_outlined_month_rows_keep_printed_holiday_dates_and_combined_bins():
    from waste_collection_schedule.service.NewryMourneDownCalendar import CalendarParser

    response = _recorded_pdf_response(
        "newrymournedown_org", "9 Derrymore Road, Bessbrook"
    )
    with freeze_time("2026-10-30"):
        rows = set(CalendarParser()(response))
    assert len(rows) == 84
    assert (D(2026, 4, 2), "Black bin") in rows
    assert (D(2026, 4, 2), "Brown bin") in rows
    assert (D(2026, 4, 9), "Blue bin") in rows
    assert {day.month for day, _ in rows if day.year == 2026} == set(range(4, 13))
    assert {day.month for day, _ in rows if day.year == 2027} == set(range(1, 5))
    with freeze_time("2027-05-01"), pytest.raises(ValueError, match="expired"):
        CalendarParser()(response)


def _recorded_wednesday_calendar():
    import cassette
    from fixtures_support import FIXTURE_DIR

    path = Path(FIXTURE_DIR) / "newrymournedown_org" / "_wednesday.json"
    return cassette.CassetteResponse(json.loads(path.read_text())["interactions"][0])


def test_outlined_calendar_keeps_the_printed_friday_exception():
    from waste_collection_schedule.service.NewryMourneDownCalendar import CalendarParser

    with freeze_time("2026-10-30"):
        rows = set(CalendarParser()(_recorded_wednesday_calendar()))
    assert (D(2026, 10, 30), "Black bin") in rows
    assert (D(2026, 10, 30), "Brown bin") in rows
    assert any(day == D(2026, 10, 28) for day, _ in rows)


def test_outlined_calendar_rejects_a_month_grid_disagreeing_with_its_route_weekday():
    from waste_collection_schedule.service.NewryMourneDownCalendar import CalendarParser

    response = _recorded_wednesday_calendar()
    response.url = response.url.replace("WED-Z1", "MON-Z1")
    with freeze_time("2026-10-30"), pytest.raises(ValueError, match="route weekday"):
        CalendarParser()(response)


@pytest.mark.parametrize("scale,dx,dy", [(1, 0, 0), (0.6, -50, 70), (2.5, 300, -100)])
def test_outlined_digit_recognition_is_translation_and_scale_independent(scale, dx, dy):
    from io import BytesIO

    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTCurve
    from waste_collection_schedule.service.NewryMourneDownCalendar import _color, _walk
    from waste_collection_schedule.service.PdfVectorDigits import (
        TAHOMA_BOLD,
        VectorDigits,
    )

    response = _recorded_wednesday_calendar()
    # The first April cell prints 1. Its outlined numeral sits in the centre
    # of the first black/brown box, independent of the hidden text layer.
    candidates = [
        x
        for page in extract_pages(BytesIO(response.content))
        for x in _walk(page)
        if isinstance(x, LTCurve)
        and x.fill
        and _color(x.non_stroking_color, (1, 1, 1))
        and 8 < x.height < 13
        and 130 < x.x0 < 140
        and 438 < x.y0 < 440
    ]
    assert len(candidates) == 1
    original = candidates[0]
    shape = SimpleNamespace(
        x0=original.x0 * scale + dx,
        y0=original.y0 * scale + dy,
        width=original.width * scale,
        height=original.height * scale,
        x1=original.x1 * scale + dx,
        original_path=[
            (part[0], *((x * scale + dx, y * scale + dy) for x, y in part[1:]))
            for part in original.original_path
        ],
    )
    decoder = VectorDigits(TAHOMA_BOLD)
    assert decoder.read([shape]) == 1
    shape.original_path.append(("l", (shape.x0, shape.y0)))
    with pytest.raises(ValueError, match="Unknown"):
        decoder.read([shape])


def test_marked_pdf_preserves_ritl_combined_rounds_and_ignores_padding_days():
    from collections import Counter

    from waste_collection_schedule.source.ritl_ca import Source

    response = _recorded_pdf_response("ritl_ca", "Lac-Supérieur Secteur 1")
    rows = Source.parse([response])
    pairs = {(row["date"], row["type"]) for row in rows}
    assert Counter(row["type"] for row in rows) == {
        "general": 19,
        "organic": 39,
        "recycling": 26,
    }
    assert {
        (D(2026, 1, 26), "general"),
        (D(2026, 1, 26), "organic"),
        (D(2026, 5, 11), "organic"),
        (D(2026, 5, 11), "recycling"),
    } <= pairs
    assert all(day.year == 2026 for day, _ in pairs)


@pytest.mark.parametrize(
    "route,count", [("Innentour", 52), ("Aussentour", 26), ("Sigerswil", 26)]
)
def test_marked_pdf_respects_published_grosswangen_route_restrictions(route, count):
    from collections import Counter

    from waste_collection_schedule.source.grosswangen_ch import Source

    source = Source(route=route)
    response = _recorded_pdf_response("grosswangen_ch", "TEST")
    rows = list(source.preprocess(source.parse([response]), source))
    counts = Counter(row["type"] for row in rows)
    assert counts == {
        "general": count,
        "organic": 22,
        "paper": 16,
        "garden": 5,
        "metal": 2,
        "electronics": 2,
    }
    pairs = {(row["date"], row["type"]) for row in rows}
    assert (D(2026, 3, 5), "garden") in pairs
    assert (D(2026, 3, 5), "paper") in pairs
    assert (D(2026, 1, 8), "paper") in pairs
    assert (D(2026, 6, 11), "paper") in pairs
    assert (D(2026, 6, 4), "paper") not in pairs
    if route != "Innentour":
        assert all(
            row["date"].isocalendar().week % 2 == (0 if route == "Sigerswil" else 1)
            for row in rows
            if row["type"] == "general"
        )


@pytest.mark.parametrize(
    "municipality,sector,case,weekday,exceptions",
    [
        ("Mont-Blanc", "Secteur Est", "Mont-Blanc Secteur Est", 1, set()),
        ("Mont-Blanc", "Secteur Ouest", "Mont-Blanc Secteur Ouest", 3, {D(2026, 1, 2)}),
        (
            "Sainte-Agathe-des-Monts",
            "Secteur Centre-ville",
            "Sainte-Agathe-des-Monts Secteur Centre-ville",
            2,
            set(),
        ),
        (
            "Sainte-Agathe-des-Monts",
            "Secteur Nord",
            "Sainte-Agathe-des-Monts Secteur Nord",
            3,
            {D(2026, 1, 2)},
        ),
        (
            "Sainte-Agathe-des-Monts",
            "Secteur Sud / Fatima",
            "Sainte-Agathe-des-Monts Secteur Sud / Fatima",
            4,
            {D(2026, 12, 28)},
        ),
    ],
)
def test_ritl_shared_pdf_keeps_only_the_chosen_sector_and_printed_exceptions(
    municipality, sector, case, weekday, exceptions
):
    from waste_collection_schedule.source.ritl_ca import Source

    response = _recorded_pdf_response("ritl_ca", case)
    source = Source(municipality=municipality, sector=sector)
    with freeze_time("2026-01-01"):
        rows = list(source.preprocess(source.parse([response]), source))
    days = {row["date"] for row in rows}
    assert rows
    assert {day for day in days if day.weekday() != weekday} == exceptions
    assert D(2026, 1, 1) not in days
    if sector == "Secteur Sud / Fatima":
        assert D(2026, 12, 25) not in days
        assert any(
            row["date"] == D(2026, 12, 28) and row["type"] == "recycling"
            for row in rows
        )


def test_marked_pdf_ignores_a_colour_fully_hidden_by_a_later_solid_marker():
    rows = _marked_parser()(
        SimpleNamespace(content=_marked_calendar_pdf(hidden_blue=True))
    )
    assert {row["type"] for row in rows} == {"general", "organic"}


def test_marked_pdf_records_crossed_out_cells_and_the_next_actual_marked_date():
    response = SimpleNamespace(
        content=_marked_calendar_pdf(cancelled=(1, 1), marked_day=(1, 2))
    )
    rows = _marked_parser(
        allow_unmarked_missing_days=True, cancelled_colors=((1, 0.11, 0.49),)
    )(response)
    assert len(rows) == 2
    assert all(row["date"] == D(2026, 1, 2) for row in rows)
    assert rows[0]["cancelled_dates"] == (D(2026, 1, 1),)
    assert rows[0]["next_marked_after_cancelled"] == {D(2026, 1, 1): D(2026, 1, 2)}


@pytest.mark.parametrize("group", [1, 2])
@pytest.mark.parametrize("holiday", [D(2026, 12, 25), D(2027, 1, 1), D(2027, 3, 26)])
def test_victoria_park_uses_printed_holiday_replacements(group, holiday):
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule.source.victoriapark_wa_gov_au import Source

    case = "Group 1 Monday" if group == 1 else "Group 2 Friday"
    with (
        cassette.replaying(fixture_path("victoriapark_wa_gov_au", case)),
        freeze_time(holiday),
    ):
        entries = Source(group=group, day="Friday").fetch()
    assert not any(e.date == holiday for e in entries)
    assert sum(e.date == holiday + datetime.timedelta(days=1) for e in entries) == 2
    assert all(e.date <= D(2027, 6, 30) for e in entries)


def test_victoria_park_does_not_project_beyond_published_guide():
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule.source.victoriapark_wa_gov_au import Source

    case = "Group 1 Monday"
    with (
        cassette.replaying(fixture_path("victoriapark_wa_gov_au", case)),
        freeze_time("2027-07-01"),
        pytest.raises(ValueError, match="does not cover today"),
    ):
        Source(**Source.TEST_CASES[case]).fetch()


@pytest.mark.parametrize("group", [1, 2])
@pytest.mark.parametrize("scale", [0.8, 1.2])
def test_victoria_park_raster_grid_tracks_image_scale(group, scale):
    from io import BytesIO

    import cassette
    from fixtures_support import fixture_path
    from PIL import Image
    from waste_collection_schedule.source.victoriapark_wa_gov_au import Source

    case = "Group 1 Monday" if group == 1 else "Group 2 Friday"
    source = Source(**Source.TEST_CASES[case])
    with cassette.replaying(fixture_path("victoriapark_wa_gov_au", case)):
        response = source.retrieve(source)
    expected = source.parse(response, source)
    img = Image.open(BytesIO(response.content)).convert("RGB")
    scaled = img.resize((int(img.width * scale), int(img.height * scale)))
    payload = BytesIO()
    scaled.save(payload, format="PNG")
    actual = source.parse(
        SimpleNamespace(content=payload.getvalue(), url=response.url), source
    )
    assert actual == expected


@pytest.mark.parametrize("year,day", [(2026, 12), (2027, 11)])
def test_marked_pdf_week_bands_span_printed_day_cells(year, day):
    response = SimpleNamespace(
        content=_marked_calendar_pdf(year=year, marked_day=(1, day), row_band=True)
    )
    rows = _marked_parser(row_bands=True)(response)
    expected = {D(year, 1, day) + datetime.timedelta(days=i) for i in range(7)}
    assert {r["date"] for r in rows if r["type"] == "general"} == expected
    assert {r["date"] for r in rows if r["type"] == "organic"} == expected


@pytest.mark.parametrize("year", [2026, 2027])
def test_marked_pdf_year_suffixed_headings_are_opt_in(year):
    response = SimpleNamespace(
        content=_marked_calendar_pdf(year=year, heading_year=True)
    )
    with pytest.raises(ValueError, match="complete annual"):
        _marked_parser()(response)
    rows = _marked_parser(heading_year=True)(response)
    assert {r["date"] for r in rows} == {D(year, 1, 26)}


def test_marked_pdf_font_filter_excludes_editing_text_but_requires_real_day_numbers():
    response = SimpleNamespace(content=_marked_calendar_pdf(stray_number=True))
    with pytest.raises(ValueError, match="differs from grid"):
        _marked_parser()(response)
    assert len(_marked_parser(day_font_size=(8.9, 9.1))(response)) == 2
    with pytest.raises(ValueError, match="Incomplete printed grid"):
        _marked_parser(day_font_size=(8.9, 9.1))(
            SimpleNamespace(
                content=_marked_calendar_pdf(omitted=(1, 1), stray_number=True)
            )
        )


def test_strathfield_published_calendar_is_complete_and_stops_at_year_end():
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule.source.strathfield_nsw_gov_au import Source

    case = "Monday collection"
    source = Source(**Source.TEST_CASES[case])
    with cassette.replaying(fixture_path("strathfield_nsw_gov_au", case)):
        response = source.retrieve(source)
        days = source.parse(response, source)
    with cassette.replaying(fixture_path("strathfield_nsw_gov_au", case)):
        entries = source.fetch()
    assert len(days) == 365
    assert len({r["date"] for r in days}) == 365
    assert (D(2026, 1, 5), "green") in {(r["date"], r["type"]) for r in days}
    assert all(D(2026, 10, 26) <= e.date <= D(2026, 12, 31) for e in entries)


def test_paczkow_joins_day_lists_wrapped_onto_their_own_lines():
    """pypdf before 6.20 extracts a wrapped month cell as separate lines."""
    import datetime

    from waste_collection_schedule.source.paczkow_pl import _tables

    header = (
        "Ulice: Kopernika\n"
        "RODZAJ ODEBRANEGO ODPADU PAŹDZIERNIK 2026 LISTOPAD 2026 GRUDZIEŃ 2026 \n"
    )
    footer = "\nnie mają prawa wchodzenia na teren posesji)"
    joined = "Odpady BIO 09, 23, 30 06, 20 04, 18\n"
    wrapped = "Odpady BIO 09, 23, \n30 \n06, 20 \n04, \n18 \n"

    expected = [
        (datetime.date(2026, month, day), "Odpady BIO")
        for month, days in ((10, (9, 23, 30)), (11, (6, 20)), (12, (4, 18)))
        for day in days
    ]
    for body in (joined, wrapped):
        (table,) = _tables(header + body + footer)
        assert table["areas"] == ["Kopernika"]
        assert table["rows"] == expected

    # A row genuinely missing a month still fails loudly.
    with pytest.raises(ValueError):
        _tables(header + "Odpady BIO 09, 23, 30 06, 20\n" + footer)


def test_eko_region_outlined_table_keeps_ash_and_seasonal_collection_changes():
    from collections import Counter

    from waste_collection_schedule.service.EkoRegionCalendar import CalendarParser

    response = _recorded_pdf_response("eko_region_pl", "Bednarze")
    with freeze_time("2026-10-30"):
        rows = set(CalendarParser()(response))
    assert len(rows) == 61
    assert Counter(label for _, label in rows) == {
        "Metale i tworzywa sztuczne": 12,
        "Papier": 4,
        "Szkło": 4,
        "Bio": 15,
        "Popiół": 6,
        "Zmieszane odpady komunalne": 20,
    }
    assert (D(2026, 1, 10), "Popiół") in rows
    assert (D(2026, 1, 10), "Bio") not in rows
    assert (D(2026, 4, 3), "Popiół") in rows
    assert (D(2026, 4, 17), "Bio") in rows
    assert (D(2026, 11, 2), "Zmieszane odpady komunalne") in rows
    assert (D(2026, 11, 9), "Zmieszane odpady komunalne") not in rows


def test_sidebar_line_ending_in_a_dash_is_not_part_of_a_district() -> None:
    # Szeged 6728: "(Baktó–" / "Béketelep –" / "Kombinált köz)" beside the rows.
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule.service.HuCalendarGrid import read_document

    path = Path(fixture_path("szegedihulladek_hu", "Szeged 6728 Baktó"))
    recorded = json.loads(path.read_text())["interactions"]
    item = next(item for item in recorded if "/media/" in item["url"])
    response = cassette.CassetteResponse(item)
    layout = parsers.PdfWordLayoutParser(include_strokes=True)(response)[0]
    document = read_document(layout, "")
    assert document.unsupported is None
    green = {g for _when, kind, g in document.rows if kind == "Zöldhulladék"}
    assert green == {
        "Baktó",
        "Baktói kiskertek, Béketelep",
        "Kombinált köz",
        "Gyula telep, Bajai út",
    }


def test_eko_region_unknown_outlined_glyphs_fail_instead_of_dropping_days(monkeypatch):
    from waste_collection_schedule.service import EkoRegionCalendar

    response = _recorded_pdf_response("eko_region_pl", "Bednarze")
    monkeypatch.delitem(EkoRegionCalendar._GLYPHS, "2")
    with freeze_time("2026-10-30"), pytest.raises(ValueError, match="Unknown outlined"):
        EkoRegionCalendar.CalendarParser()(response)


def test_eko_region_rejects_last_years_calendar():
    from waste_collection_schedule.service.EkoRegionCalendar import CalendarParser

    response = _recorded_pdf_response("eko_region_pl", "Bednarze")
    with freeze_time("2027-01-01"), pytest.raises(ValueError, match="current-year"):
        CalendarParser()(response)


def test_nkom_source_selects_the_configured_locality_and_maps_columns():
    from waste_collection_schedule.preprocessors import PdfMonthGridRow
    from waste_collection_schedule.source.nkom_lt import Source

    rows = [
        PdfMonthGridRow(
            2026,
            0,
            400,
            3,
            "Nemėžis, Kuprioniškės",
            [(0, D(2026, 10, 7))],
        ),
        PdfMonthGridRow(
            2026,
            0,
            350,
            6,
            "Nemėžis, Kuprioniškės",
            [
                (0, D(2026, 10, 9)),
                (3, D(2026, 10, 1)),
            ],
        ),
        PdfMonthGridRow(
            2026,
            0,
            325,
            6,
            "Nemėžis, another route",
            [
                (0, D(2026, 10, 9)),
                (3, D(2026, 10, 1)),
            ],
        ),
        PdfMonthGridRow(
            2026,
            0,
            300,
            6,
            "Other village",
            [(0, D(2026, 10, 10))],
        ),
    ]

    events = Source.preprocess(rows, Source(location="Nemėžis"))

    assert events == [
        {"date": D(2026, 10, 7), "type": "mixed"},
        {"date": D(2026, 10, 9), "type": "packaging"},
        {"date": D(2026, 10, 1), "type": "glass"},
    ]


def test_nkom_source_reports_a_location_not_present_in_the_schedule():
    from waste_collection_schedule.exceptions import SourceArgumentNotFound
    from waste_collection_schedule.preprocessors import PdfMonthGridRow
    from waste_collection_schedule.source.nkom_lt import Source

    with pytest.raises(SourceArgumentNotFound, match="Missing"):
        Source.preprocess(
            [PdfMonthGridRow(2026, 0, 400, 3, "Nemėžis", [(0, D(2026, 10, 7))])],
            Source(location="Missing"),
        )


def test_nkom_schedule_lookup_selects_the_latest_pdf_for_each_waste_group():
    from waste_collection_schedule.source.nkom_lt import _schedule_links

    page = SimpleNamespace(
        text="""
        <a href="/grafikai/Grafikas-misriu-2025-(10-12).pdf">old mixed</a>
        <a href="/grafikai/Grafikas-misriu-2026-(10-12).pdf">new mixed</a>
        <a href="/grafikai/Grafikas-pakuociu-2026-(10-12).pdf">packaging</a>
        """,
        url="https://www.nkom.lt/kita.html",
    )

    assert _schedule_links(page) == [
        "https://www.nkom.lt/grafikai/Grafikas-misriu-2026-(10-12).pdf",
        "https://www.nkom.lt/grafikai/Grafikas-pakuociu-2026-(10-12).pdf",
    ]


def test_nkom_schedule_lookup_reports_missing_pdf_links_as_shape_error():
    from waste_collection_schedule.source.nkom_lt import _schedule_links

    page = SimpleNamespace(text="<html></html>", url="https://www.nkom.lt/kita.html")

    with pytest.raises(ResponseShapeError, match="schedule PDF"):
        _schedule_links(page)


def _district_symbols_calendar(monkeypatch, symbols, legend=()):
    """A January 2026 day column whose symbols print a district number inside.

    ``symbols`` maps a day to the texts inside its symbols, left to right
    (``None``: an unlabelled symbol); ``legend`` lists captions printed inside
    sample symbols far from any dated row.
    """
    from waste_collection_schedule.parsers import (
        PdfTextFragment,
        PdfVector,
        PdfWordLayout,
    )
    from waste_collection_schedule.service import PdfMarkerCalendar
    from waste_collection_schedule.service.PdfMarkerCalendar import (
        Marker,
        MarkerCalendarParser,
    )

    bin_colour = (0.1, 0.5, 0.2)
    words = [PdfTextFragment(0, str(day), 60, 900 - 25 * day) for day in range(1, 32)]
    vectors = []

    def symbol(x, y, text):
        vectors.append(PdfVector(0, x, y - 5, x + 12, y + 7, None, bin_colour))
        if text is not None:
            words.append(PdfTextFragment(0, text, x + 4, y))

    for day, texts in symbols.items():
        for column, text in enumerate(texts):
            symbol(100 + 20 * column, 900 - 25 * day, text)
    for row, text in enumerate(legend):
        # A number beside the sample (a footnote) is a day number outside any
        # month column: the sample is placed on it, yet carries no dated day.
        words.append(PdfTextFragment(0, "9", 270, 50 - 30 * row))
        symbol(300, 50 - 30 * row, text)
    layout = PdfWordLayout(lines=[], words=words, vectors=vectors)

    class _Layout:
        def __init__(self, **_):
            pass

        def __call__(self, *_):
            return [layout]

    monkeypatch.setattr(PdfMarkerCalendar, "PdfWordLayoutParser", _Layout)
    response = SimpleNamespace(url="https://example.org/calendar_2026.pdf")
    parser = MarkerCalendarParser(
        [Marker("Bin", bin_colour)],
        read_headings=False,
        row_reach=80,
        min_markers=1,
        symbol_text="bezirk",
    )

    def read(**params):
        return parser(response, SimpleNamespace(params=params))

    return read


@pytest.mark.parametrize(
    ("bezirk", "days"),
    [(1, (5, 19)), ("7", (5, 12)), (" 7 ", (5, 12))],
)
def test_marker_calendar_symbol_text_keeps_only_the_symbols_of_the_value(
    monkeypatch, bezirk, days
):
    read = _district_symbols_calendar(
        monkeypatch, {5: ["1", "7"], 12: ["7"], 19: ["1"]}
    )
    assert read(bezirk=bezirk) == [(D(2026, 1, day), "Bin") for day in days]


def test_dunanett_nagyvenyim_follows_the_2027_article_to_its_pdf() -> None:
    import cassette
    from waste_collection_schedule.source.dunanett_hu import Source

    path = Path(__file__).parent / "fixtures/dunanett_hu/nagyvenyim.json"
    with freeze_time("2026-12-31"), cassette.replaying(str(path)):
        entries = Source(municipality="Nagyvenyim").fetch()
    days: dict[str, list[datetime.date]] = {}
    for entry in entries:
        if entry.date.year == 2027:
            days.setdefault(entry.type, []).append(entry.date)
    assert {day.weekday() for day in days["General Waste"]} == {0}
    assert len(days["General Waste"]) == 52
    # As printed: "7,21 - - 28 26 23 21 18 15 27 24 -".
    printed = "1-7 1-21 4-28 5-26 6-23 7-21 8-18 9-15 10-27 11-24".split()
    assert [f"{d.month}-{d.day}" for d in sorted(days["Garden Waste"])] == printed


def test_marker_calendar_symbol_text_is_not_read_as_a_day_number(monkeypatch):
    # "12" inside the symbols would be a day number (and a district's own
    # number) if it were taken as an anchor beside day 5's symbols.
    read = _district_symbols_calendar(monkeypatch, {5: ["12", "7"], 19: ["12"]})
    assert read(bezirk=12) == [(D(2026, 1, 5), "Bin"), (D(2026, 1, 19), "Bin")]
    assert read(bezirk=7) == [(D(2026, 1, 5), "Bin")]


def test_marker_calendar_symbol_text_is_required_when_symbols_carry_text(monkeypatch):
    from waste_collection_schedule.exceptions import (
        SourceArgumentRequiredWithSuggestions,
    )

    read = _district_symbols_calendar(monkeypatch, {5: ["1", "7"], 12: ["7"]})
    with pytest.raises(SourceArgumentRequiredWithSuggestions) as error:
        read()
    assert error.value.suggestions == ["1", "7"]


def test_marker_calendar_symbol_text_must_be_one_of_the_texts(monkeypatch):
    read = _district_symbols_calendar(monkeypatch, {5: ["1", "7"], 12: ["7"]})
    with pytest.raises(SourceArgumentNotFoundWithSuggestions) as error:
        read(bezirk=9)
    assert error.value.suggestions == ["1", "7"]


def test_marker_calendar_symbol_text_rejects_a_value_when_symbols_carry_none(
    monkeypatch,
):
    from waste_collection_schedule.exceptions import SourceArgumentNotFound

    read = _district_symbols_calendar(monkeypatch, {5: [None], 12: [None]})
    assert read() == [(D(2026, 1, 5), "Bin"), (D(2026, 1, 12), "Bin")]
    with pytest.raises(SourceArgumentNotFound):
        read(bezirk=1)


def test_marker_calendar_symbol_text_ignores_a_legend_caption(monkeypatch):
    # Only a legend sample (placed on a stray number, undated) carries text:
    # the dated symbols are plain, so no value is wanted (and one is refused),
    # not a suggestion made from the caption.
    from waste_collection_schedule.exceptions import SourceArgumentNotFound

    read = _district_symbols_calendar(
        monkeypatch, {5: [None], 12: [None]}, legend=["Restmuell"]
    )
    assert read() == [(D(2026, 1, 5), "Bin"), (D(2026, 1, 12), "Bin")]
    with pytest.raises(SourceArgumentNotFound):
        read(bezirk="Restmuell")


def test_marker_calendar_symbol_text_keeps_an_unlabelled_symbol_for_every_value(
    monkeypatch,
):
    read = _district_symbols_calendar(
        monkeypatch, {5: [None], 12: ["7"], 19: ["1"]}, legend=["Restmuell"]
    )
    assert read(bezirk=1) == [(D(2026, 1, 5), "Bin"), (D(2026, 1, 19), "Bin")]
    assert read(bezirk=7) == [(D(2026, 1, 5), "Bin"), (D(2026, 1, 12), "Bin")]


def test_marker_calendar_symbol_text_cannot_be_used_with_cell_placement():
    from waste_collection_schedule.service.PdfMarkerCalendar import (
        MarkerCalendarParser,
    )

    with pytest.raises(ValueError, match="symbol_text"):
        MarkerCalendarParser([], placement="cell", symbol_text="bezirk")
    MarkerCalendarParser([], placement="below", symbol_text="bezirk")


def test_deponia_reads_the_later_street_entry_before_the_old_one() -> None:
    from waste_collection_schedule.source.deponia_hu import (
        _Form,
        _later_entry,
        _pdf_urls,
    )

    state = _Form(
        {},
        {},
        "1",
        "b",
        streets=(
            ("1", "Ady utca"),
            ("2", "Ady utca 2027-től"),
            ("3", "Bem utca"),
            ("4", "Bem József utca 2027-től"),
        ),
    )
    assert _later_entry(state, "Ady utca") == "2"
    assert _later_entry(state, "Ady utca 2027-től") == ""
    assert _later_entry(state, "Bem utca") == ""
    chosen = state._replace(links=("old2026.pdf",))
    with freeze_time("2026-12-31"):
        assert _pdf_urls(
            SimpleNamespace(params={}),
            (None, state, chosen, ["new2027.pdf"], None),
        ) == ["old2026.pdf", "new2027.pdf"]


def _layout_items(pages):
    """Every item of a pdfminer layout with what the parsers read from it."""

    def walk(item):
        yield (
            type(item).__name__,
            getattr(item, "bbox", None),
            item.get_text() if hasattr(item, "get_text") else None,
            getattr(item, "pts", None),
            getattr(item, "fill", None),
            getattr(item, "stroke", None),
            getattr(item, "linewidth", None),
            str(getattr(item, "stroking_color", None)),
            str(getattr(item, "non_stroking_color", None)),
        )
        if hasattr(item, "__iter__"):
            for child in item:
                yield from walk(child)

    return [entry for page in pages for entry in walk(page)]


@pytest.mark.parametrize(
    "streams,curves",
    [
        ([b"1 0 0 rg 10 20 30 40 re f\n0 0 m 5. .5 l -1 +2 l S\n"], 2),
        # A token, an operand list and an operator split between two streams.
        ([b"0 0 m 10 1", b"0 l S 10 20 30", b" 40 re f 1 1 m 9 9 l ", b"S"], 3),
        # Comments, names, arrays and text between path operators.
        (
            [
                b"q % 1 2 m\n[3 2] 0 d /F1 12 Tf BT 50 50 Td (a \\) 1 2 m) Tj "
                b"[(b) -20 <63>] TJ ET 0 0 m 7 7 l S Q 1 2 3 4 re f*\n"
            ],
            2,
        ),
        # An inline image whose data looks like operators.
        (
            [
                b"q 9 0 0 9 0 0 cm BI /W 8 /H 1 /BPC 8 /CS /G ID 1 2 m 3 4 EI Q "
                b"0 0 m 3 3 l S\n"
            ],
            1,
        ),
        # Malformed numbers, a missing operand, extra operands, an unknown name.
        ([b"1.2.3 4 m 1 l 9 0 0 m 5 5 l S foo 1 2 bar 2 2 4 4 re f "], None),
        # Longer than one read of the content stream.
        ([b"0 0 m 12.5 7.25 l S 1 1 2 2 re f\n" * 6000], 12000),
    ],
    ids=["plain", "split", "mixed", "inline-image", "malformed", "long"],
)
def test_fast_page_layout_equals_pdfminers(streams, curves):
    from io import BytesIO

    from pdfminer.high_level import extract_pages as pdfminer_pages
    from pdfminer.layout import LTCurve
    from pypdf import PdfWriter
    from pypdf.generic import (
        ArrayObject,
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
    )
    from waste_collection_schedule.service.PdfPages import extract_pages

    writer = PdfWriter()
    page = writer.add_blank_page(200, 200)
    contents = ArrayObject()
    for data in streams:
        stream = DecodedStreamObject()
        stream.set_data(data)
        contents.append(writer._add_object(stream))
    page[NameObject("/Contents")] = contents
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    output = BytesIO()
    writer.write(output)

    pages = list(extract_pages(BytesIO(output.getvalue())))

    assert _layout_items(pages) == _layout_items(
        pdfminer_pages(BytesIO(output.getvalue()))
    )
    if curves is not None:
        found = [item for page in pages for item in page if isinstance(item, LTCurve)]
        assert len(found) == curves


@pytest.mark.parametrize(
    "content,stripped",
    [
        (b"0 0 m 5 5 l S BT (a) Tj ET\n1 2 3 4 re f* q\n", b"BT (a) Tj ET\nq\n"),
        # Operators inside strings are text; other operators keep their operands.
        (
            b"q (1 2 m 3 4 l S ) Tj <66 6 f > Tj 1 0 0 1 5 5 cm 9 9 l W n Q ",
            b"q (1 2 m 3 4 l S ) Tj <66 6 f > Tj 1 0 0 1 5 5 cm Q ",
        ),
        (rb"q (a \) 1 2 m \\) Tj 1 2 m Q ", rb"q (a \) 1 2 m \\) Tj Q "),
        # Not read, so returned unchanged.
        (b"q ((nested) 1 2 m ) Tj 1 2 m Q ", None),
        (b"q % it's 1 2 m\n1 2 m Q ", None),
        (b"q BI /W 1 ID x 1 2 m EI 1 2 m Q ", None),
    ],
)
def test_artwork_is_removed_around_the_text_only(content, stripped):
    from waste_collection_schedule.service.PdfPages import _without_artwork

    assert _without_artwork(content) == (content if stripped is None else stripped)


def test_street_spelled_differently_in_the_lists_of_one_calendar_is_one() -> None:
    from waste_collection_schedule.service.HuCalendarGrid import _Entry, _spellings

    def lists(**names: list[str]) -> dict[str, list[_Entry]]:
        return {
            kind: [_Entry(name, frozenset({0}), False) for name in listed]
            for kind, listed in names.items()
        }

    ozd = lists(
        mixed=["Mekcsey István út", "Gál völgye út", "Muskátli utca", "Nap utca"],
        selective=["Mekcsey István út", "Muskátli út", "Nefelejcs utca"],
        green=["Mekcsey út", "Gálvölgye út", "Muskátli utca", "Nefelejts utca"],
    )
    assert _spellings(ozd, "Mekcsey út") == {
        "mixed": "Mekcsey István út",
        "selective": "Mekcsey István út",
    }
    assert _spellings(ozd, "gal volgye ut") == {"green": "Gálvölgye út"}
    assert _spellings(ozd, "Muskátli út") == {
        "mixed": "Muskátli utca",
        "green": "Muskátli utca",
    }
    assert _spellings(ozd, "Nefelejcs utca") == {"green": "Nefelejts utca"}
    assert _spellings(ozd, "Nincsilyen utca") == {}
    # One list prints both, or two names could be meant: they stay apart.
    two = lists(mixed=["Géza út", "Géza utca"], green=["Géza utca"])
    assert _spellings(two, "Géza út") == {}
    both = lists(mixed=["Petőfi út"], green=["Petőfi Sándor út", "Petőfi utca"])
    assert _spellings(both, "Petőfi út") == {}
    # Other places of the name.
    apart = lists(mixed=["Rózsadombi utca"], green=["Rózsadombi főút", "Rózsa tér"])
    assert _spellings(apart, "Rózsadombi utca") == {}
    stairs = lists(mixed=["Sziklástető 1"], green=["Sziklástető 2"])
    assert _spellings(stairs, "Sziklástető 1") == {}
    # A part's day is not the whole street's.
    part = lists(mixed=[], green=["Kandó Kálmán utca"])
    part["mixed"] = [_Entry("Kandó Kálmán út egy része", frozenset({0}), True)]
    assert _spellings(part, "Kandó Kálmán utca") == {}
    # Split by house numbers, the street is listed: no other name stands for it.
    split = lists(mixed=["Petőfi Sándor utca"], green=["Petőfi utca"])
    split["mixed"].append(
        _Entry("Petőfi utca 1-20", frozenset({1}), True, plain="Petőfi utca")
    )
    assert _spellings(split, "Petőfi utca") == {}


def test_text_pages_read_like_pypdfs():
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import (
        ArrayObject,
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
        NullObject,
    )
    from waste_collection_schedule.service.PdfPages import text_pages

    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    fonts = DictionaryObject({NameObject("/F1"): font})
    form = DecodedStreamObject()
    form[NameObject("/Type")] = NameObject("/XObject")
    form[NameObject("/Subtype")] = NameObject("/Form")
    form[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
    form.set_data(b"0 0 m 9 9 l S BT /F1 9 Tf 20 20 Td (in a form) Tj ET ")

    writer = PdfWriter()
    page = writer.add_blank_page(200, 200)
    contents = ArrayObject()
    for data in (b"1 1 m 2 2 l S BT /F1 12 Tf 50 90", b" Td (3 4 m) Tj ET /X1 Do "):
        stream = DecodedStreamObject()
        stream.set_data(data)
        contents.append(writer._add_object(stream))
    page[NameObject("/Contents")] = contents
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): fonts,
            NameObject("/XObject"): DictionaryObject(
                {NameObject("/X1"): writer._add_object(form)}
            ),
        }
    )
    writer.add_blank_page(200, 200)[NameObject("/Contents")] = NullObject()
    output = BytesIO()
    writer.write(output)

    def read(pages):
        found = []
        for page in pages:
            text = page.extract_text(
                visitor_text=lambda text, _cm, tm, *_: found.append((text, list(tm)))
            )
            found.append(text)
        return found

    expected = read(PdfReader(BytesIO(output.getvalue())).pages)
    assert any("3 4 m" in str(entry) for entry in expected)
    assert any("in a form" in str(entry) for entry in expected)
    assert read(text_pages(output.getvalue())) == expected


@pytest.mark.parametrize(
    ("rows", "offered"),
    [
        # Each name tells every type's district: one is a complete answer.
        (
            [
                ("Vegyes", "I."),
                ("Vegyes", "II."),
                ("Szelektív", "I."),
                ("Szelektív", "II."),
            ],
            ["I.", "II."],
        ),
        # The types have districts of their own: one of each, joined.
        (
            [("Szelektív", "SZ1"), ("Szelektív", "SZ2"), ("Vegyes", "V1")],
            ["SZ1; V1", "SZ2; V1"],
        ),
        # "Kelet" has no selective round.
        (
            [
                ("Szelektív", "Falu"),
                ("Vegyes", "Falu"),
                ("Vegyes", "Kelet"),
                ("Zöldhulladék", "Falu"),
                ("Zöldhulladék", "Város"),
            ],
            ["Falu", "Kelet; Város"],
        ),
        # Two spellings of one district are offered once.
        ([("Szelektív", "Panel A"), ("Vegyes", "Panel (A)")], ["Panel A"]),
    ],
)
def test_a_missing_hungarian_district_suggests_complete_answers(rows, offered):
    from waste_collection_schedule.exceptions import (
        SourceArgumentRequiredWithSuggestions,
    )
    from waste_collection_schedule.service import HuCalendarGrid as grid

    dated = [(datetime.date(2027, 1, 4), kind, name) for kind, name in rows]
    with pytest.raises(SourceArgumentRequiredWithSuggestions) as error:
        grid.choose_districts(dated, None)
    assert list(error.value.suggestions) == offered
    for answer in offered:
        assert grid.choose_districts(dated, answer)


def test_a_hungarian_district_under_two_names_is_chosen_as_one() -> None:
    from waste_collection_schedule.exceptions import (
        SourceArgumentRequiredWithSuggestions,
    )
    from waste_collection_schedule.service import HuCalendarGrid as grid

    # Sárhida's narrow streets: "szűk utcák" in the table, another form below it.
    rows = [
        (D(2027, 1, 4), grid.SELECTIVE, "Sárhida"),
        (D(2027, 1, 5), grid.SELECTIVE, "szűk utcák"),
        (D(2027, 1, 6), grid.MIXED, "Normál utcákban"),
        (D(2027, 1, 7), grid.MIXED, "Szűk utcákban"),
    ]
    right = ["Sárhida; Normál utcákban", "szűk utcák; Szűk utcákban"]
    with pytest.raises(SourceArgumentRequiredWithSuggestions) as missing:
        grid.choose_districts(rows, None)
    assert sorted(missing.value.suggestions) == right
    for answer in right:
        assert len(grid.choose_districts(rows, answer)) == 2
    for wrong in ("Sárhida; Szűk utcákban", "szűk utcák; Normál utcákban"):
        with pytest.raises(SourceArgumentRequiredWithSuggestions):
            grid.choose_districts(rows, wrong)


@pytest.mark.parametrize("prefix", ["Vasvár", ""])
def test_a_hungarian_row_naming_the_settlement_alone_is_everybodys(prefix):
    from waste_collection_schedule.parsers import PdfTextFragment, PdfWordLayout
    from waste_collection_schedule.service import HuCalendarGrid as grid

    def word(x: float, y: float, text: str) -> PdfTextFragment:
        return PdfTextFragment(page=0, text=text, x=x, y=y)

    months = (
        "Január Február Március Április Május Június Július Augusztus "
        "Szeptember Október November December"
    ).split()
    words = [word(70, 213, "Település"), word(135, 220, "Hulladék")]
    words.append(word(135, 207, "típusa"))
    words += [word(200 + 50 * i, 213, month) for i, month in enumerate(months)]
    # A table of bare lines: no cell or ruled line bounds a row.
    for y, names, kind in (
        (190, [(196, prefix), (182, "KELET")], "Szelektív"),
        (165, [(171, prefix), (157, "NYUGAT")], "Szelektív"),
        (139, [(139, "Vasvár")], "Zöldhulladék"),
    ):
        words += [word(70, at, name) for at, name in names if name]
        words.append(word(135, y, kind))
        words += [word(200 + 50 * i, y, "11") for i in range(12)]
    title = word(60, 300, "2027. évi hulladéknaptár – Vasvár")
    document = grid.read_document(
        PdfWordLayout(lines=[title, *words], words=words, vectors=[]), "Vasvár"
    )
    if prefix:
        assert document.unsupported is None
        green = [g for _when, kind, g in document.rows if kind == grid.GREEN]
        assert green == [""] * 12
    else:
        # "KELET" alone: the row may hold a part of a name, so it stays unclear.
        assert document.unsupported


def _zkn_fetch(failing: str, municipality: str = "Alibánfa") -> list[str]:
    """What the merged retriever fetches with one site (or file) not answering."""
    from waste_collection_schedule.source.zkn_hu import Source

    zkn = '<a href="/images/telepules26/alibanfa.pdf">ALIBÁNFA</a>'
    zalaispa = (
        "<table><tr><td><a href='x'>Alibánfa hulladékszállítási naptár 2027</a></td>"
        "<td><a href='/alibanfa_2027.pdf'>PDF</a></td></tr></table>"
    )

    def get(url: str, **_: object) -> SimpleNamespace:
        if failing and failing in url:
            raise ConnectionError(url)
        page = zkn if "hulladeknaptarak" in url else zalaispa
        body = b"%PDF" if url.endswith(".pdf") else page.encode()
        return SimpleNamespace(
            url=url, content=body, text=page, raise_for_status=lambda: None
        )

    source = SimpleNamespace(
        params={"municipality": municipality}, session=SimpleNamespace(get=get)
    )
    return [response.url for response in Source.retrieve(source)]


@freeze_time("2026-12-31")
def test_zkn_reads_both_sites_and_survives_either() -> None:
    old = "https://www.zkn.hu/images/telepules26/alibanfa.pdf"
    new = "https://www.zalaispa.hu/alibanfa_2027.pdf"
    assert _zkn_fetch("") == [old, new]
    for failing in ("zkn.hu/index.php", "telepules26"):
        assert _zkn_fetch(failing) == [new]
    for failing in ("zalaispa.hu/informaciok", "alibanfa_2027"):
        assert _zkn_fetch(failing) == [old]
    with pytest.raises(ConnectionError):
        _zkn_fetch(".")
    # A name missing from what could be read may be on the other list.
    with pytest.raises(ConnectionError):
        _zkn_fetch("zkn.hu/index.php", "Lenti")


@freeze_time("2027-01-02")
def test_zkn_does_not_fall_back_to_past_calendars_when_a_site_fails() -> None:
    assert _zkn_fetch("") == ["https://www.zalaispa.hu/alibanfa_2027.pdf"]
    # Only zkn.hu's calendar of 2026 is left: outdated, so the fetch fails.
    with pytest.raises(ConnectionError):
        _zkn_fetch("zalaispa.hu/informaciok")


def test_mohu_budapest_leaves_out_a_date_off_the_weekday_it_names(caplog) -> None:
    from waste_collection_schedule.service.MohuBpCalendar import _checked

    def dates(*days: str) -> list[datetime.date]:
        return [datetime.date.fromisoformat(f"2027-{day}") for day in days]

    printed = dates("01-04", "01-18", "02-02", "02-16", "03-01", "03-15", "03-29")
    assert _checked(printed, 0) == dates("01-04", "01-18", "03-01", "03-15", "03-29")
    assert "2027-02-02, 2027-02-16" in caplog.text
    # Without a weekday to check them against they are moved days.
    assert _checked(printed, None) == printed
    for wrong, weekday in (
        (printed, 1),
        (dates("01-04", "01-19", "02-03", "02-18"), 0),
    ):
        with pytest.raises(ValueError):
            _checked(wrong, weekday)


def test_szova_weekday_list_reads_a_line_per_street() -> None:
    from waste_collection_schedule.service import HuStreetTable as tables

    lines = [
        "Utcanév Fő Nap (kommunális)",
        "Acél utca Csütörtök",
        "Hadnagy utca 62-68 Szerda",
        "Király utca 66- tól és 87- től szerda",
        "Vermes dűlő csütörtök útviszonyok figyelembe vételével",
        "Heti 2 ürítésre szerződött ügyfeleknek:",
        "Kedd főnap esetén a plusznap: péntek",
    ]
    words = [
        parsers.PdfTextFragment(0, word, 10.0 * x, 500.0 - 12 * y)
        for y, line in enumerate(lines)
        for x, word in enumerate(line.split())
    ]
    title, listings = tables.read_weekday_list(parsers.PdfWordLayout([], words, []))
    assert title == "Szombathely"
    assert [(x.name, x.weekday, x.numbers) for x in listings] == [
        ("Acél utca", 3, None),
        ("Hadnagy utca", 2, "62-68"),
        ("Király utca", 2, "66-tól végig és 87-től végig"),
        ("Vermes dűlő", 3, None),
    ]


def test_szova_calendar_points_to_the_list_by_street() -> None:
    from waste_collection_schedule.service.HuCalendarGrid import _refers_to_plan

    assert _refers_to_plan(
        "Vegyes\nhulladékgyűjtés\nhétfő- kedd-szerda-csütörtök-péntek - napok "
        "utcánkénti besorolása https://szova.hu/"
    )


def test_mohu_budapest_lists_are_split_at_dashes_or_commas() -> None:
    from waste_collection_schedule.service.MohuBpCalendar import _streets_of

    assert _streets_of(
        "Ady utca - Bajcsy- Zsilinszky utca - Fő utca (1 - 9.) - Hold köz"
    ) == ["Ady utca", "Bajcsy-Zsilinszky utca", "Fő utca (1 - 9.)", "Hold köz"]
    assert _streets_of("Acél, utca, Alsó - Duna köz, Ág utca,") == [
        "Acél utca",
        "Alsó - Duna köz",
        "Ág utca",
    ]


def test_mohu_budapest_mixed_waste_day_of_a_street(caplog) -> None:
    from waste_collection_schedule.service.MohuBpCalendar import Calendar

    calendar = Calendar(
        mixed_streets=[
            ("Ág u.", 0),
            ("Fő utca", 1),
            ("Kossuth utca", 0),
            ("Kossuth utca", 1),
            ("Maros út (Ág utcáig)", 2),
            ("Maros út (Ág utcától)", 3),
        ]
    )
    assert calendar.mixed_weekday("Ág utca", None) == 0
    # The selective waste's list splits the street, that of the mixed waste does not.
    assert calendar.mixed_weekday("Fő utca (1-9. között)", None) == 1
    assert calendar.mixed_weekday("Maros út (Ág utcáig)", None) == 2
    assert not caplog.text
    for street in ("Kossuth utca", "Maros út", "Maros út (vége)", "Nincs utca", None):
        assert calendar.mixed_weekday(street, None) is None
    calendar.mixed_days = {0, 1, 2, 3}
    assert calendar.mixed_weekday("Kossuth utca", None) is None
    assert "Kossuth utca under Hétfő, Kedd" in caplog.text
    # Where the lists leave it open the weekday is chosen.
    assert calendar.mixed_weekday("Kossuth utca", None, "kedd") == 1
    with pytest.raises(SourceArgumentNotFoundWithSuggestions) as error:
        calendar.mixed_weekday("Kossuth utca", None, "Péntek")
    assert "Kedd" in error.value.suggestions


@pytest.mark.parametrize(
    ("selective", "mixed", "day"),
    [
        ("Klisovácz utca", "Klisovác u.", 1),
        ("Toboz út", "Toboz u.", 1),
        ("Csokonai Mihály utca", "Csokonai M. u.", 1),
        ("Bem József utca", "Bem u.", 1),
        ("Alsó vár utca", "Alsóvár u.", 1),
        ("Püspök sor", "Püspöksor u.", 1),
        ("Piapcs utca", "Pipacs u.", 1),
        ("Szüret utca alsó része", "Szüret u.", 1),
        ("Vár köz", "Vár u.", None),
        ("Ábrány utca", "Bárány u.", None),
        ("Moha utca", "Toba utca", None),
        ("Radnóti Miklós utca", "Kós Miklós utca", None),
    ],
)
def test_mohu_budapest_streets_spelled_differently_are_paired(
    selective, mixed, day
) -> None:
    from waste_collection_schedule.service.MohuBpCalendar import Calendar

    calendar = Calendar(streets=[(selective, "")], mixed_streets=[(mixed, 1)])
    assert calendar.mixed_weekday(selective, None) == day
    # Not where the other name is a street of its own, or fits two streets.
    calendar.streets.append((mixed, ""))
    if day is not None and "része" not in selective:
        assert calendar.mixed_weekday(selective, None) is None


def test_mohu_budapest_a_name_that_fits_two_streets_is_not_paired() -> None:
    from waste_collection_schedule.service.MohuBpCalendar import Calendar

    calendar = Calendar(
        streets=[("Bem József utca", ""), ("Bem Apó utca", "")],
        mixed_streets=[("Bem u.", 1)],
    )
    assert calendar.mixed_weekday("Bem József utca", None) is None


@pytest.mark.parametrize(
    "answer",
    [{"status": 404}, {"content_b64": "PGh0bWw+PC9odG1sPg=="}],
    ids=["not found", "not a PDF"],
)
def test_mohu_budapest_survives_without_the_old_street_lists(
    tmp_path: Path, answer: dict
) -> None:
    from waste_collection_schedule.source.mohu_agglomeracio_hu import Source

    from tests.cassette import replaying

    recorded = Path("tests/fixtures/mohu_agglomeracio_hu/budakal_sz.json")
    cassette = json.loads(recorded.read_text(encoding="utf-8"))
    [old] = [i for i in cassette["interactions"] if "_2025_II.pdf" in i["url"]]
    old.update(answer)
    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps(cassette), encoding="utf-8")

    def dates(path: Path) -> dict[str, set[datetime.date]]:
        with replaying(str(path)):
            found = Source(**Source.TEST_CASES["Budakalász"]).fetch()
        types = {entry.type for entry in found}
        return {t: {e.date for e in found if e.type == t} for t in types}

    whole = dates(recorded)
    assert whole.pop("General Waste")
    assert dates(broken) == whole


def test_mohu_budapest_sector_is_checked_in_the_latest_calendar_only(
    monkeypatch,
) -> None:
    from waste_collection_schedule.service import MohuBpCalendar as mohu

    def read(layout, year: int):
        # The round moved from Monday to Tuesday.
        day, monday = {2026: (0, D(2026, 5, 4)), 2027: (1, D(2027, 5, 3))}[year]
        calendar = mohu.Calendar(mixed_days={day, 4})
        calendar.rounds[""] = {(monday, mohu.SELECTIVE)}
        return calendar

    monkeypatch.setattr(mohu, "read_calendar", read)
    monkeypatch.setattr(mohu.CalendarParser, "_layout", lambda self, item: [item])
    pages = [SimpleNamespace(url=f"/2000_Naptár{year}.pdf") for year in (2026, 2027)]

    def parsed(sector: str) -> list[datetime.date]:
        params = {"street": "Fő utca", "district": None, "waste_sector": sector}
        events = mohu.CalendarParser()(pages, SimpleNamespace(params=params))
        assert sum(event.title == mohu.SELECTIVE for event in events) == 2
        return [event.date for event in events if event.title == mohu.MIXED]

    assert {date.year for date in parsed("Kedd")} == {2027}
    assert {date.year for date in parsed("Péntek")} == {2026, 2027}
    with pytest.raises(SourceArgumentNotFoundWithSuggestions):
        parsed("Hétfő")


def _mohu_words(*lines: tuple[float, list[tuple[float, str]]]):
    from waste_collection_schedule.parsers import PdfTextFragment

    return [
        PdfTextFragment(text=text, x=x + 40 * i, y=y, page=0)
        for y, texts in lines
        for x, words in texts
        for i, text in enumerate(words.split())
    ]


def test_mohu_budapest_mixed_waste_table_is_read_between_its_rules() -> None:
    from waste_collection_schedule.parsers import PdfVector
    from waste_collection_schedule.service.MohuBpCalendar import _mixed_cells

    words = _mohu_words(
        (110, [(20, "NAPJA"), (120, "UTCA")]),
        (90, [(120, "Ág u. - Fő")]),
        (80, [(20, "Hétfő"), (120, "u. - Zöld köz")]),
        (60, [(20, "Kedd"), (120, "Alma u.")]),
        (50, [(120, "- Zab u.")]),
    )
    rules = [PdfVector(0, 10, y, 700, y, None, None) for y in (40, 70, 100, 120)]
    assert sorted(_mixed_cells(words, rules)) == [
        ("Alma u.", 1),
        ("Fő u.", 0),
        ("Zab u.", 1),
        ("Zöld köz", 0),
        ("Ág u.", 0),
    ]


def test_mohu_budapest_mixed_waste_day_in_or_beside_a_list() -> None:
    from waste_collection_schedule.service.MohuBpCalendar import _mixed_of

    beside = [
        _mohu_words((90, [(20, "Ady utca"), (500, "minden hét"), (620, "SZERDAI")])),
        _mohu_words((80, [(20, "Fő utca"), (510, "KEDD")])),
    ]
    assert _mixed_of("FÓT II. körzet - kommunális hulladék Szerda", beside) == 2
    assert _mixed_of("NAGYTARCSA II. körzet", beside) == 1
    assert _mixed_of("NAGYTARCSA II. körzet", beside[1:]) is None


@pytest.mark.parametrize(
    ("days", "expected"),
    [({0, 1}, {"I. körzet": 0, "II. körzet": 1}), ({0, 2}, {})],
)
def test_mohu_budapest_mixed_waste_lists_have_the_named_days(days, expected) -> None:
    from waste_collection_schedule.service.MohuBpCalendar import Calendar, _check_mixed

    calendar = Calendar(mixed_rounds={"I. körzet": 0, "II. körzet": 1})
    calendar.rounds.update({"I. körzet": set(), "II. körzet": set()})
    _check_mixed(calendar, days)
    assert calendar.mixed_rounds == expected
    town = Calendar()
    _check_mixed(town, days)
    assert town.mixed is None
    _check_mixed(town, {3})
    assert town.mixed == 3


@freeze_time("2026-12-29")
def test_mohu_budapest_links_are_this_year_and_next_of_the_settlement() -> None:
    from waste_collection_schedule.service.MohuBpCalendar import calendar_links

    page = "".join(
        f'<a href="/media/{name}.pdf">Hulladéknaptár</a>'
        for name in (
            "2027_Dömös_Hulladéknaptár2027",
            "2117_Hulladéknaptár_2026_Isaszeg",
            "2027_Hulladéknaptár_2026_Dömös_mod1218",
            "Dömös_HulladéknaptárFIN_2025_II",
            "2011_Budakalász_Hulladéknaptár2027",
            "Budakalász_HulladéknaptárFIN_2025_II",
            "Hulladéknaptár Budakalász 2025",
        )
    )
    response = SimpleNamespace(text=page, content=page.encode(), url="")
    assert calendar_links(response, municipality="domos") == [
        "https://mohubudapest.hu/media/2027_Hulladéknaptár_2026_Dömös_mod1218.pdf",
        "https://mohubudapest.hu/media/2027_Dömös_Hulladéknaptár2027.pdf",
    ]
    # Its calendar of 2025 is the last with the streets of the mixed waste.
    assert calendar_links(response, municipality="Budakalász") == [
        "https://mohubudapest.hu/media/Budakalász_HulladéknaptárFIN_2025_II.pdf",
        "https://mohubudapest.hu/media/2011_Budakalász_Hulladéknaptár2027.pdf",
    ]


def _stkh_lists(**streets: dict[str, set[str]]):
    from waste_collection_schedule.service import StkhCalendar as stkh
    from waste_collection_schedule.service.HuCalendarGrid import (
        GREEN,
        MIXED,
        SELECTIVE,
    )

    kinds = {"mixed": MIXED, "selective": SELECTIVE, "green": GREEN}
    lists = {kinds[kind]: by_name for kind, by_name in streets.items()}
    rows = [
        (D(2027, 1, 4), kind, name)
        for kind, by_name in lists.items()
        for name in sorted(set().union(*by_name.values()))
    ]
    return stkh.Calendar(rows, lists)


def test_dtkh_vecses_suspended_day_moves_within_its_year() -> None:
    from waste_collection_schedule.service.DtkhTownCalendar import _next_working_days

    fridays = [D(2027, 1, 1), D(2027, 1, 8), D(2027, 12, 31)]
    suspended = {D(2027, 1, 1), D(2027, 12, 31)}
    assert _next_working_days(fridays, suspended) == [D(2027, 1, 4), D(2027, 1, 8)]


def test_stkh_streets_are_paired_across_lists_that_spell_them_differently() -> None:
    from waste_collection_schedule.service.StkhCalendar import listed_streets

    calendar = _stkh_lists(
        mixed={
            "Alpár Ignác utca": {"kedd"},
            "Agyag út": {"kedd"},
            "Bem utca": {"szerda"},
            "Batthyány tér": {"péntek"},
            "Bécsi út": {"péntek"},
            "Arany János utca": {"kedd"},
        },
        green={
            "Alpár I. u.": {"Z1"},
            "Agyag u.": {"Z2"},
            "Bem József utca": {"Z3"},
            "Batthyány u.": {"Z4"},
            "Bécsi domb": {"Z4"},
            "Arany J. u.(5-25)": {"Z5"},
            "Arany J. u.(1-4)": {"Z6"},
        },
    )
    found = {s.name: s.rounds for s in listed_streets(calendar)}
    assert found["Alpár Ignác utca"] == {"Vegyes": {"kedd"}, "Zöldhulladék": {"Z1"}}
    assert found["Agyag út"] == {"Vegyes": {"kedd"}, "Zöldhulladék": {"Z2"}}
    assert found["Bem József utca"] == {"Vegyes": {"szerda"}, "Zöldhulladék": {"Z3"}}
    # A square is not the street of that name.
    assert found["Batthyány tér"] == {"Vegyes": {"péntek"}}
    assert found["Batthyány u."] == {"Zöldhulladék": {"Z4"}}
    assert found["Bécsi út"] == {"Vegyes": {"péntek"}}
    # A part of a street has the whole street's mixed day; the whole, every round.
    assert found["Arany J. u.(5-25)"] == {"Vegyes": {"kedd"}, "Zöldhulladék": {"Z5"}}
    assert found["Arany János utca"]["Zöldhulladék"] == {"Z5", "Z6"}


def test_stkh_loose_pairs_must_be_the_only_ones() -> None:
    from waste_collection_schedule.service.StkhCalendar import listed_streets

    calendar = _stkh_lists(
        mixed={"Petőfi utca": {"kedd"}, "Petőfi út": {"szerda"}},
        green={"Petőfi Sándor utca": {"Z1"}},
    )
    assert all(len(s.rounds) == 1 for s in listed_streets(calendar))


def test_stkh_asks_only_for_what_the_street_leaves_open() -> None:
    from waste_collection_schedule.exceptions import (
        SourceArgumentNotFoundWithSuggestions,
        SourceArgumentRequiredWithSuggestions,
    )
    from waste_collection_schedule.service.StkhCalendar import _chosen_rounds

    calendar = _stkh_lists(
        mixed={"Fő u.": {"V1", "V2"}, "Ady u.": {"V1"}, "Új u.": {"V2"}},
        selective={"Fő u.": {"SZ1"}, "Ady u.": {"SZ2"}},
    )
    with pytest.raises(SourceArgumentRequiredWithSuggestions) as missing:
        _chosen_rounds(calendar, None, None, strict=True)
    assert missing.value.argument == "street"
    with pytest.raises(SourceArgumentNotFoundWithSuggestions):
        _chosen_rounds(calendar, "Nincsilyen u.", None, strict=True)
    with pytest.raises(SourceArgumentRequiredWithSuggestions) as part:
        _chosen_rounds(calendar, "Fő u.", None, strict=True)
    assert (part.value.argument, part.value.suggestions) == ("district", ["V1", "V2"])
    assert _chosen_rounds(calendar, "FŐ U", "v2", strict=True) == {
        "Vegyes": "V2",
        "Szelektív": "SZ1",
    }
    # Missing from the selective list: no dates of it, not somebody else's.
    assert _chosen_rounds(calendar, "Új u.", None, strict=True) == {"Vegyes": "V2"}
    with pytest.raises(SourceArgumentNotFoundWithSuggestions):
        _chosen_rounds(calendar, "Fő u.", "V9", strict=True)
    # An ending year's calendar never stops the fetch.
    assert _chosen_rounds(calendar, "Nincsilyen u.", "V9", strict=False) == {}


def _stkh_words(*items: tuple[str, float, float]) -> list:
    from waste_collection_schedule.parsers import PdfTextFragment

    return [PdfTextFragment(0, text, x, y) for text, x, y in items]


def _stkh_village(note: list[str]):
    """A table calendar of July to December with a note under it."""
    from waste_collection_schedule.parsers import PdfWordLayout
    from waste_collection_schedule.service.StkhCalendar import read_calendar

    words = _stkh_words(
        ("Július", 300, 220),
        ("December", 700, 220),
        ("szelektív", 80, 180),
        ("07.15.", 300, 180),
    )
    # The note's lines, and the text beside them.
    lines = _stkh_words(
        *((text, 250, 118 - 12 * i) for i, text in enumerate(note)),
        ("Kérjük, a hulladékokat", 650, 119),
        ("se a gyalogos, se a jármű", 650, 106),
        ("Szolgáltató elérhetősége:", 160, 60),
    )
    return read_calendar(PdfWordLayout(lines, words, []), 2027)


def test_stkh_village_note_gives_the_weekday_over_the_months_of_the_table() -> None:
    from waste_collection_schedule.service.StkhCalendar import _weekly_dates

    calendar = _stkh_village(["Vegyes hulladékgyűjtési nap: péntek"])
    days = sorted(_weekly_dates(calendar, None))
    assert (days[0], days[-1], len(days)) == (D(2027, 7, 2), D(2027, 12, 31), 27)


@pytest.mark.parametrize(
    ("street", "weekday"),
    [
        ("Fő utca", 3),
        ("Mise u.", 4),
        ("Mázsaház sor", 4),
        # It may be "Kisboz utca" or another one.
        ("Kisboz út", None),
        (None, None),
    ],
)
def test_stkh_village_note_with_streets_of_another_day(street, weekday) -> None:
    from waste_collection_schedule.service.StkhCalendar import _weekly_dates

    calendar = _stkh_village(
        [
            "Vegyes hulladékgyűjtési nap: CSÜTÖRTÖK, de az alábbi utcákat",
            "pénteki napon gyűjtjük:",
            "Kisboz utca, Mázsaház sor, Mise utca",
        ]
    )
    days = _weekly_dates(calendar, street)
    assert {day.weekday() for day in days} == ({weekday} if weekday else set())


def test_stkh_note_that_leaves_the_day_to_a_street_list_gives_none() -> None:
    calendar = _stkh_village(
        ["Vegyes hulladékgyűjtési nap: körzetbeosztás szerint hétfő,", "vagy kedd"]
    )
    assert not calendar.weekly


def test_stkh_mixed_list_reads_the_first_column_of_days() -> None:
    from waste_collection_schedule.parsers import PdfWordLayout
    from waste_collection_schedule.service.StkhCalendar import (
        _weekly_dates,
        read_calendar,
    )

    words = _stkh_words(
        ("Vegyes", 150, 750),
        ("(kommunális)", 220, 750),
        ("hulladékgyűjtési", 310, 750),
        ("napok", 380, 750),
        ("NAPJA", 230, 690),
        # One street a row, the further days of the big customers to the right.
        ("Belső", 80, 660),
        ("utca", 115, 660),
        ("Kedd", 198, 660),
        ("Péntek", 310, 660),
        # A day wrapped around its name, and a name wrapped around its day.
        ("Csütörtök", 209, 651),
        ("Fő", 80, 644),
        ("tér", 100, 644),
        ("Dr.", 80, 621),
        ("Lumniczer", 120, 621),
        ("Csütörötk", 198, 614),
        ("utca", 80, 607),
        ("Gazda", 80, 591),
        ("nincs", 198, 591),
        ("Szolgáltató", 130, 60),
    )
    calendar = read_calendar(PdfWordLayout([], words, []), 2027)
    days = {
        street: {day.weekday() for day in _weekly_dates(calendar, street)}
        for street in (
            "Belső utca",
            "Fő tér",
            "Dr. Lumniczer utca",
            "Gazda",
            "Nincs u.",
        )
    }
    assert days == {
        "Belső utca": {1},
        "Fő tér": {3},
        "Dr. Lumniczer utca": {3},
        "Gazda": set(),
        "Nincs u.": set(),
    }
    # The two lists of a year divided in half each keep to their own months.
    first = read_calendar(PdfWordLayout([], words, []), 2027, 1, 6)
    second = read_calendar(PdfWordLayout([], words, []), 2027, 7)
    halves = [sorted(_weekly_dates(half, "Fő tér")) for half in (first, second)]
    assert (halves[0][-1], halves[1][0]) == (D(2027, 6, 24), D(2027, 7, 1))


def test_stkh_dated_mixed_waste_is_never_filled_in_by_weekday() -> None:
    from waste_collection_schedule.service import StkhCalendar as stkh

    calendar = _stkh_lists(mixed={"Fő u.": {"V1"}})
    period = (D(2027, 1, 1), D(2027, 12, 31))
    calendar.weekly[period] = stkh.Weekly(streets={"Fő u.": {"kedd"}})
    assert stkh._weekly_dates(calendar, "Fő u.") == set()


@freeze_time("2026-12-29")
def test_stkh_links_are_this_half_year_and_next_year_without_bulky_waste() -> None:
    from waste_collection_schedule.service.StkhCalendar import calendar_links

    base = "https://stkh.hu/wp-content/uploads"
    links = {
        "Hulladéknaptár – Acsád, 2026. I. Félév": f"{base}/acsad-2026-felev-1.pdf",
        "Hulladéknaptár – Acsád, 2026. II. Félév": f"{base}/acsad-2026-felev-2.pdf",
        "Acsád – Hulladéknaptár 2027": f"{base}/1_Acsad_Hulladeknaptar2027.pdf",
        "Lomtalanítási Tájékoztató – Acsád, 2027": f"{base}/lomtalanitas-2027.pdf",
        "Acsád körzetbeosztás": f"{base}/korzet.pdf",
    }
    page = SimpleNamespace(
        url="https://stkh.hu/hulladeknaptar/acsad/",
        text="".join(
            f'<a data-caption="{caption}" href="{url}">x</a>'
            for caption, url in links.items()
        ),
    )
    page.content = page.text.encode()
    assert calendar_links(page) == [
        f"{base}/acsad-2026-felev-2.pdf",
        f"{base}/1_Acsad_Hulladeknaptar2027.pdf",
    ]


def _aksd_debrecen(street: str) -> set:
    from waste_collection_schedule.source.aksd_hu import Source

    streets = [
        {"label": "Sas utca", "options": {"black": ["Hétfő"]}},
        {"label": "Sás utca", "options": {"black": ["Péntek"]}},
    ]
    response = SimpleNamespace(
        text="const wasteCalendarStreets = " + json.dumps(streets) + ";\n",
        holiday_page="<p>mely alól a január 1., illetve Debrecenben az augusztus "
        "20. is kivételt képez. Az ezen napokon elmaradó szállítást a "
        "legközelebbi szombati napon pótoljuk (hétfő, kedd: megelőző szombat / "
        "szerda, csütörtök, péntek: soron következő szombat).</p>",
    )
    source = Source(street=street)
    rows = source.preprocess(source.parse(response, source), source)
    return {day for day, _kind in rows}


def test_aksd_takes_the_street_with_the_same_accents() -> None:
    with freeze_time("2027-02-01"):
        assert D(2027, 2, 5) in _aksd_debrecen("Sás utca")
        assert D(2027, 2, 1) in _aksd_debrecen("sas utca")


def test_aksd_makes_up_the_two_holidays_on_saturday() -> None:
    with freeze_time("2027-01-02"):
        days = _aksd_debrecen("Sás utca")
        # 1 January is past, its Saturday is today.
        assert D(2027, 1, 2) in days
        assert D(2027, 8, 21) in days and D(2027, 8, 20) not in days
    with freeze_time("2029-08-01"):
        # A Monday holiday is made up the Saturday before.
        assert D(2029, 8, 18) in _aksd_debrecen("Sas utca")


def _aksd_days(case: str) -> dict[str, set[datetime.date]]:
    import cassette
    from fixtures_support import fixture_path
    from waste_collection_schedule.source.aksd_telepulesek_hu import Source

    with (
        freeze_time("2026-12-31"),
        cassette.replaying(str(fixture_path("aksd_telepulesek_hu", case))),
    ):
        found = Source(**Source.TEST_CASES[case]).fetch()
    days: dict[str, set[datetime.date]] = {}
    for item in found:
        if item.date.year == 2027:
            days.setdefault(item.type, set()).add(item.date)
    return days


def test_aksd_move_broken_over_two_lines_is_applied() -> None:
    # "2027.01.01-ről 2027.01.02-re és 2027.08.20-" / "ról 2027.08.21-re."
    for case in ("Hosszúpályi", "Nyírábrány, Ady Endre utca (moved Fridays)"):
        mixed = _aksd_days(case)["General Waste"]
        assert {D(2027, 1, 2), D(2027, 1, 8), D(2027, 8, 21)} <= mixed
        assert not {D(2027, 1, 1), D(2027, 8, 20)} & mixed
        assert len(mixed) == 53


def test_aksd_mixed_day_of_the_street_and_three_day_windows() -> None:
    days = _aksd_days("Létavértes 4281, Ady Endre utca")
    assert {day.weekday() for day in days["General Waste"]} == {1}
    # "Csak fenyő: 6-8., 12., 20-22., 26." and "Lomtalanítás 2027. május 4-5."
    january = {day.day for day in days["Garden Waste"] if day.month == 1}
    assert january == {6, 12, 20, 26}
    assert days["Bulky Waste"] == {D(2027, 5, 4), D(2027, 10, 26)}
    # Without a street only the rounds that are the same for everybody.
    assert "General Waste" not in _aksd_days("Nyíradony 4252, without street")


def test_script_street_list_marks_streets_with_two_days_as_parts() -> None:
    from waste_collection_schedule.service.HuStreetTable import (
        Listing,
        read_script_table,
    )

    def page(*streets: tuple[str, list[str]]) -> SimpleNamespace:
        rows = [{"label": n, "options": {"black": days}} for n, days in streets]
        return SimpleNamespace(
            text='<div class="city">Ebes</div><script>\n'
            f"const wasteCalendarStreets = {json.dumps(rows)};\n</script>"
        )

    fri, thu = "Péntek", "Csütörtök"
    assert read_script_table(page(("Fő utca", [fri]), ("Kis utca", [thu, fri]))) == (
        "Ebes",
        [
            Listing("Fő utca", 4, None, False, frozenset({4})),
            Listing("Kis utca", 3, None, True, frozenset({3, 4})),
        ],
    )
    # All or nothing.
    assert read_script_table(page(("Fő utca", [fri]), ("Kis utca", ["?"]))) is None


def _bulky_text(line: str, year: int = 2027) -> str:
    return (
        f"{year}. évi hulladéknaptár- Próba\n{year}. január 2.\nLomtalanítás\n{line}\n"
        f"Hulladékudvarok\n{year}. június 1.\nZöldhulladék {year}.07.01.\n"
    )


def test_nhsztisza_announced_day_holds_only_while_the_list_is_old() -> None:
    from waste_collection_schedule.service import HuCalendarGrid as grid

    change = grid.DayChange(
        datetime.date(2027, 1, 1), 1, 0, ("Barna", "Ipar", "Honvéd", "Útfél")
    )

    def listed(first: datetime.date, **streets: set[int]) -> dict[str, set[int]]:
        entries = [
            grid._Entry(name, frozenset(days), not days)
            for name, days in streets.items()
        ]
        table = grid._TableList(entries, frozenset(), change=change)
        changed = grid._changed_days(table, first).entries
        return {e.name: set(e.days) for e in changed if not e.partial}

    new_year = datetime.date(2027, 1, 1)
    # The old day and no day give way, an unannounced street and another day
    # stay, and a street the old list lacks is added.
    assert listed(new_year, Barna={1}, Ipar=set(), Honvéd={3}, Fő={1}) == {
        "Barna": {0},
        "Ipar": {0},
        "Honvéd": {3},
        "Fő": {1},
        "Útfél": {0},
    }
    # A corrected list: nothing is added either.
    assert listed(new_year, Barna={0}, Ipar={0}) == {"Barna": {0}, "Ipar": {0}}
    assert listed(datetime.date(2026, 1, 1), Barna={1}) == {"Barna": {1}}


def test_bulky_days_are_read_from_their_own_section_only() -> None:
    from waste_collection_schedule.service.HuBulkyDays import BULKY, bulky_days

    assert bulky_days(_bulky_text("2027. március 20.\n2027. május 4-5.")) == [
        (D(2027, 3, 20), BULKY, None, None),
        (D(2027, 5, 4), BULKY, None, "2027. május 4-5."),
    ]


def _bulky_page(year: int, *rows: tuple[str, str], status: int = 200):
    cells = "".join(f"<tr><td>{a}</td><td><p>{b}</p></td></tr>" for a, b in rows)
    return SimpleNamespace(
        status_code=status,
        url="https://mohubudapest.hu/ii-keruleti-lomtalanitasi-korzetek.html",
        text=f"<table><tr><td>Lomkikészítés napja {year} - II. kerület</td></tr>{cells}</table>",
        raise_for_status=lambda: None,
    )


def _bulky_days(page, sector=None):
    from waste_collection_schedule.service.MohuBpBulky import BulkyDaysParser

    source = SimpleNamespace(params={"bulky_sector": sector})
    return [r["collectionDate"] for r in BulkyDaysParser()(page, source)]


def test_budapest_bulky_waste_is_the_day_of_the_sector() -> None:
    page = _bulky_page(
        2027, ("3. körzet:", "augusztus 6., péntek"), ("4. körzet:", "május 13, szerda")
    )
    assert _bulky_days(page, "3") == ["2027-08-06"]
    assert _bulky_days(page, "04. körzet") == ["2027-05-13"]
    assert _bulky_days(page) == []
    with pytest.raises(SourceArgumentNotFoundWithSuggestions) as error:
        _bulky_days(page, "12")
    assert list(error.value.suggestions) == ["3", "4"]


def test_budapest_bulky_waste_of_an_undivided_district_needs_no_sector() -> None:
    page = _bulky_page(2027, ("V. kerület:", "február 26., péntek"))
    assert _bulky_days(page) == _bulky_days(page, "1") == ["2027-02-26"]


def test_budapest_weekly_collections_survive_without_a_bulky_waste_page() -> None:
    assert _bulky_days(_bulky_page(2027), "3") == []
    assert _bulky_days(_bulky_page(2027, status=404), "3") == []
    partial = _bulky_page(
        2027, ("1. körzet:", "május 13, csütörtök"), ("2. körzet:", "később")
    )
    assert _bulky_days(partial, "2") == []


def test_budapest_bulky_waste_page_is_asked_only_where_it_can_answer() -> None:
    from waste_collection_schedule.service import MohuBpBulky as bulky

    assert bulky.page_url("1114").endswith("/xi-keruleti-lomtalanitasi-korzetek.html")
    assert bulky.is_wanted(district="1114", bulky_sector="2")
    assert not bulky.is_wanted(district="1114")
    assert bulky.is_wanted(district="1052")
    assert not bulky.is_wanted(district="1007", bulky_sector="2")
    assert not bulky.is_wanted(district="2000", bulky_sector="2")


def test_together_joins_the_responses_of_its_retrievers() -> None:
    together = retrievers.Together(
        lambda source: ["january", "february"],
        lambda source: None,
        lambda source: "bulky",
    )
    assert together(None) == ["january", "february", "bulky"]


@pytest.mark.parametrize(
    "line, days",
    [
        ("Lomtalanítás 2027.05.18. napján történik.", [D(2027, 5, 18)]),
        ("Lomtalanítás 2027.09.07 napján történik.", [D(2027, 9, 7)]),
        ("Lomtalanítás 2027.03.11.. napján történik.", [D(2027, 3, 11)]),
        ("Időpontja: 2027. március 10.", [D(2027, 3, 10)]),
        (
            "időpontja: 2027. március 6., szeptember 15., október 1.",
            [D(2027, 3, 6), D(2027, 9, 15), D(2027, 10, 1)],
        ),
        ("időpontja: 2027. február 9.", [D(2027, 2, 9)]),
        ("időpontja: 2027 február 18.", [D(2027, 2, 18)]),
        ("időpontja: 2027. február. 17.", [D(2027, 2, 17)]),
        ("időpontja:2027. február 23.", [D(2027, 2, 23)]),
        ("Lomtalanítás: 2027. március 09-én .", [D(2027, 3, 9)]),
        ("Lomtalanítás: 2027. április 06-án.", [D(2027, 4, 6)]),
        ("Időpontja: 2027. május 31. Hétfő", [D(2027, 5, 31)]),
        ("A lomtalanítás 2027. május 6. napján történik.", [D(2027, 5, 6)]),
        (
            "A lomtalanítás 2027. május 6. és szeptember 16. napján történik.",
            [D(2027, 5, 6), D(2027, 9, 16)],
        ),
        ("2027.04.24. és 10.15.", [D(2027, 4, 24), D(2027, 10, 15)]),
        ("2027. 03. 10 és 2027. 09. 11.", [D(2027, 3, 10), D(2027, 9, 11)]),
        ("2027. 02. 03 .", [D(2027, 2, 3)]),
        ("A lom hulladék elszállításának időpontja 2027.04.13.", [D(2027, 4, 13)]),
        ("2027.04.29-én lesz. Jelezheti 2027.04.22-ig.", [D(2027, 4, 29)]),
        (
            "Időpontja: 2027. június 1. (kedd) és 2027. június 3. (csütörtök)",
            [D(2027, 6, 1), D(2027, 6, 3)],
        ),
        (
            "Lomtalanítás: 2027. március 22-én és 25-én.",
            [D(2027, 3, 22), D(2027, 3, 25)],
        ),
    ],
)
def test_bulky_days_in_every_printed_form(line, days) -> None:
    from waste_collection_schedule.service.HuBulkyDays import bulky_days

    assert [event.date for event in bulky_days(_bulky_text(line))] == days


@pytest.mark.parametrize(
    "line, day, description",
    [
        (
            "Időpontja: 2027. november 9-10.",
            D(2027, 11, 9),
            "2027. november 9-10.",
        ),
        (
            "Pontos időpontja: 2027. május 11-12. Az igénybevételhez előzetes\n"
            "bejelentkezés szükséges.",
            D(2027, 5, 11),
            "2027. május 11-12; Előzetes bejelentkezés szükséges",
        ),
        (
            "Lomtalanítás: 20027. március 22-én és 23-án. A lomtalanítási igényét",
            D(2027, 3, 22),
            "2027. március 22-én és 23-án; Előzetes bejelentkezés szükséges",
        ),
        (
            "2027. 03. 17. – Regisztrációhoz kötött.",
            D(2027, 3, 17),
            "Előzetes bejelentkezés szükséges",
        ),
        (
            "A lomtalanítás várható ideje: 2027.03.02.",
            D(2027, 3, 2),
            "Várható időpont",
        ),
    ],
)
def test_bulky_days_describe_rounds_and_conditions(line, day, description) -> None:
    from waste_collection_schedule.service.HuBulkyDays import BULKY, bulky_days

    assert bulky_days(_bulky_text(line)) == [(day, BULKY, None, description)]


@pytest.mark.parametrize(
    "line",
    [
        "A házhoz menő lomtalanítás március 1-től november 30-ig kérhető",
        "A 2027. évi lomtalanítás időpontjai egyeztetés alatt állnak.",
        "A lomtalanítási igényét jelezheti (Utcák szerinti felosztással 4 napon)",
        "2027. március 16-án és 17-én. (Utcák szerinti felosztással)",
        "időpontja: 2027. május 7-én megvalósult.",
        "időpontja: 2027. április 5-6., 12-13. Az egyes utcákat érintő napokról",
        "időpontja: 2027. június 7., 21., 30.",
        "időpontja: családi 1: 2027.02.04; családi 2: 2027.02.05",
        "2027. 05. 08. és 2027. 05. 15. a lomtalanítási körzetbeosztás szerint.",
        "K1, K2: 2027. 04. 17. K3: 2027. 04. 24.",
        "időpontja Vasvár kelet: 2027.05.27, Vasvár nyugat: 2027.05.28",
        "DÉLI városrész: ÉSZAKI városrész: 2027. március 13. 2027. február 27.",
        "A lomtalanítás 2027.04.01-02-én., Fövenyesen 2027.04.07-én lesz.",
        "Lomtalanítással kapcsolatban érdeklődhet az info@example.com címen",
        "időpontja: Társasház 1: 2027.02.02; Társasház 2: 2027.02.03",
        "2027.09.14-2027.09.18. között az Önök hulladékszállítási napján",
        "2027.08. hetében (2027.02.16-02.19) az Önök hulladékszállítási napjával",
    ],
)
def test_bulky_days_expect_none_without_a_day_for_everyone(line) -> None:
    from waste_collection_schedule.service.HuBulkyDays import bulky_days

    assert bulky_days(_bulky_text(line)) is None


@pytest.mark.parametrize(
    "text",
    [
        _bulky_text("Időpontra"),
        _bulky_text("2028. március 2."),
        _bulky_text("2027. február 30."),
    ],
)
def test_bulky_days_that_should_be_there_but_cannot_be_read(text) -> None:
    from waste_collection_schedule.service.HuBulkyDays import bulky_days

    assert bulky_days(text) == []


def test_bulky_days_without_a_title_have_the_printed_year() -> None:
    from waste_collection_schedule.service.HuBulkyDays import bulky_days

    text = "Lomtalanítás\n2027. március 20.\nHulladékudvar\n"
    assert [event.date for event in bulky_days(text)] == [D(2027, 3, 20)]


def test_bulky_days_are_not_the_last_day_to_register() -> None:
    from waste_collection_schedule.service.HuBulkyDays import bulky_days

    line = (
        "időpontja: 2027. május 27., szeptember 16. Kizárólag előzetes bejelentés\n"
        "alapján. Bejelentési határidő 2027. május 13., szeptember 2."
    )
    assert [(e.date, e.description) for e in bulky_days(_bulky_text(line))] == [
        (D(2027, 5, 27), "Előzetes bejelentkezés szükséges"),
        (D(2027, 9, 16), "Előzetes bejelentkezés szükséges"),
    ]


def test_bulky_days_of_a_second_calendar_are_not_the_towns() -> None:
    from waste_collection_schedule.service.HuBulkyDays import bulky_days

    by_street = _bulky_text("2027. április 5-6. Az egyes utcákat érintő napokról")
    assert bulky_days(by_street + _bulky_text("2027. február 26.")) is None


def test_bulky_days_of_another_part_of_the_settlement_are_left_out() -> None:
    from waste_collection_schedule.service.HuBulkyDays import bulky_days

    text = _bulky_text("Lomtalanítás: 2027. április 05-én (Badacsonyörs).")
    assert bulky_days(text, "Badacsonytomaj") is None
    assert [e.date for e in bulky_days(text, "badacsonyors")] == [D(2027, 4, 5)]
    assert [e.date for e in bulky_days(text)] == [D(2027, 4, 5)]


def test_bulky_days_need_a_calendar() -> None:
    from waste_collection_schedule.service.HuBulkyDays import bulky_days

    assert bulky_days("Fő utca péntek\n2027. március 20.\n") is None


def _gyal_slides(mixed_days: str) -> bytes:
    """Two rounds in the layout of Gyál's presentation."""
    a = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'

    def paragraph(text: str) -> str:
        return f"<a:p><a:r><a:t>{text}</a:t></a:r></a:p>"

    def table(rows: list[list[str]]) -> str:
        return (
            "<a:tbl>"
            + "".join(
                "<a:tr>"
                + "".join(f"<a:tc>{paragraph(cell)}</a:tc>" for cell in row)
                + "</a:tr>"
                for row in rows
            )
            + "</a:tbl>"
        )

    slide = (
        f"<root {a}>"
        + paragraph("2027. évi hulladéknaptár - Gyál")
        + paragraph(f"Vegyes hulladékgyűjtési nap: {mixed_days}")
        + table([["Péntek I: Bacsó B. u."], ["Péntek II: Bem J. u."]])
        + table(
            [
                ["Péntek I.:", "szelektív", "8.;22", *[""] * 11],
                ["Péntek II.:", "szelektív", "01.,15.,29", *[""] * 11],
            ]
        )
        + "</root>"
    )
    content = BytesIO()
    with ZipFile(content, "w") as archive:
        archive.writestr("ppt/slides/slide1.xml", slide)
    return content.getvalue()


def test_gyal_mixed_waste_is_weekly_on_the_weekday_of_the_round():
    from waste_collection_schedule.service import DtkhTownCalendar as towns

    def days(street: str, mixed_days: str, kind: str) -> list[datetime.date]:
        rows = towns.town_rows(
            _gyal_slides(mixed_days), {"city": "Gyál", "street": street}
        )
        assert rows is not None
        return [date for date, type_ in rows if type_ == kind]

    every_day = "Hétfő, Kedd, Szerda, \t\tCsütörtök, Péntek"
    first = days("Bacsó B. u.", every_day, towns.MIXED)
    # 1 January only where the calendar prints a collection on it.
    assert first[0] == datetime.date(2027, 1, 8) and len(first) == 52
    second = days("Bem J. u.", every_day, towns.MIXED)
    assert second[0] == datetime.date(2027, 1, 1) and len(second) == 53
    # Without the note on that weekday only the printed dates are given.
    assert days("Bem J. u.", "Hétfő, Kedd", towns.MIXED) == []
    assert len(days("Bem J. u.", "Hétfő, Kedd", towns.SELECTIVE)) == 3


def test_delkom_part_of_a_town_has_a_mixed_day_of_its_own() -> None:
    from waste_collection_schedule.service.HuCalendarGrid import _own_part

    text = (
        "Vegyes hulladékgyűjtési nap:    CSÜTÖRTÖK\n"
        "Vegyes hulladékgyűjtési nap KISÚJBÁNYA:    PÉNTEK\nKérjük"
    )
    town = "Vegyes hulladékgyűjtési nap:    CSÜTÖRTÖK\n\nKérjük"
    assert _own_part(text, "") == (town, False)
    assert _own_part(text, "Páros csütörtök") == (town, False)
    assert _own_part(text, "kisujbanya") == (
        town.replace("CSÜTÖRTÖK", "PÉNTEK"),
        True,
    )


@pytest.mark.parametrize(
    ("note", "known"),
    [
        ("HÉTFŐ, CSÜTÖRTÖK\nA szelektív-, zöld napokról tájékozódhat!\nKérjük", True),
        ("HÉTFŐ ÉS CSÜTÖRTÖK\nKérjük, a hulladékokat", True),
        ("Hétfő, Csütörtök", True),
        ("HÉTFŐ, CSÜTÖRTÖK utcánként\nKérjük", False),
        ("HÉTFŐ, PÉNTEK\nKérjük", False),
    ],
)
def test_delkom_known_pair_needs_exactly_those_weekdays(note: str, known: bool) -> None:
    from waste_collection_schedule.service.HuCalendarGrid import _prints_days

    text = f"Vegyes hulladékgyűjtési nap: {note}"
    layout = SimpleNamespace(lines=[SimpleNamespace(text=text)])
    assert _prints_days(layout, {"Barcs": {0, 3}}) is known


def test_delkom_reads_month_cells_run_together() -> None:
    from waste_collection_schedule.service.HuCalendarGrid import _day_cells_of

    heads = [(100.0, [60.0 * month for month in range(12)])]
    word = parsers.PdfTextFragment(0, "2, 9, 16, 23, 30 6, 13, 20, 27", 150, 50)
    assert [(month, part.text) for month, part, _ in _day_cells_of(word, heads)] == [
        (3, "2, 9, 16, 23, 30"),
        (4, "6, 13, 20, 27"),
    ]


def test_pecs_bulky_waste_is_read_from_the_streets_row() -> None:
    from waste_collection_schedule.service.HuCalendarGrid import _short_dates

    assert _short_dates("márc. 10.; szept. 01.", 2027) == {
        D(2027, 3, 10),
        D(2027, 9, 1),
    }
    assert _short_dates("", 2027) == frozenset()
    # All or nothing.
    assert _short_dates("márc. 10.; igény szerint", 2027) == frozenset()
    assert _short_dates("febr. 30.", 2027) == frozenset()


def _bulky_boxes(section: str) -> Any:
    fragment = parsers.PdfTextFragment
    black = (0.0, 0.0, 0.0)
    return parsers.PdfWordLayout(
        [
            fragment(0, text, x, y)
            for x, y, text in (
                (400, 400, f"A lomtalanítás időpontja: {section}"),
                (400, 390, "Hulladékudvarok"),
                (420, 200, "LOMHULLADÉK"),
                (240, 180, "Május 11. (kedd)"),
                (600, 180, "Május 12-13."),
                (240, 160, "Béke u., Ady"),
                (600, 160, "Deák u., Fő u."),
                (240, 149, "Endre u."),
                (240, 110, "Hulladék"),
            )
        ],
        [],
        [
            parsers.PdfVector(0, 50, 170, 420, 190, None, black),
            parsers.PdfVector(0, 420, 170, 790, 190, None, black),
        ],
    )


def test_delkom_bulky_waste_by_street_needs_every_day_of_the_section() -> None:
    from waste_collection_schedule.service.HuCalendarGrid import _bulky_streets

    def read(section: str) -> dict[str, set[datetime.date]]:
        layout = _bulky_boxes(section)
        text = "\n".join(line.text for line in layout.lines)
        return {e.name: set(e.dates) for e in _bulky_streets(layout, text, 2027)}

    first, second = {D(2027, 5, 11)}, {D(2027, 5, 12)}
    assert read("2027. május 11-13. Az egyes utcákat") == {
        "Béke u.": first,
        "Ady Endre u.": first,
        "Deák u.": second,
        "Fő u.": second,
    }
    assert read("2027. május 11-14. Az egyes utcákat") == {}


@pytest.mark.parametrize(
    "text, days",
    [
        ("2027. május 31., június 1-3.", [[31], [1, 2, 3]]),
        ("Április 23., Augusztus 13.", [[23], [13]]),
        ("2027. április 23., május 7., 14., 21.", [[23], [7], [14], [21]]),
        ("2027.06.07. hétfő", [[7]]),
        ("Július 5. hétfő, Október 20. szerda", [[5], [20]]),
        ("Május 27., szeptember 16. (1. körzet)", [[27], [16]]),
        ("Május 27. vagy egyeztetés szerint", []),
        ("2026. május 27.", []),
        ("június 31.", []),
        ("27.", []),
    ],
)
def test_day_runs(text, days) -> None:
    from waste_collection_schedule.service.HuCalendarGrid import _day_runs

    assert [[day.day for day in run] for run in _day_runs(text, 2027)] == days


def test_bulky_day_read_by_street_and_for_the_town_is_given_once() -> None:
    from waste_collection_schedule.service.HuBulkyDays import BULKY, WithBulkyDays
    from waste_collection_schedule.service.ICS import IcsEvent

    # Orfű prints the same days in the section and above the list of streets.
    text = (
        "2027. évi hulladéknaptár\nLomtalanítás\n"
        "A lomtalanítás időpontja: 2027. április 8., október 1.\nHulladékudvarok"
    )
    by_street = [
        IcsEvent(D(2027, 4, 8), BULKY),
        IcsEvent(D(2027, 4, 8), "Vegyes"),
        IcsEvent(D(2027, 10, 1), BULKY),
    ]
    parser = WithBulkyDays(lambda _response, _source=None: by_street)  # type: ignore[arg-type]
    parser.layout = lambda _item, _source=None: [  # type: ignore[assignment]
        SimpleNamespace(lines=[SimpleNamespace(text=text)])
    ]
    response = SimpleNamespace(content=b"%PDF-1.7", url="https://example.invalid/a.pdf")
    assert sorted((e.date, e.title) for e in parser(response)) == [
        (D(2027, 4, 8), BULKY),
        (D(2027, 4, 8), "Vegyes"),
        (D(2027, 10, 1), BULKY),
    ]


def _stkh_notice(section: str, extra: str = "") -> str:
    return (
        "Lomtalanítási tájékoztató\n2026.\nAcsád település közigazgatási területén az "
        f"éves lomtalanítás időpontja és formája:\n{section}\nLomtalanítás során "
        f"kihelyezhető hulladékok: lomhulladék.\n{extra}"
    )


@pytest.mark.parametrize(
    "section, day",
    [
        ("2026. július 27. - hétfő – közterületi (házhoz menő)", D(2026, 7, 27)),
        ("2026. június.05 (péntek) – gyűjtőpontos", D(2026, 6, 5)),
        ("2026. augusztus 13 - csütörtök – közterületi házhoz menő", D(2026, 8, 13)),
        ("2026. május 28. csütörtök (közterületi házhoz menő)", D(2026, 5, 28)),
        ("2026. árpilis. 10. (péntek) – gyűjtőpontos", D(2026, 4, 10)),
        ("2026 május 11. - közterületi (házhoz menő)", D(2026, 5, 11)),
    ],
)
def test_stkh_bulky_notice_gives_the_printed_day(section, day) -> None:
    from waste_collection_schedule.service.StkhBulky import bulky_day

    assert bulky_day(_stkh_notice(section)).date == day


def test_stkh_bulky_notice_describes_a_range_and_a_collection_point() -> None:
    from waste_collection_schedule.service.StkhBulky import bulky_day

    event = bulky_day(_stkh_notice("2026. május 4-5. – közterületi (házhoz menő)"))
    assert (event.date, event.description) == (D(2026, 5, 4), "2026. május 4-5.")
    event = bulky_day(
        _stkh_notice(
            "2026. május 27. (szerda) – gyűjtőpontos",
            "Gyűjtőpont helyszíne: Gencsapáti Alkotmány u. \nAz elszállítást megelőző "
            "gyűjtés időtartama: Önkormányzat helyben hirdeti ki",
        )
    )
    assert event.description == (
        "Gyűjtőpont: Gencsapáti Alkotmány u. "
        "(a leadás idejét az önkormányzat hirdeti ki)"
    )


@pytest.mark.parametrize(
    "section",
    [
        "2026. szeptember 5,12,19. – közterületi házhoz menő, körzetbeosztás szerint.",
        "2026. szeptember 16. Fertőszéplak sínektől a kastélyig 2026. szeptember 17. "
        "kastélytól Fertőendréd felé közterületi (házhoz menő)",
        "2026. május 26. kedd – 85. főúttól Fertőd felé 2026. május 27. szerda- 85. "
        "főúttól Csapod felé ( Közterületi házhoz menő )",
        "közterületi házhoz menő 2026. május 9. (szombat) - vasútvonaltól északra, "
        "Alsóberki városrészek",
    ],
)
def test_stkh_bulky_notice_has_no_day_where_it_differs_by_part(section) -> None:
    from waste_collection_schedule.service.StkhBulky import bulky_day

    assert bulky_day(_stkh_notice(section)) is None


@pytest.mark.parametrize(
    "section",
    [
        "2026. július 27. - kedd – közterületi (házhoz menő)",  # a Monday
        "2025. július 28. - hétfő – közterületi (házhoz menő)",  # title says 2026
        "Egyeztetés alatt",
    ],
)
def test_stkh_bulky_notice_that_is_not_understood_raises(section) -> None:
    from waste_collection_schedule.service.StkhBulky import bulky_day

    with pytest.raises(ValueError):
        bulky_day(_stkh_notice(section))


def test_stkh_links_the_main_notices_of_this_year_and_later() -> None:
    from waste_collection_schedule.service.StkhBulky import notice_links

    def anchor(caption: str, name: str) -> str:
        return f'<a data-caption="{caption}" href="https://stkh.hu/{name}.pdf">x</a>'

    main = "Lomtalanítási Tájékoztató – Fertőd, "
    page = SimpleNamespace(
        text=anchor(main + "2025", "lomtalanitas-2025")
        + anchor(main + "2026", "lomtalanitas-2026")
        + anchor(main + "2027", "lomtalanitas-2027")
        + anchor("Fertőd – Tőzeggyármajor", "lomtalanitas-fertod-tozeggyarmajor-2026")
    )
    with freeze_time("2026-06-01"):
        assert notice_links(page) == [
            "https://stkh.hu/lomtalanitas-2026.pdf",
            "https://stkh.hu/lomtalanitas-2027.pdf",
        ]
    with freeze_time("2028-01-02"):  # none current: the latest
        assert notice_links(page) == ["https://stkh.hu/lomtalanitas-2027.pdf"]
    assert notice_links(SimpleNamespace(text="")) == []


def test_stkh_broken_bulky_notice_keeps_the_calendar(caplog) -> None:
    from waste_collection_schedule.service.StkhBulky import WithNotices

    rows = [(D(2026, 1, 2), "Szelektív")]

    def calendar(responses, source):
        assert [r.url for r in responses] == ["https://stkh.hu/naptar.pdf"]
        return list(rows)

    responses = [
        SimpleNamespace(url="https://stkh.hu/naptar.pdf", content=b""),
        SimpleNamespace(
            url="https://stkh.hu/lomtalanitas-x-2026.pdf", content=b"<html>"
        ),
    ]
    assert WithNotices(calendar)(responses) == rows
    assert "No bulky waste day read" in caplog.text


_PELSO_LIST = """No Település Lom hulladék kihelyezés időpontja
1. Andocs március 25.
4.
Balatonboglár
I-es körzet május 3.
Balatonboglár II-es, III-as körzet és Szőlőskislak május 10.
Balatonfenyves
Nagyároktól Keletre és Imremajor szeptember 13.
Balatonfenyves
Nagyároktól Nyugatra szeptember 20.
Balatonlelle I-es körzet
Vasúttól Délre és Irmapuszta szeptember 27.
Balatonlelle II-es körzet
Vasúttól Északra és Rádpuszta október 4.
10. B.szemes (A település teljes területén!) május 17.
17. 2026. ÉVI LOMTALANÍTÁSI IDŐPONTOK
28. Kőröshegy szállítás napja 2026.10.31
Somogyvár február 15.
44. Tavaszi szállítás
"""


@pytest.mark.parametrize(
    "municipality, district, day",
    [
        ("Andocs", "", D(2026, 3, 25)),
        ("somogyvar", "", D(2026, 2, 15)),
        ("Balatonszemes", "", D(2026, 5, 17)),
        ("Kőröshegy", "", D(2026, 10, 31)),
        ("Balatonboglár", "Szőlőskislak", D(2026, 5, 10)),
        ("Balatonfenyves", "Imremajor", D(2026, 9, 13)),
        ("Balatonboglár", "", None),
        ("Balatonboglár", "Balatonboglár", None),
        ("Balatonfenyves", "Balatonfenyves", None),
        ("Balatonlelle", "Irmapuszta, Rádpuszta", None),
        ("Nagyberény", "", None),
    ],
)
def test_pelso_bulky_day_only_where_the_list_tells_it(
    municipality, district, day
) -> None:
    from waste_collection_schedule.service.PelsoBulky import bulky_day

    event = bulky_day(_PELSO_LIST, municipality, district)
    assert (event and event.date) == day


def test_pelso_bulky_list_without_a_title_gives_no_year() -> None:
    from waste_collection_schedule.service.PelsoBulky import bulky_day

    with pytest.raises(ValueError):
        bulky_day("1. Andocs március 25.", "Andocs")


def test_pelso_bulky_list_is_chosen_by_its_title() -> None:
    from waste_collection_schedule.service.PelsoBulky import list_links

    def card(title: str, url: str) -> str:
        return (
            f'<div><div><h3 class="package-title"><a>{title}</a></h3></div>'
            f'<a data-downloadurl="{url}">x</a></div>'
        )

    page = SimpleNamespace(
        text=card(
            "Balatonboglár lomtalanítás körzetek - 2026",
            "https://pelsokom.hu/download/balatonboglar-lomtalanitas/?wpdmdl=1",
        )
        + card(
            "Lomtalanítási időpontok - 2026. év",
            "https://pelsokom.hu/download/lomtalanitasi-idopontok/?wpdmdl=2&refresh=ab1",
        )
    )
    with freeze_time("2026-05-01"):
        assert list_links(page) == {
            "https://pelsokom.hu/download/lomtalanitasi-idopontok/?wpdmdl=2": 2026
        }
    assert list_links(None) == {}


def test_szelektiv_bulky_posts_of_this_month_and_later() -> None:
    from waste_collection_schedule.service.SzelektivBulky import post_links

    def anchor(slug: str, title: str) -> str:
        return f'<a href="https://szelektivkft.hu/hir/{slug}">{title}</a>'

    page = SimpleNamespace(
        text=anchor("nov", "Lomtalanítás – 2026. november")
        + anchor("szept", "Lomtalanítás – 2026. szeptember")
        + anchor(
            "tavasz", "2026. márciusi–áprilisi tájékoztatások: lomtalanítás és más"
        )
        + anchor("udvar", "Hulladékudvarok nyitvatartása – 2026. december")
    )
    base = "https://szelektivkft.hu/hir/"
    with freeze_time("2026-09-15"):
        assert post_links(page) == [base + "nov", base + "szept"]
    with freeze_time("2026-04-30"):
        assert post_links(page) == [base + "nov", base + "szept", base + "tavasz"]
    with freeze_time("2027-01-02"):
        assert post_links(page) == []
    assert post_links(None) == []


def test_szelektiv_bulky_days_are_those_of_the_whole_settlement() -> None:
    from waste_collection_schedule.service.SzelektivBulky import bulky_days

    rows = [
        ("2026. augusztus 31. Hétfő", "Csécse"),
        ("2026 szeptember 12. Szombat", "Petőfibánya"),
        ("2026. november 07. szombat", "Jászfényszaru"),
        ("2026. április 18., szombat", "Hévízgyörk"),
        ("2026. április 27., hétfő", "Hatvan I. körzet"),
        ("2026. május 2., hétfő", "Apc"),  # a Saturday
    ]
    post = SimpleNamespace(
        text="<table>"
        + "".join(f"<tr><td><p>{a}</p></td><td>{b}</td></tr>" for a, b in rows)
        + "</table>"
    )
    assert [e.date for e in bulky_days(post, "csecse")] == [D(2026, 8, 31)]
    assert [e.date for e in bulky_days(post, "Petőfibánya")] == [D(2026, 9, 12)]
    assert [e.date for e in bulky_days(post, "Hévízgyörk")] == [D(2026, 4, 18)]
    assert bulky_days(post, "Hatvan") == []
    assert bulky_days(post, "Apc") == []


def test_szeged_bulky_table_of_this_year_and_later() -> None:
    from waste_collection_schedule.service.SzegedBulky import settlement, table_days

    def table(year: int, *rows: tuple[str, str]) -> str:
        cells = "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in rows)
        return (
            f"<h3>{year}. évi közterületi lomtalanítás időpontjai</h3>"
            f"<table><tr><td>Település</td><td>Dátum</td></tr>{cells}</table>"
        )

    page = SimpleNamespace(
        text=table(2026, ("Klárafalva", "2026.04.18"), ("Kistelek", "2026.04.31"))
        + table(2025, ("Tompa", "2025.10.18"), ("Nagyér", "2025.10.31."))
    )
    with freeze_time("2026-01-02"):
        assert table_days(page) == [("Klárafalva", D(2026, 4, 18))]
    with freeze_time("2027-01-02"):
        assert table_days(page) == []
    assert settlement("x\n2027. évi hulladéknaptár - Kistelek\ny") == "Kistelek"
    assert settlement("2027. évi hulladéknaptár – Szeged (6721)") == "Szeged"


def test_bulky_days_to_choose_from_are_in_their_own_line() -> None:
    from waste_collection_schedule.service.HuBulkyDays import BULKY, bulky_days

    def read(line: str) -> Any:
        return bulky_days(
            "2027. évi hulladéknaptár\nLomtalanítás:\nBejelentkezés: 2027. február 01. "
            f"napjától\nHulladékudvarok:\nLomtalanítás napja: {line}\n"
            "Bejelentkezési információk: example.com\n2027. május 1.\n"
        )

    choice = "Több nap közül választható, előzetes bejelentkezés szükséges"
    days = "2027. március 12. vagy 2027. szeptember 3.,\n(előre egyeztetett időpontban)"
    assert read(days) == [
        (D(2027, 3, 12), BULKY, None, choice),
        (D(2027, 9, 3), BULKY, None, choice),
    ]
    assert read("A további oldalakon") is None


def test_bulky_days_below_the_next_heading_and_by_district() -> None:
    from waste_collection_schedule.service.HuBulkyDays import bulky_days

    swapped = (
        "2027. évi hulladéknaptár\nLomtalanítás:\nHulladékudvarok:\n"
        "2027. 03. 17. és 2027. 10. 02.\nA hulladékudvarainkban\n"
    )
    days = [event.date for event in bulky_days(swapped) or []]
    assert days == [D(2027, 3, 17), D(2027, 10, 2)]
    note = "Kérem vegyék figyelembe az érvényes körzetbeosztást!"
    assert bulky_days(_bulky_text("2027.03.13. és 03.20.") + note) is None


# ---------------------------------------------------------------------------
# Hungarian bulky waste days of one district or street
# ---------------------------------------------------------------------------


def _layout(lines, boxes=()):
    """A PdfWordLayoutParser stand-in: (x, y, text) lines and (x0, y0, x1, y1)."""
    layout = SimpleNamespace(
        lines=[SimpleNamespace(page=0, x=x, y=y, text=t) for x, y, t in lines],
        vectors=[
            SimpleNamespace(page=0, x0=a, y0=b, x1=c, y1=d) for a, b, c, d in boxes
        ],
    )
    return lambda *_args, **_kwargs: lambda *_call: [layout]


def _sides(street: str, *blocks: tuple[datetime.date, str]):
    from waste_collection_schedule.service import HuBulkyStreets as streets

    listed = streets.Listed(
        [(frozenset({day}), streets.street_entries(text)) for day, text in blocks]
    )
    found = streets.days_of(listed, street, None)
    return sorted(found) if found else None


def test_hu_street_lists_give_only_a_certain_day() -> None:
    north = (D(2027, 9, 4), "Ady Endre utca (teljes hossza) Árpád utca")
    south = (D(2027, 9, 11), "Bartók Bélautca, Dózsa György út (páros oldal)")
    assert _sides("Ady Endre utca", north, south) == [D(2027, 9, 4)]
    assert _sides("Bartók Béla utca", north, south) == [D(2027, 9, 11)]
    assert _sides("Dózsa György út", north, south) is None  # split by side
    assert _sides("Nincs utca", north, south) is None


def test_hu_abbreviated_street_names_are_spelled_out() -> None:
    from waste_collection_schedule.service import HuBulkyStreets as streets

    def day(street: str):
        blocks = [
            (
                frozenset({D(2026, 10, 3)}),
                streets.street_entries("Kiss J u., Bem J. u."),
            ),
            (
                frozenset({D(2026, 10, 9)}),
                streets.street_entries("Petőfi u., Petőfi S. u. 56-82."),
            ),
        ]
        found = streets.listed_days(blocks, street)
        return sorted(found) if found else None

    assert day("Kiss János utca") == day("Bem József utca") == [D(2026, 10, 3)]
    assert day("Kiss Ernő utca") is None
    assert day("Petőfi Sándor utca") is None  # split by house numbers


def test_tappe_bulky_districts_must_agree_with_the_front_page() -> None:
    from waste_collection_schedule.service.HuBulkyStreets import lom_districts

    text = (
        "2027. évi hulladéknaptár - Berettyóújfalu\n"
        "2027. 09. 04. Lom1\n"
        "Lom1 körzet, 2027. 09. 04.: Árpád utca, Bocskai utca.\n"
        "Szolgáltató: TAPPE\n"
    )
    listed = lom_districts(None, text, [])
    assert listed is not None
    assert [days for days, _streets in listed.blocks] == [frozenset({D(2027, 9, 4)})]
    assert lom_districts(None, text.replace("09. 04. Lom1", "09. 11. Lom1"), []) is None


def test_tappe_bulky_days_of_the_mixed_waste_districts() -> None:
    from waste_collection_schedule.service.HuBulkyStreets import mixed_districts

    text = (
        "2027. évi hulladéknaptár - Gyomaendrőd\n"
        "Lomtalanítás: K1, K2: 2027. 04. 17. és 2027. 10. 09. Hulladékudvar\n"
        "K1 – Hétfő: Akác utca, Fő út 1-99.\n"
        "Szolgáltató: TAPPE\n"
        "K2 – Kedd: Alma utca.\n"
        "Szolgáltató: TAPPE\n"
    )
    listed = mixed_districts(None, text, [])
    assert listed is not None
    assert listed.districts["K2"] == {D(2027, 4, 17), D(2027, 10, 9)}
    assert len(listed.blocks) == 2


def test_tappe_bekes_sides_of_the_canal() -> None:
    from waste_collection_schedule.service.HuBulkyStreets import canal_sides, days_of

    calendar = (
        "2027. évi hulladéknaptár - Békés\n"
        "2027. március 13-án az Élővíz-csatornától nyugatra, "
        "2027. március 20-án az Élővíz-csatornától keletre"
    )
    street_list = (
        "I. körzet - Élővíz csatornától nyugatra\nAdy Endre utca\n"
        "II. körzet - Élővíz csatornától keletre\nAkácfa utca\n"
    )
    listed = canal_sides(None, calendar, [street_list])
    assert listed is not None
    assert days_of(listed, "Akácfa utca", None) == {D(2027, 3, 20)}
    assert canal_sides(None, calendar, []) is None


def test_viridis_bulky_days_of_the_part_of_the_town(monkeypatch) -> None:
    from waste_collection_schedule.service import HuBulkyStreets as streets

    rows = [
        (50, 300, "DÉLI városrész: 2026. február 27. és október 9."),
        (50, 280, "HÓKAMALOM puszta:"),
        (200, 281, "2026. március 13. és november 6."),
    ]
    monkeypatch.setattr(streets.parsers, "PdfWordLayoutParser", _layout(rows))
    listed = streets.part_rows(None, "2026. évi hulladéknaptár", [])
    assert listed is not None
    assert listed.districts["DÉLI VÁROSRÉSZ"] == {D(2026, 2, 27), D(2026, 10, 9)}
    assert listed.districts["HÓKAMALOM"] == {D(2026, 3, 13), D(2026, 11, 6)}
    assert streets.part_rows(None, "2027. évi hulladéknaptár", []) is None


def test_eak_bulky_cell_beside_the_streets_of_a_district(monkeypatch) -> None:
    from waste_collection_schedule.service import HuBulkyStreets as streets

    lines = [
        (100, 500, "Körzet / utca"),
        (220, 500, "Vegyes"),
        (450, 500, "Lomtalanítás"),
        (100, 470, "I. körzet"),
        (100, 455, "Ady Endre u. – Árpád u."),
        (450, 462, "03.09."),
        (450, 450, "06.22."),
    ]
    boxes = [(40, 440, 180, 480), (420, 440, 500, 480)]
    monkeypatch.setattr(streets.parsers, "PdfWordLayoutParser", _layout(lines, boxes))
    text = "2027. évi hulladéknaptár\nKörzet / utca"
    listed = streets.column_lists(None, text, [])
    assert listed is not None
    assert streets.days_of(listed, "Árpád u.", None) == {
        D(2027, 3, 9),
        D(2027, 6, 22),
    }
    # A street line outside every district's cell: nothing is read.
    lines.append((100, 300, "Bem u."))
    monkeypatch.setattr(streets.parsers, "PdfWordLayoutParser", _layout(lines, boxes))
    assert streets.column_lists(None, text, []) is None


def test_szelektiv_street_picks_the_district_column(monkeypatch) -> None:
    from waste_collection_schedule.service import HuBulkyStreets as streets
    from waste_collection_schedule.service.SzelektivBulky import bulky_days

    lines = [
        (100, 500, "1. körzet"),
        (300, 500, "2. körzet"),
        (100, 480, "Alma utca"),
        (300, 480, "Ady Endre utca"),
        (100, 460, "Kossuth tér"),
        (300, 460, "Kossuth tér"),
    ]
    monkeypatch.setattr(streets.parsers, "PdfWordLayoutParser", _layout(lines))
    assert streets.district_of(None, "Ady Endre utca") == 2
    assert streets.district_of(None, "Kossuth tér") is None  # in both

    post = SimpleNamespace(
        text="<table><tr><td>2026. május 2., szombat</td>"
        "<td>Hatvan II. körzet</td></tr></table>"
    )
    assert [e.date for e in bulky_days(post, "Hatvan", 2)] == [D(2026, 5, 2)]
    assert bulky_days(post, "Hatvan", 3) == []
    assert bulky_days(post, "Hatvan") == []


def test_street_bulky_wrapper_adds_only_to_the_calendar(monkeypatch) -> None:
    from waste_collection_schedule.service import HuBulkyStreets as streets
    from waste_collection_schedule.service.ICS import IcsEvent

    day = frozenset({D(2027, 5, 4)})

    def reader(*_args):
        return streets.Listed([], {"K1": day})

    monkeypatch.setattr(streets.parsers, "is_pdf", lambda _item: True)
    events = [IcsEvent(D(2027, 1, 4), "Vegyes")]
    parser = streets.WithStreetBulkyDays(
        lambda *_args: list(events), (reader,), district="district"
    )
    parser.text = lambda *_args: "Lomtalanítás"
    response = SimpleNamespace(url="x.pdf")

    def days(**params):
        found = parser(response, SimpleNamespace(params=params))
        assert found[0] == events[0]
        return [e.date for e in found[1:]]

    assert days(district="K1") == [D(2027, 5, 4)]
    assert days(district="K2") == []
    assert days() == []


def test_link_list_leaves_out_an_optional_document(monkeypatch) -> None:
    from waste_collection_schedule.service import HuChangeNotice as notices

    def request(url, params=None, optional=False):
        def fetch(_source):
            if url == "gone":
                assert optional
                return None
            return url

        return fetch

    monkeypatch.setattr(notices.retrievers, "Request", request)
    retriever = notices.LinkListRetriever(
        prepare=lambda source: None,
        targets=lambda source, context: [1],
        links=lambda source, *_: [("calendar", None), ("gone", None)],
        unlisted=lambda source: ValueError(),
        optional=("gone",),
    )
    assert retriever(SimpleNamespace(params={})) == ["calendar"]


def test_pelso_street_picks_the_district_of_the_day() -> None:
    from waste_collection_schedule.service.PelsoBulky import bulky_day, street_zone

    table = (
        "1. Ady Endre I.-II. 2. Akácfa III. 3. Petőfi S. I. "
        "Lomtalanítási körzetek Balatonkeresztúron"
    )
    assert street_zone(table, "Akácfa utca") == "III"
    assert street_zone(table, "Petőfi Sándor utca") == "I"
    assert street_zone(table, "Ady Endre utca") is None  # in both
    with pytest.raises(ValueError, match="missing"):
        street_zone("1. Ady Endre I. 3. Akácfa III.", "Akácfa")

    days = (
        "2026. évi lomtalanítási időpontok\n"
        "Balatonkeresztúr I-es körzet március 29.\n"
        "Balatonkeresztúr III-as körzet május 3.\n"
    )
    found = bulky_day(days, "Balatonkeresztúr", "", "III")
    assert found is not None and found.date == D(2026, 5, 3)
    assert bulky_day(days, "Balatonkeresztúr", "", None) is None


def test_pelso_street_uses_the_district_table_of_the_lists_own_year() -> None:
    from waste_collection_schedule.service.ICS import IcsEvent
    from waste_collection_schedule.service.PelsoBulky import WithBulkyList

    def document(name: str, year: int, text: str) -> Any:
        url = f"https://pelsokom.hu/download/{name}"
        return SimpleNamespace(url=url, bulky_year=year, text=text)

    def days(year: int) -> Any:
        text = (
            f"{year}. évi lomtalanítási időpontok "
            "Balatonlelle I-es körzet március 7. Balatonlelle II-es körzet május 9."
        )
        return document("lomtalanitasi-idopontok", year, text)

    def table(year: int, zone: str) -> Any:
        name = "balatonlelle-lomtalanitas-korzetek"
        return document(name, year, f"1. Akácfa u. {zone}. 2. Fő u. I.")

    parser = WithBulkyList(lambda _items, _source: [IcsEvent(D(2026, 1, 1), "x")])
    parser.text = lambda item, _source: item.text
    source = SimpleNamespace(
        params={"municipality": "Balatonlelle", "street": "Akácfa utca"}
    )

    def read(*documents: Any) -> list[datetime.date]:
        return [event.date for event in parser(list(documents), source)][1:]

    both = [days(2026), days(2027), table(2026, "I"), table(2027, "II")]
    assert read(*both) == [D(2026, 3, 7), D(2027, 5, 9)]
    # A year without its table has no day, whatever the other year's says.
    assert read(*both[:3]) == [D(2026, 3, 7)]


def test_stkh_district_lists_by_street(monkeypatch) -> None:
    from waste_collection_schedule.service import StkhBulky as bulky

    notice = (
        "Lomtalanítás időpontja és formája: 2026. október 2., 3.; november 7. – "
        "közterületi (házhoz menő) körzetbeosztás szerint Lomtalanítás során"
    )
    days = bulky.announced_days(notice)
    assert days == {D(2026, 10, 2), D(2026, 10, 3), D(2026, 11, 7)}
    text = (
        "Kőszeg Város 2026. évi lomtalanításának körzetbeosztása\n1.körzet\n"
        "Október 2.\nAlsó krt., Téglás köz\nOktóber 3.\nBem J. u., Téglás köz\n"
        "November 7.\nÁrpád tér\nA lom hulladékokat"
    )
    blocks = bulky.district_blocks(text, [], 2026)

    def day(street: str, announced=days):
        found = bulky.street_day(blocks, announced, street)
        return found.date if found else None

    assert day("Bem József u.") == D(2026, 10, 3)
    assert day("Árpád tér") == D(2026, 11, 7)
    assert day("Téglás köz") is None  # under two days
    assert day("Árpád tér", days | {D(2026, 11, 14)}) is None  # a list is missing
    with pytest.raises(ValueError, match="another year"):
        bulky.district_blocks(text, [], 2027)


def test_stkh_district_columns() -> None:
    from waste_collection_schedule.service import StkhBulky as bulky

    lines = [
        SimpleNamespace(page=0, x=x, y=y, text=t)
        for x, y, t in (
            (60, 784, "1.KÖRZET"),
            (200, 784, "2.KÖRZET"),
            (75, 770, "Aranyeső utca"),
            (205, 770, "Árvalányhaj u."),
            (436, 770, "1-es körzet"),
        )
    ]
    text = "1-es körzet 2026.10.03 2-es körzet 2026.10.10"
    blocks = bulky.district_blocks(text, lines, 2026)
    found = bulky.street_day(
        blocks, {D(2026, 10, 3), D(2026, 10, 10)}, "Árvalányhaj u."
    )
    assert found is not None and found.date == D(2026, 10, 10)
