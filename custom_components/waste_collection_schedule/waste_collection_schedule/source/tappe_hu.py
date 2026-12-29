"""TAPPE Hulladékgazdálkodási, Köztisztasági Kft. (Békéscsaba, Hungary).

TAPPE serves about 150 settlements in Békés and Hajdú-Bihar county. Its pages
carry one calendar search per period ("26T1", "27T1": the two-digit year and a
running number), each announced in the page source as
``var naptar27T1ajax = {"ajaxurl": ..., "nonce": ...}``. Posting
``action=naptar27T1_details&varos=<settlement>`` with that nonce to the ajax
URL answers with one block per district of the settlement: its postal code, a
"Naptár link" to the calendar PDF and the district's name ("Körzet"). The
periods are read from the page, so next year's search is used as soon as it is
there; every period of the current year and later is asked. A search also
lists settlements of the wider region without a calendar link (served by
another provider, or not published yet); those yield no calendar. A search
that does not list the settlement (a 2027 one without a calendar for Derecske,
say) is skipped, and only a settlement no asked search lists is unknown.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`.
A settlement with one calendar per postal code (Gyula: 5700, 5711;
Medgyesbodzás: 5663, 5664) needs the ``postcode`` parameter. A calendar that
prints a row per district needs ``district``: the full printed name, several
separated by ";" where the waste types have their own districts.

Békés, Gyula, Orosháza and Sarkad print most days as rules in words and need
``district`` (Békés and Orosháza: K1..K5; Gyula: Sz1..Sz5, Z1..Z5, K-1..K-5;
Sarkad: Sz1, Sz2, Z1, Z2, K1..K3). Berettyóújfalu needs a selective and a
mixed-waste district ("SZ1; K1"), Békésszentandrás a mixed-waste one (K1..K3). A type that is split in one year only (selective in
Berettyóújfalu: from 2027) has its name left aside for the other year.

The newest calendar has to be readable. An older one that is not is left out by
the parser, with a warning, so it cannot block the newest.

The calendar of Békésszentandrás lists the streets of its mixed-waste
districts, so ``street`` (with ``house_number`` where a street is split, e.g.
"Arany János utca") can be given instead of ``district``. This works once only
calendars with that list are read (2027 on): the 2026 one has none and needs
``district``. A given ``district`` wins over ``street``.

For Békéscsaba, Elek, Füzesgyarmat, Gyula (5700), Kétegyháza, Orosháza,
Sarkad, Szabadkígyós, Szeghalom, Újkígyós and Vésztő the search also links a district list ("Körzet link", dated 2025 or undated),
read by :func:`~waste_collection_schedule.service.HuStreetTable.read_zone_list`
when ``street`` is given: the street's zones pick the calendar's districts (in
Szabadkígyós and Újkígyós, whose calendars print "Monday, Wednesday" only, its
weekday gives the mixed-waste days). Other towns' lists are not used: they
cannot be read completely (Békés: a house range beside almost every name), or
are older than a regrouping (Békésszentandrás, Gyomaendrőd) or than one
town-wide mixed day (Körösladány). A street the list puts in two districts,
names only a stretch of, or spells two ways in different districts ("Dózsa
Gy." and "Dózsa György") is not placed.

Week 53 counts as an odd week for the rules in words ("páratlan heteken"):
the next year's calendars start two weeks after it, with the other parity.

Mid-year change notices (linked as "Naptár link (Novembertől)" etc.) are read
by :mod:`~waste_collection_schedule.service.HuChangeNotice`. A notice replaces
the annual dates of the types it names from the day it takes effect; a type
whose new days it does not tell clearly has no dates from that day. A table of
dates in a notice is used where every day matches its printed weekday (and
alone where the annual calendar cannot be read: Gyomaendrőd 2026, whose dates
then start on 2 November). In Békésszentandrás ``district`` is the number the
notice of 2 November 2026 and the 2027 calendar give: "K2" is collected on
Tuesday and "K3" on Wednesday from that day (before it the 2026 calendar's own
K1..K3 are shown), and "K1", the holiday-home area, has no mixed-waste dates
from then to the end of 2026. The new street lists printed in notices are not
used.

Püspökladány's 2026 calendar has a row per collection weekday: ``district`` is
"Hétfő", "Kedd", "Csütörtök" or "Péntek". It gives no mixed-waste dates there
(the calendar names Thursday and Friday only, which contradicts its rows).

Known gaps: only the first calendar link of a settlement is read. Szarvas is
not supported. The link of
Kardoskút's 2027 calendar is dead.

1 January is left out when the calendar does not say what happens on that day.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import (
    field_terms,
    lookups,
    parsers,
    recurrence,
    retrievers,
)
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import cascading_select, house_number
from waste_collection_schedule.exceptions import (
    Localized,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service.HuChangeNotice import (
    ChangeNotices,
    LinkListRetriever,
    marked_params,
)
from waste_collection_schedule.step_hints import HOUSE_NUMBER_IF_SPLIT, StepHints
from waste_collection_schedule.transformers import ICSTransformer

_HOME_URL = "https://tappe.hu/"

# The district list beside a calendar ("Körzet link").
_ZONE_LIST = re.compile(r"korzet[^/]*\.pdf", re.IGNORECASE)
# Towns whose list reads completely and matches the calendars' districts. The
# others are unreadable, or older than a regrouping (Békésszentandrás,
# Gyomaendrőd) or than a town-wide day (Körösladány).
_LIST_TOWNS = frozenset(
    lookups.normalize_loose(town)
    for town in (
        "Békéscsaba",
        "Elek",
        "Füzesgyarmat",
        "Gyula",
        "Kétegyháza",
        "Orosháza",
        "Sarkad",
        "Szabadkígyós",
        "Szeghalom",
        "Újkígyós",
        "Vésztő",
    )
)

# The settlements of TAPPE's own area, as the 2027 search lists them. The search
# answers ten names at most, so the whole list cannot be read while setting up.
# (The 2026 one also has neighbouring providers' settlements, which still work
# when typed.) Only offered as suggestions: the search itself decides.
_SETTLEMENTS = (
    "Almáskamarás",
    "Bakonszeg",
    "Battonya",
    "Békés",
    "Békéscsaba",
    "Békéssámson",
    "Békésszentandrás",
    "Bélmegyer",
    "Berettyóújfalu",
    "Bihardancsháza",
    "Bihartorda",
    "Biharugra",
    "Bucsa",
    "Csabacsűd",
    "Csabaszabadi",
    "Csanádapáca",
    "Csárdaszállás",
    "Csökmő",
    "Csorvás",
    "Darvas",
    "Dévaványa",
    "Doboz",
    "Dombegyház",
    "Dombiratos",
    "Ecsegfalva",
    "Elek",
    "Furta",
    "Füzesgyarmat",
    "Gádoros",
    "Gerendás",
    "Geszt",
    "Gyomaendrőd",
    "Gyula",
    "Hunya",
    "Kamut",
    "Kardos",
    "Kardoskút",
    "Kaszaper",
    "Kertészsziget",
    "Kétegyháza",
    "Kétsoprony",
    "Kevermes",
    "Kisdombegyház",
    "Komádi",
    "Kondoros",
    "Körösladány",
    "Körösnagyharsány",
    "Körösszakál",
    "Köröstarcsa",
    "Körösújfalu",
    "Kötegyán",
    "Kunágota",
    "Lőkösháza",
    "Magyarbánhegyes",
    "Magyardombegyház",
    "Magyarhomorog",
    "Medgyesbodzás",
    "Medgyesegyháza",
    "Méhkerék",
    "Mezőberény",
    "Mezőgyán",
    "Mezőhegyes",
    "Mezőkovácsháza",
    "Murony",
    "Nagybánhegyes",
    "Nagykamarás",
    "Nagyrábé",
    "Nagyszénás",
    "Okány",
    "Örménykút",
    "Orosháza",
    "Pusztaföldvár",
    "Pusztaottlaka",
    "Sáp",
    "Sarkad",
    "Sarkadkeresztúr",
    "Sárrétudvari",
    "Szabadkígyós",
    "Szarvas",
    "Szeghalom",
    "Szerep",
    "Tarhos",
    "Telekgerendás",
    "Tótkomlós",
    "Újiráz",
    "Újkígyós",
    "Újszalonta",
    "Végegyháza",
    "Vekerd",
    "Vésztő",
    "Zsadány",
    "Zsáka",
)

# var naptar27T1ajax = {"ajaxurl":"https:\/\/tappe.hu\/wp-admin\/admin-ajax.php","nonce":"2681972dbd"};
_PERIOD = re.compile(
    r"var\s+naptar((\d\d)\w*?)ajax\s*=\s*\{\s*\"ajaxurl\"\s*:\s*\"([^\"]+)\"\s*,"
    r"\s*\"nonce\"\s*:\s*\"([^\"]+)\"",
)
_POSTAL_CODE = re.compile(r"irányítószám:\s*(\d{4})")
# "Naptár link (Novembertől):" beside a change notice.
_NOTICE_LABEL = re.compile(r"\((\w+?)-?t[őóo]l\)")


def _periods(response: Any, *_keys: Any, **_params: Any) -> list[tuple[str, str, str]]:
    """The searches from this year on: [(period, ajax url, nonce)], oldest first."""
    by_year: dict[int, dict[str, tuple[str, str, str]]] = {}
    for period, year, ajax_url, nonce in _PERIOD.findall(response.text):
        url = urljoin(str(response.url), ajax_url.replace("\\/", "/"))
        by_year.setdefault(2000 + int(year), {})[period] = (period, url, nonce)
    if not by_year:
        raise ValueError(f"no calendar search found on {response.url}")
    this_year = datetime.date.today().year
    years = [year for year in sorted(by_year) if year >= this_year] or [max(by_year)]
    return [by_year[year][period] for year in years for period in sorted(by_year[year])]


def _documents(
    response: Any,
    period: tuple[str, str, str],
    periods: list[tuple[str, str, str]],
    **params: Any,
) -> list[tuple[str, dict[str, str]]] | None:
    """The settlement's PDFs in one period: [(url, query)].

    The calendar first, then the change notices linked beside it, marked with
    the month they apply from. Empty where the period lists the settlement
    without a calendar, ``None`` where it does not list it.
    """
    by_code: dict[str, tuple[str, set[tuple[str, int]]]] = {}
    lists_by_code: dict[str, list[str]] = {}
    blocks = parsers.HtmlParser('div[class$="-detail"]')(response)
    if not blocks:
        # Anything but the search's "no hit" is a page this cannot read.
        if "Nincs találat" not in response.text:
            raise ValueError(f"unexpected calendar search answer on {response.url}")
        return None
    for block in blocks:
        code = _POSTAL_CODE.search(block.get_text(" ", strip=True))
        calendar = None
        notices = set()
        for link, label in _labelled_links(block):
            url = urljoin(str(response.url), str(link["href"]))
            since = _NOTICE_LABEL.search(label)
            if since:
                # (A month not told leaves the whole year to the notice.)
                month = recurrence.month(since[1], "hu") or 1
                notices.add((url, month))
            elif calendar is None:
                calendar = url
        lists = lists_by_code.setdefault(code[1] if code else "", [])
        for link in block.select("a[href]"):
            url = urljoin(str(response.url), str(link["href"]))
            if _ZONE_LIST.search(url) and url not in lists:
                lists.append(url)
        if calendar is not None:
            found = by_code.setdefault(code[1] if code else "", (calendar, set()))
            found[1].update(notices)
    if not by_code:
        # Listed without a calendar: not published yet, or another provider's.
        return []
    if len({url for url, _ in by_code.values()}) == 1:
        calendar = next(iter(by_code.values()))[0]
        notices = set().union(*(found for _, found in by_code.values()))
        lists = [url for found in lists_by_code.values() for url in found]
    else:
        # One calendar per postal code.
        wanted = str(params.get("postcode") or "").strip()
        if wanted and wanted not in by_code:
            raise SourceArgumentNotFoundWithSuggestions(
                "postcode", wanted, sorted(by_code)
            )
        if not wanted:
            raise SourceArgumentRequiredWithSuggestions(
                "postcode",
                Localized(
                    "this settlement has a calendar per postal code",
                    hu="Ennek a településnek irányítószámonként külön naptára van.",
                ),
                sorted(by_code),
            )
        calendar, notices = by_code[wanted]
        # (A list is of its own postal code's part: Gyula 5700, not 5711.)
        lists = lists_by_code[wanted]
    year = 2000 + int(period[0][:2])
    town = lookups.normalize_loose(params.get("municipality") or "")
    return (
        [(calendar, {})]
        + [(url, marked_params(year, month)) for url, month in sorted(notices)]
        # One list serves every year, so it is fetched once, with the newest.
        + (
            [(url, {}) for url in lists[:1]]
            if params.get("street") and town in _LIST_TOWNS and period == periods[-1]
            else []
        )
    )


def _unlisted(source: BaseSource) -> Exception:
    return SourceArgumentNotFoundWithSuggestions(
        "municipality", source.params.get("municipality"), _SETTLEMENTS
    )


def _labelled_links(block: Any) -> list[tuple[Any, str]]:
    """The block's calendar links with the text printed before each."""
    links = []
    for link in block.select("a[href]"):
        holder = link.parent if link.parent.name == "u" else link
        label = str(holder.previous_sibling or "")
        if "Naptár link" in label:
            links.append((link, label))
    return links


@final
class Source(BaseSource):
    TITLE = "TAPPE Hulladékgazdálkodási Köztisztasági, Szolgáltató Kft."
    DESCRIPTION = (
        "Source for TAPPE Hulladékgazdálkodási Köztisztasági, Szolgáltató Kft. "
        "(Békéscsaba) waste calendars: settlements in Békés and Hajdú-Bihar "
        "county, Hungary."
    )
    URL = "https://tappe.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [wt.GENERAL_WASTE, wt.RECYCLABLES, wt.GARDEN_WASTE]

    TEST_CASES: ClassVar[dict] = {
        "Elek Sz1, Z1": {"municipality": "Elek", "district": "Sz1; Z1"},
        "Sarkad Sz1, Z1, K1": {"municipality": "Sarkad", "district": "Sz1; Z1; K1"},
        "Békésszentandrás K2": {"municipality": "Békésszentandrás", "district": "K2"},
        "Elek street": {"municipality": "Elek", "street": "Árpád u."},
        "Gyula street": {
            "municipality": "Gyula",
            "postcode": "5700",
            "street": "Malom u.",
        },
        # Listed by the 2026 search only.
        "Tetétlen": {"municipality": "Tetétlen"},
        "Püspökladány Hétfő": {"municipality": "Püspökladány", "district": "Hétfő"},
        # 31 December 2026 (week 53) is moved there by the 2027 calendar.
        "Orosháza K5": {"municipality": "Orosháza", "district": "K5"},
        # 2026 is known from the change notice of November alone.
        "Gyomaendrőd K5": {
            "municipality": "Gyomaendrőd",
            "district": "K5; K3, K4, K5",
        },
        # Its 2027 calendar is titled 2026.
        "Végegyháza": {"municipality": "Végegyháza"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Budapest"},
        "Gyula without postal code": {"municipality": "Gyula"},
    }

    PARAMS = (
        cascading_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("postcode", field_terms.POSTCODE),
            ("street", field_terms.STREET),
            ("district", field_terms.DISTRICT),
        ),
        house_number(optional=True),
    )
    get_choices = SuggestedChoices(
        settled_by={"district": "street"},
        municipality=lambda _source: _SETTLEMENTS,
    )

    STEP_HINTS = StepHints(
        places={
            ("Szabadkígyós", "Újkígyós"): {
                "street": {
                    "en": "Without it the mixed waste dates are not shown.",
                    "hu": "Enélkül a vegyes hulladék dátumai nem jelennek meg.",
                }
            },
            "Békésszentandrás": {
                "district": {
                    "en": (
                        "'K2' is the Tuesday district, 'K3' the Wednesday one and 'K1' the "
                        "holiday-home area."
                    ),
                    "hu": "„K2” a keddi, „K3” a szerdai körzet, „K1” az üdülőövezet.",
                },
                "confirm": HOUSE_NUMBER_IF_SPLIT,
            },
        },
        street={
            "en": (
                "Choose your street. If it is not listed, leave it empty: where "
                "needed, the next step asks for your district."
            ),
            "hu": (
                "Válaszd ki az utcádat. Ha nem találod, hagyd üresen: ahol "
                "szükséges, a következő lépésben a körzetedet választhatod ki."
            ),
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Enter your settlement as the calendar search on "
            "https://tappe.hu/hulladek-gyujtese-es-szallitasa-2026/ offers it "
            "(accents optional, e.g. 'Dombiratos'). Leave 'Postcode' and 'District' "
            "empty unless the error message asks for them.\n\n"
            "'Postcode' is needed where a settlement has one calendar per postal "
            "code (e.g. Medgyesbodzás: '5664').\n\n"
            "'District' is needed where the calendar prints a row per district: "
            "enter the full name as printed, and where the waste types have their "
            "own districts one per type separated by ';' (e.g. Elek: 'Sz1; Z1', "
            "Békéscsaba: 'K1', Sarkad: 'Sz1; Z1; K1', Gyula: 'Sz1; Z1; K-1' with "
            "the hyphen, Békés and Orosháza: 'K1' to 'K5', Berettyóújfalu: 'SZ1; "
            "K1', Békésszentandrás: 'K1', 'K2' or 'K3', Püspökladány: your "
            "collection day, 'Hétfő', 'Kedd', 'Csütörtök' or 'Péntek'; mixed waste "
            "is not returned there).\n\n"
            "In Békéscsaba, Elek, Füzesgyarmat, Gyula (with 'Postcode' 5700), "
            "Kétegyháza, Orosháza, Sarkad, Szabadkígyós, Szeghalom, Újkígyós and "
            "Vésztő you can instead leave 'District' empty and enter 'Street' as "
            "the 'Körzet link' list prints it (e.g. Sarkad 'Ady Endre u.'); "
            "Szabadkígyós and Újkígyós need it for the mixed waste dates.\n\n"
            "In Békésszentandrás 'Street' works the same way from 2027, with 'House "
            "number' where the street is split (e.g. 'Arany János utca' 13).\n\n"
            "Change notices issued during a year are applied; a waste type whose "
            "new days a notice does not tell clearly has no dates for the rest of "
            "that year.\n\n"
            "In Békésszentandrás use the district number that applies from 2 "
            "November 2026 ('K2' Tuesday, 'K3' Wednesday; 'K1' is the holiday-home "
            "area)."
        ),
        "hu": (
            "A települést úgy írd be, ahogy a "
            "https://tappe.hu/hulladek-gyujtese-es-szallitasa-2026/ oldal "
            "naptárkeresője felkínálja (az ékezetek elhagyhatók), például "
            "„Dombiratos”. Az „Irányítószám” és a „Körzet” mezőt hagyd üresen, "
            "hacsak a hibaüzenet nem kéri.\n\n"
            "Az „Irányítószám” ott kell, ahol a településnek irányítószámonként "
            "külön naptára van (például Medgyesbodzás: „5664”).\n\n"
            "A „Körzet” ott kell, ahol a naptárban körzetenként külön sor van: a "
            "teljes nevet írd be, ahogy a naptárban áll, és ha hulladékfajtánként "
            "más a körzet, mindegyikhez adj meg egyet, pontosvesszővel elválasztva.\n\n"
            "- Elek: „Sz1; Z1”.\n"
            "- Békéscsaba: „K1”.\n"
            "- Sarkad: „Sz1; Z1; K1”.\n"
            "- Gyula: „Sz1; Z1; K-1”, kötőjellel.\n"
            "- Békés és Orosháza: „K1” – „K5”.\n"
            "- Berettyóújfalu: „SZ1; K1”.\n"
            "- Békésszentandrás: „K1”, „K2” vagy „K3”.\n"
            "- Püspökladány: a szállítás napja, „Hétfő”, „Kedd”, „Csütörtök” vagy "
            "„Péntek” (itt a vegyes hulladék dátumai nem jelennek meg).\n\n"
            "Békéscsabán, Eleken, Füzesgyarmaton, Gyulán (az 5700-as "
            "irányítószámmal), Kétegyházán, Orosházán, Sarkadon, Szabadkígyóson, "
            "Szeghalmon, Újkígyóson és Vésztőn a „Körzet” helyett az „Utca” mezőt "
            "is kitöltheted, úgy, ahogy a „Körzet link” listája írja, például "
            "Sarkadon „Ady Endre u.”; Szabadkígyóson és Újkígyóson a vegyes "
            "hulladék dátumaihoz ez szükséges.\n\n"
            "Békésszentandráson az „Utca” 2027-től ugyanígy működik, a „Házszám” "
            "mezővel együtt, ha az utca meg van osztva (például „Arany János utca”, "
            "13).\n\n"
            "Az év közben kiadott változásokat a forrás figyelembe veszi; ha egy "
            "értesítésből nem derül ki egyértelműen egy hulladékfajta új napja, "
            "annak az év hátralévő részében nincs dátuma.\n\n"
            "Békésszentandráson a 2026. november 2-tól érvényes körzetszámot írd be "
            "(„K2” kedd, „K3” szerda, „K1” az üdülőövezet)."
        ),
    }

    retrieve = LinkListRetriever(
        prepare=retrievers.Lookup(_HOME_URL, pick=_periods),
        # Newest first: an argument error of next year's search is raised before
        # an older calendar is downloaded.
        targets=lambda source, periods: periods[::-1],
        links=retrievers.Lookup(
            lambda period, periods, **_: period[1],
            method="POST",
            data=lambda period, periods, **params: {
                "action": f"naptar{period[0]}_details",
                "varos": str(params.get("municipality") or "").strip(),
                "nonce": period[2],
            },
            pick=_documents,
        ),
        unlisted=_unlisted,
    )
    parse = grid.GridCalendarParser(
        street="street",
        house_number="house_number",
        street_lists=_ZONE_LIST.pattern,
        change_notices=ChangeNotices(),
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
        }
    )
