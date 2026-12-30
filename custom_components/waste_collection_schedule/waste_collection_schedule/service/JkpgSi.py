"""JKP Grosuplje: pick the jkpg.si collection routes that serve one settlement.

JKP Grosuplje collects household waste in the municipalities of Grosuplje,
Ivančna Gorica and Dobrepolje. https://jkpg.si publishes about six weeks of
collections in The Events Calendar (:mod:`.TribeEvents`): one all-day event per
route and day, with the waste type as the event's category, the municipality as
its venue ("Občina Grosuplje") and the route as free text in its description::

    KS Spodnja Slivnica, KS Šmarje-Sap in KS Račna
    KS Šmarje-Sap; Cikava, Paradišče, Sela pri Šmarju, KS Št.Jurij, KS Škocjan
    KS Muljava – naselja; Bojani Vrh, Velike in Male Kompolje, Sušica in Trebež
    KS Ivančna Gorica, brez naselja Spodnja Draga
    Vsa naselje v občini razen Hočevja
    KS Grosuplje; naselje Gatina, Sp. Blato, Praproče, Brezje pri Grosupljem

A route names local communities (krajevne skupnosti, "KS"), settlements
(naselja) or parts of Grosuplje town. A community may be narrowed to some of its
settlements ("– naselja; A, B", "; A, B", "– naselje A") or have some left out
("brez naselij; A, B", "razen A"). The text is typed by hand, so the matching
ignores case, accents and punctuation, expands abbreviations ("Sp. Blato") and
shared nouns ("Velike in Male Kompolje"), and accepts small typos
("KSTemenica", "KS Sobtače", "Bojani Vrh" and "Bojavni Vrh" for Bojanji Vrh,
"Glagovica" for Glogovica, "razen Hočevja").

A route that lists a whole community does not name its settlements, so
:data:`SETTLEMENTS` maps each settlement to its community. For every waste type,
:class:`SettlementRoutes` keeps the routes that serve the settlement most
specifically: a route naming it beats one listing its community, which beats one
for the whole municipality. The user's ``include`` phrases beat all three, for a
settlement split across routes by streets (Grosuplje town) or left out of a
route by mistake; ``exclude`` phrases drop routes.
"""

from __future__ import annotations

import datetime
import difflib
import functools
import html
import itertools
import logging
import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, NamedTuple, TypedDict

from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.lookups import normalize_loose

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

# The settlements (naselja) of the three municipalities, by local community
# (krajevna skupnost). Source: Register prostorskih enot (RPE) of the Surveying
# and Mapping Authority of the Republic of Slovenia (GURS), layers NASELJA and
# KRAJEVNE_SKUPNOSTI, https://ipi.eprostor.gov.si/wfs-si-gurs-rpe/ (CC BY 4.0),
# read 2026-12-18. The register has no settlement-to-community attribute, so a
# settlement is in the community covering most of its area; five cross a
# boundary (Medvedica: 69 % Škocjan, 31 % Št. Jurij; Škrjanče: 91 % Ivančna
# Gorica; Cikava, Grosuplje and Veliko Mlačevo: over 98 %). Dobrepolje has no
# local communities.
NO_COMMUNITY = ""
SETTLEMENTS: dict[str, dict[str, tuple[str, ...]]] = {
    "Dobrepolje": {
        NO_COMMUNITY: (
            "Bruhanja vas",  # codespell:ignore vas
            "Cesta",
            "Četež pri Strugah",
            "Hočevje",
            "Kolenča vas",  # codespell:ignore vas
            "Kompolje",
            "Lipa",
            "Mala vas",  # codespell:ignore vas
            "Paka",
            "Podgora",
            "Podgorica",
            "Podpeč",
            "Podtabor",
            "Ponikve",
            "Potiskavec",
            "Predstruge",
            "Pri Cerkvi-Struge",
            "Rapljevo",
            "Tisovec",
            "Tržič",
            "Videm",
            "Vodice",
            "Zagorica",
            "Zdenska vas",  # codespell:ignore vas
        ),
    },
    "Grosuplje": {
        "Grosuplje": (
            "Brezje pri Grosupljem",
            "Brvace",
            "Gatina",
            "Grosuplje",
            "Hrastje pri Grosupljem",
            "Praproče pri Grosupljem",
            "Spodnje Blato",
            "Spodnje Duplice",
        ),
        "Ilova Gora": (
            "Gabrje pri Ilovi Gori",
            "Mala Ilova Gora",
            "Velika Ilova Gora",
        ),
        "Mlačevo": (
            "Lobček",
            "Malo Mlačevo",
            "Veliko Mlačevo",
            "Zagradec pri Grosupljem",
        ),
        "Polica": (
            "Blečji Vrh",
            "Dobje",
            "Dole pri Polici",
            "Dolenja vas pri Polici",  # codespell:ignore vas
            "Gorenja vas pri Polici",  # codespell:ignore vas
            "Gradišče",
            "Kožljevec",
            "Mala Stara vas",  # codespell:ignore vas
            "Mali Konec",
            "Peč",
            "Polica",
            "Troščine",
            "Velika Stara vas",  # codespell:ignore vas
            "Zgornje Duplice",
        ),
        "Račna": (
            "Čušperk",
            "Mala Račna",
            "Predole",
            "Velika Račna",
        ),
        "Spodnja Slivnica": ("Spodnja Slivnica",),
        "Škocjan": (
            "Male Lipljene",
            "Medvedica",
            "Rožnik",
            "Škocjan",
            "Velike Lipljene",
            "Železnica",
        ),
        "Šmarje - Sap": (
            "Cikava",
            "Gajniče",
            "Huda Polica",
            "Mali Vrh pri Šmarju",
            "Paradišče",
            "Podgorica pri Šmarju",
            "Sela pri Šmarju",
            "Šmarje-Sap",
            "Tlake",
            "Veliki Vrh pri Šmarju",
            "Zgornja Slivnica",
        ),
        "Št. Jurij": (
            "Bičje",
            "Cerovo",
            "Gornji Rogatec",
            "Mala vas pri Grosupljem",  # codespell:ignore vas
            "Pece",
            "Podgorica pri Podtaboru",
            "Ponova vas",  # codespell:ignore vas
            "Št. Jurij",
            "Udje",
            "Vino",
            "Vrbičje",
        ),
        "Žalna": (
            "Luče",
            "Mala Loka pri Višnji Gori",
            "Plešivica pri Žalni",
            "Velika Loka",
            "Žalna",
        ),
    },
    "Ivančna Gorica": {
        "Ambrus": (
            "Ambrus",
            "Bakrc",
            "Brezovi Dol",
            "Kal",
            "Kamni Vrh pri Ambrusu",
            "Primča vas",  # codespell:ignore vas
            "Višnje",
        ),
        "Dob pri Šentvidu": (
            "Boga vas",  # codespell:ignore vas
            "Breg pri Dobu",
            "Dob pri Šentvidu",
            "Hrastov Dol",
            "Lučarjev Kal",
            "Male Pece",
            "Podboršt",
            "Pokojnica",
            "Rdeči Kal",
            "Sad",
            "Sela pri Dobu",
            "Škoflje",
            "Trnovica",
        ),
        "Ivančna Gorica": (
            "Gorenja vas",  # codespell:ignore vas
            "Ivančna Gorica",
            "Malo Črnelo",
            "Malo Hudo",
            "Mleščevo",
            "Mrzlo Polje",
            "Spodnja Draga",
            "Stranska vas ob Višnjici",  # codespell:ignore vas
            "Škrjanče",
            "Veliko Črnelo",
            "Vrhpolje pri Šentvidu",
        ),
        "Krka": (
            "Gabrovčec",
            "Gradiček",
            "Krka",
            "Krška vas",  # codespell:ignore vas
            "Laze nad Krko",
            "Male Lese",
            "Mali Korinj",
            "Podbukovje",
            "Ravni Dol",
            "Trebnja Gorica",
            "Velike Lese",
            "Veliki Korinj",
            "Znojile pri Krki",
        ),
        "Metnaj": (
            "Debeče",
            "Dobrava pri Stični",
            "Mala Goričica",
            "Mekinje nad Stično",
            "Metnaj",
            "Obolno",
            "Osredek nad Stično",
            "Planina",
            "Poljane pri Stični",
            "Pristava nad Stično",
        ),
        "Muljava": (
            "Bojanji Vrh",
            "Leščevje",
            "Male Kompolje",
            "Male Vrhe",
            "Mevce",
            "Muljava",
            "Oslica",
            "Potok pri Muljavi",
            "Sušica",
            "Trebež",
            "Velike Kompolje",
            "Velike Vrhe",
        ),
        "Sobrače": (
            "Pusti Javor",
            "Radanja vas",  # codespell:ignore vas
            "Sela pri Sobračah",
            "Sobrače",
            "Vrh pri Sobračah",
        ),
        "Stična": (
            "Gabrje pri Stični",
            "Mala Dobrava",
            "Stična",
            "Vir pri Stični",
        ),
        "Šentvid pri Stični": (
            "Artiža vas",  # codespell:ignore vas
            "Glogovica",
            "Griže",
            "Grm",
            "Male Češnjice",
            "Mali Kal",
            "Petrušnja vas",  # codespell:ignore vas
            "Pristavlja vas",  # codespell:ignore vas
            "Radohova vas",  # codespell:ignore vas
            "Selo pri Radohovi vasi",
            "Šentpavel na Dolenjskem",
            "Šentvid pri Stični",
            "Velike Češnjice",
            "Velike Pece",
            "Veliki Kal",
            "Zaboršt pri Šentvidu",
        ),
        "Temenica": (
            "Bratnice",
            "Breg pri Temenici",
            "Bukovica",
            "Čagošče",
            "Dolenja vas pri Temenici",  # codespell:ignore vas
            "Male Dole pri Temenici",
            "Praproče pri Temenici",
            "Pungert",
            "Šentjurje",
            "Temenica",
            "Velike Dole pri Temenici",
            "Videm pri Temenici",
        ),
        "Višnja Gora": (
            "Dedni Dol",
            "Gorenje Brezovo",
            "Kamno Brdo",
            "Kriška vas",  # codespell:ignore vas
            "Leskovec",
            "Nova vas",  # codespell:ignore vas
            "Peščenik",
            "Podsmreka pri Višnji Gori",
            "Polje pri Višnji Gori",
            "Pristava pri Višnji Gori",
            "Sela pri Višnji Gori",
            "Spodnje Brezovo",
            "Stari trg",
            "Velika Dobrava",
            "Višnja Gora",
            "Vrh pri Višnji Gori",
            "Zavrtače",
            "Zgornja Draga",
        ),
        "Zagradec": (
            "Breg pri Zagradcu",
            "Češnjice pri Zagradcu",
            "Dečja vas pri Zagradcu",  # codespell:ignore vas
            "Fužina",
            "Gabrovka pri Zagradcu",
            "Grintovec",
            "Kitni Vrh",
            "Kuželjevec",
            "Male Rebrce",
            "Malo Globoko",
            "Marinča vas",  # codespell:ignore vas
            "Tolčane",
            "Valična vas",  # codespell:ignore vas
            "Velike Rebrce",
            "Veliko Globoko",
            "Zagradec",
        ),
    },
}


class TribeCategory(TypedDict):
    name: str


class TribeEvent(TypedDict):
    """The fields of a Tribe event that this module reads."""

    start_date: str
    title: str
    description: str
    categories: list[TribeCategory]
    venue: Any  # an object with "venue", or [] for an event without one


_TAG = re.compile(r"<[^>]+>")
# "KSTemenica", "Št.Jurij": words typed without the space between them.
_GLUED_KS = re.compile(r"\bKS(?=[^\W\d_])")
_GLUED_DOT = re.compile(r"\.(?=[^\W\d_])")
_KS = re.compile(r"\bKS\b")
_WORD = re.compile(r"([^\W_]+)(\.?)")

# Words that join or qualify a list rather than name a place: a community
# followed only by them is listed whole ("KS Šmarje-Sap in KS Račna").
_FILLER = frozenset({"in", "ter", "okolica", "naselje", "naselja", "naselij"})
# Words after which a route lists what it leaves out.
_EXCEPT = frozenset({"brez", "razen"})
_CONJUNCTIONS = frozenset({"in", "ter"})
# The words that start the second part of a two-part name ("Brezje pri
# Grosupljem"); the first part alone names it too, unless another shares it.
_PREPOSITIONS = frozenset({"pri", "nad", "na", "ob", "pod"})
# Words of this length or more also match with a typo or another case ending.
_FUZZY_LENGTH = 5
_FUZZY_RATIO = 0.8

_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_SLOVENE_ORDER = str.maketrans({"č": "c~", "š": "s~", "ž": "z~"})

# How specifically a route serves a settlement; 0 when it does not.
_MUNICIPALITY, _COMMUNITY, _NAMED = 1, 2, 3


class Place(NamedTuple):
    municipality: str
    settlement: str
    community: str


class _Token(NamedTuple):
    word: str  # lower case, without accents
    abbreviated: bool  # a short word written with a full stop: "Sp.", "M."


class _Name(NamedTuple):
    words: tuple[str, ...]
    name: str


class _Municipality(NamedTuple):
    community_of: dict[str, str]
    settlements: tuple[_Name, ...]
    communities: tuple[_Name, ...]


class _Clause(NamedTuple):
    community: str | None  # None for the text before the first "KS"
    whole: bool  # the whole community (municipality for None) but ``excluded``
    named: frozenset[str]
    excluded: frozenset[str]


@dataclass
class _Route:
    category: str
    text: str
    dates: set[datetime.date] = field(default_factory=set)

    @property
    def folded(self) -> str:
        return f" {normalize_loose(self.text)} "

    def label(self) -> str:
        days = sorted({day.weekday() for day in self.dates})
        return f"{'/'.join(_WEEKDAYS[day] for day in days)} '{self.text}'"


def _collation(name: str) -> str:
    return name.casefold().translate(_SLOVENE_ORDER)


def _find(names: Iterable[str], value: Any) -> str | None:
    wanted = normalize_loose(value)
    return next((name for name in names if normalize_loose(name) == wanted), None)


def _find_municipality(value: Any) -> str | None:
    # A user may write the venue's "Občina Grosuplje" for "Grosuplje".
    return _find(SETTLEMENTS, normalize_loose(value or "").removeprefix("obcina "))


def resolve(
    municipality: Any,
    settlement: Any,
    *,
    municipality_arg: str = "municipality",
    settlement_arg: str = "settlement",
) -> Place:
    """The settlement a user chose, with its municipality and community."""
    municipalities = sorted(SETTLEMENTS, key=_collation)
    if not str(municipality or "").strip():
        raise SourceArgumentRequiredWithSuggestions(
            municipality_arg,
            "JKP Grosuplje serves three municipalities",
            municipalities,
        )
    found = _find_municipality(municipality)
    if found is None:
        raise SourceArgumentNotFoundWithSuggestions(
            municipality_arg, municipality, municipalities
        )
    community_of = _municipality(found).community_of
    names = sorted(community_of, key=_collation)
    if not str(settlement or "").strip():
        raise SourceArgumentRequiredWithSuggestions(
            settlement_arg, f"select a settlement of {found}", names
        )
    match = _find(community_of, settlement)
    if match is None:
        raise SourceArgumentNotFoundWithSuggestions(settlement_arg, settlement, names)
    return Place(found, match, community_of[match])


def settlement_choices(
    field_name: str,
    selections: Mapping[str, Any],
    *,
    municipality: str = "municipality",
    settlement: str = "settlement",
) -> list[str]:
    """Options of the config flow's municipality, then settlement dropdowns."""
    if field_name == municipality:
        return sorted(SETTLEMENTS, key=_collation)
    if field_name == settlement:
        found = _find_municipality(selections.get(municipality))
        if found is None:
            return []
        return sorted(_municipality(found).community_of, key=_collation)
    return []


def _plain(description: str) -> str:
    """A route description as one line of text."""
    text = html.unescape(_TAG.sub(" ", description))
    text = _GLUED_DOT.sub(". ", _GLUED_KS.sub("KS ", text))
    return " ".join(text.split())


def _tokens(text: str) -> list[_Token]:
    return [
        _Token(normalize_loose(word), bool(dot) and len(word) <= 3)
        for word, dot in _WORD.findall(text)
    ]


def _names(names: Iterable[str]) -> tuple[_Name, ...]:
    """Each name as words, and the first part of a two-part name where unique."""
    full = [_Name(tuple(t.word for t in _tokens(name)), name) for name in names]
    first_parts: dict[tuple[str, ...], list[str]] = defaultdict(list)
    for entry in full:
        for index, word in enumerate(entry.words[1:], start=1):
            if word in _PREPOSITIONS:
                first_parts[entry.words[:index]].append(entry.name)
                break
    taken = {entry.words for entry in full}
    return tuple(full) + tuple(
        _Name(words, owners[0])
        for words, owners in first_parts.items()
        if len(owners) == 1 and words not in taken
    )


@functools.cache
def _municipality(name: str) -> _Municipality:
    communities = SETTLEMENTS[name]
    community_of = {
        settlement: community
        for community, settlements in communities.items()
        for settlement in settlements
    }
    return _Municipality(
        community_of=community_of,
        settlements=_names(community_of),
        communities=_names(c for c in communities if c != NO_COMMUNITY),
    )


@functools.lru_cache(maxsize=8192)
def _similar(typed: str, word: str) -> bool:
    """Whether ``typed`` is ``word`` with a typo or in another case."""
    return (
        min(len(typed), len(word)) >= _FUZZY_LENGTH
        and typed[0] == word[0]
        and difflib.SequenceMatcher(None, typed, word).ratio() >= _FUZZY_RATIO
    )


def _written(token: _Token, word: str, fuzzy: bool) -> bool:
    return token.word == word or (fuzzy and _similar(token.word, word))


def _spells(span: Sequence[_Token], words: tuple[str, ...], fuzzy: bool) -> bool:
    """Whether ``span`` writes ``words``, one word at least written out.

    An abbreviation stands for a word only next to one written out, or the "c."
    of "Adamičeve c." would name every settlement starting with a C.
    """
    pairs = list(zip(span, words, strict=True))
    return all(
        _written(token, word, fuzzy)
        or (token.abbreviated and word.startswith(token.word))
        for token, word in pairs
    ) and any(_written(token, word, fuzzy) for token, word in pairs)


def _match_at(
    tokens: Sequence[_Token], start: int, names: Sequence[_Name]
) -> list[_Name]:
    """The names written at ``tokens[start]``: the longest, exact before fuzzy."""
    found: list[tuple[int, bool, _Name]] = []
    for entry in names:
        span = tokens[start : start + len(entry.words)]
        if len(span) < len(entry.words):
            continue
        if _spells(span, entry.words, False):
            found.append((len(entry.words), True, entry))
        elif _spells(span, entry.words, True):
            found.append((len(entry.words), False, entry))
    if not found:
        return []
    best = max((length, exact) for length, exact, _ in found)
    return [entry for length, exact, entry in found if (length, exact) == best]


def _shared_noun(
    tokens: Sequence[_Token], index: int, names: Sequence[_Name]
) -> set[str]:
    """The first of two names sharing a noun: Velike of "Velike in Male Kompolje"."""
    if index + 2 >= len(tokens) or tokens[index + 1].word not in _CONJUNCTIONS:
        return set()
    found: set[str] = set()
    for entry in _match_at(tokens, index + 2, names):
        if len(entry.words) < 2:
            continue
        shared = [tokens[index], *tokens[index + 3 : index + 2 + len(entry.words)]]
        found.update(
            other.name
            for other in _match_at(shared, 0, names)
            if len(other.words) == len(shared)
        )
    return found


def _mentions(tokens: Sequence[_Token], names: Sequence[_Name]) -> set[str]:
    """The settlements a list of words names, read from left to right."""
    found: set[str] = set()
    index = 0
    while index < len(tokens):
        hits = _match_at(tokens, index, names)
        if hits:
            found.update(entry.name for entry in hits)
            index += len(hits[0].words)
            continue
        found.update(_shared_noun(tokens, index, names))
        index += 1
    return found


def _split_except(
    tokens: Sequence[_Token],
) -> tuple[Sequence[_Token], Sequence[_Token]]:
    for index, token in enumerate(tokens):
        if token.word in _EXCEPT:
            return tokens[:index], tokens[index + 1 :]
    return tokens, ()


def _preamble(tokens: Sequence[_Token], place: _Municipality) -> _Clause:
    """The text before the first community: settlements, or the municipality."""
    before, after = _split_except(tokens)
    words = [token.word for token in before]
    whole = words[:1] == ["obcina"] or any(
        word in ("vsa", "vse") and following.startswith("nasel")
        for word, following in itertools.pairwise(words)
    )
    return _Clause(
        community=None,
        whole=whole,
        named=frozenset() if whole else frozenset(_mentions(before, place.settlements)),
        excluded=frozenset(_mentions(after, place.settlements)),
    )


def _clauses(text: str, place: _Municipality) -> list[_Clause]:
    """What each part of a route description covers."""
    preamble, *parts = _KS.split(text)
    clauses = [_preamble(_tokens(preamble), place)]
    for part in parts:
        tokens = _tokens(part)
        heads = _match_at(tokens, 0, place.communities)
        if len({head.name for head in heads}) != 1:
            _LOGGER.warning("jkpg.si: no single local community in 'KS %s'", part)
            continue
        head = heads[0]
        before, after = _split_except(tokens[len(head.words) :])
        clauses.append(
            _Clause(
                community=head.name,
                whole=all(token.word in _FILLER for token in before),
                named=frozenset(_mentions(before, place.settlements)),
                excluded=frozenset(_mentions(after, place.settlements)),
            )
        )
    return clauses


def _rank(clauses: Sequence[_Clause], place: Place) -> int:
    """How specifically a route serves the settlement; 0 when it does not."""
    rank = 0
    for clause in clauses:
        if place.settlement in clause.excluded:
            continue
        if place.settlement in clause.named:
            rank = max(rank, _NAMED)
        elif clause.whole and clause.community is None:
            rank = max(rank, _MUNICIPALITY)
        elif clause.whole and clause.community == place.community:
            rank = max(rank, _COMMUNITY)
    return rank


def _venue_municipality(event: TribeEvent) -> str:
    venue = event.get("venue")
    name = venue.get("venue", "") if isinstance(venue, dict) else ""
    if not name:
        # The title ends with the municipality: "Biološki odpadki – Občina Grosuplje".
        name = html.unescape(event.get("title") or "").rpartition(" – ")[2]
    return normalize_loose(html.unescape(str(name))).removeprefix("obcina ")


def _categories(event: TribeEvent) -> list[str]:
    names = [
        html.unescape(category.get("name") or "").strip()
        for category in event.get("categories") or []
    ]
    if any(names):
        return [name for name in names if name]
    title = html.unescape(event.get("title") or "").partition(" – ")[0].strip()
    return [title] if title else []


def _routes(events: Iterable[TribeEvent], municipality: str) -> list[_Route]:
    """The municipality's events, one route per waste type and description."""
    wanted = normalize_loose(municipality)
    routes: dict[tuple[str, str], _Route] = {}
    for event in events:
        if _venue_municipality(event) != wanted:
            continue
        text = _plain(event.get("description") or "")
        day = datetime.date.fromisoformat(event["start_date"][:10])
        for category in _categories(event):
            routes.setdefault((category, text), _Route(category, text)).dates.add(day)
    return sorted(routes.values(), key=lambda r: (r.category, min(r.dates), r.text))


def _listing(routes: Iterable[_Route]) -> str:
    by_category: dict[str, list[str]] = defaultdict(list)
    for route in routes:
        by_category[route.category].append(route.label())
    return "; ".join(
        f"{category}: {' | '.join(labels)}" for category, labels in by_category.items()
    )


def _phrases(value: Any) -> list[tuple[str, str]]:
    """``include``/``exclude`` as (written, folded) phrases: a list, or commas."""
    if not value:
        return []
    items = value if isinstance(value, (list, tuple)) else str(value).split(",")
    phrases = [(str(item).strip(), normalize_loose(item)) for item in items]
    return [(written, folded) for written, folded in phrases if folded]


# JKP collects these in campaigns: one afternoon, stops in several settlements,
# each with its own time slot. Two stops of one settlement are no conflict.
CAMPAIGNS = frozenset(
    {"Nevarni odpadki iz gospodinjstev", "Odpadna električna in elektronska oprema"}
)


class SettlementRoutes:
    """Keep the collections of the routes that serve the user's settlement.

    Takes the events of every venue (``TribeEventsRetriever(venue=None)``) and
    yields ``(date, waste type)`` rows for a ``RowTransformer``.

    Raises:
        SourceArgumentNotFound: no route serves the settlement, or an include or
            exclude phrase is in no route of the municipality.
        SourceArgumentException: several routes of one waste type name the
            settlement and collect on different days (Grosuplje town), and the
            include phrases do not pick one. A waste type of ``campaigns``
            keeps the days of all those routes and logs a warning instead.
    """

    def __init__(
        self,
        municipality: str = "municipality",
        settlement: str = "settlement",
        include: str = "include",
        exclude: str = "exclude",
        campaigns: Iterable[str] = CAMPAIGNS,
    ):
        self._municipality = municipality
        self._settlement = settlement
        self._include = include
        self._exclude = exclude
        self._campaigns = frozenset(campaigns)

    def __call__(
        self, events: Iterable[TribeEvent], source: BaseSource | None = None
    ) -> Iterator[tuple[datetime.date, str]]:
        if source is None:
            raise ValueError("SettlementRoutes requires a source")
        params = source.params
        place = resolve(
            params.get(self._municipality),
            params.get(self._settlement),
            municipality_arg=self._municipality,
            settlement_arg=self._settlement,
        )
        routes = _routes(events, place.municipality)
        if not routes:
            _LOGGER.warning("jkpg.si lists no collections for %s", place.municipality)
            return
        include = _phrases(params.get(self._include))
        exclude = _phrases(params.get(self._exclude))
        for argument, phrases in ((self._include, include), (self._exclude, exclude)):
            for written, folded in phrases:
                if not any(f" {folded} " in route.folded for route in routes):
                    raise SourceArgumentNotFound(
                        argument,
                        written,
                        f"no route of {place.municipality} contains it. "
                        f"Routes: {_listing(routes)}",
                    )

        municipality = _municipality(place.municipality)
        clauses: dict[str, list[_Clause]] = {}
        ranked: dict[str, list[tuple[tuple[int, int], _Route]]] = defaultdict(list)
        for route in routes:
            folded = route.folded
            if any(f" {phrase} " in folded for _, phrase in exclude):
                continue
            if route.text not in clauses:
                clauses[route.text] = _clauses(route.text, municipality)
            score = sum(f" {phrase} " in folded for _, phrase in include)
            key = (score, _rank(clauses[route.text], place))
            ranked[route.category].append((key, route))

        chosen: list[_Route] = []
        conflicts: list[str] = []
        for category, candidates in ranked.items():
            best = max(key for key, _ in candidates)
            if best == (0, 0):
                _LOGGER.debug("jkpg.si: no %s route for %s", category, place)
                continue
            top = [route for key, route in candidates if key == best]
            named = best[0] > 0 or best[1] == _NAMED
            if named and len({frozenset(route.dates) for route in top}) > 1:
                if category not in self._campaigns:
                    conflicts.append(_listing(top))
                    continue
                _LOGGER.warning(
                    "jkpg.si: several %s routes name %s, keeping the days of all: %s",
                    category,
                    place.settlement,
                    _listing(top),
                )
            chosen.extend(top)
        if conflicts:
            raise SourceArgumentException(
                self._include,
                f"{place.settlement} is on several routes of one waste type, "
                "which collect on different days. Enter words from the "
                f"description of your route in '{self._include}' (several "
                f"separated by commas), or of the others in '{self._exclude}': "
                + "; ".join(conflicts),
            )
        if not chosen:
            raise SourceArgumentNotFound(
                self._settlement,
                place.settlement,
                f"no route of {place.municipality} names it or its local "
                f"community. Enter words from the description of your route in "
                f"'{self._include}'. Routes: {_listing(routes)}",
            )
        rows = {(day, route.category) for route in chosen for day in route.dates}
        yield from sorted(rows)
