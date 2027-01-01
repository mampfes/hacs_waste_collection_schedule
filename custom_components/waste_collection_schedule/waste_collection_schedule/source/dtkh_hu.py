"""DTKH Nonprofit Kft.: yearly waste calendars of the settlements it serves.

DTKH serves about 230 settlements between the Danube and the Tisza. Each one
publishes a yearly calendar PDF on the same template: a table with one column
per month and one row per waste round ("Szelektív", "Zöldhulladék",
"fenyőgyűjtés", in some towns "Műanyag" and "papír"), the cells listing that
month's collection days. Larger towns repeat the rows once per collection
weekday ("Hétfő", "Kedd", ...), some villages once per area ("Lakitelek -
üdülő"). The general waste (vegyes hulladék) day is printed below the table.

The settlement's download box on https://dtkh.hu/telepules only shows once the
settlement has been chosen in the site's session (a POST to /city), so the
retriever looks the settlement id up in the page's drop-down, chooses it, and
downloads the box's newest "Hulladéknaptár <year>". The shared
``preprocessors.PdfRoundMonthGrid`` reads the table into one block per weekday
or area; this module only picks the block and adds the weekly general waste.

Kecskemét has a table of its districts instead, read by
``service.KecskemetCalendar``. ``service.DtkhTownCalendar`` reads the towns whose
table is not one per weekday or area: those that print several weekdays into one
(printed dates only), Mórahalom and Vecsés. Where the general waste day cannot be
told from the calendar, the household adds it to the district: "Kedd (szerda)". A
town whose calendar cannot be read for sure is reported as not supported: Szeged links a calendar per postcode and has a source of its own
(``szegedihulladek_hu``).
"""

import datetime
import re
from collections import Counter
from collections.abc import Iterator
from typing import Any, ClassVar, final

from bs4 import Tag
from waste_collection_schedule import (
    config_params,
    lookups,
    recurrence,
    response_shape,
    retrievers,
)
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import (
    PdfTextFragment,
    PdfWordLayout,
)
from waste_collection_schedule.preprocessors import GridBlock, PdfRoundMonthGrid
from waste_collection_schedule.service import DtkhTownCalendar as towns
from waste_collection_schedule.service import KecskemetCalendar as kecskemet
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

GENERAL = "Vegyes hulladék"
SELECTIVE = "Szelektív hulladék"
PAPER = "Papír"
GREEN = "Zöldhulladék"
TREE = "Fenyőfa gyűjtés"

_SETTLEMENTS_URL = "https://dtkh.hu/telepules"
_CHOOSE_URL = "https://dtkh.hu/city"
_CALENDAR = "Hulladéknaptár"
_KECSKEMET = lookups.normalize_loose(kecskemet.TOWN)

# Row labels of the month table, by the first words of the label's line
# ("Zöldhulladék lágy", "Szelektív - Dél" and "Műanyag" in the towns that
# collect plastic and paper apart).
_ROW_TYPES = {
    "szelektiv": SELECTIVE,
    "muanyag": SELECTIVE,
    "papir": PAPER,
    "zoldhulladek": GREEN,
    "zold": GREEN,
    "fenyogyujtes": TREE,
    "fenyofa": TREE,
}

# Text left of the table that names no block: the header cell, the general
# waste line and the notes printed beside it.
_NOT_A_NAME = re.compile(
    r"^(?:hulladek|tipusa|telepules|vegyes|szolgaltato|kerjuk|kihelyezni"
    r"|forgalmat|ne akadalyozza|mely|20\d\d)"
)

# Street-type words a street-list entry ends with (before any house numbers).
# A printed line ending in one of them ends an entry even without a comma.
_STREET_SUFFIXES = (
    "utca",
    "ut",
    "utja",
    "ter",
    "koz",
    "park",
    "setany",
    "sor",
    "zug",
    "dulo",
    "lakopark",
    "lakotelep",
    "telep",
)


def _row_type(text: str) -> str | None:
    """The round a table line labels, read off its first words."""
    words = lookups.normalize_loose(text.split(":")[0]).split()
    for word in words[:2]:
        if word in _ROW_TYPES:
            return _ROW_TYPES[word]
        if word.isdigit():
            break
    return None


_GRID = PdfRoundMonthGrid(
    labels=_row_type,
    block_start=SELECTIVE,
    year_pattern=r"(?i)(20\d\d)\b[^\n]*hullad[eé]knapt[aá]r",
    side_margin=40,
    loose_days=True,
)


def _city_id(response: Any, **params: Any) -> str:
    """The settlement's id in the page's settlement drop-down."""
    url = lookups.link_pick(
        "city",
        href=r"^\d+$",
        selector="#city_filter option",
        attribute="value",
    )(response, **params)
    return url.rsplit("/", 1)[-1]


def _document_kind(tag: Tag) -> str:
    """A download's title without its year: "Hulladéknaptár 2026" -> "Hulladéknaptár"."""
    title = str(tag.get("title") or tag.get_text(" ", strip=True))
    if re.match(r"Hullad[eé]knapt[aá]r\s+20\d\d", title, re.I):
        return _CALENDAR
    return title


_PICK_CALENDAR = lookups.link_pick(
    "document",
    href=r"/dl/",
    selector=".box-cityinfo a.dl-link",
    label=_document_kind,
    newest=True,
)


def _not_supported(params: dict) -> SourceArgumentException:
    return SourceArgumentException(
        "city",
        f"The calendar of {params.get('city')} has another layout than those of the "
        "other settlements and is not supported yet.",
    )


def _calendar_url(response: Any, *_keys: Any, **params: Any) -> str:
    """The newest yearly calendar in the chosen settlement's download box."""
    # "Hulladéknaptár 2026 - 6710 Szeged": the newest is one calendar per postcode.
    titles = re.findall(
        r"Hullad[eé]knapt[aá]r\s+(20\d\d)(\s*-\s*\d{4}\s)?", response.text, re.I
    )
    if titles and max(titles)[1]:
        raise _not_supported(params)
    return _PICK_CALENDAR(response, document=_CALENDAR)


def _block_name(block: GridBlock) -> str:
    """What the table prints left of a block: its weekday or area."""
    parts = []
    for line in block.side_text.splitlines():
        if _row_type(line):
            continue
        text = line.strip(" :")
        if not text or _NOT_A_NAME.match(lookups.normalize_loose(text)):
            continue
        parts.append(text)
    name = " ".join(parts)
    first, _, rest = name.partition(" ")
    if recurrence.weekday(first) is not None:
        # "Hétfő", or "Hétfő I." where a weekday has two rounds; drop notes
        # printed beside it ("Csütörtök ne akadályozza!").
        suffix = re.match(r"[IV]+\.?(?=\s|$)", rest)
        return f"{first} {suffix.group(0)}".strip(" .:") if suffix else first
    return name


def _weekday_rows(block: GridBlock) -> set[int]:
    """The weekdays printed on lines of their own left of a block's rounds."""
    return {
        day
        for line in block.side_text.splitlines()
        if (day := recurrence.weekday(line.strip(" :"))) is not None
    }


def _select(blocks: list[GridBlock], params: dict) -> GridBlock:
    named = [(_block_name(block), block) for block in blocks]
    if len(named) == 1:
        return named[0][1]
    wanted = params.get("district") or params.get("city")
    norm = lookups.normalize_loose(wanted or "")
    day = recurrence.weekday(str(wanted or ""))
    for match in (
        lambda name: lookups.normalize_loose(name) == norm,
        lambda name: day is not None and recurrence.weekday(name) == day,
        lambda name: lookups.normalize_loose(name).startswith(norm),
    ):
        found = [block for name, block in named if norm and match(name)]
        if len(found) == 1:
            return found[0]
    names = [name for name, _ in named if name]
    if not names:
        raise _not_supported(params)
    raise SourceArgumentNotFoundWithSuggestions(
        "district", params.get("district"), names
    )


def _join_lines(fragments: list[PdfTextFragment]) -> list[str]:
    """Fragments as printed lines, top to bottom (those at one height joined)."""
    lines: list[list[PdfTextFragment]] = []
    for line in sorted(fragments, key=lambda line: (-line.y, line.x)):
        if lines and abs(lines[-1][0].y - line.y) < 2:
            lines[-1].append(line)
        else:
            lines.append([line])
    return [
        " ".join(part.text for part in sorted(row, key=lambda p: p.x)) for row in lines
    ]


def _text_lines(layout: PdfWordLayout, page: int) -> list[str]:
    return _join_lines([line for line in layout.lines if line.page == page])


_GENERAL_LABEL = "vegyes hulladekgyujtesi nap"


def _general_note_lines(layout: PdfWordLayout, depth: int) -> list[str]:
    """The printed lines of the general waste note, ``depth`` points below its label."""
    for page in sorted({line.page for line in layout.lines}):
        lines = [line for line in layout.lines if line.page == page]
        labels = [
            line
            for line in lines
            if lookups.normalize_loose(line.text).startswith(_GENERAL_LABEL)
        ]
        if not labels:
            continue
        # The note's column: the other texts beside the table stand far right.
        note = [
            line
            for line in lines
            if any(
                -depth < line.y - label.y < 4 and -100 < line.x - label.x < 200
                for label in labels
            )
        ]
        return [
            re.sub(r"(?i)vegyes hulladékgyűjtési nap", "", text).strip(" •:")
            for text in _join_lines(note)
        ]
    return []


def _general_notes(layout: PdfWordLayout) -> dict[str, set[int]]:
    """The weekdays of "Vegyes hulladékgyűjtési nap:", by the area named.

    The days share the label's line or follow below it ("hétfő, kedd, szerda," /
    "csütörtök, péntek"), under the key "". A line naming an area ("Dömsöd üdülő
    - Hétfő", "belterület: CSÜTÖRTÖK") has them under that name. A line with a
    weekday in a rule ("páros hét hétfő") is left out; without named areas it
    makes the whole note unreadable.
    """
    notes: dict[str, set[int]] = {}
    unread = False
    for text in _general_note_lines(layout, 60):
        names = [name for name in re.split(r"[,\s]+", text) if name]
        found = [recurrence.weekday(name) for name in names]
        area = re.fullmatch(r"(.+?)(?::|\s-)\s*(\w+)", text)
        if names and all(day is not None for day in found):
            notes.setdefault("", set()).update(d for d in found if d is not None)
        elif area and (day := recurrence.weekday(area[2])) is not None:
            notes.setdefault(lookups.normalize_loose(area[1]), set()).add(day)
        elif any(day is not None for day in found):
            unread = True
    return {} if unread and set(notes) <= {""} else notes


_GENERAL_RULE = re.compile(
    r"(?:minden hónap (?P<nth>\w+)|(?P<parity>páros|páratlan) hét) (?P<day>\w+)",
    re.IGNORECASE,
)
_ORDINALS = {"elso": 1, "masodik": 2, "harmadik": 3, "negyedik": 4, "utolso": -1}


def _general_rule_dates(
    layout: PdfWordLayout, year: int, params: dict
) -> list[datetime.date]:
    """The general waste days of an area the note gives a rule for.

    "külterület: PÁROS HÉT PÉNTEK", "külterület: MINDEN HÓNAP UTOLSÓ SZERDA" and
    "Ásotthalom külterület: III.-IV. körzet páros hét hétfő" have the area before
    the rule, "Minden hónap első szerda: Bordány dűlő, Mező dűlő" after it.
    ``district`` is the area as printed, with or without the settlement's name.
    """
    city = lookups.normalize_loose(params.get("city") or "")
    wanted = lookups.normalize_loose(str(params.get("district") or ""))
    if not wanted:
        return []
    for text in _general_note_lines(layout, 80):
        rule = _GENERAL_RULE.search(text)
        day = recurrence.weekday(rule["day"]) if rule else None
        if rule is None or day is None:
            continue
        before = text[: rule.start()].strip(" :-")
        areas = [before] if before else text[rule.end() :].strip(" :").split(",")
        if pair := re.search(r"[IVX]+\.\s*-\s*[IVX]+\. körzet$", before):
            areas.append(pair[0])
        if not {wanted, f"{city} {wanted}"} & {
            lookups.normalize_loose(area) for area in areas
        }:
            continue
        dates = _weekly(year, day)
        if rule["parity"]:
            odd = rule["parity"].lower() == "páratlan"
            return [date for date in dates if date.isocalendar().week % 2 == odd]
        nth = _ORDINALS.get(lookups.normalize_loose(rule["nth"]))
        if nth is None:
            return []
        months = [[d for d in dates if d.month == month] for month in range(1, 13)]
        return [month[nth - 1 if nth > 0 else nth] for month in months]
    return []


def _general_weekdays(layout: PdfWordLayout, params: dict) -> set[int]:
    """The household's mixed-waste weekdays, none if its area is not told.

    Where the note names areas, ``district`` names one ("üdülő", "kertváros",
    "belterület"); empty or a weekday, it is the one named as the settlement.
    """
    notes = _general_notes(layout)
    if set(notes) <= {""}:
        return notes.get("", set())
    city = lookups.normalize_loose(params.get("city") or "")
    district = str(params.get("district") or "")
    wanted = lookups.normalize_loose(district)
    if not wanted or recurrence.weekday(district) is not None:
        wanted = city
    for key in (wanted, f"{city} {wanted}"):
        if key in notes:
            return set(notes[key])
    return set()


_GENERAL_DAYS = re.compile(r"(.*?)\s*\(([^()]+)\)")
# The towns whose reader takes the brackets itself or gives general waste anyway.
_OWN_GENERAL_DAYS = {_KECSKEMET, "gyal", "morahalom", "vecses"}


def _split_general_days(params: dict) -> tuple[dict, set[int]]:
    """ "Kedd (szerda)": the district, and the general waste days in the brackets."""
    bracket = _GENERAL_DAYS.fullmatch(str(params.get("district") or "").strip())
    city = lookups.normalize_loose(params.get("city") or "")
    if not bracket or city in _OWN_GENERAL_DAYS:
        return params, set()
    found = [recurrence.weekday(name) for name in re.split(r"[,\s]+", bracket[2])]
    days = {day for day in found if day is not None}
    if None in found:  # a bracket of the area's name
        return params, set()
    return {**params, "district": bracket[1] or None}, days


def _check_general_days(layout: PdfWordLayout, days: set[int], params: dict) -> None:
    """Refuse a general waste day the calendar does not print for the settlement."""
    printed = _general_notes(layout).get("", set())
    if not printed or days <= printed:
        return
    names = recurrence.weekday_names("hu")
    raise SourceArgumentNotFoundWithSuggestions(
        "district",
        params.get("district"),
        [
            f"{_split_general_days(params)[0]['district'] or ''} ({names[day]})".strip()
            for day in sorted(printed)
        ],
    )


def _day_change(layout: PdfWordLayout) -> tuple[datetime.date, int, int] | None:
    """ "2027. évi február hónaptól a kommunális ... keddi napról pénteki napra"."""
    for line in layout.lines:
        change = re.search(
            r"(20\d\d)\. évi (\w+) hónaptól a kommunális hulladékszállítás napja "
            r"(\w+)i napról (\w+)i napra",
            line.text,
        )
        if not change:
            continue
        month = recurrence.month(change[2])
        old, new = recurrence.weekday(change[3]), recurrence.weekday(change[4])
        if month is not None and old is not None and new is not None:
            return datetime.date(int(change[1]), month, 1), old, new
    return None


def _general_dates(layout: PdfWordLayout, year: int, weekday: int) -> list:
    """Every week of the year on ``weekday``, or on the day before a change."""
    change = _day_change(layout)
    if change is None or change[2] != weekday:
        return _weekly(year, weekday)
    since, old, _new = change
    return [date for date in _weekly(year, old) if date < since] + [
        date for date in _weekly(year, weekday) if date >= since
    ]


def _tree_weeks(layout: PdfWordLayout) -> list[tuple[datetime.date, datetime.date]]:
    """Christmas-tree weeks: "Fenyőfa gyűjtés: 2026. január 12 - 16. és ..."."""
    for line in layout.lines:
        if not lookups.normalize_loose(line.text).startswith("fenyofa gyujtes"):
            continue
        weeks = []
        for year, month, start, end in re.findall(
            r"(20\d{2})\.\s*(\w+)\s+(\d{1,2})\s*-\s*(\d{1,2})", line.text
        ):
            number = recurrence.month(month)
            if number is None:
                continue
            try:
                weeks.append(
                    (
                        datetime.date(int(year), number, int(start)),
                        datetime.date(int(year), number, int(end)),
                    )
                )
            except ValueError:
                continue
        return weeks
    return []


def _street_entries(layout: PdfWordLayout) -> list[tuple[str, int]]:
    """Read the green-waste street list: [(entry, weekday), ...].

    Some towns print a "Zöld utcajegyzék" on the back: "Szerda: Ady Endre
    utca, Álmos utca, ..." as running text wrapped over several lines, one
    paragraph per green-waste weekday. A street split by house numbers is one
    entry ("Dr. Holló Lajos utca 1-41, 2-42"). Some wrapped lines end an entry
    without a comma, which a trailing street-type word ("utca", "tér", ...) or
    house number gives away. The list ends at the next street list heading.
    """
    text = ""
    reading = False
    for page in sorted({line.page for line in layout.lines}):
        for line in _text_lines(layout, page):
            folded = lookups.normalize_loose(line)
            if folded.endswith("utcajegyzek"):
                reading = folded == "zold utcajegyzek"
                continue
            if not reading or re.search(r"napjatol", folded):
                continue
            if not text:
                text = line.strip()
                continue
            last = lookups.normalize_loose(text).rsplit(" ", 1)[-1]
            ends_entry = last in _STREET_SUFFIXES or last[-1:].isdigit()
            separator = ", " if ends_entry and not text.endswith(",") else " "
            text = f"{text}{separator}{line.strip()}"

    entries: list[tuple[str, int]] = []
    sections = re.split(r"(?:^|,?\s)(Hétfő|Kedd|Szerda|Csütörtök|Péntek)\s*:", text)
    for name, body in zip(sections[1::2], sections[2::2], strict=True):
        weekday = recurrence.weekday(name)
        if weekday is None:
            continue
        for part in body.split(","):
            part = re.sub(r"\s+", " ", part).strip(" .")
            if not lookups.normalize_loose(part):
                continue
            if part[0].isdigit() and entries and entries[-1][1] == weekday:
                entries[-1] = (f"{entries[-1][0]}, {part}", weekday)
            else:
                entries.append((part, weekday))
    return entries


def _street_name(entry: str) -> str:
    """The entry without house numbers: "Nádasdy utca 1-5, 2-10" -> "nadasdy utca"."""
    return re.sub(r"(\s\d.*)$", "", lookups.normalize_loose(entry))


def _green_weekday(entries: list[tuple[str, int]], street: str) -> int:
    wanted = lookups.normalize_loose(street)
    for match in (
        lambda entry: lookups.normalize_loose(entry) == wanted,
        lambda entry: _street_name(entry) == wanted,
        lambda entry: _street_name(entry).rsplit(" ", 1)[0] == wanted,
    ):
        found = [(entry, day) for entry, day in entries if match(entry)]
        if len({day for _, day in found}) == 1:
            return found[0][1]
        if found:
            raise SourceArgumentNotFoundWithSuggestions(
                "street", street, sorted({entry for entry, _ in found})
            )
    raise SourceArgumentNotFoundWithSuggestions(
        "street", street, sorted({entry for entry, _ in entries})
    )


def _weekly(year: int, weekday: int) -> list[datetime.date]:
    first = datetime.date(year, 1, 1)
    first += datetime.timedelta(days=(weekday - first.weekday()) % 7)
    return recurrence.recurring_within(
        first,
        recurrence.WEEKLY,
        not_before=first,
        until=datetime.date(year, 12, 31),
    )


def _rows(
    layouts: list[Any], source: BaseSource | None = None
) -> Iterator[tuple[datetime.date, str]]:
    asked = source.params if source else {}
    params, general_days = _split_general_days(asked)
    if general_days:
        _check_general_days(layouts[0], general_days, asked)
    try:
        town = towns.town_rows(layouts[0], params)
    except ValueError as error:
        raise _not_supported(params) from error
    if town is not None:
        yield from town
        for day in sorted(general_days):
            dates = _general_dates(layouts[0], town[0][0].year, day)
            yield from ((date, GENERAL) for date in dates)
        return
    if lookups.normalize_loose(params.get("city") or "") == _KECSKEMET:
        yield from kecskemet.read_kecskemet(layouts[0].words, params.get("district"))
        return
    blocks = _GRID(layouts, source)
    if any(len(_weekday_rows(block)) > 1 for block in blocks):
        raise _not_supported(params)
    layout = layouts[0]
    # Where the note lists several days and no table is per weekday (Szekszárd),
    # a weekday as district names the mixed-waste day, not a table.
    day = recurrence.weekday(str(params.get("district") or ""))
    days = _general_notes(layout).get("", set())
    by_weekday = any(
        recurrence.weekday(_block_name(b).split(" ")[0]) is not None for b in blocks
    )
    chosen = params
    if day in days and len(days) > 1 and not by_weekday:
        chosen = {**params, "district": None}
    block = _select(blocks, chosen)
    # One round of one block runs on one weekday. Rows of several weekdays
    # read into one block (a town that prints its weekdays inside the table)
    # would give the household another weekday's dates.
    for label in (SELECTIVE, PAPER, GREEN):
        days = Counter(date.weekday() for date, row in block.rows if row == label)
        response_shape.expect(
            len(days) < 2 or days.most_common(2)[1][1] < 0.2 * days.total(),
            source_name=response_shape.source_name(source),
            detail=f"{label} rows of several weekdays in one table block",
        )
    # The general waste day: the block's weekday, or in a town with one table
    # but several collection days, the weekday given as district.
    weekday = recurrence.weekday(_block_name(block).split(" ")[0])
    if weekday is None:
        weekday = recurrence.weekday(str(params.get("district") or ""))

    yield from (
        (date, label) for date, label in block.rows if label not in (GREEN, TREE)
    )

    general = general_days or _general_weekdays(layout, params)
    if weekday is not None and not general_days:
        general &= {weekday}
    if len(general) == 1 or general_days:
        for day in sorted(general):
            dates = _general_dates(layout, block.year, day)
            yield from ((date, GENERAL) for date in dates)
    elif not general:
        dates = _general_rule_dates(layout, block.year, params)
        yield from ((date, GENERAL) for date in dates)

    # Where a street list assigns green waste to a weekday by street, the
    # green rows come from that weekday's block, not the general waste day's.
    entries = _street_entries(layout)
    green_block = block
    trees = [date for date, label in block.rows if label == TREE]
    if entries:
        street = params.get("street")
        if not street:
            # The tree days with one date for the whole town need no street.
            printed = towns.tree_dates(layout, None)
            yield from ((date, TREE) for date in sorted({*trees, *printed}))
            return
        green = _green_weekday(entries, street)
        green_block = next(
            (
                other
                for other in blocks
                if recurrence.weekday(_block_name(other).split(" ")[0]) == green
            ),
            block,
        )
    greens = [date for date, label in green_block.rows if label == GREEN]
    yield from ((date, GREEN) for date in greens)
    # A tree collection on a green-waste day is one collection (Nyárlőrinc).
    green_day = recurrence.weekday(_block_name(green_block).split(" ")[0])
    printed = towns.tree_dates(layout, green_day if green_day is not None else weekday)
    yield from ((date, TREE) for date in sorted({*trees, *printed} - set(greens)))

    # Towns without a "fenyőgyűjtés" row print the Christmas-tree weeks as
    # text; the trees go out on the green-waste day of those weeks.
    if green_day is None or trees:
        return
    for start, end in _tree_weeks(layout):
        date = start + datetime.timedelta(days=(green_day - start.weekday()) % 7)
        # A tree week's day is often a green-waste day already (Baja).
        if date <= end and date not in greens:
            yield date, TREE


@final
class Source(BaseSource):
    TITLE = "DTKH Nonprofit Kft."
    DESCRIPTION = (
        "Source for the waste collection calendars of the settlements served by DTKH."
    )
    URL = "https://dtkh.hu"
    COUNTRY = "hu"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.RECYCLABLES,
        wt.PAPER,
        wt.GENERAL_WASTE,
        wt.GARDEN_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Agasegyhaza": {"city": "Ágasegyháza"},
        "Lakitelek udulo": {"city": "Lakitelek", "district": "Lakitelek - üdülő"},
        "Dunaharaszti, Kedd": {"city": "Dunaharaszti", "district": "Kedd"},
        "Kiskunfelegyhaza, Thursday, Petofi Sandor utca": {
            "city": "Kiskunfélegyháza",
            "district": "Thursday",
            "street": "Petőfi Sándor utca",
        },
        "Kecskemet, Petofivaros, Wednesday": {
            "city": "Kecskemét",
            "district": "Petőfiváros (szerda)",
        },
        "Kecskemet, blocks of flats": {
            "city": "kecskemet",
            "district": "Társasházi Belváros",
        },
        "Dunapataj Szelid": {"city": "Dunapataj", "district": "Szelid, hétfő"},
        "Gyal": {"city": "Gyál", "street": "Ady E. u."},
        "Kalocsa": {"city": "Kalocsa", "district": "Kedd (szerda)"},
        "Kiskunhalas": {"city": "Kiskunhalas", "district": "Péntek"},
        "Mindszent": {"city": "Mindszent", "district": "Csütörtök"},
        "Paks": {"city": "Paks", "district": "Hétfő"},
        "Forraskut, outer area": {"city": "Forráskút", "district": "külterület"},
        "Morahalom, north": {"city": "Mórahalom", "district": "Észak"},
        "Vecses": {"city": "Vecsés", "district": "Sárga körzet (kedd)"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"city": "Budapest"},
        "Unknown district": {"city": "Baja", "district": "Szombat"},
        "Kecskemet without district": {"city": "Kecskemét"},
        "Szeged, a calendar per postcode": {"city": "Szeged"},
    }

    PARAMS = (
        config_params.city(),
        config_params.district(optional=True),
        config_params.street(optional=True),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as listed at https://dtkh.hu/telepules, e.g. "
            '"Kiskunfélegyháza". Where the yearly calendar (Hulladéknaptár) '
            "prints one table per collection weekday or per area, also enter "
            "yours as district: the weekday your general waste (vegyes "
            "hulladék) is collected (Hétfő = Monday, Kedd = Tuesday, Szerda = "
            "Wednesday, Csütörtök = Thursday, Péntek = Friday; either name "
            'works), or the area as printed, e.g. "Lakitelek - üdülő"; a '
            "wrong or missing district lists the possible ones. Where the "
            "calendar gives the general waste day by area, enter the area, e.g. "
            '"kertváros" (Kiskunlacháza), "Dömsöd üdülő" or "belterület" '
            "(inner area); where no area is named after the settlement itself, "
            "general waste is left out without it. Outer areas with a rule of their own "
            'work too: "külterület" (Forráskút, Ruzsa, Üllés, Zsombó), the name '
            'printed beside it, e.g. "Mező dűlő" (Bordány), or '
            '"III.-IV. körzet" (Ásotthalom). '
            "In Mórahalom enter your side, "
            '"Észak" (north) or "Dél" (south); without it only green waste is '
            'given. In Vecsés enter your colour district, e.g. "Sárga körzet", '
            "and add your general waste weekday in brackets, "
            '"Sárga körzet (kedd)"; its green waste is not given. Towns that '
            "print a green-waste street list (Zöld utcajegyzék, e.g. "
            "Kiskunfélegyháza) collect green waste by street: enter your street "
            'as printed there, e.g. "Petőfi Sándor utca", or the full entry '
            'where a street is split by house numbers ("Nádasdy utca 1-5, '
            '2-10"); leave it empty to skip green waste. In Kecskemét enter your '
            'district (városrész) as printed in the calendar, e.g. "Petőfiváros", '
            'for a block of flats "Társasházi Belváros". The calendar does not say '
            "when your general waste is collected: add the weekday in brackets, "
            'e.g. "Petőfiváros (szerda)", or several, "(hétfő, csütörtök)"; '
            "without it general waste is left out.\n\n"
            "Where the calendar names several general waste days without saying "
            "whose they are (e.g. Dunavarsány, Dunavecse, Fadd, Lajosmizse, "
            'Szekszárd), enter your own as district, e.g. "Kedd"; without it '
            "general waste is left out. If you already enter another day there, add "
            'it in brackets, "Kedd (szerda)", or several, "(hétfő, csütörtök)". '
            "This is needed in Dunapataj, Kalocsa, Kiskunhalas, Mindszent and Paks, "
            "where the district is the weekday of your green waste (Kalocsa, "
            "Kiskunhalas), of your selective waste (Mindszent, Paks) or of both "
            "(Dunapataj), and in Jánoshalma if your general waste goes on another "
            "day. In Kalocsa and Kiskunhalas selective waste is not given. In Gyál "
            "enter your street.\n\n"
            "Not supported: Szeged (use the source of Szegedi "
            "Hulladékgazd. Nonprofit Kft.) and misprinted calendars (Sándorfalva and "
            "Újszentiván in 2026)." + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://dtkh.hu/telepules oldalon "
            "szerepel, például „Kiskunfélegyháza”. Ha az éves hulladéknaptárban a "
            "szállítás napja vagy a terület szerint több táblázat van, a „Körzet” "
            "mezőt is töltsd ki: azt a napot írd be, amikor a vegyes hulladékot "
            "viszik („Hétfő”, „Kedd”, „Szerda”, „Csütörtök” vagy „Péntek”), vagy a "
            "területet úgy, ahogy a naptárban áll, például „Lakitelek - üdülő”. Ha a "
            "körzet hibás vagy hiányzik, a hibaüzenet felsorolja a lehetségeseket. "
            "Ahol a naptár a vegyes hulladék napját területenként adja meg, a "
            "területet írd be, például „kertváros” (Kiskunlacháza), „Dömsöd üdülő” "
            "vagy „belterület”; ahol egyik terület sem viseli magának a településnek "
            "a nevét, enélkül a vegyes hulladék kimarad. A külön szabály szerint járó "
            "külterületek is megadhatók: „külterület” (Forráskút, Ruzsa, Üllés, "
            "Zsombó), a mellette álló név, például „Mező dűlő” (Bordány), vagy "
            "„III.-IV. körzet” (Ásotthalom). Mórahalmon az oldaladat add "
            "meg, „Észak” vagy „Dél”; enélkül csak a zöldhulladék jelenik meg. "
            "Vecsésen a színes körzetedet írd be, például „Sárga körzet”, és mögé "
            "zárójelben a vegyes hulladék napját: „Sárga körzet (kedd)”; a "
            "zöldhulladék dátumai itt nem jelennek meg. "
            "Ahol a naptárban zöld utcajegyzék is van (például Kiskunfélegyháza), a "
            "zöldhulladék napja utcánként más: az „Utca” mezőt úgy töltsd ki, ahogy "
            "ott áll, például „Petőfi Sándor utca”, vagy a teljes bejegyzéssel, ha az "
            "utca házszám szerint meg van osztva („Nádasdy utca 1-5, 2-10”). Ha "
            "üresen hagyod, a zöldhulladék dátumai nem jelennek meg. Kecskeméten a "
            "„Körzet” mezőbe a városrészedet írd, úgy, ahogy a naptárban szerepel, "
            "például „Petőfiváros”, társasháznál „Társasházi Belváros”. A naptár nem "
            "írja, hogy nálad melyik nap viszik a vegyes hulladékot, ezért tedd mögé "
            "zárójelben a napot, például „Petőfiváros (szerda)”, vagy ha több van, "
            "„(hétfő, csütörtök)”. Enélkül a vegyes hulladék kimarad.\n\n"
            "Ahol a naptár több vegyes napot sorol fel, de nem írja, melyik kié "
            "(például Dunavarsány, Dunavecse, Fadd, Lajosmizse, Szekszárd), a "
            "„Körzet” mezőbe a saját napodat írd, például „Kedd”; enélkül a vegyes "
            "hulladék kimarad. Ha a mezőben már egy másik nap áll, a vegyes napját "
            "zárójelben tedd mögé: „Kedd (szerda)”, vagy ha több van, „(hétfő, "
            "csütörtök)”. Erre van szükség Dunapatajon, Kalocsán, Kiskunhalason, "
            "Mindszenten és Pakson, ahol a körzet az a nap, amikor nálad a "
            "zöldhulladékot (Kalocsa, Kiskunhalas), a szelektívet (Mindszent, Paks) "
            "vagy mindkettőt (Dunapataj) viszik, és Jánoshalmán, ha a vegyest másik "
            "napon viszik. Kalocsán és Kiskunhalason a szelektív nem jelenik meg. "
            "Gyálon az utcádat add meg.\n\n"
            "A forrás nem kezeli Szegedet (ahhoz a Szegedi Hulladékgazd. Nonprofit "
            "Kft. forrását használd) és a hibásan nyomtatott naptárakat (2026-ban "
            "Sándorfalva és Újszentiván)." + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.Request(
        lambda city_id, pdf_url, **_: pdf_url,
        before=(
            retrievers.Lookup(_SETTLEMENTS_URL, pick=_city_id),
            retrievers.Lookup(
                _CHOOSE_URL,
                method="POST",
                data=lambda city_id, **_: {
                    "id_city": city_id,
                    "referer": _SETTLEMENTS_URL,
                },
                pick=_calendar_url,
            ),
        ),
    )
    parse = towns.LayoutParser(min_words=100)
    preprocess = staticmethod(_rows)
    transform = ICSTransformer(
        type_value_map={
            GENERAL: wt.GENERAL_WASTE,
            SELECTIVE: wt.RECYCLABLES,
            PAPER: wt.PAPER,
            GREEN: wt.GARDEN_WASTE,
            TREE: wt.GARDEN_WASTE,
            kecskemet.MIXED: wt.GENERAL_WASTE,
            kecskemet.SELECTIVE: wt.RECYCLABLES,
            kecskemet.GREEN: wt.GARDEN_WASTE,
            kecskemet.TREE: wt.GARDEN_WASTE,
        }
    )
