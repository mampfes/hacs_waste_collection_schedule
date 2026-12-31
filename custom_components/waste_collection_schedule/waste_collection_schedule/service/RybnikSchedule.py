"""Pipeline components for the PDF schedules EKO Sp. z o.o. publishes for Rybnik.

Two layouts, both drawn with ruling lines and read as the grids of
:mod:`...service.PdfRuledTable`:

* a district PDF (residential or commercial): one block per zone (Rejon), each
  under its own header row, with a row per round, a column per month, the days
  of that month in each cell (``-`` for a season without collection) and, for
  residential properties, a last column with the bulky-waste dates. The zone
  name and the bulky dates are merged cells spanning the block, so their lines
  land in whichever rows they are printed next to.
* the city-wide multifamily PDF: a table whose cells hold weekday rules ("środa
  tydzień nieparzysty") rather than dates. The rules are expanded over the year
  with the core recurrence helpers.

:class:`RybnikScheduleReader` reads the layout the configured property type
needs, yielding ``(date, label)`` rows for an ``ICSTransformer``. The PDFs are
linked from one page per year; :func:`schedule_link` picks the right one. The
district registry (slug, zones, aliases) is passed in by the source: it is
needed while fetching, so it cannot live in a build-time YAML.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any, NamedTuple

from waste_collection_schedule import (
    date_parsers,
    lookups,
    preprocessors,
    recurrence,
    response_shape,
)
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequired,
)
from waste_collection_schedule.service.PdfRuledTable import (
    merge_split_rows,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from waste_collection_schedule.base_source import BaseSource
    from waste_collection_schedule.service.PdfRuledTable import RuledTables

_MULTIFAMILY_TYPES = (
    "ZMIESZANE",
    "PLASTIK",
    "PAPIER",
    "SZKŁO",
    "WIELKOGABARYTY",
    "BIO",
)

_WEEKDAYS_PL = {
    "poniedzialek": 0,
    "wtorek": 1,
    "sroda": 2,
    "czwartek": 3,
    "piatek": 4,
    "sobota": 5,
    "niedziela": 6,
}

_ZONE_ROUNDS = ("ZMIESZANE", "SEGREGOWANE", "BIODEGRADOWALNE")
# The winter-only ash round is part of a zone's table but not surfaced.
_ASH_ROUND = "POPIOŁY/ŻUŻEL"
_DATE_RE = re.compile(r"\d{2}\.\d{2}\.\d{4}")
_YEAR_RE = re.compile(r"\b(?:na rok|w roku)\s+(20\d\d)")
_parse_dmy = date_parsers.for_format("%d.%m.%Y")


# --- the yearly index page ------------------------------------------------


def schedule_link(
    links: Iterable[str], year: int, *, slug: str, commercial: bool
) -> str | None:
    """The link to one district's PDF for ``year``, or None when not listed.

    The folder and the file names change from year to year
    ("zamieszkale2026_Ligota_2026.pdf", "Ligota-Ligocka_Kuznia_2027.pdf"); what
    stays is the first district of the group, the "firmy" marker of the
    commercial edition and the year at the end.
    """
    first = re.split(r"[_-]", slug)[0]
    pattern = re.compile(
        rf"(?:(?:zamieszkale|firmy){year}_|Rybnik-)?{re.escape(first)}(?![a-z])"
        rf".*_{year}\.pdf",
        re.IGNORECASE,
    )
    for link in links:
        name = link.rsplit("/", 1)[-1]
        if pattern.fullmatch(name) and ("firmy" in name.lower()) == commercial:
            return link
    return None


# --- residential / commercial tables --------------------------------------


def _year_of(text: str) -> int:
    match = _YEAR_RE.search(text)
    response_shape.expect(
        match is not None,
        source_name="rybnik_pl",
        detail="no year in the PDF title",
        raw=text[:300],
    )
    assert match is not None
    return int(match.group(1))


class _Block(NamedTuple):
    zone: str
    rounds: dict[str, list[str]]
    bulky: list[str]


def _blocks(grids: list[list[list[str]]]) -> list[_Block]:
    """One block per zone: the round rows below each "Rejon | Typ odpadu" header."""
    blocks: list[_Block] = []
    for grid in grids:
        rows: list[list[str]] | None = None
        groups: list[list[list[str]]] = []
        for cols in grid:
            if cols[0] == "Rejon":
                rows = []
                groups.append(rows)
            elif rows is not None and cols[1] in (*_ZONE_ROUNDS, _ASH_ROUND):
                rows.append(cols)
        for group in groups:
            blocks.append(
                _Block(
                    zone=" ".join(cols[0] for cols in group if cols[0]),
                    rounds={
                        cols[1]: cols[2:14] for cols in group if cols[1] in _ZONE_ROUNDS
                    },
                    bulky=[
                        found
                        for cols in group
                        for cell in cols[14:]
                        for found in _DATE_RE.findall(cell)
                    ],
                )
            )
    return blocks


def zone_rows(
    text: str,
    grids: list[list[list[str]]],
    zones: list[str],
    aliases: dict[str, list[str]],
    sub_district: str,
) -> list[tuple[date, str]]:
    """``(date, label)`` rows of the zones of a district PDF (all, or one)."""
    year = _year_of(text)
    blocks = _blocks(grids)
    response_shape.expect(
        bool(blocks) and all(len(b.rounds) == len(_ZONE_ROUNDS) for b in blocks),
        source_name="rybnik_pl",
        detail="no complete zone tables in the district PDF",
        raw=text[:300],
    )
    names = {
        lookups.normalize_loose(name): zone
        for zone in zones
        for name in (zone, *aliases.get(zone, []))
    }
    wanted = lookups.normalize_loose(sub_district) if sub_district else ""
    wanted = lookups.normalize_loose(names.get(wanted, wanted))
    rows: list[tuple[date, str]] = []
    printed: list[str] = []
    for block in blocks:
        zone = names.get(lookups.normalize_loose(block.zone), block.zone)
        printed.append(zone)
        if wanted and lookups.normalize_loose(zone) != wanted:
            continue
        for key, months in block.rounds.items():
            for month, cell in enumerate(months, start=1):
                for day in re.findall(r"\d+", cell):
                    try:
                        rows.append((date(year, month, int(day)), key))
                    except ValueError:
                        continue
        rows.extend((_parse_dmy(d), "GABARYTY") for d in block.bulky)
    if wanted and not rows:
        raise SourceArgumentNotFoundWithSuggestions(
            "sub_district", sub_district, printed
        )
    return rows


# --- multifamily rules ------------------------------------------------------


def _rows_of(
    grid: list[list[str]], types: tuple[str, ...]
) -> list[tuple[str, list[str], dict[str, str]]]:
    """``(area, streets, {round: rule})`` rows of one multifamily table."""
    header = None
    columns: dict[int, str] = {}
    for r, cols in enumerate(grid):
        found = {
            c: key
            for c, cell in enumerate(cols)
            for key in types
            if lookups.normalize_loose(cell) == lookups.normalize_loose(key)
        }
        if "ZMIESZANE" in found.values():
            header, columns = r, found
            break
    if header is None:
        return []
    area_col, street_col = 0, 1
    for r in range(header + 1):
        for c, cell in enumerate(grid[r]):
            if lookups.normalize_loose(cell) == "dzielnica":
                area_col = c
            elif lookups.normalize_loose(cell) == "ulice":
                street_col = c
    out = []
    for cols in merge_split_rows(grid[header + 1 :], (area_col, street_col)):
        if not cols[area_col]:
            continue
        streets = [s.strip() for s in cols[street_col].split(",") if s.strip()]
        out.append(
            (
                cols[area_col],
                streets,
                {k: cols[c] for c, k in columns.items() if cols[c]},
            )
        )
    return out


_STREET_PREFIX_RE = re.compile(r"^(?:ul|gen|ks|pl|plac|św|sw|kap|os)\.?\s+", re.I)


def _street_keys(name: str) -> set[str]:
    return {
        lookups.normalize_loose(name),
        lookups.normalize_loose(_STREET_PREFIX_RE.sub("", name)),
    }


def select_row(
    rows: list[tuple[str, list[str], dict[str, str]]], street_name: str, area: str
) -> tuple[str, list[str], dict[str, str]]:
    """The row for a street (and area where the street is listed for several)."""
    candidates = rows
    if area:
        candidates = [
            r
            for r in candidates
            if lookups.normalize_loose(r[0]) == lookups.normalize_loose(area)
        ]
        if not candidates:
            raise SourceArgumentNotFoundWithSuggestions(
                "sub_district", area, sorted({r[0] for r in rows})
            )
    if street_name:
        key = lookups.normalize_loose(
            re.sub(r"^\s*ul\.?\s+", "", street_name, flags=re.I)
        )
        matched = [r for r in candidates if any(key in _street_keys(s) for s in r[1])]
        if not matched:
            raise SourceArgumentNotFoundWithSuggestions(
                "street", street_name, sorted({s for r in candidates for s in r[1]})
            )
        candidates = matched
    if len({tuple(sorted(r[2].items())) for r in candidates}) > 1:
        if street_name and not area:
            raise SourceArgAmbiguousWithSuggestions(
                "sub_district", area, sorted({r[0] for r in candidates})
            )
        raise SourceArgAmbiguousWithSuggestions(
            "street", street_name, sorted({s for r in candidates for s in r[1]})
        )
    return candidates[0]


def parse_rule(text: str) -> tuple[set[int], str | None]:
    """Weekdays and ISO-week parity ("even"/"odd"/None) of 'środa tydzień parzysty'."""
    weekdays: set[int] = set()
    parity: str | None = None
    for token in re.split(r"[\s,;]+", text):
        word = lookups.normalize_loose(token)
        if not word or word in ("tydzien", "i"):
            continue
        if word in _WEEKDAYS_PL:
            weekdays.add(_WEEKDAYS_PL[word])
        elif word == "parzysty":
            parity = "even"
        elif word == "nieparzysty":
            parity = "odd"
        else:
            raise ValueError(f"Unknown token {token!r} in rule {text!r}")
    if not weekdays:
        raise ValueError(f"No weekday found in rule {text!r}")
    return weekdays, parity


def _first_weekday(year: int, weekday: int) -> date:
    jan1 = date(year, 1, 1)
    return jan1 + timedelta(days=(weekday - jan1.weekday()) % 7)


def _schedules(record: tuple[int, dict[str, str]], _source: Any = None):
    year, rules = record
    for key, rule in rules.items():
        try:
            weekdays, parity = parse_rule(rule)
        except ValueError:
            continue
        for weekday in sorted(weekdays):
            yield preprocessors.Schedule(
                key,
                _first_weekday(year, weekday),
                recurrence.WEEKLY,
                until=date(year, 12, 31),
                not_before=date(year, 1, 1),
                iso_week_parity=parity,  # type: ignore[arg-type]
            )


class RybnikScheduleReader:
    """Turn one schedule PDF's ruled tables into ``(date, label)`` rows.

    Args:
        districts: ``{district: {"zones": [...], "zone_aliases": {...}}}``.
        multifamily_types: the column headings of the multifamily table.
    """

    def __init__(
        self,
        districts: Mapping[str, Mapping[str, Any]],
        multifamily_types: Iterable[str] = _MULTIFAMILY_TYPES,
    ):
        self.districts = districts
        self.multifamily_types = tuple(multifamily_types)

    def __call__(
        self, document: RuledTables, source: BaseSource
    ) -> list[tuple[date, str]]:
        params = source.params
        if params["property_type"] == "multifamily":
            return self._multifamily(document, params)
        cfg = lookups.resolve(self.districts, params["district"], argument="district")
        return zone_rows(
            document.text,
            document.grids,
            cfg["zones"],
            cfg.get("zone_aliases", {}),
            (params["sub_district"] or "").strip(),
        )

    def _multifamily(
        self, document: RuledTables, params: Mapping[str, Any]
    ) -> list[tuple[date, str]]:
        street_name = (params["street"] or "").strip()
        area = (params["sub_district"] or "").strip()
        if not street_name and not area:
            raise SourceArgumentRequired(
                "street", "street is required for property_type 'multifamily'"
            )
        rows = [
            row
            for grid in document.grids
            for row in _rows_of(grid, self.multifamily_types)
        ]
        response_shape.expect(
            bool(rows),
            source_name="rybnik_pl",
            detail="no rows in the multifamily table",
            raw=document.text[:300],
        )
        _, _, rules = select_row(rows, street_name, area)
        year = _year_of(document.text)
        return list(preprocessors.RecurrenceExpander(_schedules)([(year, rules)]))
