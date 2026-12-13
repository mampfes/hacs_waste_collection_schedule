"""Source for Sopdag (sopdag.se), Sweden.

Sopdag is a free service that collects household waste collection dates from
the waste operators of ~130 Swedish municipalities and exposes them through a
small public JSON API.
"""

import difflib
import re
import unicodedata
from datetime import date

import requests
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequired,
)

TITLE = "Sopdag"
DESCRIPTION = (
    "Source for Sopdag (sopdag.se), a free service covering waste collection "
    "in ~130 Swedish municipalities."
)
URL = "https://sopdag.se"
COUNTRY = "se"
SOURCE_CODEOWNERS = ["@echopro-create"]
TEST_CASES = {
    "Jönköping, Björkvägen 3 (four-compartment bins)": {
        "kommun": "Jönköping",
        "address": "Björkvägen 3, Jönköping",
    },
    "Skellefteå, Kanalgatan 7 (SCB code)": {
        "kommun": "2482",
        "address": "Kanalgatan 7, Skellefteå",
    },
    "Västerås, Skolgatan 4": {
        "kommun": "Västerås stad",
        "address": "Skolgatan 4",
    },
    "Stockholm, Björkvägen 3": {
        "kommun": "Stockholms stad",
        "address": "Björkvägen 3, Enskede",
    },
    "Falun, Vasagatan 23": {
        "kommun": "Falu kommun",
        "address": "Vasagatan 23",
    },
    "Falun, Slaggatan 14 (ref)": {
        "source_id": "fev",
        "ref": "Slaggatan 14|FALUN",
    },
}

API_URL = "https://sopdag.se/api/v1"
HEADERS = {
    "User-Agent": "hacs_waste_collection_schedule",
    "Accept": "application/json",
}

# Fraction ids used by the Sopdag API -> (Swedish name, icon).
FRACTIONS = {
    "rest": ("Restavfall", Icons.GENERAL_WASTE),
    "mat": ("Matavfall", Icons.BIO_KITCHEN),
    "papper": ("Pappersförpackningar", Icons.PAPER),
    "tidningar": ("Tidningar", Icons.NEWSPAPER),
    "plast": ("Plastförpackningar", Icons.PLASTIC_PACKAGING),
    "metall": ("Metallförpackningar", Icons.METAL),
    "glas": ("Glas", Icons.GLASS),
    "glas_fargat": ("Färgat glas", Icons.GLASS_COLORED),
    "glas_ofargat": ("Ofärgat glas", Icons.GLASS),
    "tradgard": ("Trädgårdsavfall", Icons.GARDEN),
    "fyrfack": ("Fyrfackskärl", Icons.RECYCLING),
    "slam": ("Slam", Icons.GENERAL_WASTE),
}
ICON_MAP = {fraction: icon for fraction, (_, icon) in FRACTIONS.items()}

# Word stems used to decide whether a container label already names its
# fractions (e.g. "Rest- och matavfall" needs no "(Restavfall, Matavfall)").
FRACTION_STEMS = {
    "rest": "rest",
    "mat": "mat",
    "papper": "papp",
    "tidningar": "tidning",
    "plast": "plast",
    "metall": "metall",
    "glas": "glas",
    "glas_fargat": "glas",
    "glas_ofargat": "glas",
    "tradgard": "trädgård",
    "fyrfack": "fyrfack",
    "slam": "slam",
}

HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": (
        "Search for your address on https://sopdag.se. Enter your municipality "
        "(name like 'Falun' or 4-digit SCB code like '2080') and the address "
        "exactly as Sopdag shows it, e.g. 'Slaggatan 14' or 'Slaggatan 14, Falun'."
    ),
    "de": (
        "Suche deine Adresse auf https://sopdag.se. Gib die Gemeinde (Name wie "
        "'Falun' oder 4-stelliger SCB-Code wie '2080') und die Adresse so ein, "
        "wie Sopdag sie anzeigt, z. B. 'Slaggatan 14' oder 'Slaggatan 14, Falun'."
    ),
}

PARAM_TRANSLATIONS = {
    "en": {
        "kommun": "Municipality (kommun)",
        "address": "Address",
        "source_id": "Sopdag source id",
        "ref": "Sopdag address reference",
    },
    "de": {
        "kommun": "Gemeinde (kommun)",
        "address": "Adresse",
        "source_id": "Sopdag-Quellen-ID",
        "ref": "Sopdag-Adressreferenz",
    },
}

PARAM_DESCRIPTIONS = {
    "en": {
        "kommun": "Swedish municipality name (e.g. 'Falun', 'Falu kommun') or 4-digit SCB municipality code (e.g. '2080')",
        "address": "Street and house number, optionally followed by the locality, e.g. 'Slaggatan 14, Falun'",
        "source_id": "Optional, advanced: Sopdag source id (e.g. 'fev'). Use together with ref to skip the address search",
        "ref": "Optional, advanced: Sopdag address reference (e.g. 'Slaggatan 14|FALUN'). Use together with source_id",
    },
    "de": {
        "kommun": "Name der schwedischen Gemeinde (z. B. 'Falun', 'Falu kommun') oder 4-stelliger SCB-Gemeindecode (z. B. '2080')",
        "address": "Straße und Hausnummer, optional gefolgt vom Ort, z. B. 'Slaggatan 14, Falun'",
        "source_id": "Optional, für Fortgeschrittene: Sopdag-Quellen-ID (z. B. 'fev'). Zusammen mit ref verwenden, um die Adresssuche zu überspringen",
        "ref": "Optional, für Fortgeschrittene: Sopdag-Adressreferenz (z. B. 'Slaggatan 14|FALUN'). Zusammen mit source_id verwenden",
    },
}

# All 290 Swedish municipalities, official SCB municipality codes (kommunkoder).
KOMMUNER = {
    "0114": "Upplands Väsby",
    "0115": "Vallentuna",
    "0117": "Österåker",
    "0120": "Värmdö",
    "0123": "Järfälla",
    "0125": "Ekerö",
    "0126": "Huddinge",
    "0127": "Botkyrka",
    "0128": "Salem",
    "0136": "Haninge",
    "0138": "Tyresö",
    "0139": "Upplands-Bro",
    "0140": "Nykvarn",
    "0160": "Täby",
    "0162": "Danderyd",
    "0163": "Sollentuna",
    "0180": "Stockholm",
    "0181": "Södertälje",
    "0182": "Nacka",
    "0183": "Sundbyberg",
    "0184": "Solna",
    "0186": "Lidingö",
    "0187": "Vaxholm",
    "0188": "Norrtälje",
    "0191": "Sigtuna",
    "0192": "Nynäshamn",
    "0305": "Håbo",
    "0319": "Älvkarleby",
    "0330": "Knivsta",
    "0331": "Heby",
    "0360": "Tierp",
    "0380": "Uppsala",
    "0381": "Enköping",
    "0382": "Östhammar",
    "0428": "Vingåker",
    "0461": "Gnesta",
    "0480": "Nyköping",
    "0481": "Oxelösund",
    "0482": "Flen",
    "0483": "Katrineholm",
    "0484": "Eskilstuna",
    "0486": "Strängnäs",
    "0488": "Trosa",
    "0509": "Ödeshög",
    "0512": "Ydre",
    "0513": "Kinda",
    "0560": "Boxholm",
    "0561": "Åtvidaberg",
    "0562": "Finspång",
    "0563": "Valdemarsvik",
    "0580": "Linköping",
    "0581": "Norrköping",
    "0582": "Söderköping",
    "0583": "Motala",
    "0584": "Vadstena",
    "0586": "Mjölby",
    "0604": "Aneby",
    "0617": "Gnosjö",
    "0642": "Mullsjö",
    "0643": "Habo",
    "0662": "Gislaved",
    "0665": "Vaggeryd",
    "0680": "Jönköping",
    "0682": "Nässjö",
    "0683": "Värnamo",
    "0684": "Sävsjö",
    "0685": "Vetlanda",
    "0686": "Eksjö",
    "0687": "Tranås",
    "0760": "Uppvidinge",
    "0761": "Lessebo",
    "0763": "Tingsryd",
    "0764": "Alvesta",
    "0765": "Älmhult",
    "0767": "Markaryd",
    "0780": "Växjö",
    "0781": "Ljungby",
    "0821": "Högsby",
    "0834": "Torsås",
    "0840": "Mörbylånga",
    "0860": "Hultsfred",
    "0861": "Mönsterås",
    "0862": "Emmaboda",
    "0880": "Kalmar",
    "0881": "Nybro",
    "0882": "Oskarshamn",
    "0883": "Västervik",
    "0884": "Vimmerby",
    "0885": "Borgholm",
    "0980": "Gotland",
    "1060": "Olofström",
    "1080": "Karlskrona",
    "1081": "Ronneby",
    "1082": "Karlshamn",
    "1083": "Sölvesborg",
    "1214": "Svalöv",
    "1230": "Staffanstorp",
    "1231": "Burlöv",
    "1233": "Vellinge",
    "1256": "Östra Göinge",
    "1257": "Örkelljunga",
    "1260": "Bjuv",
    "1261": "Kävlinge",
    "1262": "Lomma",
    "1263": "Svedala",
    "1264": "Skurup",
    "1265": "Sjöbo",
    "1266": "Hörby",
    "1267": "Höör",
    "1270": "Tomelilla",
    "1272": "Bromölla",
    "1273": "Osby",
    "1275": "Perstorp",
    "1276": "Klippan",
    "1277": "Åstorp",
    "1278": "Båstad",
    "1280": "Malmö",
    "1281": "Lund",
    "1282": "Landskrona",
    "1283": "Helsingborg",
    "1284": "Höganäs",
    "1285": "Eslöv",
    "1286": "Ystad",
    "1287": "Trelleborg",
    "1290": "Kristianstad",
    "1291": "Simrishamn",
    "1292": "Ängelholm",
    "1293": "Hässleholm",
    "1315": "Hylte",
    "1380": "Halmstad",
    "1381": "Laholm",
    "1382": "Falkenberg",
    "1383": "Varberg",
    "1384": "Kungsbacka",
    "1401": "Härryda",
    "1402": "Partille",
    "1407": "Öckerö",
    "1415": "Stenungsund",
    "1419": "Tjörn",
    "1421": "Orust",
    "1427": "Sotenäs",
    "1430": "Munkedal",
    "1435": "Tanum",
    "1438": "Dals-Ed",
    "1439": "Färgelanda",
    "1440": "Ale",
    "1441": "Lerum",
    "1442": "Vårgårda",
    "1443": "Bollebygd",
    "1444": "Grästorp",
    "1445": "Essunga",
    "1446": "Karlsborg",
    "1447": "Gullspång",
    "1452": "Tranemo",
    "1460": "Bengtsfors",
    "1461": "Mellerud",
    "1462": "Lilla Edet",
    "1463": "Mark",
    "1465": "Svenljunga",
    "1466": "Herrljunga",
    "1470": "Vara",
    "1471": "Götene",
    "1472": "Tibro",
    "1473": "Töreboda",
    "1480": "Göteborg",
    "1481": "Mölndal",
    "1482": "Kungälv",
    "1484": "Lysekil",
    "1485": "Uddevalla",
    "1486": "Strömstad",
    "1487": "Vänersborg",
    "1488": "Trollhättan",
    "1489": "Alingsås",
    "1490": "Borås",
    "1491": "Ulricehamn",
    "1492": "Åmål",
    "1493": "Mariestad",
    "1494": "Lidköping",
    "1495": "Skara",
    "1496": "Skövde",
    "1497": "Hjo",
    "1498": "Tidaholm",
    "1499": "Falköping",
    "1715": "Kil",
    "1730": "Eda",
    "1737": "Torsby",
    "1760": "Storfors",
    "1761": "Hammarö",
    "1762": "Munkfors",
    "1763": "Forshaga",
    "1764": "Grums",
    "1765": "Årjäng",
    "1766": "Sunne",
    "1780": "Karlstad",
    "1781": "Kristinehamn",
    "1782": "Filipstad",
    "1783": "Hagfors",
    "1784": "Arvika",
    "1785": "Säffle",
    "1814": "Lekeberg",
    "1860": "Laxå",
    "1861": "Hallsberg",
    "1862": "Degerfors",
    "1863": "Hällefors",
    "1864": "Ljusnarsberg",
    "1880": "Örebro",
    "1881": "Kumla",
    "1882": "Askersund",
    "1883": "Karlskoga",
    "1884": "Nora",
    "1885": "Lindesberg",
    "1904": "Skinnskatteberg",
    "1907": "Surahammar",
    "1960": "Kungsör",
    "1961": "Hallstahammar",
    "1962": "Norberg",
    "1980": "Västerås",
    "1981": "Sala",
    "1982": "Fagersta",
    "1983": "Köping",
    "1984": "Arboga",
    "2021": "Vansbro",
    "2023": "Malung-Sälen",
    "2026": "Gagnef",
    "2029": "Leksand",
    "2031": "Rättvik",
    "2034": "Orsa",
    "2039": "Älvdalen",
    "2061": "Smedjebacken",
    "2062": "Mora",
    "2080": "Falun",
    "2081": "Borlänge",
    "2082": "Säter",
    "2083": "Hedemora",
    "2084": "Avesta",
    "2085": "Ludvika",
    "2101": "Ockelbo",
    "2104": "Hofors",
    "2121": "Ovanåker",
    "2132": "Nordanstig",
    "2161": "Ljusdal",
    "2180": "Gävle",
    "2181": "Sandviken",
    "2182": "Söderhamn",
    "2183": "Bollnäs",
    "2184": "Hudiksvall",
    "2260": "Ånge",
    "2262": "Timrå",
    "2280": "Härnösand",
    "2281": "Sundsvall",
    "2282": "Kramfors",
    "2283": "Sollefteå",
    "2284": "Örnsköldsvik",
    "2303": "Ragunda",
    "2305": "Bräcke",
    "2309": "Krokom",
    "2313": "Strömsund",
    "2321": "Åre",
    "2326": "Berg",
    "2361": "Härjedalen",
    "2380": "Östersund",
    "2401": "Nordmaling",
    "2403": "Bjurholm",
    "2404": "Vindeln",
    "2409": "Robertsfors",
    "2417": "Norsjö",
    "2418": "Malå",
    "2421": "Storuman",
    "2422": "Sorsele",
    "2425": "Dorotea",
    "2460": "Vännäs",
    "2462": "Vilhelmina",
    "2463": "Åsele",
    "2480": "Umeå",
    "2481": "Lycksele",
    "2482": "Skellefteå",
    "2505": "Arvidsjaur",
    "2506": "Arjeplog",
    "2510": "Jokkmokk",
    "2513": "Överkalix",
    "2514": "Kalix",
    "2518": "Övertorneå",
    "2521": "Pajala",
    "2523": "Gällivare",
    "2560": "Älvsbyn",
    "2580": "Luleå",
    "2581": "Piteå",
    "2582": "Boden",
    "2583": "Haparanda",
    "2584": "Kiruna",
}

# Genitive / alternative forms that cannot be derived by stripping a trailing "s".
KOMMUN_ALIASES = {
    "falu": "2080",
}


def _fold(text: str) -> str:
    """Lowercase and strip diacritics (å/ä -> a, ö -> o, é -> e)."""
    text = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in text if not unicodedata.combining(c))


def _clean_kommun(name: str) -> str:
    name = re.sub(r"\s+", " ", name.casefold().replace("-", " ")).strip()
    name = re.sub(r"^region\s+", "", name)
    name = re.sub(r"\s+(kommun|stad|kommun och stad|municipality)$", "", name)
    return name.strip()


_KOMMUN_BY_NAME = {_clean_kommun(n): c for c, n in KOMMUNER.items()}


def resolve_kommun(kommun: str | int) -> str:
    """Return the 4-digit SCB code for a municipality name or code."""
    value = str(kommun).strip()
    if value.isdigit():
        code = value.zfill(4)
        if code in KOMMUNER:
            return code
        raise SourceArgumentNotFound(
            "kommun", kommun, "this is not a valid Swedish municipality code."
        )

    name = _clean_kommun(value)
    candidates = [name]
    if name.endswith("s"):
        candidates.append(name[:-1])  # "Stockholms stad" -> "stockholm"
    for candidate in candidates:
        if candidate in _KOMMUN_BY_NAME:
            return _KOMMUN_BY_NAME[candidate]
        if candidate in KOMMUN_ALIASES:
            return KOMMUN_ALIASES[candidate]

    # Fallback: compare without diacritics, but only accept an unambiguous hit
    # ("Habo" and "Håbo" are two different municipalities).
    for candidate in candidates:
        folded = [c for n, c in _KOMMUN_BY_NAME.items() if _fold(n) == _fold(candidate)]
        if len(folded) == 1:
            return folded[0]

    suggestions = difflib.get_close_matches(
        value, list(KOMMUNER.values()), n=10, cutoff=0.6
    )
    raise SourceArgumentNotFoundWithSuggestions("kommun", kommun, suggestions)


def _norm_address(text: str) -> str:
    text = re.sub(r"\s+", " ", text.casefold()).strip()
    text = re.sub(r"\s*,\s*", ", ", text)
    return re.sub(r"(\d)\s+([a-zåäö])\b", r"\1\2", text)  # "3 A" -> "3a"


class Source:
    def __init__(
        self,
        kommun: str | int | None = None,
        address: str | None = None,
        source_id: str | None = None,
        ref: str | None = None,
    ):
        self._source_id = source_id.strip() if source_id else None
        self._ref = ref.strip() if ref else None
        self._kommun = kommun
        self._address = address.strip() if address else None

        if bool(self._source_id) != bool(self._ref):
            missing = "ref" if self._source_id else "source_id"
            raise SourceArgumentRequired(
                missing, "source_id and ref must be provided together"
            )
        if not self._ref:
            if kommun is None or str(kommun).strip() == "":
                raise SourceArgumentRequired(
                    "kommun", "a municipality is required to search the address"
                )
            if not self._address:
                raise SourceArgumentRequired(
                    "address", "an address is required to fetch the schedule"
                )
            if len(self._address) < 3:
                raise SourceArgumentNotFound(
                    "address", address, "the address must be at least 3 characters."
                )
            self._kommun_code = resolve_kommun(kommun)

    def _get(self, path: str, params: dict) -> requests.Response:
        return requests.get(
            f"{API_URL}/{path}", params=params, headers=HEADERS, timeout=30
        )

    def _search(self, query: str) -> list[dict]:
        r = self._get("search", {"kommun": self._kommun_code, "q": query})
        if r.status_code == 400:
            raise SourceArgumentNotFound(
                "kommun", self._kommun, "this is not a valid municipality."
            )
        r.raise_for_status()
        data = r.json()
        if data.get("supported") is False:
            raise SourceArgumentNotFound(
                "kommun",
                self._kommun,
                f"{KOMMUNER[self._kommun_code]} is not (yet) covered by Sopdag, "
                "see https://sopdag.se for the list of supported municipalities.",
            )
        return data.get("hits") or []

    def _find_candidates(self) -> list[dict]:
        """Return search hits that exactly match the configured address."""
        assert self._address is not None
        hits = self._search(self._address)
        if not hits and "," in self._address:
            # retry with the street part only, the locality may be spelled differently
            hits = self._search(self._address.split(",")[0].strip())
        if not hits:
            raise SourceArgumentNotFound(
                "address",
                self._address,
                "please check the address on https://sopdag.se.",
            )

        wanted = _norm_address(self._address)
        exact = [
            h
            for h in hits
            if wanted
            in (
                _norm_address(h.get("label", "")),
                _norm_address(h.get("street", "")),
            )
        ]
        if not exact:
            raise SourceArgumentNotFoundWithSuggestions(
                "address", self._address, list(dict.fromkeys(h["label"] for h in hits))
            )

        labels = list(dict.fromkeys(h["label"] for h in exact))
        if len(labels) > 1:
            # e.g. "Storgatan 1" exists in several localities of the municipality
            raise SourceArgAmbiguousWithSuggestions("address", self._address, labels)
        # One label, possibly several refs (e.g. "Storgatan 1" and "Storgatan 1A"
        # both labelled "Storgatan 1"); they are tried in the order Sopdag returns.
        return exact

    def _schedule(self, source_id: str, ref: str) -> dict | None:
        """Return the schedule, or None if Sopdag has no dates for the address."""
        r = self._get("schedule", {"source": source_id, "ref": ref})
        if r.status_code in (404, 422):
            return None
        r.raise_for_status()
        return r.json()["schedule"]

    def fetch(self) -> list[Collection]:
        if self._ref:
            assert self._source_id is not None
            schedule = self._schedule(self._source_id, self._ref)
            if schedule is None:
                raise SourceArgumentNotFound(
                    "ref",
                    self._ref,
                    "Sopdag has no collection dates for this source_id/ref.",
                )
            entries = self._parse(schedule)
            if not entries:
                raise SourceArgumentNotFound(
                    "ref",
                    self._ref,
                    "Sopdag currently lists no collection dates for this address.",
                )
            return entries

        found_schedule = False
        for hit in self._find_candidates():
            schedule = self._schedule(hit["sourceId"], hit["ref"])
            if schedule is None:
                continue
            found_schedule = True
            entries = self._parse(schedule)
            if entries:
                return entries

        if found_schedule:
            message = "Sopdag currently lists no collection dates for this address."
        else:
            message = (
                "the waste operator publishes no collection dates for this "
                "address (common for apartment buildings and businesses)."
            )
        raise SourceArgumentNotFound("address", self._address, message)

    def _parse(self, schedule: dict) -> list[Collection]:
        entries: list[Collection] = []
        seen: set[tuple[date, str]] = set()
        for container in schedule.get("containers") or []:
            waste_type, icon = self._waste_type(container)
            for pickup in container.get("pickups") or []:
                if pickup.get("cancelled") or pickup.get("status") == "cancelled":
                    continue
                pickup_date = date.fromisoformat(pickup["date"])
                if (pickup_date, waste_type) in seen:
                    continue  # several identical bins at the same address
                seen.add((pickup_date, waste_type))
                entries.append(Collection(date=pickup_date, t=waste_type, icon=icon))
        return entries

    @staticmethod
    def _waste_type(container: dict) -> tuple[str, Icons]:
        fractions = [f for f in container.get("fractions") or [] if f]
        names = [FRACTIONS.get(f, (f, None))[0] for f in fractions]
        label = (container.get("label") or "").strip() or ", ".join(names) or "Avfall"

        lowered = label.casefold()
        if names and not all(
            FRACTION_STEMS.get(f, f).casefold() in lowered for f in fractions
        ):
            label = f"{label} ({', '.join(names)})"

        if len(fractions) == 1:
            icon = ICON_MAP.get(fractions[0], Icons.GENERAL_WASTE)
        elif "rest" in fractions:
            icon = Icons.GENERAL_WASTE
        elif "mat" in fractions:
            icon = Icons.BIO_KITCHEN
        elif fractions:
            icon = Icons.RECYCLING
        else:
            icon = Icons.GENERAL_WASTE
        return label, icon
