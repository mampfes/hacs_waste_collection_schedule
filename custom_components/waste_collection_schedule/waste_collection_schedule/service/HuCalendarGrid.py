"""Geometric reader for the MOHU-template Hungarian annual waste calendar.

Since 2023 the local collectors working for the national concessionaire MOHU
publish one PDF per settlement in a common PowerPoint template: the heading
"2026. évi hulladéknaptár - <Település>", a table with a column per month
(twelve, or six in a half-year calendar) and a row per separately collected
waste type ("szelektív", "zöldhulladék"), each cell listing days ("8, 22",
"05,") or full dates ("01.06."), and below it the weekday of the weekly mixed
waste round ("Vegyes hulladékgyűjtési nap: SZERDA").

:mod:`HuWasteCalendar` reads the same template from the PDF's layout text, one
table row per text line. That is not enough where cells wrap onto several
lines, the row label is printed once in the middle of a tall cell, the text
order of the PDF is reversed, or a town prints one row per district. This
module reads the table by geometry instead: words are assigned to a month by
the nearest month header and to a row by the table cell rectangle the row label
sits in (by the midpoint between labels where the row has no cell rectangle).

Rules:

* A two-day window ("09-10") is the first day, when the bin must be out. Any
  other range ("5-9", a week in which the day depends on the street) is not a
  collection day: the row yields nothing.
* Cells list days ("8, 22", "6., 20.", "2.9.16.23.30") or month.day pairs
  ("01.06.", "1. 13."). Remarks ("CSAK FENYŐ", "(szombat)") and footnote
  marks ("27.!", "30*") are skipped; Christmas-tree days stay with the green
  row. A row whose cells give a rule in words ("minden páratlan héten",
  "6. hét") or days out of order yields nothing.
* A collection printed as a rule in words is turned into dates only where the
  whole wording is understood: "MINDEN HÓNAP MÁSODIK ÉS UTOLSÓ CSÜTÖRTÖK",
  "Január 4-től kéthetente, páratlan heteken, Sz1-Hétfő, ...", "... minden
  páros héten, december 18-ig a vegyes hulladékgyűjtés napján" in a table
  cell; with a ``street``, the parity, street-plan and zone rules of the street
  lists. Week parity is that of the ISO week; where the provider's own
  calendar does not show how it counts week 53, that week is left out. Any
  unaccounted word leaves the rule unread.
* The mixed waste day is expanded weekly over the period the calendar covers.
  Where it depends on the street (several weekdays, "HÉTFŐ – PÉNTEK",
  "Szerződés szerint") it is left out. Days by date range are read where the
  ranges cover the year and nothing splits a range by street (several days in
  one range are then all collection days); a range in brackets beside one
  district's day limits that day. A holiday move printed with it
  ("március 29. helyett március 27.") is applied, a start date ("(2026.07.01-
  től)") respected.
* Where a calendar prints several weekdays without saying whose they are, a
  source that knows it from the provider passes ``mixed_days``. It only holds
  while the calendar prints exactly those weekdays.
* A line naming the flats' day beside the houses' ("Társasházak: HÉTFŐ") is
  left aside. Housing zones named after their days ("KEDD (társasházak)") are
  districts of the mixed round (left out where the source has no ``district``
  parameter).
* Towns split into districts or collection programmes print one row per
  district ("Kisterenye" / "Nagybátony, Maconka"; "Szelektív A. program";
  "Vizslás-Újlak- CSÜTÖRTÖK"), one name beside a pair of rows, several rows
  under one type label, or a district code inside the cells ("S1: 12,26",
  "07 (Sz1)", "K1 – HÉTFŐ"). The ``district`` parameter picks the user's
  rows and is required: each name must be a district's full printed name,
  and several are separated by ";". The district is carried on each event as
  its description.
* A row with more collections in a month than one household can have, or
  with pairs of neighbouring days (a town-wide list whose street plan is on
  another page), is rejected.
* In a calendar with districts, a rejected or unreadable row, a waste type
  with and without districts, district lists that only partly agree or an
  incomplete name make the whole document unsupported: no district is ever
  given another one's days.
* Notices printed with the mixed day change its weekly series: days listed one
  by one ("2027. 12. 30., csütörtök ÁTTÉVE 2027. 12. 29., szerdára"), the first
  collections of the year, a weekday changed from a date on. A notice that
  cannot be read removes the days it concerns, and a table by season gives no
  days at all.
* A moved collection announced anywhere in the PDF ("január 1. helyett január
  3.") moves the rows of the types it names, or of every type collected that
  day; where the scope or the new day is unclear the day is dropped.
* A row holding the days of two street groups of the PDF's street plan ("PÁROS
  KEDD:" / "PÁRATLAN SZERDA:") is rejected.
* A change notice ("2026. november 1. napjától ... módosul") passed together
  with the annual calendar replaces that calendar's days from its date on.
* Where the mixed day differs by street and the PDF prints the streets, a
  source with a ``street`` parameter gets the mixed round of that street
  (:func:`read_streets`). The name must be the printed one (case, accents,
  punctuation and the street-type abbreviations aside). A street listed under
  different days, or partly (sides, sections), gets no mixed days; a list that
  cannot be read completely is not used at all.
* With a ``house_number`` parameter, a street split by number ranges or by odd
  and even sides is read for that number; without the number it gets nothing
  that depends on the street, and an error asks for it where there is nothing
  else to give.

:class:`GridCalendarParser` returns ``IcsEvent`` records labelled
:data:`MIXED`, :data:`SELECTIVE`, :data:`GREEN` and :data:`GLASS` for an
``ICSTransformer``.
"""

from __future__ import annotations

import datetime
import logging
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from itertools import combinations, groupby, pairwise, product
from typing import TYPE_CHECKING, Any, NamedTuple
from urllib.parse import unquote, urlsplit

from waste_collection_schedule import lookups, parsers, recurrence
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentException,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequired,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.service.HuStreetTable import (
    PART_URL,
    Listing,
    SeasonStreet,
    SeasonTables,
    ZoneStreet,
    read_column_table,
    read_day_table,
    read_folded_tables,
    read_html_table,
    read_mark_table,
    read_part_tables,
    read_route_page,
    read_row_table,
    read_script_table,
    read_search_table,
    read_sheet_table,
    read_weekday_list,
    read_zone_list,
)
from waste_collection_schedule.service.ICS import IcsEvent

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from collections.abc import Set as AbstractSet

    from waste_collection_schedule.base_source import BaseSource
    from waste_collection_schedule.parsers import (
        PdfTextFragment,
        PdfVector,
        PdfWordLayout,
    )
    from waste_collection_schedule.service.HuChangeNotice import ChangeNotices, Notice

_LOGGER = logging.getLogger(__name__)

MIXED = "Vegyes"
SELECTIVE = "Szelektív"
GREEN = "Zöldhulladék"
BULKY = "Lomtalanítás"
GLASS = "Üveg"

# The year in the PDF heading: "2026. évi hulladéknaptár", "2025. 1. féléves",
# "2026 évi hulladéknaptár", "2026. hulladéknaptár".
_PDF_YEAR = re.compile(
    r"(20\d\d)\.?\s*(?:(?:(?:[12]|I{1,2})\.\s*)?(?:fél)?év|hulladéknaptár)",
    re.IGNORECASE,
)
# A notice changing the schedule during the year: "Tájékoztatjuk, hogy
# Kisdobsza településen 2026. november 1. napjától a hulladékszállítási
# menetrend az alábbiak szerint módosul".
_PDF_SINCE = re.compile(
    r"(20\d\d)\.\s*([^\W\d_]+)\s+(\d{1,2})\.\s*napjától.{0,120}?módosul",
    re.IGNORECASE | re.DOTALL,
)
# The settlement as the PDF heading prints it: "hulladéknaptár – Szirák".
_PDF_TITLE = re.compile(r"hulladéknaptár\s*[-–]\s*(\S[^\n]*)", re.IGNORECASE)
# The weekly mixed-waste day under the table (older calendars: "KOMMUNÁLIS";
# also "Vegyes hulladék gyűjtési nap", "... gyűjtési napok").
_MIXED_DAY = re.compile(
    r"(?:Vegyes\s+hulladék\s*gyűjtési|Kommunális\s+hulladék\s+gyűjtési)"
    # ("... hulladék gyűjtési napján" refers to the day, it does not name it.)
    r"\s+nap(?!ján)(?:ok)?\s*:?(.{0,320})",
    re.IGNORECASE | re.DOTALL,
)
# ("Utca" heads a street table; "Bokor utca 1-5" inside the note names an area.)
_MIXED_DAY_END = re.compile(
    r"Kérjük|Szolgáltató|(?-i:Utca)|Lomtalanítás|Hulladékudvar", re.IGNORECASE
)
# How much of the note names the weekday; a holiday note may run on further.
_MIXED_HEAD = 160
# Where the note stops naming the day and starts on exceptions.
_MIXED_HEAD_END = re.compile(r"Áthelyezett|kivéve|Figyelem|áthelyezés", re.IGNORECASE)
# A remark on blocks of flats, whose containers are emptied more often:
# "(társasházak esetében hétfő-péntek)". The day outside it is the houses'.
_MIXED_FLATS = re.compile(r"\([^()]*társasház[^()]*\)", re.IGNORECASE)
# The same as a line of its own: "CSÜTÖRTÖK Társasházak: HÉTFŐ".
_MIXED_FLATS_LINE = re.compile(
    r"\bTársasházak\s*:\s*(?:hétfő|kedd|szerda|csütörtök|péntek|szombat)\b"
    r"(?!\s*(?:[,;/–-]|és\b))",
    re.IGNORECASE,
)
# A part's own day on a line of its own, below the town's: "Vegyes
# hulladékgyűjtési nap Dióspuszta: PÉNTEK".
_PART_LINE = re.compile(
    r"Vegyes\s+hulladék\s*gyűjtési\s+nap[ \t]+(?P<part>[^\W\d_][\w-]*)\s*:\s*"
    r"(?P<day>hétfő|kedd|szerda|csütörtök|péntek|szombat)\b(?!\s*(?:[,;/–-]|és\b))",
    re.IGNORECASE,
)
# The town's own line, to put a part's day on it.
_TOWN_LINE = re.compile(
    r"(Vegyes\s+hulladék\s*gyűjtési\s+nap\s*:\s*)"
    r"(?:hétfő|kedd|szerda|csütörtök|péntek|szombat)\b",
    re.IGNORECASE,
)


def _own_part(text: str, part: str) -> tuple[str, bool]:
    """The text with the mixed-waste day of one part of the town only.

    Where ``part`` has a line of its own, its day replaces the town's and the
    second value is true. The parts' lines are dropped either way.
    """
    lines = list(_PART_LINE.finditer(text))
    text = _PART_LINE.sub("", text)
    for line in lines:
        if _letters(line["part"]) == _letters(part):
            text, found = _TOWN_LINE.subn(rf"\g<1>{line['day']}", text, count=1)
            return text, bool(found)
    return text, False


# "PÉNTEK (01.01. helyett 01.02. szombat)": the weekday in the remark is that of
# the one moved collection.
_MIXED_MOVED = re.compile(
    r"\(\s*\d{1,2}\.\s?\d{1,2}\.?\s+helyett\s+\d{1,2}\.\s?\d{1,2}\.?"
    r"(?:\s+(?:hétfő|kedd|szerda|csütörtök|péntek|szombat|vasárnap))?\s*\)",
    re.IGNORECASE,
)
# Zones by type of housing named after their days: "HÉTFŐ (társasházas övezet),
# CSÜTÖRTÖK (családi házas övezet és társasházas övezet)".
_ZONE_NAME = r"(?:családi házas övezet|társasházas övezet|társasházak)"
_ZONE_DAY = re.compile(
    r"(hétfő|kedd|szerda|csütörtök|péntek|szombat)\s*"
    rf"\(\s*({_ZONE_NAME}(?:\s+és\s+{_ZONE_NAME})*)\s*\)\s*[,;]?\s*",
    re.IGNORECASE,
)
# A mixed line that sends the reader elsewhere ("2026-ban megszokott ürítési
# napokon; lásd a hátoldalon") or names a round that is not weekly: a weekday
# met after these words is not the day.
_MIXED_NO_DAY = re.compile(
    r"megszokott|lásd|hátoldal|(?:páros|páratlan)\s+(?:naptári\s+)?h[eé]t|két\s*het"
    r"|minden\s+második",
    re.IGNORECASE,
)
# One provider's misprint of Thursday, accepted only where it is all the mixed
# line says (no other weekday is spelled like it).
_MIXED_MISPRINT = re.compile(r"\s*csötörtök\s*", re.IGNORECASE)
# A district cell's own statement: "■ Vegyes: minden HÉTFŐ".
_CELL_MIXED = re.compile(r"■\s*Vegyes\s*:([^■\n]*)", re.IGNORECASE)
# Streets the mixed round visits on a day of their own.
_MIXED_STREETS = re.compile(r"alábbi\s+utcákban[^.:]{0,20}vegyes", re.IGNORECASE)
# "(2026.03.01-től)": the day applies from that date on.
_MIXED_FROM = re.compile(r"(20\d\d)\.\s?(\d{1,2})\.\s?(\d{1,2})\.?\s*-?\s*t[őö]l")
# Words that do not name a district in the mixed-waste note.
_MIXED_FILLER = re.compile(
    r"\b(?:és|vagy|valamint|illetve|településrészen|településrész)\b", re.IGNORECASE
)
# A district whose day depends on the season is not a weekly rule.
_MIXED_SEASON = re.compile(
    r"időszak|szezon|télen|nyáron|\d\s*[-–]\s*\D*\d", re.IGNORECASE
)
# A mixed-waste table by season ("Üdülőidőszak: április 1 - szeptember 30.",
# "május 1 - június 30 KEDD, SZOMBAT", "2026.05.01-2026.10.31 HÉTFŐ és PÉNTEK").
_MONTH_NAMES = "|".join(recurrence.month_names("hu"))
_SEASONAL = re.compile(
    rf"üdülő\s*időszak|szezon|(?:{_MONTH_NAMES})\s+\d{{1,2}}\.?\s*[-–]"
    r"|(?<!\d)\d{1,2}\.\s?\d{1,2}\.?(?:\s*-?\s*t[őó]l)?"
    r"\s*[-–]\s*(?:20\d\d\.\s?)?\d{1,2}\.\s?\d{1,2}",
    re.IGNORECASE,
)
# A weekday limited to a season: "HÉTFŐ (04. 15.–10. 31.)",
# "HÉTFŐ (04. 15-től-10. 31-ig)".
_DAY_SEASON = re.compile(
    r"(?P<day>hétfő|kedd|szerda|csütörtök|péntek|szombat)\s*\(\s*"
    r"(?P<from>\d{1,2}\.\s?\d{1,2})\.?(?:\s*-?\s*t[őó]l)?\s*[-–]\s*"
    r"(?P<to>\d{1,2}\.\s?\d{1,2})\.?(?:\s*-?\s*ig)?\s*\)",
    re.IGNORECASE,
)
# The same district's day for the rest of the year, said in words.
_OFF_SEASON = re.compile(
    r"(?P<from>\d{1,2}\.\s?\d{1,2})\.?\s*és\s*(?P<to>\d{1,2}\.\s?\d{1,2})\.?\s*"
    r"közötti\s+időszakban\s+a\s+körzet\s+kommunális\s*(?:\(vegyes\)\s*)?"
    r"hulladék\s+gyűjtési\s+napja\s*:\s*"
    r"(?P<day>hétfő|kedd|szerda|csütörtök|péntek|szombat)\b",
    re.IGNORECASE,
)
# A weekday that only describes the date before it: ", szombat", "szombatra".
_DATE_DAY = re.compile(
    r"^\s*(?:,\s*(?:hétfő|kedd|szerda|csütörtök|péntek|szombat)\w*"
    r"|(?:hétfő|kedd|szerdá|csütörtök|péntek|szombat)(?:ra|re))\b",
    re.IGNORECASE,
)
# A weekday with any case ending: "kedd", "keddről", "HÉTFŐRE", "szerdáról",
# "csütörtöki".
_WEEKDAY = r"(?:hétfő|kedd|szerd[aá]|csütörtök|péntek|szombat|vasárnap)"
# A weekday as a list label, cell or rule prints it: "HÉTFŐ", "Keddi".
_DAY_NAME = r"(?:hétfő|kedd|szerd[aá]|csütörtök|péntek|szombat)"
# A weekday as a rule names it: "Hétfő", "csütörtökön".
_DAY_WORD = r"(?:hétfő|kedd|szerd[aá]|csütörtök|péntek|szombat)\w*"
# "2026. január 2.", "2025.12.29", "12. 24.".
_DATE = rf"(?:20\d\d\.\s?)?(?:(?:{_MONTH_NAMES})\s+|\d{{1,2}}\.\s?)\d{{1,2}}(?!\d)\.?"
_DATE_PARTS = re.compile(
    rf"(?:(20\d\d)\.\s?)?(?:({_MONTH_NAMES})\s+|(\d{{1,2}})\.\s?)(\d{{1,2}})(?!\d)",
    re.IGNORECASE,
)
# A move: "2027. 12. 30., csütörtök ÁTTÉVE 2027. 12. 29., szerdára",
# "03.29. hétfőről 03.27. szombatra", "2027.01.01., péntek - 2026.12.31.,
# csütörtökre". The new day is told apart by its "-ra/-re" weekday.
_MOVE = re.compile(
    rf"(?P<old>{_DATE})(?P<mid>(?:(?!\d{{1,2}}\.\s?\d{{1,2}})[^•]){{0,70}}?)"
    rf"(?P<new>{_DATE})\s*,?\s*(?P<day>{_WEEKDAY})(?:ra|re)\b",
    re.IGNORECASE,
)
# ("2027.08.20-" / "ról 2027.08.21-re" over two lines.)
_FROM_TO = re.compile(
    rf"(?P<old>{_DATE})\s?-\s?r[óő]l\s+(?P<new>{_DATE})\s?-r[ea]\b", re.IGNORECASE
)
# A day announced as moved whose new day the pattern above did not find.
_MOVE_START = re.compile(
    rf"(?P<old>{_DATE})\s*,?\s*(?:[^\d•]{{0,30}}?)"
    rf"(?:áttéve|áthelyezve|{_WEEKDAY}(?:ról|ről))",
    re.IGNORECASE,
)
# "07.05.-től", "2026.02.01. napjától".
_SINCE_DAY = re.compile(
    r"(?<![\d.])(?:(20\d\d)\.\s?)?(\d{1,2})\.\s?(\d{1,2})\.?\s*"
    r"(?:-\s?t[őóo]l\b|napjától)",
    re.IGNORECASE,
)
# "(2026. március 30. után)".
_AFTER_DAY = re.compile(
    rf"(20\d\d)\.?\s*({_MONTH_NAMES})\s+(\d{{1,2}})\.?\s*(?:után|-?\s?t[őo]l)",
    re.IGNORECASE,
)
# "a kommunális gyűjtési nap keddről HÉTFŐRE", "kommunális hulladékgyűjtés napja
# csütörtöki napról hétfői napra", "a kommunális, szelektív, zöld gyűjtési napja
# CSÜTÖRTÖKRE" (the old day not given).
_DAY_CHANGE = re.compile(
    r"(?:kommunális|vegyes)(?P<mid>[^!]{0,90}?)"
    rf"(?:\b(?P<old>{_WEEKDAY})(?:i\s+napról|ról|ről)\s+)?"
    rf"\b(?P<new>{_WEEKDAY})(?:i\s+napra|ra|re)\b",
    re.IGNORECASE,
)
_CHANGE_UNREAD = re.compile(
    r"(?:kommunális|vegyes)(?![^!]{0,90}?(?:szelektív|zöld))[^!]{0,120}?"
    r"(?:változik|módosul)",
    re.IGNORECASE,
)
# The collections around the turn of the year, listed one by one: "Az újév első
# gyűjtési napja 2026.01.09", "Az első keddi szállítási nap: 2026. január 6.",
# "... a szállítási menetrend az alábbiak szerint alakul: 2025. december 29.
# hétfő 2026. január 8. csütörtök".
_NAMED_DAY = re.compile(
    r"(?:első|második|utolsó)\s+(?:gyűjtési\s+napja|\S{0,25}?\s*szállítási\s+nap)"
    rf"\s*:?\s*({_DATE})",
    re.IGNORECASE,
)
_DAY_LIST = re.compile(
    r"alábbiak\s+szerint\s+alakul(?:nak)?[^:]{0,80}:\s*"
    rf"((?:{_DATE}\s*(?:(?!\d)[^\s]+\s+)?)+)",
    re.IGNORECASE,
)
_TRANSITION = re.compile(
    r"(?:első|utolsó)\s+(?:gyűjtési\s+napja|\S{0,25}?\s*szállítási\s+nap)"
    r"|alábbiak\s+szerint\s+alakul",
    re.IGNORECASE,
)
# "2026-ban CSÜTÖRTÖKI NAPRA VÁLTOZIK".
_NEW_DAY = re.compile(
    rf"({_WEEKDAY})i\s+napra\s+változik\s+a\s+kommunális", re.IGNORECASE
)
# The heading of one waste type's list of moves: "Kommunális (vegyes)
# hulladék:", "Szelektív hulladék:".
_MOVE_SECTION = re.compile(
    r"\b(kommunális|vegyes|szelektív|zöld)[^:•\d]{0,30}?hulladék\s*:",
    re.IGNORECASE,
)
# A change of an area's collection day printed above the table: "Ürítési nap
# áthelyezés Sándorfalva külterület: hétfő → kedd".
_AREA_CHANGE = re.compile(
    rf"Ürítési\s+nap\s+áthelyezés(?:ek)?(?P<area>[^→]{{0,60}}?):?\s*"
    rf"(?P<old>{_WEEKDAY})\s*→\s*{_WEEKDAY}",
    re.IGNORECASE,
)
# Words that announce a moved collection, wherever the page prints them.
_MOVE_WORD = re.compile(
    r"helyett|áttéve|áttev\w*|áthelyez\w*|elmarad\w*|pótl[aá]s\w*|→", re.IGNORECASE
)
# Where one notice ends and unrelated text starts.
_NOTICE_END = re.compile(r";|•|Kérjük|Szolgáltató|Lomtalan|Fenyő", re.IGNORECASE)
# The waste types a notice can name ("KOMM." is the mixed round; kitchen waste
# and paper are not read).
_NAMED_TYPE = re.compile(
    r"\b(kommunális|komm\b|vegyes|szelektív|zöld|üveg|konyhai|papír)", re.IGNORECASE
)
# "A 01.01.-jei hulladékgyűjtés": the collection, whatever is collected.
_ANY_TYPE = re.compile(r"\bhulladék(?:gyűjtés|szállítás)\b", re.IGNORECASE)
_FOR_FLATS = re.compile(r"lakótelep|társasház|intézmény", re.IGNORECASE)
# A district code: "K1", "K-2", "Sz3", "V1".
_CODE = re.compile(r"[A-ZÁÉÍÓÖŐÚÜŰ][A-Za-zÁÉÍÓÖŐÚÜŰáéíóöőúüű]{0,2}-?\d{1,2}")
# A district code list before a colon inside a cell: "S1:", "K1, K2:".
_CELL_PREFIX = re.compile(rf"((?:{_CODE.pattern}\s*,\s*)*{_CODE.pattern})\s*:")
# A month.day pair: "01.06.", "01.14", "1. 13.", chained "10.05.10.19.".
_FULL_DATE = re.compile(r"(\d{1,2})\.\s?(\d{1,2})\.?")
_DAY = re.compile(r"\d{1,2}")
# A district code after a day inside a cell: "07 (Sz1)".
_CELL_SUFFIX = re.compile(rf"(\d{{1,2}})\.?\s*\(({_CODE.pattern})\)")
# A row labelled by its district code instead of the waste type: "SZ1 körzet"
# (szelektív), "Z2 körzet" (zöld).
_CODE_LABEL = re.compile(r"(SZ|Z)\d{1,2}")
# A Christmas-tree remark: its days stand before the month's regular ones.
_TREES = re.compile(r"fenyő|karácsonyfa", re.IGNORECASE)
# Remarks inside a cell that are not collection days: "(CSAK FENYŐ)",
# "Fenyő:", "kizárólag fenyőfa", "Karácsonyfa", "(szombat)".
_CELL_NOTE = re.compile(
    r"\([^()]*\)|\b(?:csak|kizárólag|fenyő(?:fa|járat)?|karácsonyfa|gyűjtés|és)\b:?",
    re.IGNORECASE,
)
# Words of a schedule given as a rule in words instead of days ("2027. január
# 04-től minden páratlan héten", "6. hét", "Gyűjtési napok körzetenként a
# további oldalakon"). Such a cell yields no days of its own; the rules that are
# fully understood are read separately (:func:`_rule_row`).
_CELL_RULE = re.compile(
    r"\bh[eé]t\w*|\bminden\b|\bhavonta\b|\w*hetente\b|\bpáros\b|\bpáratlan\b"
    r"|-\s?t[őö]l\b|-\s?ig\b|\balkalom\w*|\bszerint\b|\ba\s+\d\.\s*oldal"
    r"|\d{3,}|\d[^\W\d_]|[^\W\d_]{2,}\d",
    re.IGNORECASE,
)
# Header words of the table's label columns (not districts).
_LABEL_WORDS = {
    "telepules",
    "telepulesresz",
    "tele",
    "pules",
    "neve",
    "hulladek",
    "tipusa",
    "s",
}
# Where a district's name cell starts listing its collection days.
_CELL_DAYS_START = re.compile(r"(?:Vegyes|Szelektív|Zöld\w*|Kommunális)[,:]")
# Rows of waste types this reader does not emit; they still end the row above.
_OTHER_TYPES = (
    "konyhai",
    "biohulladek",
    "lomhulladek",
    "lomtalanitas",
    "kommunalis",
    "papir",
)
# A row that is everybody's: "Az egész településre vonatkozóan".
_EVERYONE = re.compile(r"egész\s+(?:település|város|község)", re.IGNORECASE)
# Text that does not belong in a district's name: cell text or table headings.
# (A weekday can: "Hétfői körzet". A bare one is handled as a hint.)
_NAME_NOISE = re.compile(
    r"\b(?:vegyes|kommunális|szelektív|zöld\b|hulladék|gyűjtés|körzetek\b)"
    r"|[■•]",
    re.IGNORECASE,
)
# Sentences and weekdays printed around an area's name in its own cell.
# Komárom: "a keddi kommunális hulladékgyűjtés területe -Szőny-Észak".
_AREA_LEAD = re.compile(
    r"^(?:a\s+)+(?:(?:hétfő|\w+i)\s+)?(?:kommunális\s+)?hulladékgyűjtés\s+"
    r"(?:területe|ütemterve)\s*-?\s*",
    re.IGNORECASE,
)
# Abony: "HÉTFŐ Gyűjtési körzetek a naptár hátoldalán részletezve találhatóak!".
_AREA_SEE_BACK = re.compile(
    r"\s*Gyűjtési\s+körzetek\s+a\s+naptár\s+hátoldalán\s+részletezve\s+találhatóak!?",
    re.IGNORECASE,
)
# Várpalota: "Inota városrész: vegyes hulladék: SZERDA".
_AREA_DAY = re.compile(
    r"^(?P<name>.+?városrész)\s*:\s*(?:vegyes\s+hulladék\s*:\s*)?"
    r"(?P<days>(?:hétfő|kedd|szerda|csütörtök|péntek)(?:\s*-\s*(?:csütörtök|péntek))?)$",
    re.IGNORECASE,
)
# A district name cut at either end.
_NAME_CUT = re.compile(r"^(?:[,;)\-–]|és\b)|(?:[,;(\-–]|\bés)$")
# Between the places of "Balatonfenyves és Imremajor", "Püski, Dunaremete".
_LIST_JOINT = r"\s*(?:,|\bés\b)\s*"
# More collections of one type than this in a month, on more than two
# weekdays, is a town-wide list.
_MAX_PER_MONTH = 6
# Lines of one wrapped cell are closer than this (points) when the label
# column does not show the line spacing.
_LINE_GAP = 15.0


def _loose(text: str) -> str:
    return lookups.normalize_loose(text)


def _letters(text: str) -> str:
    return _loose(text).replace(" ", "")


@dataclass
class _Row:
    waste_type: str | None
    label: PdfTextFragment
    y0: float
    y1: float
    group: str = ""
    # Whether the table prints a name beside the row (a district, or the
    # settlement itself).
    labelled: bool = False
    # The name beside the row says it is the whole settlement's.
    everyone: bool = False
    # The name as printed, the settlement's own name kept.
    printed: str = ""
    # A further line of the row above ("fenyőgyűjtés" under "zöldhulladék").
    extra: bool = False
    # A filled cell or two ruled lines bound the row, so its name is whole.
    bounded: bool = False
    # The district's mixed-waste weekday, where its name cell states it.
    mixed_day: int | None = None
    # The same, printed as part of the area's own name ("X városrész: KEDD").
    area_day: int | None = None
    # The label-column words inside the row's band (district names).
    names: list[PdfTextFragment] = field(default_factory=list)


class _OwnDay(NamedTuple):
    """A row collected on the district's mixed-waste day."""

    kind: str
    parity: int
    first: datetime.date
    last: datetime.date
    # Further ISO weeks ("45. héten") and days printed as dates.
    weeks: tuple[int, ...]
    dates: tuple[datetime.date, ...]


@dataclass
class Document:
    year: int
    first: datetime.date
    last: datetime.date
    rows: list[tuple[datetime.date, str, str]] = field(default_factory=list)
    town_wide: bool = False
    # A district's name cell states its own mixed-waste day ("■ Vegyes: minden
    # HÉTFŐ ÉS PÉNTEK"): the day under the table is not everyone's.
    mixed_by_district: bool = False
    # Mixed days by zone and season: {zone: [(first, last, weekday)]}, None
    # for a zone whose days the table does not tell.
    seasons: dict[str, list[tuple[datetime.date, datetime.date, int]] | None] = field(
        default_factory=dict
    )
    # The weekday following the mixed label stands in another cell.
    day_elsewhere: bool = False
    # Mixed-waste weekdays stated in the districts' own name cells.
    # The PDF lists streets, which give the mixed day more exactly than a
    # district's name or an unnamed column could.
    street_list: bool = False
    mixed_days: dict[str, int] = field(default_factory=dict)
    # Set for a change notice: the day its schedule replaces the annual one.
    since: datetime.date | None = None
    # A waste type's table row was not read (street-split, town-wide, a rule
    # in words, unreadable).
    dropped: bool = False
    # Waste types with an unnamed row, and those the row says are everybody's.
    everyone: set[str] = field(default_factory=set)
    # Districts whose mixed round the PDF contradicts itself about.
    silent: set[str] = field(default_factory=set)
    # The mixed round is listed by housing zone ("társasházak").
    zoned: bool = False
    # The settlement as asked for.
    name: str = ""
    # Some rows hold for a part only (an excepted area's mixed day, one of
    # two collection systems): without a district the others still answer.
    optional_area: bool = False
    # Why the district layout is not supported; such a document has no rows.
    unsupported: str | None = None
    # Set where a street was asked for and the PDF lists streets: the listed
    # names, and whether the asked one is among them.
    streets: list[str] = field(default_factory=list)
    # Rows given as a rule on the mixed day ("minden páros héten, a vegyes
    # hulladékgyűjtés napján"), expanded once that day is known.
    own_day: list[_OwnDay] = field(default_factory=list)
    # A type's days of the whole town (a street plan tells them apart).
    pooled: dict[str, set[datetime.date]] = field(default_factory=dict)
    # Districts whose mixed days are printed dates, not expanded from a weekday,
    # and the months the calendar's table covers.
    dated_mixed: set[str] = field(default_factory=set)
    covers: set[int] = field(default_factory=set)
    listed: bool = False
    # The asked street is split by house number and none was given.
    needs_number: bool = False
    # The one district whose street list holds the asked street.
    street_district: str | None = None
    # Its districts' streets are listed below headings (:func:`_headed_streets`), and the
    # parts to choose from where the asked one is in several.
    headed: bool = False
    parts: list[str] = field(default_factory=list)
    # The green row's cells by month, where the table has one such row.
    green_cells: dict[int, str] = field(default_factory=dict)
    # The asked street's mixed-waste weekday(s), by a list apart from the table.
    route_days: frozenset[int] = frozenset()
    # A district row without a cell or ruled lines of its own: its name may
    # hold a piece of the next one.
    unbounded: bool = False
    # What the PDF says of a public holiday: a collection moved from it, and
    # (waste types or None for all, district words, New Year only) collected
    # on it as usual.
    holiday_moves: list[_Move] = field(default_factory=list)
    # The houses' mixed days beside blocks of flats' own, in a calendar that
    # names no district: only for a district said to be family houses.
    house_rows: list[tuple[datetime.date, str, str]] = field(default_factory=list)
    as_usual: list[tuple[frozenset[str] | None, str, bool]] = field(
        default_factory=list
    )


def _type_of(text: str) -> str | None:
    word = _loose(text)
    if word.startswith("szelektiv"):
        return SELECTIVE
    # "fenyőgyűjtés": the Christmas-tree round, a second line of the green row.
    # ("zöldhullad" / "k" is a misprinted wrapped label in Királyszentistván.)
    if word.startswith(("zoldhulladek", "zoldhulladk", "fenyogyujtes")):
        return GREEN
    # (BALKOM's narrow column cuts letters off: "zöldhulladé", "zöldhulla" / "ék".)
    if word == "zoldhullade" or word.startswith("zoldhullaek"):
        return GREEN
    if word.startswith("uveghullad"):
        return GLASS
    return None


def _month_of(text: str) -> int | None:
    word = text.strip(".:,")
    if not 3 <= len(word) <= 10:
        return None
    month = recurrence.month(word, "hu", abbreviated=True)
    if month is None and len(word) >= 6:
        # A header too wide for its column loses its last letters to the next
        # line: "Szeptembe" / "r", "Decembe" / "r".
        wide = [
            index
            for index, name in enumerate(recurrence.month_names("hu"), start=1)
            if name.startswith(word.lower())
        ]
        month = wide[0] if len(wide) == 1 else None
    return month


def _cell(item: PdfTextFragment, vectors: Sequence[PdfVector]) -> PdfVector | None:
    """The smallest table cell rectangle containing a word.

    A word on a cell's edge (the first line of a tall label) is looked for one
    point further out, in the cells it is not strictly inside.
    """
    for margin in (0.0, 1.0):
        around = [
            v
            for v in vectors
            if v.x0 - margin <= item.x <= v.x1 + margin
            and v.y0 - margin <= item.y <= v.y1 + margin
        ]
        if around:
            return min(around, key=lambda v: (v.x1 - v.x0) * (v.y1 - v.y0))
    return None


def _complete(columns: list[tuple[float, int]]) -> list[tuple[float, int]]:
    """Fill in one month header the PDF lost between two others.

    A header overflowing its cell ("Szeptember" in a narrow column) can be
    missing from the text; its column is the double-width gap in the row.
    """
    order = [month for _x, month in columns]
    if len(columns) != 11 or order[0] != 1 or order[-1] != 12:
        return columns
    spacing = (columns[-1][0] - columns[0][0]) / 11
    for index, ((x0, m0), (x1, m1)) in enumerate(pairwise(columns)):
        if m1 == m0 + 2 and abs((x1 - x0) - 2 * spacing) < spacing / 2:
            middle = ((x0 + x1) / 2, m0 + 1)
            return [*columns[: index + 1], middle, *columns[index + 1 :]]
    return columns


def _month_columns(words: Sequence[PdfTextFragment]) -> list[tuple[float, int]]:
    """The month header: [(x, month)] for twelve (or six) consecutive months."""
    months = [(w, m) for w in words if (m := _month_of(w.text))]
    # "M árcius", "M ájus": a capital set apart from the rest of its word.
    for word in words:
        if len(word.text) == 1 and word.text.isupper():
            months += [
                (rest, m)
                for rest in words
                if abs(rest.y - word.y) < 2
                and 0 < rest.x - word.x < 30
                and (m := _month_of(word.text + rest.text))
            ]
    for word, _month in months:
        found: dict[int, float] = {}
        for other, month in months:
            if abs(other.y - word.y) < 12:
                found.setdefault(month, other.x)
        columns = _complete(sorted((x, month) for month, x in found.items()))
        order = [month for _x, month in columns]
        if order in (list(range(1, 13)), list(range(1, 7)), list(range(7, 13))):
            return columns
    return []


def _wrapped_labels(
    label_area: Sequence[PdfTextFragment],
) -> dict[int, tuple[PdfTextFragment, str]]:
    """Type labels broken in two by a narrow column.

    "zöld-" above "hulladék", "Zöld hulladék", "zöldhulladé" / "k",
    "szelektí" / "v". Returns (first half, waste type) by the index of the
    second half. "Konyhai zöld és élelmiszer-hulladék" (kitchen waste) is not
    one: there other words stand around the two.
    """
    wrapped: dict[int, tuple[PdfTextFragment, str]] = {}
    for word in label_area:
        start = _letters(word.text)
        if len(start) < 4 or (_type_of(word.text) and start != "zoldhullade"):
            continue
        if any(
            abs(other.y - word.y) < 1.5 and 0 < word.x - other.x < 60
            for other in label_area
        ):
            continue  # "Konyhai zöld": the word continues a longer label
        for index, other in enumerate(label_area):
            kind = _type_of(start + _letters(other.text))
            if kind is None or _type_of(other.text):
                continue
            below = 3 <= word.y - other.y < 16 and abs(other.x - word.x) < 30
            beside = abs(other.y - word.y) < 3 and 0 < other.x - word.x < 60
            if (below or beside) and (start + _letters(other.text)).startswith(
                ("szelektiv", "zoldhulladek", "zoldhulladk", "zoldhullaek")
            ):
                wrapped[index] = (word, kind)
                break
    return wrapped


def _ruled_band(
    label: PdfTextFragment, borders: Sequence[PdfVector], data_left: float
) -> tuple[float, float] | None:
    """The ruled lines just below and above a row label, where the row has both.

    A white cell has no filled rectangle; the lines of the table still tell
    where the row (and the district name in it) begins and ends.
    """
    heights = [
        (v.y0 + v.y1) / 2
        for v in borders
        if v.y1 - v.y0 < 2.5 and v.x0 <= label.x and v.x1 >= data_left
    ]
    below = max((y for y in heights if y < label.y - 1), default=None)
    above = min((y for y in heights if y > label.y + 1), default=None)
    if below is None or above is None or not 10 < above - below < 80:
        return None
    return below, above


def _rows(
    words: Sequence[PdfTextFragment],
    vectors: Sequence[PdfVector],
    header_y: float,
    data_left: float,
    settlement: set[str],
    overhang: float = 0.0,
    vocabulary: AbstractSet[str] = frozenset(),
    borders: Sequence[PdfVector] = (),
) -> list[_Row]:
    # (A day number hanging over the first month's left edge is not a label.)
    label_area = [
        w
        for w in words
        if w.x < data_left
        and w.y < header_y - 2
        and not _overhangs(w, data_left, overhang)
    ]
    # The table's left edge is its first header cell; text further left is a
    # sidebar ("Vegyes hulladékgyűjtési nap: Szerződés szerint" in Jászberény).
    header_cells = [
        w.x
        for w in words
        if w.x < data_left
        and abs(w.y - header_y) < 15
        and (_letters(w.text) in _LABEL_WORDS or _letters(w.text) in settlement)
    ]
    left = min(header_cells) - 30 if header_cells else float("-inf")
    # A ruled line left of the heading is the column's edge: long names fill
    # the column far left of the heading centred in it (Esztergom).
    walls = [
        v.x0
        for v in borders
        if v.x1 - v.x0 < 2.5
        and v.y0 < header_y < v.y1
        and v.x0 < min(header_cells, default=float("-inf"))
    ]
    if walls:
        left = min(left, max(walls))
    # The table ends where the mixed-waste note below it starts. The request
    # beside it ("Kérjük, ... reggel 6 óráig ...") can stand a line higher, and
    # its "6" is not a day.
    footer = [
        w.y
        for w in label_area
        if w.x >= left
        and _loose(w.text).startswith(("vegyes", "kommunalis"))
        and _starts_line(w, label_area)
        # ("Kommunális hulladék" alone is part of a district's name cell.)
        and any(abs(o.y - w.y) < 2 and "gyujtesi" in _letters(o.text) for o in words)
    ]
    footer += [w.y for w in words if w.y < header_y - 2 and _loose(w.text) == "kerjuk"]
    # A second "Hulladék típusa:" heading further down starts another table
    # (Harkány's bulky-waste streets).
    typed_heights = [w.y for w in label_area if _type_of(w.text)]
    footer += [
        w.y
        for w in words
        if w.text == "típusa:"
        and w.y < header_y - 30
        and any(w.y < y for y in typed_heights)
        and not any(y < w.y for y in typed_heights)
    ]
    bottom = max(footer) + 6 if footer else float("-inf")

    wrapped = _wrapped_labels(label_area)
    halves = {id(word): kind for word, kind in wrapped.values()}
    typed: list[tuple[PdfTextFragment, str | None]] = []
    used: set[int] = set(halves)
    codes: dict[int, str] = {}
    # Type labels stand under the "Hulladék típusa" heading; "■ Szelektív:
    # SZERDA" in a district's name cell (Gödöllő) is not one.
    heading = [
        w.x
        for w in words
        if w.x < data_left
        and abs(w.y - header_y) < 15
        and _letters(w.text) in ("hulladek", "tipusa")
    ]
    for index, word in enumerate(label_area):
        if word.y <= bottom:
            continue
        if heading and not min(heading) - 45 <= word.x <= max(heading) + 45:
            continue
        # "A szelektív hulladékot januárban 5-én ... gyűjtjük": a footnote.
        # (Nor is "a zöldhulladékot januárban 8-án ... gyűjtjük".)
        if (
            _beside_word(word, words, "hulladekot")
            or _letters(word.text).endswith("hulladekot")
            # "... csak a szelektív és a zöldhulladékra vonatkoznak."
            or any(
                o.text == "és" and abs(o.y - word.y) < 3 and 0 < o.x - word.x < 60
                for o in words
            )
        ):
            continue
        kind = halves.get(id(word)) or _type_of(word.text)
        # "Zöld" alone under the type heading ("Zöld K1"); kitchen waste is
        # "Konyhai zöld".
        # (Not in Nagykanizsa's zone tables, with their "Papír" and "Műanyag".)
        if (
            kind is None
            and heading
            and word.text == "Zöld"
            and any(_type_of(o.text) == SELECTIVE for o in label_area)
            and not any(_letters(o.text) == "papir" for o in label_area)
            and not any(
                abs(o.y - word.y) < 3
                and 0 < word.x - o.x < 60
                and _letters(o.text) == "konyhai"
                for o in label_area
            )
        ):
            kind = GREEN
        code = _CODE_LABEL.fullmatch(word.text)
        if kind is None and code and _beside_word(word, label_area, "korzet"):
            kind = SELECTIVE if code[1] == "SZ" else GREEN
            codes[id(word)] = word.text
            used.update(
                id(other)
                for other in label_area
                if abs(other.y - word.y) < 3 and _letters(other.text) == "korzet"
            )
        other = _loose(word.text).startswith(_OTHER_TYPES) and _starts_line(
            word, label_area
        )
        if kind is None and not other:
            if index in wrapped:
                used.add(id(word))
            continue
        typed.append((word, kind))
        used.add(id(word))
    typed.sort(key=lambda item: -item[0].y)

    rows: list[_Row] = []
    for index, (label, kind) in enumerate(typed):
        cell = _cell(label, vectors)
        lines = _ruled_band(label, borders, data_left)
        if cell is not None and cell.y1 - cell.y0 < 150:
            y0, y1 = cell.y0, cell.y1
        elif lines is not None:
            y0, y1 = lines
        else:
            above = typed[index - 1][0].y if index else header_y
            # The last row is as tall below its label as the row above it is
            # (without one, at most 30 points); notes follow under the table.
            reach = 1.5 * (above - label.y) if index else 60.0
            below = typed[index + 1][0].y if index + 1 < len(typed) else label.y - reach
            y0, y1 = (label.y + below) / 2, (label.y + above) / 2
        bounded = lines is not None or (cell is not None and cell.y1 - cell.y0 < 150)
        rows.append(_Row(kind, label, max(y0, bottom), y1, bounded=bounded))
    for upper, lower in pairwise(rows):
        if upper.y0 < lower.y1:
            upper.y0 = lower.y1 = (upper.label.y + lower.label.y) / 2
    if not rows:
        return rows

    # A row's district: the other label-column words whose cell covers the row
    # label (a cell covering every row is the settlement name). Words without
    # a cell belong to the row whose band they lie in, or, where the names
    # stand in separate blocks of lines, to the row(s) their block is beside.
    district = []
    top = max(row.y1 for row in rows)
    label_cells = [_cell(row.label, vectors) for row in rows]
    edges = {cell.x0 for cell in label_cells if cell is not None}
    # A first column's heading is centred in it: with the label cells' left
    # edge known, the column reaches as far left of the heading as right.
    first = [x for x in header_cells if edges and x < min(edges)]
    if first:
        left = min(left, 2 * min(first) - min(edges) - 3)
    for word in label_area:
        if id(word) in used or word.y <= bottom:
            continue
        # (Further down "hulladék" is part of a name: "Inota városrész: vegyes
        # hulladék: SZERDA".)
        heading_word = _letters(word.text)
        if heading_word in _LABEL_WORDS and (
            heading_word != "hulladek" or word.y > header_y - 30
        ):
            continue
        cell = _cell(word, vectors)
        # Left of the header's first cell only a table cell bordering the
        # label cells counts (a first column without a heading), not a sidebar.
        if word.x < left and (
            cell is None
            or cell.y1 > top + 1
            or not any(abs(cell.x1 - x0) < 3 for x0 in edges)
        ):
            continue
        # (Nor does the dash that ends a line of such a sidebar: Szeged's
        # "(Baktó–" / "Béketelep –" / "Kombinált köz)".)
        if not _letters(word.text) and any(
            abs(o.y - word.y) < 2 and left - 40 < o.x < left for o in label_area
        ):
            continue
        if cell is not None and (
            len(rows) > 1 and all(cell.y0 - 1 <= r.label.y <= cell.y1 + 1 for r in rows)
        ):
            continue
        district.append((word, cell))
    # Names in a column of their own, left of the type labels, can be told
    # apart as blocks; a name in the label's own cell ("Szelektív: Kecskés
    # telep") lies in its row's band.
    own = min((row.label.x for row in rows), default=0.0) - 25
    loose = [word for word, cell in district if cell is None]
    blocks = _name_blocks([word for word in loose if word.x < own])
    # Lines ruled right across the names' column tell the rows apart better
    # than the gaps between blocks of lines do, where rows of one waste type
    # follow each other (elsewhere a name may stand beside the rows of two).
    runs = [len(list(run)) for _kind, run in groupby(rows, key=lambda r: r.waste_type)]
    if blocks is not None and loose and min(runs) > 1:
        edge = min(word.x for word in loose)
        across = [v for v in borders if v.x0 <= edge]
        if all(_ruled_band(row.label, across, data_left) for row in rows):
            blocks = None
    named: list[tuple[_Row, list[PdfTextFragment]]] = []
    # Which rows of a type each name block was given to.
    given: dict[tuple[str | None, int], list[_Row]] = {}
    for row in rows:
        row.names = [w for w, _c in district if row.y0 - 1 <= w.y <= row.y1 + 1]
        parts = [
            word
            for word, cell in district
            if cell is not None and cell.y0 - 1 <= row.label.y <= cell.y1 + 1
        ]
        parts += [
            word
            for word in loose
            if (blocks is None or word.x >= own) and row.y0 - 1 <= word.y <= row.y1 + 1
        ]
        if blocks is not None:
            beside = _beside(row.label.y, blocks)
            parts += beside
            if beside:
                given.setdefault((row.waste_type, id(beside[0])), []).append(row)
        row.labelled = bool(parts)
        named.append((row, parts))
    # One name beside two rows of a type: the blocks were not told apart.
    for shared in given.values():
        if len(shared) > 1:
            for row in shared:
                row.bounded = False
    # A weekday in the name cells is the districts' mixed-waste day only
    # where every row's cell states one; otherwise it stays in the names.
    stated = [_own_mixed_day(parts) for _row, parts in named]
    for (row, parts), (day, rest) in zip(named, stated, strict=True):
        if all(d is not None for d, _rest in stated):
            row.mixed_day, parts = day, rest
        row.group = _group_name(parts, settlement, vocabulary)
        row.printed = _group_name(parts, set(), vocabulary)
        row.everyone = bool(_EVERYONE.search(" ".join(w.text for w in parts)))
        if id(row.label) in codes:
            row.labelled, row.group = True, codes[id(row.label)]
        row.printed = _area_name(row.printed)[0]
        row.group, row.area_day = _area_name(row.group)
    _inherit_names(rows)
    _name_whole_settlement(rows, [parts for _row, parts in named], settlement)
    for upper, lower in pairwise(rows):
        if _loose(lower.label.text).startswith("fenyo") and upper.waste_type == GREEN:
            lower.labelled, lower.group, lower.extra = upper.labelled, upper.group, True
    return rows


def _names_the_whole(row: _Row, rows: Sequence[_Row], settlement: str) -> bool:
    """Whether a row prints the settlement alone, beside its districts' rows.

    Vasvár's one green row under "Vasvár KELET" and "Vasvár NYUGAT": this says
    whose it is also where the table's lines do not bound the row.
    """
    name = _letters(settlement)
    districts = [_letters(other.printed) for other in rows if other.group]
    return (
        _letters(row.printed) == name
        and bool(districts)
        and all(d != name and d.startswith(name) for d in districts)
    )


def _name_whole_settlement(
    rows: Sequence[_Row],
    parts: Sequence[Sequence[PdfTextFragment]],
    settlement: set[str],
) -> None:
    """Mark a label that names the settlement and its parts beside every row.

    "Balatonfenyves és Imremajor" is one cell beside the "szelektív" and
    "zöldhulladék" rows, which then are everybody's. Only so where no waste
    type has a second row.
    """
    kinds = [row.waste_type for row in rows]
    words = {id(word): word for row_parts in parts for word in row_parts}
    name = _group_name(list(words.values()), set())
    if len(set(kinds)) == len(kinds) and _is_whole_and_parts(name, settlement):
        for row in rows:
            row.group = row.printed = ""
            row.everyone = True


def _inherit_names(rows: Sequence[_Row]) -> None:
    """Give the rows under a named row its name, where the table pairs them.

    Szatymaz prints "I. kerület" beside its "Szelektív" row and leaves the
    first cell of the "Zöldhulladék" row below it empty. That is only read so
    when every name heads the same sequence of waste types ("Szelektív",
    "Zöldhulladék"); otherwise an unnamed row stays unnamed.
    """
    sets: list[list[_Row]] = []
    for row in rows:
        if row.labelled or not sets:
            sets.append([])
        sets[-1].append(row)
    kinds = [[row.waste_type for row in group] for group in sets]
    if (
        len(kinds[0]) < 2
        or any(kind != kinds[0] for kind in kinds)
        or len(set(kinds[0])) != len(kinds[0])
        or not all(group[0].labelled for group in sets)
    ):
        return
    for group in sets:
        for row in group[1:]:
            row.labelled, row.group = True, group[0].group
            row.printed = group[0].printed


def _own_mixed_day(
    parts: list[PdfTextFragment],
) -> tuple[int | None, list[PdfTextFragment]]:
    """The mixed-waste weekday a district's name cell states, and the name.

    Zalaszentgrót prints "KEDD / Kommunális hulladék / Zalaszentgrót I."
    beside district I's rows, Várpalota "Inota városrész: vegyes hulladék:
    SZERDA". The weekday is the district's mixed-waste day, not part of its
    name. Returns ``(None, parts)`` unless the cell names exactly one weekday.
    """
    ordered = sorted(parts, key=lambda w: (-round(w.y), w.x))
    kinds = [
        i
        for i, (word, after) in enumerate(pairwise(ordered))
        if _letters(word.text) in ("kommunalis", "vegyes")
        and _letters(after.text) == "hulladek"
    ]
    days = [
        w for w in ordered if recurrence.weekday(w.text.strip(":,. "), "hu") is not None
    ]
    if len(kinds) != 1 or len(days) != 1:
        return None, parts
    drop = {id(ordered[kinds[0]]), id(ordered[kinds[0] + 1]), id(days[0])}
    weekday = recurrence.weekday(days[0].text.strip(":,. "), "hu")
    return weekday, [word for word in parts if id(word) not in drop]


def _overhangs(word: PdfTextFragment, data_left: float, reach: float) -> bool:
    """Whether a day number hangs over the first month column's left edge."""
    return data_left - reach < word.x <= data_left and bool(
        re.fullmatch(r"\d{1,2}[.,]*", word.text)
    )


def _starts_line(word: PdfTextFragment, others: Sequence[PdfTextFragment]) -> bool:
    """Whether no other label-column word stands left of it on its line.

    "Kommunális hétfő" labels a row; "a hétfő kommunális hulladékgyűjtés
    területe" is a district's name.
    """
    return not any(abs(o.y - word.y) < 2 and o.x < word.x for o in others)


def _beside_word(
    word: PdfTextFragment, others: Sequence[PdfTextFragment], start: str
) -> bool:
    """Whether the next word on the line begins with ``start``."""
    return any(
        abs(other.y - word.y) < 3
        and 0 < other.x - word.x < 60
        and _letters(other.text).startswith(start)
        for other in others
    )


def _name_blocks(
    words: Sequence[PdfTextFragment],
) -> list[list[PdfTextFragment]] | None:
    """District names as blocks of lines, where the label column shows them.

    Tatabánya and Nagyatád print each district's name, wrapped over several
    lines, once beside its "szelektív" and "zöldhulladék" rows. The lines of
    one name are evenly spaced and the names are further apart. ``None`` when
    the spacing does not tell names apart (evenly spaced lines can be one
    wrapped name or one name per row).
    """
    heights = sorted({round(w.y) for w in words}, reverse=True)
    gaps = [a - b for a, b in pairwise(heights) if a - b > 3]
    if not gaps or (min(gaps) <= _LINE_GAP + 5 and max(gaps) < 1.8 * min(gaps)):
        return None
    limit = min(1.25 * min(gaps), _LINE_GAP)
    blocks: list[list[PdfTextFragment]] = []
    for word in sorted(words, key=lambda w: -w.y):
        if blocks and blocks[-1][-1].y - word.y <= limit:
            blocks[-1].append(word)
        else:
            blocks.append([word])
    return blocks


def _beside(
    height: float, blocks: Sequence[Sequence[PdfTextFragment]]
) -> list[PdfTextFragment]:
    """The name block a row label stands beside, if one is clearly nearest."""
    distances = sorted(
        (max(block[-1].y - height, height - block[0].y, 0.0), index)
        for index, block in enumerate(blocks)
    )
    nearest, index = distances[0]
    if nearest > 30 or (len(distances) > 1 and 2 * nearest > distances[1][0]):
        return []
    return list(blocks[index])


def _join_wrapped(texts: Sequence[str], vocabulary: AbstractSet[str]) -> str:
    """Join label words, mending those a narrow cell broke in two.

    "Domonyv" / "ölgy", "Társasház" / "ak", "Őrbottyá" / "n": a short lowercase
    piece, or one that completes a word printed elsewhere in the PDF.
    """
    words: list[str] = []
    for text in texts:
        if (
            words
            and text[:1].islower()
            and words[-1][-1:].isalpha()
            and text.isalpha()  # not an abbreviation ("u.")
            and text not in ("és", "a", "az", "u", "út")
            and (len(text) <= 2 or _letters(words[-1] + text) in vocabulary)
        ):
            words[-1] += text
        else:
            words.append(text)
    return " ".join(words)


def _group_name(
    parts: Sequence[PdfTextFragment],
    settlement: set[str],
    vocabulary: AbstractSet[str] = frozenset(),
) -> str:
    """The district a row's label words name ("" for the settlement itself)."""
    if all(_letters(w.text) in _LABEL_WORDS for w in parts):
        return ""  # a piece of the table heading on its own
    ordered = sorted(parts, key=lambda w: (-round(w.y), w.x))
    # "9224" above "Rajka", "9231Máriakálnok": the postcode is not a name.
    texts = [re.sub(r"^\d{4}(?!\d)", "", w.text) for w in ordered]
    # (The "Hulladék" of the column heading can hang beside the first row.)
    texts = [t for t in texts if t not in ("", "Hulladék", "Hulladéktípus")]
    # "2-ES KÖRZET Vegyes: HÉTFŐ Szelektív, zöld: KEDD", "... KÖRZET ■ Vegyes:
    # minden SZERDA": the name ends where the cell starts listing the days.
    for index, text in enumerate(texts):
        if index and (text == "■" or _CELL_DAYS_START.fullmatch(text)):
            # There a weekday printed beside the type label runs into the name.
            texts = [t for t in texts[:index] if _bare_weekday(t) is None]
            break
    group = _join_wrapped(texts, vocabulary).strip(" ,;:-")
    # "Szelektív hetente" beside a row of flats says how often, not where.
    group = re.sub(r"\bhetente\b\s*", "", group).strip(" ,;:-")
    # "Az egész településre vonatkozóan": the row is everybody's.
    if _EVERYONE.search(group):
        return ""
    letters = _letters(group)
    # The settlement name wrapped onto two lines ("Pusztam-" "onostor"), or
    # misprinted in the label column ("Királszenti" "stván").
    if not letters or any(
        letters in name
        or (
            len(name) > 8
            and name not in letters  # "Zalaszentgrót I." is a district
            and SequenceMatcher(None, letters, name).ratio() > 0.9
        )
        for name in settlement
    ):
        return ""
    if _is_whole_and_parts(group, settlement):
        return group
    # "Esztergom- Kertváros, ..." is the compound "Esztergom-Kertváros" with a
    # space in print: its first half is not the settlement said on its own.
    # (Only at the head of a list: "Tamási- Fornád" alone is the district
    # "Fornád".)
    joined = re.sub(
        r"(\w+)- (?=[A-ZÁÉÍÓÖŐÚÜŰ]\w*,)",
        lambda m: f"{m[1]}-" if _letters(m[1]) in settlement else m[0],
        group,
    )
    name = " ".join(
        part for part in joined.split() if _letters(part) not in settlement
    ).strip(" ,;:-")
    # "Balatonboglár és ...": what is left of the settlement's own phrase.
    return re.sub(r"^(?:és\b\s*)+|(?:\s*\bés)+$", "", name).strip(" ,;:-")


def _is_whole_and_parts(name: str, settlement: set[str]) -> bool:
    """Whether a name lists the settlement itself beside further places."""
    places = re.split(_LIST_JOINT, name)
    return len(places) > 1 and any(_letters(place) in settlement for place in places)


def _bare_weekday(word: str) -> int | None:
    return recurrence.weekday(word.strip("():,.; "), "hu")


def _area_name(name: str) -> tuple[str, int | None]:
    """An area's name without the text around it, and its stated mixed day."""
    name = _AREA_SEE_BACK.sub("", _AREA_LEAD.sub("", name)).strip(" ,;:-")
    match = _AREA_DAY.match(name)
    if not match:
        return name, None
    return match["name"], recurrence.weekday(match["days"], "hu")


def _drop_weekday_hints(rows: Sequence[_Row]) -> None:
    """Forget a "district" that is only the weekday printed beside the label.

    "szelektív (csütörtök)", "PÉNTEK" under "Szelektív" or "páratlan hét
    kedd" tells the round's day. Weekdays name districts only where a waste
    type has several rows.
    """
    for row in rows:
        others = [r for r in rows if r.waste_type == row.waste_type and not r.extra]
        words = row.group.split()
        if (
            len(others) == 1
            and words
            and any(_bare_weekday(w) is not None for w in words)
            and all(
                _bare_weekday(w) is not None
                or _letters(w) in ("paros", "paratlan", "het")
                for w in words
            )
        ):
            row.group = ""


def _clusters(values: Sequence[float], gap: float) -> list[tuple[float, float]]:
    """Group heights into (low, high) runs separated by more than ``gap``."""
    runs: list[tuple[float, float]] = []
    for value in sorted(values, reverse=True):
        if runs and runs[-1][0] - value <= gap:
            runs[-1] = (value, runs[-1][1])
        else:
            runs.append((value, value))
    return runs


def _split_row(
    row: _Row, data: Sequence[PdfTextFragment], settlement: set[str]
) -> list[_Row]:
    """Split a row whose one type label covers several district rows.

    Százhalombatta prints "szelektív" once, in a tall cell, beside two
    "Településrész" rows of wrapped names and days. The days form one block of
    lines per district; each block takes the name lines nearest to it. The row
    is left whole unless every block gets a district name.
    """
    name_lines = sorted({round(w.y, 1) for w in row.names}, reverse=True)
    spacing = [a - b for a, b in pairwise(name_lines) if a - b > 3]
    gap = min(1.5 * min(spacing), _LINE_GAP * 2) if spacing else _LINE_GAP
    heights = [
        w.y for w in data if row.y0 - 1 <= w.y <= row.y1 + 1 and _DAY.search(w.text)
    ]
    blocks = _clusters(heights, max(gap, 12.0))
    if len(blocks) < 2:
        return [row]

    def nearest(word: PdfTextFragment) -> int:
        return min(
            range(len(blocks)),
            key=lambda i: max(blocks[i][0] - word.y, word.y - blocks[i][1], 0.0),
        )

    members: list[list[PdfTextFragment]] = [[] for _ in blocks]
    for word in row.names:
        members[nearest(word)].append(word)
    groups = [_group_name(parts, settlement) for parts in members]
    if not all(groups) or len(set(groups)) != len(groups):
        return [row]
    edges = [
        row.y1,
        *((upper[0] + lower[1]) / 2 for upper, lower in pairwise(blocks)),
        row.y0,
    ]
    return [
        _Row(row.waste_type, row.label, y0, y1, group, labelled=True)
        for (y1, y0), group in zip(pairwise(edges), groups, strict=True)
    ]


def _weekday_rows(row: _Row, data: Sequence[PdfTextFragment]) -> list[_Row]:
    """Split a row whose label covers one line of days per weekday district.

    Püspökladány prints "szelektív" once beside the lines "hétfő", "kedd",
    "csütörtök" and "péntek", each with its own days. Only where the names are
    different bare weekdays and every line of days stands level with exactly
    one of them, each of them with one.
    """
    names = sorted(row.names, key=lambda w: -w.y)
    if (
        len(names) < 2
        or len({_bare_weekday(w.text) for w in names} - {None}) < len(names)
        or any(upper.y - lower.y < 8 for upper, lower in pairwise(names))
    ):
        return [row]
    heights = [
        w.y for w in data if row.y0 - 1 <= w.y <= row.y1 + 1 and _DAY.search(w.text)
    ]
    level = [[y for y in heights if abs(y - name.y) < 3] for name in names]
    if not all(level) or sum(map(len, level)) != len(heights):
        return [row]
    edges = [row.y1, *((a.y + b.y) / 2 for a, b in pairwise(names)), row.y0]
    # ("Hétfő": a district's name starts with a capital.)
    return [
        _Row(
            row.waste_type,
            row.label,
            y0,
            y1,
            name.text.capitalize(),
            labelled=True,
            printed=name.text.capitalize(),
            bounded=True,
        )
        for name, (y1, y0) in zip(names, pairwise(edges), strict=True)
    ]


def _lines(words: Sequence[PdfTextFragment]) -> list[str]:
    """The text lines of one cell, top to bottom."""
    lines: list[tuple[float, list[PdfTextFragment]]] = []
    for word in sorted(words, key=lambda w: -w.y):
        if lines and lines[-1][0] - word.y < 2.5:
            lines[-1][1].append(word)
        else:
            lines.append((word.y, [word]))
    return [
        " ".join(w.text for w in sorted(line, key=lambda w: w.x)) for _y, line in lines
    ]


def _clean(text: str) -> str:
    """Cell text without remarks and footnote marks ("27.!", "30*")."""
    return re.sub(r"(?<=[\d.])\s*[!*]+", " ", _CELL_NOTE.sub(" ", text))


def _day_numbers(text: str, trees: bool = False) -> list[int] | None:
    """The day numbers in a cell's text; ``None`` for a range of days.

    "09-10" is a two-day window: the bin goes out on the first day. "30-" /
    "-01" is such a window running into the next month. "5-9" (a week in
    which the day depends on the street) is not a collection day, but the
    Christmas trees (``trees``) of a window of three days are out by its
    first day too: "CSAK FENYŐ: 6-8., 12.".
    """
    longest = 2 if trees else 1
    for first, last in re.findall(r"(\d{1,2})\s*[-–]\s*(\d{1,2})", text):
        if not 1 <= int(last) - int(first) <= longest:
            return None
    text = re.sub(r"(\d{1,2})\s*[-–]\s*\d{1,2}", r"\1", text)
    text = re.sub(r"(?<![\d.])[-–]\s*\d{1,2}", " ", text)
    return [int(day) for day in _DAY.findall(text)]


def _ascending(days: Sequence[int] | None) -> bool:
    if days is None:
        return False
    return all(a < b for a, b in pairwise(days)) and all(1 <= d <= 31 for d in days)


def _cell_days(lines: Sequence[str], trees: bool = False) -> list[int] | None:
    """The days a cell lists, or ``None`` when they are out of order.

    With ``trees`` the cell may hold two lists: the Christmas-tree days and
    the regular ones ("CSAK FENYŐ 13., 19., 04., 11., 18., 25.").

    A cell too narrow for its list breaks it anywhere, also inside a number:
    "2.5.9.12.16.1" / "9.23.26" is 2, 5, 9, 12, 16, 19, 23, 26. The lines are
    joined without a space when only that gives ascending days.
    """
    days = _day_numbers(" ".join(lines), trees)
    if _ascending(days):
        return days
    glued = lines[0] if lines else ""
    for line in lines[1:]:
        joint = glued[-1:].isdigit() and (line[:1].isdigit() or line[:1] == ".")
        glued += line if joint else " " + line
    days = _day_numbers(glued, trees)
    if _ascending(days):
        return days
    days = _day_numbers(" ".join(lines), trees)
    if trees and days and all(1 <= day <= 31 for day in days):
        runs = sum(a >= b for a, b in pairwise(days))
        return sorted(set(days)) if runs == 1 else None
    return None


def _segments(lines: Sequence[str]) -> list[tuple[tuple[str, ...], list[str]]]:
    """Split a cell at its district prefixes: "K1, K2: 15., 29. K3: 29.".

    Returns [(district codes, text lines)]; text before the first prefix (or a
    cell without prefixes) has no codes.
    """
    segments: list[tuple[tuple[str, ...], list[str]]] = [((), [])]
    for line in lines:
        position = 0
        for match in _CELL_PREFIX.finditer(line):
            segments[-1][1].append(line[position : match.start()])
            codes = tuple(
                code.replace(" ", "").replace("-", "")
                for code in re.split(r"\s*,\s*", match[1])
            )
            segments.append((codes, []))
            position = match.end()
        segments[-1][1].append(line[position:])
    return [
        (codes, [text.strip() for text in texts if text.strip()])
        for codes, texts in segments
        if codes or any(text.strip() for text in texts)
    ]


def _row_dates(
    cells: Mapping[int, Sequence[PdfTextFragment]], year: int
) -> dict[str, list[datetime.date]] | None:
    """The dates of one table row by in-cell district ("" without prefix).

    ``None`` for a row that does not list days: a rule in words, or days out
    of order (several districts' lines read as one row).
    """
    raw = {month: _lines(words) for month, words in cells.items()}
    # "2027.01.02" at the end of the December cell is next year's first
    # collection (next year's calendar need not list it).
    dated = re.compile(r"(20\d\d)\.(\d{1,2})\.(\d{1,2})\.?")
    if any(
        int(y) == year
        for cell in raw.values()
        for y, _m, _d in dated.findall(" ".join(cell))
    ):
        return None  # dates spelled out with the year: not this table's style
    following = []
    for y, m, d in dated.findall(" ".join(raw.get(12, []))):
        if int(y) == year + 1 and int(m) == 1:
            try:
                following.append(datetime.date(int(y), 1, int(d)))
            except ValueError:
                return None
    raw = {
        month: [dated.sub(" ", line) for line in cell] for month, cell in raw.items()
    }
    lines = {
        month: [_clean(_CELL_SUFFIX.sub(r"\2: \1 ", line)) for line in cell]
        for month, cell in raw.items()
    }
    text = " ".join(" ".join(cell) for cell in lines.values())
    month_names = "|".join(recurrence.month_names("hu"))
    if _CELL_RULE.search(_CELL_PREFIX.sub(" ", text)) or re.search(
        rf"\b(?:{month_names})", text, re.IGNORECASE
    ):
        return None

    # Full dates ("01.06., 01.20.", "1. 13.") name the column's own month; a
    # dotted day list ("9. 23.") does not.
    pairs = [
        (month, int(m))
        for month, cell in lines.items()
        for m, _d in _FULL_DATE.findall(" ".join(cell))
    ]
    pure = all(
        not re.search(r"\d", _FULL_DATE.sub(" ", " ".join(cell)))
        for cell in lines.values()
    )
    full = (
        pure and bool(pairs) and 2 * sum(month == m for month, m in pairs) >= len(pairs)
    )

    found: dict[str, list[datetime.date]] = {}
    for month, cell in lines.items():
        for codes, texts in _segments(cell):
            if full:
                numbers = [
                    (int(m), int(d)) for m, d in _FULL_DATE.findall(" ".join(texts))
                ]
            else:
                trees = bool(_TREES.search(" ".join(raw[month])))
                days = _cell_days(texts, trees)
                if days is None:
                    return None
                numbers = [(month, day) for day in days]
            for code in codes or ("",):
                dates = found.setdefault(code, [])
                for m, d in numbers:
                    try:
                        dates.append(datetime.date(year, m, d))
                    except ValueError:
                        return None  # "31" in a 30-day month: not a day list
    # A cell without prefix in a row of prefixed cells holds for every
    # district: "6 (szombat)" beside "Ü1: 14" / "Ü2: 15".
    if len(found) > 1 and "" in found:
        shared = found.pop("")
        for dates in found.values():
            dates.extend(shared)
    # (Beside district prefixes it cannot be told whose it is.)
    if len(found) == 1:
        next(iter(found.values())).extend(following)
    return found


def _is_town_wide(dates: Sequence[datetime.date]) -> bool:
    """Whether a row lists more than one household's round.

    That is more days in a month than a round can have, unless they are two
    fixed weekdays (twice a week is nine days a month, one of them possibly
    moved for a holiday); or pairs of neighbouring days ("12, 13, 26, 27":
    two street groups printed in one row).
    """
    days = sorted(set(dates))
    paired = sum(
        (when - datetime.timedelta(days=1)) in days
        or (when + datetime.timedelta(days=1)) in days
        for when in days
    )
    if len(days) >= 6 and 2 * paired > len(days):
        return True
    by_month: dict[int, list[datetime.date]] = {}
    for when in days:
        by_month.setdefault(when.month, []).append(when)
    for month_days in by_month.values():
        if len(month_days) <= _MAX_PER_MONTH:
            continue
        counts: dict[int, int] = {}
        for when in month_days:
            counts[when.weekday()] = counts.get(when.weekday(), 0) + 1
        regular = sum(sorted(counts.values(), reverse=True)[:2])
        if len(month_days) - regular > 1:
            return True
    return False


# "A SZELEKTÍV HULLADÉK GYŰJTÉSÉNEK UTCASZINTŰ BEOSZTÁSA:", "(PÁROS HÉT)".
_PLAN_HEADING = re.compile(
    r"^.*?\bA[Z]?\s+(?P<types>.*HULLADÉK)\s+GYŰJTÉSÉNEK\s+UTCASZINTŰ\s+BEOSZTÁSA"
    r"(?P<note>[^\n:]*):",
    re.MULTILINE,
)
# "PÁROS KEDD: <streets>", "SZERDA: <streets>".
_PLAN_GROUP = re.compile(
    rf"^\s*((?:(?:PÁROS|PÁRATLAN)(?:\s+HETI)?\s+)?{_WEEKDAY})\s*:",
    re.MULTILINE | re.IGNORECASE,
)


def _street_plans(text: str) -> dict[str, set[tuple[int | None, int]]]:
    """The street groups of each waste type: {type: {(week parity, weekday)}}."""
    plans: dict[str, set[tuple[int | None, int]]] = {}
    headings = list(_PLAN_HEADING.finditer(text))
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        for label in _PLAN_GROUP.findall(text[heading.end() : end]):
            words = f"{label} {heading['note']}".upper()
            parity = 1 if "PÁRATLAN" in words else 0 if "PÁROS" in words else None
            group = (parity, _weekday_of(label.split()[-1]))
            for kind, word in ((SELECTIVE, "SZELEKTÍV"), (GREEN, "ZÖLD")):
                if word in heading["types"].upper():
                    plans.setdefault(kind, set()).add(group)
    return plans


def _merges_streets(
    dates: Sequence[datetime.date], groups: set[tuple[int | None, int]]
) -> bool:
    """Whether a row holds the days of two or more of the plan's street groups."""
    used = [
        (parity, weekday)
        for parity, weekday in groups
        if 4
        * sum(
            d.weekday() == weekday and parity in (None, d.isocalendar()[1] % 2)
            for d in dates
        )
        >= len(dates)
    ]
    return len(used) > 1


def _widen_line_cells(
    rows: Sequence[_Row], data: Sequence[PdfTextFragment], header_y: float
) -> None:
    """Give a row its stacked lines where its label cell is only one line tall.

    Szombathely stacks two or three dates ("07.01." / "07.15." / "07.29.") per
    month, while the rectangle found for "szelektív" covers the middle line
    only. Such a row reaches to its neighbours, so all of its dates are read.
    """
    stray = [
        w.y
        for w in data
        if _FULL_DATE.fullmatch(w.text)
        and not any(r.y0 - 1 <= w.y <= r.y1 + 1 for r in rows)
    ]
    for index, row in enumerate(rows):
        if row.y1 - row.y0 >= _LINE_GAP + 1:
            continue
        high = rows[index - 1].y0 - 1 if index else header_y - 4
        low = rows[index + 1].y1 + 1 if index + 1 < len(rows) else row.y0
        if any(low < y < high for y in stray):
            row.y0, row.y1 = min(low, row.y0), max(high, row.y1)


def _merged_cells(
    rows: Sequence[_Row],
    data: Sequence[PdfTextFragment],
    vectors: Sequence[PdfVector],
    spacing: float,
) -> dict[int, list[int]]:
    """The rows of each word in a day cell merged over several of them.

    Battonya prints the January Christmas-tree days once, in a cell as tall as
    the "Zöld K1" and "Zöld K2" rows: {id(word): [row indices]}. Such a cell is
    one month wide, spans rows of one waste type, and the other days of those
    rows lie in cells of their own (so it is not a column's background).
    """
    spans: dict[int, list[int]] = {}
    own: dict[int, int] = {}
    for word in data:
        cell = _cell(word, vectors)
        if cell is None:
            continue
        inside = [i for i, r in enumerate(rows) if cell.y0 < r.label.y < cell.y1]
        if len(inside) == 1:
            own[inside[0]] = own.get(inside[0], 0) + 1
        elif (
            len(inside) > 1
            and cell.x1 - cell.x0 <= 1.2 * spacing
            and len({rows[i].waste_type for i in inside}) == 1
            and cell.y1 <= max(rows[i].y1 for i in inside) + 3
            and cell.y0 >= min(rows[i].y0 for i in inside) - 3
        ):
            spans[id(word)] = inside
    return {
        word: inside
        for word, inside in spans.items()
        if all(own.get(i, 0) for i in inside)
    }


# ---- Rules in words in the table --------------------------------------------

_ORDINALS = {"első": 0, "második": 1, "harmadik": 2, "negyedik": 3, "utolsó": -1}
_ORDINAL = rf"(?:{'|'.join(_ORDINALS)})"
_PARITY = r"(?P<parity>páros|páratlan)"
_FROM = rf"(?P<month>{_MONTH_NAMES})\s+(?P<day>\d{{1,2}})\s?-\s?t[őó]l"
# "MINDEN HÓNAP ELSŐ ÉS HARMADIK SZERDA".
_MONTHLY_RULE = re.compile(
    rf"minden\s+hónap\s+(?P<first>{_ORDINAL})(?:\s+és\s+(?P<second>{_ORDINAL}))?"
    r"\s+(?P<weekday>hétfő|kedd|szerda|csütörtök|péntek|szombat)",
    re.IGNORECASE,
)
# "Január 4-től kéthetente, páratlan heteken, Sz1-Hétfő,Sz2-Kedd", "Minden
# héten, Z1-Hétfő, Z2-Kedd".
_ZONE_RULE = re.compile(
    rf"(?:{_FROM}\s+kéthetente,?\s+{_PARITY}\s+heteken|minden\s+héten),?\s*"
    rf"(?P<zones>(?:(?:Sz|Z)\d\s?-\s?{_DAY_WORD},?\s*)+)"
    r"(?:Körzetbeosztás\s+a\s+www\.[a-z.]+\s+oldalon\s+található)?",
    re.IGNORECASE,
)
# "2027. április 05-től minden páros héten, december 18-ig a vegyes
# hulladékgyűjtés napján".
_OWN_DAY_RULE = re.compile(
    rf"(?:(?P<year>20\d\d)\.\s+)?{_FROM}\s+(?:kezdődően,?\s+)?(?:minden\s+)?"
    rf"{_PARITY}\s+h(?:éten|eteken),?\s+"
    rf"(?:(?P<end_month>{_MONTH_NAMES})\s+(?P<end_day>\d{{1,2}})\s?-\s?ig\s+)?"
    r"(?:a\s+vegyes\s+hulladékgyűjtés|az\s+Ön\s+kommunális\s+hulladék\s+gyűjtési)"
    r"\s+napján\.?",
    re.IGNORECASE,
)
_WEEK_CELL = re.compile(r"(\d{1,2})\.\s?hét(?:en)?")


def _parity_days(
    weekday: int,
    parity: int,
    first: datetime.date,
    last: datetime.date,
    keep_53: bool = False,
) -> list[datetime.date]:
    """The days of a weekday in the ISO weeks of one parity.

    Week 53 is followed by week 1, both odd: unless the provider is known to
    collect in it, no week-53 day is emitted.
    """
    return sorted(
        day
        for day in _weekly(weekday, first, last)
        if day.isocalendar()[1] % 2 == parity and (keep_53 or day.isocalendar()[1] < 53)
    )


def _week_end(year: int, last: datetime.date) -> datetime.date:
    """``last``, or the end of week 53 for a rule that runs to the year's end.

    Week 53 reaches into January; the rule of the old year covers all of it.
    """
    week_53 = datetime.date(year, 12, 28).isocalendar()[1] == 53
    if week_53 and last == datetime.date(year, 12, 31):
        return last + datetime.timedelta(6 - last.weekday())
    return last


def _month_end(year: int, month: int) -> datetime.date:
    following = datetime.date(year + month // 12, month % 12 + 1, 1)
    return following - datetime.timedelta(days=1)


def _monthly_days(
    match: re.Match[str], year: int, months: Sequence[int]
) -> list[datetime.date]:
    weekday = _weekday_of(match["weekday"])
    ordinals = [_ORDINALS[match["first"].lower()]]
    if match["second"]:
        ordinals.append(_ORDINALS[match["second"].lower()])
    found: set[datetime.date] = set()
    for month in months:
        days = sorted(
            _weekly(weekday, datetime.date(year, month, 1), _month_end(year, month))
        )
        found.update(days[ordinal] for ordinal in ordinals)
    return sorted(found)


def _bounds(
    word: PdfTextFragment, vectors: Sequence[PdfVector], spacing: float
) -> tuple[float, float, float, float] | None:
    """The table cell around a word: (left, right, bottom, top).

    Taken from the nearest ruled border on each side, or the edge of a filled
    cell; ``None`` where one side has neither.
    """
    xs: list[float] = []
    ys: list[float] = []
    for v in vectors:
        wide, tall = v.x1 - v.x0, v.y1 - v.y0
        if wide <= 2.5 and v.y0 <= word.y <= v.y1:
            xs.append((v.x0 + v.x1) / 2)
        elif tall <= 2.5 and v.x0 <= word.x <= v.x1:
            ys.append((v.y0 + v.y1) / 2)
        elif (
            v.x0 <= word.x <= v.x1
            and v.y0 <= word.y <= v.y1
            and wide >= 0.6 * spacing
            and 12 <= tall < 200
        ):
            xs += [v.x0, v.x1]
            ys += [v.y0, v.y1]
    left = max((x for x in xs if x < word.x), default=None)
    right = min((x for x in xs if x > word.x), default=None)
    bottom = max((y for y in ys if y < word.y), default=None)
    top = min((y for y in ys if y > word.y), default=None)
    if left is None or right is None or bottom is None or top is None:
        return None
    return left, right, bottom, top


def _rule_cells(
    rows: Sequence[_Row],
    index: int,
    data: Sequence[PdfTextFragment],
    vectors: Sequence[PdfVector],
    columns: Sequence[tuple[float, int]],
) -> list[tuple[list[int], list[PdfTextFragment]]] | None:
    """A row as table cells: [(months the cell spans, its words)].

    ``None`` unless every month column is covered by exactly one cell of this
    row: only then does a merged cell's width tell the months of its rule.
    """
    spacing = (columns[-1][0] - columns[0][0]) / (len(columns) - 1)
    row = rows[index]
    cells: list[tuple[tuple[float, float, float, float], list[int]]] = []
    dashes: list[int] = []
    for word in data:
        if not row.y0 - 1 <= word.y <= row.y1 + 1:
            continue
        box = _bounds(word, vectors, spacing)
        if box is None:
            if not re.fullmatch(r"[-–]+", word.text.strip()):
                return None
            dashes.append(min(columns, key=lambda c: abs(c[0] - word.x))[1])
            continue
        left, right, bottom, top = box
        months = [month for x, month in columns if left < x < right]
        # (A cell reaching over another row's label is not this row's alone.)
        if not months or any(
            i != index and not other.extra and bottom + 1 < other.label.y < top - 1
            for i, other in enumerate(rows)
        ):
            return None
        if not any(months == seen for _box, seen in cells):
            cells.append((box, months))
    covered = sorted([m for _box, months in cells for m in months] + dashes)
    if covered != sorted(month for _x, month in columns):
        return None
    return sorted(
        (
            # (Every word of the cell, also a line beyond the row's band.)
            (months, [w for w in data if x0 < w.x < x1 and y0 < w.y < y1])
            for (x0, x1, y0, y1), months in cells
        ),
        key=lambda cell: cell[0],
    )


_WEEKDAY_CELL = re.compile(
    rf"(?:(?P<every>Minden)\s+)?(?P<day>{_DAY_NAME})", re.IGNORECASE
)


def _weekly_cells(
    cells: Sequence[tuple[list[int], Sequence[PdfTextFragment], str]],
    columns: int,
    year: int,
) -> dict[str, list[datetime.date]] | None:
    """A weekday named in every month's cell, "Minden kedd" in words (Gyöngyös)."""
    matches = [_WEEKDAY_CELL.fullmatch(text) for _months, _words, text in cells]
    if (
        columns != 12
        or {m for months, _words, _text in cells for m in months} != set(range(1, 13))
        or not all(matches)
        or not any(m["every"] for m in matches if m)
    ):
        return None
    days = {_weekday_of(m["day"]) for m in matches if m}
    if len(days) != 1:
        return None
    first, last = datetime.date(year, 1, 1), datetime.date(year, 12, 31)
    return {"": sorted(_weekly(days.pop(), first, last))}


_WEEKS_ONLY = re.compile(
    r"(?:páros|páratlan) naptári heteken|\d\. és \d\. naptári hét(?: csak fenyő)?"
    r"|[-–\s]*",
    re.IGNORECASE,
)


def _names_no_day(cells: Iterable[Sequence[PdfTextFragment]]) -> bool:
    """Whether every cell of a row only says in which weeks, not on which day."""
    texts = [
        re.sub(
            r"\s+",
            " ",
            " ".join(
                w.text.strip() for w in sorted(cell, key=lambda w: (-round(w.y), w.x))
            ),
        ).strip()
        for cell in cells
    ]
    return any(re.search(r"\w", t) for t in texts) and all(
        _WEEKS_ONLY.fullmatch(t) for t in texts
    )


def _rule_row(
    rows: Sequence[_Row],
    index: int,
    data: Sequence[PdfTextFragment],
    vectors: Sequence[PdfVector],
    columns: Sequence[tuple[float, int]],
    year: int,
) -> dict[str, list[datetime.date]] | _OwnDay | None:
    """A row giving its collections as a rule in words.

    Returns the dates by district code, an :class:`_OwnDay` rule, or ``None``
    where any cell of the row is not fully understood.
    """
    cells = _rule_cells(rows, index, data, vectors, columns)
    kind = rows[index].waste_type
    if cells is None or kind is None:
        return None
    fixed: list[datetime.date] = []
    weeks: list[int] = []
    rules: list[tuple[list[int], str]] = []
    read = [
        (
            months,
            words,
            re.sub(
                r"\s+",
                " ",
                " ".join(
                    w.text.strip()
                    for w in sorted(words, key=lambda w: (-round(w.y), w.x))
                ),
            ).strip(),
        )
        for months, words in cells
    ]
    weekly = _weekly_cells(read, len(columns), year)
    if weekly is not None:
        return weekly
    for months, words, text in read:
        week = _WEEK_CELL.fullmatch(text)
        if re.fullmatch(r"[-–\s]*", text):
            continue
        if week and len(months) == 1:
            number = int(week[1])
            try:
                monday = datetime.date.fromisocalendar(year, number, 1)
            except ValueError:
                return None
            if months[0] not in (monday.month, (monday + datetime.timedelta(4)).month):
                return None
            weeks.append(number)
        elif _MONTHLY_RULE.fullmatch(text) or _ZONE_RULE.fullmatch(text):
            rules.append((months, text))
        elif _OWN_DAY_RULE.fullmatch(text):
            rules.append((months, text))
        elif len(months) == 1:
            by_district = _row_dates({months[0]: words}, year)
            if by_district is None or set(by_district) - {""}:
                return None
            fixed += by_district.get("", [])
        else:
            return None
    if len(rules) != 1:
        return None
    months, text = rules[0]
    end = _month_end(year, months[-1])
    monthly = _MONTHLY_RULE.fullmatch(text)
    if monthly:
        if weeks:
            return None
        return {"": sorted({*fixed, *_monthly_days(monthly, year, months)})}
    match = _ZONE_RULE.fullmatch(text) or _OWN_DAY_RULE.fullmatch(text)
    if not match:
        return None
    start, parity = None, None
    if match["month"]:
        month = recurrence.month(match["month"], "hu")
        try:
            start = datetime.date(year, month or 0, int(match["day"]))
        except ValueError:
            return None
        parity = 0 if match["parity"].lower() == "páros" else 1
        # The provider's own start day must lie in a week of the parity it
        # names: that settles what "páros hét" means here.
        # (A rule from a Saturday or Sunday starts with the following week.)
        weeks_of = {start.isocalendar()[1]}
        if start.weekday() >= 5:
            monday = start + datetime.timedelta(days=7 - start.weekday())
            weeks_of.add(monday.isocalendar()[1])
        if month != months[0] or parity not in {w % 2 for w in weeks_of}:
            return None
    if match.re is _ZONE_RULE:
        if weeks or (start is None and len(months) != len(columns)):
            return None
        found: dict[str, list[datetime.date]] = {}
        for code, day in re.findall(
            rf"((?:Sz|Z)\d)\s?-\s?({_DAY_WORD})", match["zones"], re.IGNORECASE
        ):
            if code in found:
                return None
            weekday = _weekday_of(day)
            days = (
                sorted(_weekly(weekday, datetime.date(year, months[0], 1), end))
                if start is None or parity is None
                # (TAPPE counts week 53 as odd: its next calendars start two
                # weeks after it, with the other parity.)
                else _parity_days(
                    weekday, parity, start, _week_end(year, end), keep_53=True
                )
            )
            found[code] = sorted({*fixed, *days})
        return found or None
    if match["year"] and int(match["year"]) != year:
        return None
    if match["end_month"]:
        month = recurrence.month(match["end_month"], "hu")
        if month != months[-1]:
            return None
        end = datetime.date(year, month, int(match["end_day"]))
    if start is None or parity is None:
        return None
    return _OwnDay(kind, parity, start, end, tuple(weeks), tuple(fixed))


def _own_day_rows(
    text: str, document: Document, settlement: set[str]
) -> list[tuple[datetime.date, str, str]]:
    """The rows collected on each district's mixed-waste day."""
    flat = re.sub(r"\s+", " ", text)
    series = _mixed_series(text, document, settlement)
    weekdays = {group: {d.weekday() for d in days} for group, days in series.items()}
    if (
        not series
        or document.zoned
        or document.silent
        or any(len(days) != 1 for days in weekdays.values())
        or _NEW_DAY.search(flat)
        or _day_change(flat, document.year)
    ):
        document.dropped = True
        return []
    found = []
    for rule in document.own_day:
        for group, (weekday,) in weekdays.items():
            dates = {*rule.dates}
            # (Week 53 as above; Orosháza prints its 31 December.)
            dates.update(
                _parity_days(
                    weekday,
                    rule.parity,
                    rule.first,
                    _week_end(document.year, rule.last),
                    keep_53=True,
                )
            )
            for week in rule.weeks:
                day = datetime.date.fromisocalendar(document.year, week, weekday + 1)
                dates.add(_marked(day))
            name = _as_row_district(group, document.rows, settlement)
            found += [(when, rule.kind, name) for when in sorted(dates)]
    return found


# ---- Rules and lists by street ----------------------------------------------

_StreetRounds = dict[str, list["_Entry"]]


def _dated(entry: _Entry, dates: AbstractSet[datetime.date]) -> _Entry:
    """A street's entry carrying one other waste type's days."""
    return entry._replace(days=frozenset(), dates=frozenset(dates), moves=None)


# "páros hét - kedd", "páros hét -péntek" (Pécs); "páratlan kedd" (Zalaegerszeg).
_STREET_PARITY = re.compile(
    rf"(páros|páratlan)(?:\s+hét\s*-)?\s*({_DAY_NAME})", re.IGNORECASE
)
# Zalaegerszeg's page on the green round.
_ZEG_GREEN = re.compile(
    r"Zöldhulladék:\s*Vegetációs időszakban \(áprilistól novemberig\) hetente, "
    r"vegetációs időszakon kívül \(decembertől márciusig\) két hetente páratlan "
    r"heteken\."
)
# A new list of days takes effect in week 2.
_WEEK_START = re.compile(r"gyűjtési napok a (\d)\. héten lépnek érvénybe")


def _list_start(flat: str, year: int) -> datetime.date:
    week = _WEEK_START.search(flat)
    if week:
        return datetime.date.fromisocalendar(year, int(week[1]), 1)
    return datetime.date(year, 1, 1)


def _table_rounds(
    lines: Sequence[PdfTextFragment], text: str, year: int
) -> _StreetRounds:
    """Zalaegerszeg's "Közterület neve | ... | Szelektív | Zöld" table."""
    flat = re.sub(r"\s+", " ", text)
    start, end = _list_start(flat, year), datetime.date(year, 12, 31)
    green_rule = _ZEG_GREEN.search(flat)
    found: _StreetRounds = {}
    for page in sorted({line.page for line in lines}):
        here = [line for line in lines if line.page == page]
        head = [w for w in here if w.text.strip() == "Közterület neve"]
        if not head:
            continue
        below = [w for w in here if w.y < head[0].y - 6 and w.text.strip()]
        # The header can be one run of text: the columns are told by the
        # selective cells ("páratlan kedd"), the green days standing one
        # column right of them (kitchen waste two) and the mixed days left.
        said = [w.x for w in below if _STREET_PARITY.fullmatch(w.text.strip())]
        if not said:
            continue
        selective = sorted(said)[len(said) // 2]
        for name in [w for w in below if w.x < selective - 180]:
            entry = _entry(name.text, frozenset())
            if entry is None:
                continue  # (not a street line: the mixed list checks those)
            line = [w for w in below if abs(w.y - name.y) < 3]
            parity = _STREET_PARITY.fullmatch(
                " ".join(w.text.strip() for w in line if abs(w.x - selective) < 45)
            )
            dates: list[datetime.date] = []
            if parity:
                # (The provider's own 2026 days include week 53.)
                dates = _parity_days(
                    _weekday_of(parity[2]),
                    0 if parity[1].lower() == "páros" else 1,
                    start,
                    end,
                    keep_53=True,
                )
            found.setdefault(SELECTIVE, []).append(_dated(entry, set(dates)))
            green = " ".join(w.text.strip() for w in line if 50 < w.x - selective < 120)
            dates = []
            if green_rule and re.fullmatch(_DAY_NAME, green, re.IGNORECASE):
                weekday = _weekday_of(green)
                season = (datetime.date(year, 4, 1), datetime.date(year, 11, 30))
                dates = sorted(_weekly(weekday, max(start, season[0]), season[1]))
                for first, last in (
                    (start, season[0] - datetime.timedelta(1)),
                    (season[1] + datetime.timedelta(1), end),
                ):
                    dates += _parity_days(weekday, 1, first, last, keep_53=True)
            found.setdefault(GREEN, []).append(_dated(entry, set(dates)))
    return found


_SHORT_DATE = re.compile(r"([^\W\d]+)\. (\d{1,2})\.")


def _short_dates(text: str, year: int) -> frozenset[datetime.date]:
    """ "márc. 10.; szept. 01.": all the dates, or none where one is not read."""
    found = set()
    for part in filter(None, re.split(r"\s*;\s*", text)):
        match = _SHORT_DATE.fullmatch(part)
        month = match and recurrence.month(match[1], "hu", abbreviated=True)
        if not match or month is None:
            return frozenset()
        try:
            found.add(datetime.date(year, month, int(match[2])))
        except ValueError:
            return frozenset()
    return frozenset(found)


def _row_rounds(layout: PdfWordLayout, year: int) -> _StreetRounds:
    """Pécs's selective column, a rule per street, and its dated bulky waste.

    The green column names no season (the round pauses in winter): not read.
    """
    heads = [w for w in layout.lines if w.text.strip() == "SZELEKTÍV HULLADÉK"]
    bands: list[tuple[int, float, float, _Entry]] = []
    if not heads or _row_streets(layout, bands) is None:
        return {}
    bulky_heads = {w.page: w.x for w in layout.lines if w.text.strip() == "LOM"}
    found = []
    bulky = []
    for page, high, low, entry in bands:
        if page in bulky_heads:
            dates_said = " ".join(
                w.text.strip()
                for w in layout.lines
                if w.page == page
                and low < w.y < high
                and abs(w.x - bulky_heads[page]) < 35
            )
            bulky.append(_dated(entry, _short_dates(dates_said, year)))
        at = [w.x for w in heads if w.page == page]
        said = " ".join(
            w.text.strip()
            for w in layout.lines
            if at and w.page == page and low < w.y < high and abs(w.x - at[0]) < 35
        )
        parity = _STREET_PARITY.fullmatch(said)
        dates = (
            # (Dél-Kom's dated calendars collect in week 53, as an odd week.)
            _parity_days(
                _weekday_of(parity[2]),
                0 if parity[1].lower() == "páros" else 1,
                datetime.date(year, 1, 1),
                datetime.date(year, 12, 31),
                keep_53=True,
            )
            if parity
            else []
        )
        found.append(_dated(entry, set(dates)))
    return {SELECTIVE: found, BULKY: bulky}


class _WeeklyRow(NamedTuple):
    """One row of printed days of a Dél-Kom selective or green table."""

    y: float
    kinds: tuple[str, ...]
    label: str
    dates: frozenset[datetime.date]
    streets: list[str]


def _month_heads(here: Sequence[PdfTextFragment]) -> list[tuple[float, list[float]]]:
    """Every month header line of a page: (height, the twelve column x)."""
    names = recurrence.month_names("hu")
    lines: dict[int, dict[int, float]] = {}
    for word in sorted(here, key=lambda w: -w.y):
        said = word.text.strip().lower().split()
        found = [names.index(s) + 1 for s in said if s in names]
        if not said or len(found) != len(said):
            continue
        height = next((y for y in lines if abs(y - word.y) < 5), round(word.y))
        # ("Augusztus Szeptember" in one fragment: its second column is
        # placed by the even pitch below.)
        lines.setdefault(height, {}).setdefault(found[0], word.x)
    heads = []
    for height, columns in lines.items():
        if len(columns) >= 9 and 1 in columns and 12 in columns:
            pitch = (columns[12] - columns[1]) / 11
            heads.append(
                (
                    float(height),
                    [
                        columns.get(m, columns[1] + (m - 1) * pitch)
                        for m in range(1, 13)
                    ],
                )
            )
    return heads


_DAY_CELL = re.compile(r"-|\d{1,2}(?:\s*[,.]\s*\d{1,2})*\s*[,.]?")


def _weekly_dates(
    days: Mapping[int, list[int]], label: str, year: int, first: int = 1
) -> frozenset[datetime.date] | None:
    """A row's printed days, checked against what its label says of them.

    ``first`` is the first month of the table (a change notice starts late).
    """
    if set(days) != set(range(first, 13)):
        return None
    if not all(len(v) <= 5 and _ascending(v) for v in days.values() if v):
        return None
    try:
        dates = [datetime.date(year, month, d) for month, v in days.items() for d in v]
    except ValueError:
        return None
    if len(dates) < min(6, 13 - first):
        return None
    # (A holiday move or two may break the pattern; more means a column or a
    # row was read wrongly.)
    said = _weekdays_in(label)
    weekdays = [d.weekday() for d in dates]
    usual = said or {max(set(weekdays), key=weekdays.count)}
    if len([d for d in weekdays if d not in usual]) > max(2, len(dates) // 8):
        return None
    parity = re.search(r"\b(páros|páratlan)\b", label, re.IGNORECASE)
    if parity:
        odd = 0 if parity[1].lower() == "páros" else 1
        other = [d for d in dates if d.isocalendar()[1] % 2 != odd]
        if len(other) > max(3, len(dates) // 6):
            return None
    return frozenset(dates)


def _weekly_key(text: str) -> tuple[str, str, frozenset[int]]:
    """What a street list's heading and its row have in common."""
    area = re.search(r"\b([IVX]+)\.\s*körzet", text)
    if area:
        return area[1], "", frozenset()
    parity = re.search(r"(páros|páratlan)", text, re.IGNORECASE)
    return "", parity[1].lower() if parity else "", _weekdays_in(text)


def _day_cells_of(
    word: PdfTextFragment, heads: Sequence[tuple[float, list[float]]]
) -> list[tuple[int, PdfTextFragment, list[float]]]:
    """(month, days, columns) of the month cells one text fragment holds.

    Neighbouring cells can be read as one fragment, centred between them:
    "2, 9, 16, 23, 30 6, 13, 20, 27".
    """
    above = [h for h in heads if h[0] > word.y + 3]
    parts = re.split(r"(?<=\d)\s+(?=\d)", word.text.strip())
    if not above or not all(_DAY_CELL.fullmatch(part) for part in parts):
        return []
    columns = min(above, key=lambda h: h[0])[1]
    pitch = (columns[11] - columns[0]) / 11
    found = []
    for index, part in enumerate(parts):
        x = word.x + (index - (len(parts) - 1) / 2) * pitch
        month = min(range(12), key=lambda m: abs(columns[m] - x))
        if abs(columns[month] - x) <= 0.55 * pitch:
            found.append((month + 1, word._replace(text=part), columns))
    return found


def _weekly_rows(
    layout: PdfWordLayout, year: int, first: int = 1
) -> list[_WeeklyRow | None]:
    """Dél-Kom's rows of selective and green days; ``None`` for an unread one."""
    out: list[_WeeklyRow | None] = []
    for page in sorted({line.page for line in layout.lines}):
        here = [w for w in layout.lines if w.page == page and w.text.strip()]
        heads = _month_heads(here)
        if not heads:
            continue
        titles = [
            (w.y, w.text)
            for w in here
            if "HULLADÉK" in w.text
            and w.text == w.text.upper()
            and not re.search(r"\d{4}", w.text)
        ]
        bands: list[list[tuple[int, PdfTextFragment, list[float]]]] = []
        cells = []
        for word in here:
            cells.extend(_day_cells_of(word, heads))
        for cell in sorted(cells, key=lambda c: (-c[1].y, c[0])):
            if bands and bands[-1][-1][1].y - cell[1].y <= 14:
                bands[-1].append(cell)
            else:
                bands.append([cell])
        months = min(6, 13 - first)
        bands = [b for b in bands if len({month for month, _w, _c in b}) >= months]
        # The bulky waste is not read here, nor a mixed row without a district.
        for index, band in enumerate(bands):
            top, bottom = band[0][1].y, band[-1][1].y
            columns = band[0][2]
            # The label stands beside the row, short of its neighbours.
            high, low = top + 22, bottom - 22
            if index:
                high = min(high, (bands[index - 1][-1][1].y + top) / 2 + 1)
            if index + 1 < len(bands):
                low = max(low, (bands[index + 1][0][1].y + bottom) / 2 - 1)
            label = " ".join(
                w.text
                for w in sorted(here, key=lambda w: (-w.y, w.x))
                if w.x < columns[0] - 20
                and low <= w.y <= high
                and "," not in w.text.rstrip(",")[25:]
                and len(w.text) < 45
            )
            over = [t for t in titles if t[0] > top]
            title = min(over, key=lambda t: t[0])[1] if over else ""
            said = _loose(label)
            kinds = tuple(
                kind
                for kind, word in ((SELECTIVE, "szelektiv"), (GREEN, "zoldhull"))
                if word in said
            )
            # "Kommunális kedd I. Körzet": a district's mixed round.
            mixed = "kommunalis" in said and "korzet" in said
            if not kinds and not re.search(r"kommunalis|vegyes|lom", said):
                kinds = tuple(
                    kind
                    for kind, word in ((SELECTIVE, "SZELEKTÍV"), (GREEN, "ZÖLD"))
                    if word in title
                )
            if mixed:
                kinds = (MIXED,)
            elif not kinds or re.search(r"kommunalis|vegyes|lom", said):
                continue
            days: dict[int, list[int]] = {}
            for month, word, _columns in band:
                days.setdefault(month, []).extend(
                    int(d) for d in re.findall(r"\d+", word.text)
                )
            dates = _weekly_dates(days, label, year, first)
            if dates is None:
                # (An unread mixed row says nothing about the other types.)
                out.extend([] if mixed else [None] * len(kinds))
                continue
            # The streets stand between this row and whatever comes next.
            floor = max(
                [
                    *(b[0][1].y + 13 for b in bands[index + 1 :]),
                    *(h[0] + 5 for h in heads if h[0] < bottom),
                    *(t[0] + 3 for t in titles if t[0] < bottom),
                    # (The bulky waste's table starts its own heading.)
                    *(
                        w.y + 3
                        for w in here
                        if w.y < bottom
                        and re.match(r"(?i)hulladék\s+típusa|lomhulladék\s*$", w.text)
                        and w.y < bottom - 30
                    ),
                    0,
                ]
            )
            texts: list[str] = []
            last = bottom
            for word in sorted(here, key=lambda w: (-w.y, w.x)):
                said_line = word.text.strip()
                if not floor < word.y < bottom - 9:
                    continue
                if not (word.x >= columns[0] - 20 or len(said_line) > 30):
                    continue
                # (The bulky waste's days, printed inside the row's block.)
                if not re.search(r"[^\W\d_]{2}", said_line) or re.match(
                    r"20\d\d\.", said_line
                ):
                    continue
                if last - word.y > (60 if not texts else 24):
                    break
                texts.append(word.text)
                last = word.y
            out.append(_WeeklyRow(top, kinds, label, dates, texts))
        keyed = [
            w
            for w in here
            if re.fullmatch(
                r"[IVX]+\. körzet:|(?:Páros|Páratlan) \w+i szállítás", w.text.strip()
            )
        ]
        if keyed:
            out = _keyed_streets(out, keyed, here, titles)
    return out


def _keyed_streets(
    rows: list[_WeeklyRow | None],
    keyed: Sequence[PdfTextFragment],
    here: Sequence[PdfTextFragment],
    titles: Sequence[tuple[float, str]],
) -> list[_WeeklyRow | None]:
    """Street lists headed by their row's zone or days, after the table."""
    keyed = sorted(keyed, key=lambda w: -w.y)
    lists: dict[tuple[str, str, frozenset[int]], list[str]] = {}
    for index, head in enumerate(keyed):
        floor = max(
            [
                *(w.y + 3 for w in keyed[index + 1 : index + 2]),
                *(t[0] + 3 for t in titles if t[0] < head.y),
                0,
            ]
        )
        lists[_weekly_key(head.text)] = [
            w.text
            for w in sorted(here, key=lambda w: (-w.y, w.x))
            if floor < w.y < head.y - 3 and re.search(r"[^\W\d_]{2}", w.text)
        ]
    owners = [
        row
        for row in rows
        if row is not None and row.y > keyed[0].y and _weekly_key(row.label) in lists
    ]
    if len(owners) != len(keyed) or len(lists) != len(keyed):
        return [*rows, None]
    return [
        row._replace(streets=lists[_weekly_key(row.label)])
        if row is not None and row in owners
        else row
        for row in rows
    ]


def _notice_rounds(
    layout: PdfWordLayout, since: datetime.date
) -> dict[str, frozenset[datetime.date]]:
    """Dél-Kom change notice with a titled table per type: the town's days.

    Read only where the table under "SZELEKTÍV HULLADÉK" or "ZÖLDHULLADÉK" is
    one row and no street list: a label "páros/páratlan hét <weekday>", days in
    exactly the months from the notice's date to December, every one of them on
    that weekday and in such a week.
    """
    town: dict[str, frozenset[datetime.date]] = {}
    for page in sorted({line.page for line in layout.lines}):
        here = [w for w in layout.lines if w.page == page and w.text.strip()]
        heads = _month_heads(here)
        titles = [w for w in here if w.text == w.text.upper() and "HULLADÉK" in w.text]
        for title in titles:
            kind = {"SZELEKTÍV HULLADÉK": SELECTIVE, "ZÖLDHULLADÉK": GREEN}.get(
                title.text.strip()
            )
            floor = max((t.y for t in titles if t.y < title.y - 3), default=0.0)
            own = [h for h in heads if floor < h[0] < title.y]
            if kind is None or len(own) != 1:
                continue
            height, columns = own[0]
            pitch = (columns[11] - columns[0]) / 11
            label: list[str] = []
            days: list[tuple[int, int]] = []
            understood = True
            for word in sorted(here, key=lambda w: (-w.y, w.x)):
                said = word.text.strip()
                if not floor + 3 < word.y < height - 6:
                    continue
                if word.x < columns[0] - 20 and len(said) < 25:
                    if said.rstrip(":").lower() != "nap":
                        label.append(said)
                    continue
                month = min(range(12), key=lambda m: abs(columns[m] - word.x))
                near = abs(columns[month] - word.x) <= 0.55 * pitch
                if not near or not _DAY_CELL.fullmatch(said):
                    understood = False
                    break
                days += [(month + 1, int(d)) for d in re.findall(r"\d+", said)]
            rule = re.fullmatch(
                rf"(páros|páratlan) hét ({_DAY_NAME})", " ".join(label), re.IGNORECASE
            )
            if not understood or not rule:
                continue
            if {month for month, _day in days} != set(range(since.month, 13)):
                continue
            try:
                dates = [datetime.date(since.year, m, d) for m, d in days]
            except ValueError:
                continue
            weekday = _weekday_of(rule[2])
            odd = 0 if rule[1].lower() == "páros" else 1
            if all(
                d.weekday() == weekday and d.isocalendar()[1] % 2 == odd for d in dates
            ):
                town[kind] = frozenset(dates)
    return town


def _zone_round(layout: PdfWordLayout, year: int) -> list[_Entry]:
    """Dél-Kom's year-round zone "I/A" (Orfű): dated rows, the streets below.

    The holiday zones after it depend on the kind of property as well as on the
    street, so they are not read. Nothing is given unless the dates cover every
    month and fall on the weekdays the row labels name.
    """
    for page in sorted({line.page for line in layout.lines}):
        here = [w for w in layout.lines if w.page == page and w.text.strip()]
        heads = _month_heads(here)
        top = [w.y for w in here if w.text.startswith("I/A. övezet (lakóingatlanok")]
        end = [w.y for w in here if w.text.startswith("I/B. övezet")]
        if not heads or len(top) != 1 or len(end) != 1:
            continue
        inside = [w for w in here if end[0] + 3 < w.y < top[0] - 3]
        cells = [cell for w in inside for cell in _day_cells_of(w, heads)]
        if not cells or {month for month, _w, _c in cells} != set(range(1, 13)):
            return []
        left = cells[0][2][0] - 20
        days = _weekdays_in(" ".join(w.text for w in inside if w.x < left))
        try:
            dates = frozenset(
                datetime.date(year, month, int(day))
                for month, word, _columns in cells
                for day in re.findall(r"\d+", word.text)
            )
        except ValueError:
            return []
        if {date.weekday() for date in dates} != days:
            return []
        floor = min(word.y for _m, word, _c in cells) - 8
        streets = [
            w.text
            for w in sorted(inside, key=lambda w: (-w.y, w.x))
            if w.y < floor and len(w.text) > 30
        ]
        found = _list_entries(streets, days) or []
        return [entry._replace(dates=dates) for entry in found]
    return []


_DAY_RUN = re.compile(
    rf"(?:(?P<name>{_MONTH_NAMES})|(?P<number>\d\d)\.(?=\d\d\.))?\s*"
    r"(?P<day>\d{1,2})(?:\s*[-–]\s*(?P<to>\d{1,2}))?\.",
    re.IGNORECASE,
)


def _day_runs(text: str, year: int) -> list[list[datetime.date]]:
    """ "2027. május 31., június 1-3.": each day or run of days; [] if unclear."""
    text = re.sub(r"\([^()]*\)", "", text)
    text, titled = re.subn(rf"^\s*{year}\.\s?(?=\D|\d\d\.\d\d\.)", ".", text)
    if not titled:
        text = f".{text}"
    found: list[list[datetime.date]] = []
    month = None
    end = 1
    for match in _DAY_RUN.finditer(text):
        if re.sub(rf"{_WEEKDAY}|[\s,.]", "", text[end : match.start()]):
            return []
        end = match.end()
        if match["name"]:
            month = recurrence.month(match["name"], "hu")
        elif match["number"]:
            month = int(match["number"])
        if month is None:
            return []
        try:
            first = datetime.date(year, month, int(match["day"]))
            last = datetime.date(year, month, int(match["to"] or match["day"]))
        except ValueError:
            return []
        if last < first:
            return []
        found.append(
            [first + datetime.timedelta(n) for n in range((last - first).days + 1)]
        )
    if re.sub(rf"{_WEEKDAY}|[\s,.]", "", text[end:]):
        return []
    return found


def _streets_below(
    lines: Sequence[PdfTextFragment], left: float, right: float, top: float
) -> list[str]:
    """The paragraph in a column below ``top``, up to the next wider gap."""
    rows: list[tuple[float, list[PdfTextFragment]]] = []
    for word in sorted(
        (w for w in lines if left < w.x < right and w.y < top and w.text.strip()),
        key=lambda w: -w.y,
    ):
        if rows and rows[-1][0] - word.y < 3:
            rows[-1][1].append(word)
        elif (rows[-1][0] if rows else top) - word.y > (14 if rows else 32):
            break
        else:
            rows.append((word.y, [word]))
    return [
        " ".join(w.text.strip() for w in sorted(row, key=lambda w: w.x))
        for _y, row in rows
    ]


def _bulky_streets(layout: PdfWordLayout, text: str, year: int) -> list[_Entry]:
    """Dél-Kom's bulky waste by street: a dated head, its streets below.

    The heads stand in boxes side by side or below each other under "LOMHULLADÉK",
    or beside "lomhulladék" in the table of a district. Nothing is given unless they
    have exactly the days that the calendar's "Lomtalanítás" section names.
    """
    section = re.search(
        r"A lomtalanítás időpontja: (20\d\d\..*?)(?=\s(?:Az egyes|Kizárólag|Hulladékud))",
        re.sub(r"\s+", " ", text),
    )
    if not section:
        return []
    named = {day for run in _day_runs(section[1], year) for day in run}
    found: list[_Entry] = []
    seen: set[datetime.date] = set()
    for page in sorted({line.page for line in layout.lines}):
        here = [line for line in layout.lines if line.page == page]
        title = [w.y for w in here if w.text.strip().startswith("LOMHULLADÉK")]
        row = [w for w in here if w.text.strip() == "lomhulladék"]
        heads = [
            (w, 0.0, 10000.0, w.y - 3)
            for label in row
            for w in here
            if w is not label and abs(w.y - label.y) < 3 and w.x > label.x
        ]
        for box in layout.vectors:
            if not title or box.page != page or not 8 < box.y1 - box.y0 < 45:
                continue
            heads += [
                (w, box.x0, box.x1, box.y0)
                for w in here
                if box.y0 < w.y < box.y1 and box.x0 < w.x < box.x1 and w.y < title[0]
            ]
        for head, left, right, top in heads:
            runs = _day_runs(head.text, year)
            if not runs:
                continue
            entries = _list_entries(_streets_below(here, left, right, top), frozenset())
            if not entries:
                return []
            seen |= {day for run in runs for day in run}
            found += [_dated(entry, {run[0] for run in runs}) for entry in entries]
    return found if named and seen == named else []


def _delkom_rounds(
    layout: PdfWordLayout, text: str, year: int
) -> tuple[_StreetRounds, dict[str, frozenset[datetime.date]]]:
    """Dél-Kom's printed days: (by street, the whole town's).

    A type whose every row has its streets under it is told by street; a type
    with one row and no streets is the town's. Anything else is not read.
    """
    by_street: _StreetRounds = {}
    town: dict[str, frozenset[datetime.date]] = {}
    if "delkom" not in text.lower():
        return by_street, town
    since = _since(text)
    rows = _weekly_rows(layout, year, since.month if since else 1)
    if since:
        town = _notice_rounds(layout, since)
        # A notice's rows are told by street only where streets stand under
        # them; the town's own rows are read above or by the table.
        if any(row is None for row in rows):
            return by_street, town
        rows = [row for row in rows if row is not None and row.streets]
    elif any(row is None for row in rows):
        return by_street, town
    for kind in (MIXED, SELECTIVE, GREEN):
        own = [row for row in rows if row is not None and kind in row.kinds]
        if own and all(row.streets for row in own):
            entries: list[_Entry] = []
            for row in own:
                found = _list_entries(row.streets, _weekdays_in(row.label))
                if not found:
                    break
                entries.extend(e._replace(dates=row.dates) for e in found)
            else:
                by_street[kind] = entries
        elif kind != MIXED and len(own) == 1 and not own[0].streets:
            town[kind] = own[0].dates
    if not since and (zone := _zone_round(layout, year)):
        by_street[MIXED] = zone
    return by_street, town


def _beside_labels(
    labels: Sequence[tuple[float, frozenset[int]]],
    blocks: Sequence[tuple[float, float, list[str]]],
) -> list[_Entry] | None:
    """The streets of paragraphs that each have one day label beside them."""
    found: list[_Entry] = []
    for top, bottom, texts in blocks:
        beside = [days for y, days in labels if bottom - 10 <= y <= top + 10]
        entries = _list_entries(texts, beside[0]) if len(beside) == 1 else None
        if not entries:
            return None
        found.extend(entries)
    return found


def _weekday_lists(layout: PdfWordLayout, text: str) -> dict[str, list[_Entry]]:
    """Selective (and green) street lists headed by weekday only.

    The month table prints every street's days together; a street's own are
    those on its weekday (Hatvan, Budakeszi).
    """
    lines = layout.lines
    if "Szelektív és zöld hulladék gyűjtőkörök" in text:
        found: list[_Entry] = []
        for page in sorted({line.page for line in lines}):
            here = [line for line in lines if line.page == page]
            head = [
                w
                for w in here
                if w.text.strip() == "Szelektív és zöld hulladék gyűjtőkörök"
            ]
            if not head:
                continue
            below = [w for w in here if w.y < head[0].y - 6]
            labels = [
                (w.y, _weekdays_in(w.text))
                for w in below
                if w.x < 150 and re.fullmatch(_DAY_NAME, w.text.strip(), re.IGNORECASE)
            ]
            column = [w for w in below if w.x >= head[0].x - 180]
            entries = _beside_labels(labels, _paragraphs(column))
            if entries is None:
                return {}
            found.extend(entries)
        return {SELECTIVE: found, GREEN: found} if found else {}
    if not re.search(r"^Szelektív hulladékgyűjtési nap$", text, re.MULTILINE):
        return {}
    found = []
    for page in sorted({line.page for line in lines}):
        here = sorted((line for line in lines if line.page == page), key=lambda w: -w.y)
        heads = [w.y for w in here if w.text == "Szelektív hulladékgyűjtési nap"]
        if not heads:
            continue
        days = [
            w
            for w in here
            if w.x < 160 and re.fullmatch(_DAY_NAME, w.text.strip(), re.IGNORECASE)
        ]
        labels = [(w.y, _weekdays_in(w.text)) for w in days if w.y < max(heads) + 6]
        blocks: list[tuple[float, float, list[str]]] = []
        open_block = False
        for word in here:
            if word.x < 250 or "hulladéknaptár" in word.text:
                continue
            if open_block:
                blocks[-1] = (blocks[-1][0], word.y, [*blocks[-1][2], word.text])
            else:
                blocks.append((word.y, word.y, [word.text]))
            open_block = not re.search(r"\b(?:utca|út|tér|köz)\.$", word.text.strip())
        # (The mixed round's paragraphs come first.)
        own = blocks[len(days) - len(labels) :]
        if open_block or len(own) != len(labels) or len(blocks) != len(days):
            return {}
        entries = _labelled_blocks(labels, own)
        if entries is None:
            return {}
        found.extend(entries)
    return {SELECTIVE: found} if found else {}


def _weekday_rounds(
    layout: PdfWordLayout,
    text: str,
    pooled: Mapping[str, AbstractSet[datetime.date]],
) -> _StreetRounds:
    """Each listed street's share of the town's printed days, by weekday."""
    found: _StreetRounds = {}
    for kind, entries in _weekday_lists(layout, text).items():
        dates = pooled.get(kind, set())
        listed = {day for entry in entries for day in entry.days}
        # Every printed day must belong to a listed weekday, and each
        # weekday's own days be fortnightly: else the two do not go together.
        series = [
            sorted(d for d in dates if d.weekday() == day) for day in sorted(listed)
        ]
        if (
            not dates
            or sum(map(len, series)) != len(dates)
            or any(
                len(days) < 6
                or any((b - a).days not in (14, 28) for a, b in pairwise(days))
                for days in series
            )
        ):
            continue
        found[kind] = [
            _dated(entry, {d for d in dates if d.weekday() in entry.days})
            for entry in entries
        ]
    return found


_ZONE_SELECTIVE = re.compile(r"(?:\d\d\.\d\d\.\s*)+")
# "CSAK FENYŐ GYŰJTÉS: 01.14. 01.21. 03.04.–11.25. kéthetente csütörtökön".
_ZONE_GREEN = re.compile(
    r"(?:CSAK FENYŐ GYŰJTÉS:\s*(?P<trees>(?:\d\d\.\d\d\.\s*)+))?"
    r"(?P<first>\d\d\.\d\d)\.\s*[–-]\s*(?P<last>\d\d\.\d\d)\.\s*"
    rf"(?P<step>kéthetente|hetente|minden)\s+(?P<day>{_DAY_WORD})",
    re.IGNORECASE,
)


# "CSAK FENYŐ GYŰJTÉS: 01.11. 01.18. 03.05. 03.12. ...": printed days.
_ZONE_GREEN_DAYS = re.compile(r"(?:CSAK FENYŐ GYŰJTÉS:\s*)?(?:\d\d\.\d\d\.\s*)+")


def _spelled_list(text: str, year: int) -> list[datetime.date] | None:
    """The "MM.DD." days of a text, ``None`` unless real and ascending."""
    try:
        days = [
            datetime.date(year, int(m), int(d))
            for m, d in re.findall(r"(\d\d)\.(\d\d)\.", text)
        ]
    except ValueError:
        return None
    return days if all(a < b for a, b in pairwise(days)) else None


def _zone_dates(kind: str, text: str, year: int) -> list[datetime.date] | None:
    """One ÉAK zone cell: printed days, or a season rule with its bounds."""
    if kind == SELECTIVE:
        return _spelled_list(text, year) if _ZONE_SELECTIVE.fullmatch(text) else None
    printed = _ZONE_GREEN_DAYS.fullmatch(text)
    if printed:
        return _spelled_list(text, year)
    match = _ZONE_GREEN.fullmatch(text)
    if not match:
        return None
    trees = _spelled_list(match["trees"] or "", year)
    bounds = _spelled_list(f"{match['first']}. {match['last']}.", year)
    if trees is None or bounds is None:
        return None
    first, last = bounds
    weekday = _weekday_of(match["day"])
    step = 14 if match["step"].lower() == "kéthetente" else 7
    # Both ends of the season must be collection days of the rule.
    if first.weekday() != weekday or (last - first).days % step:
        return None
    season = [
        first + datetime.timedelta(days)
        for days in range(0, (last - first).days + 1, step)
    ]
    return sorted({*trees, *season})


def _cell_rounds(
    layout: PdfWordLayout, year: int, moves: Sequence[_Move]
) -> _StreetRounds:
    """ÉAK: the selective and green cells beside each zone's streets.

    A move printed in the cell itself is applied; a day some other notice
    moves is dropped, as it cannot be told whether it concerns this cell.
    """
    bands: list[tuple[PdfVector, list[_Entry]]] = []
    if _cell_streets(layout, bands) is None:
        return {}
    found: _StreetRounds = {}
    for kind, title in ((SELECTIVE, "Szelektív hulladék"), (GREEN, "Zöldhulladék")):
        heads = [w for w in layout.lines if w.text.strip() == title]
        for mixed, entries in bands:
            at = [w for w in heads if w.page == mixed.page]
            if not at:
                continue
            middle = (mixed.y0 + mixed.y1) / 2
            around = [
                v
                for v in layout.vectors
                if v.page == mixed.page
                and v.x0 < at[0].x < v.x1
                and v.x1 - v.x0 < 200
                and v.y0 < middle < v.y1
                and v.y1 - v.y0 > 15
                and v.y1 <= at[0].y + 8
            ]
            said = ""
            if around:
                cell = min(around, key=lambda v: (v.x1 - v.x0) * (v.y1 - v.y0))
                inside = [
                    w
                    for w in layout.lines
                    if w.page == cell.page
                    and cell.x0 < w.x < cell.x1
                    and cell.y0 < w.y < cell.y1
                ]
                said = " ".join(
                    w.text.strip()
                    for w in sorted(inside, key=lambda w: (-round(w.y), w.x))
                )
            own = _move_notices(said, year)
            said = re.sub(rf"({_DATE})\s*helyett\s*({_DATE})", " ", said)
            said = re.sub(r"\s+", " ", said).strip()
            dates = _zone_dates(kind, said, year)
            days: set[datetime.date] = set()
            if dates is not None:
                elsewhere = {
                    m.old for m in moves if m.kinds is None or kind in m.kinds
                } - {m.old for m in own}
                for when in dates:
                    moved = [m.new for m in own if m.old == when]
                    if moved:
                        if moved[0] is not None:
                            days.add(moved[0])
                    elif when not in elsewhere:
                        days.add(when)
            found.setdefault(kind, []).extend(_dated(e, days) for e in entries)
    return found


# A list's label: "PÁRATLAN SZERDA:", "PÉNTEK:".
_GROUP_LABEL = re.compile(
    rf"(?:(?P<parity>PÁROS|PÁRATLAN)(?:\s+HETI)?\s+)?(?P<day>{_DAY_NAME})\s*:\s*",
    re.IGNORECASE,
)


def _plan_rounds(
    text: str,
    pooled: Mapping[str, AbstractSet[datetime.date]],
    moves: Sequence[_Move],
) -> _StreetRounds:
    """Zöld Völgy: the town's printed days, told apart by the street plan.

    Each group ("PÁROS KEDD:") gets the table's days of that weekday and ISO
    week parity. A type is read only if its groups explain the printed days
    and each has a whole series.
    """
    found: _StreetRounds = {}
    headings = list(_PLAN_HEADING.finditer(text))
    groups: dict[str, list[tuple[tuple[int | None, int], list[str]]]] = {}
    broken: set[str] = set()
    # Weekdays of the flats' containers, emptied every week.
    flats: dict[str, set[int]] = {}
    for index, heading in enumerate(headings):
        kinds = [
            kind
            for kind, word in ((SELECTIVE, "SZELEKTÍV"), (GREEN, "ZÖLD"))
            if word in heading["types"].upper()
        ]
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        block: list[str] | None = None
        for line in text[heading.end() : end].split("\n"):
            line = line.strip()
            label = _GROUP_LABEL.match(line)
            words = heading["note"].upper()
            if label:
                said = f"{label['parity'] or ''} {words}".upper()
                parity = 1 if "PÁRATLAN" in said else 0 if "PÁROS" in said else None
                block = [line[label.end() :]]
                for kind in kinds:
                    groups.setdefault(kind, []).append(
                        ((parity, _weekday_of(label["day"])), block)
                    )
            elif re.match(r"(?:PÁROS|PÁRATLAN)\s+ÉS\b[^:]*:", line):
                block = None  # the flats' containers, beside the houses' round
                for kind in kinds:
                    flats.setdefault(kind, set()).update(
                        _weekdays_in(line.split(":")[0])
                    )
            elif _LIST_END.search(line) or re.search(r"hulladéknaptár", line):
                break
            elif re.match(r"(?:PÁROS|PÁRATLAN)\b", line):
                broken.update(kinds)
            elif block is not None:
                block.append(line)
    for kind, listed in groups.items():
        pool = pooled.get(kind)
        if not pool or kind in broken:
            continue
        series: dict[tuple[int | None, int], set[datetime.date]] = {}
        for (parity, weekday), _ in listed:
            series[parity, weekday] = {
                d
                for d in pool
                if d.weekday() == weekday and parity in (None, d.isocalendar()[1] % 2)
            }
        explained = set().union(
            *series.values(),
            {d for d in pool if d.weekday() in flats.get(kind, set())},
        )
        longest = max(map(len, series.values()))
        if len(explained) < 0.95 * len(pool) or any(
            len(days) < max(longest - 3, 10) for days in series.values()
        ):
            continue
        for key, block in listed:
            entries = _entries(block, frozenset(), ",")
            if not entries:
                found.pop(kind, None)
                break
            own = Document(0, datetime.date.min, datetime.date.max)
            own.rows = [(when, kind, "") for when in sorted(series[key])]
            _apply_notices(own, moves)
            found.setdefault(kind, []).extend(
                _dated(e, {when for when, _k, _g in own.rows}) for e in entries
            )
    return found


def _street_rounds(
    layout: PdfWordLayout,
    text: str,
    document: Document,
    moves: Sequence[_Move],
) -> _StreetRounds:
    """The selective and green days the PDF gives street by street."""
    rounds = _delkom_rounds(layout, text, document.year)[0]
    if rounds:
        return rounds
    rounds = _weekday_rounds(layout, text, document.pooled)
    if rounds:
        return rounds
    if "Körzet / utca" in text:
        return _cell_rounds(layout, document.year, moves)
    if "UTCA NEVE" in text and "KOMMUNÁLIS HULLADÉK" in text:
        return _row_rounds(layout, document.year)
    if re.search(r"^Közterület neve$", text, re.MULTILINE):
        return _table_rounds(layout.lines, text, document.year)
    if _PLAN_HEADING.search(text):
        return _plan_rounds(text, document.pooled, moves)
    return {}


def _read_street_rounds(
    layout: PdfWordLayout,
    text: str,
    document: Document,
    street: str,
    moves: Sequence[_Move],
    number: int | None = None,
    spelled: Mapping[str, str] | None = None,
) -> list[tuple[datetime.date, str, str]]:
    """One street's own days, for the types the table did not give."""
    have = {kind for _when, kind, _group in document.rows}
    rows = []
    rounds = _street_rounds(layout, text, document, moves)
    if BULKY not in rounds:
        rounds = {**rounds, BULKY: _bulky_streets(layout, text, document.year)}
    for kind, entries in rounds.items():
        if kind in have or not entries:
            continue
        name = (spelled or {}).get(kind, street)
        listed, _name, entry, needs = _lookup_street(entries, name, number)
        # (A district's mixed list may leave out whole zones: a street that
        # is not on it keeps its other types rather than raising.)
        if kind in (MIXED, BULKY) and not listed:
            continue
        document.streets = sorted({*document.streets, *_streets_of(entries)})
        document.listed |= listed
        document.needs_number |= needs and kind != BULKY
        if entry and entry.dates:
            rows += [(when, kind, "") for when in sorted(entry.dates)]
    return rows


def _type_mixed_rows(rows: Sequence[_Row]) -> None:
    """Read "kommunális" rows as the mixed round where each district has one.

    Abony prints the dates of all three rounds beside every district. A lone
    or unpaired "kommunális" line is a note or another kind of table.
    """
    mixed = [
        row
        for row in rows
        if row.waste_type is None and _loose(row.label.text) == "kommunalis"
    ]
    names = sorted(row.group for row in mixed)
    selective = sorted(row.group for row in rows if row.waste_type == SELECTIVE)
    if len(mixed) > 1 and all(names) and len(set(names)) == len(names) == len(mixed):
        if names == selective:
            for row in mixed:
                row.waste_type = MIXED


def _read_table(
    words: Sequence[PdfTextFragment],
    vectors: Sequence[PdfVector],
    borders: Sequence[PdfVector],
    document: Document,
    settlement: set[str],
    vocabulary: set[str],
    plans: Mapping[str, set[tuple[int | None, int]]],
) -> None:
    columns = _month_columns(words)
    if not columns:
        return
    # The header row's own height: a month can also be named in the text
    # above the table.
    header_y = max(w.y for w in words if w.x == columns[0][0] and len(w.text) > 2)
    spacing = (columns[-1][0] - columns[0][0]) / (len(columns) - 1)
    data_left = columns[0][0] - spacing / 2
    data_right = columns[-1][0] + spacing / 2
    document.first = datetime.date(document.year, columns[0][1], 1)
    document.last = (
        datetime.date(document.year + 1, 1, 1)
        if columns[-1][1] == 12
        else datetime.date(document.year, columns[-1][1] + 1, 1)
    ) - datetime.timedelta(days=1)

    # A cell's first number can hang over the column's left edge when a
    # remark follows it ("26 karácsonyfa").
    data = [
        w
        for w in words
        if w.y < header_y - 2
        and (data_left < w.x < data_right or _overhangs(w, data_left, spacing / 4))
    ]
    table = _rows(
        words,
        vectors,
        header_y,
        data_left,
        settlement,
        spacing / 4,
        vocabulary,
        borders,
    )
    if not document.street_list:
        _type_mixed_rows(table)
    rows = [
        part
        for row in table
        if row.waste_type is not None
        for days_row in _weekday_rows(row, data)
        for part in _split_row(days_row, data, settlement)
    ]
    _widen_line_cells(rows, data, header_y)
    _drop_weekday_hints(rows)
    if any(
        _loose(w.text).startswith(("vegyes", "kommunalis"))
        for row in rows
        for w in row.names
    ):
        document.mixed_by_district = True
    # Used only where every district row states one weekday, the same in all
    # rows of a district.
    stated = {(row.group, row.mixed_day) for row in rows if not row.extra}
    if len({group for group, _day in stated}) == len(stated):
        document.mixed_days.update(
            {group: day for group, day in stated if day is not None}
            if all(day is not None for _group, day in stated)
            else {}
        )
    document.mixed_days.update(
        {row.group: row.area_day for row in rows if row.area_day is not None}
    )
    cells: dict[int, dict[int, list[PdfTextFragment]]] = {}
    merged = _merged_cells(rows, data, vectors, spacing)
    for word in data:
        index = next(
            (i for i, r in enumerate(rows) if r.y0 - 1 <= word.y <= r.y1 + 1), None
        )
        shared = merged.get(id(word), [] if index is None else [index])
        for index in shared:
            month = min(columns, key=lambda column: abs(column[0] - word.x))[1]
            cells.setdefault(index, {}).setdefault(month, []).append(word)

    green = [
        index
        for index, row in enumerate(rows)
        if row.waste_type == GREEN and not row.extra
    ]
    if len(green) == 1 and not rows[green[0]].group:
        document.green_cells = {
            month: " ".join(_lines(cell))
            for month, cell in cells.get(green[0], {}).items()
        }

    # Several rows of one waste type are districts. If one of them has no
    # name, or two have the same, the names were not read reliably: such a
    # type is left out rather than given to the wrong district.
    unclear: set[str] = set()
    # Types whose rows are all whole but share a name (Tószeg prints "I." twice
    # for green): the type is left out, nothing is wrong with the others.
    twice: set[str] = set()
    districts: dict[str, list[_Row]] = {}
    for row in rows:
        if row.waste_type and not row.extra:
            districts.setdefault(row.waste_type, []).append(row)
    for waste_type, same in districts.items():
        groups = {row.group for row in same}
        if (
            len(same) > 1
            and len(groups) < len(same)
            and all(row.labelled and row.bounded and row.group for row in same)
        ):
            twice.add(waste_type)
        elif len(same) > 1 and (
            len(groups) < len(same) or not all(row.labelled for row in same)
        ):
            unclear.add(waste_type)

    # A type's only row, named for the settlement and its parts, is everybody's.
    single = all(len(same) == 1 for same in districts.values())
    for waste_type, same in districts.items():
        if single and _is_whole_and_parts(same[0].group, settlement):
            same[0].group, same[0].everyone = "", True
        document.everyone.update(waste_type for row in same if row.everyone)
        # "Domony" beside one row and "Domonyvölgy" beside the next: where a
        # type has several rows, the settlement's name is a district's too.
        if len(same) > 1:
            for row in same:
                if not row.everyone:
                    row.group = row.group or row.printed
    for row in rows:
        if row.extra and _is_whole_and_parts(row.group, settlement):
            row.group = ""

    # A type's one row without a district of its own, beside district rows.
    # Where another row is named for the settlement itself ("Lenti" beside
    # "Városrészek"), that name is one district and this row is its; else the
    # row is everybody's.
    for waste_type, same in districts.items():
        row = same[0]
        if len(same) > 1 or row.group:
            continue
        if not (row.bounded or _names_the_whole(row, rows, document.name)):
            continue
        if row.printed and _letters(row.printed) not in settlement:
            continue
        if any(
            other is not row and row.printed and other.group == row.printed
            for other in rows
        ):
            row.group = row.printed
        else:
            document.everyone.add(waste_type)
    if any(row.group and not row.bounded for row in rows):
        document.unbounded = True

    columns_by_month = [(month, x) for x, month in columns]
    found: dict[tuple[str, str], list[datetime.date]] = {}
    for index, row_cells in cells.items():
        # A row whose cells do not stand under the month headers belongs to
        # another table on the page (Sásd): its months cannot be told.
        centres = dict(columns_by_month)
        aligned = all(
            abs((min(w.x for w in cell) + max(w.x for w in cell)) / 2 - centres[month])
            < 0.4 * spacing
            for month, cell in row_cells.items()
            if any(_DAY.search(w.text) for w in cell)
        )
        # (Its small bins' days are read from the text, see _small_bin_rows.)
        if any(w.text == "Szigetes" for cell in row_cells.values() for w in cell):
            continue
        by_district = _row_dates(row_cells, document.year) if aligned else None
        kind = rows[index].waste_type
        if kind is None or kind in twice:
            continue
        if by_district is None:
            rule = _rule_row(rows, index, data, borders, columns, document.year)
            if isinstance(rule, _OwnDay):
                if not rows[index].group:
                    document.own_day.append(rule)
                    continue
            elif rule is not None:
                by_district = rule
        # (A row of dashes says there is no such collection.)
        # "Páros naptári heteken" alone names the weeks but no day anywhere:
        # the type is left out, which says nothing about the other rows.
        if by_district is None and _names_no_day(row_cells.values()):
            continue
        if not (by_district and any(by_district.values())) and any(
            re.search(r"\w", w.text) for cell in row_cells.values() for w in cell
        ):
            document.dropped = True
        if by_district is None:
            # One district's row unreadable: the others must not stand in
            # for it.
            if len(districts.get(kind, [])) > 1:
                unclear.add(kind)
            continue
        for code, dates in by_district.items():
            found.setdefault((kind, code or rows[index].group), []).extend(dates)

    # A row without any cell of days.
    if any(index not in cells and not row.extra for index, row in enumerate(rows)):
        document.dropped = True

    bounded = all(row.bounded for row in rows)
    for (kind, group), dates in found.items():
        if (
            kind in unclear
            or _is_town_wide(dates)
            or _merges_streets(dates, plans.get(kind, set()))
        ):
            document.town_wide = True
            # A block of flats' days together ("Szekszárd Társasházak") beside
            # another district's own row: that district gets nothing of the
            # type, the others keep theirs.
            if not (
                bounded
                and group
                and kind not in unclear
                and _is_town_wide(dates)
                and any(
                    other_kind == kind and other != group and not _is_town_wide(days)
                    for (other_kind, other), days in found.items()
                )
            ):
                document.dropped = True
            if not group:
                document.pooled.setdefault(kind, set()).update(dates)
        else:
            document.rows.extend((when, kind, group) for when in dates)


def _mixed_name(text: str) -> str:
    """A district name from the text before its weekday ("" when it is none)."""
    # "K(örzet)1" spells out what the K stands for.
    name = re.sub(r"(?<=\w)\(\w+\)(?=\d)", "", text)
    name = _MIXED_FILLER.sub(" ", name)
    name = re.sub(r"\s+", " ", name).strip(" ,;:.–-→„”\"'")
    if (
        not re.search(r"[^\W\d_]", name)
        or len(name) > 60
        or len(name.split()) > 6
        or name.count("(") != name.count(")")
        # ("1-es körzet (K1)" is a name, not a span of time.)
        or _MIXED_SEASON.search(re.sub(r"\d+-(?:es|as|ös|ik)\b", "", name))
        or re.search("|".join(recurrence.month_names("hu")), name, re.IGNORECASE)
    ):
        return ""
    return name


_ROMAN_DISTRICT = re.compile(r"\([IVX]+\.\s+körzet\)", re.IGNORECASE)


def _mixed_rules(head: str) -> list[tuple[str, int]]:
    """The weekly mixed-waste day(s) the note names: [(district, weekday)].

    One weekday (however often repeated) is the settlement's day. Several are
    days per district only where each weekday follows a district name
    ("Vizslás- PÉNTEK, Vizslás-Újlak- CSÜTÖRTÖK", "K(örzet)1 – HÉTFŐ, K2 –
    KEDD", "Belterület SZERDA Külterület HÉTFŐ") or is followed by a district
    code ("HÉTFŐ (K-1), KEDD (K-2)"). Anything else ("HÉTFŐ, CSÜTÖRTÖK",
    "HÉTFŐ (télen KEDD)", "HÉTFŐ – PÉNTEK") depends on the street or the
    season and gives no rule.
    """
    day_pattern = "|".join(recurrence.weekday_names("hu"))
    pieces = re.split(rf"\b({day_pattern})\b", head, flags=re.IGNORECASE)
    texts = pieces[0::2]
    days = [recurrence.weekday(day, "hu") for day in pieces[1::2]]
    weekdays = [day for day in days if day is not None]
    if len(weekdays) != len(days) or not weekdays:
        return []
    if len(set(weekdays)) == 1:
        return [("", weekdays[0])]
    before = [_mixed_name(text) for text in texts[:-1]]
    after = [_mixed_name(text.strip(" ()–-,;")) for text in texts[1:]]
    if all(before) and len({_letters(name) for name in before}) == len(before):
        return list(zip(before, weekdays, strict=True))
    if not texts[0].strip() and all(_CODE.fullmatch(name) for name in after):
        if len(set(after)) == len(after):
            return list(zip(after, weekdays, strict=True))
    # "CSÜTÖRTÖK (I. körzet), PÉNTEK (II. körzet)"
    if (
        not texts[0].strip()
        and all(_ROMAN_DISTRICT.fullmatch(text.strip(" ,;")) for text in texts[1:])
        and len(set(after)) == len(after)
    ):
        return list(zip(after, weekdays, strict=True))
    return []


def _zone_rules(head: str) -> list[tuple[str, int]]:
    """Days per housing zone named after them: [(zone, weekday)].

    A zone listed with two days is collected on both. Every day of the line
    must name its zones, and nothing else may stand on it.
    """
    head = head.strip()
    found = list(_ZONE_DAY.finditer(head))
    if not found or "".join(m[0] for m in found) != head:
        return []
    rules = [
        (zone, _weekday_of(m[1])) for m in found for zone in re.split(r"\s+és\s+", m[2])
    ]
    return rules if len({zone for zone, _day in rules}) > 1 else []


def _zone_lines(note: str) -> list[tuple[str, frozenset[int] | None]]:
    """Named areas with their days, one after the other: [(area, weekdays)].

    "Alsóváros HÉTFŐ / Móraváros CSÜTÖRTÖK", also with the names and the days
    set in two columns. One weekday, or two joined by "és", are the area's
    days; any other list ("HÉTFŐ – PÉNTEK", "SZERDA, CSÜTÖRTÖK") does not
    tell them, and the area gets ``None``. Every day must follow a name and
    nothing else may stand in the block, or nothing is read: an unnamed
    remainder ("CSÜTÖRTÖK / Dombori: ...") is never guessed.
    """
    block = re.split(r"Kérjük|Szolgáltató|Ürítési|Viridis|Vegyes hulladék", note)[0]
    # A notice that the area's day is new ("… szerdáról csütörtökre módosult!")
    # is not an area of its own.
    block = re.sub(r"Figyelem![^!]*?módosult!", "", block)
    # "HÉTFŐ? KEDD": a sign lost in print; the area's day cannot be told.
    block = re.sub(
        rf"({_DAY_NAME})\s*\?\s*(?={_DAY_NAME})", r"\1 – ", block, flags=re.IGNORECASE
    )
    expression = re.compile(
        rf"(?<!\w){_DAY_NAME}(?:\s*(?:,|és|-|–|—)\s*{_DAY_NAME})*(?!\w)",
        re.IGNORECASE,
    )
    waiting: list[str] = []
    found: list[tuple[str, frozenset[int] | None]] = []
    for line in block.split("\n"):
        start = 0
        for match in expression.finditer(line):
            name = line[start : match.start()].strip(" ,;:-–")
            start = match.end()
            if name:
                waiting.append(name)
            if not waiting:
                return []
            said = match[0]
            sure = re.fullmatch(
                rf"{_DAY_NAME}(?:\s+és\s+{_DAY_NAME})?", said, re.IGNORECASE
            )
            found.append((waiting.pop(0), _weekdays_in(said) if sure else None))
        rest = line[start:].strip(" ,;:-–.")
        if rest:
            waiting.append(rest)
    months = "|".join(recurrence.month_names("hu"))
    if (
        waiting
        or len(found) < 2
        or len({_letters(name) for name, _days in found}) != len(found)
        or not all(
            name[:1].isupper()
            and len(name) <= 80
            and name.count("(") == name.count(")")
            # (House numbers are a range too, so not _MIXED_SEASON.)
            and not re.search(r"időszak|szezon|télen|nyáron", name, re.IGNORECASE)
            and not re.search(months, name, re.IGNORECASE)
            and not _NAME_NOISE.search(name)
            for name, _days in found
        )
    ):
        return []
    return found


def _as_table_names(
    areas: Sequence[tuple[str, frozenset[int] | None]],
    rows: Sequence[tuple[datetime.date, str, str]],
) -> list[tuple[str, frozenset[int] | None]]:
    """Areas of the mixed line under the table's fuller name for them.

    "Hókamalom" is the rows' "Hókamalom puszta". Only where one area alone
    fits one district: "Déli városrész" and "Északi városrész" both fit "Déli
    és Északi városrész" and stay as they are.
    """
    table = sorted({group for _when, _kind, group in rows if group})

    def fits(area: str) -> list[str]:
        words = set(_loose(area).split())
        return [name for name in table if words < set(_loose(name).split())]

    taken = [name for area, _days in areas for name in fits(area)]
    exact = {_letters(name) for name in table}
    found: list[tuple[str, frozenset[int] | None]] = []
    for area, days in areas:
        names = fits(area)
        alone = all(taken.count(name) == 1 for name in names)
        if _letters(area) in exact or not names or not alone:
            found.append((area, days))
        elif len(names) == 1:
            found.append((names[0], days))
        elif days is None:
            # "Külterület" is the rows' "külterület – Hétfő" and "– Kedd":
            # each can be chosen and gets no mixed days.
            found.extend((name, None) for name in names)
        else:
            found.append((area, days))
    return found


def _days_in_names(
    note: str, rows: Sequence[tuple[datetime.date, str, str]]
) -> list[tuple[str, int]]:
    """Days of districts named for them: "Hétfői körzet", "II. körzet KEDD".

    Only where the mixed note is just the list of weekdays ("HÉTFŐI, KEDDI,
    ... NAPON TÖRTÉNIK"), every district's name holds one of them, all of them
    are used, and the district's printed days fall on it.
    """
    block = re.split(r"Kérjük|Szolgáltató|A körzetbeosztás", note)[0]
    days = re.findall(rf"{_DAY_NAME}i?(?!\w)", block, re.IGNORECASE)
    rest = re.sub(rf"{_DAY_NAME}i?(?!\w)|\bés\b|napon\s+történik|[\s,.]", "", block,
                  flags=re.IGNORECASE)  # fmt: skip
    if len(days) < 2 or rest:
        return []
    found = []
    for group in sorted({g for _when, _kind, g in rows if g}):
        named = _weekdays_in(group)
        dates = [when for when, _kind, g in rows if g == group]
        if len(named) != 1 or not dates:
            return []
        day = next(iter(named))
        # (Holidays move a few.)
        if sum(when.weekday() == day for when in dates) < 0.9 * len(dates):
            return []
        found.append((group, day))
    if {day for _group, day in found} != {_weekday_of(day) for day in days}:
        return []
    return found


def _same_day_in_cells(text: str, head: str) -> bool:
    """Whether every district's own cell repeats the one day under the table."""
    cells = [cell.strip() for cell in _CELL_MIXED.findall(text)]
    rules = _mixed_rules(head)
    if len(cells) < 2 or len(rules) != 1 or rules[0][0]:
        return False
    if _MIXED_STREETS.search(re.sub(r"\s+", " ", text)):
        return False
    # (The street list's headings go on with the other types on the same line.)
    return all(
        re.fullmatch(rf"minden\s+{_WEEKDAY}", cell, re.IGNORECASE)
        and _weekday_of(cell.split()[1]) == rules[0][1]
        for cell in cells
    )


def _note_dates(note: str, year: int) -> list[tuple[int, int, datetime.date]]:
    """The dates a note spells out, as (start, end, date) in reading order."""
    month_names = recurrence.month_names("hu")
    pattern = re.compile(
        r"(?P<y>20\d\d)\.\s?(?P<m>\d{1,2})\.\s?(?P<d>\d{1,2})(?!\d)"
        rf"|(?P<name>{'|'.join(month_names)})\s+(?P<nd>\d{{1,2}})\."
        r"|(?<![\d.])(?P<sm>\d{1,2})\.(?P<sd>\d{1,2})(?!\d)",
        re.IGNORECASE,
    )
    dates = []
    for match in pattern.finditer(note):
        if match["y"]:
            parts = (int(match["y"]), int(match["m"]), int(match["d"]))
        elif match["name"]:
            month = month_names.index(match["name"].lower()) + 1
            parts = (year, month, int(match["nd"]))
        else:
            parts = (year, int(match["sm"]), int(match["sd"]))
        try:
            dates.append((match.start(), match.end(), datetime.date(*parts)))
        except ValueError:
            continue
    return dates


def _mixed_moves(note: str, year: int) -> list[tuple[datetime.date, datetime.date]]:
    """Collections the note moves for a holiday: [(printed day, new day)].

    "Áthelyezett gyűjtési nap: március 29. helyett március 27.", "kivéve
    01.01. helyett 01.03. SZOMBAT", "2026.01.01., újév csütörtök, 01.03.
    szombatra", "A 2026.12.24. ... áthelyezésre kerül 2026.12.23.".
    """
    moves = []
    dates = _note_dates(note, year)
    for (start, end, moved), (after, _end, target) in pairwise(dates):
        between = note[end:after]
        lead = note[max(0, start - 45) : start]
        marked = re.search(r"helyett|áthelyezésre", between, re.IGNORECASE) or (
            re.search(r"Áthelyezett", lead, re.IGNORECASE)
        )
        other = re.search(r"szelektív|zöld", lead + between, re.IGNORECASE)
        if not marked or other or re.search(r"\d", between) or len(between) > 45:
            continue
        # "01.01. helyett 12.31.": the new day may lie in the year before.
        target = min(
            (target.replace(year=target.year + shift) for shift in (-1, 0, 1)),
            key=lambda when: abs((when - moved).days),
        )
        if 0 < abs((target - moved).days) <= 7:
            moves.append((moved, target))
    return moves


def _weekday_of(word: str) -> int:
    """The weekday of an inflected name ("keddről", "szerdai")."""
    stems = ("hét", "ked", "sze", "csü", "pén", "szo", "vas")  # codespell:ignore vas
    return stems.index(word[:3].lower())


# A full date with its weekday: "2027. 12. 24. péntek".
_DATED_WEEKDAY = re.compile(
    rf"(20\d\d)\.\s*(\d{{1,2}})\.\s*(\d{{1,2}})\.?,?\s*({_WEEKDAY})", re.IGNORECASE
)


def _calendar_year(text: str, titled: int) -> int:
    """The year of a calendar titled ``titled``.

    Végegyháza's calendar for 2027 is titled "2026. évi hulladéknaptár"; the
    collections it moves are all of 2027. The next year is taken only where
    nothing is dated in the titled one, a date after January is among them (a
    calendar may tell where next year's first collection goes) and every
    weekday is right for it.
    """
    dated = {
        (int(year), int(month), int(day), _weekday_of(name))
        for year, month, day, name in _DATED_WEEKDAY.findall(text)
    }
    if {year for year, *_rest in dated} != {titled + 1}:
        return titled
    if all(month == 1 for _year, month, _day, _name in dated):
        return titled
    try:
        right = all(
            datetime.date(year, month, day).weekday() == weekday
            for year, month, day, weekday in dated
        )
    except ValueError:
        return titled
    return titled + 1 if right else titled


def _weekly(weekday: int, first: datetime.date, last: datetime.date) -> set:
    if first > last:
        return set()
    return {
        _marked(day)
        for day in recurrence.recurring_within(
            recurrence.next_weekday(weekday, on_or_after=first),
            datetime.timedelta(weeks=1),
            not_before=first,
            until=last,
        )
    }


def _spelled_dates(text: str, year: int) -> list[datetime.date]:
    """The :data:`_DATE` days in a text; one without a year is ``year``'s."""
    months = recurrence.month_names("hu")
    dates = []
    for y, name, number, day in _DATE_PARTS.findall(text):
        month = months.index(name.lower()) + 1 if name else int(number)
        try:
            dates.append(datetime.date(int(y or year), month, int(day)))
        except ValueError:
            continue
    return dates


def _spelled_date(text: str, year: int) -> datetime.date | None:
    return next(iter(_spelled_dates(text, year)), None)


def _listed_moves(
    text: str, year: int
) -> dict[datetime.date, list[tuple[datetime.date | None, set[str]]]]:
    """Mixed-waste collections moved by a list of single days.

    Returns {printed day: [(new day, district codes)]}; the new day is ``None``
    where the sentence announces a move that cannot be read or that is for
    blocks of flats. Entries for other waste types only are left out.
    """
    moves: dict[datetime.date, list[tuple[datetime.date | None, set[str]]]] = {}

    def add(printed: str, target: datetime.date | None, context: str) -> None:
        # A move for flats only says nothing of the houses, and one printed
        # beside the houses' move cannot be told apart from it: such a day is
        # dropped with nothing added.
        if re.search(r"lakótelep|társasház|intézmény", context, re.IGNORECASE):
            target = None
        if not re.search(r"kommunális|vegyes", context, re.IGNORECASE) and (
            re.search(r"szelektív|zöld|konyhai|üveg|papír", context, re.IGNORECASE)
        ):
            return
        old = _spelled_date(printed, year)
        if old is None:
            return
        if target is not None:
            # "2027.12.30. ... 2026.12.29." is a typo for the same year's day.
            target = min(
                (target.replace(year=target.year + shift) for shift in (-1, 0, 1)),
                key=lambda when: abs((when - old).days),
            )
            if not 0 < abs((target - old).days) <= 10:
                target = None
        codes = {code.lower() for code in re.findall(r"\bK\d{1,2}\b", context)}
        moves.setdefault(old, []).append((target, codes))

    found = list(_MOVE.finditer(text))
    sections = list(_MOVE_SECTION.finditer(text))
    for match in found:
        # A move listed under another waste type's heading is not ours.
        above = [
            s[1].lower()
            for s in sections
            if match.start() - 400 < s.start() < match.start()
        ]
        if above and above[-1] in ("szelektív", "zöld"):
            continue
        tail = re.split(
            rf"•|Lomtalan|{_DATE}", text[match.end() : match.end() + 90], maxsplit=1
        )[0]
        # (The next list's heading is not part of this move.)
        tail = _MOVE_SECTION.split(tail, maxsplit=1)[0]
        target = _spelled_date(match["new"], year)
        old = _spelled_date(match["old"], year)
        if target and old:
            shifted = min(
                (target.replace(year=target.year + shift) for shift in (-1, 0, 1)),
                key=lambda when: abs((when - old).days),
            )
            if shifted.weekday() != _weekday_of(match["day"]):
                target = None  # the date and the weekday disagree
        add(match["old"], target, match["mid"] + " " + tail)
    # ("kivéve újév napját: ennek gyűjtése január 2-án (szombaton) lesz")
    new_year = _NEW_YEAR_ON.search(text)
    if new_year and datetime.date(year, 1, 1) not in moves:
        target = datetime.date(year, 1, int(new_year["new"]))
        if target.weekday() == _weekday_of(new_year["day"]):
            moves[datetime.date(year, 1, 1)] = [(target, set())]
    for match in _MOVE_START.finditer(text):
        if not any(m.start() <= match.start() < m.end() for m in found):
            add(match["old"], None, text[match.start() : match.end() + 60])
    return moves


def _apply_moves(
    dates: set[datetime.date],
    moves: Mapping[datetime.date, Sequence[tuple[datetime.date | None, set[str]]]],
    group: str,
) -> None:
    """Move a district's collections; drop a day whose new day is unclear."""
    # "K2", "K-2", "2-es körzet (K2)".
    mine = _codes_in(group) or (
        {_letters(group)} if _CODE.fullmatch(group) else frozenset()
    )
    for old, entries in moves.items():
        if old not in dates:
            continue
        relevant = [
            target for target, codes in entries if not codes or not mine or codes & mine
        ]
        if not relevant:
            continue
        dates.discard(old)
        target = relevant[0]
        if target is not None and len(set(relevant)) == 1:
            dates.add(target)


def _day_change(
    text: str, year: int
) -> tuple[datetime.date, int | None, int | None] | None:
    """A change of the mixed-waste weekday during the year.

    Returns (day it applies from, old weekday, new weekday); the weekdays are
    ``None`` where the notice does not give them.
    """
    for since in _SINCE_DAY.finditer(text):
        try:
            when = datetime.date(int(since[1] or year), int(since[2]), int(since[3]))
        except ValueError:
            continue
        window = text[max(0, since.start() - 110) : since.end() + 150]
        # From every "vegyes"/"kommunális": one in the table's label must not
        # swallow the notice's own ("a kommunális, szelektív, zöld … napja").
        for start in re.finditer(r"kommunális|vegyes", window, re.IGNORECASE):
            match = _DAY_CHANGE.match(window, start.start())
            if not match:
                continue
            mid = match["mid"]
            if re.search(r"szelektív|zöld", mid, re.IGNORECASE) and not (
                mid.lstrip().startswith(",")
            ):
                continue
            old = _weekday_of(match["old"]) if match["old"] else None
            return when, old, _weekday_of(match["new"])
        if _CHANGE_UNREAD.search(window):
            return when, None, None
    return None


def _apply_transition(
    dates: set[datetime.date], text: str, first: datetime.date, year: int
) -> set[datetime.date]:
    """Replace the start of the weekly series by the days a notice lists."""
    listed = [_spelled_date(m[1], year) for m in _NAMED_DAY.finditer(text)]
    for match in _DAY_LIST.finditer(text):
        listed += _spelled_dates(match[1], year)
    days = [day for day in listed if day is not None]
    if days:
        end = max(days)
        return {d for d in dates if d > end} | {d for d in days if d >= first}
    if _TRANSITION.search(text):
        return {d for d in dates if d.month != first.month}
    return dates


def _named_days(
    head: str, rows: Sequence[tuple[datetime.date, str, str]]
) -> list[tuple[str, int]]:
    """A district's own day after the town's list: "Gyapa: CSÜTÖRTÖK".

    Only names the table rows use are taken, and only with a single weekday.
    """
    found = []
    for group in sorted({g for _when, _kind, g in rows if g}):
        match = re.search(
            rf"(?<!\w){re.escape(group)}\s*:\s*({_WEEKDAY})(?![\w]|\s*[,–-])",
            head,
            re.IGNORECASE,
        )
        if match:
            found.append((group, _weekday_of(match[1])))
    return found


_NOTICE_TWO_DAYS = re.compile(
    rf"\s*({_WEEKDAY})\s*(?:,|és)\s*({_WEEKDAY})\s*", re.IGNORECASE
)


def _day_elsewhere(layout: PdfWordLayout, text: str) -> bool:
    """Whether the weekday read after the mixed label belongs to another cell.

    The lines' reading order can put a table row between the label and what
    follows it. A weekday on a line of its own counts only shortly under the
    label, in its column, or inside the box that holds the label.
    """
    match = _MIXED_DAY.search(text)
    day = match and re.compile(_WEEKDAY, re.IGNORECASE).search(text, match.start(1))
    if not match or not day or day.start() - match.start(1) > _MIXED_HEAD:
        return False
    label = layout.lines[text.count("\n", 0, match.start())]
    line = layout.lines[text.count("\n", 0, day.start())]
    if line.page != label.page:
        return True
    if abs(line.y - label.y) <= 3:
        return False

    def holds(box: PdfVector, word: PdfTextFragment) -> bool:
        return (
            box.page == word.page
            and box.x0 - 2 <= word.x <= box.x1 + 2
            and box.y0 - 2 <= word.y <= box.y1 + 2
        )

    # Directly under the label, in its column.
    if -3 <= label.y - line.y <= 30 and -100 <= line.x - label.x <= 250:
        return False
    boxes = [
        v
        for v in layout.vectors
        if holds(v, label) and 6 < v.y1 - v.y0 < 200 and v.x1 - v.x0 > 20
    ]
    box = min(boxes, key=lambda v: (v.x1 - v.x0) * (v.y1 - v.y0), default=None)
    return box is None or not holds(box, line)


# "CSÜTÖRTÖK / Dombori: HÉTFŐ,KEDD,SZERDA" (that area's days are not told)
# and "(Baromállás dülő településrészen KEDD) PÉNTEK" (2026: the day first):
# one area beside the rest of the settlement.
_BUT_AREA_LIST = re.compile(
    rf"(?P<day>{_DAY_NAME}) (?P<area>[A-ZÁÉÍÓÖŐÚÜŰ][\w-]+): ?"
    rf"{_DAY_NAME}(?: ?, ?{_DAY_NAME})+",
    re.IGNORECASE,
)
_AREA_APART = rf"\((?P<area>[^():]+?) településrészen (?P<other>{_DAY_NAME})\)"
_BUT_AREA_PART = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        rf"{_AREA_APART} (?P<day>{_DAY_NAME})",
        rf"(?P<day>{_DAY_NAME}) {_AREA_APART}",
    )
)


def _area_series(note: str, document: Document) -> dict:
    """{area: days} where the mixed line excepts one named area, else {}."""
    block = re.sub(r"\s+", " ", note.split("Kérjük")[0]).strip()
    patterns = (*_BUT_AREA_PART, _BUT_AREA_LIST)
    match = next(filter(None, (p.fullmatch(block) for p in patterns)), None)
    if not match or not document.name:
        return {}
    document.zoned = document.optional_area = True
    series = {
        document.name: _weekly(_weekday_of(match["day"]), document.first, document.last)
    }
    if other := match.groupdict().get("other"):
        series[match["area"]] = _weekly(
            _weekday_of(other), document.first, document.last
        )
    else:
        document.silent.add(match["area"])
    return series


def _mixed_series(text: str, document: Document, settlement: set[str]) -> dict:
    """{district: collection days} of the weekly mixed round."""
    series = {
        group: _weekly(weekday, document.first, document.last)
        for group, weekday in document.mixed_days.items()
    }
    # ("" is the whole settlement's own ranges.)
    if ranged := document.seasons.get(""):
        days: set[datetime.date] = set()
        for first, last, weekday in ranged:
            days |= _weekly(weekday, max(first, document.first), last)
        return {"": days}
    if any(document.seasons.values()):
        document.zoned = True
        for zone, spans in document.seasons.items():
            if spans is None:
                document.silent.add(zone)
                continue
            series[zone] = set()
            for first, last, weekday in spans:
                series[zone] |= _weekly(weekday, max(first, document.first), last)
        return series
    match = _MIXED_DAY.search(text)
    if not match or document.day_elsewhere:
        return series
    # A change notice's "Vegyes hulladékgyűjtési nap: Kedd, péntek", alone on
    # its line and with no street list: the whole settlement, on both days.
    both = _NOTICE_TWO_DAYS.fullmatch(match[1].strip().split("\n")[0])
    if document.since and both and not series:
        days = _weekly(_weekday_of(both[1]), document.since, document.last)
        days |= _weekly(_weekday_of(both[2]), document.since, document.last)
        return {"": days}
    if not series and (areas_apart := _area_series(match[1], document)):
        return areas_apart
    note = re.sub(r"\s+", " ", _MIXED_DAY_END.split(match[1], maxsplit=1)[0])
    if _MIXED_MISPRINT.fullmatch(note):
        note = "csütörtök"
    pointer = _MIXED_NO_DAY.search(note[:_MIXED_HEAD])
    day = re.search(_WEEKDAY, note, re.IGNORECASE)
    if pointer and (not day or pointer.start() < day.start()):
        return series
    # "K3 – HÉTFŐ (04. 15.–10. 31.)": that district's day holds in the season.
    seasonal = list(_DAY_SEASON.finditer(note))
    note = _DAY_SEASON.sub(lambda match: match["day"], note)
    if _SEASONAL.search(note) or len(seasonal) > 1:
        return series  # one weekday would be wrong for part of the year
    head = _MIXED_HEAD_END.split(note[:_MIXED_HEAD], maxsplit=1)[0]
    if not head.strip():
        # "Áthelyezett gyűjtési nap: 2026.01.01., újév csütörtök, 01.03.
        # szombatra CSÜTÖRTÖK": the day follows the holiday note.
        head = _day_after_moves(note, document.year)
    if document.mixed_by_district and not _same_day_in_cells(text, head):
        return series
    zones = _zone_rules(head)
    head = _MIXED_FLATS_LINE.sub(" ", _MIXED_FLATS.sub(" ", head))
    head = _MIXED_MOVED.sub(" ", head)
    first = document.first
    since = _MIXED_FROM.search(head)
    after = _AFTER_DAY.search(head)
    try:
        if since:
            first = max(first, datetime.date(*(int(part) for part in since.groups())))
        elif after:
            month = recurrence.month(after[2], "hu") or 0
            start = datetime.date(int(after[1]), month, int(after[3]))
            first = max(first, start + datetime.timedelta(days="után" in after[0]))
    except ValueError:
        return series
    document.zoned = bool(zones)
    rules = zones or _mixed_rules(head)
    season: int | None = None
    if seasonal:
        # Which rule the season limits: only where every weekday is a rule.
        printed = list(re.finditer(_WEEKDAY, head, re.IGNORECASE))
        ahead = note[: seasonal[0].start()]
        season = len(re.findall(_WEEKDAY, ahead, re.IGNORECASE))
        if zones or len(rules) != len(printed) or season >= len(rules):
            return series
    stated: dict[str, set[datetime.date]] = {}
    changes = list(_AREA_CHANGE.finditer(re.sub(r"\s+", " ", text)))
    if not rules:
        areas = _as_table_names(_zone_lines(match[1]), document.rows)
        # (An area with unsure days can be chosen and gets no mixed days.)
        if any(days for _name, days in areas):
            document.silent.update(name for name, days in areas if days is None)
            rules = [(name, day) for name, days in areas for day in days or ()]
    if not rules and not document.street_list:
        rules = _days_in_names(match[1], document.rows)
    for index, (name, weekday) in enumerate(rules or _named_days(head, document.rows)):
        # "Vizslás- PÉNTEK, Vizslás-Újlak- CSÜTÖRTÖK": beside another area the
        # settlement's own name is an area too.
        group = "" if len(rules) == 1 and _letters(name) in settlement else name
        # The box keeps the day a notice says the area has left: neither is
        # certain.
        if group and any(
            _letters(group) in _letters(change["area"])
            and _weekday_of(change["old"]) == weekday
            for change in changes
        ):
            document.silent.add(group)
            continue
        if index == season:
            days = _seasonal_days(seasonal[0], weekday, text, first, document)
        else:
            days = _weekly(weekday, first, document.last)
        stated.setdefault(group, set()).update(days)
    return series | stated


def _day_after_moves(note: str, year: int) -> str:
    """The mixed day of a note that opens with a holiday move.

    "… január 1. helyett CSÜTÖRTÖK január 3., szombat": the day stands between
    the columns' lines and must be the replaced date's own. Otherwise what
    follows the last date, less a weekday describing that date.
    """
    dates = _note_dates(note, year)
    if not dates:
        return ""
    between = re.search(rf"helyett\s+({_WEEKDAY})\b", note, re.IGNORECASE)
    if between:
        before = [date for _start, end, date in dates if end <= between.start()]
        if before and before[-1].weekday() == _weekday_of(between[1]):
            return between[1]
    end = max(end for _start, end, _date in dates)
    return _DATE_DAY.sub("", note[end : end + _MIXED_HEAD])


def _seasonal_days(
    season: re.Match[str],
    weekday: int,
    text: str,
    first: datetime.date,
    document: Document,
) -> set[datetime.date]:
    """The days of a round printed with a season.

    The weekday inside the season; outside it only the day the PDF states for
    exactly the rest of the year, else nothing.
    """

    def day_of(value: str) -> datetime.date | None:
        month, day = (int(part) for part in value.split("."))
        try:
            return datetime.date(document.year, month, day)
        except ValueError:
            return None

    start, end = day_of(season["from"]), day_of(season["to"])
    if not start or not end or start > end:
        return set()
    days = _weekly(weekday, max(first, start), end)
    rest = list(_OFF_SEASON.finditer(re.sub(r"\s+", " ", text)))
    one = datetime.timedelta(1)
    if rest and all(
        day_of(match["from"]) == end + one and day_of(match["to"]) == start - one
        for match in rest
    ):
        others = {_weekday_of(match["day"]) for match in rest}
        if len(others) == 1:
            other = others.pop()
            days |= _weekly(other, first, start - one)
            days |= _weekly(other, max(first, end + one), document.last)
    return days


def _read_mixed(
    text: str,
    document: Document,
    settlement: set[str],
    series: dict[str, set[datetime.date]] | None = None,
) -> None:
    """Expand the weekly mixed round, as altered by the PDF's notices.

    ``series`` replaces the days under the table with a street's.
    """
    flat = re.sub(r"\s+", " ", text)
    year = document.year
    if series is None:
        series = _mixed_series(text, document, settlement)
    if not series:
        return
    announced = _NEW_DAY.search(flat)
    change = _day_change(flat, year)
    match = _MIXED_DAY.search(text)
    note = re.sub(r"\s+", " ", match[1]) if match else ""
    note = _MIXED_DAY_END.split(note, maxsplit=1)[0]
    listed = _listed_moves(flat, year)
    # "01.01. helyett 01.03.": moves written beside the weekday.
    helyett = _mixed_moves(note, year)
    for group, dates in series.items():
        weekdays = {date.weekday() for date in dates}
        if announced and weekdays != {_weekday_of(announced[1])}:
            continue  # the cover notice and the calendar page disagree
        if change:
            since, old, new = change
            before = {d for d in dates if d < since}
            if (
                old is not None
                and new is not None
                and len(series) == 1
                and weekdays <= {old, new}
            ):
                dates = _weekly(old, document.first, since - datetime.timedelta(1))
                dates |= _weekly(new, since, document.last)
            elif new is None or weekdays <= {new}:
                dates = dates - before
            else:
                continue
        dates = _apply_transition(dates, flat, document.first, year)
        moved = dict(listed)
        for printed, target in helyett:
            moved.setdefault(printed, [(target, set())])
        kept = {d for d in dates if document.first <= d <= document.last}
        _apply_moves(kept, moved, group)
        name = _as_row_district(group, document.rows, settlement)
        # (The table may print the same days in rows of its own.)
        had = set(document.rows)
        document.rows.extend(
            row for when in sorted(kept) if (row := (when, MIXED, name)) not in had
        )


# ---- Mixed days by season --------------------------------------------------

_SeasonTable = dict[str, "list[tuple[datetime.date, datetime.date, int]] | None"]
# "Üdülőidőszak: 2026. április 1 – szeptember 29."
_HOLIDAY_SEASON = re.compile(
    rf"Üdülőidőszak:\s*(?P<year>20\d\d)\.\s*(?P<first>{_MONTH_NAMES})\s+(?P<from>\d{{1,2}})"
    rf"\s*[-–]\s*(?P<last>{_MONTH_NAMES})\s+(?P<to>\d{{1,2}})(?!\d)",
    re.IGNORECASE,
)
# "Falu: CSÜTÖRTÖK", "Hegy üdülőidőszakban: HÉTFŐ".
_HOLIDAY_CLAUSE = re.compile(
    r"\s*(?P<zone>[^:]+?)(?:\s+(?P<when>üdülőidőszakban|üdülőidőszakon\s+kívül))?"
    rf"\s*:\s*(?P<day>{_DAY_NAME})\s*(?:,|$)",
    re.IGNORECASE,
)
# "január 1 - április 30"
_SEASON_RANGE = re.compile(
    rf"({_MONTH_NAMES})\s+(\d{{1,2}})\s*[-–]\s*({_MONTH_NAMES})\s+(\d{{1,2}})",
    re.IGNORECASE,
)


def _date_of(year: int, month: str, day: str) -> datetime.date:
    return datetime.date(year, recurrence.month(month, "hu") or 0, int(day))


def _holiday_zones(text: str, year: int) -> _SeasonTable:
    """Balkom's zones with a holiday season whose dates the PDF prints.

    "Falu: CSÜTÖRTÖK, Hegy üdülőidőszakban: HÉTFŐ, Hegy üdülőidőszakon kívül:
    CSÜTÖRTÖK": every clause must name a zone and one weekday, and a zone
    either one day all year or one day in the season and one outside it.
    """
    match = _MIXED_DAY.search(text)
    season = _HOLIDAY_SEASON.search(text)
    if not match or not season or int(season["year"]) != year:
        return {}
    note = _MIXED_DAY_END.split(match[1], maxsplit=1)[0]
    note = re.sub(r"\s+", " ", note).strip()
    if "üdülőidőszak" not in note:
        return {}
    said: dict[str, dict[str, int]] = {}
    position = 0
    while position < len(note):
        clause = _HOLIDAY_CLAUSE.match(note, position)
        if not clause or re.search(_WEEKDAY, clause["zone"], re.IGNORECASE):
            return {}
        when = (clause["when"] or "").split(" ")[0].lower()
        days = said.setdefault(clause["zone"], {})
        if when in days:
            return {}
        days[when] = _weekday_of(clause["day"])
        position = clause.end()
    try:
        first = _date_of(year, season["first"], season["from"])
        last = _date_of(year, season["last"], season["to"])
    except ValueError:
        return {}
    start, end = datetime.date(year, 1, 1), datetime.date(year, 12, 31)
    day = datetime.timedelta(days=1)
    table: _SeasonTable = {}
    for zone, days in said.items():
        if set(days) == {""}:
            table[zone] = [(start, end, days[""])]
        elif set(days) == {"üdülőidőszakban", "üdülőidőszakon"}:
            inside, outside = days["üdülőidőszakban"], days["üdülőidőszakon"]
            table[zone] = [
                (start, first - day, outside),
                (first, last, inside),
                (last + day, end, outside),
            ]
        else:
            return {}
    return table


_DAY_JOINED = rf"{_DAY_NAME}(?:\s*(?:,|és)\s*{_DAY_NAME})*"
# "Május 1-Szeptember 30: HÉTFŐ, SZERDA, SZOMBAT" (Zala-Ispa).
_NOTE_RANGE = re.compile(rf"(?:{_SEASON_RANGE.pattern})\s*:\s*({_DAY_JOINED})", re.I)
# "2026. 05. 01. – 2026. 10. 31. HÉTFŐ és PÉNTEK" and "Fenti szezonon kívül:
# HÉTFŐ" (Zalakaros).
_NOTE_SEASON = re.compile(
    rf"(20\d\d)\.\s*(\d\d)\.\s*(\d\d)\.\s*[-–]\s*(20\d\d)\.\s*(\d\d)\.\s*(\d\d)\."
    rf"\s*({_DAY_JOINED})",
    re.I,
)
_NOTE_OFF_SEASON = re.compile(rf"Fenti szezonon kívül\s*:\s*({_DAY_JOINED})?", re.I)


def _note_ranges(layout: PdfWordLayout, year: int) -> _SeasonTable:
    """The whole settlement's mixed days by date range, listed under the label.

    Every listed day of a range is a collection day: nothing splits the range
    by zone or street. Any other weekday under the label (a holiday area's row)
    or a list of streets leaves the calendar unread.
    """
    label = [w for w in layout.lines if "gyűjtési nap:" in w.text]
    if len(label) != 1 or not label[0].text.strip().startswith("Vegyes"):
        return {}
    under = sorted(
        (w for w in layout.lines if w.page == label[0].page and w.y <= label[0].y + 2),
        key=lambda w: (-round(w.y), w.x),
    )
    one_day = datetime.timedelta(days=1)
    start, end = datetime.date(year, 1, 1), datetime.date(year, 12, 31)
    spans: list[tuple[datetime.date, datetime.date, str]] = []
    season: list[tuple[datetime.date, datetime.date, str]] = []
    off: list[str] = []
    waiting = False
    try:
        for word in under:
            text = re.sub(r"\s+", " ", word.text).strip()
            text = re.sub(r"^Vegyes[^:]*nap:\s*", "", text)
            if not re.search(_DAY_NAME, text, re.I):
                waiting = waiting or bool(_NOTE_OFF_SEASON.fullmatch(text))
                continue
            if ranged := _NOTE_RANGE.fullmatch(text):
                spans.append(
                    (
                        _date_of(year, ranged[1], ranged[2]),
                        _date_of(year, ranged[3], ranged[4]),
                        ranged[5],
                    )
                )
            elif dated := _NOTE_SEASON.fullmatch(text):
                if int(dated[1]) != year or int(dated[4]) != year:
                    return {}
                season.append(
                    (
                        datetime.date(year, int(dated[2]), int(dated[3])),
                        datetime.date(year, int(dated[5]), int(dated[6])),
                        dated[7],
                    )
                )
            elif (outside := _NOTE_OFF_SEASON.fullmatch(text)) and outside[1]:
                off.append(outside[1])
            elif waiting and re.fullmatch(_DAY_JOINED, text, re.I):
                off.append(text)
                waiting = False
            else:
                return {}
    except ValueError:
        return {}
    if season or off:
        if spans or len(season) != 1 or len(off) != 1:
            return {}
        first, last, days = season[0]
        spans = [
            (start, first - one_day, off[0]),
            (first, last, days),
            (last + one_day, end, off[0]),
        ]
    expected = start
    for first, last, _days in sorted(spans):
        if first != expected or last < first:
            return {}
        expected = last + one_day
    if expected != end + one_day:
        return {}
    return {
        "": [
            (first, last, weekday)
            for first, last, days in sorted(spans)
            for weekday in sorted(_weekdays_in(days))
        ]
    }


def _range_table(layout: PdfWordLayout, year: int) -> _SeasonTable:
    """Pelso-Kom's mixed days: per named zone, cells of date ranges and days.

    Under the zone's name, cells alternate across the page: the date ranges,
    then the days collected in them. A zone is read only if its ranges cover
    the year exactly once; every weekday of a cell is a collection day (the
    zone's row is split no further, and the caller drops the table of a PDF
    with a street list).
    Anything unexpected in the block leaves the whole table unread.
    """
    label = [w for w in layout.lines if "gyűjtési nap:" in w.text]
    if len(label) != 1 or not label[0].text.startswith("Vegyes"):
        return {}
    page = label[0].page
    here = [w for w in layout.lines if w.page == page and w.text.strip()]
    end = max(
        (w.y for w in here if w.text.startswith("Kérjük") and w.y < label[0].y),
        default=None,
    )
    if end is None:
        return {}
    block = [
        w
        for w in here
        if end + 3 < w.y < label[0].y - 3
        and not w.text.startswith("Üdülőidőszak")
        # (The template's unused columns hold an unseen "0".)
        and w.text.strip() != "0"
    ]
    words = rf"(?:{_WEEKDAY}|nappal|éjszaka)"
    cell_line = re.compile(rf"{words}(?:[\s,]+{words})*\s*,?", re.IGNORECASE)
    zones: list[PdfTextFragment] = []
    cells: list[PdfTextFragment] = []
    for word in block:
        text = word.text.strip()
        if _SEASON_RANGE.fullmatch(text) or cell_line.fullmatch(text):
            cells.append(word)
        elif re.fullmatch(r"[A-ZÁÉÍÓÖŐÚÜŰ][\w ,.-]{2,40}", text) and not re.search(
            r"\d", text
        ):
            zones.append(word)
        else:
            return {}
    zones.sort(key=lambda w: -w.y)
    # A calendar of one zone names none: the cells are the settlement's ("").
    if not zones and cells:
        zones = [label[0]._replace(text="")]
    if not zones or any(c.y > zones[0].y for c in cells):
        return {}
    table: _SeasonTable = {}
    for index, zone in enumerate(zones):
        floor = zones[index + 1].y if index + 1 < len(zones) else end
        own = sorted((c for c in cells if floor < c.y < zone.y), key=lambda c: c.x)
        columns: list[list[PdfTextFragment]] = []
        for word in own:
            if columns and word.x - columns[-1][-1].x <= 60:
                columns[-1].append(word)
            else:
                columns.append([word])
        if not columns or len(columns) % 2 or zone.text.strip() in table:
            return {}
        rules: list[tuple[datetime.date, datetime.date, int]] = []
        spans: list[tuple[datetime.date, datetime.date]] = []
        for ranges, days in zip(columns[::2], columns[1::2], strict=True):
            found = [_SEASON_RANGE.fullmatch(w.text.strip()) for w in ranges]
            said = " ".join(w.text for w in sorted(days, key=lambda w: -w.y))
            weekdays = {
                _weekday_of(day) for day in re.findall(_WEEKDAY, said, re.IGNORECASE)
            }
            if not all(found) or not weekdays:
                return {}
            for match in found:
                assert match
                try:
                    span = (
                        _date_of(year, match[1], match[2]),
                        _date_of(year, match[3], match[4]),
                    )
                except ValueError:
                    return {}
                spans.append(span)
                # Several days in a range: all of them, unless the PDF lists
                # streets that may split them.
                rules += [(*span, weekday) for weekday in sorted(weekdays)]
        # The ranges tile the year: no gap, no overlap.
        expected = datetime.date(year, 1, 1)
        for first, last in sorted(spans):
            if first != expected or last < first:
                return {}
            expected = last + datetime.timedelta(days=1)
        if expected != datetime.date(year + 1, 1, 1):
            return {}
        table[zone.text.strip()] = sorted(rules)
    return table


# ---- Streets of the mixed round -------------------------------------------

# A weekday as a list label or cell prints it: "HÉTFŐ", "Keddi", "pénteken".
# "A VEGYES HULLADÉK GYŰJTÉSÉNEK UTCASZINTŰ BEOSZTÁSA:", "KOMMUNÁLIS HULLADÉK
# GYŰJTÉSI UTCAJEGYZÉK:", "Kommunális szállítás – Kunszentmárton".
_LIST_HEADING = re.compile(
    r"^\s*(?:A\s+)?(?:(?:vegyes|kommunális)\b.{0,40}?"
    r"(?:utcajegyzék|utcaszintű\s+beosztás|gyűjtőjáratok\s*:)"
    r"|kommunális\s+szállítás\s*[-–])",
    re.IGNORECASE,
)
# Heves: "A KOMMUNÁLIS hulladék, KEDDI gyűjtési listája jelöléssel ...".
_DAY_HEADING = re.compile(
    rf"^\s*A\s+kommunális\s+hulladék,?\s+({_DAY_NAME})i\s+gyűjtési\s+listája",
    re.IGNORECASE,
)
# "HÉTFŐ:", "Keddi gyűjtőjárat utcajegyzéke:", "SZERDA: (II. gyűjtési járat)".
_LIST_LABEL = re.compile(
    rf"^\s*(?P<day>{_DAY_NAME})(?:i\s+gyűjtőjárat\s+utcajegyzéke)?\s*:"
    r"\s*(?:\([IVX]+\.\s*gyűjtési\s+járat\))?",
    re.IGNORECASE,
)
# Containers emptied on several days: not a household's round.
_LIST_CONTAINERS = re.compile(
    r"^\s*(?P<days>[^:]*?)\s+konténerek\s+ürítése\s*:", re.IGNORECASE
)
# What follows a list.
_LIST_END = re.compile(
    r"Szolgáltató|E-mail|Telefon|Kérjük|Lomtalan|Hulladékudvar|hulladéknaptár|Vegyes\s+hulladékgyűjtési"
    r"|Tisztelt|Figyelem|Alamand dűlő\s*:|Havonta|www\.|Áthelyez|Ügyfélszolg"
    r"|^\s*(?:A\s+)?(?:szelektív(?:\s+és\s+zöld)?|zöld)\s*hulladék|^\s*(?:A\s+)?zöld\b.{0,30}hulladék"
    r"|^\s*A\s+(?:szelektív|zöld)",
    re.IGNORECASE,
)
# The words a street name ends in ("u." is written out before matching).
_STREET_TYPES = frozenset(
    "utca ut utja ter tere koz sor setany korut sugarut dulo fasor lepcso rakpart".split()
)
_STREET_SHORT = {
    "u": "utca",
    "krt": "korut",
    "sgt": "sugarut",
    "ltp": "lakotelep",
    "stny": "setany",
}
# Two streets printed without the comma between them: "Pacsirta u. Radnó u.".
_STREET_JOINED = re.compile(
    r"^(.+?\b(?:u\.|utca))\s+([A-ZÁÉÍÓÖŐÚÜŰ][^()]*?(?:\bu\.?|\butca|\bút|\btér|\bköz))$"
)
# A table cell's days: "hétfő, csütörtök", "kedd - péntek".
_CELL_DAY_LIST = re.compile(rf"{_DAY_NAME}(?:\s*[,–-]\s*{_DAY_NAME})*", re.IGNORECASE)


class _Entry(NamedTuple):
    """One listed street: its days, and whether only part of it is meant."""

    name: str
    days: frozenset[int]
    partial: bool
    # The very collection days, where the list prints them.
    dates: frozenset[datetime.date] | None = None
    # ``(old, new)`` moves printed with this street's own day; ``None`` where
    # the layout does not tie a move notice to a street.
    moves: tuple[tuple[datetime.date, datetime.date | None], ...] | None = None
    # Set where the listing is a part of the street ONLY by house numbers, all
    # of them read; ``plain`` is then the name without the numbers.
    houses: tuple[_Houses, ...] | None = None
    plain: str | None = None


class _Houses(NamedTuple):
    """A run of house numbers: ``parity`` 0 even, 1 odd, ``None`` every one."""

    low: int
    high: int
    parity: int | None
    # The parity is only read off the ends ("38-68"), no side is named.
    implied: bool = False


_NO_END = 10**6
_HOUSE = r"\d{1,4}(?:\s*/\s*[a-zA-Z](?![\w]))?\.?"
_SIDE = r"(?:páros|páratlan)(?:\s+oldal[a]?)?"
_HOUSE_ITEM = re.compile(
    rf"(?:(?P<before>{_SIDE})\s*)?"
    rf"(?:(?P<low>{_HOUSE})"
    rf"(?:\s*(?:-\s?t[őóo]l)?\s*(?:(?P<open>végig)|(?:[-–]\s*)?(?P<high>{_HOUSE})"
    r"(?:\s*-?\s*ig)?))?"
    # "26-tól végig", "1-25-ig", "98-tól".
    r")?"
    rf"(?:\s*(?P<after>{_SIDE}))?"
    r"(?:\s*(?:házszám(?:ok)?(?:\s+között)?|sz(?:ám(?:ig)?)?)\b\.?)?",
    re.IGNORECASE,
)


def _leading(number: str) -> int:
    """The integer part of "12", "12." or "12/A"."""
    return int(re.sub(r"\D.*", "", number.strip()))


def _house_runs(spec: str) -> tuple[_Houses, ...] | None:
    """The house numbers a text names, ``None`` unless every word is read."""
    spec = re.sub(r"[()]", " ", spec)
    runs: list[_Houses] = []
    for item in re.split(r"\s*(?:[,;]|\bés\b)\s*", spec.strip(" ,;")):
        item = re.sub(r"\s+", " ", item).strip()
        match = _HOUSE_ITEM.fullmatch(item)
        if not item or not match:
            return None
        sides = [side for side in (match["before"], match["after"]) if side]
        if len(sides) > 1:
            return None
        parity = None
        if sides:
            parity = 1 if sides[0].lower().startswith("páratlan") else 0
        if not match["low"]:
            if parity is None:
                return None
            runs.append(_Houses(1, _NO_END, parity))
            continue
        low = _leading(match["low"])
        if match["high"]:
            high = _leading(match["high"])
        elif match["open"]:
            high = _NO_END
        elif re.search(r"-\s?t[őóo]l|-\s*$", item):
            return None
        else:
            high = low
        if high < low:
            return None
        implied = False
        if parity is None and high != low and (high == _NO_END or high % 2 == low % 2):
            parity, implied = low % 2, True
        runs.append(_Houses(low, high, parity, implied))
    return tuple(runs) or None


def _covers(runs: Sequence[_Houses], number: int) -> int:
    """2 where the runs name the number, 1 where they may, else 0."""
    # "1-11., 2-8.": ranges of both parities are the two sides of the street.
    by_side = {run.parity for run in runs if run.implied} == {0, 1}
    result = 0
    for run in runs:
        if not run.low <= number <= run.high:
            continue
        if run.parity is None or number % 2 == run.parity:
            return 2
        if run.implied and not by_side:
            result = 1
    return result


def _forced(entry: _Entry, partial: object = True) -> _Entry:
    """The entry as a part of its street for a reason house numbers don't tell."""
    return entry._replace(partial=True, houses=None) if partial else entry


def _numbered(text: str, name: str) -> tuple[str, tuple[_Houses, ...] | None]:
    """(name without numbers, house numbers) of a listed item, if all is read."""
    spec: list[str] = []
    for bracket in re.findall(r"\(((?:[^()]|\([^()]*\))*)\)", text):
        inside = bracket.strip()
        words = _words_of(inside)
        if inside.casefold().startswith(("volt ", "gyűjtőpont")) or (
            words and words[-1] in _STREET_TYPES and not re.search(r"\d|,", inside)
        ):
            continue  # another name of the street
        spec.append(inside)
    plain = name
    for match in re.finditer(r"\s+(?=\d|páros|páratlan)", name, re.IGNORECASE):
        words = _words_of(name[: match.start()])
        # ("Vásártér páros oldal": the type is part of the one word.)
        compound = len(words) == 1 and words[0].endswith(("ter", "koz"))
        if words and (compound or (len(words) > 1 and words[-1] in _STREET_TYPES)):
            plain = name[: match.start()]
            spec.insert(0, name[match.end() :])
            break
    words = _words_of(plain)
    if not spec or not words or not words[-1].endswith(tuple(_STREET_TYPES)):
        return name, None
    runs = _house_runs(", ".join(spec))
    return (plain, runs) if runs else (name, None)


def _words_of(name: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", name.casefold())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return [_STREET_SHORT.get(w, w) for w in re.findall(r"[a-z0-9]+", plain)]


def _street_base(words: Sequence[str]) -> tuple[str, ...]:
    """A name up to its first street-type word (all of it where it has none)."""
    for index, word in enumerate(words):
        if index and word in _STREET_TYPES:
            return tuple(words[: index + 1])
    return tuple(words)


def _split_outside_brackets(text: str, separator: str) -> list[str] | None:
    """``text`` split at ``separator`` (a regex) outside brackets."""
    pieces, depth, start = [], 0, 0
    for match in re.finditer(rf"[()]|{separator}", text):
        if match[0] == "(":
            depth += 1
        elif match[0] == ")":
            depth -= 1
        elif not depth:
            pieces.append(text[start : match.start()])
            start = match.end()
        if depth < 0:
            return None
    return None if depth else [*pieces, text[start:]]


def _join_lines(lines: Sequence[str]) -> str:
    text = ""
    for line in lines:
        line = line.strip()
        glue = "" if re.search(r"[^\W\d_]-$", text) else " "
        text = text + glue + line if text else line
    return text


def _entry(text: str, days: frozenset[int]) -> _Entry | None:
    """A listed item as an entry, ``None`` where it does not read as one."""
    text = text.strip(" .;,")
    whole = text
    partial = False

    def bracket(match: re.Match[str]) -> str:
        nonlocal partial
        inside = match[1].strip()
        words = _words_of(inside)
        # A collection point, a former or second name of the same street.
        alias = inside.casefold().startswith(("volt ", "gyűjtőpont")) or (
            bool(words)
            and words[-1] in _STREET_TYPES
            and not re.search(r"\d|,", inside)
        )
        partial = partial or not alias
        return " "

    previous = None
    while previous != text:
        previous, text = text, re.sub(r"\(([^()]*)\)", bracket, text)
    name = re.sub(r"\s+", " ", text).strip(" .;,")
    name = re.sub(r"\s+utcák$", "", name)
    plain, houses = _numbered(whole, name)
    # ("Kossuth u. páros oldal": the side is read with the numbers.)
    checked = plain if houses else name
    words = _words_of(name)
    if (
        not words
        # ("ifj. György J. út", '"A" utca'.)
        or not (
            name[0].isupper()
            or name[0].isdigit()
            or name[0] in '"„'
            or name.startswith(("ifj.", "id.", "névtelen", "ipartelepi"))
        )
        or not re.search(r"[^\W\d_]", name)
        or len(name) > 90
        or len(words) > 12
        or re.search(r"[!?()]|\bpáros\b|\bpáratlan\b", checked, re.IGNORECASE)
    ):
        return None
    # Words after the street-type word ("u. Petőfi úttól keletre", "út 1-8"),
    # and house numbers, mean a part of the street.
    types = [i for i, w in enumerate(words) if i and w in _STREET_TYPES]
    if types:
        partial = partial or types[-1] != len(words) - 1
    else:
        partial = partial or any(w.isdigit() for w in words)
    # ("u." closes with a full stop, which the strip above took.)
    if words[-1] == "utca" and name.endswith((" u", ".u")):
        name += "."
    if ":" in name:
        return _Entry(name, days, True)
    return _Entry(
        name,
        days,
        partial or houses is not None,
        houses=houses,
        plain=plain if houses else None,
    )


def _entries(
    lines: Sequence[str], days: frozenset[int], separator: str, partial: bool = False
) -> list[_Entry] | None:
    """The entries of one block of a list, ``None`` if any does not read."""
    # "Kölcsey F. u. 1. - 28": a dash between numbers is a range's, not the
    # one that ends a street.
    # ("2 .- 64.": the number's full stop may stand apart.)
    text = re.sub(r"(?<=\d) \.(?=\s*-)", ".", _join_lines(lines))
    text = re.sub(r"(\d)\s*\.\s*-\s*(?=\d)", r"\1.-", text)
    text = re.sub(r"(\d\.?)\s*-\s+(?=\d)|(\d\.?)\s+-\s*(?=\d)", r"\1\2-", text)
    text = re.sub(r"\bBajcsy\s+-\s+(?=Zs)", "Bajcsy-", text)
    items = _split_outside_brackets(text.rstrip(" .;,"), separator)
    if items is None:
        return None
    found: list[_Entry] = []
    for item in items:
        item = item.strip(" .;,")
        if not item:
            continue
        # "Istvánháza: Zöldmező u.": streets of an outlying area, to the end.
        if ":" in re.sub(r"\([^()]*\)", "", item):
            partial = True
            item = item.split(":", 1)[1]
        joined = _STREET_JOINED.match(item)
        for part in joined.groups() if joined else [item]:
            # "A, B és C út rövid része": the bare names before are parts too.
            # ("… u. 1.-73. és 2.-74." names numbers, not a second street.)
            together = re.split(r"\s+és\s+(?!\d)", re.sub(r"\([^()]*\)", "", part))
            if len(together) > 1 or "része" in part:
                for index in range(len(found) - 1, -1, -1):
                    words = _words_of(found[index].name)
                    if _STREET_TYPES & set(words):
                        break
                    found[index] = _forced(found[index])
            # "Tünde u. és köz": the second name shares the first's words.
            for index in range(1, len(together)):
                if (
                    _words_of(together[index])[:1]
                    and set(_words_of(together[index])) <= _STREET_TYPES
                ):
                    head = together[index - 1].rsplit(" ", 1)[0]
                    together[index] = f"{head} {together[index]}"
            for piece in together if len(together) > 1 else [part]:
                entry = _entry(piece, days)
                if entry is None:
                    return None
                found.append(_forced(entry, partial or len(together) > 1))
    return found


def _listed_streets(lines: Sequence[PdfTextFragment]) -> list[_Entry] | None:
    """Lists headed for the mixed round, one block of streets per weekday."""
    blocks: list[tuple[frozenset[int], bool, list[str]]] = []
    state: str | None = None  # "list" under a heading, "day" under Heves's
    page = -1
    for line in lines:
        text = line.text.strip()
        if line.page != page:
            page, state = line.page, None
        by_day = _DAY_HEADING.match(text)
        if by_day:
            state = "day"
            blocks.append((frozenset({_weekday_of(by_day[1])}), False, []))
            continue
        if _LIST_HEADING.match(text):
            state = "list"
            blocks.append((frozenset(), False, []))
            continue
        # (The page's title can stand between a heading and its first day.)
        if state is None or re.search(r"hulladéknaptár\s*[-–]", text):
            continue
        containers = _LIST_CONTAINERS.match(text)
        label = _LIST_LABEL.match(text)
        if state == "list" and containers:
            days = frozenset(
                _weekday_of(d)
                for d in re.findall(_DAY_NAME, containers["days"], re.IGNORECASE)
            )
            blocks.append((days, True, [text[containers.end() :]]))
        elif state == "list" and label:
            blocks.append(
                (frozenset({_weekday_of(label["day"])}), False, [text[label.end() :]])
            )
        elif _LIST_END.search(text):
            state = None
        elif not blocks[-1][2] and not blocks[-1][0]:
            return None  # text between the heading and the first day
        elif re.match(r"(?:páros|páratlan)\b", text, re.IGNORECASE):
            return None
        else:
            blocks[-1][2].append(text)
    found: list[_Entry] = []
    for days, partial, block in blocks:
        if not days:
            if block:
                return None
            continue
        entries = _entries(block, days, ",", partial)
        if not entries:
            return None
        found.extend(entries)
    return found or None


def _own_moves(
    rest: str, year: int
) -> tuple[tuple[tuple[datetime.date, datetime.date | None], ...], bool]:
    """The moves a day cell prints, and whether it says anything else."""
    moves = tuple((m.old, m.new) for m in _move_notices(rest, year))
    left = re.sub(rf"{_DATE}|helyett|\bés\b", " ", rest, flags=re.IGNORECASE)
    return moves, bool(re.search(r"\w{3}", left))


# "Mátészalka: Kertes V.", "Nyírbátor VII." between the lists of a merged cell.
_DISTRICT_TITLE = re.compile(r"[^–,:()]+:[^–,]+|[^–,:()]+ [IVX]+\.")


def _cell_streets(
    layout: PdfWordLayout,
    sink: list[tuple[PdfVector, list[_Entry]]] | None = None,
) -> list[_Entry] | None:
    """A table with a cell of streets beside a "Minden hétfőn" cell (ÉAK)."""
    found: list[_Entry] = []
    printed = _PDF_YEAR.search("\n".join(line.text for line in layout.lines))
    if not printed:
        return None
    year = int(printed[1])
    for page in sorted({line.page for line in layout.lines}):
        lines = [line for line in layout.lines if line.page == page]
        heading = [w for w in lines if w.text.strip() == "Körzet / utca"]
        if not heading:
            continue
        mixed = [w for w in lines if w.text.strip() in ("Vegyes", "Vegyes hulladék")]
        if not mixed:
            return None
        column, top = mixed[0].x, heading[0].y
        cells = [
            v
            for v in layout.vectors
            if v.page == page
            and abs(v.x0 + v.x1 - 2 * column) < 80
            and v.x1 - v.x0 < 200
            and 15 < v.y1 - v.y0 < 450
            and v.y1 <= top + 8
        ]
        used: set[int] = set()
        bands: list[tuple[float, float]] = []
        for cell in sorted(cells, key=lambda v: -v.y1):
            inside = [
                w
                for w in lines
                if cell.x0 - 2 <= w.x < cell.x1 and cell.y0 < w.y < cell.y1
            ]
            said = _join_lines([w.text for w in sorted(inside, key=lambda w: -w.y)])
            # ("Minden hétfőn Minden pénteken": both, each said in words.)
            every = re.compile(
                rf"\bMinden\s+{_DAY_NAME}\w*(?:\s*(?:,|és)\s*{_DAY_NAME}\w*)*",
                re.IGNORECASE,
            )
            phrase = every.findall(said)
            # Holiday homes: single dates in place of a weekday. Their streets
            # get no days.
            dated = not phrase and len(re.findall(r"\d\d\.\d\d\.", said)) >= 5
            if not (phrase or dated) or (cell.y0, cell.y1) in bands:
                continue
            # Another weekday in the cell is a rule of its own ("nyáron"),
            # unless it is the new day of a moved collection.
            rest = every.sub(" ", said) if phrase else ""
            rest = re.sub(rf"{_DAY_NAME}\w*(?:ra|re)\b", " ", rest, flags=re.IGNORECASE)
            if re.search(_DAY_NAME, rest, re.IGNORECASE):
                return None
            days = frozenset(
                _weekday_of(d)
                for d in re.findall(_DAY_NAME, " ".join(phrase), re.IGNORECASE)
            )
            # ("Üdülő időszakban Minden kedden": not the whole year.)
            moves, qualified = _own_moves(rest, year)
            names = sorted(
                (
                    (i, w)
                    for i, w in enumerate(lines)
                    if w.x < cell.x0 - 5 and cell.y0 < w.y < cell.y1
                ),
                key=lambda item: -item[1].y,
            )
            used.update(i for i, _w in names)
            bands.append((cell.y0, cell.y1))
            # A district's title stands at the left edge above its streets
            # ("Belváros I. – (Malomkert)"); a merged day cell holds several.
            groups: list[list[str]] = [[]]
            for position, (_i, w) in enumerate(names):
                if position:
                    title = w.x < 130 and _DISTRICT_TITLE.fullmatch(w.text.strip())
                else:
                    title = (
                        len(names) > 1
                        and w.x < 130
                        and (" – " not in w.text or re.search(r"\b[IVX]+\.", w.text))
                    )
                if title:
                    groups.append([])
                else:
                    groups[-1].append(w.text)
            entries = []
            for texts in filter(None, groups):
                separator = r"\s*–\s*|\s+-\s+"
                if not any("–" in t for t in texts) and any("," in t for t in texts):
                    # "Erőmű - lakótelep, Ősi üdülő": areas, not a "–" list.
                    texts = [t.replace(" - ", " ") for t in texts]
                    separator = ","
                read = _entries(texts, days, separator)
                if not read:
                    return None
                entries.extend(read)
            if not entries:
                return None
            entries = [
                _forced(e._replace(moves=moves), qualified or dated) for e in entries
            ]
            found.extend(entries)
            if sink is not None:
                sink.append((cell, entries))
        # Every line of the street column must stand beside a day.
        if any(
            i not in used and w.x < column - 40 and 60 < w.y < top - 8
            for i, w in enumerate(lines)
        ):
            return None
    return found or None


def _row_streets(
    layout: PdfWordLayout,
    sink: list[tuple[int, float, float, _Entry]] | None = None,
) -> list[_Entry] | None:
    """A ruled table of one street per row, keyed by postal code (Pécs)."""
    found: list[_Entry] = []
    for page in sorted({line.page for line in layout.lines}):
        here = [line for line in layout.lines if line.page == page]
        rules = sorted(
            {
                round(v.y0)
                for v in layout.vectors
                if v.page == page and abs(v.y1 - v.y0) < 3 and v.x1 - v.x0 > 500
            },
            reverse=True,
        )
        codes = [
            w
            for w in here
            if w.x < 70 and re.fullmatch(r"7\d{3}(?:,\s*7\d{3})*", w.text)
        ]
        if not codes:
            continue
        if len(rules) < 2:
            return None
        # Nothing that looks like a street may stand under the last rule.
        if any(w.y < rules[-1] and re.search(r"\bUTCA\b|\bÚT\b", w.text) for w in here):
            return None
        for high, low in pairwise(rules):
            band = sorted(
                (w for w in here if low < w.y < high and w.x < 385), key=lambda w: -w.y
            )
            days = [
                w
                for w in band
                if w.x > 250 and _CELL_DAY_LIST.fullmatch(w.text.strip())
            ]
            names = [
                w
                for w in band
                if w.x < 250
                and w not in codes
                and w.text.strip() not in ("UTCA NEVE", "IRSZ.")
            ]
            if not days:
                continue
            # "7621 páratlan oldal" beside a name: only one side of it.
            sides = [
                w
                for w in names
                if re.fullmatch(
                    r"(?:7\d{3}\s+)?(?:(?:páros|páratlan)(?:\s+oldal)?|oldal)",
                    w.text.strip(),
                )
            ]
            names = [w for w in names if w not in sides]
            if len(days) != 1 or not names:
                return None
            name = _join_lines([w.text for w in names])
            # (A short street name runs into its postal codes.)
            name = re.sub(r"^7\d{3}(?:,\s*7\d{3})*\s+", "", name)
            # "KISKERTI DŰLŐ * (Gyűjtőpont: ...)" is a whole street, "BOGÁNCS
            # DŰLŐ * Szőlőhegy egy része ..." a part of one.
            name, star, note = name.partition("*")
            partial = bool(sides) or (bool(star) and not re.match(r"\s*\(?Gyűjt", note))
            # "... páros oldal": only one side.
            name, cut = re.subn(r"\s+(?:páros|páratlan)(?:\s+oldal)?\b.*$", "", name)
            partial = partial or bool(cut)
            # A note left open ("(köz része: ...") is a part of the street.
            if name.count("(") != name.count(")"):
                name, partial = name.split("(")[0], True
            entry = _entry(
                name,
                frozenset(
                    _weekday_of(d)
                    for d in re.findall(_DAY_NAME, days[0].text, re.IGNORECASE)
                ),
            )
            if entry is None:
                return None
            entry = _forced(entry, partial)
            found.append(entry)
            if sink is not None:
                sink.append((page, high, low, entry))
    return found or None


def _column_streets(lines: Sequence[PdfTextFragment]) -> list[_Entry] | None:
    """A "Utca | Vegyes hulladék | ..." table, a street per line."""
    found: list[_Entry] = []
    for page in sorted({line.page for line in lines}):
        here = [line for line in lines if line.page == page]
        for head in [w for w in here if w.text.strip() == "Utca"]:
            column = [
                w.x
                for w in here
                if w.text.strip() == "Vegyes hulladék" and abs(w.y - head.y) < 4
            ]
            if not column:
                return None
            below = [w for w in here if w.y < head.y - 6]
            days = [w for w in below if abs(w.x - column[0]) <= 35]
            days = [w for w in days if not w.text.startswith("*")]
            # (The page's footer stands below the last row.)
            names = [
                w
                for w in below
                if w.x < column[0] - 35 and days and w.y > min(d.y for d in days) - 3
            ]
            for name in names:
                beside = [w for w in days if abs(w.y - name.y) < 3]
                if len(beside) != 1:
                    return None
                said = beside[0].text.strip().casefold()
                parts = re.split(r"\s*/\s*", said)
                if not all(re.fullmatch(_DAY_NAME, part) for part in parts):
                    return None
                # "Árpád utca *": a footnote says the street is divided.
                entry = _entry(
                    name.text.strip(" *"), frozenset(_weekday_of(p) for p in parts)
                )
                if entry is None:
                    return None
                # "hétfő / csütörtök": which part of the street is not said.
                split = len(parts) > 1 or "*" in name.text
                found.append(_forced(entry, split))
            if len(days) != len(names):
                return None
    return found or None


def _list_entries(
    lines: Sequence[str], days: frozenset[int], separator: str = ","
) -> list[_Entry] | None:
    """A comma-separated street paragraph, ``None`` if any item does not read.

    Unlike :func:`_entries` it takes house numbers broken off by their own
    commas ("Bajcsy u. 25-195., 30-168."), which make the street before a
    part, as do "heti 2x", "-tól"/"-ig" and everything after a "Name:" label.
    """
    text = _join_lines(lines).rstrip(" .;,")
    # "Sólyom út. Sas út": a full stop typed for a comma.
    text = re.sub(r"\b(út|utca|tér|köz|krt)\.\s+(?=[A-ZÁÉÍÓÖŐÚÜŰ])", r"\1, ", text)
    items = _split_outside_brackets(text, separator)
    if items is None:
        return None
    found: list[_Entry] = []
    labelled = False
    for item in items:
        item = item.strip(" .;,-")
        if not item or re.fullmatch(r"\([^()]*\)", item):
            continue
        if len(item) == 1:  # ("K,S. Corvin")
            continue
        bare = re.sub(r"\s*\(?\s*\bheti\s+2x\b\s*\)?", "", item).strip(" .")
        if bare and re.fullmatch(
            r"[\d\s/.–-]*[a-z]?|[\d\s/.–-]+(?:ig|hsz)\b.*|[a-h]\.\s+társasház.*", bare
        ):
            if not found:
                return None
            # "Bajcsy u. 25-195., 30-168.": further numbers of the same street.
            last = found[-1]
            runs = _house_runs(bare)
            if runs and (last.houses or not last.partial):
                found[-1] = last._replace(
                    partial=True,
                    houses=(*(last.houses or ()), *runs),
                    plain=last.plain or last.name,
                )
            else:
                found[-1] = _forced(last)
            continue
        labelled = labelled or ":" in re.sub(r"\([^()]*\)", "", item)
        item, twice = re.subn(r"\s*\(?\s*\bheti\s+2x\b\s*\)?", "", item)
        entries = _entries([item], days, ",", labelled or bool(twice))
        if entries is None:
            return None
        if re.search(r"-t[óő]l\b|\bt[óő]l$|t[óő]l\b.*-ig|-ig\b|\bhsz\b", item):
            # ("5-től végig" is read with the numbers; "…-tól …-ig" of
            # places is not.)
            entries = [e if e.houses else _forced(e) for e in entries]
        found.extend(entries)
    return found


def _weekdays_in(text: str) -> frozenset[int]:
    return frozenset(_weekday_of(d) for d in re.findall(_DAY_NAME, text, re.IGNORECASE))


def _agrees(text: str, entries: Sequence[_Entry]) -> bool:
    """Whether the lists name the very days the line under the table names."""
    match = _MIXED_DAY.search(text)
    note = re.sub(r"\s+", " ", match[1]) if match else ""
    head = _MIXED_HEAD_END.split(note[:_MIXED_HEAD], maxsplit=1)[0]
    # "(Kedd, péntek lakótelep)": the blocks of flats have no list.
    head = re.sub(r"\([^()]*lakótelep[^()]*\)", "", head)
    printed = _weekdays_in(head)
    listed = {day for e in entries for day in e.days}
    if not printed or printed == listed:
        return True
    # "HÉTFŐ–PÉNTEK" over five lists: every day from the one to the other.
    span = re.search(rf"({_DAY_NAME})\s*[-–—]\s*({_DAY_NAME})", head, re.IGNORECASE)
    return bool(
        span
        and len(printed) == 2
        and listed == set(range(_weekday_of(span[1]), _weekday_of(span[2]) + 1))
    )


def _paragraphs(
    lines: Sequence[PdfTextFragment],
) -> list[tuple[float, float, list[str]]]:
    """Blocks of text set apart by a wider line gap: (top, bottom, lines)."""
    rows: list[tuple[float, list[PdfTextFragment]]] = []
    for word in sorted(lines, key=lambda w: -w.y):
        if rows and rows[-1][0] - word.y < 3:
            rows[-1][1].append(word)
        else:
            rows.append((word.y, [word]))
    gaps = sorted(a[0] - b[0] for a, b in pairwise(rows))
    if not gaps:
        return [(y, y, [w.text for w in row]) for y, row in rows]
    pitch = gaps[len(gaps) // 2]
    blocks: list[tuple[float, float, list[str]]] = []
    for y, row in rows:
        text = " ".join(w.text for w in sorted(row, key=lambda w: w.x))
        if blocks and blocks[-1][1] - y <= pitch * 1.4:
            blocks[-1] = (blocks[-1][0], y, [*blocks[-1][2], text])
        else:
            blocks.append((y, y, [text]))
    return blocks


def _labelled_blocks(
    labels: Sequence[tuple[float, frozenset[int]]],
    blocks: Sequence[tuple[float, float, list[str]]],
) -> list[_Entry] | None:
    """One day label standing beside each paragraph, or nothing."""
    if len(labels) != len(blocks) or not blocks:
        return None
    found: list[_Entry] = []
    for (y, days), (top, bottom, texts) in zip(
        sorted(labels, key=lambda item: -item[0]), blocks, strict=True
    ):
        entries = _list_entries(texts, days)
        if not (bottom - 10 <= y <= top + 10) or not entries:
            return None
        found.extend(entries)
    return found


def _boxed_streets(lines: Sequence[PdfTextFragment]) -> list[_Entry] | None:
    """ "Utcanév/településrész | Gyűjtési nap": a paragraph per weekday."""
    found: list[_Entry] = []
    for page in sorted({line.page for line in lines}):
        here = [line for line in lines if line.page == page]
        head = [w for w in here if w.text.strip() == "Gyűjtési nap"]
        if not head:
            continue
        floor = max(
            (w.y for w in here if w.text.startswith("Településrész felosztás")),
            default=0,
        )
        below = [w for w in here if floor + 6 < w.y < head[0].y - 6]
        labels = [
            w
            for w in below
            if w.x > head[0].x - 80
            and re.fullmatch(_DAY_NAME, w.text.strip(), re.IGNORECASE)
        ]
        texts = [w for w in below if w not in labels and w.x < head[0].x - 40]
        entries = _labelled_blocks(
            [(w.y, _weekdays_in(w.text)) for w in labels], _paragraphs(texts)
        )
        if entries is None:
            return None
        found.extend(entries)
    return found or None


def _circle_streets(lines: Sequence[PdfTextFragment]) -> list[_Entry] | None:
    """Collection circles on their own page, a weekday left of each paragraph."""
    found: list[_Entry] = []
    for page in sorted({line.page for line in lines}):
        here = [line for line in lines if line.page == page]
        if any(w.text.strip() == "Január" for w in here):
            continue
        head = [
            w
            for w in here
            if re.search(r"gyűjtőkör|hulladéknaptár|^\s*–\s*\S+$", w.text)
        ]
        if not head:
            return None
        labels: list[tuple[float, frozenset[int]]] = []
        texts: list[PdfTextFragment] = []
        top = min(w.y for w in head) - 6
        for word in (w for w in here if w.y < top and w.x < 450):
            match = re.match(rf"({_DAY_NAME})\b\s*", word.text, re.IGNORECASE)
            if match and word.x < 260:
                labels.append((word.y, _weekdays_in(match[1])))
                rest = word.text[match.end() :]
                if rest:
                    texts.append(word._replace(text=rest))
            else:
                texts.append(word)
        entries = _labelled_blocks(labels, _paragraphs(texts))
        if entries is None:
            return None
        found.extend(entries)
    return found or None


def _district_streets(lines: Sequence[PdfTextFragment]) -> list[_Entry] | None:
    """ "Körzet (utca)": each district's streets under its name (Tura)."""
    found: list[_Entry] = []
    for page in sorted({line.page for line in lines}):
        here = sorted((line for line in lines if line.page == page), key=lambda w: -w.y)
        head = [w for w in here if w.text.strip() == "Körzet (utca)"]
        column = [w for w in here if w.text.strip() == "Vegyes"]
        if not head:
            continue
        if not column:
            return None
        names = [w for w in here if re.fullmatch(r"\S+ [IVX]+\.", w.text.strip())]
        for index, name in enumerate(names):
            floor = names[index + 1].y + 6 if index + 1 < len(names) else 0
            said = " ".join(
                w.text
                for w in here
                if floor < w.y <= name.y + 6 and abs(w.x - column[0].x) < 30
            )
            days = _weekdays_in(said)
            texts: list[PdfTextFragment] = []
            for word in (w for w in here if floor < w.y < name.y - 6):
                if word.x > column[0].x - 80:
                    continue
                if (texts[-1].y if texts else name.y) - word.y > 20:
                    break
                texts.append(word)
            entries = _list_entries([w.text for w in texts], days)
            if len(days) != 1 or not entries:
                return None
            found.extend(entries)
    return found or None


def _stopped_streets(lines: Sequence[PdfTextFragment]) -> list[_Entry] | None:
    """Paragraphs under "Vegyes hulladékgyűjtési nap / DAY", each ending "."."""
    found: list[_Entry] = []
    for page in sorted({line.page for line in lines}):
        here = sorted((line for line in lines if line.page == page), key=lambda w: -w.y)
        other = [
            w.y for w in here if w.text.startswith("Szelektív hulladékgyűjtési nap")
        ]
        if not other:
            continue
        # The mixed round's days stand above the first selective label.
        floor = max(other) + 6
        labels = [
            (w.y, _weekdays_in(w.text))
            for w in here
            if w.x < 160
            and w.y > floor
            and re.fullmatch(_DAY_NAME, w.text.strip(), re.IGNORECASE)
        ]
        blocks: list[tuple[float, float, list[str]]] = []
        open_block = False
        for word in here:
            if word.x < 250 or "hulladéknaptár" in word.text:
                continue
            if not open_block and len(blocks) == len(labels):
                break
            if open_block:
                blocks[-1] = (blocks[-1][0], word.y, [*blocks[-1][2], word.text])
            else:
                blocks.append((word.y, word.y, [word.text]))
            open_block = not re.search(r"\b(?:utca|út|tér|köz)\.$", word.text.strip())
        if open_block:
            return None
        entries = _labelled_blocks(labels, blocks)
        if entries is None:
            return None
        found.extend(entries)
    return found or None


def _zone_cell_streets(layout: PdfWordLayout) -> list[_Entry] | None:
    """ "Ürítési nap | Utcalista": a zone cell beside each street cell."""
    found: list[_Entry] = []
    for page in sorted({line.page for line in layout.lines}):
        here = [line for line in layout.lines if line.page == page]
        head = [w for w in here if w.text.strip() == "Utcalista"]
        day = [w for w in here if w.text.strip() == "Ürítési nap"]
        if not head or not day:
            continue
        cells = {
            (v.x0, v.x1, v.y0, v.y1)
            for v in layout.vectors
            if v.page == page
            and day[0].x + 20 < v.x0 < head[0].x < v.x1
            and 30 < v.y1 - v.y0 < 300
            and v.y1 < head[0].y
        }
        for x0, x1, y0, y1 in sorted(cells, key=lambda c: -c[3]):
            days = _weekdays_in(
                " ".join(
                    w.text for w in here if abs(w.x - day[0].x) < 40 and y0 < w.y < y1
                )
            )
            names = sorted(
                (w for w in here if x0 < w.x < x1 and y0 < w.y < y1),
                key=lambda w: -w.y,
            )
            entries = _list_entries([w.text for w in names], days)
            if len(days) != 1 or not entries:
                return None
            found.extend(entries)
    return found or None


def _run_streets(lines: Sequence[PdfTextFragment]) -> list[_Entry] | None:
    """ "II. Gyűjtőjárat utcajegyzéke:", its day in the calendar's table."""
    ordered = sorted(lines, key=lambda w: (w.page, -w.y))
    table = " ".join(w.text for w in ordered if w.x < 140)
    weekdays = {
        number: _weekdays_in(day)
        for number, day in re.findall(
            rf"\b([IVX]+)\.\s*Gyűjtőjárat\s*-\s*({_DAY_NAME})", table, re.IGNORECASE
        )
    }
    blocks: list[tuple[str, int, list[str]]] = []
    state: int | None = None
    for line in ordered:
        match = re.fullmatch(
            r"([IVX]+)\.\s*Gyűjtőjárat utcajegyzéke:", line.text.strip()
        )
        if match:
            state = line.page
            blocks.append((match[1], line.page, []))
        elif state == line.page and not _LIST_END.search(line.text):
            blocks[-1][2].append(line.text)
        else:
            state = None
    found: list[_Entry] = []
    for number, _page, texts in blocks:
        entries = _list_entries(texts, weekdays.get(number, frozenset()))
        if len(weekdays.get(number, ())) != 1 or not entries:
            return None
        found.extend(entries)
    if {number for number, _p, _t in blocks} != set(weekdays):
        return None
    return found or None


def _street_table(lines: Sequence[PdfTextFragment]) -> list[_Entry] | None:
    """ "Közterület neve | Vegyes hulladék | ...": a street per line."""
    found: list[_Entry] = []
    for page in sorted({line.page for line in lines}):
        here = [line for line in lines if line.page == page]
        head = [w for w in here if w.text.strip() == "Közterület neve"]
        if not head:
            continue
        if not any(
            w.text.startswith("Vegyes hulladék") and abs(w.y - head[0].y) < 4
            for w in here
        ):
            return None
        below = [w for w in here if w.y < head[0].y - 6 and w.text.strip()]
        days = [
            w for w in below if re.fullmatch(_DAY_NAME, w.text.strip(), re.IGNORECASE)
        ]
        if not days:
            return None
        column = min(w.x for w in days)
        days = [w for w in days if w.x < column + 30]
        names = [
            w for w in below if w.x < column - 60 and w.y > min(d.y for d in days) - 3
        ]
        if len(names) != len(days):
            return None
        for name in names:
            beside = [w for w in days if abs(w.y - name.y) < 3]
            entry = _entry(name.text, _weekdays_in(beside[0].text if beside else ""))
            if len(beside) != 1 or entry is None:
                return None
            found.append(entry)
    return found or None


def _directory_streets(layout: PdfWordLayout) -> list[_Entry] | None:
    """ "Utcalista" pages: names in columns under a "■ Vegyes: minden DAY" head.

    A street's own "– vegyes: hétfő és csütörtök" replaces the head's days, a
    section or district for holiday homes gives no days, and a move printed
    for listed streets ("minden HÉTFŐ (2027. január 6-án szerdán)") drops both
    days.
    """
    lines = layout.lines
    text = re.sub(r"\s+", " ", "\n".join(line.text for line in lines))
    shifted: list[tuple[datetime.date, None]] = []
    for year, month, day in re.findall(
        rf"Az alábbi utcákban\s*[–-]\s*vegyes: minden {_DAY_NAME}\s*"
        rf"\((20\d\d)\.\s*({_MONTH_NAMES})\s+(\d{{1,2}})",
        text,
        re.IGNORECASE,
    ):
        number = recurrence.month(month, "hu")
        if number is None:
            return None
        new = datetime.date(int(year), number, int(day))
        listed = re.search(rf"vegyes: minden ({_DAY_NAME})\s*\(", text, re.I)
        if listed is None:
            return None
        old = new - datetime.timedelta((new.weekday() - _weekday_of(listed[1])) % 7)
        shifted += [(old, None), (new, None)]
    sections: list[dict] = []
    current: dict | None = None
    for page in sorted({line.page for line in lines}):
        here = sorted(
            (line for line in lines if line.page == page),
            key=lambda w: (-w.y, w.x),
        )
        title = [w for w in here if re.search(r"évi utcalista", w.text)]
        if not title and current is None:
            continue
        columns: dict[int, list[PdfTextFragment]] = {}
        for word in here:
            said = word.text.strip()
            head = re.match(
                r"(?:■\s*Vegyes: minden|Az alábbi utcákban – vegyes: minden)"
                r"\s+([^■;(]*)",
                said,
            )
            if head:
                current = {
                    "days": _weekdays_in(head[1]),
                    "columns": [],
                    "holiday": False,
                    "listed": said.startswith("Az alábbi"),
                }
                sections.append(current)
                columns = {}
                continue
            if current is None:
                continue
            # "Üdülőként nyilvántartott ingatlanoknál a gyűjtés az
            # üdülőidőszakban ... jár": the section is not collected all year.
            if re.search(r"[Üü]dülő(?:ként|időszak)", said):
                current["holiday"] = True
                continue
            if re.match(r"(?:ŐR|.*ÜDÜLŐÖVEZET|igénybejelentés)", said):
                continue
            if re.match(
                r"A (?:szelektív|zöld)|Vertikál Group|igénybejelentés|"
                r"\d+\. oldal|Keresse meg|.*dátumok|hulladéknaptár\)|\d{4}\. évi"
                r"|.*KÖRZET\b|TÁRSASHÁZAK \(",
                said,
            ):
                continue
            column = 0 if word.x < 200 else 1 if word.x < 385 else 2
            if column not in columns:
                columns[column] = []
                current["columns"].append(columns[column])
            columns[column].append(word)
    found: list[_Entry] = []
    for section in sections:
        for words in section["columns"]:
            items: list[tuple[float, str]] = []
            for word in words:
                said = word.text.strip()
                if items and items[-1][0] - word.y < 13:
                    before = items[-1][1]
                    if (
                        before.count("(") > before.count(")")
                        or re.search(r"(?:\bés|\bhétfő és|–)$", before)
                        or said.startswith("–")
                    ):
                        items[-1] = (word.y, _join_lines([before, said]))
                        continue
                items.append((word.y, said))
            for _y, item in items:
                days = section["days"]
                own = re.search(r"\s*–\s*vegyes:\s*(.*)$", item)
                if own:
                    days = _weekdays_in(own[1])
                    item = item[: own.start()]
                    if not days:
                        return None
                item = re.sub(r"\s*\([^()]*körzet\)", "", item)
                entry = _entry(item, days)
                if entry is None:
                    return None
                found.append(
                    _forced(
                        entry._replace(
                            moves=tuple(shifted) if section["listed"] else None
                        ),
                        section["holiday"],
                    )
                )
        if not section["days"]:
            return None
    return found or None


def _dated_rows(
    here: Sequence[PdfTextFragment], year: int, first_month: int = 1
) -> list[tuple[float, float, str, frozenset[datetime.date]]] | None:
    """A page's weekly rows: (top, bottom, label, the printed days).

    Every row must have days in each month from ``first_month`` (a change
    notice's) to December, and in no other.
    """
    names = recurrence.month_names("hu")
    heads: dict[int, float] = {}
    top = 0.0
    for word in sorted(here, key=lambda w: -w.y):
        if word.text.strip().lower() in names:
            heads.setdefault(names.index(word.text.strip().lower()) + 1, word.x)
            top = top or word.y
    # "Augusztus Szeptember" as one fragment: the columns are evenly spaced.
    if len(heads) >= 10 and 1 in heads and 12 in heads:
        pitch = (heads[12] - heads[1]) / 11
        for month in range(2, 12):
            heads.setdefault(month, heads[1] + (month - 1) * pitch)
    if len(heads) != 12:
        return None
    cells = [
        (month, w)
        for w in here
        if w.y < top
        and re.fullmatch(r"\d{1,2}(?:\s*[,.]\s*\d{1,2})*\s*,?", w.text.strip())
        for month, x in heads.items()
        if abs(w.x - x) <= 22
    ]
    cells.sort(key=lambda item: (-item[1].y, item[0]))
    bands: list[list[tuple[int, PdfTextFragment]]] = []
    for cell in cells:
        if bands and bands[-1][-1][1].y - cell[1].y <= 14:
            bands[-1].append(cell)
        else:
            bands.append([cell])
    rows = []
    for band in bands:
        days: dict[int, list[int]] = {}
        for month, word in band:
            days.setdefault(month, []).extend(
                int(d) for d in re.findall(r"\d+", word.text)
            )
        # (Fortnightly rows are other waste.)
        if max(map(len, days.values())) < 4:
            continue
        if set(days) != set(range(first_month, 13)) or not all(
            len(v) >= 3 and _ascending(v) for v in days.values()
        ):
            return None
        try:
            dates = frozenset(
                datetime.date(year, month, d) for month, v in days.items() for d in v
            )
        except ValueError:
            return None
        top, bottom = band[0][1].y, band[-1][1].y
        label = " ".join(
            w.text
            for w in sorted(here, key=lambda w: -w.y)
            if w.x < heads[1] - 30 and bottom - 9 <= w.y <= top + 9
        )
        rows.append((top, bottom, label, dates))
    return rows


def _zone_key(text: str) -> tuple[str, frozenset[int]]:
    zone = re.sub(rf"{_DAY_NAME}\w*|szállítási nap|körzet\w*", " ", text, flags=re.I)
    return _letters(zone), _weekdays_in(text)


def _dated_streets(layout: PdfWordLayout) -> list[_Entry] | None:
    """Weekly rows of printed days with their streets below them (Dél-Kom).

    The streets stand under each row, or (Komló) in lists of their own headed
    by the row's zone and days.
    """
    text = "\n".join(line.text for line in layout.lines)
    # A change notice is headed by the day it takes effect.
    since = _since(text)
    printed = _PDF_YEAR.search(text)
    if not printed and not since:
        return None
    year = since.year if since else int(printed[1]) if printed else 0
    first_month = since.month if since else 1
    heading = re.compile(rf"(.+?),\s*({_DAY_NAME}\w*-\s*{_DAY_NAME}\w*) szállítási nap")
    months = "|".join(recurrence.month_names("hu"))
    found: list[_Entry] = []
    for page in sorted({line.page for line in layout.lines}):
        here = [line for line in layout.lines if line.page == page]
        title = [
            w
            for w in here
            if re.match(r"KOMMUNÁLIS\b.*HULLADÉK(?: GYŰJTÉS)?$", w.text.strip())
        ]
        if not title:
            continue
        here = [w for w in here if w.y < title[0].y - 4]
        others = [w.y for w in here if re.match(r"(?:SZELEKTÍV|ZÖLD)", w.text.strip())]
        here = [w for w in here if w.y > max(others, default=0)]
        rows = _dated_rows(here, year, first_month)
        if not rows:
            return None
        for _top, _bottom, label, dates in rows:
            said = _weekdays_in(label)
            strays = [d for d in dates if d.weekday() not in said]
            if not said or len(strays) > 6:
                return None
        heads = [w for w in here if heading.match(w.text.strip())]
        if heads:
            keyed = {
                _zone_key(label): (_weekdays_in(label), dates)
                for _t, _b, label, dates in rows
            }
            if len(keyed) != len(rows) or len(heads) != len(rows):
                return None
            heads.sort(key=lambda w: -w.y)
            for index, head in enumerate(heads):
                floor = heads[index + 1].y if index + 1 < len(heads) else 0
                match = heading.match(head.text.strip())
                row = keyed.get(_zone_key(f"{match[1]} {match[2]}")) if match else None
                if row is None:
                    return None
                texts = [
                    w.text
                    for w in sorted(here, key=lambda w: -w.y)
                    if floor + 3 < w.y < head.y - 3
                ]
                # "(pénteki napokon csak 04.01-09.30-ig ...):" restricts the
                # zone; it may run on to further lines.
                restricted = "(" in head.text
                if not head.text.rstrip().endswith(":"):
                    end = next((i for i, t in enumerate(texts) if "):" in t), None)
                    if end is None:
                        return None
                    texts = texts[end + 1 :]
                entries = _list_entries(texts, row[0])
                if not entries:
                    return None
                found.extend(
                    _forced(e._replace(dates=row[1]), restricted) for e in entries
                )
            continue
        for index, (_top, bottom, _label, dates) in enumerate(rows):
            floor = rows[index + 1][0] + 9 if index + 1 < len(rows) else 0
            texts = []
            last = bottom
            for word in sorted(here, key=lambda w: (-w.y, w.x)):
                if not floor < word.y < bottom - 14:
                    continue
                if last - word.y > (60 if not texts else 16):
                    break
                said = word.text.strip()
                if re.match(rf"lomhulladék|(?:{months})\s+\d", said, re.IGNORECASE) or (
                    word.x < 90 and re.fullmatch(r"[^\s,.]+", said)
                ):
                    continue
                texts.append(word.text)
                last = word.y
            entries = _list_entries(texts, _weekdays_in(rows[index][2]))
            if not entries:
                return None
            found.extend(e._replace(dates=dates) for e in entries)
    return found or None


def _sided_rows(layout: PdfWordLayout) -> list[tuple[str, int, str]] | None:
    """Vasvár's back page: [(street, family houses' weekday, side)].

    Two tables side by side, "Közterület | Családi ház | Társasház |
    megjegyzés | Szelektív", one street a line. All lines read or ``None``.
    """
    heads = {
        word: sorted(
            (w for w in layout.words if w.text.strip() == word), key=lambda w: w.x
        )
        for word in ("Közterület", "Családi", "Társasház", "Szelektív")
    }
    back = {w.page for w in heads["Közterület"]}
    if len(back) != 1:
        return None
    page = back.pop()
    heads = {
        word: [w for w in found if w.page == page] for word, found in heads.items()
    }
    if any(len(found) != 2 for found in heads.values()):
        return None
    top = min(w.y for w in heads["Családi"]) - 5
    found: list[tuple[str, int, str]] = []
    left = 0.0
    for family, flats, side in zip(
        heads["Családi"], heads["Társasház"], heads["Szelektív"], strict=True
    ):
        right = side.x + 30
        here = [
            w
            for w in layout.words
            if w.page == page and w.y < top and left <= w.x < right and w.text.strip()
        ]
        left = right
        anchors = [w for w in here if abs(w.x - family.x) < 15]
        rows: dict[int, list[PdfTextFragment]] = {}
        for word in here:
            near = [i for i, a in enumerate(anchors) if abs(a.y - word.y) < 4]
            if len(near) != 1:
                return None
            rows.setdefault(near[0], []).append(word)
        for index in range(len(anchors)):
            row = sorted(rows[index], key=lambda w: w.x)
            name = " ".join(w.text.strip() for w in row if w.x < family.x - 15)
            days = [w.text.strip() for w in row if abs(w.x - family.x) < 15]
            block = [w.text.strip() for w in row if flats.x - 15 < w.x < flats.x + 30]
            sides = [w.text.strip() for w in row if w.x > side.x - 20]
            weekday = recurrence.weekday(days[0], "hu") if len(days) == 1 else None
            if (
                not name
                or weekday is None
                or block not in ([], ["kedd-péntek"])
                or sides not in (["KELET"], ["NYUGAT"])
            ):
                return None
            # ("Március15. tér".)
            name = re.sub(r"(?<=[a-záéíóöőúüű])(?=\d)", " ", name)
            found.append((name, weekday, sides[0]))
    return found or None


def _sided_entries(
    rows: Sequence[tuple[str, int, str]], value: Callable[[int, str], int]
) -> list[_Entry] | None:
    """The sided table as entries whose "days" are ``value(weekday, side)``.

    A numbered part of a street that says the same as the whole street's line,
    and the two sides of a street that say the same, are the whole street.
    """
    entries = [_entry(name, frozenset({value(day, side)})) for name, day, side in rows]
    if None in entries:
        return None
    read = [entry for entry in entries if entry is not None]
    whole = {(e.name, e.days) for e in read if not e.partial}
    read = [e for e in read if not (e.houses and (e.plain, e.days) in whole)]
    sides: dict[tuple[str | None, frozenset[int]], set[int | None]] = {}
    for entry in read:
        if entry.houses and len(entry.houses) == 1:
            run = entry.houses[0]
            if (run.low, run.high) == (1, _NO_END):
                sides.setdefault((entry.plain, entry.days), set()).add(run.parity)
    both = {key for key, found in sides.items() if found >= {0, 1}}
    result = [e for e in read if not (e.houses and (e.plain, e.days) in both)]
    result += [_Entry(str(name), days, False) for name, days in both]
    return result


# "HÉTFŐ: Adácsi, Alkony, … Zólyomi utca" on Gyöngyös's page of days.
_DAY_PAGE = "kommunális szállítási napok"
_DAY_PARAGRAPH = re.compile(rf"^\s*(?P<day>{_DAY_NAME})\s*:\s*(?P<rest>.*)$", re.I)


def _paragraph_key(name: str) -> str:
    """The word a street of Gyöngyös's lists is told by ("Páter Kis Sz.")."""
    words = [w for w in _words_of(name) if w != "dr"] or [name]
    return " ".join(words[: 2 if words[0] in ("sz", "szt", "st") else 1])


def _one_letter_off(one: str, other: str) -> bool:
    """Whether two longer words differ by one changed letter ("bajzsy")."""
    return (
        len(one) == len(other) >= 6
        and sum(a != b for a, b in zip(one, other, strict=True)) == 1
    )


def _day_paragraphs(layout: PdfWordLayout) -> list[_Entry] | None:
    """Gyöngyös: a paragraph of street names per weekday, ``None`` unless all read.

    The names carry no street type and are spelt unevenly ("Páter Kis Sz.",
    "Páter KSZ.", "Széchenyi", "Széchelyi"), so a name keeps a day only where
    every listing that starts like it says the same one. Outlying parts
    ("Déli kh.") and streets of the blocks-of-flats lists get none: it is not
    told whose round the paragraphs give there.
    """
    pages = {line.page for line in layout.lines if _DAY_PAGE in line.text}
    if len(pages) != 1:
        return None
    page = pages.pop()
    blocks: list[tuple[int, list[str]]] = []
    state: list[str] | None = None
    for line in sorted((x for x in layout.lines if x.page == page), key=lambda x: -x.y):
        match = _DAY_PARAGRAPH.match(line.text)
        if match:
            if state is not None:
                return None
            state = []
            blocks.append((_weekday_of(match["day"]), state))
        if state is None:
            continue
        state.append(match["rest"] if match else line.text)
        # ("… Zólyomi utca" closes a paragraph.)
        if re.search(r"(?<!,)\s*\butca\s*$", line.text):
            state = None
    if state is not None or sorted(day for day, _ in blocks) != [0, 1, 2, 3, 4]:
        return None
    found: list[_Entry] = []
    for day, texts in blocks:
        text = re.sub(r"\s*\butca$", "", _join_lines(texts))
        text = re.sub(r"(\w+) tér és utca\b", r"\1 tér, \1 utca", text)
        text = re.sub(r"(\w+) tér(,| ) ?utca\b", r"\1 tér, \1 utca", text)
        text = text.replace("Thán, K.", "Thán K.")
        for item in text.split(","):
            entry = _entry(item, frozenset({day}))
            if entry is None:
                return None
            found.append(entry)
    days: dict[str, set[int]] = {}
    for entry in found:
        days.setdefault(_paragraph_key(entry.name), set()).update(entry.days)
    # The flats' districts, listed beside their own table.
    flats = {
        _paragraph_key(name)
        for line in _join_lines([x.text for x in layout.lines if x.page != page]).split(
            "körzet:"
        )[1:]
        for name in line.split(" Hulladék")[0].split(",")
        if name.strip()
    }
    unclear = {
        key
        for key, said in days.items()
        if len(said) > 1
        or key in flats
        or any(_one_letter_off(key, other) and days[other] != said for other in days)
    }
    return [
        _forced(
            entry,
            _paragraph_key(entry.name) in unclear
            or re.search(r"\bkh\b|külhatár", entry.name, re.IGNORECASE),
        )
        for entry in found
    ]


# Bélapátfalva's page after the calendar.
_DAY_CELLS_PAGE = "ürítési nap tájékoztató"


def _day_cells(layout: PdfWordLayout, text: str) -> list[_Entry] | None:
    """Bélapátfalva: a ruled table with a weekday beside each cell of streets.

    A comma-separated paragraph per row; a missing comma after "u." is read as
    one, and a street listed by the side of the road ("jobb oldala") is listed
    only in part. ``None`` unless the rows give exactly the printed weekdays.
    """
    head = [w for w in layout.words if w.text.strip() == "Ürítési"]
    if len(head) != 1:
        return None
    page, top = head[0].page, head[0].y
    words = [w for w in layout.words if w.page == page and w.y < top - 5]
    across = [v for v in layout.vectors if v.page == page and v.y1 - v.y0 < 2]
    upright = [v for v in layout.vectors if v.page == page and v.x1 - v.x0 < 2]
    lefts = [v.x0 for v in upright if v.y0 < top - 5 and v.x0 > head[0].x]
    if not lefts:
        return None
    cell = min(lefts)
    rules = sorted(
        {round(v.y0) for v in across if v.x0 <= cell + 2 < v.x1 - 20}, reverse=True
    )
    found: list[_Entry] = []
    days: list[int] = []
    used = 0
    for upper, lower in pairwise(rules):
        row = [w for w in words if lower < w.y < upper]
        named = [
            w
            for w in row
            if w.x < cell and re.fullmatch(_DAY_NAME, w.text.strip(), re.IGNORECASE)
        ]
        streets = [w for w in row if w.x > cell]
        if not streets:
            continue
        if len(named) != 1:
            return None
        used += len(streets)
        days.append(_weekday_of(named[0].text.strip()))
        listed = " ".join(w.text for r in _rows_of(streets) for w in r)
        listed = re.sub(r"(?<= u\.) (?=[A-ZÁÉÍÓÖŐÚÜŰ])", ", ", listed)
        for item in listed.split(","):
            if not item.strip():
                continue
            side = re.search(r"\s+(?:jobb|bal) oldala\s*$", item)
            entry = _entry(item[: side.start()] if side else item, frozenset(days[-1:]))
            if entry is None:
                return None
            found.append(_forced(entry, side))
    if (
        used != sum(w.x > cell for w in words)
        or len(set(days)) != len(days)
        or set(days) != _printed_days(text)
    ):
        return None
    return found


def _street_entries(layout: PdfWordLayout) -> list[_Entry] | None:
    text = "\n".join(line.text for line in layout.lines)
    if _DAY_CELLS_PAGE in " ".join(text.split()):
        return _day_cells(layout, text)
    if "Társasház" in text and "Közterület" in text and "megjegyzés" in text:
        sided = _sided_rows(layout)
        if sided:
            return _sided_entries(sided, lambda day, _side: day)
    if _DAY_PAGE in text:
        return _day_paragraphs(layout)
    if "Körzet / utca" in text:
        return _cell_streets(layout)
    if "UTCA NEVE" in text and "KOMMUNÁLIS HULLADÉK" in text:
        return _row_streets(layout)
    if re.search(r"^Utca$", text, re.MULTILINE):
        return _column_streets(layout.lines)
    if re.search(r"^Közterület neve$", text, re.MULTILINE):
        return _street_table(layout.lines)
    if "évi utcalista" in text and "■ Vegyes: minden" in text:
        return _directory_streets(layout)
    if re.search(r"delkom", text, re.IGNORECASE):
        return _dated_streets(layout)
    if "Ürítési nap" in text and "Utcalista" in text:
        return _zone_cell_streets(layout)
    if "Utcanév/településrész" in text:
        entries = _boxed_streets(layout.lines)
    elif "Körzet (utca)" in text:
        entries = _district_streets(layout.lines)
    elif re.search(r"gyűjtőkör(?:ök|zetek)\b", text):
        entries = _circle_streets(layout.lines)
    elif re.search(r"^Vegyes hulladékgyűjtési nap$", text, re.MULTILINE):
        entries = _stopped_streets(layout.lines)
    elif re.search(r"^[IVX]+\. Gyűjtőjárat utcajegyzéke:$", text, re.MULTILINE):
        entries = _run_streets(layout.lines)
    else:
        entries = _listed_streets(layout.lines)
    if entries is None or not _agrees(text, entries):
        return None
    return entries


# A mixed line that sends the reader to the street list on the back page.
_SEE_BACK = re.compile(r"lásd\s+a\s+hátoldalon", re.IGNORECASE)


def _rows_of(words: Sequence[PdfTextFragment]) -> list[list[PdfTextFragment]]:
    rows: list[list[PdfTextFragment]] = []
    for word in sorted(words, key=lambda w: -w.y):
        if not rows or rows[-1][0].y - word.y > 3:
            rows.append([])
        rows[-1].append(word)
    return [sorted(row, key=lambda w: w.x) for row in rows]


def _paired_streets(words: Sequence[PdfTextFragment]) -> list[_Entry] | None:
    """Geo-Csobánc's "utcák/terek | ürítési nap" column pairs (Tapolca).

    The pair under "Konténeres ürítés" lists the flats' containers and is left
    out. A street with several days is listed only in part.
    """
    heads = [w for w in words if w.text.strip() == "ürítési"]
    flats = [w for w in words if w.text.strip() == "Konténeres"]
    if len(flats) != 1 or len(heads) < 2:
        return None
    height = heads[0].y
    columns = sorted(w.x for w in heads if abs(w.y - height) < 3)
    # ("ürítési nap": the column's centre is right of its first word.)
    columns = [x + 8 for x in columns]
    last = [x for x in columns if x < flats[0].x]
    if len(last) != len(columns) - 1:
        return None
    day = re.compile(rf"{_DAY_NAME},?", re.IGNORECASE)
    entries: list[_Entry] = []
    for row in _rows_of([w for w in words if w.y < height - 6]):
        names: dict[int, list[str]] = {}
        days: dict[int, list[str]] = {}
        for word in row:
            text = word.text.strip()
            if word.x > last[-1] + 25:
                continue
            near = min(range(len(last)), key=lambda i: abs(last[i] - word.x))
            if day.fullmatch(text) and abs(last[near] - word.x) <= 30:
                days.setdefault(near, []).append(text)
                continue
            right = [i for i, x in enumerate(last) if x > word.x]
            if not right:
                return None
            names.setdefault(right[0], []).append(text)
        if names.keys() != days.keys():
            return None
        for index, parts in names.items():
            weekdays = _weekdays_in(" ".join(days[index]))
            entry = _entry(" ".join(parts), weekdays)
            if entry is None:
                return None
            entries.append(_forced(entry, len(weekdays) > 1))
    return entries or None


def _marked_streets(words: Sequence[PdfTextFragment]) -> list[_Entry] | None:
    """Sümeg's table: a street's row marked "X" under its weekday."""
    names = recurrence.weekday_names("hu")[:5]
    heads = [w for w in words if w.text.strip().lower() == "hétfő"]
    if not heads:
        return None
    height = heads[0].y
    line = [w for w in words if abs(w.y - height) < 3]
    days = [w for w in line if w.text.strip().lower() in names]
    days.sort(key=lambda w: w.x)
    if len(days) % 5 or [w.text.strip().lower() for w in days] != [
        name.lower() for name in names
    ] * (len(days) // 5):
        return None
    blocks = [[w.x for w in days[i : i + 5]] for i in range(0, len(days), 5)]
    entries: list[_Entry] = []
    for row in _rows_of([w for w in words if w.y < height - 4]):
        left = 0.0
        for columns in blocks:
            name = [w for w in row if left < w.x < columns[0] - 15]
            marks = [w for w in row if columns[0] - 15 <= w.x <= columns[-1] + 15]
            left = columns[-1] + 15
            if not name and not marks:
                continue
            marked = set()
            for mark in marks:
                near = min(range(5), key=lambda i: abs(columns[i] - mark.x))
                if mark.text.strip() != "X" or abs(columns[near] - mark.x) > 14:
                    return None
                marked.add(near)
            entry = _entry(" ".join(w.text.strip() for w in name), frozenset(marked))
            if entry is None:
                return None
            # (A street with no mark, or several, is listed without a day.)
            entries.append(_forced(entry, len(marked) != 1))
        if any(w.x >= left for w in row):
            return None
    return entries or None


def _back_streets(layout: PdfWordLayout) -> list[_Entry] | None:
    """The street list on the back page, drawn as a form (all_texts)."""
    words = [w for w in layout.words if w.page == 1 and w.text.strip()]
    text = " ".join(w.text for w in words)
    if "utcák/terek" in text:
        return _paired_streets(words)
    if "járatprogram" in text:
        return _marked_streets(words)
    return None


# Initials a street's first names are cut to.
_INITIALS = frozenset("cs gy ly ny sz ty zs".split())
# Further words that tell two places of one name apart.
_PLACE_KINDS = frozenset(
    "bokor domb liget lakopark lakotelep park tanya telep zug".split()
)


def _name_of(words: Sequence[str]) -> tuple[list[str], str | None]:
    """A street's name words and its type word (``None`` when left out)."""
    kinds = _STREET_TYPES | _PLACE_KINDS
    kind = next((w for w in reversed(words) if w in kinds), None)
    skip = {"dr", "ifj", "id", "tol", "ig", "hsz", "heti", "2x"} | kinds
    return [w for w in words if w not in skip and not w.isdigit()], kind


def _is_initial(word: str) -> bool:
    return len(word) == 1 or word in _INITIALS


def _same_word(one: str, other: str) -> bool:
    short, long = sorted((one, other), key=len)
    if short == long:
        return True
    # ("I. út" and "II. út" are two roads.)
    if re.fullmatch(r"[ivxl]{2,}", long):
        return False
    return _is_initial(short) and long.startswith(short)


def _may_be_same(one: _Entry, other: _Entry) -> bool:
    """Whether two differently printed names can mean one street.

    "Ady E. u." and "Ady u." or "Ady Endre utca"; "Szentesi" and "Szentesi u.";
    "Balassi", listed as a part, and "Balassi Bálint út".
    """
    (first, kind), (second, other_kind) = (
        _name_of(_words_of(e.name)) for e in (one, other)
    )
    if not first or not second:
        return False
    # A name without its type is a street's, not a square's or a lane's.
    if kind != other_kind and not (
        {kind, other_kind} <= {None, "utca", "ut"} and None in (kind, other_kind)
    ):
        return False
    short, long = sorted((first, second), key=len)
    # The surname is never cut to an initial ('"A" utca' is not "András utca").
    if short[0] != long[0]:
        return False
    rest = iter(long[1:])
    if not all(any(_same_word(w, x) for x in rest) for w in short[1:]):
        return False
    # A whole word missing names another street, unless one is only a part.
    return (
        one.partial
        or other.partial
        or len(short) == len(long)
        or [w for w in short if not _is_initial(w)]
        == [w for w in long if not _is_initial(w)]
    )


def _street_info(entries: Sequence[_Entry]) -> dict[str, _Entry | None]:
    """{printed name: its entry}, ``None`` where its days are not certain."""
    by_key: dict[tuple[str, ...], list[_Entry]] = {}
    bases: dict[tuple[str, ...], list[_Entry]] = {}
    initials: dict[str, list[_Entry]] = {}
    loose: list[tuple[str, ...]] = []
    for entry in entries:
        words = _words_of(entry.name)
        by_key.setdefault(tuple(words), []).append(entry)
        bases.setdefault(_street_base(words), []).append(entry)
        name = _name_of(words)[0]
        if name:
            initials.setdefault(name[0][0], []).append(entry)
        # A part of a street printed without its type ("Dembinszky 1-5").
        if entry.partial and not _STREET_TYPES & set(words):
            loose.append(
                tuple(
                    w
                    for w in words
                    if not w.isdigit() and w not in ("tol", "ig", "hsz")
                )
            )
        # "Ady utca Bem utca" with the comma left out: each may be meant.
        types = [i for i, w in enumerate(words) if i and w in _STREET_TYPES]
        for start, stop in pairwise(types):
            if stop - start > 1:
                bases.setdefault(tuple(words[start + 1 : stop + 1]), []).append(
                    _forced(entry)
                )
    streets: dict[str, _Entry | None] = {}
    for key, same in by_key.items():
        base = _street_base(key)
        first = same[0]
        name = _name_of(key)[0]
        rivals = [
            other
            for other in (initials.get(name[0][0], []) if name else [])
            if tuple(_words_of(other.name)) != key
            and any(_may_be_same(entry, other) for entry in same)
        ]
        # (A part of another name on the same days, "Béla Király -
        # munkásszálló" beside "Béla király utca", takes nothing from a street
        # listed whole.)
        certain = (
            all(
                e.days == first.days
                and e.dates == first.dates
                and (not e.partial or (e not in same and e.houses is None))
                for e in [*bases[base], *rivals]
            )
            and all(not e.partial for e in same)
            and not any(part and base[: len(part)] == part for part in loose)
        )
        if not certain:
            streets[first.name] = None
            continue
        # A move printed for one of its listings only is not certain: its
        # day is dropped.
        tied = [e.moves for e in [*bases[base], *rivals] if e.moves is not None]
        if tied:
            agreed = frozenset(tied[0]).intersection(*map(frozenset, tied[1:]))
            disputed = frozenset().union(*map(frozenset, tied)) - agreed
            first = first._replace(
                moves=(*sorted(agreed, key=str), *((old, None) for old, _ in disputed))
            )
        streets[first.name] = first
    return streets


def _streets_of(entries: Sequence[_Entry]) -> dict[str, frozenset[int] | None]:
    """{printed name: weekdays}, ``None`` where they are not certain."""
    return {
        name: entry.days if entry else None
        for name, entry in _street_info(entries).items()
        # A heading for a kind of housing is a choice only with one day.
        if entry or not (name.isupper() and re.search(r"HÁZ|ÖVEZET", name))
    }


def read_streets(layout: PdfWordLayout) -> dict[str, frozenset[int] | None] | None:
    """The PDF's own street list of the mixed round.

    Returns ``{printed street name: weekdays (0 = Monday)}``; the weekdays are
    ``None`` for a street listed under different days or only in part.
    ``None`` as a whole: no list, or one that could not be read completely.
    """
    entries = _street_entries(layout)
    return None if entries is None else _streets_of(entries)


def _find_street(
    streets: Mapping[str, frozenset[int] | None], value: str
) -> tuple[bool, str]:
    """(listed, printed name) of the street called exactly ``value``."""
    wanted = _words_of(value)
    for name in streets:
        if _words_of(name) == wanted:
            return True, name
    return False, ""


def _printed_part(entries: Sequence[_Entry], value: str) -> _Entry | None:
    """The listed part of a street, asked for exactly as the list prints it.

    "Hunyadi u. emeletes házak", "Szügyi út páratlan oldal": its day is its
    own, whatever the rest of the street has. ``None`` where the list prints
    the part twice with other days ("Jókai u. emeletes házak", "Jókai út
    emeletes házak").
    """

    def bare(entry: _Entry) -> list[str]:
        return [w for w in _words_of(entry.name) if w not in _STREET_TYPES]

    wanted = _words_of(value)
    found = [e for e in entries if e.partial and _words_of(e.name) == wanted]
    # (A name without a remark is the street, not one of its parts.)
    if not found or not wanted or wanted[-1] in _STREET_TYPES or found[0].dates:
        return None
    if not _STREET_TYPES & set(wanted[1:]):
        return None
    same = [e for e in entries if bare(e) == bare(found[0])]
    if any(e.days != found[0].days for e in same):
        return None
    return found[0]._replace(partial=False)


def _lookup_street(
    entries: Sequence[_Entry], value: str, number: int | None
) -> tuple[bool, str, _Entry | None, bool]:
    """(listed, name, its certain entry, only the house number is missing).

    A street listed whole answers as it is. One split by house numbers needs
    the number, and every listing that may mean the street must be whole or
    read to the last number; the listings that may name the number must agree.
    """
    streets = _streets_of(entries)
    listed, name = _find_street(streets, value)
    entry = _street_info(entries)[name] if listed else None
    if entry:
        return True, name, entry, False
    if part := _printed_part(entries, value):
        return True, part.name, part, False
    wanted = _words_of(value)
    own = [e for e in entries if _words_of(e.plain or e.name) == wanted]
    if not own:
        return listed, name, None, False
    name = name or own[0].plain or own[0].name
    base = _street_base(wanted)

    def may_mean(other: _Entry) -> bool:
        words = _words_of(other.plain or other.name)
        if _street_base(words) == base or any(_may_be_same(e, other) for e in own):
            return True
        types = [i for i, w in enumerate(words) if i and w in _STREET_TYPES]
        # "Ady utca Bem utca" with the comma left out.
        if any(tuple(words[a + 1 : b + 1]) == base for a, b in pairwise(types)):
            return True
        # A part printed without its street type ("Dembinszky 1-5").
        part = tuple(
            w for w in words if not w.isdigit() and w not in ("tol", "ig", "hsz")
        )
        return bool(
            other.partial
            and part
            and not _STREET_TYPES & set(words)
            and base[: len(part)] == part
        )

    candidates = [e for e in entries if e in own or may_mean(e)]
    if not any(e.houses for e in candidates):
        return listed, name, None, False
    if any(e.partial and not e.houses for e in candidates):
        return True, name, None, False
    if number is None:
        return True, name, None, True

    def said(e: _Entry) -> tuple[frozenset[int], frozenset[datetime.date] | None]:
        return e.days, e.dates

    whole = [e for e in candidates if not e.houses]
    # A whole street beside other days for some numbers: one of them is wrong.
    if whole and len({said(e) for e in candidates}) > 1:
        return True, name, None, False
    covered = [(e, _covers(e.houses, number)) for e in candidates if e.houses]
    named = [*whole, *(e for e, how in covered if how == 2)]
    maybe = [e for e, how in covered if how == 1]
    if not named or len({said(e) for e in [*named, *maybe]}) != 1:
        return True, name, None, False
    found = named[0]._replace(partial=False)
    tied = [e.moves for e in [*named, *maybe] if e.moves is not None]
    if tied:
        agreed = frozenset(tied[0]).intersection(*map(frozenset, tied[1:]))
        disputed = frozenset().union(*map(frozenset, tied)) - agreed
        found = found._replace(
            moves=(*sorted(agreed, key=str), *((old, None) for old, _ in disputed))
        )
    return True, name, found, False


def _spelled_alike(one: Sequence[str], other: Sequence[str]) -> bool:
    """Whether two lists can mean one street by these names.

    "Muskátli utca" and "Muskátli út", "Gál völgye út" and "Gálvölgye út",
    "Mekcsey István út" and "Mekcsey út", "Nefelejcs utca" and "Nefelejts utca".
    """
    if [w for w in one if w.isdigit()] != [w for w in other if w.isdigit()]:
        return False
    (first, kind), (second, other_kind) = _name_of(one), _name_of(other)
    if not first or not second:
        return False
    if kind != other_kind and not {kind, other_kind} <= {None, "utca", "ut"}:
        return False
    # ("Rózsadombi főút" is not "Rózsadombi utca".)
    if ("fout" in one) != ("fout" in other):
        return False
    joined, other_joined = "".join(first), "".join(second)
    if joined == other_joined:
        return True
    if min(len(joined), len(other_joined)) > 6 and _one_letter_off(
        joined, other_joined
    ):
        return True
    # (The given name left out.)
    short, long = sorted((first, second), key=len)
    return len(short) < len(long) and long[: len(short)] == short


def _spellings(lists: Mapping[str, Sequence[_Entry]], street: str) -> dict[str, str]:
    """{waste type: the name its list has for ``street``}, where it is another.

    A name counts as the street's only if no list prints both, so they are not
    two streets, and if it is the only such name of its list. An entry for a part
    of a street ("Kandó Kálmán út egy része") never stands for the whole.
    """
    wanted = tuple(_words_of(street))
    names = {
        kind: {tuple(_words_of(e.name)): e.name for e in entries}
        for kind, entries in lists.items()
    }
    beside = {name for listed in names.values() if wanted in listed for name in listed}
    if not beside:
        return {}
    found = {}
    for kind, listed in names.items():
        alike = [
            printed
            for name, printed in listed.items()
            if name not in beside and _spelled_alike(wanted, name)
        ]
        # (Split by house numbers, the street is listed under its own name.)
        own = {tuple(_words_of(e.plain or e.name)) for e in lists[kind]}
        parts = {e.name for e in lists[kind] if e.partial}
        if wanted not in own and len(alike) == 1 and alike[0] not in parts:
            found[kind] = alike[0]
    return found


class _TableList(NamedTuple):
    """A street list published apart from the calendar, for one settlement."""

    entries: list[_Entry]
    # The years the list names, empty where it names none.
    years: frozenset[int]
    # The provider's stated source of the days, for a calendar that prints none
    # but points to a route plan on the website.
    stated: bool = False
    # Every name is a listing of its own ("X utca (egyéni)" and
    # "X utca (társasházak)"): a street is found by its whole printed name only.
    exact: bool = False
    # Streets by zone code, for calendars whose districts are those zones.
    zones: tuple[ZoneStreet, ...] = ()
    # What stands beside the table (on the other rounds).
    note: str = ""
    # A change of day announced apart from the list (see ``DayChange``).
    change: DayChange | None = None


class DayChange(NamedTuple):
    """Streets the provider announced to move to another mixed waste day.

    For calendars from ``since`` on, while the street list still has the old
    day. ``old`` and ``new`` are weekdays (Monday is 0), ``streets`` are
    written as the list prints them.
    """

    since: datetime.date
    old: int
    new: int
    streets: tuple[str, ...]


def _changed_days(table: _TableList, first: datetime.date) -> _TableList:
    """The list with the announced change, for a calendar starting ``first``.

    A listed street takes the new day where the list has the old one or none
    for it; any other day means the list is newer, and wins. A street the list
    lacks is added only while the list still shows another on the old day.
    """
    change = table.change
    if change is None or first < change.since:
        return table
    announced = {tuple(_words_of(name)): name for name in change.streets}
    missing = dict(announced)
    old, new = frozenset({change.old}), frozenset({change.new})
    stale = False
    entries = []
    for entry in table.entries:
        words = tuple(_words_of(entry.name))
        if words in announced:
            missing.pop(words, None)
            stale |= entry.days == old
            if not entry.days or entry.days == old:
                # (A name under no weekday is read as unclear.)
                entry = entry._replace(
                    days=new, partial=entry.partial and bool(entry.days)
                )
        entries.append(entry)
    if stale:
        entries += [_Entry(name, new, False) for name in missing.values()]
    return table._replace(entries=entries)


def _table_entry(listing: Listing) -> _Entry:
    if listing.weekday is None:
        return _Entry(listing.name, frozenset(), True)
    days = listing.days or frozenset({listing.weekday})
    if listing.numbers is None:
        return _Entry(listing.name, days, listing.partial)
    runs = None if listing.partial else _house_runs(listing.numbers)
    if runs is None:
        return _Entry(listing.name, days, True)
    return _Entry(listing.name, days, True, houses=runs, plain=listing.name)


def _table_list(
    read: tuple[str, list[Listing]] | None,
    settlement: str,
    text: str,
    stated: bool = False,
    exact: bool = False,
) -> _TableList | None:
    """The list as read, ``None`` unless it read whole and is this town's.

    ``text`` is searched for the years the list names.
    """
    if read is None:
        return None
    title, listings = read
    # ("Tiszafüred" also serves as the page of its outlying parts, whose
    # streets it does not say it lists.)
    # ("Létavértes 4281": the calendar of one postal code of the town.)
    if _letters(title) != _letters(re.sub(r"\s+\d{4}\s*$", "", settlement)):
        return None
    years = frozenset(int(y) for y in re.findall(r"\b20\d\d\b", text))
    return _TableList(
        [_table_entry(listing) for listing in listings], years, stated, exact
    )


# The mixed line naming its weekdays and nothing else but a remark in brackets
# ("KEDD, PÉNTEK (VÁLTOZÁS! A HÉTFŐI GYŰJTÉST, PÉNTEKEN VÉGEZZÜK)").
# Csorna 2027: "A 2026-os gyűjtési rend szerint: HÉTFŐ és KEDD".
# (Szolnok names every day, Sunday too.)
_ANY_DAY = rf"(?:{_DAY_NAME}|vasárnap)"
_PRINTED_DAYS = re.compile(
    r"\s*(?:A 20\d\d-[aáeéoö]s gyűjtési rend szerint\s*:)?"
    rf"\s*(?P<days>{_ANY_DAY}(?:\s*(?:[;,]|és)\s*{_ANY_DAY})+)"
    r"\s*[;,]?\s*(?:\([^()]*\)\s*)?"
    # Dorog: "... honlapon található településfelosztási lista szerint".
    r"(?:honlapon található (?:településfelosztási )?lista szerint\s*)?"
    # A.K.S.D.: whose they are is in its street finder; moves and a remark follow.
    r"(?:A pontos körzetbeosztást (?:\(ürítési napot\) )?a www\.aksd\.hu/"
    r"hulladeknaptar oldalon találja\.\s*"
    r"(?:A 20\d\d-[aáeéoö]s körzetbeosztás \(ürítési nap\) azonos a "
    r"20\d\d-[abekn]{2,3} érvényessel!\s*)?"
    r"(?:Áthelyezett gyűjtési nap(?:ok)?: [^;•]*?-r[ae]\.\s*)?)?"
    # (A holiday move printed after the days; the notices are read apart.)
    r"(?:A \d\d\.\d\d\..*áthelyezésre kerül \d\d\.\d\d-r[ae]!\s*)?",
    re.IGNORECASE,
)


# SZOVA: "Vegyes hulladékgyűjtés hétfő- kedd-szerda-csütörtök-péntek - napok
# utcánkénti besorolása https://szova.hu/": all the days the streets are spread
# over, not one street's.
_BY_STREET_LIST = re.compile(
    r"vegyes\s+hulladékgyűjtés[\s\w,–-]{0,80}napok\s+utcánkénti\s+besorolása",
    re.IGNORECASE,
)


def _refers_to_plan(text: str) -> bool:
    """A mixed line that names no weekday, only a route plan published apart.

    "2026. évben megszokott napok szerint, részletes járatterv elérhető a
    www.nhsztatabanya.hu weboldalon", "utcaszintű hulladéknaptárunk
    megtalálható honlapunkon".
    """
    match = _MIXED_DAY.search(text)
    note = _MIXED_DAY_END.split(match[1], maxsplit=1)[0] if match else ""
    if _BY_STREET_LIST.search(text):
        return True
    return bool(re.search("járatterv|utcaszintű", note)) and not _weekdays_in(note)


# "HÉTFŐ-KEDD": two days that follow each other are both, range or not.
_DAY_PAIR = re.compile(
    rf"\s*(?P<first>{_DAY_NAME})\s*[–-]\s*(?P<second>{_DAY_NAME})\s*", re.IGNORECASE
)


# Szabadkígyós: "Hétfő - Szerda ... K(örzet)1 – HÉTFŐ , K2 – SZERDA".
_TWO_ZONE_DAYS = re.compile(
    rf"K\(örzet\)\s*1\s*[–-]\s*(?P<one>{_DAY_NAME})\s*,\s*K2\s*[–-]\s*"
    rf"(?P<two>{_DAY_NAME})",
    re.IGNORECASE,
)


def _printed_days(text: str) -> frozenset[int]:
    """The weekdays of a mixed line that names several, else none."""
    match = _MIXED_DAY.search(text)
    note = _MIXED_DAY_END.split(match[1], maxsplit=1)[0] if match else ""
    # (Table cells of days only can follow the note in the text's order.)
    note = "\n".join(
        line for line in note.split("\n") if not re.fullmatch(r"[\d\s;,.–-]+", line)
    )
    flat = re.sub(r"\s+", " ", note)
    pair = _DAY_PAIR.fullmatch(flat)
    zones = _TWO_ZONE_DAYS.search(re.sub(r"\s+", " ", text))
    if pair and zones:
        # The dash joins the two zones' days, it is no range of days.
        named = _weekdays_in(zones["one"]) | _weekdays_in(zones["two"])
        if named == _weekdays_in(pair["first"]) | _weekdays_in(pair["second"]):
            return named
    if pair:
        days = _weekdays_in(pair["first"]) | _weekdays_in(pair["second"])
        return days if len(days) == 2 and max(days) - min(days) == 1 else frozenset()
    printed = _PRINTED_DAYS.fullmatch(flat)
    if not printed:
        return frozenset()
    sunday = {6} if "vasárnap" in printed["days"].casefold() else set()
    return _weekdays_in(printed["days"]) | sunday


# Békésszentandrás: "K2 – Kedd: Ady Endre utca, …" on the back page.
_CODE_SECTION = re.compile(
    rf"^(?P<code>K\d)\s*[–-]\s*{_DAY_NAME}(?:\s*\([^)]*\))?\s*:", re.IGNORECASE
)


def _district_lists(layout: PdfWordLayout) -> dict[str, list[_Entry]] | None:
    """Street lists headed by district: {district label: its streets}.

    NHSZ Tisza: "Hétfői körzet" beside a paragraph. TAPPE: "K2 – Kedd: …"
    paragraphs. ``None`` unless every list reads completely.
    """
    sided = _sided_rows(layout)
    if sided:
        sides = ["KELET", "NYUGAT"]
        entries = _sided_entries(sided, lambda _day, side: sides.index(side))
        if entries is None:
            return None
        return {
            side: [e for e in entries if e.days == {index}]
            for index, side in enumerate(sides)
        }
    blocks: list[tuple[str, list[str]]] = []
    for page in sorted({line.page for line in layout.lines}):
        here = sorted(
            (line for line in layout.lines if line.page == page),
            key=lambda w: (-w.y, w.x),
        )
        labels = [
            w
            for w in here
            if w.x < 160
            and re.fullmatch(rf"{_DAY_NAME}i", w.text.strip(), re.IGNORECASE)
        ]
        kinds = [w for w in here if w.x < 160 and w.text.strip() == "körzet"]
        # (The month table has the same labels.)
        if any(w.text.strip().lower() == "január" for w in here):
            continue
        if labels and len(labels) == len(kinds):
            body = []
            # (A wrapped last word starts further left than the lines do.)
            for word in (w for w in here if w.x >= 130):
                if re.search(r"Kérjük|Vegyes hulladék", word.text):
                    break
                if "hulladéknaptár" not in word.text:
                    body.append(word)
            for label, kind in zip(labels, kinds, strict=True):
                middle = (label.y + kind.y) / 2
                count = 0
                while (
                    count < len(body) and (body[0].y + body[count].y) / 2 > middle - 3
                ):
                    count += 1
                if not count or abs((body[0].y + body[count - 1].y) / 2 - middle) > 4:
                    return None
                texts = [w.text for w in body[:count]]
                blocks.append((f"{label.text.strip()} körzet", texts))
                body = body[count:]
            if body:
                return None
            continue
        open_block = False
        for word in here:
            text = word.text.strip()
            head = _CODE_SECTION.match(text)
            if head:
                blocks.append((head["code"], [text[head.end() :]]))
                open_block = True
            elif re.match(r"Felhívjuk|Áthelyezett|Szolgáltató|Kérjük", text):
                open_block = False
            elif open_block:
                blocks[-1][1].append(text)
    found: dict[str, list[_Entry]] = {}
    for index, (label, texts) in enumerate(blocks):
        # "Petőfi Sándor utca, Deák Ferenc és Erdő utca közötti része": the
        # words after the comma say which part of the street before is meant.
        text = re.sub(r",(\s*[^,()]*\bközötti\s+része\b)", r" (\1)", _join_lines(texts))
        entries = _list_entries([text], frozenset({index}))
        if not entries or label in found:
            return None
        # "Hajnal utca zug" is a lane of its own, listed whole.
        found[label] = [
            e._replace(partial=False)
            if _words_of(e.name)[-2:] == ["utca", "zug"]
            else e
            for e in entries
        ]
    return found if len(found) > 1 else None


# "I. KÖRZET vegyes: CSÜTÖRTÖK · szelektív: HÉTFŐ"
_DISTRICT_HEAD = re.compile(
    rf"(?P<label>[IVX]+\. körzet) vegyes: (?P<mixed>{_DAY_NAME})"
    rf" · szelektív: (?P<selective>{_DAY_NAME})",
    re.IGNORECASE,
)


def _headed_streets(
    layout: PdfWordLayout, rows: Sequence[tuple[datetime.date, str, str]]
) -> dict[str, str] | None:
    """Budakeszi: {street: district}, in columns below each district's heading.

    A street divided between them is listed by its parts: "Erkel Ferenc utca (a
    Fő utcától keletre eső rész)".

    ``None`` unless every cell reads and the days of the headings are those of
    the calendar.
    """
    found: dict[str, str] = {}
    for page in sorted({w.page for w in layout.words}):
        lines: list[list[PdfTextFragment]] = []
        words = (w for w in layout.words if w.page == page and w.text.strip())
        for word in sorted(words, key=lambda w: -w.y):
            if lines and lines[-1][0].y - word.y < 4:
                lines[-1].append(word)
            else:
                lines.append([word])
        for line in lines:
            line.sort(key=lambda w: w.x)
        heads = [
            (index, head)
            for index, line in enumerate(lines)
            if (head := _DISTRICT_HEAD.fullmatch(" ".join(w.text for w in line)))
        ]
        if not heads:
            continue
        ends = [index for index, _head in heads[1:]] + [len(lines)]
        for (start, head), end in zip(heads, ends, strict=True):
            for kind, day in ((MIXED, head["mixed"]), (SELECTIVE, head["selective"])):
                days = Counter(
                    when.weekday()
                    for when, k, group in rows
                    if k == kind and _letters(group) == _letters(head["label"])
                )
                if not days or days.most_common(1)[0][0] != _weekday_of(day):
                    return None
            body = lines[start + 1 : end]
            # The names are centred: a column is where words start close together,
            # line after line. A long name's last words stand right of that.
            starts = [w.x for line in body for w in line]
            lefts = sorted(
                left
                for left, right in _clusters(starts, 15)
                if sum(left <= x <= right for x in starts) * 2 >= len(body)
            )
            if not starts or not lefts or min(starts) < lefts[0]:
                return None
            streets: list[str] = []
            for left, right in pairwise([*lefts, float("inf")]):
                cell = ""
                for line in body:
                    here = [w.text for w in line if left <= w.x < right]
                    cell = " ".join([cell, *here]).strip()
                    # A remark in brackets may run on in the next line.
                    if not cell or cell.count("(") > cell.count(")"):
                        continue
                    streets.append(cell)
                    cell = ""
                if cell:
                    return None
            if not streets or head["label"] in found.values():
                return None
            for street in streets:
                if street in found or not _list_entries([street], frozenset({0})):
                    return None
                found[street] = head["label"]
    return found if len(set(found.values())) > 1 else None


def _street_name(listed: str) -> str:
    """The letters of a listed street without the part it is limited to."""
    return _letters(listed.split("(")[0])


def _as_row_district(
    group: str, rows: Sequence[tuple[datetime.date, str, str]], settlement: set[str]
) -> str:
    """The district as the table rows spell it.

    "Tamási-Fornád" or "Belterület" under the table is the rows' "Fornád",
    "belterület".
    """

    def key(name: str) -> str:
        words = [w for w in re.split(r"[\s,-]+", name) if _letters(w) not in settlement]
        return _letters(" ".join(words))

    names = sorted({g for _when, _kind, g in rows if g and key(g) == key(group)})
    return names[0] if group and key(group) and len(names) == 1 else group


def _is_clean_name(name: str) -> bool:
    """Whether a district name reads like one complete name."""
    return not (
        _NAME_NOISE.search(name)
        or _NAME_CUT.search(name)
        or name.count("(") != name.count(")")
        or (
            name[0].islower()
            # "belterület", "külterület – Hétfő", "szűk utcák".
            and not re.match(r"(?:bel|kül)terület\b|szűk utcák$", name)
            and not re.fullmatch(_ZONE_NAME, name)
        )
    )


@dataclass(frozen=True)
class _Move:
    """A collection day a notice moves."""

    old: datetime.date
    # ``None`` where the new day cannot be told: the old one is only dropped.
    new: datetime.date | None
    # The waste types it concerns; ``None`` for whatever is collected that day.
    kinds: frozenset[str] | None = None
    # District codes it names ("K1").
    codes: frozenset[str] = frozenset()
    # Printed with the mixed day and naming no type: it may or may not concern
    # the table rows.
    boxed: bool = False


def _kinds_in(text: str) -> frozenset[str] | None:
    """The waste types named in a text (``None`` when it names none)."""
    stems = {"kom": MIXED, "veg": MIXED, "sze": SELECTIVE, "zöl": GREEN, "üve": GLASS}
    words = [word.lower()[:3] for word in _NAMED_TYPE.findall(text)]
    return frozenset(stems[w] for w in words if w in stems) if words else None


def _codes_in(text: str) -> frozenset[str]:
    return frozenset(f"k{number}" for number in re.findall(r"\bK-?(\d{1,2})\b", text))


def _plausible(old: datetime.date, new: datetime.date) -> datetime.date | None:
    """The new day near ``old`` ("01.01. helyett 12.31." is the year before)."""
    near = min(
        (new.replace(year=new.year + shift) for shift in (-1, 0, 1)),
        key=lambda when: abs((when - old).days),
    )
    return near if 0 < abs((near - old).days) <= 10 else None


def _scope(
    text: str, start: int, new_start: int, end: int
) -> tuple[frozenset[str] | None, frozenset[str], bool, bool]:
    """(types, district codes, boxed, for flats) of the move in start..end.

    A type named between or right after the dates counts first ("...
    szombatra (kommunális hulladék)"), then the words leading up to them.
    """
    stop = _NOTICE_END.search(text, end, end + 45)
    after = text[end : stop.start() if stop else end + 45]
    after = re.split(rf"{_DATE}|{_MOVE_WORD.pattern}", after, maxsplit=1)[0]
    own = text[start:new_start] + " " + after
    lead = _NOTICE_END.split(text[max(0, start - 90) : start])[-1]
    kinds = _kinds_in(own)
    if kinds is None and not _ANY_TYPE.search(own):
        kinds = _kinds_in(re.split(_DATE, lead)[-1])
    boxed = False
    if kinds is None and not _ANY_TYPE.search(own):
        above = re.split("Kérjük", text[max(0, start - 300) : start])[-1]
        boxed = bool(_MIXED_DAY.search(above))
        headed = list(_MOVE_SECTION.finditer(above))
        if headed:
            kinds = _kinds_in(headed[-1][0])
    flats = bool(_FOR_FLATS.search(own))
    return kinds, _codes_in(own), boxed and kinds is None, flats


def _move_notices(text: str, year: int) -> list[_Move]:
    """Every move announced anywhere in the PDF, unread ones without a new day."""
    dates = [
        (match.start(), match.end(), day)
        for match in re.finditer(_DATE, text, re.IGNORECASE)
        if (day := _spelled_date(match[0], year)) is not None
    ]
    moves: list[_Move] = []
    used: list[tuple[int, int]] = []

    def inside(position: int) -> bool:
        return any(start <= position < end for start, end in used)

    def add(olds: Sequence[int], new: int, kinds: frozenset[str] | None = None) -> None:
        start, end = dates[olds[0]][0], dates[new][1]
        named, codes, boxed, flats = _scope(text, start, dates[new][0], end)
        used.append((start, end))
        for index in olds:
            old = dates[index][2]
            target = None if flats else _plausible(old, dates[new][2])
            moves.append(_Move(old, target, kinds or named, codes, boxed))

    def heading(word: re.Match[str]) -> bool:
        return bool(re.match(r"[^\d•]{0,30}:", text[word.end() :]))

    def gap(left: int, right: int, reach: int) -> bool:
        between = text[left:right]
        return 0 <= right - left <= reach and not _NOTICE_END.search(between)

    words = list(_MOVE_WORD.finditer(text))
    paired: set[int] = set()
    for word in words:
        if heading(word):
            continue
        before = [i for i, d in enumerate(dates) if d[1] <= word.start()]
        later = [i for i, d in enumerate(dates) if d[0] >= word.end()]
        reach = 35 if word[0].lower() == "helyett" else 60
        if (
            not before
            or not later
            or not gap(dates[before[-1]][1], word.start(), reach)
        ):
            continue
        olds = [before[-1]]
        # "12.24-e és 12.25-e helyett".
        # (Not the new day of the move before: "... 11.02-án és 12.24-e helyett".)
        while (
            olds[0]
            and not inside(dates[olds[0] - 1][0])
            and re.fullmatch(
                r"-?\w{0,3}\s*és\s*", text[dates[olds[0] - 1][1] : dates[olds[0]][0]]
            )
        ):
            olds.insert(0, olds[0] - 1)
        first = later[0]
        if word[0].lower().startswith(("elmarad", "pótl")) or not gap(
            word.end(), dates[first][0], 40
        ):
            continue
        # "... helyett 12.31-én SZELEKTÍV és 01.05-én KOMM.": a day per type.
        if first + 1 < len(dates) and gap(dates[first][1], dates[first + 1][0], 30):
            one = _kinds_in(text[dates[first][1] : dates[first + 1][0]])
            stop = _NOTICE_END.search(text, dates[first + 1][1])
            two = _kinds_in(
                text[dates[first + 1][1] : stop.start() if stop else None][:25]
            )
            if one and two:
                add(olds, first, one)
                add(olds, first + 1, two)
                paired.add(word.start())
                continue
        add(olds, first)
        paired.add(word.start())
    # "03.29. hétfőről 03.27. szombatra": the "-ra" weekday marks the new day.
    for match in _MOVE.finditer(text):
        if inside(match.start("old")) or inside(match.start("new")):
            continue
        ends = {d[0]: i for i, d in enumerate(dates)}
        old, new = ends.get(match.start("old")), ends.get(match.start("new"))
        if old is not None and new is not None:
            add([old], new)
            day = moves[-1].new
            if day and day.weekday() != _weekday_of(match["day"]):
                moves[-1] = replace(moves[-1], new=None)
    # "2026.04.06-ról 04.04-re", "01.01-ről 01.03-ra": no weekday beside it.
    for match in _FROM_TO.finditer(text):
        if inside(match.start("old")) or inside(match.start("new")):
            continue
        ends = {d[0]: i for i, d in enumerate(dates)}
        old, new = ends.get(match.start("old")), ends.get(match.start("new"))
        if old is not None and new is not None:
            add([old], new)
    # A notice that could not be read: its days are dropped.
    announced = [m.start("old") for m in _MOVE_START.finditer(text)]
    unread = {i for i, d in enumerate(dates) if d[0] in announced}
    for word in words:
        if word.start() in paired:
            continue
        # (What stands before a heading belongs to something else.)
        unread.update(
            i
            for i, (start, end, _day) in enumerate(dates)
            if (not heading(word) and gap(end, word.start(), 40))
            or gap(word.end(), start, 40)
        )
    for index in sorted(unread):
        start, _end, day = dates[index]
        if not inside(start):
            moves.append(_Move(day, None))
    return moves


def _apply_notices(document: Document, moves: Sequence[_Move]) -> None:
    """Move or drop the emitted collections the notices concern.

    A move is applied where its type and district fit the row. Where that is
    not certain (a type-less notice printed with the mixed day, or a district
    code beside a row without one) the old day is dropped and nothing added.
    """
    if not moves:
        return
    targets = {move.new for move in moves}
    rows: list[tuple[datetime.date, str, str]] = []
    for when, kind, group in document.rows:
        found: list[datetime.date | None] = []
        for move in moves:
            # (A mixed day that is some move's target was moved there already.)
            if move.old != when or (kind == MIXED and when in targets):
                continue
            if move.kinds is not None and kind not in move.kinds:
                continue
            codes = _codes_in(group)
            if move.codes and codes and not codes & move.codes:
                continue
            sure = not (move.boxed and kind != MIXED) and (not move.codes or codes)
            found.append(move.new if sure else None)
        if not found:
            rows.append((when, kind, group))
        elif len(set(found)) == 1 and found[0] is not None:
            rows.append((found[0], kind, group))
    document.rows = list(dict.fromkeys(rows))


def _inconsistency(document: Document) -> str | None:
    """Why no district of this document can be given its own days.

    A calendar without districts keeps whatever rows were read. Where it names
    districts, every table row must have been read; every grouped waste type
    (the mixed round included) must name them on all its rows, by complete
    names; and two types either name the same districts or, each having its
    own series ("S1", "Z1"), none in common. A type without districts must be
    one row that says it is everybody's, unless the table itself has no
    districts (only the mixed day differs by area).
    """

    # One district written two ways ("(utcajegyzék a hátoldalon" without its
    # bracket, "belterület (Gyálarét)" and "(Gyálarét) belterület") is one name.
    def words(name: str) -> tuple[str, ...]:
        return tuple(sorted(_loose(name).split()))

    spelling: dict[tuple[str, ...], str] = {}
    for _when, _kind, group in document.rows:
        best = spelling.get(words(group), group)
        spelling[words(group)] = max(best, group, key=lambda name: (len(name), name))
    document.rows = [
        (when, kind, spelling[words(group)]) for when, kind, group in document.rows
    ]
    groups: dict[str, set[str]] = {}
    for _when, kind, group in document.rows:
        groups.setdefault(kind, set()).add(group)
    named = {kind: names for kind, names in groups.items() if names != {""}}
    if document.dropped and (named or document.mixed_by_district):
        return "a waste type's row is split by street or could not be read"
    if not named:
        return None
    if any("" in names for names in named.values()):
        return "a waste type has rows with and without a district"
    # Lists that overlap in part are two sets of names a household picks from;
    # that is only safe where every name was read whole.
    if document.unbounded and any(
        a != b and a & b for a, b in combinations(named.values(), 2)
    ):
        return "the waste types' districts only partly agree"
    if not all(_is_clean_name(name) for names in named.values() for name in names):
        return "a district's name could not be read completely"
    table_districts = any(kind != MIXED for kind in named)
    for kind in groups.keys() - named.keys():
        if kind != MIXED and table_districts and kind not in document.everyone:
            return f"the {kind} row does not say which districts it is for"
    return None


# "01.01. – 03.31", the season a dated mixed-waste row is for.
_PERIOD_SPAN = re.compile(r"(\d\d)\.\s?(\d\d)\.?\s*[–-]\s*(\d\d)\.\s?(\d\d)")


def _period_mixed(
    layout: PdfWordLayout, borders: Sequence[PdfVector], year: int
) -> list[tuple[datetime.date, str, str]]:
    """Harkány: the town's mixed-waste dates printed by season, all or nothing.

    A "Szállítás időszaka" table with one row per season, "Kommunális hétfő –
    csütörtök 04.01. – 09.30.", and its dates under the months. The seasons
    must make up the year, and each row's dates be that season's, on the named
    weekdays, with at most two of those days left out.
    """
    pages = {w.page for w in layout.words if w.text.strip() == "időszaka"}
    if len(pages) != 1:
        return []
    page = pages.pop()
    words = [w for w in layout.words if w.page == page and w.text.strip()]
    head = next(w for w in words if w.text.strip() == "időszaka")
    ruled = [v for v in borders if v.page == page]
    names = recurrence.month_names("hu")
    months: dict[int, float] = {}
    for word in sorted(words, key=lambda w: abs(w.y - head.y)):
        if word.text.strip().lower() in names and abs(word.y - head.y) < 25:
            months.setdefault(names.index(word.text.strip().lower()) + 1, word.x)
    if len(months) != 12:
        return []
    data_left = months[1] - (months[2] - months[1]) / 2
    seasons: list[tuple[datetime.date, datetime.date]] = []
    found: list[tuple[datetime.date, str, str]] = []
    for label in words:
        if (
            label.y >= head.y
            or abs(label.x - head.x) > 30
            or label.text.strip() != "Kommunális"
        ):
            continue
        band = _ruled_band(label, ruled, data_left)
        if band is None:
            return []
        row = [w for w in words if band[0] < w.y < band[1]]
        said = " ".join(
            w.text.strip()
            for w in sorted(row, key=lambda w: (-w.y, w.x))
            if abs(w.x - head.x) <= 30
        )
        span = _PERIOD_SPAN.search(said)
        days = _weekdays_in(said[: span.start()]) if span else frozenset()
        if not span or not days:
            return []
        dates: list[datetime.date] = []
        try:
            first = datetime.date(year, int(span[1]), int(span[2]))
            last = datetime.date(year, int(span[3]), int(span[4]))
            for word in (w for w in row if w.x > data_left):
                if not re.fullmatch(r"[\d\s,.]+", word.text):
                    return []
                month = min(months, key=lambda m: abs(months[m] - word.x))
                dates += [
                    datetime.date(year, month, int(day))
                    for day in re.findall(r"\d+", word.text)
                ]
        except ValueError:
            return []
        expected = set().union(*(_weekly(day, first, last) for day in days))
        if not set(dates) <= expected or len(expected - set(dates)) > 2:
            return []
        seasons.append((first, last))
        found += [(when, MIXED, "") for when in sorted(set(dates))]
    seasons.sort()
    if (
        not seasons
        or seasons[0][0] != datetime.date(year, 1, 1)
        or seasons[-1][1] != datetime.date(year, 12, 31)
        or any(b[0] - a[1] != datetime.timedelta(days=1) for a, b in pairwise(seasons))
    ):
        return []
    return found


# Tapolca's recyclables row: two collection systems, one with dates.
_TWO_SYSTEMS = re.compile(
    r"Kiskukás rendszerben:\s*MINDEN HÓNAP ELSŐ ÉS HARMADIK\s+"
    rf"(?P<day>{_DAY_NAME})\s*;\s*Szigetes rendszerben",
    re.IGNORECASE,
)
# The name its households choose ("Kiskukás rendszerben: …").
_SMALL_BINS = "Kiskukás rendszer"


def _small_bin_rows(text: str, document: Document) -> list:
    """Tapolca: the first and third such weekday of every month, small bins.

    The island system beside it prints only how often a week its containers
    are emptied, so it has no dates.
    """
    match = _TWO_SYSTEMS.search(text)
    if not match or document.since:
        return []
    weekday = _weekday_of(match["day"])
    days = []
    for month in range(1, 13):
        start = datetime.date(document.year, month, 1)
        first = start + datetime.timedelta((weekday - start.weekday()) % 7)
        days += [first, first + datetime.timedelta(14)]
    document.optional_area = True
    return [(_marked(when), SELECTIVE, _SMALL_BINS) for when in days]


# ---- Public holidays --------------------------------------------------------


class _Generated(datetime.date):
    """A public holiday that only follows from a weekday, not a printed date."""


def _holidays(year: int) -> set[datetime.date]:
    """Hungary's public holidays of a year."""
    a, b, c = year % 19, year // 100, year % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    r = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * r) // 451
    month, day = divmod(h + r - 7 * m + 114, 31)
    easter = datetime.date(year, month, day + 1)
    fixed = ((1, 1), (3, 15), (5, 1), (8, 20), (10, 23), (11, 1), (12, 25), (12, 26))
    return {datetime.date(year, m, d) for m, d in fixed} | {
        easter + datetime.timedelta(n) for n in (-2, 1, 50)
    }


def _marked(day: datetime.date) -> datetime.date:
    """``day`` as a generated date, told apart where it is a public holiday."""
    kind = _Generated if day in _holidays(day.year) else datetime.date
    return kind(day.year, day.month, day.day)


# Gödöllő 2026: "SZERDA / Társasházak: HÉTFŐ, PÉNTEK".
_HOUSES_AND_FLATS = re.compile(
    rf"\s*(?P<houses>{_DAY_NAME})\s+Társasházak\s*:\s*{_DAY_NAME}"
    rf"(?:\s*(?:,|és)\s*{_DAY_NAME})+\s*",
    re.IGNORECASE,
)


def _house_rows(text: str, document: Document) -> list[tuple[datetime.date, str, str]]:
    match = _MIXED_DAY.search(text)
    if not match or any(kind == MIXED for _when, kind, _group in document.rows):
        return []
    note = _MIXED_DAY_END.split(match[1], maxsplit=1)[0]
    said = _HOUSES_AND_FLATS.fullmatch(note)
    if not said:
        return []
    days = _weekly(_weekday_of(said["houses"]), document.first, document.last)
    return [(when, MIXED, "") for when in sorted(days)]


# What tells "X, Y" is a move of X: a word between them, or the "to Saturday"
# after Y ("újév csütörtök, 01.03. szombatra", "01.02-án szombaton").
_MOVED_BETWEEN = re.compile(
    rf"helyett|áthelyez|áttéve|{_DAY_NAME}(?:ról|ről)|^\.?-r[óő]l\b", re.IGNORECASE
)
_MOVED_AFTER = re.compile(
    rf"\.?\s*-?(?:án|én|ra|re)?\.?,?\s*{_DAY_NAME}(?:ra|re|on|en|ön|án|én)\b",
    re.IGNORECASE,
)
_BRACKET_AFTER = re.compile(r"[^()\d•;]{0,30}\(([^()]{0,90})\)")
_NOT_MOVED = re.compile(r"[•;]|Kérjük|nem lesz|lesz gyűjtés", re.IGNORECASE)


def _holiday_moves(flat: str, year: int) -> list[_Move]:
    """The moves a text prints from a holiday of its year or the next New Year.

    A calendar of one year also says what happens on the following 1 January.
    Moves of blocks of flats only are left out.
    """
    dates = [
        (match.start(), match.end(), day)
        for match in re.finditer(_DATE, flat, re.IGNORECASE)
        if (day := _spelled_date(match[0], year)) is not None
    ]
    following = datetime.date(year + 1, 1, 1)
    days = _holidays(year) | {following}
    moves = []
    for (start, end, old), (new_start, new_end, new) in pairwise(dates):
        between = flat[end:new_start]
        if len(between) > 75 or _NOT_MOVED.search(between):
            continue
        if not (_MOVED_BETWEEN.search(between) or _MOVED_AFTER.match(flat, new_end)):
            continue
        # "január 1." without a year, in December's notes: the next one.
        if (old.month, old.day) == (1, 1) and not flat[start:end].startswith("20"):
            if new.month == 12:
                old = following
        target = _plausible(old, new)
        if old not in days or target is None:
            continue
        kinds, codes, boxed, flats = _scope(flat, start, new_start, new_end)
        # "..., csütörtökre (Kommunális és szelektív hulladék, K5)": what is
        # moved, further on than _scope looks.
        bracket = _BRACKET_AFTER.match(flat, new_end)
        if bracket:
            kinds = _kinds_in(bracket[1]) or kinds
            codes = _codes_in(bracket[1]) or codes
            flats = flats or bool(_FOR_FLATS.search(bracket[1]))
            boxed = boxed and kinds is None
        if not flats:
            moves.append(_Move(old, target, kinds, codes, boxed))
    return moves


# "a hulladékszállítás ünnepnapokra ... tekintet nélkül, a megszokott módon".
_USUAL_HOLIDAYS = re.compile(
    r"ünnepnapokra, munkaszünet\w* napokra tekintet nélkül, a megszokott módon"
    r"|ha a gyűjtés napja ünnepnapra esik, akkor a szolgáltatást az ünnepnapon",
    re.IGNORECASE,
)
# "2027. január 1-jén (péntek) is van gyűjtés: vegyes (társasházak), szelektív."
_NEW_YEAR_ON = re.compile(
    r"kivéve újév napját: ennek gyűjtése január (?P<new>[2-9])-[áé]n"
    rf" \((?P<day>{_DAY_NAME})\w*\) lesz",
    re.IGNORECASE,
)
_USUAL_NEW_YEAR = re.compile(
    r"(?P<year>20\d\d)\. január 1-jén (?:\([^)]*\) )?is van gyűjtés:"
    r"(?P<what>(?:[^.()]|\([^)]*\))+)\.",
    re.IGNORECASE,
)
# "Tehát az év első gyűjtési napja 2026.01.01 csütörtök."
_FIRST_DAY = re.compile(
    r"év első gyűjtési napja (?P<year>20\d\d)\.\s?01\.\s?01", re.IGNORECASE
)


def _as_usual(flat: str, year: int) -> list[tuple[frozenset[str] | None, str, bool]]:
    """What a text says is collected on a holiday like on any other day."""
    found: list[tuple[frozenset[str] | None, str, bool]] = []
    if _USUAL_HOLIDAYS.search(flat):
        found.append((None, "", False))
    for match in _USUAL_NEW_YEAR.finditer(flat):
        if int(match["year"]) != year:
            continue
        for part in re.split(r",(?![^()]*\))", match["what"]):
            said = re.fullmatch(r"\s*(\w+)\s*(?:\(([^)]*)\))?\s*", part)
            kinds = _kinds_in(said[1]) if said else None
            if said and kinds:
                found.append((kinds, said[2] or "", True))
    first = _FIRST_DAY.search(flat)
    if first and int(first["year"]) == year:
        found.append((frozenset({MIXED}), "", True))
    return found


def usual_new_year(text: str, year: int) -> bool:
    """Whether a text says ``year``'s 1 January is collected as usual."""
    said = _as_usual(re.sub(r"\s+", " ", text), year)
    return any(kinds is None or MIXED in kinds for kinds, _words, _new in said)


def _collected_as_usual(
    document: Document, when: datetime.date, kind: str, group: str
) -> bool:
    new_year = (when.month, when.day) == (1, 1)
    for kinds, words, only_new_year in document.as_usual:
        if when.year != document.year or (only_new_year and not new_year):
            continue
        if kinds is not None and kind not in kinds:
            continue
        # "(Tihanyi Kálmán körzet)": that district's only.
        wanted = [w for w in _loose(words).split() if w != "korzet"]
        if all(word[:8] in _loose(group) for word in wanted):
            return True
    return False


def settle_holidays(
    documents: Sequence[Document],
    rows: Sequence[list[tuple[datetime.date, str, str]]],
    notices: Sequence[tuple[int, str]] = (),
) -> list[list[tuple[datetime.date, str, str]]]:
    """Each calendar's rows with the holidays put right.

    A day that only follows from a weekday is moved as any of the documents
    says ("2027.01.01 helyett 2026.12.31" stands in either year's calendar or
    in a change notice); a change notice (``(year, text)`` in ``notices``)
    counts before the holiday's own year's calendar, and that before another
    year's. Moves that disagree give nothing. 1 January is left out where no
    document says what happens on it. Printed dates stay as printed.
    """
    said = [(2, move) for year, text in notices for move in _holiday_moves(text, year)]
    said += [
        (int(move.old.year == document.year), move)
        for document in documents
        for move in document.holiday_moves
    ]
    result = [list(own) for own in rows]
    series = {(kind, group) for own in result for _when, kind, group in own}
    for old in sorted({move.old for _rank, move in said}):
        week = datetime.timedelta(7)
        for kind, group in sorted(series):
            codes = _codes_in(group)
            relevant = [
                (rank, move)
                for rank, move in said
                if move.old == old
                and (move.kinds is None or kind in move.kinds)
                and (not move.codes or not codes or move.codes & codes)
                and (not move.boxed or move.kinds is not None or kind == MIXED)
            ]
            if not relevant:
                continue
            best = max(rank for rank, _move in relevant)
            chosen = [move for rank, move in relevant if rank == best]
            targets = {move.new for move in chosen}
            # A district code beside a row without one: whose is not told.
            sure = len(targets) == 1 and all(codes or not m.codes for m in chosen)
            target = chosen[0].new if sure else None
            had = False
            for own in result:
                gone = [
                    row
                    for row in own
                    if isinstance(row[0], _Generated) and row == (old, kind, group)
                ]
                if gone:
                    had = True
                    own[:] = [row for row in own if row not in gone]
                    if target:
                        own.append((target, kind, group))
            if had or target is None or (old.month, old.day) != (1, 1):
                continue
            # Its year is not read, or the day was dropped on the way: only a
            # district named, or a weekly mixed round that must have had it.
            named = bool(codes) and any(
                m.codes & codes and (m.kinds is not None or kind == MIXED)
                for m in chosen
            )
            for own in result:
                days = {d for d, k, g in own if k == kind and g == group}
                if not days:
                    continue
                usual = Counter(d.weekday() for d in days).most_common(1)[0][0]
                weekly = (old - week in days) or (old + week in days)
                if named or (kind == MIXED and weekly and usual == old.weekday()):
                    own.append((target, kind, group))
                    break
    for document, own in zip(documents, result, strict=True):
        own[:] = [
            (datetime.date(when.year, when.month, when.day), kind, group)
            for when, kind, group in own
            if not isinstance(when, _Generated)
            or (when.month, when.day) != (1, 1)
            or _collected_as_usual(document, when, kind, group)
        ]
    return result


def _district_days(
    since: datetime.date,
    days: Sequence[tuple[str, int]],
    districts: AbstractSet[str],
) -> list[tuple[datetime.date, str, str]]:
    """Weekly mixed days a change notice states for districts the year knows."""
    last = datetime.date(since.year, 12, 31)
    return [
        (when, MIXED, group)
        for group, weekday in days
        if group in districts
        for when in sorted(_weekly(weekday, since, last))
    ]


def _notice_document(notice: Notice, settlement: str) -> Document:
    """A change notice's own dates, standing in for an unreadable calendar."""
    year = notice.since.year
    document = Document(
        year,
        notice.since,
        datetime.date(year, 12, 31),
        since=notice.since,
        name=settlement,
    )
    districts = {code for code, _day in notice.weekdays}
    document.rows = [
        *notice.printed,
        *_district_days(notice.since, notice.weekdays, districts),
    ]
    return document


# Jászapáti, Jászárokszállás: "A zöld hulladék gyűjtés esetén a ... területét
# két napra bontva szedjük: az első nap a Hétfő, Keddi járatok, második nap a
# Szerda, Csütörtök, Pénteki": a green cell "08-09" is two days, one per half
# of the mixed-waste routes.
_GREEN_SPLIT = re.compile(r"két\s*napra\s+bontva", re.IGNORECASE)
_GREEN_ROUTES = re.compile(
    r"zöld hulladék\w*\s+gyűjtés\s+esetén.{0,80}?két\s*napra\s+bontva.{0,60}?"
    r"első nap\s*:?\s*(?:a\s+)?Hétfő,\s*Keddi\b.{0,80}?"
    r"Második\s*nap(?:\s+pedig)?.{0,80}?Szerda,\s*Csütörtök,\s*Péntek",
    re.IGNORECASE | re.DOTALL,
)
# Heads the calendar's own list of the mixed-waste routes, drawn as a form.
_ROUTE_PAGE = "járatok utcáinak listája"


def _green_windows(
    cells: Mapping[int, str], year: int
) -> tuple[list[datetime.date], list[tuple[datetime.date, datetime.date]]] | None:
    """(days for everybody, two-day windows) of a split green row.

    A window is two days that follow each other, or a Saturday and the next
    Tuesday around a Monday holiday ("15;18"); it may run into the next month.
    January and February's single days are the Christmas trees'. ``None``
    unless every number of the twelve cells is accounted for.
    """
    if set(cells) != set(range(1, 13)):
        return None
    singles: list[datetime.date] = []
    days: list[datetime.date] = []
    for month, text in sorted(cells.items()):
        if re.sub(r"Fenyőfa|[\d\s,;.–-]", "", text):
            return None
        try:
            found = [
                datetime.date(year, month, int(n)) for n in re.findall(r"\d+", text)
            ]
        except ValueError:
            return None
        if month <= 2 and len(found) == 1:
            singles += found
        else:
            days += found
    if not days or len(days) % 2 or days != sorted(set(days)):
        return None
    windows = list(zip(days[::2], days[1::2], strict=True))
    for first, second in windows:
        gap = (second - first).days
        if not (gap == 1 or (gap == 3 and first.weekday() == 5)):
            return None
    return singles, windows


def _split_green(text: str, document: Document, note: str) -> None:
    """Keep a split green row's days of the asked street's half only.

    ``note`` is the list's text beside its table. Where either says the green
    round is split, the table's days are replaced: the days for everybody, and
    the street's half where its mixed-waste weekday is known.
    """
    said = [x for x in (text, note) if _GREEN_SPLIT.search(x)]
    if not said:
        return
    document.rows = [row for row in document.rows if row[1] != GREEN]
    read = _green_windows(document.green_cells, document.year)
    if read is None:
        return
    days, windows = read
    half = None
    if document.route_days and any(_GREEN_ROUTES.search(x) for x in said):
        if document.route_days <= {0, 1}:
            half = 0
        elif document.route_days <= {2, 3, 4}:
            half = 1
    if half is not None:
        days = days + [window[half] for window in windows]
    document.rows += [(when, GREEN, "") for when in sorted(days)]


# Eger: street lists by weekday for family houses (selective and green), blocks
# of flats (selective; green follows the family houses' list) and everybody's
# mixed waste. The tables print all the weekdays' rounds together.
_ZONE_HOUSES = "családi házas"
_ZONE_FLATS = "társasházas"
_WEEKDAY_HEAD = re.compile(
    r"A\s+(?P<kind>szelektív,\s*a zöld|szelektív|kommunális)\s+hulladékok\s+"
    r"közterületi,\s*(?P<day>HÉTFŐI|KEDDI|SZERDAI|CSÜTÖRTÖKI|PÉNTEKI)\s+"
    r"gyűjtési\s+listája(?:\s+a\s+(?P<zone>CSALÁDI|TÁRSAS)\s+házas\s+övezetre\s+"
    r"vonatkozóan)?\s*:"
)
_WEEKDAY_END = re.compile(
    r"TÁRSAS\s+házakra\s+vonatkozó|Szolgáltató\s+elérhetősége|E-mail:"
)
_FLATS_GREEN = re.compile(
    r"zöld hulladékok elszállítása társasházak esetén a meghirdetett családi "
    r"házas övezetek közterületi listája alapján"
)
_HEAD_DAYS = ("HÉTFŐI", "KEDDI", "SZERDAI", "CSÜTÖRTÖKI", "PÉNTEKI")
# Type words that set one street apart from another ("Dobó tér", "Dobó u.").
_OWN_KINDS = frozenset("ter tere koz sor udvar setany dulo".split())


class _DayStreet(NamedTuple):
    """One item of a weekday list: the name's words and its own type word."""

    printed: str
    words: tuple[str, ...]
    kind: str | None
    partial: bool


def _day_street(item: str) -> _DayStreet | None:
    """A street as listed or typed, ``None`` if it does not read as a name."""
    # "Dr. Sándor I. u. - Zalár útra van húzva": a remark.
    name, dash, _remark = item.strip(" .;").partition(" - ")
    name = name.strip(" .;")
    words = _words_of(name)
    if words[:1] == ["dr"]:
        words = words[1:]
    if not words or len(words) > 6 or len(name) > 45:
        return None
    end = next(
        (
            i
            for i, w in enumerate(words)
            if i and (w in _OWN_KINDS or w in ("utca", "ut", "utja"))
        ),
        None,
    )
    kind = None
    rest: list[str] = []
    if end is not None:
        if words[end] in _OWN_KINDS:
            kind = "ter" if words[end] == "tere" else words[end]
        words, rest = words[:end], words[end + 1 :]
    partial = bool(dash) or bool(rest and rest != ["egesz"])
    return _DayStreet(name, tuple(words), kind, partial)


def _same_street(one: _DayStreet, other: _DayStreet, loose: bool) -> bool:
    """Whether two items may mean one street.

    Initials and left-out further names match; with ``loose`` also spellings a
    letter apart ("Dayka", "Dajka").
    """
    if one.kind != other.kind:
        return False
    if "".join(one.words) == "".join(other.words):
        return True

    def same(a: str, b: str) -> bool:
        return _same_word(a, b) or (
            loose and min(len(a), len(b)) >= 5 and _one_letter_off(a, b)
        )

    short, long = sorted((one.words, other.words), key=len)
    if not (
        short[0] == long[0]
        or (loose and len(short[0]) >= 5 and _one_letter_off(short[0], long[0]))
    ):
        return False
    rest = iter(long[1:])
    return all(any(same(w, x) for x in rest) for w in short[1:])


def _weekday_zone_lists(
    layout: PdfWordLayout,
) -> dict[str, list[tuple[int, _DayStreet]]] | None:
    """{"houses", "flats", "mixed": [(weekday, street)]} of Eger's lists.

    ``None`` unless the five family-house lists, the two of the flats and the
    five mixed-waste lists all read whole.
    """
    found: dict[str, list[tuple[int, _DayStreet]]] = {}
    heads: Counter[str] = Counter()
    for page in sorted({line.page for line in layout.lines}):
        here = sorted((x for x in layout.lines if x.page == page), key=lambda x: -x.y)
        text = " ".join(x.text for x in here)
        marks = list(_WEEKDAY_HEAD.finditer(text))
        for index, head in enumerate(marks):
            end = marks[index + 1].start() if index + 1 < len(marks) else len(text)
            block = _WEEKDAY_END.split(text[head.end() : end])[0]
            if head["kind"] == "kommunális":
                which = "mixed"
            elif head["zone"] == "CSALÁDI" and "zöld" in head["kind"]:
                which = "houses"
            elif head["zone"] == "TÁRSAS" and "zöld" not in head["kind"]:
                which = "flats"
            else:
                return None
            heads[which] += 1
            day = _HEAD_DAYS.index(head["day"])
            for item in block.split(","):
                if not item.strip(" ."):
                    continue
                street = _day_street(item)
                if street is None:
                    return None
                found.setdefault(which, []).append((day, street))
    if heads != Counter(houses=5, flats=2, mixed=5):
        return None
    return found


def _weekday_dates(
    pool: AbstractSet[datetime.date], listed: AbstractSet[int], step: int
) -> dict[int, list[datetime.date]]:
    """{weekday: printed days}, empty unless every day is one round's.

    Every date must fall on a listed weekday, every weekday have the same
    number of dates and its own be ``step`` days (or a multiple) apart.
    """
    series = {day: sorted(d for d in pool if d.weekday() == day) for day in listed}
    if (
        sum(map(len, series.values())) != len(pool)
        or len({len(days) for days in series.values()}) != 1
        or any(
            len(days) < 6 or any((b - a).days % step for a, b in pairwise(days))
            for days in series.values()
        )
    ):
        return {}
    return series


def _zone_pools(
    layout: PdfWordLayout, document: Document, settlement: set[str]
) -> dict[str, dict[str, set[datetime.date]]]:
    """The printed days of the family houses' table and of the flats' one."""
    found: dict[str, dict[str, set[datetime.date]]] = {}
    for page in sorted({word.page for word in layout.words}):
        lines = [x for x in layout.lines if x.page == page]
        # (The street lists below a table are not rows of it.)
        below = max(
            (x.y for x in lines if x.text.startswith(("A szelektív", "A kommunális"))),
            default=float("-inf"),
        )
        words = [w for w in layout.words if w.page == page and w.y > below + 3]
        vectors = [
            v
            for v in layout.vectors
            if v.page == page and 3 < v.y1 - v.y0 < 200 and v.x1 - v.x0 > 3
        ]
        own = Document(document.year, document.first, document.last)
        _read_table(words, vectors, [], own, settlement, set(), {})
        flats = any("TÁRSAS HÁZAS ÖVEZET" in x.text for x in lines)
        for kind, days in own.pooled.items():
            found.setdefault("flats" if flats else "houses", {}).setdefault(
                kind, set()
            ).update(days)
    return found


def _zoned_street(
    layout: PdfWordLayout,
    text: str,
    document: Document,
    settlement: set[str],
    lists: Mapping[str, Sequence[tuple[int, _DayStreet]]],
    street: str,
    zone: str | None,
    moves: Sequence[_Move],
) -> list[tuple[datetime.date, str, str]]:
    """One street's days by Eger's lists; ``zone`` is the kind of house.

    Without a zone the family houses' list is meant; where the flats' list has
    the street on another weekday, its selective days cannot be told.
    """
    chosen = _letters(zone or "")
    if chosen and not chosen.startswith(("csaladi", "tarsas")):
        raise SourceArgumentNotFoundWithSuggestions(
            "district", zone, [_ZONE_HOUSES, _ZONE_FLATS]
        )
    everything = [item for items in lists.values() for _day, item in items]
    typed = _day_street(street)
    matched = []
    if typed:
        matched = [e for e in everything if _same_street(typed, e, False)]
        # A name typed without "tér" or "köz" that only such a street has.
        if not matched and typed.kind is None:
            kinds = {
                e.kind
                for e in everything
                if _same_street(typed._replace(kind=e.kind), e, False)
            }
            if len(kinds) == 1:
                typed = typed._replace(kind=kinds.pop())
                matched = [e for e in everything if _same_street(typed, e, False)]
    document.streets = sorted({e.printed for e in everything})
    document.listed = bool(matched)
    if not typed or not matched:
        return []
    spellings = [typed, *matched]
    days: dict[str, frozenset[int] | None] = {}
    for which, items in lists.items():
        own = [
            (day, item)
            for day, item in items
            if any(_same_street(x, item, True) for x in spellings)
        ]
        found = frozenset(day for day, _item in own)
        sure = len(found) == 1 and not any(item.partial for _day, item in own)
        # (None: not listed; empty: listed, but its day cannot be told.)
        days[which] = found if sure else frozenset() if own else None

    pools = _zone_pools(layout, document, settlement)
    houses, flats = days.get("houses"), days.get("flats")
    wanted: list[tuple[str, str, int, frozenset[int] | None]] = []
    if chosen.startswith("tarsas"):
        wanted.append((SELECTIVE, "flats", 7, flats))
    elif chosen or flats is None or flats == houses:
        wanted.append((SELECTIVE, "houses", 14, houses))
    wanted.append((GREEN, "houses", 14, houses))
    if chosen.startswith("tarsas") and not _FLATS_GREEN.search(
        re.sub(r"\s+", " ", text)
    ):
        wanted = wanted[:-1]
    rows: list[tuple[datetime.date, str, str]] = []
    for kind, table, step, weekdays in wanted:
        if not weekdays:
            continue
        series = _weekday_dates(
            pools.get(table, {}).get(kind, set()),
            {day for day, _item in lists[table]},
            step,
        )
        (weekday,) = weekdays
        own_rows = replace(
            document, rows=[(d, kind, "") for d in series.get(weekday, [])]
        )
        _apply_notices(own_rows, moves)
        rows += own_rows.rows
    mixed = days.get("mixed")
    if mixed:
        entry = _Entry(street, mixed, False)
        listed = document.streets, document.listed
        rows += _read_street(
            layout,
            text,
            document,
            settlement,
            street,
            moves,
            table=_TableList([entry], frozenset()),
        )
        document.streets, document.listed = listed
    return rows


# "jan. 1. helyett jan. 5.", "márc. 26."
_SHORT_MONTH = re.compile(
    r"\b(jan|febr?|márc|ápr|máj|jún|júl|aug|szept?|okt|nov|dec)\.\s*(?=\d{1,2}\.)",
    re.IGNORECASE,
)


def _spell_months(text: str) -> str:
    """The text with the shortened month names of its dates written out."""
    names = recurrence.month_names("hu")

    def full(match: re.Match[str]) -> str:
        short = match[1].lower()
        return next(name for name in names if name.startswith(short)) + " "

    return _SHORT_MONTH.sub(full, text)


def read_document(
    layout: PdfWordLayout,
    settlement_param: str,
    street: str | None = None,
    argument: str = "municipality",
    back: PdfWordLayout | None = None,
    house: int | None = None,
    table: _TableList | None = None,
    zone: str | None = None,
    mixed_days: AbstractSet[int] | None = None,
    part: str | None = None,
) -> Document:
    # Ruled borders (stroke-only paths) only tell the cells of a rule in
    # words; everything else reads the filled cells.
    borders = list(layout.vectors)
    ruled_layout = layout
    layout = layout._replace(
        vectors=[v for v in layout.vectors if v.fill_color is not None]
    )
    text = _spell_months("\n".join(line.text for line in layout.lines))
    if part is not None:
        text = _own_part(text, part)[0]
    since = _since(text)
    year = _PDF_YEAR.search(text)
    if not year and since is None:
        raise SourceArgumentException(
            argument,
            "This town's calendar is not supported: the text of its PDF cannot "
            "be read (it names no year).",
        )
    number = since.year if since else 0
    if since is None and year:
        number = _calendar_year(text, int(year[1]))
    title = _PDF_TITLE.search(text)
    # "Szeged (Felsőváros – Fodorkert)": the part in brackets names districts.
    heading = title[1].split("(")[0] if title else ""
    # "Tamási-Fornád" under the settlement "Tamási" is the calendar of one
    # district: such a heading is not another name of the settlement.
    param = _letters(settlement_param)
    if param and param in _letters(heading) and param != _letters(heading):
        heading = ""
    names = [settlement_param, heading]
    settlement = {
        _letters(part)
        for name in names
        for part in [name, *re.split(r"[\s,-]+", name)]
        if _letters(part)
    }
    document = Document(
        number,
        datetime.date(number, 1, 1),
        datetime.date(number, 12, 31),
        since=since,
        name=settlement_param.strip(),
    )
    vocabulary = {_letters(word) for word in text.split()}
    plans = _street_plans(text)
    # (A list whose rows only the ruled borders tell apart.)
    listing = ruled_layout if _DAY_CELLS_PAGE in " ".join(text.split()) else layout
    document.street_list = bool(_street_entries(listing))
    for page in sorted({word.page for word in layout.words}):
        words = [w for w in layout.words if w.page == page]
        vectors = [
            v
            for v in layout.vectors
            if v.page == page and 3 < v.y1 - v.y0 < 200 and v.x1 - v.x0 > 3
        ]
        ruled = [v for v in borders if v.page == page]
        _read_table(words, vectors, ruled, document, settlement, vocabulary, plans)
    # "Szeged (6721)": the postal code of the heading beside the only row
    # says whose calendar this is, not which district's.
    if title:
        heading_codes = set(re.findall(r"\(\s*(\d{4})\s*\)", title[1]))
        document.rows = [
            (when, kind, "" if group.strip("() ") in heading_codes else group)
            for when, kind, group in document.rows
        ]
    # Dél-Kom: a type the town shares is added; a table whose street lists
    # were taken for district names gives way to the lists.
    by_street_rounds, town_rounds = _delkom_rounds(layout, text, number)
    for kind in (SELECTIVE, GREEN):
        table_names = {g for _when, k, g in document.rows if k == kind and g}
        if kind in by_street_rounds and not all(
            len(name) <= 60 and _is_clean_name(name) for name in table_names
        ):
            document.rows = [row for row in document.rows if row[1] != kind]
        if kind in town_rounds and kind not in {k for _when, k, _g in document.rows}:
            document.rows += [(when, kind, "") for when in sorted(town_rounds[kind])]
    document.dated_mixed = {
        group for _when, kind, group in document.rows if kind == MIXED
    }
    document.covers = {when.month for when, _kind, _group in document.rows}
    if since:
        # A notice replaces the schedule to the year's end, read or not.
        document.covers = set(range(since.month, 13))
    document.day_elsewhere = _day_elsewhere(layout, text)
    if since is None:
        ranged = {} if document.street_list else _range_table(layout, number)
        if not document.street_list:
            ranged = ranged or _note_ranges(layout, number)
        document.seasons = _holiday_zones(text, number) or ranged
    if document.own_day:
        document.rows += _own_day_rows(text, document, settlement)
    known = None
    if mixed_days:
        known = {
            "": set().union(
                *(_weekly(d, document.first, document.last) for d in mixed_days)
            )
        }
    _read_mixed(text, document, settlement, known)
    if since is None and not any(kind == MIXED for _w, kind, _g in document.rows):
        dated = _period_mixed(layout, borders, number)
        if dated:
            document.rows += dated
            document.dated_mixed.add("")
    zone_lists = _weekday_zone_lists(layout)
    by_street = (
        street
        and zone_lists is None
        and not any(kind == MIXED for _when, kind, _group in document.rows)
    )
    document.rows += _small_bin_rows(text, document)
    flat = re.sub(r"\s+", " ", text)
    moves = _move_notices(flat, number)
    document.holiday_moves = _holiday_moves(flat, number)
    document.as_usual = _as_usual(flat, number)
    document.house_rows = _house_rows(text, document)
    _apply_notices(document, moves)
    note = ""
    # The calendar's own list of routes goes before any published apart: it is
    # the year's, and one that cannot be read leaves the streets without days.
    if _ROUTE_PAGE in text:
        own = back and _table_list(read_route_page(back), settlement_param, "")
        table = own or None
    elif table:
        note = table.note
    spelled: dict[str, str] = {}
    if street and _PLAN_HEADING.search(text):
        lists = _plan_rounds(text, document.pooled, moves)
        spelled = _spellings({MIXED: _street_entries(listing) or [], **lists}, street)
    if by_street and street:
        # A list of its own only serves a calendar that has none, and only for
        # its year.
        listed = None
        if table and not document.street_list:
            if not table.years or table.years == {document.year}:
                listed = _changed_days(table, document.first)
        document.rows += _read_street(
            listing,
            text,
            document,
            settlement,
            spelled.get(MIXED, street),
            moves,
            back,
            house,
            listed,
        )
    document.headed = bool(_headed_streets(layout, document.rows))
    if street and zone_lists is not None:
        document.rows += _zoned_street(
            layout, text, document, settlement, zone_lists, street, zone, moves
        )
        # (An unclear street is told so, not that the town's days are unread.)
        document.town_wide = False
    elif street:
        document.rows += _read_street_rounds(
            layout, text, document, street, moves, house, spelled
        )
        _street_district(layout, document, street, house)
        if table and table.zones:
            _zone_district(document, table.zones, street, house)
    _split_green(text, document, note)
    if since:
        document.rows = [row for row in document.rows if row[0] >= since]
    # One row per day, type and district, however often the PDF prints it.
    document.rows = list(dict.fromkeys(document.rows))
    document.unsupported = _inconsistency(document)
    if document.unsupported:
        document.rows = []
    return document


def _street_district(
    layout: PdfWordLayout, document: Document, street: str, number: int | None
) -> None:
    """The district a street (and house number) belongs to, by the PDF's lists."""
    groups = {_letters(g): g for _when, _kind, g in document.rows if g}
    headed = _headed_streets(layout, document.rows)
    if headed:
        same = {n: d for n, d in headed.items() if _letters(n) == _letters(street)}
        # A street listed by its parts, all in one district, is that district's.
        same = same or {
            n: d for n, d in headed.items() if _street_name(n) == _letters(street)
        }
        if len(set(same.values())) > 1:
            document.parts = list(same)
        elif same:
            document.listed = True
            document.street_district = groups[_letters(next(iter(same.values())))]
        if same:
            return
    lists: dict[str, list[_Entry]] | None = None
    if headed:
        lists = {label: [] for label in headed.values()}
        for index, label in enumerate(lists):
            for name in (n for n, d in headed.items() if d == label):
                lists[label] += _list_entries([name], frozenset({index})) or []
    elif groups:
        lists = _district_lists(layout)
    if not lists or not all(_letters(label) in groups for label in lists):
        return
    labels = list(lists)
    entries = [entry for found in lists.values() for entry in found]
    document.streets = sorted({*document.streets, *_streets_of(entries)})
    listed, _name, entry, needs = _lookup_street(entries, street, number)
    document.listed |= listed
    document.needs_number |= needs
    if entry and len(entry.days) == 1:
        document.street_district = groups[_letters(labels[next(iter(entry.days))])]


_ZONE_KINDS = {MIXED: "K", SELECTIVE: "SZ", GREEN: "Z"}


def _zone_district(
    document: Document,
    zones: Sequence[ZoneStreet],
    street: str,
    number: int | None,
) -> None:
    """The districts of a street by a list of zone codes, per waste type.

    A zone is taken from its code, or from its weekday where the list only
    gives that: the district whose days fall on it. Where the list gives both,
    they have to agree with the calendar.
    """
    names = []
    for kind, letter in _ZONE_KINDS.items():
        groups: dict[str, Counter[int]] = {}
        for when, k, group in document.rows:
            if k == kind and group:
                groups.setdefault(group, Counter())[when.weekday()] += 1
        listed = [z for z in zones if z.kind == letter]
        if not groups or not listed:
            continue
        labels = list(dict.fromkeys((z.code, z.weekday) for z in listed))
        entries = [
            _Entry(z.name, frozenset({labels.index((z.code, z.weekday))}), z.partial)
            for z in listed
        ]
        found, _name, entry, needs = _lookup_street(
            entries, _bare_name(entries, street), number
        )
        document.streets = sorted({*document.streets, *_streets_of(entries)})
        document.listed |= found
        document.needs_number |= needs
        if entry is None or len(entry.days) != 1:
            continue
        code, weekday = labels[next(iter(entry.days))]
        match = [
            group
            for group, days in groups.items()
            if (code is None or [c[-1] for c in _CODE.findall(group)] == [code])
            and (weekday is None or days.most_common(1)[0][0] == weekday)
        ]
        if len(match) == 1:
            names.append(match[0])
    if names:
        document.street_district = "; ".join(names)


def _tied_days(
    dates: set[datetime.date],
    own: Sequence[tuple[datetime.date, datetime.date | None]],
    others: Sequence[_Move],
) -> set[datetime.date]:
    """A street's days moved by its own notices only.

    A notice elsewhere in the PDF that is not the street's own, or that names
    another new day, may or may not concern it: that day is dropped.
    """
    mine = dict(own)
    for old in [o for o, new in own if (o, None) in own]:
        mine[old] = None
    elsewhere = [m for m in others if m.kinds is None or MIXED in m.kinds]
    result = set(dates)
    for old, new in mine.items():
        if old in dates:
            result.discard(old)
            agreed = all(
                m.new in (None, new) or m.kinds is not None
                for m in elsewhere
                if m.old == old
            )
            if new is not None and agreed:
                result.add(new)
        elif new is None:
            result.discard(old)
    for move in elsewhere:
        if move.old in dates and move.old not in mine and move.new not in dates:
            result.discard(move.old)
    return result


def _since_month(document: Document) -> int:
    return document.since.month if document.since else 1


def _read_street(
    layout: PdfWordLayout,
    text: str,
    document: Document,
    settlement: set[str],
    street: str,
    moves: Sequence[_Move],
    back: PdfWordLayout | None = None,
    number: int | None = None,
    table: _TableList | None = None,
) -> list[tuple[datetime.date, str, str]]:
    """The mixed round of one street, from the PDF's street list.

    ``table`` is a list published apart from the PDF: it only gives a street's
    weekday where the PDF's mixed line prints that weekday too, or, for the
    provider's stated source, where it prints none and points to a route plan.
    """
    entries: list[_Entry] | None
    if table is not None:
        printed = _printed_days(text)
        if not printed and not (table.stated and _refers_to_plan(text)):
            return []
        entries = list(table.entries)
    else:
        entries = _back_streets(back) if back else _street_entries(layout)
    if entries is None:
        return []
    if table is not None and table.exact:
        document.streets = sorted({e.name for e in entries})
        document.listed, entry = _exact_street(entries, street)
        needs = False
    else:
        document.streets = sorted(_streets_of(entries))
        # (A list of bare names: "Adácsi utca" is its "Adácsi".)
        bare = table is not None or _DAY_PAGE in text
        wanted = _bare_name(entries, street) if bare else street
        document.listed, _name, entry, needs = _lookup_street(entries, wanted, number)
    document.needs_number |= needs
    if entry is None:
        return []
    if table is not None:
        entry = _moved_day(entry, text, printed)
    if table is not None and printed and not entry.days <= printed:
        _LOGGER.warning(
            "%s: the street list's day is not one the %s calendar prints, so "
            "no mixed waste dates are given for that year",
            street,
            document.year,
        )
        return []
    flat = re.sub(r"\s+", " ", text)
    # ("A 2026-os gyűjtési napok a 2. héten lépnek érvénybe": last year's
    # days, unknown here, hold until then.)
    week = re.search(r"gyűjtési napok a (\d)\. héten lépnek érvénybe", flat)
    starts = (
        datetime.date.fromisocalendar(document.year, int(week[1]), 1)
        if week
        else datetime.date.min
    )
    # Days the list prints itself need no weekly rule.
    if entry.dates is not None:
        document.dated_mixed.add("")
        document.covers |= set(range(_since_month(document), 13))
        kept = _tied_days(set(entry.dates), (), moves)
        return [(when, MIXED, "") for when in sorted(kept)]
    match = _MIXED_DAY.search(text)
    note = _MIXED_DAY_END.split(match[1], maxsplit=1)[0] if match else ""
    # A list is for the whole year: with a season or a change of day in the
    # PDF it is not the street's rule all along.
    if (
        _SEASONAL.search(re.sub(r"\s+", " ", note))
        or _NEW_DAY.search(flat)
        or _day_change(flat, document.year)
    ):
        return []
    first = max(document.first, starts)
    since = _MIXED_FROM.search(note[:_MIXED_HEAD])
    if since:
        try:
            first = max(first, datetime.date(*(int(p) for p in since.groups())))
        except ValueError:
            return []
    dates: set[datetime.date] = set()
    for weekday in entry.days:
        dates |= _weekly(weekday, first, document.last)
    if entry.moves is not None:
        listed = [
            _Move(old, new, codes=frozenset(codes))
            for old, targets in _listed_moves(flat, document.year).items()
            for new, codes in targets
        ]
        kept = _tied_days(dates, entry.moves, [*moves, *listed])
        kept = {d for d in kept if first <= d <= document.last}
        return [(when, MIXED, "") for when in sorted(kept)]
    if table is not None:
        document.route_days = entry.days
    own = replace(document, rows=[])
    _read_mixed(text, own, settlement, {"": dates})
    _apply_notices(own, moves)
    return [row for row in own.rows if row[0] >= starts]


def _exact_street(entries: Sequence[_Entry], value: str) -> tuple[bool, _Entry | None]:
    """(listed, entry) of the listing printed as ``value``; ``None`` if two differ."""
    wanted = _words_of(value)
    found = [e for e in entries if _words_of(e.name) == wanted]
    if not found or any(e.days != found[0].days for e in found):
        return bool(found), None
    return True, found[0]


def _bare_name(entries: Sequence[_Entry], value: str) -> str:
    """``value`` with or without its street type, as a street list prints it.

    "Ady Endre utca" finds the entry "Ady Endre" where no other listed entry
    is called that, with a street type or without (the parts of one street
    split by house numbers count as one). "Ady Endre" finds "Ady Endre utca"
    only where that is the single entry of the name. Anything else is left as
    it was typed.
    """
    kinds = _STREET_TYPES | _PLACE_KINDS
    words = _words_of(value)
    typed = len(words) > 1 and words[-1] in _STREET_TYPES
    base = words[:-1] if typed else words
    bare: list[_Entry] = []
    with_type: list[_Entry] = []
    for entry in entries:
        name = _words_of(entry.plain or entry.name)
        if name == base:
            bare.append(entry)
        elif name[: len(base)] == base and len(name) > len(base):
            if name[len(base)] in kinds:
                with_type.append(entry)
    if typed:
        if not bare or with_type:
            return value
        if len(bare) > 1 and any(e.houses is None for e in bare):
            return value
        return bare[0].plain or bare[0].name
    if not bare and len(with_type) == 1:
        return with_type[0].plain or with_type[0].name
    return value


# "(VÁLTOZÁS! A HÉTFŐI GYŰJTÉST, PÉNTEKEN VÉGEZZÜK)": one weekday's round is
# now collected on another.
_DAY_MOVED = re.compile(
    rf"\bA\s+(?P<old>{_DAY_NAME})i\s+gyűjtést,?\s+(?P<new>{_DAY_NAME})"
    r"(?:en|ön|n)\s+végezzük",
    re.IGNORECASE,
)


def _moved_day(entry: _Entry, text: str, printed: frozenset[int]) -> _Entry:
    """A listed day the calendar's mixed line says is now another one."""
    match = _MIXED_DAY.search(text)
    note = _MIXED_DAY_END.split(match[1], maxsplit=1)[0] if match else ""
    moved = _DAY_MOVED.search(re.sub(r"\s+", " ", note))
    if not moved:
        return entry
    old, new = _weekdays_in(moved["old"]), _weekdays_in(moved["new"])
    if not old <= entry.days or old & printed or not new <= printed:
        return entry
    return entry._replace(days=(entry.days - old) | new)


def _since(text: str) -> datetime.date | None:
    """The day a change notice takes effect (``None`` for an annual calendar)."""
    match = _PDF_SINCE.search(text)
    month = recurrence.month(match[2], "hu") if match else None
    if not match or month is None:
        return None
    try:
        return datetime.date(int(match[1]), month, int(match[3]))
    except ValueError:
        return None


def current_rows(
    document: Document, documents: Sequence[Document]
) -> list[tuple[datetime.date, str, str]]:
    """A calendar's rows that no change notice among ``documents`` replaces.

    From the day a notice takes effect, the rows of the other calendars of
    its year are dropped: the notice prints the schedule from then on.
    """
    cuts = [
        other.since
        for other in documents
        if other is not document
        and other.since is not None
        and other.year == document.year
        and (document.since is None or document.since < other.since)
    ]
    return [row for row in document.rows if not cuts or row[0] < min(cuts)]


def drop_partial_mixed(
    documents: Sequence[Document],
) -> list[list[tuple[datetime.date, str, str]]]:
    """Each calendar's current rows, without partly read years.

    A change notice covers only the end of its year. Where the annual calendar
    of that year gives no day of a waste type because it was not read (its
    days go by street, a row is unreadable, or it gives nothing at all), the
    notice's days of that type are left out too: they would pass for the
    year's.

    Where a district's mixed days are printed dates and one year's calendars
    (the annual one and its change notices) together leave a month their
    tables cover without any, the list is incomplete: it would stop or have a
    hole without saying so. All that district's mixed days of the year are
    then left out. Days expanded from a weekday are not judged.
    """
    rows = [current_rows(document, documents) for document in documents]
    partial: set[tuple[int, str]] = set()
    for year in {document.year for document in documents}:
        same = [i for i, d in enumerate(documents) if d.year == year]
        covered = set().union(*(documents[i].covers for i in same))
        for group in set().union(*(documents[i].dated_mixed for i in same)):
            months = {
                when.month
                for i in same
                for when, kind, name in rows[i]
                if kind == MIXED and name in (group, "")
            }
            if covered - months:
                partial.add((year, group))
    unread: set[tuple[int, str]] = set()
    for year in {document.year for document in documents}:
        of_year = [d for d in documents if d.year == year]
        annual = [d for d in of_year if d.since is None]
        had = {kind for d in annual for _when, kind, _group in d.rows}
        if annual and (not had or any(d.street_list or d.dropped for d in annual)):
            unread |= {
                (year, kind)
                for d in of_year
                for _when, kind, _group in d.rows
                if kind not in had
            }
    for year, kind in sorted(unread):
        _LOGGER.warning(
            "%s %s: only a change notice's days are known, so they are left out",
            year,
            kind,
        )
    disputed = _disputed_new_year(documents, rows)
    return [
        [
            row
            for row in own
            if (row[1] != MIXED or (document.year, row[2]) not in partial)
            and (document.year, row[1]) not in unread
            and (row[0], row[1], _key(row[2])) not in disputed
        ]
        for document, own in zip(documents, rows, strict=True)
    ]


def _disputed_new_year(
    documents: Sequence[Document],
    rows: Sequence[Sequence[tuple[datetime.date, str, str]]],
) -> set[tuple[datetime.date, str, str]]:
    """New-year days two years' calendars print differently.

    Gyöngyös 2026 has "2027.01.02" where its 2027 calendar has 01.01 for the
    same round: which holds cannot be told, so neither is given.
    """
    disputed: set[tuple[datetime.date, str, str]] = set()
    for document, own in zip(documents, rows, strict=True):
        for when, kind, group in own:
            if when.year == document.year:
                continue
            listed = {
                day
                for other, theirs in zip(documents, rows, strict=True)
                if other.year == when.year
                for day, k, g in theirs
                if k == kind and _key(g) == _key(group)
            }
            near = {day for day in listed if abs((day - when).days) <= 3}
            if near and when not in near:
                disputed |= {(day, kind, _key(group)) for day in near | {when}}
    return disputed


def _names_for(
    wanted: str | None,
    rows: list[tuple[datetime.date, str, str]],
    silent: AbstractSet[str],
    kinds_of: dict[str, set[str]],
) -> str | None:
    """The district names that concern one of several calendars.

    A type may be split in one year and not in another (Berettyóújfalu:
    selective by "SZ1", "SZ2" from 2027 only, mixed by "K1".."K5" both years),
    and one setting serves both. A name that is no district here, but is one in
    another calendar only for types this one does not split, is left aside.
    """
    here = {_key(group) for _when, _kind, group in rows if group}
    here |= {_key(group) for group in silent}
    split = {kind for _when, kind, group in rows if group}
    split |= {MIXED} if silent else set()
    if not wanted or not split:
        return wanted
    kept = []
    for part in str(wanted).split(";"):
        key = _key(re.sub(rf"^\s*{MIXED}\s*:", "", part, flags=re.IGNORECASE))
        if key in here or key not in kinds_of or kinds_of[key] & split:
            kept.append(part)
    return ";".join(kept)


def _complete_districts(
    rows: list[tuple[datetime.date, str, str]],
    districts: Mapping[str, AbstractSet[str]],
    argument: str,
    silent: AbstractSet[str],
) -> list[str]:
    """What ``district`` can be given as, each a complete answer.

    A district of its own where its name tells every waste type's; else one
    name per waste type, joined as the parameter takes them ("SZ1; V2"). Empty
    where these are too many to choose from or leave a district out.
    """

    def complete(value: str) -> bool:
        try:
            choose_districts(rows, value, argument, silent)
        except SourceArgumentException:
            return False
        return True

    # ("Lakótelep Panel" of one table is "Lakótelep (panel)" of another.)
    spelled = {_key(name): name for name in sorted(set().union(*districts.values()))}
    single = [name for name in spelled.values() if complete(name)]
    kinds = sorted(districts)
    if math.prod(len(districts[kind]) for kind in kinds) > _MAX_COMBINATIONS:
        return []
    answers = dict.fromkeys(single)
    used = {_key(name) for name in single}
    told: list[set[str]] = []
    # (A district of only some waste types has no name for the others.)
    for names in product(*((None, *sorted(districts[kind])) for kind in kinds)):
        given = [(k, n) for k, n in zip(kinds, names, strict=True) if n is not None]
        named = {_key(name) for _kind, name in given}
        if len(named) < 2 or named & {_key(name) for name in single} or named in told:
            continue
        value = "; ".join(dict.fromkeys(spelled[_key(name)] for _kind, name in given))
        if not complete(value):
            # The mixed area may have to be named as such.
            value = "; ".join(
                dict.fromkeys(
                    f"{MIXED}: {name}" if kind == MIXED else spelled[_key(name)]
                    for kind, name in given
                )
            )
        if complete(value):
            answers[value] = None
            used |= named
            told.append(named)
    # A district that is part of no answer must not go missing from the list.
    return list(answers) if used == set(spelled) else []


def choose_districts(
    rows: list[tuple[datetime.date, str, str]],
    wanted: str | None,
    argument: str = "district",
    silent: AbstractSet[str] = frozenset(),
) -> list[tuple[datetime.date, str, str]]:
    """Keep the configured district(s)' rows and the town-wide ones.

    Where the calendar names districts there is no default. A name (";"
    separates several) selects a district only if it is that district's full
    printed name, ignoring case, accents, punctuation and spaces. Every name
    must be a district, and every waste type with districts must be matched by
    exactly one of them, unless its districts are only some of those of a type
    that a name did match: that district then gets no rows of the type. ``silent`` names districts whose mixed round is left
    out: they can be chosen and get no mixed days.

    The mixed round's areas need not be the districts of the other types
    (Szeged 6725: the green "Alsóváros" also holds streets whose mixed days
    differ from the "Alsóváros" area's). So a mixed area that another type
    lists too is not taken from that name while the district chosen for some
    other type is no mixed area: the user says it, by the mixed area's own
    name or as "Vegyes: <name>".
    """
    districts: dict[str, set[str]] = {}
    for _when, kind, group in rows:
        if group:
            districts.setdefault(kind, set()).add(group)
    if silent:
        districts.setdefault(MIXED, set()).update(silent)
    if not districts:
        return list(rows)
    every = sorted(set().union(*districts.values()))
    names: dict[str, str] = {}
    said: set[str] = set()  # names given as "Vegyes: <name>"
    for part in (wanted or "").split(";"):
        mixed = re.match(rf"\s*{MIXED}\s*:", part, re.IGNORECASE)
        name = part[mixed.end() :] if mixed else part
        if _key(name):
            names[_key(name)] = name
            if mixed:
                said.add(_key(name))
    if not names:
        listed = "; ".join(
            f"{kind}: {' / '.join(sorted(groups))}"
            for kind, groups in sorted(districts.items())
        )
        every = _complete_districts(rows, districts, argument, silent) or every
        raise SourceArgumentRequiredWithSuggestions(
            argument,
            "the collection days differ by district; give the full name for each "
            f'waste type, separated by ";" ({listed})',
            every,
        )
    if not names.keys() <= {_key(group) for group in every}:
        raise SourceArgumentNotFoundWithSuggestions(argument, wanted, every)
    chosen: set[tuple[str, str]] = set()
    picked = {
        kind: {_key(group) for group in groups if _key(group) in names}
        for kind, groups in districts.items()
    }
    for kind, groups in sorted(districts.items()):
        matched = sorted(group for group in groups if _key(group) in names)
        # "Vegyes: x" is the mixed area; elsewhere it counts only where no
        # plain name matches the type.
        preferred = [g for g in matched if (_key(g) in said) == (kind == MIXED)]
        matched = preferred or matched
        keys = {_key(group) for group in groups}
        # A name another type lists, where this type's list is a part of that
        # one: the district has no row of this type (no green for the flats).
        if not matched and any(
            picked[other] and keys < {_key(group) for group in every_other}
            for other, every_other in districts.items()
        ):
            continue
        if not matched:
            raise SourceArgumentRequiredWithSuggestions(
                argument,
                f"give your {kind} district's full name too (several names are "
                'separated by ";")',
                sorted(groups),
            )
        if len(matched) > 1:
            # "Alsóváros" (green) beside "Bécsi krt, Moszkvai krt" (mixed
            # only): the name no other type lists is this type's.
            elsewhere = {
                _key(group)
                for other, every_other in districts.items()
                if other != kind
                for group in every_other
            }
            own = [group for group in matched if _key(group) not in elsewhere]
            if len(own) != 1:
                raise SourceArgAmbiguousWithSuggestions(argument, wanted, matched)
            matched = own
        if kind == MIXED and _key(matched[0]) not in said:
            mixed_keys = {_key(group) for group in groups}
            shared = any(
                _key(matched[0]) == _key(group)
                for other, every_other in districts.items()
                if other != MIXED
                for group in every_other
            )
            if shared and any(
                picked[other] - mixed_keys for other in districts if other != MIXED
            ):
                raise SourceArgumentRequiredWithSuggestions(
                    argument,
                    f"the {MIXED} areas are not the other types' districts, so "
                    f"{matched[0]!r} does not tell yours: add your {MIXED} area's "
                    f'full name, or "{MIXED}: {matched[0]}" if it is that area',
                    sorted(groups),
                )
        chosen.add((kind, matched[0]))
    _check_same_places(chosen, districts, argument)
    return [row for row in rows if not row[2] or (row[1], row[2]) in chosen]


def _check_same_places(
    chosen: AbstractSet[tuple[str, str]],
    districts: Mapping[str, AbstractSet[str]],
    argument: str,
) -> None:
    """One place named by two types' districts is chosen for both or neither.

    Sárhida's selective "szűk utcák" are the mixed round's "Szűk utcákban":
    "Sárhida; Szűk utcákban" would be nobody's calendar.
    """
    for _kind, name in chosen:
        forms = {_key(name) + ending for ending in ("ban", "ben")}
        forms |= {_key(name)[:-3]} if _key(name).endswith(("ban", "ben")) else set()
        for other, groups in districts.items():
            same = {group for group in groups if _key(group) in forms}
            if same and not any(k == other and n in same for k, n in chosen):
                raise SourceArgumentRequiredWithSuggestions(
                    argument,
                    f"{name!r} is also a {other} district under another name: "
                    "give both names of one place",
                    sorted(same),
                )


# More answers than this are no help in a list.
_MAX_COMBINATIONS = 200


def _key(name: str) -> str:
    """A district name as compared: no case, accents, punctuation or spaces.

    Nor the "körzet" after a Roman number: BALKOM's "II. körzet KEDD" of one
    year is "II. KEDD" the next.
    """
    return _letters(re.sub(r"\b([IVX]+\.)\s*körzet\b", r"\1", name, flags=re.I))


def current_calendars(
    calendars: Mapping[str, Mapping[int, str]],
    value: object,
    *,
    argument: str = "municipality",
) -> list[str]:
    """The calendar URLs of one settlement from this year on, oldest first.

    For a ``Lookup`` pick that has collected an index page's calendars as
    ``{settlement name: {year: url}}``. The name is matched ignoring case,
    accents and punctuation; a miss raises
    ``SourceArgumentNotFoundWithSuggestions`` listing the settlements. Next
    year's calendar is included as soon as it is published. When nothing is
    current (this year's calendar is not out yet) the newest one is returned.
    """
    by_year = lookups.resolve(
        {name: years for name, years in calendars.items() if years},
        value,
        argument=argument,
        normalize=lookups.normalize_loose,
    )
    this_year = datetime.date.today().year
    current = [by_year[year] for year in sorted(by_year) if year >= this_year]
    return current or [by_year[max(by_year)]]


def _url_year(response: object) -> int | None:
    """The one year the calendar's file name gives, or ``None``."""
    path = urlsplit(str(getattr(response, "url", ""))).path
    years = set(re.findall(r"(?<!\d)20\d\d(?!\d)", unquote(path.split("/")[-1])))
    return int(years.pop()) if len(years) == 1 else None


def _superseded(year: int | None, read: AbstractSet[int]) -> bool:
    """Whether an unreadable calendar of ``year`` may be left out.

    Only when nothing of its year was read (a half-year or a change notice
    must not go missing beside the rest of it) and a later year's calendar
    was. A town's only or latest calendar is never left out.
    """
    return year is not None and year not in read and any(y > year for y in read)


def _zone_list(layout: PdfWordLayout, settlement: str) -> _TableList | None:
    """A district list by zone, ``None`` unless it is one of this town's.

    Its weekdays also serve as an ordinary street list, for a calendar that
    prints the mixed days without naming the districts' rows.
    """
    read = read_zone_list(layout)
    if read is None or _letters(read[0]) != _letters(settlement):
        return None
    zones = read[1]
    entries = [
        _Entry(z.name, frozenset({z.weekday}), z.partial)
        for z in zones
        if z.kind == "K" and z.weekday is not None
    ]
    return _TableList(entries, frozenset(), zones=tuple(zones))


# ---- Street tables with a winter and a summer day ---------------------------

# The contracts of a provider that serves holiday homes in summer only.
_ALL_YEAR = "állandó lakos"
_SUMMER_ONLY = "nyaralótulajdonos"
# "HÉTFŐ, PÉNTEK", "PÉNTEK (télen CSÜTÖRTÖK)": the mixed line's days, those of
# the winter in brackets.
_SEASON_LINE = re.compile(
    rf"\s*(?P<summer>{_DAY_NAME}(?:\s*,\s*{_DAY_NAME})*)"
    rf"(?:\s*\(\s*télen\s+(?P<winter>{_DAY_NAME}(?:\s*,\s*{_DAY_NAME})*)\s*\))?\s*",
    re.IGNORECASE,
)
# The provider announced that from 4 January 2027 streets move from Friday to
# Thursday in these settlements without naming them: in the 2027 calendar a
# street with a Friday in its table may be out of date. Nothing published tells
# when the table has been corrected, so this is limited to that calendar year.
_FRIDAY_MOVED = frozenset({"balatonszepezd", "revfulop", "zanka"})
_FRIDAY_MOVES_ON = datetime.date(2027, 1, 4)


def _summer_contract(value: object, argument: str) -> bool:
    """Whether the contract asked for is a holiday home's (summer only)."""
    if value is None or not str(value).strip():
        return False
    return lookups.resolve(
        {_ALL_YEAR: False, _SUMMER_ONLY: True},
        value,
        argument=argument,
        normalize=lookups.normalize_loose,
    )


def _listed_season(
    streets: Sequence[SeasonStreet], street: str, document: Document
) -> SeasonStreet | None:
    """The asked street's days, ``None`` where the table does not give them."""
    kinds = list(dict.fromkeys((s.winter, s.summer) for s in streets))
    entries = [
        _Entry(
            s.name,
            frozenset({kinds.index((s.winter, s.summer))}),
            s.partial,
        )
        for s in streets
    ]
    document.streets = sorted(_streets_of(entries))
    document.listed, name, entry, _needs = _lookup_street(
        entries, _bare_name(entries, street), None
    )
    if entry is None or len(entry.days) != 1:
        return None
    return SeasonStreet(name, *kinds[next(iter(entry.days))])


def _season_days(
    text: str,
    document: Document,
    street: str | None,
    table: SeasonTables,
    summer_only: bool,
) -> set[datetime.date]:
    """The mixed days of the asked street, or of a town whose streets agree.

    Every weekday used must be one the calendar's mixed line prints for that
    half of the year.
    """
    if table.streets is None or document.year not in table.years:
        return set()
    match = _MIXED_DAY.search(text)
    note = _MIXED_DAY_END.split(match[1], maxsplit=1)[0] if match else ""
    line = _SEASON_LINE.fullmatch(note)
    flat = re.sub(r"\s+", " ", text)
    if not line or _NEW_DAY.search(flat) or _day_change(flat, document.year):
        return set()
    if street:
        found = _listed_season(table.streets, street, document)
    else:
        # (A holiday home does not care what the winter column says.)
        told = {(None if summer_only else s.winter, s.summer) for s in table.streets}
        found = SeasonStreet("", *next(iter(told))) if len(told) == 1 else None
    if found is None or found.summer is None:
        return set()
    summer_days = _weekdays_in(line["summer"])
    winter_days = _weekdays_in(line["winter"] or line["summer"])
    if not found.summer <= summer_days:
        return set()
    year = document.year
    if table.summer:
        first, last = (datetime.date(year, *day) for day in table.summer)
    elif found.winter == found.summer:
        first, last = document.first, document.last
    else:
        return set()
    one = datetime.timedelta(1)
    halves = [(found.summer, first, last)]
    if not summer_only:
        # (An empty or unclear winter cell: not half a year without a word.)
        if found.winter is None or not found.winter <= winter_days:
            return set()
        halves += [
            (found.winter, document.first, first - one),
            (found.winter, last + one, document.last),
        ]
    dates: set[datetime.date] = set()
    for days, start, end in halves:
        for weekday in days:
            dates |= _weekly(weekday, start, end)
    used = frozenset().union(*(days for days, _start, _end in halves))
    if (
        document.year == _FRIDAY_MOVES_ON.year
        and _letters(document.name) in _FRIDAY_MOVED
        and 4 in used
    ):
        kept = {day for day in dates if day < _FRIDAY_MOVES_ON}
        if kept != dates:
            _LOGGER.warning(
                "%s: mixed waste dates from %s are left out, the provider moves "
                "some Friday streets to Thursday without naming them",
                document.name,
                _FRIDAY_MOVES_ON,
            )
        dates = kept
    return dates


def _season_rounds(
    text: str,
    document: Document,
    settlement: str,
    street: str | None,
    table: SeasonTables | None,
    summer_only: bool,
) -> None:
    """Add the street table's mixed round where the calendar tells none.

    For a holiday home every mixed day outside the summer period is dropped,
    and all of them where no period is known.
    """
    if document.unsupported:
        return
    if table and not any(kind == MIXED for _when, kind, _group in document.rows):
        if dates := _season_days(text, document, street, table, summer_only):
            own = replace(document, rows=[])
            _read_mixed(text, own, {_letters(settlement)}, {"": dates})
            flat = re.sub(r"\s+", " ", text)
            _apply_notices(own, _move_notices(flat, document.year))
            document.rows += own.rows
    if summer_only:
        half = table.summer if table else None
        first, last = (
            (datetime.date(document.year, *day) for day in half)
            if half
            else (datetime.date.max, datetime.date.min)
        )
        document.rows = [
            row for row in document.rows if row[1] != MIXED or first <= row[0] <= last
        ]


# "A szelektív-, zöld és lomhulladék szállítási napokról a következő oldalakon
# tájékozódhat!" says nothing of the mixed day.
_OTHER_PAGES = re.compile(r"A szelektív[^!.]*tájékozódhat\s*!")


def _prints_days(layout: PdfWordLayout, parts: Mapping[str, AbstractSet[int]]) -> bool:
    """Whether the calendar still prints exactly the weekdays the source knows."""
    if not parts:
        return False
    match = _MIXED_DAY.search("\n".join(line.text for line in layout.lines))
    note = _MIXED_DAY_END.split(match[1], maxsplit=1)[0] if match else ""
    note = _OTHER_PAGES.sub("", note)
    head = _MIXED_HEAD_END.split(note, maxsplit=1)[0]
    # Weekdays and nothing else: any word beside them says something new.
    only = not re.sub(rf"{_WEEKDAY}|\bés\b|[\s,;–-]", "", head, flags=re.IGNORECASE)
    return only and _weekdays_in(head) == frozenset().union(*parts.values())


class EachCalendar(Parser["list[IcsEvent]"]):
    """``parsers.EachResponse`` for calendars that share a street list.

    Every calendar is read on its own, together with the responses that are
    street lists; see ``EachResponse`` for ``skip_failures_from``.
    """

    def __init__(self, parser: GridCalendarParser, *, skip_failures_from: int) -> None:
        self.parser = parser
        self.skip_failures_from = skip_failures_from

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        responses = response if isinstance(response, (list, tuple)) else [response]
        lists = [item for item in responses if self.parser.is_list(item, source)]
        each = parsers.EachResponse(
            lambda item, source: self.parser([item, *lists], source),
            skip_failures_from=self.skip_failures_from,
        )
        return each([item for item in responses if item not in lists], source)


class GridCalendarParser(Parser["list[IcsEvent]"]):
    """Decode MOHU-template calendar PDF(s) into ``IcsEvent`` records.

    Accepts one response or a list of responses (one PDF per year or
    half-year). Each PDF is read on its own and the events are concatenated.
    A PDF that cannot be read is left out, with a warning, only where a
    calendar of a later year was read and none of its own year; otherwise
    its error is raised. Its year is the one the PDF names, or else the only
    one in its file name.

    Args:
        municipality: name of the source parameter holding the settlement
            (used to tell the settlement's own row from district rows).
        district: name of the optional source parameter selecting district
            rows, or ``None`` when the source has no such parameter.
        street: name of the optional source parameter holding the street, for
            calendars whose days differ by street, or ``None``.
        house_number: name of the optional source parameter holding the house
            number, for streets the PDF splits by it, or ``None``. Only the
            leading digits count ("12/A" is 12).
        min_words: minimum number of words a calendar PDF must contain.
        street_lists: pattern a response's URL matches when it is a street
            list published apart from the calendar (see
            :mod:`~waste_collection_schedule.service.HuStreetTable`), or
            ``None``. A list that cannot be read whole is ignored.
        change_notices: reader of the mid-year change notices among the
            responses (see
            :mod:`~waste_collection_schedule.service.HuChangeNotice`), or
            ``None``. A notice changes the rows of the annual calendar of its
            year and yields none where there is no such calendar.
        contract: name of the optional source parameter holding the contract
            type ("állandó lakos", the default, or "nyaralótulajdonos"), or
            ``None``. Where given, the ``street_lists`` pages are tables with
            a winter and a summer mixed day
            (:func:`~waste_collection_schedule.service.HuStreetTable.read_folded_tables`),
            read with or without a street.
        mixed_days: ``{settlement: {part: weekdays}}`` (Monday is 0) of the
            settlements whose calendar prints several mixed-waste weekdays but
            not whose they are. Not used where the calendar prints any other
            set of weekdays.
        part: name of the optional source parameter naming the part of the
            town for ``mixed_days``; without it the first part's days are given.
        day_changes: ``{settlement: DayChange}`` of the changes of day that
            the ``street_lists`` do not show yet.
        named_parts: read a part's own mixed-waste line ("... nap Dióspuszta:
            PÉNTEK"). Its day is given where ``district`` names that part,
            else the town's.
    """

    def __init__(
        self,
        *,
        municipality: str = "municipality",
        district: str | None = "district",
        street: str | None = None,
        house_number: str | None = None,
        min_words: int = 50,
        street_lists: str | None = None,
        change_notices: ChangeNotices | None = None,
        contract: str | None = None,
        mixed_days: Mapping[str, Mapping[str, AbstractSet[int]]] | None = None,
        part: str | None = None,
        day_changes: Mapping[str, DayChange] | None = None,
        named_parts: bool = False,
    ) -> None:
        self.contract = contract
        self.named_parts = named_parts
        self.part = part
        self.mixed_days = {
            _letters(settlement): parts
            for settlement, parts in (mixed_days or {}).items()
        }
        self.change_notices = change_notices
        self.day_changes = {
            _letters(settlement): change
            for settlement, change in (day_changes or {}).items()
        }
        self.municipality = municipality
        self.district = district
        self.street = street
        self.house_number = house_number
        self.layout = parsers.PdfWordLayoutParser(
            min_words=min_words, include_strokes=True
        )
        # (One day's list of a few streets has fewer words than a calendar.)
        self.list_layout = parsers.PdfWordLayoutParser(include_strokes=True)
        # For a back page drawn as a form, read only where a street needs it.
        self.form = parsers.PdfWordLayoutParser(include_form_text=True)
        # A calendar's page of routes: a form with a ruled table.
        self.route_layout = parsers.PdfWordLayoutParser(
            include_form_text=True, include_strokes=True
        )
        self.street_lists = (
            re.compile(street_lists, re.IGNORECASE) if street_lists else None
        )

    def _part_days(
        self, parts: Mapping[str, AbstractSet[int]], params: Mapping[str, Any]
    ) -> AbstractSet[int] | None:
        wanted = params.get(self.part) if self.part else None
        if not parts:
            return None
        if not wanted:
            return next(iter(parts.values()))
        return lookups.resolve(
            parts,
            wanted,
            argument=self.part or "part",
            normalize=lookups.normalize_loose,
        )

    def parts(self, settlement: object) -> list[str]:
        """The parts of a town whose mixed-waste days differ, for a form."""
        return list(self.mixed_days.get(_letters(str(settlement or "")), {}))

    def streets(self, response: Any, source: BaseSource | None = None) -> list[str]:
        """The streets listed below their districts, for a form."""
        settlement = (source.params if source else {}).get(self.municipality) or ""
        for layout in self.layout(response, source):
            document = read_document(layout, settlement, argument=self.municipality)
            if found := _headed_streets(layout, document.rows):
                return sorted(found, key=lookups.normalize_loose)
        return []

    def is_list(self, response: Any, source: BaseSource | None) -> bool:
        """Whether a response is a street list rather than a calendar.

        Lists are only fetched with a street, so without one none is looked for
        (season tables, see ``contract``, are read without one too).
        """
        return bool(
            self.street_lists
            and self.street
            and source is not None
            and (self.contract or source.params.get(self.street))
            and self.street_lists.search(str(getattr(response, "url", "")))
        )

    def _table(
        self, lists: Sequence[Any], settlement: str, source: BaseSource | None
    ) -> _TableList | None:
        parts = [
            item
            for item in lists
            if re.search(PART_URL, str(getattr(item, "url", "")), re.IGNORECASE)
        ]
        if parts:
            try:
                read = read_part_tables(
                    [
                        (str(item.url), layout)
                        for item in parts
                        for layout in self.list_layout(item, source)
                    ]
                )
                return _table_list(read, settlement, "")
            except Exception as error:
                _LOGGER.warning("The street list could not be read: %s", error)
                return None
        for item in lists:
            try:
                if item.content.startswith(b"PK"):
                    sheet = read_sheet_table(item.content, settlement)
                    table = sheet and _table_list(sheet[:2], settlement, "")
                    if table:
                        return table._replace(note=sheet[2])
                    continue
                if item.content.startswith(b"%PDF"):
                    reads = []
                    for layout in self.layout(item, source):
                        zones = _zone_list(layout, settlement)
                        if zones:
                            return zones
                        lines = [x.text for x in layout.lines]
                        columns = read_column_table(layout)
                        rows = None
                        if not columns:
                            rows = (
                                read_row_table(layout)
                                or read_mark_table(layout)
                                or read_weekday_list(layout)
                            )
                        read = columns or rows or read_day_table(layout)
                        stated = bool(columns or rows)
                        reads.append((read, lines, stated, bool(columns)))
                else:
                    page = (
                        read_html_table(item)
                        or read_search_table(item)
                        or read_script_table(item)
                    )
                    reads = [(page, [], False, False)]
                for read, lines, stated, exact in reads:
                    table = _table_list(
                        read, settlement, "\n".join(lines), stated, exact
                    )
                    if table:
                        return table
            except Exception as error:
                _LOGGER.warning("The street list could not be read: %s", error)
        return None

    def _back(
        self, item: Any, layout: PdfWordLayout, source: BaseSource | None
    ) -> PdfWordLayout | None:
        text = "\n".join(line.text for line in layout.lines)
        match = _MIXED_DAY.search(text)
        if _ROUTE_PAGE in text:
            return self.route_layout(item, source)[0]
        if not match or not _SEE_BACK.search(re.sub(r"\s+", " ", match[1][:120])):
            return None
        return self.form(item, source)[0]

    def __call__(
        self, response: Any, source: BaseSource | None = None
    ) -> list[IcsEvent]:
        params = source.params if source is not None else {}
        wanted = params.get(self.district) if self.district else None
        street = params.get(self.street) if self.street else None
        number = None
        house = params.get(self.house_number) if self.house_number else None
        if house is not None and str(house).strip():
            digits = re.match(r"\s*(\d+)", str(house))
            if not digits:
                raise SourceArgumentException(
                    self.house_number or "house_number",
                    "Give the house number starting with its digits, e.g. '12/A'.",
                )
            number = int(digits[1])
        responses = response if isinstance(response, (list, tuple)) else [response]
        documents: list[Document] = []
        unread: list[tuple[int | None, Exception]] = []
        lists = [item for item in responses if self.is_list(item, source)]
        responses = [item for item in responses if item not in lists]
        notices = []
        if self.change_notices:
            marked = [x for x in responses if self.change_notices.marks(x)]
            responses = [x for x in responses if x not in marked]
            notices = sorted(
                (self.change_notices.read(x, source) for x in marked),
                key=lambda notice: notice.since,
            )
        settlement = params.get(self.municipality) or ""
        parts = self.mixed_days.get(_letters(settlement), {})
        part_days = self._part_days(parts, params)
        table = seasons = None
        summer_only = False
        if self.contract:
            summer_only = _summer_contract(params.get(self.contract), self.contract)
            for item in lists:
                seasons = seasons or read_folded_tables(item, settlement)
        elif street:
            table = self._table(lists, settlement, source)
            if table:
                change = self.day_changes.get(_letters(settlement))
                table = table._replace(change=change)
        named_part = False
        for item in responses:
            try:
                for layout in self.layout(item, source):
                    known = part_days if _prints_days(layout, parts) else None
                    own_part = None
                    district = wanted
                    if self.named_parts:
                        own_part = str(wanted or "")
                        text = "\n".join(line.text for line in layout.lines)
                        if _own_part(text, own_part)[1]:
                            # (It names a part, not a district of the table.)
                            district = None
                            named_part = True
                    document = read_document(
                        layout,
                        settlement,
                        street,
                        self.municipality,
                        self._back(item, layout, source) if street else None,
                        number,
                        table,
                        district,
                        known,
                        own_part,
                    )
                    if self.contract:
                        _season_rounds(
                            "\n".join(line.text for line in layout.lines),
                            document,
                            settlement,
                            street,
                            seasons,
                            summer_only,
                        )
                    documents.append(document)
            except Exception as error:
                unread.append((_url_year(item), error))
        listed = {name for document in documents for name in document.streets}
        if self.street and listed and not any(d.listed for d in documents):
            raise SourceArgumentNotFoundWithSuggestions(
                self.street, street, sorted(listed)
            )
        # A calendar that cannot be read, beside a change notice that prints
        # its own dates: the notice's part of the year is read from it alone.
        from_notice: list[Document] = []
        for notice in notices:
            year = notice.since.year
            of_year = [d for d in documents if d.year == year]
            if notice.printed and all(d.unsupported for d in of_year):
                own = _notice_document(notice, params.get(self.municipality) or "")
                documents = [d for d in documents if d not in of_year] + [own]
                from_notice.append(own)
        kept: list[tuple[Document, list[tuple[datetime.date, str, str]], str | None]]
        kept = []
        for document, rows in zip(
            documents, drop_partial_mixed(documents), strict=True
        ):
            # A source without a district parameter cannot ask for the
            # housing zone: its mixed round stays out, the rest is kept.
            if document.zoned and not self.district:
                rows = [row for row in rows if row[1] != MIXED or not row[2]]
            if "csaladihaz" in _letters(str(wanted or "")):
                rows = rows + document.house_rows
            # (Nor is a part asked of a household that gave none.)
            if document.optional_area and not wanted:
                rows = [row for row in rows if not row[2]]
            for notice in notices:
                if document.since is None and notice.since.year == document.year:
                    had = {g for _when, k, g in rows if k == MIXED}
                    rows = notice.apply(rows)
                    rows += _district_days(notice.since, notice.regrouped, had)
            reason = document.unsupported
            # The street tells the district, where the source has no other way
            # to ask. Without it only what is the same everywhere is given.
            if document.headed and not self.district and self.street:
                if document.parts:
                    raise SourceArgAmbiguousWithSuggestions(
                        self.street, street, document.parts
                    )
                if not document.street_district:
                    rows = [row for row in rows if not row[2]]
            elif not reason and not self.district and any(g for _d, _k, g in rows):
                reason = "the collection days differ by district"
            if not reason and not document.rows and document.town_wide:
                reason = (
                    "it lists the collection days of the whole town, with a "
                    "street plan on a separate page"
                )
            kept.append((document, rows, reason))
        settled = settle_holidays(
            [document for document, _rows, _reason in kept],
            [[] if reason else rows for _document, rows, reason in kept],
            [(notice.since.year, notice.text) for notice in notices],
        )
        kept = [
            (document, rows, reason)
            for (document, _rows, reason), rows in zip(kept, settled, strict=True)
        ]
        read = {
            d.year
            for d, rows, reason in kept
            if rows and not reason and d not in from_notice
        }
        for year, failure in unread:
            if not _superseded(year, read):
                raise failure
            _LOGGER.warning("The %s calendar could not be read: %s", year, failure)
        events: list[IcsEvent] = []
        # The types each district name belongs to in the calendars read.
        kinds_of: dict[str, set[str]] = {}
        for _document, rows, reason in kept:
            for _when, kind, group in rows if not reason else ():
                if group:
                    kinds_of.setdefault(_key(group), set()).add(kind)
        # Two PDFs of one year (halves, a notice) may print the same day.
        seen: set[tuple[datetime.date, str, str]] = set()
        for document, rows, reason in kept:
            if reason:
                if _superseded(document.year, read):
                    _LOGGER.warning(
                        "The %s calendar is not supported: %s", document.year, reason
                    )
                    continue
                raise SourceArgumentException(
                    self.municipality,
                    "This town's district layout is not supported: " + reason + ".",
                )
            chosen = (None if named_part else wanted) or document.street_district
            if not chosen and document.needs_number and any(g for _d, _k, g in rows):
                raise self._number_needed(street)
            for when, kind, group in choose_districts(
                rows,
                _names_for(chosen, rows, document.silent, kinds_of),
                self.district or "district",
                # (Zones cannot be asked for without the parameter.)
                document.silent
                if (self.district or not document.zoned)
                and (wanted or not document.optional_area)
                else set(),
            ):
                if (when, kind, group) not in seen:
                    seen.add((when, kind, group))
                    events.append(IcsEvent(when, kind, None, group or None))
        if street and any(document.needs_number for document in documents):
            if not events:
                raise self._number_needed(street)
            _LOGGER.warning(
                "%s is split by house number: the types that differ by street "
                "are left out until the house number is given",
                street,
            )
        elif (
            self.street
            and not street
            and not events
            and any(d.street_list for d in documents)
        ):
            raise SourceArgumentRequired(
                self.street,
                "the calendar prints its collection days street by street; "
                "give your street as printed in it",
            )
        elif street and not events and any(d.listed for d in documents):
            raise SourceArgumentException(
                self.street or "street",
                f"{street!r} is in the calendar's street list, but its "
                "collection days cannot be told from it (e.g. it is split "
                "between areas).",
            )
        return events

    def _number_needed(self, street: object) -> SourceArgumentException:
        if not self.house_number:
            return SourceArgumentException(
                self.street or "street",
                f"the calendar splits {street!r} by house number, so its days "
                "cannot be told.",
            )
        return SourceArgumentRequired(
            self.house_number,
            f"the calendar splits {street!r} by house number; give yours",
        )
