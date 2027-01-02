"""Bulky waste days of NHSZ Szolnok, SZOVA and MOHU agglomeration (offline)."""

import datetime
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(
    0,
    str(
        Path(__file__).resolve().parents[1]
        / "custom_components"
        / "waste_collection_schedule"
    ),
)

from waste_collection_schedule.service import HuBulkyPages as bulky


def _page(html, url="https://example.hu/x/"):
    return SimpleNamespace(
        url=url, text=html, content=html.encode(), encoding="utf-8", request=None
    )


def _nhsz(body, title="Lomtalanítás – Zagyvarékas", town="Zagyvarékas"):
    html = (
        f'<h1 class="entry-title">{title}</h1><div class="entry-content">{body}</div>'
    )
    return [e.date for e in bulky.nhsz_days(_page(html), municipality=town)]


def _block(days):
    return f"<h3>LOMTALANÍTÁS IDŐPONTJA:</h3><p>{days}</p><p>Tájékoztatjuk</p>"


def test_nhsz_two_days():
    body = _block(
        "Tavaszi lomtalanítás: 2026. április 18. (szombat)<br>"
        "Őszi lomtalanítás: 2026. október 17. (szombat)"
    )
    assert _nhsz(body) == [datetime.date(2026, 4, 18), datetime.date(2026, 10, 17)]


@pytest.mark.parametrize(
    "body",
    [
        "<p>A lomtalanítás megrendelhető.</p>",
        # parts of the settlement, which the page does not name
        _block("2026. október 6. (kedd) 2026. október 8. (csütörtök)"),
    ],
)
def test_nhsz_no_common_day(body):
    assert _nhsz(body) == []


@pytest.mark.parametrize(
    "days",
    ["2026. április 18. (hétfő)", "április 18.", "2026. április 18. az I. körzet"],
)
def test_nhsz_unreadable_days(days):
    with pytest.raises(ValueError):
        _nhsz(_block(days))


def test_nhsz_page_of_another_settlement():
    with pytest.raises(ValueError):
        _nhsz(_block("2026. április 18."), town="Abony")


def test_nhsz_link_taken_from_the_menu():
    menu = _page('<a href="/a-b/hulladekgazdalkodas/lomtalanitas/">Lom</a>')
    assert bulky.nhsz_page_link(menu, "A B") == [
        "https://example.hu/a-b/hulladekgazdalkodas/lomtalanitas/"
    ]
    assert bulky.nhsz_page_link(menu, "Szolnok") == []
    assert bulky.nhsz_page_link(_page("<p></p>"), "A B") == []


_LIST = """Közterületi lomtalanítás helyszínei
2026. május 6. (szerda) Angolkert u.; Bakó József utca,
2026. május 14. (csütörtök) Bartók Béla körút 33. 38. és 40. társasházak; Fő tér
2026. május 15. (péntek) Fő tér
Gyűjtőpontos lomtalanítás Krúdy Gyula utca"""


@pytest.mark.parametrize(
    "street, number, day",
    [
        ("Angolkert utca", None, 6),
        ("Bartók Béla krt.", "33.", 14),
        ("Bartók Béla körút", "34", None),
        ("Bartók Béla körút", None, None),
        ("Fő tér", None, None),  # listed under two days
        ("Krúdy Gyula utca", None, None),  # collection points
    ],
)
def test_szova_day(street, number, day):
    expected = [datetime.date(2026, 5, day)] if day else []
    assert [e.date for e in bulky.szova_day(_LIST, street, number)] == expected


def test_szova_wrong_weekday():
    with pytest.raises(ValueError):
        bulky.szova_day(_LIST.replace("(szerda)", "(kedd)"), "Fő tér")


_MOHU = (
    "Pusztazámor Község területén a soron következő évi rendes („kipakolós”) "
    "lomtalanítás időpontja: 2026. május 20. (szerda)"
)


def test_mohu_day():
    assert [e.date for e in bulky.mohu_day(_MOHU, "Pusztazámor", 2026)] == [
        datetime.date(2026, 5, 20)
    ]
    assert bulky.mohu_day(_MOHU, "Fót", 2026) == []
    with pytest.raises(ValueError):
        bulky.mohu_day(_MOHU, "Pusztazámor", 2027)


def test_mohu_next_year_page_is_picked_up():
    home = _page(
        '<a href="/lakossagi-lomtalanitas-2026-agglomeracio.html">a</a>'
        '<a href="/lakossagi-lomtalanitas-2027-agglomeracio.html">b</a>'
    )
    links = bulky._mohu_page_link(home)
    assert "https://example.hu/lakossagi-lomtalanitas-2027-agglomeracio.html" in links


def test_bulky_day_alone_is_no_schedule():
    parser = bulky.WithBulkyPages(
        lambda responses, source=None: [],
        is_bulky=lambda url: True,
        days=lambda response, **_: pytest.fail("read without a calendar"),
    )
    assert parser([_page("")]) == []
