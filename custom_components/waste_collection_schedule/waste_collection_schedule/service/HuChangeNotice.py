"""Mid-year change notices published beside an annual calendar (TAPPE).

A settlement's calendar search links, next to the annual calendar, a second PDF
labelled with the month it applies from ("Naptár link (Novembertől)"). Two
kinds are known:

* a full notice ("Érvényes: 2026. november 02-től, ... december 31-ig") with a
  table of new dates, new mixed-waste days and often new districts;
* a year-end notice, a few statements about single holiday moves ("2026. 12.
  24. ... LESZ gyűjtés, azaz NEM LESZ ÁTHELYEZÉS!").

:func:`read_notice` reads one and :meth:`Notice.apply` puts it on the annual
calendar's rows. The rule throughout: a waste type is kept from the annual
calendar only where the notice does not name it or says it is unchanged, and is
replaced only where the notice's new days are read completely. Otherwise its
annual dates are left out from the day the notice takes effect, as is every
type of a notice that cannot be read.

:class:`LinkListRetriever` fetches the calendar and notice links a listing
request returns, and :class:`ChangeNotices` marks and reads the notices for
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
"""

from __future__ import annotations

import datetime
import logging
import re
from collections import Counter
from collections.abc import Callable
from typing import Any, NamedTuple

from waste_collection_schedule import parsers, recurrence, retrievers
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.parsers import PdfWordLayout

_LOGGER = logging.getLogger(__name__)

MIXED = "Vegyes"
SELECTIVE = "Szelektív"
GREEN = "Zöldhulladék"
_ALL = frozenset({MIXED, SELECTIVE, GREEN})

# The query parameter that tells a notice apart, "2026-11": the file server
# ignores it, and the response's URL keeps it.
_MARK = "valtozas"
_MARKED = re.compile(rf"[?&]{_MARK}=(20\d\d)-(\d\d)")

_VALID_FROM = re.compile(
    r"Érvényes:\s*(20\d\d)\.\s*(\w+)\s+(\d{1,2})\.?\s*-\s?t[őó]l", re.IGNORECASE
)
_YEAR_END = re.compile(
    r"változás az év végi hulladékgyűjtési rendben|"
    r"ünnepi áthelyezések az alábbiak szerint módosul",
    re.IGNORECASE,
)
_DATE = re.compile(
    r"(20\d\d)\.\s?(\d{1,2})\.\s?(\d{1,2})(?!\d)\.?(?:\s?-\s?(?:[áé]n|r[ae])\b)?"
)
_CODE = re.compile(r"\b(?:K|SZ|Sz|Z)-?\d\b")
# (Word prints its bullet as a symbol-font character, U+F0A7 or U+F0B7.)
_BULLET = re.compile("[•\uf0a7\uf0b7]")
_SECTION_END = re.compile(
    r"Kérjük|Megértését|Lomtalanítás|Szolgáltató|A körzetbeosztást"
)
# Every word a statement about a moved day may consist of.
_STATEMENT_WORDS = frozenset(
    "a az eredetileg közölt év elején kiadott naptárban hulladéknaptárban "
    "közöltekkel ellentétben "
    "napon nap péntek pénteki pénteken péntekre csütörtök csütörtöki csütörtökön "
    "csütörtökre szerda szerdai szerdán szerdára kedd keddi kedden keddre hétfő "
    "hétfői hétfőn hétfőre eső körzetben körzet kommunális vegyes szelektív zöld "
    "hulladék hulladékgyűjtés hulladékszállítás gyűjtés gyűjtési lesz azaz nem "
    "áthelyezés áthelyezve áttéve marad továbbra is os".split()
)
_KIND_WORDS = (
    (re.compile(r"kommunális|vegyes", re.IGNORECASE), MIXED),
    (re.compile(r"szelektív", re.IGNORECASE), SELECTIVE),
    (re.compile(r"zöld", re.IGNORECASE), GREEN),
)
# What a full notice says stays as the annual calendar has it.
_KEEPS_SELECTIVE_GREEN = re.compile(
    r"A szelektív és zöldhulladék VÁLTOZATLANUL a 20\d\d\. év elején kiadott "
    r"naptárban meghirdetett időpontokban",
    re.IGNORECASE,
)
_KEEPS_MIXED = re.compile(
    r"A kommunális \(vegyes\) hulladékot változatlanul [^!.]{0,80}"
    r"az eddig megszokott körzetbeosztás szerint gyűjtjük",
    re.IGNORECASE,
)
_SAME_MIXED_DAY = re.compile(
    r"Vegyes hulladékgyűjtési nap:\s*\w+\s*\(változatlan\)", re.IGNORECASE
)
_REGROUPED = re.compile(r"körzetbe|körzetei", re.IGNORECASE)
# "2026. október 14-től kezdődően, a kommunális (vegyes) hulladék gyűjtési
# napja péntekről, SZERDÁRA változik."
_NEW_MIXED_DAY = re.compile(
    r"(20\d\d)\.\s*(\w+)\s+(\d{1,2})\s?-\s?t[őó]l kezdődően, a kommunális "
    r"\(vegyes\) hulladék gyűjtési napja \w+r[óő]l, (\w+?)r[ae] változik",
    re.IGNORECASE,
)
_NEW_WEEKDAY = {
    "hétfő": 0,
    "keddr": 1,
    "kedd": 1,
    "szerdá": 2,
    "csütörtök": 3,
    "péntek": 4,
}
_REPLACED_DAY = re.compile(r"(\d{1,2})\.?")


class Statement(NamedTuple):
    """One single-day change: ``old`` is ``None`` for "collected on ``new``"."""

    kinds: frozenset[str]
    codes: frozenset[str]
    old: datetime.date | None
    new: datetime.date


class Notice(NamedTuple):
    since: datetime.date
    # Types whose annual dates are left out from ``since`` on.
    dropped: frozenset[str]
    # Types whose whole schedule from ``since`` on is printed here.
    replaced: dict[str, frozenset[datetime.date]]
    statements: tuple[Statement, ...]
    # The notice's words, for the holiday moves it prints.
    text: str = ""
    # Rows of its own table of dates, every day checked against its weekday.
    printed: tuple[tuple[datetime.date, str, str], ...] = ()
    # Mixed-waste weekdays by district: those it says a district number has
    # from now on ("K2 – Kedd (korábban szerdai nap volt)"), and all it lists.
    regrouped: tuple[tuple[str, int], ...] = ()
    weekdays: tuple[tuple[str, int], ...] = ()

    def apply(
        self, rows: list[tuple[datetime.date, str, str]]
    ) -> list[tuple[datetime.date, str, str]]:
        """The annual calendar's ``rows`` as this notice changes them."""
        rows = list(rows)
        dropped = set(self.dropped)
        replaced = dict(self.replaced)
        # A town-wide schedule does not fit rows that differ by district.
        for kind in list(replaced):
            if any(group for _when, k, group in rows if k == kind):
                del replaced[kind]
                dropped.add(kind)
        for statement in self.statements:
            for kind in statement.kinds - dropped - replaced.keys():
                if not _change(rows, kind, statement):
                    dropped.add(kind)
        kept = [
            row
            for row in rows
            if row[0] < self.since or (row[1] not in dropped and row[1] not in replaced)
        ]
        kept += [
            (when, kind, "")
            for kind, days in replaced.items()
            for when in sorted(days)
            if when >= self.since
        ]
        kept += [row for row in self.printed if row[1] in dropped]
        return kept


def _plain(code: str) -> str:
    return code.replace("-", "").upper()


def _change(
    rows: list[tuple[datetime.date, str, str]], kind: str, statement: Statement
) -> bool:
    """Apply one statement to ``rows`` (in place), ``False`` if it cannot be.

    It concerns the districts it names, else every one it fits. "Collected on
    X" replaces that week's day of the district's round, "moved from X to Y"
    moves the day where the calendar still has it on X.
    """
    groups = {group for _when, k, group in rows if k == kind}
    if statement.codes:
        named = {g for g in groups if {_plain(c) for c in _CODE.findall(g)}}
        if named:
            groups = {
                g
                for g in named
                if {_plain(c) for c in _CODE.findall(g)} & statement.codes
            }
            if not groups:
                # (A code of another type's districts, or one not read.)
                return False
    for group in groups:
        days = [when for when, k, g in rows if k == kind and g == group]
        usual = Counter(day.weekday() for day in days).most_common(1)[0][0]
        if statement.old is None:
            week = statement.new.isocalendar()[:2]
            if kind == MIXED and usual != statement.new.weekday():
                continue
            old = [day for day in days if day.isocalendar()[:2] == week]
            if not old:
                continue
        else:
            old = [day for day in days if day == statement.old]
            # A new year's day moved into December: the calendar may list
            # neither, but it is this round's.
            if not old and not (kind == MIXED and usual == statement.old.weekday()):
                continue
        for day in old:
            rows.remove((day, kind, group))
        if (statement.new, kind, group) not in rows:
            rows.append((statement.new, kind, group))
    return True


def _date(year: str, month: str, day: str) -> datetime.date | None:
    number = int(month) if month.isdigit() else recurrence.month(month, "hu")
    try:
        return datetime.date(int(year), number, int(day)) if number else None
    except ValueError:
        return None


def _kinds(text: str) -> frozenset[str]:
    return frozenset(kind for pattern, kind in _KIND_WORDS if pattern.search(text))


def _statement(text: str, intro: frozenset[str]) -> Statement | None:
    """One bullet about a single day, ``None`` unless every word of it is known."""
    dates = [_date(*match.groups()) for match in _DATE.finditer(text)]
    rest = _DATE.sub(" ", text)
    codes = frozenset(_plain(code) for code in _CODE.findall(rest))
    rest = _CODE.sub(" ", rest).casefold()
    words = re.findall(r"[^\W\d_]+", rest)
    kinds = _kinds(rest) or intro
    if not kinds or not set(words) <= _STATEMENT_WORDS or None in dates:
        return None
    rest = " ".join(words).replace("nem lesz áthelyezés", "")
    said = set(rest.split())
    if "nem" in said:
        return None
    if said & {"áthelyezve", "áttéve"}:
        if "lesz" in said or len(dates) != 2:
            return None
        old, new = dates
        assert new is not None
        return Statement(kinds, codes, old, new)
    if "lesz" in said and len(dates) == 1 and dates[0] is not None:
        return Statement(kinds, codes, None, dates[0])
    return None


def _statements(flat: str) -> tuple[list[Statement], set[str]]:
    """The single-day statements, and the types of those that cannot be read."""
    parts = re.split(r"módosul(?:nak)?\s*:", flat)
    section = parts[-1]
    said = re.search(r"tájékoztatjuk, hogy a ([^:]{0,120})$", parts[0], re.IGNORECASE)
    intro = _kinds(said[1]) if said and len(parts) > 1 else frozenset()
    found: list[Statement] = []
    unread: set[str] = set()
    for bullet in _BULLET.split(section)[1:]:
        text = _SECTION_END.split(bullet, maxsplit=1)[0]
        if not _DATE.search(text):
            continue
        statement = _statement(text, intro)
        if statement:
            found.append(statement)
        else:
            unread |= _kinds(text) or intro or _ALL
    return found, unread


def _replaced_cells(
    layout: PdfWordLayout, since: datetime.date
) -> tuple[str, frozenset[datetime.date]] | None:
    """(type, its new dates) of a table of "14. helyett 22." cells.

    ``None`` unless there is one type row with exactly one cell for every month
    from the notice's to December.
    """
    months = {
        (word.page, number): word.x
        for word in layout.words
        if (number := recurrence.month(word.text, "hu")) and word.text.istitle()
    }
    found: dict[int, datetime.date] = {}
    kinds: set[str] = set()
    for word in layout.words:
        if word.text != "helyett":
            continue
        row = sorted(
            (w for w in layout.words if w.page == word.page and abs(w.y - word.y) <= 3),
            key=lambda w: w.x,
        )
        at = row.index(word)
        if not 0 < at < len(row) - 1:
            return None
        new = _REPLACED_DAY.fullmatch(row[at + 1].text)
        heads = [(abs(x - word.x), m) for (p, m), x in months.items() if p == word.page]
        if not new or not _REPLACED_DAY.fullmatch(row[at - 1].text) or not heads:
            return None
        month = min(heads)[1]
        when = _date(str(since.year), str(month), new[1])
        if when is None or month in found:
            return None
        found[month] = when
        kinds |= _kinds(" ".join(w.text for w in row))
    if len(kinds) != 1 or set(found) != set(range(since.month, 13)):
        return None
    return kinds.pop(), frozenset(found.values())


# "Vegyes hulladékgyűjtési napok: K(örzet)1 – HÉTFŐ, K2 – KEDD, ..."; a day
# with a season in brackets is not a whole year's.
_ONE_DAY = re.compile(
    r"\b(?:K\(örzet\)|K)\s?(\d)\s?[–-]\s?(hétfő|kedd|szerda|csütörtök|péntek)\b(?!\s*\()",
    re.IGNORECASE,
)
_MIXED_DAYS = re.compile(
    r"Vegyes hulladékgyűjtési nap(?:ok)?:(?:[^!.]{0,20}?K(?:\(örzet\))?\s?\d\s?[–-]\s?\w+,?)+",
    re.IGNORECASE,
)
# "K2 – Kedd (korábban szerdai nap volt)".
_REGROUPED_DAY = re.compile(
    r"\bK(\d) [–-] (hétfő|kedd|szerda|csütörtök|péntek) \(korábban \w+ nap volt\)",
    re.IGNORECASE,
)
_WEEKDAYS = ("hétfő", "kedd", "szerda", "csütörtök", "péntek")
# "Szelektív K1, K2-es körzet", "Szelektív 1-es körzet (SZ1)", "Zöldhulladék".
_ROW_LABEL = re.compile(
    r"(?P<kind>Szelektív|Zöldhulladék|zöldhulladék)"
    r"(?: (?:(?P<codes>K\d(?:, K\d)*)-\S+ körzet|\d-\S+ körzet \((?P<code>SZ\d)\)))?"
)
# "12. (csütörtök) és 26. (csütörtök)"; "28.! (HÉTFŐ)".
_DAY_CELL = re.compile(r"(\d{1,2})\.!?(?: ?\((\w+)[^)]*\))?")


def _weekday(name: str) -> int:
    return _WEEKDAYS.index(name.casefold())


def _table_rows(
    layout: PdfWordLayout, since: datetime.date
) -> list[tuple[datetime.date, str, str]]:
    """The dates of a notice's table of months, by waste type and district.

    All rows of a type or none: every month from the notice's to December
    needs a cell (dates or a dash), and every date from the notice's day on
    must be followed by its own weekday.
    """
    words = [w for w in layout.words if w.page == 0 and w.text.strip()]
    wanted = range(since.month, 13)
    months = {
        number: word
        for word in words
        if word.text.istitle()
        and (number := recurrence.month(word.text, "hu")) in wanted
    }
    if (
        set(months) != set(wanted)
        or len(months) < 2
        or len({round(w.y) for w in months.values()}) != 1
    ):
        return []
    top = next(iter(months.values())).y
    heads = sorted(w.x for w in months.values())
    left = heads[0] - (heads[1] - heads[0]) / 2
    found: list[tuple[datetime.date, str, str]] = []
    bad: set[str] = set()
    for first in words:
        if not first.text.lower().startswith(("szelektív", "zöldhulladék")):
            continue
        if not (top - 90 < first.y < top and first.x < left):
            continue
        line = sorted(
            (w for w in words if abs(w.y - first.y) <= 3 and w.x >= first.x),
            key=lambda w: w.x,
        )
        label = " ".join(w.text.strip() for w in line if w.x < left)
        named = _ROW_LABEL.fullmatch(label)
        kind = SELECTIVE if first.text.lower().startswith("sze") else GREEN
        if not named:
            bad.add(kind)
            continue
        cells: dict[int, list[str]] = {}
        for word in (w for w in line if w.x >= left):
            month = min(months, key=lambda m: abs(months[m].x - word.x))
            cells.setdefault(month, []).append(word.text.strip())
        if set(cells) != set(wanted):
            bad.add(kind)
            continue
        group = named["codes"] or named["code"] or ""
        for month, cell in cells.items():
            text = " ".join(cell)
            days = list(_DAY_CELL.finditer(text))
            if not days and not re.match(r"[–-]", text):
                bad.add(kind)
            for day in days:
                when = _date(str(since.year), str(month), day[1])
                if when is None:
                    bad.add(kind)
                elif when >= since:
                    said = (day[2] or "").casefold()
                    if said in _WEEKDAYS and _WEEKDAYS.index(said) == when.weekday():
                        found.append((when, kind, group))
                    else:
                        bad.add(kind)
    return [row for row in found if row[1] not in bad]


def read_notice(layout: PdfWordLayout, year: int, month: int) -> Notice:
    """The notice linked as applying from ``month`` of ``year``."""
    flat = " ".join(" ".join(line.text for line in layout.lines).split())
    unreadable = Notice(datetime.date(year, month, 1), _ALL, {}, ())
    valid = _VALID_FROM.search(flat)
    if not valid:
        if not _YEAR_END.search(flat):
            return unreadable
        statements, unread = _statements(flat)
        if not statements and not unread:
            return unreadable
        return Notice(unreadable.since, frozenset(unread), {}, tuple(statements), flat)
    since = _date(*valid.groups())
    if since is None or since.year != year:
        return unreadable
    keeps: set[str] = set()
    if _KEEPS_SELECTIVE_GREEN.search(flat):
        keeps |= {SELECTIVE, GREEN}
    if _KEEPS_MIXED.search(flat) or (
        _SAME_MIXED_DAY.search(flat) and not _REGROUPED.search(flat)
    ):
        keeps.add(MIXED)
    replaced: dict[str, frozenset[datetime.date]] = {}
    if not _REGROUPED.search(flat):
        cells = _replaced_cells(layout, since)
        if cells:
            replaced[cells[0]] = cells[1]
        weekly = _NEW_MIXED_DAY.search(flat)
        if weekly:
            start = _date(*weekly.groups()[:3])
            weekday = _NEW_WEEKDAY.get(weekly[4].casefold())
            if start == since and weekday is not None:
                replaced[MIXED] = frozenset(
                    day
                    for day in (
                        since + datetime.timedelta(n)
                        for n in range((datetime.date(year, 12, 31) - since).days + 1)
                    )
                    if day.weekday() == weekday
                )
    named = _kinds(flat)
    dropped = named - keeps - set(replaced)
    statements, unread = _statements(flat)
    printed = _table_rows(layout, since)
    listed = _MIXED_DAYS.search(flat)
    return Notice(
        since,
        frozenset(dropped | unread),
        replaced,
        tuple(statements),
        flat,
        tuple(printed),
        tuple(
            (f"K{code}", _weekday(day)) for code, day in _REGROUPED_DAY.findall(flat)
        ),
        tuple(
            (f"K{code}", _weekday(day))
            for code, day in _ONE_DAY.findall(listed[0] if listed else "")
        ),
    )


class ChangeNotices:
    """The change notices among a calendar parser's responses."""

    def __init__(self) -> None:
        self.layout = parsers.PdfWordLayoutParser(min_words=20)

    def marks(self, response: Any) -> bool:
        return bool(_MARKED.search(str(getattr(response, "url", ""))))

    def read(self, response: Any, source: BaseSource | None) -> Notice:
        marked = _MARKED.search(str(response.url))
        assert marked is not None
        year, month = int(marked[1]), int(marked[2])
        try:
            notice = read_notice(self.layout(response, source)[0], year, month)
        except Exception as error:
            _LOGGER.warning("A change notice could not be read: %s", error)
            notice = Notice(datetime.date(year, month, 1), _ALL, {}, ())
        if notice.dropped:
            _LOGGER.warning(
                "The change notice from %s does not tell these clearly, so they "
                "are left out from that day on: %s",
                notice.since,
                ", ".join(sorted(notice.dropped)),
            )
        return notice


def marked_params(year: int, month: int) -> dict[str, str]:
    """The query of a notice's request (see :class:`ChangeNotices`)."""
    return {_MARK: f"{year}-{month:02d}"}


class LinkListRetriever(retrievers.RetrieverFunc):
    """Fetch every document a listing request names, for several targets.

    For each target of ``prepare``'s result, ``links`` (a
    :class:`~waste_collection_schedule.retrievers.Lookup`, called with
    ``(target, context)``) answers the ``(url, query)`` pairs to GET. Unlike
    ``FanOutRetriever`` one listing request can yield several documents.

    ``links`` answers ``None`` for a target whose listing does not know the
    asked entry at all (``[]`` where it knows it but has no document). Such a
    target is skipped; where every target answers ``None``, the error
    ``unlisted(source)`` makes is raised. A URL in ``optional`` that cannot be
    fetched is left out.
    """

    def __init__(
        self,
        *,
        prepare: Callable[[BaseSource], Any],
        targets: Callable[[BaseSource, Any], list[Any]],
        links: retrievers.Lookup,
        unlisted: Callable[[BaseSource], Exception],
        optional: tuple[str, ...] = (),
    ) -> None:
        self.prepare = prepare
        self.targets = targets
        self.links = links
        self.unlisted = unlisted
        self.optional = optional

    def __call__(self, source: BaseSource) -> list[Any]:
        context = self.prepare(source)
        responses = []
        listed = False
        for target in self.targets(source, context):
            links = self.links(source, (target, context))
            if links is None:
                continue
            listed = True
            for url, query in links:
                response = retrievers.Request(
                    url, params=query or None, optional=url in self.optional
                )(source)
                if response is not None:  # an optional document that failed
                    responses.append(response)
        if not listed:
            raise self.unlisted(source)
        return responses
