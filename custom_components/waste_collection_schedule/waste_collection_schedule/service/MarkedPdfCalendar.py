"""Read dated month grids with coloured cells, rings, or day numerals."""

from __future__ import annotations

import datetime
import re
import statistics
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from io import BytesIO
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from waste_collection_schedule.parsers import Parser

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource


def _normal(value: str) -> str:
    return " ".join(
        "".join(
            c
            for c in unicodedata.normalize("NFKD", value)
            if not unicodedata.combining(c)
        )
        .upper()
        .split()
    )


def _rgb(value: Any) -> tuple[float, float, float] | None:
    if isinstance(value, (int, float)):
        return float(value), float(value), float(value)
    if not isinstance(value, (tuple, list)) or not all(
        isinstance(n, (int, float)) for n in value
    ):
        return None
    if len(value) == 1:
        return float(value[0]), float(value[0]), float(value[0])
    if len(value) == 3:
        return float(value[0]), float(value[1]), float(value[2])
    if len(value) == 4:
        c, m, y, k = value
        return (1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)
    return None


@dataclass(frozen=True)
class _Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    color: Any

    @property
    def x(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def y(self) -> float:
        return (self.y0 + self.y1) / 2


def _walk(item):
    yield item
    if hasattr(item, "__iter__"):
        for child in item:
            yield from _walk(child)


def _words(line):
    from pdfminer.layout import LTChar

    pending = []

    def flush():
        if not pending:
            return None
        word = _Word(
            "".join(c.get_text() for c in pending),
            min(c.x0 for c in pending),
            min(c.y0 for c in pending),
            max(c.x1 for c in pending),
            max(c.y1 for c in pending),
            pending[0].graphicstate.ncolor,
        )
        pending.clear()
        return word

    for child in line:
        if not isinstance(child, LTChar) or child.get_text().isspace():
            word = flush()
            if word is not None:
                yield word
        else:
            if pending and child.x0 - pending[-1].x1 > max(child.width, 1) * 0.8:
                word = flush()
                if word is not None:
                    yield word
            pending.append(child)
    word = flush()
    if word is not None:
        yield word


def _rows(words: Sequence[_Word], tolerance: float = 5) -> list[list[_Word]]:
    rows: list[list[_Word]] = []
    for word in sorted(words, key=lambda w: -w.y):
        if not rows or abs(word.y - statistics.mean(w.y for w in rows[-1])) > tolerance:
            rows.append([])
        rows[-1].append(word)
    return rows


def _outline(shape) -> list[tuple[float, float]] | None:
    """Approximate a single, solid path; compound rings cannot hide its centre."""
    path = getattr(shape, "original_path", None)
    if not path:
        return [
            (shape.x0, shape.y0),
            (shape.x1, shape.y0),
            (shape.x1, shape.y1),
            (shape.x0, shape.y1),
        ]
    if sum(part[0] == "m" for part in path) != 1:
        return None
    points = []
    current = None
    for part in path:
        if part[0] in ("m", "l"):
            current = part[1]
            points.append(current)
        elif part[0] == "c" and current is not None:
            a, b, end = part[1:]
            start = current
            for index in range(1, 17):
                t = index / 16
                points.append(
                    tuple(
                        (1 - t) ** 3 * start[axis]
                        + 3 * (1 - t) ** 2 * t * a[axis]
                        + 3 * (1 - t) * t * t * b[axis]
                        + t**3 * end[axis]
                        for axis in (0, 1)
                    )
                )
            current = end
    return points


def _covered(earlier, later) -> bool:
    """Later solid fills hide earlier markers only if their whole path fits."""
    if not later.fill or not (
        later.x0 <= earlier.x0 + 0.1
        and later.y0 <= earlier.y0 + 0.1
        and later.x1 >= earlier.x1 - 0.1
        and later.y1 >= earlier.y1 - 0.1
    ):
        return False
    outer, inner = _outline(later), _outline(earlier)
    if not outer or not inner:
        return False
    from waste_collection_schedule.service.ArcGis import point_in_polygon

    def inside(point):
        x, y = point
        for a, b in zip(outer, outer[1:] + outer[:1], strict=True):
            dx, dy = b[0] - a[0], b[1] - a[1]
            t = (
                max(
                    0, min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy))
                )
                if dx or dy
                else 0
            )
            if (x - a[0] - t * dx) ** 2 + (y - a[1] - t * dy) ** 2 <= 0.15**2:
                return True
        return point_in_polygon(x, y, outer)

    return all(inside(point) for point in inner)


class MarkedPdfCalendarParser(Parser[list[dict[str, Any]]]):
    """Read dates from printed month/weekday/day grids, with no inferred cadence.

    All matching markers are read, including concentric colours for combined
    services. ``font_colors`` additionally recognises coloured day numerals.
    Month cells are checked against their printed weekday and row position;
    neighbouring-month padding is ignored. ``alignment`` describes the month
    heading, not the dates. The complete calendar text is carried for a source
    to apply published route restrictions without inventing local rules.
    ``pages`` can restrict a document to its calendar pages. With
    ``allow_unmarked_missing_days``, blank holiday cells are accepted only when
    their inferred position carries no collection marker.

    stroke_colors optionally separates outlined symbols from filled symbols.
    max_duplicate_day_repairs permits a bounded number of duplicated numerals
    to use their complete weekday-grid position when that number is missing.
    month_heading_pattern optionally reads numeric headings via a named month
    group (and an optional year group, checked against the printed year).

    Set row_bands=True for filled week rows spanning several day cells.
    heading_year accepts a year suffix on each month heading. day_font_size
    restricts the numeral height in PDF points, for files carrying invisible
    editing text in a different font size; all expected days are still required.

    ``grids`` reads a page that prints several independent month grids side by
    side (one per waste round or container kind): the month headings are
    clustered into that many x-groups, each group must carry every month
    exactly once, and each record carries the zero-based ``grid`` index it came
    from. ``heading_prefix`` strips a regex from each normalized month heading
    before it is matched (a template bullet like the ``".STYCZEŃ 2027"`` of
    some generators). ``outline_colors`` reads day cells whose *border* is
    drawn in a palette colour (a marker printed as an outlined cell rather than
    a filled one); the thin border pieces are recognised per cell, so grid
    lines in a different colour do not interfere. ``legend_pattern`` (with
    ``legend_split_x``, ``legend_street_x`` and ``legend_swatch_x``) reads
    coloured legend rows: each line matching the pattern becomes one entry
    ``{"side", "color", "rule", "streets", "y0"}``, ``side`` decided by the
    line's x position, ``color`` by the swatch fill left of it, ``streets`` by
    the following lines on that side up to the next rule line. The entries are
    attached to every record of the page as ``record["legend"]``.

    ``allow_partial_year`` accepts a calendar printed for part of a year, as
    long as its months are consecutive (a gap still means a misread heading).
    ``legend_labels`` names legend cells (e.g. villages) printed on a palette
    colour; every record carries ``record["label_colors"]``, the palette key
    behind each label found, so area groups are read from the document.
    ``allow_overprinted_days`` skips a leftover numeral hidden in a day cell, but
    only when the same cell also carries the numeral its grid position requires.
    """

    def __init__(
        self,
        *,
        months: Sequence[str],
        weekdays: Sequence[str],
        year_pattern: str,
        colors: Mapping[str, Sequence[tuple[float, ...]]],
        font_colors: Mapping[str, Sequence[tuple[float, ...]]] | None = None,
        stroke_colors: Mapping[str, Sequence[tuple[float, ...]]] | None = None,
        outline_colors: Mapping[str, Sequence[tuple[float, ...]]] | None = None,
        month_heading_pattern: str | None = None,
        alignment: str = "center",
        tolerance: float = 0.12,
        allow_unmarked_missing_days: bool = False,
        pages: Sequence[int] | None = None,
        cancelled_colors: Sequence[tuple[float, ...]] = (),
        max_duplicate_day_repairs: int = 0,
        row_bands: bool = False,
        heading_year: bool = False,
        heading_prefix: str | None = None,
        day_font_size: tuple[float, float] | None = None,
        grids: int | None = None,
        legend_pattern: str | None = None,
        legend_split_x: float | None = None,
        legend_street_x: tuple[float, float] | None = None,
        legend_swatch_x: tuple[float, float] = (-25.0, -2.0),
        weekday_offset: int = 0,
        vertical_month_headings: bool = False,
        resolve_spot_colors: bool = False,
        allow_partial_year: bool = False,
        legend_labels: Sequence[str] = (),
        allow_overprinted_days: bool = False,
    ):
        self.months = {_normal(name): i + 1 for i, name in enumerate(months)}
        self.month_heading_pattern = (
            re.compile(month_heading_pattern) if month_heading_pattern else None
        )
        self.weekdays = tuple(_normal(name) for name in weekdays)
        self.year_pattern = re.compile(year_pattern)
        self.colors = dict(colors)
        self.font_colors = dict(font_colors or {})
        self.stroke_colors = (
            dict(stroke_colors) if stroke_colors is not None else self.colors
        )
        self.outline_colors = dict(outline_colors or {})
        if alignment not in ("left", "center"):
            raise ValueError("Unknown month-heading alignment")
        self.alignment = alignment
        self.tolerance = tolerance
        self.allow_unmarked_missing_days = allow_unmarked_missing_days
        self.pages = frozenset(pages) if pages is not None else None
        self.cancelled_colors = {"cancelled": tuple(cancelled_colors)}
        if max_duplicate_day_repairs < 0:
            raise ValueError("Duplicate-day repair limit cannot be negative")
        self.max_duplicate_day_repairs = max_duplicate_day_repairs
        self.row_bands = row_bands
        self.heading_year = heading_year
        self.heading_prefix = re.compile(heading_prefix) if heading_prefix else None
        self.day_font_size = day_font_size
        if grids is not None and grids < 1:
            raise ValueError("grids must be at least 1 when set")
        self.grids = grids
        if legend_pattern is not None and legend_split_x is None:
            raise ValueError("legend_pattern requires legend_split_x")
        self.legend_pattern = re.compile(legend_pattern) if legend_pattern else None
        self.legend_split_x = legend_split_x
        self.legend_street_x = legend_street_x
        self.legend_swatch_x = tuple(legend_swatch_x)
        self.weekday_offset = weekday_offset
        self.vertical_month_headings = vertical_month_headings
        self.resolve_spot_colors = resolve_spot_colors
        self.allow_partial_year = allow_partial_year
        self.allow_overprinted_days = allow_overprinted_days
        self.legend_labels = {_normal(label): label for label in legend_labels}

    def _keys(
        self, color: Any, palette: Mapping[str, Sequence[tuple[float, ...]]]
    ) -> set[str]:
        rgb = _rgb(color)
        if rgb is None:
            return set()
        return {
            key
            for key, samples in palette.items()
            if any(
                (sample_rgb := _rgb(sample)) is not None
                and sum((a - b) ** 2 for a, b in zip(rgb, sample_rgb, strict=True))
                ** 0.5
                <= self.tolerance
                for sample in samples
            )
        }

    def _legend_entries(
        self, lines: list[Any], shapes: list[Any]
    ) -> list[dict[str, Any]]:
        """Read coloured legend rows (rule line + swatch + street lines)."""
        if self.legend_pattern is None:
            return []
        entries: list[dict[str, Any]] = []
        for line in lines:
            rule = _normal(line.get_text())
            if not self.legend_pattern.fullmatch(rule):
                continue
            side = "left" if line.x0 < self.legend_split_x else "right"
            swatch = None
            for shape in shapes:
                if not shape.fill:
                    continue
                if not 3 < shape.width < 25 or not 3 < shape.height < 25:
                    continue
                if not self.legend_swatch_x[0] <= shape.x1 - line.x0 <= 0.5:
                    continue
                if min(shape.y1, line.y1) - max(shape.y0, line.y0) <= 0:
                    continue
                if swatch is None or shape.x1 > swatch.x1:
                    swatch = shape
            key: str | None = None
            if swatch is not None:
                keys = self._keys(swatch.non_stroking_color, self.colors)
                key = sorted(keys)[0] if keys else None
            entries.append(
                {
                    "side": side,
                    "color": key,
                    "rule": rule,
                    "streets": [],
                    "y0": line.y0,
                }
            )
        for side in ("left", "right"):
            ordered = sorted(
                (e for e in entries if e["side"] == side),
                key=lambda e: -e["y0"],
            )
            for index, entry in enumerate(ordered):
                below = ordered[index + 1]["y0"] if index + 1 < len(ordered) else None
                for line in lines:
                    if line.y0 >= entry["y0"] or (
                        below is not None and line.y0 < below
                    ):
                        continue
                    if self.legend_street_x is not None:
                        if side == "left" and line.x0 >= self.legend_street_x[0]:
                            continue
                        if side == "right" and line.x0 <= self.legend_street_x[1]:
                            continue
                    entry["streets"].append(_normal(line.get_text()))
        return entries

    def _label_colors(self, lines: list[Any], shapes: list[Any]) -> dict[str, str]:
        """Map each legend label to the palette colour of the cell behind it."""
        found: dict[str, str] = {}
        for line in lines:
            label = self.legend_labels.get(_normal(line.get_text()))
            if label is None:
                continue
            x, y = (line.x0 + line.x1) / 2, (line.y0 + line.y1) / 2
            fills = [
                shape.non_stroking_color
                for shape in shapes
                if shape.fill
                and shape.x0 <= x <= shape.x1
                and shape.y0 <= y <= shape.y1
            ]
            # The last fill is painted on top, so it is the visible one.
            keys = self._keys(fills[-1], self.colors) if fills else set()
            if len(keys) != 1:
                continue
            key = keys.pop()
            if found.setdefault(label, key) != key:
                raise ValueError(f"Legend label {label} has conflicting colours")
        return found

    @staticmethod
    def _grid_clusters(headings: list[Any], grids: int) -> list[list[Any]]:
        """Split month headings into ``grids`` x-clusters (one calendar each)."""
        xs = sorted({round(h.x, 1) for h in headings})
        if grids == 1 or len(xs) < grids:
            return [headings]
        gaps = sorted(
            ((xs[i + 1] - xs[i], i) for i in range(len(xs) - 1)),
            reverse=True,
        )
        cuts = sorted(i + 1 for _, i in gaps[: grids - 1])
        groups: list[list[float]] = []
        start = 0
        for cut in [*cuts, len(xs)]:
            if cut > start:
                groups.append(xs[start:cut])
            start = cut

        def group_of(x: float) -> int | None:
            for index, group in enumerate(groups):
                if group[0] - 1 <= x <= group[-1] + 1:
                    return index
            return None

        clusters: list[list[Any]] = [[] for _ in groups]
        for heading in headings:
            index = group_of(heading.x)
            if index is not None:
                clusters[index].append(heading)
        return clusters

    def _vertical_headings(self, lines: Sequence[Any]) -> list[_Word]:
        """Read month names printed vertically, one character per text line.

        A rotated month name arrives as one single-character line per letter,
        all at (nearly) the same x. The characters are grouped by column and
        split at the gaps between two names. Each word is placed just above the
        weekday header of its grid, so the grid search below finds the header
        the same way it does below a horizontal heading.
        """
        headers: list[tuple[float, float]] = []
        for line in lines:
            words = list(_words(line))
            if tuple(_normal(word.text) for word in words) == self.weekdays:
                headers.append((line.x0, statistics.mean(word.y for word in words)))
        if not headers:
            return []

        chars: list[tuple[float, float, float, float, str]] = []
        for line in lines:
            text = _normal(line.get_text())
            if len(text) == 1 and text.isalpha():
                chars.append((line.x0, line.y0, line.x1, line.y1, text))
        chars.sort(key=lambda char: (round(char[0], 1), char[1]))
        columns: list[list[tuple[float, float, float, float, str]]] = []
        for char in chars:
            if columns and abs(char[0] - columns[-1][0][0]) <= 3:
                columns[-1].append(char)
            else:
                columns.append([char])

        found: list[_Word] = []
        for column in columns:
            name: list[tuple[float, float, float, float, str]] = []
            for char in column:
                if name and char[1] - name[-1][1] > 20:
                    found.extend(self._vertical_heading(name, headers))
                    name = []
                name.append(char)
            found.extend(self._vertical_heading(name, headers))
        return found

    def _vertical_heading(
        self,
        chars: Sequence[tuple[float, float, float, float, str]],
        headers: Sequence[tuple[float, float]],
    ) -> list[_Word]:
        if not chars:
            return []
        text = "".join(char[4] for char in sorted(chars, key=lambda c: c[1]))
        month = self.months.get(text)
        if month is None:
            return []
        x0 = min(char[0] for char in chars)
        x1 = max(char[2] for char in chars)
        top = max(char[3] for char in chars)
        bottom = min(char[1] for char in chars)
        near = [
            y
            for (header_x, y) in headers
            if 0 < header_x - x1 < 60 and bottom - 40 < y < top + 60
        ]
        if not near:
            return []
        y = min(near) + 1
        return [_Word(str(month), x0, y, x1, y, None)]

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[dict[str, Any]]:
        from pdfminer.layout import LTCurve, LTTextLine

        from waste_collection_schedule.service.PdfPages import extract_pages
        from waste_collection_schedule.service.SeparationColors import (
            resolve_separation_colors,
        )

        content = response.content
        if self.resolve_spot_colors:
            content = resolve_separation_colors(content)
        pages = []
        label_colors: dict[str, str] = {}
        heading_years: set[int] = set()
        for page in extract_pages(BytesIO(content), page_numbers=self.pages):
            objects = list(_walk(page))
            lines = [obj for obj in objects if isinstance(obj, LTTextLine)]
            shapes = [
                obj
                for obj in objects
                if isinstance(obj, LTCurve) and (obj.fill or obj.stroke)
            ]
            words = [word for line in lines for word in _words(line)]
            headings = []
            for line in lines:
                heading_text = _normal(line.get_text())
                match = (
                    self.month_heading_pattern.fullmatch(heading_text)
                    if self.month_heading_pattern
                    else None
                )
                if match:
                    heading_month: int | None = int(match["month"])
                    if match.groupdict().get("year"):
                        heading_years.add(int(match["year"]))
                else:
                    if self.heading_year:
                        heading_text = re.sub(r"\s+20\d{2}$", "", heading_text)
                    if self.heading_prefix is not None:
                        heading_text = self.heading_prefix.sub(
                            "", heading_text, count=1
                        )
                    heading_month = self.months.get(heading_text)
                if heading_month is not None:
                    headings.append(
                        _Word(
                            str(heading_month), line.x0, line.y0, line.x1, line.y1, None
                        )
                    )
            if self.vertical_month_headings:
                headings.extend(self._vertical_headings(lines))
            legends = self._legend_entries(lines, shapes)
            if self.legend_labels:
                label_colors.update(self._label_colors(lines, shapes))
            pages.append((words, headings, shapes, legends))
        text = "\n".join(" ".join(w.text for w in words) for words, _, _, _ in pages)
        match = self.year_pattern.search(_normal(text))
        if match is None:
            raise ValueError("Printed calendar year not found")
        year = int(match.group(1))
        if heading_years and heading_years != {year}:
            raise ValueError("Month headings disagree with the printed calendar year")
        cancelled: set[datetime.date] = set()
        results: dict[tuple[datetime.date, str], dict[str, Any]] = {}
        repaired_days = 0
        document_months: set[int] = set()
        for words, headings, shapes, legends in pages:
            clusters = (
                self._grid_clusters(headings, self.grids)
                if self.grids is not None
                else [headings]
            )
            for grid, cluster in enumerate(clusters):
                if not cluster:
                    continue  # a page with no month headings (e.g. instructions)
                seen_months = set() if self.grids is not None else document_months
                heading_rows = _rows(cluster)
                row_steps = [
                    statistics.mean(w.y for w in a) - statistics.mean(w.y for w in b)
                    for a, b in pairwise(heading_rows)
                ]
                row_step = statistics.median(row_steps) if row_steps else 180
                for row_index, heading_row in enumerate(heading_rows):
                    ordered = sorted(heading_row, key=lambda w: w.x)
                    anchors = [
                        w.x0 if self.alignment == "left" else w.x for w in ordered
                    ]
                    step = (
                        statistics.median(b - a for a, b in pairwise(anchors))
                        if len(anchors) > 1
                        else 150
                    )
                    for index, heading in enumerate(ordered):
                        month = int(heading.text)
                        if month in seen_months:
                            raise ValueError(
                                f"Calendar repeats a printed month in grid {grid}"
                            )
                        seen_months.add(month)
                        if self.alignment == "left":
                            left, right = (
                                anchors[index] - 2,
                                (
                                    anchors[index + 1] - 2
                                    if index + 1 < len(anchors)
                                    else anchors[index] + step - 2
                                ),
                            )
                        else:
                            left = (
                                (anchors[index - 1] + anchors[index]) / 2
                                if index
                                else anchors[index] - step / 2
                            )
                            right = (
                                (anchors[index + 1] + anchors[index]) / 2
                                if index + 1 < len(anchors)
                                else anchors[index] + step / 2
                            )
                        headers = [
                            w
                            for w in words
                            if left <= w.x < right
                            and heading.y0 - 35 < w.y < heading.y0
                            and _normal(w.text) in self.weekdays
                        ]
                        header_rows = _rows(headers)
                        header = next(
                            (
                                sorted(row, key=lambda w: w.x)
                                for row in header_rows
                                if tuple(
                                    _normal(w.text)
                                    for w in sorted(row, key=lambda w: w.x)
                                )
                                == self.weekdays
                            ),
                            None,
                        )
                        if header is None:
                            raise ValueError(f"Weekday grid missing for month {month}")
                        centers = [w.x for w in header]
                        cell_width = statistics.median(
                            b - a for a, b in pairwise(centers)
                        )
                        top = min(w.y0 for w in header) - 1
                        bottom = (
                            statistics.mean(w.y for w in heading_rows[row_index + 1])
                            if row_index + 1 < len(heading_rows)
                            else heading.y - row_step
                        ) + 10
                        numbers = [
                            w
                            for w in words
                            if left <= w.x < right
                            and bottom < w.y < top
                            and (
                                w.text == "X"
                                or (w.text.isdigit() and 1 <= int(w.text) <= 31)
                            )
                            and min(abs(w.x - x) for x in centers) < cell_width * 0.45
                            and (
                                self.day_font_size is None
                                or self.day_font_size[0]
                                <= w.y1 - w.y0
                                <= self.day_font_size[1]
                            )
                        ]
                        day_rows = _rows(numbers)
                        printed_days = [int(w.text) for w in numbers if w.text != "X"]
                        first_weekday = (
                            datetime.date(year, month, 1).weekday()
                            + self.weekday_offset
                        ) % 7
                        read_days: set[int] = set()
                        row_offset = (
                            1
                            if first_weekday >= len(self.weekdays)
                            and day_rows
                            and any(
                                w.text.isdigit() and int(w.text) <= 7
                                for w in day_rows[0]
                            )
                            else 0
                        )
                        row_ys = [statistics.mean(w.y for w in row) for row in day_rows]
                        cell_height = (
                            abs(statistics.median(b - a for a, b in pairwise(row_ys)))
                            if len(row_ys) > 1
                            else cell_width
                        )
                        for week, day_row in enumerate(day_rows, start=row_offset):
                            for word in day_row:
                                column = min(
                                    range(len(centers)),
                                    key=lambda i: abs(centers[i] - word.x),
                                )
                                day = week * 7 + column - first_weekday + 1
                                try:
                                    date = datetime.date(year, month, day)
                                except ValueError:
                                    continue
                                if word.text == "X":
                                    cancelled.add(date)
                                    read_days.add(day)
                                    continue
                                if int(word.text) != day:
                                    if self.allow_overprinted_days and any(
                                        other.text.isdigit()
                                        and int(other.text) == day
                                        and abs(other.x - centers[column])
                                        < cell_width * 0.45
                                        for other in day_row
                                    ):
                                        continue
                                    if (
                                        repaired_days >= self.max_duplicate_day_repairs
                                        or printed_days.count(int(word.text)) < 2
                                        or day in printed_days
                                    ):
                                        raise ValueError(
                                            f"Printed day {word.text} differs from grid date {date}"
                                        )
                                    # One duplicated numeral can be dated from the
                                    # complete weekday grid and its missing number.
                                    # Never repair an arbitrary or shifted layout.
                                    repaired_days += 1
                                read_days.add(day)
                                keys = self._keys(word.color, self.font_colors)
                                candidates = [
                                    shape
                                    for shape in shapes
                                    if 1
                                    < shape.width
                                    < cell_width * (7.2 if self.row_bands else 1.6)
                                    and 1 < shape.height < cell_width * 1.6
                                    and min(shape.x1, word.x1) - max(shape.x0, word.x0)
                                    > 0.1
                                    and min(shape.y1, word.y1) - max(shape.y0, word.y0)
                                    > 0.1
                                ]
                                for index, shape in enumerate(candidates):
                                    if any(
                                        _covered(shape, later)
                                        for later in candidates[index + 1 :]
                                    ):
                                        continue
                                    if shape.fill:
                                        keys.update(
                                            self._keys(
                                                shape.non_stroking_color, self.colors
                                            )
                                        )
                                    if shape.stroke:
                                        keys.update(
                                            self._keys(
                                                shape.stroking_color,
                                                self.stroke_colors,
                                            )
                                        )
                                if self.outline_colors:
                                    ox0 = centers[column] - cell_width / 2
                                    ox1 = centers[column] + cell_width / 2
                                    oy0 = row_ys[week - row_offset] - cell_height / 2
                                    oy1 = row_ys[week - row_offset] + cell_height / 2
                                    sides: dict[str, set[str]] = {}
                                    for shape in shapes:
                                        if not (
                                            0 < shape.width < cell_width * 1.6
                                            and 0 < shape.height < cell_width * 1.6
                                        ):
                                            continue
                                        if shape.width <= 2.5 or shape.height <= 2.5:
                                            cx = (shape.x0 + shape.x1) / 2
                                            cy = (shape.y0 + shape.y1) / 2
                                            if (
                                                ox0 - 1.5 <= cx <= ox1 + 1.5
                                                and oy0 - 1.5 <= cy <= oy1 + 1.5
                                            ):
                                                colour = (
                                                    shape.non_stroking_color
                                                    if shape.fill
                                                    else shape.stroking_color
                                                )
                                                for key in self._keys(
                                                    colour, self.outline_colors
                                                ):
                                                    kind = (
                                                        "v"
                                                        if shape.width <= 2.5
                                                        else "h"
                                                    )
                                                    sides.setdefault(key, set()).add(
                                                        kind
                                                    )
                                    keys.update(
                                        key
                                        for key, kinds in sides.items()
                                        if len(kinds) >= 2
                                    )
                                for key in sorted(keys):
                                    record: dict[str, Any] = {
                                        "date": date,
                                        "type": key,
                                        "calendar_text": text,
                                    }
                                    if self.grids is not None:
                                        record["grid"] = grid
                                    if self.legend_pattern is not None:
                                        record["legend"] = legends
                                    results[(date, key)] = record
                        expected = {
                            day
                            for day in range(1, 32)
                            if _valid_weekday(
                                year,
                                month,
                                day,
                                len(self.weekdays),
                                self.weekday_offset,
                            )
                        }
                        missing = expected - read_days
                        if missing and self.allow_unmarked_missing_days:
                            for day in missing:
                                week = (day + first_weekday - 1) // 7 - row_offset
                                if week < 0 or week > len(day_rows):
                                    raise ValueError("Missing calendar week")
                                x = centers[
                                    (
                                        datetime.date(year, month, day).weekday()
                                        + self.weekday_offset
                                    )
                                    % 7
                                ]
                                if week < len(day_rows):
                                    y = statistics.mean(w.y for w in day_rows[week])
                                elif day_rows:
                                    # one week past the last readable row: its
                                    # numerals are too small to read, so step one
                                    # row pitch down and still report a marker there
                                    last = statistics.mean(w.y for w in day_rows[-1])
                                    y = last - cell_height
                                else:
                                    raise ValueError("Missing calendar week")
                                if any(
                                    1 < shape.width < cell_width * 1.6
                                    and 1 < shape.height < cell_width * 1.6
                                    and shape.x0 <= x <= shape.x1
                                    and shape.y0 <= y <= shape.y1
                                    and shape.fill
                                    and self._keys(
                                        shape.non_stroking_color,
                                        self.cancelled_colors,
                                    )
                                    for shape in shapes
                                ):
                                    cancelled.add(datetime.date(year, month, day))
                                    continue
                                for shape in shapes:
                                    if (
                                        1 < shape.width < cell_width * 1.6
                                        and 1 < shape.height < cell_width * 1.6
                                        and shape.x0 <= x <= shape.x1
                                        and shape.y0 <= y <= shape.y1
                                        and (
                                            (
                                                shape.fill
                                                and self._keys(
                                                    shape.non_stroking_color,
                                                    self.colors,
                                                )
                                            )
                                            or (
                                                shape.stroke
                                                and self._keys(
                                                    shape.stroking_color,
                                                    self.stroke_colors,
                                                )
                                            )
                                        )
                                    ):
                                        raise ValueError(
                                            f"Collection marker has no printed day at {year}-{month}-{day}"
                                        )
                        elif missing:
                            raise ValueError(
                                f"Incomplete printed grid for month {month}: {len(read_days)} days, expected {len(expected)}"
                            )
                if self.grids is not None and seen_months != set(range(1, 13)):
                    raise ValueError(
                        "PDF carries no complete annual collection calendar"
                    )
        if self.grids is None:
            seen_months = document_months
            complete = (
                set(range(min(seen_months), max(seen_months) + 1))
                if self.allow_partial_year and seen_months
                else set(range(1, 13))
            )
            if seen_months != complete:
                raise ValueError("PDF carries no complete annual collection calendar")
        if not results:
            raise ValueError("PDF carries no complete annual collection calendar")
        marked_dates = sorted({day for day, _ in results})
        next_marked = {
            day: next(
                (candidate for candidate in marked_dates if candidate > day), None
            )
            for day in sorted(cancelled)
        }
        for record in results.values():
            record["cancelled_dates"] = tuple(sorted(cancelled))
            record["next_marked_after_cancelled"] = next_marked
            if self.legend_labels:
                record["label_colors"] = label_colors
        return [results[key] for key in sorted(results)]


def _valid_weekday(
    year: int, month: int, day: int, columns: int, weekday_offset: int = 0
) -> bool:
    try:
        return (
            datetime.date(year, month, day).weekday() + weekday_offset
        ) % 7 < columns
    except ValueError:
        return False
