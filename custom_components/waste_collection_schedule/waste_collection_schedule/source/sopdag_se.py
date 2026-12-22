"""Source for Sopdag (sopdag.se), Sweden.

Sopdag collects household waste collection dates from the municipal waste
operators and publishes them through a public JSON API, described at
https://sopdag.se/api/v1/openapi.json (60 requests per minute per IP):

    /search?kommun=<SCB code>&q=<address>    the matching addresses
    /schedule?source=<operator>&ref=<ref>    the bins of one address

An operator may register one address several times, with the bins split between
the entries (residual waste under one ref, food waste under another), so every
ref behind the configured address is fetched and the bins are merged.
"""

import difflib
import re
from typing import ClassVar, TypedDict, final

from waste_collection_schedule import (
    date_parsers,
    lookups,
    parsers,
    preprocessors,
    regions,
    retrievers,
)
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    alternatives,
    municipality,
    street_address,
    text_field,
)
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.transformers import JsonTransformer

_API = "https://sopdag.se/api/v1"

# The API takes the municipality as its official SCB code (kommunkod) only.
_MUNICIPALITIES = {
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

# Genitives ("Falu kommun") other than the regular name + "s".
_GENITIVES = {"falu": "falun"}


class _Pickup(TypedDict):
    date: str


class _Container(TypedDict):
    label: str
    fractions: list[str]
    pickups: list[_Pickup]


def _municipality_code(kommun: str | int) -> str:
    """The SCB code for a code or a name ("Falun", "Falu kommun", "Region Gotland")."""
    name = lookups.normalize_text(kommun)
    if name.zfill(4) in _MUNICIPALITIES:
        return name.zfill(4)
    name = re.sub(r"^region | (kommun|stad)$", "", name)
    name = _GENITIVES.get(name, name)
    # Accents are only ignored when the exact name is unknown: Habo and Håbo are
    # two municipalities.
    for normalize in (lookups.normalize_text, lookups.normalize_loose):
        for code, known in _MUNICIPALITIES.items():
            if normalize(name) in (normalize(known), f"{normalize(known)}s"):
                return code
    raise SourceArgumentNotFoundWithSuggestions(
        "kommun",
        kommun,
        difflib.get_close_matches(str(kommun), _MUNICIPALITIES.values(), n=5),
    )


def _normalize_address(text: str) -> str:
    """Ignore case, punctuation and the space in "3 A"."""
    text = re.sub(r"\W+", " ", lookups.normalize_text(text)).strip()
    return re.sub(r"(\d) (?=[^\W\d]\b)", r"\1", text)


def _address_refs(response, kommun, address: str, **_) -> list[tuple[str, str]]:
    """Every (source id, ref) registered for the one address configured."""
    data = response.json()
    if not data["supported"]:
        raise SourceArgumentNotFound(
            "kommun",
            kommun,
            "Sopdag has no address search for this municipality, "
            "see https://sopdag.se for the ones it covers.",
        )
    hits = data["hits"]
    if not hits:
        raise SourceArgumentNotFound(
            "address", address, "please check the address on https://sopdag.se."
        )

    wanted = _normalize_address(address)
    matches = [
        hit
        for hit in hits
        if wanted
        in (_normalize_address(hit["label"]), _normalize_address(hit["street"]))
    ]
    labels = list(dict.fromkeys(hit["label"] for hit in matches or hits))
    if not matches:
        raise SourceArgumentNotFoundWithSuggestions("address", address, labels)
    if len(labels) > 1:  # the same street and number in several localities
        raise SourceArgAmbiguousWithSuggestions("address", address, labels)
    return [(hit["sourceId"], hit["ref"]) for hit in matches]


def _unknown_source_id(response, source: BaseSource | None = None) -> list:
    """404: Sopdag has no operator with this id (422: no dates for the address)."""
    raise SourceArgumentNotFound(
        "source_id",
        source.params.get("source_id") if source is not None else None,
        "please check the source id on https://sopdag.se.",
    )


def _streams(container, _source) -> list[str]:
    """The waste streams of a bin; its label where Sopdag could not classify it."""
    label = container["label"]
    return [
        label if fraction == "okand" else fraction
        for fraction in container["fractions"]
    ] or [label]


def _require_dates(records, source: BaseSource | None = None) -> list[dict]:
    """Like RAISE_ON_EMPTY, but blames the argument the user filled in."""
    rows = list(records)
    if not rows:
        params = source.params if source is not None else {}
        argument = "ref" if params.get("ref") else "address"
        raise SourceArgumentNotFound(
            argument,
            params.get(argument),
            "the waste operator publishes no collection dates for this address "
            "(common for apartment buildings and businesses).",
        )
    return rows


@final
class Source(BaseSource):
    TITLE = "Sopdag"
    DESCRIPTION = "Waste collections in Swedish municipalities covered by sopdag.se."
    URL = "https://sopdag.se"
    COUNTRY = "se"
    RAISE_ON_EMPTY = True
    # Coloured and clear glass, or paper and newspapers, are often emptied
    # together; the bin's own label is kept as the description.
    IGNORE_DUPLICATES_DEFAULT = True

    SOURCE_CODEOWNERS: ClassVar[list] = ["@echopro-create"]

    TEST_CASES: ClassVar[dict] = {
        "Jönköping, four-compartment bins": {
            "kommun": "Jönköping",
            "address": "Björkvägen 3, Jönköping",
        },
        "Skellefteå, SCB code": {
            "kommun": 2482,
            "address": "Kanalgatan 7, Skellefteå",
        },
        "Västerås": {"kommun": "Västerås stad", "address": "Skolgatan 4"},
        "Stockholm": {
            "kommun": "Stockholms stad",
            "address": "Björkvägen 3, Enskede",
        },
        "Malmö, bins split over several refs": {
            "kommun": "Malmö",
            "address": "Storgatan 18",
        },
        "Falun": {"kommun": "Falu kommun", "address": "Vasagatan 23"},
        "Falun, source_id and ref": {
            "source_id": "fev",
            "ref": "Slaggatan 14|FALUN",
        },
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Municipality not covered": {"kommun": "Göteborg", "address": "Storgatan 1"},
        "Unknown address": {"kommun": "Falun", "address": "Vasagatan 999"},
        "Unknown house number": {"kommun": "Jönköping", "address": "Storgatan 1"},
        "Ambiguous address": {"kommun": "Jönköping", "address": "Björkvägen 3"},
        "Address without dates": {
            "kommun": "Stockholm",
            "address": "Storgatan 1, Stockholm",
        },
        "Unknown source id": {"source_id": "falun", "ref": "Slaggatan 14|FALUN"},
    }

    PARAMS = (
        alternatives(
            [municipality("kommun"), street_address()],
            [
                text_field("source_id", "Sopdag source id"),
                text_field("ref", "Sopdag address reference"),
            ],
        ),
    )

    REGIONS = regions.from_yaml("sopdag_se", kommun="kommun")

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.FOOD_WASTE,
        wt.PAPER,
        wt.PLASTIC,
        wt.METAL,
        wt.GLASS,
        wt.GARDEN_WASTE,
        wt.RECYCLABLES,
        wt.OTHER,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Search for your address on https://sopdag.se. Enter the municipality "
            "(name or 4-digit SCB code) and the address as shown there, e.g. "
            "'Slaggatan 14, Falun'. Alternatively, leave both empty and enter the "
            "source id and address reference from Sopdag's API. Sopdag is an "
            "independent third-party aggregator, not a waste operator. Your "
            "operator may also have a dedicated source here; prefer that one if "
            "it works for your address. Please report wrong or missing dates to "
            "Sopdag: kontakt@sopdag.se."
        ),
        "sv": (
            "Sök adressen på https://sopdag.se. Ange kommun (namn eller "
            "fyrsiffrig kommunkod) och adressen "
            "som den visas där, t.ex. "  # codespell:ignore som
            "'Slaggatan 14, Falun'. Alternativt kan du lämna båda tomma och ange "
            "käll-id och adressreferens från Sopdags API. Sopdag är en "
            "oberoende tjänst som samlar uppgifter från flera avfallsbolag. "  # codespell:ignore som
            "Ditt avfallsbolag kan också ha en egen källa här; välj i så fall "
            "den om den fungerar för din adress. Fel eller saknade datum "  # codespell:ignore adress
            "anmäler du till Sopdag: kontakt@sopdag.se."
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(
            f"{_API}/search",
            params=lambda kommun, address, **_: {
                "kommun": _municipality_code(kommun),
                "q": address,
            },
            given=lambda source_id, ref, **_: [(source_id, ref)] if ref else None,
            pick=_address_refs,
        ),
        targets=lambda source, refs: refs,
        # 422 means "no dates for this ref"; the parser raises on the rest.
        fetch=retrievers.Request(
            f"{_API}/schedule",
            params=lambda target, refs, **_: {"source": target[0], "ref": target[1]},
            raise_for_status=False,
        ),
    )

    parse = parsers.RoutedResponses(
        route=lambda r: {404: "unknown_source_id", 422: "no_dates"}.get(
            r.status_code, "schedule"
        ),
        parsers={
            "unknown_source_id": _unknown_source_id,
            "no_dates": lambda response, source=None: [],
            "schedule": parsers.JsonParser(
                "schedule", "containers", shape=list[_Container], raise_for_status=True
            ),
        },
    )

    preprocess = preprocessors.Compose(
        preprocessors.ExplodeList("pickups", into="pickup"),
        preprocessors.ExplodeList(_streams, into="stream"),
        # An address with several identical bins lists each of them.
        preprocessors.Deduplicate(
            key=lambda r: (r["pickup"]["date"], r["stream"], r["label"])
        ),
        _require_dates,
    )

    transform = JsonTransformer(
        date_key=lambda record: record["pickup"]["date"],
        type_key="stream",
        description_key="label",
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        type_value_map={
            "rest": wt.GENERAL_WASTE,
            "mat": wt.FOOD_WASTE,
            "papper": wt.PAPER,
            "tidningar": wt.PAPER,
            "plast": wt.PLASTIC,
            "metall": wt.METAL,
            "glas": wt.GLASS,
            "glas_fargat": wt.GLASS,
            "glas_ofargat": wt.GLASS,
            "tradgard": wt.GARDEN_WASTE,
            # A four-compartment bin whose contents the operator does not list.
            "fyrfack": wt.RECYCLABLES,
            # Septic sludge and grease separators.
            "slam": wt.OTHER,
        },
    )
