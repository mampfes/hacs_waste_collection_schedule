"""PDF forms with the table as a background image and only the days as text."""

import datetime
import re

from waste_collection_schedule import recurrence
from waste_collection_schedule.parsers import Parser, PdfWordLayoutParser

HALF_YEARS = ((1, 2, 3, 4, 5, 6), (7, 8, 9, 10, 11, 12))


class TypedMonthFormParser(Parser):
    def __init__(self, tables, single, year_pattern):
        self.tables = tables
        self.single = single
        self.year_pattern = year_pattern

    def __call__(self, response, source=None):
        year = int(re.findall(self.year_pattern, response.url)[0])
        words = PdfWordLayoutParser(reading_order=False)(response, source)[0].words

        cells = []
        for box, labels in self.tables:
            cells += read_table(words, box, labels)
        box, label = self.single
        cells.append(read_single(words, box, label))

        dates = []
        for label, month, days in cells:
            for day in days.split(","):
                dates.append((datetime.date(year, month, int(day)), label))
        return dates


def read_table(words, box, labels):
    rows = group_rows([w for w in crop(words, box) if re.search(r"\d", w.text)])
    full_rows = [row for row in rows if len(row) == 6]
    if len(rows) != len(labels) * 2 or not full_rows:
        raise ValueError(f"Unexpected table in the PDF for {', '.join(labels)}")

    # The table is not at the same x in every PDF.
    left = sum(row[0].x for row in full_rows) / len(full_rows)
    right = sum(row[5].x for row in full_rows) / len(full_rows)
    width = (right - left) / 5

    cells = []
    for i, row in enumerate(rows):
        columns = [round((word.x - left) / width) for word in row]
        if len(set(columns)) != len(row) or not set(columns) <= set(range(6)):
            raise ValueError(f"Unexpected cells in the PDF for {labels[i // 2]}")
        for column, word in zip(columns, row, strict=True):
            cells.append((labels[i // 2], HALF_YEARS[i % 2][column], word.text))
    return cells


def read_single(words, box, label):
    month, days = sorted(crop(words, box), key=lambda w: -w.y)
    return label, recurrence.month(month.text, roman=True), days.text


def crop(words, box):
    x0, y0, x1, y1 = box
    return [w for w in words if x0 < w.x < x1 and y0 < w.y < y1]


def group_rows(words):
    rows = []
    y = None
    for word in sorted(words, key=lambda w: -w.y):
        if y is None or y - word.y > 12:
            rows.append([])
        rows[-1].append(word)
        y = word.y
    return [sorted(row, key=lambda w: w.x) for row in rows]
