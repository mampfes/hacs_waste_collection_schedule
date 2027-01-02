"""Standard waste collection type definitions + multilingual resolution.

Each WasteType is a canonical category with a stable id, icon, colour, localised
display ``names`` and a set of ``aliases`` (known labels/synonyms per language).

Sources do NOT need to hand-map every local label. ``resolve(label)`` matches a
raw label (in any supported language) against names + aliases and returns the
canonical WasteType. A label that genuinely isn't recognised is preserved
verbatim via ``preserved(label)`` (shown as-is, never silently turned into
"Other"), and a warning is logged so the alias can be curated in.
"""

import logging
from dataclasses import dataclass, field

_LOGGER = logging.getLogger(__name__)

# Languages every canonical WasteType is translated into, matching the project's
# config-flow translation set (en/de/it/fr/nl). The display name is localised
# server-side from the Home Assistant UI language because the type appears in
# free-text surfaces (calendar event summaries, composed sensor states, list
# attributes) that HA does not localise per-user; an enum/translation_key state
# would only cover a fixed value set and not these surfaces. Any HA language
# outside this set falls back to English. Add a language here AND to the
# config-flow allowlist (update_docu_links.LANGUAGES) to keep the two in step.
SUPPORTED_LANGUAGES = (
    "en",
    "de",
    "fr",
    "it",
    "nl",
    "sl",
    "da",
    "fi",
    "sv",
    "nb",
    "sk",
    "hr",
    "pl",
    "es",
    "eu",
    "hu",
)


@dataclass(frozen=True)
class WasteType:
    """A standard waste collection category."""

    id: str
    icon: str
    color: str
    names: dict[str, str]
    # Known labels/synonyms per language, used by resolve(). Unambiguous only:
    # avoid region-ambiguous labels (e.g. "green bin") that map differently.
    aliases: dict[str, list[str]] = field(default_factory=dict)
    # Whether resolve() may match this type's names and aliases. False makes
    # it source-mapped: a source only gets it through its own type_value_map.
    # Use False when a label is context-dependent (e.g. "Plastic" is the whole
    # recycling round for one provider and a separate plastic-only round for
    # another), so adding the type cannot change what resolve() returns for
    # existing sources.
    auto_resolve: bool = True


DEFAULT_DISPLAY_LANGUAGE = "en"


def normalize_language(language: str | None) -> str:
    """Base language code for display names (``"fr-CA"`` -> ``"fr"``).

    Empty or ``None`` means English.
    """
    return (language or DEFAULT_DISPLAY_LANGUAGE).split("-")[0].lower()


def display_name(
    waste_type: "WasteType", language: str | None = DEFAULT_DISPLAY_LANGUAGE
) -> str:
    """A WasteType's name in ``language``, else English, else its id.

    The language is always passed explicitly; there is no process-wide
    display language (#7025). Home Assistant reads it from
    ``hass.config.language`` on the event loop and hands it to the
    ``SourceShell``, which binds it to the collections it fetched, so a fetch
    on an executor thread cannot see another entry's language.
    """
    names = waste_type.names
    return names.get(normalize_language(language)) or names.get("en") or waste_type.id


GENERAL_WASTE = WasteType(
    id="general_waste",
    icon="mdi:trash-can",
    color="#6B6B6B",
    names={
        "fi": "Sekajäte",
        "sv": "Restavfall",
        "nb": "Restavfall",
        "en": "General Waste",
        "de": "Restmüll",
        "fr": "Ordures ménagères",
        "it": "Rifiuto indifferenziato",
        "nl": "Restafval",
        "sl": "Mešani komunalni odpadki",
        "da": "Restaffald",
        "sk": "Zmesový komunálny odpad",
        "hr": "Miješani komunalni otpad",
        "pl": "Zmieszane odpady komunalne",
        "es": "Fracción resto",
        "eu": "Errefusa",
        "hu": "Vegyes hulladék",
    },
    aliases={
        "en": [
            "residual waste",
            "rubbish",
            "refuse",
            "trash",
            "garbage",
            "domestic waste",
            "diapers",
        ],
        "de": [
            "restabfall",
            "graue tonne",
            "schwarze tonne",
            "hausmüll",
            "hauskehricht",
            "restmülltonne",
            "restmuell",
            # Frequency-suffixed AWIDO labels, Rems-Murr-Kreis (rmk)
            "restmülltonne 2-wöchentliche leerung",
            "restmülltonne 4-wöchentliche leerung",
            "restmüllcontainer wöchentliche leerung",
            "restmüllcontainer 2-wöchentliche leerung",
            "restabfalltonne",
            "restmüllcontainer",
            "restabfallcontainer",
            "windeltonne",
        ],
        "fr": ["déchets résiduels", "ordures"],
        "it": ["indifferenziato", "secco", "secco residuo"],
        "nl": ["restafval", "restafvalcontainer"],
        "sl": ["mešani komunalni odpadki", "mešani odpadki", "mesani", "mko", "ost."],
        "da": ["restaffald", "rest affald", "rest efter sortering", "rest"],
        "nb": ["restavfall", "restavfall til forbrenning"],
        "hr": [
            "miješani komunalni otpad (mko)",
            "mko",
            "miješani otpad",
            "ostali komunalni otpad",
            "komunalni otpad",
        ],
        "hu": ["kommunális hulladék", "háztartási hulladék"],
    },
)

RECYCLABLES = WasteType(
    id="recyclables",
    icon="mdi:recycle",
    color="#2196F3",
    names={
        "fi": "Kierrätettävä jäte",
        "sv": "Förpackningar",
        "nb": "Gjenvinning",
        "en": "Recycling",
        "de": "Wertstoffe",
        "fr": "Recyclage",
        "it": "Differenziata",
        "nl": "Recycling",
        "sl": "Mešana embalaža",
        "da": "Genanvendeligt affald",
        "sk": "Recyklovateľný odpad",
        "hr": "Ambalažni otpad",
        "pl": "Odpady recyklingowe",
        "es": "Residuos reciclables",
        "eu": "Hondakin birziklagarriak",
        "hu": "Szelektív hulladék",
    },
    aliases={
        "en": [
            "recyclables",
            "recycle",
            "mixed recycling",
            "commingled",
            "containers",
            "packaging",
        ],
        "de": [
            "wertstofftonne",
            "gelber sack",
            "gelber sack-leichtverpackung",
            "gelbe tonne",
            "gelber sack/gelbe tonne",
            "gelber sack / gelbe tonne",
            "gelbe tonne/gelber sack",
            "gelbe tonne / gelber sack",
            "gelbe tonne/säcke",
            "gelbe tonne / säcke",
            "gelbe säcke",
            "gelbe saecke",
            "verpackungstonne",
            "gelbe tonne/sack",
            "gelber sack/tonne",
            "gelber sack / tonne",
            "gelber container",
            "gelbe tonne / container",
            "gelbe wertstoffbehälter",
            "gelber wertstoffbehälter",
            "leichtverpackungen",
            "leichtverpackungen (gelber sack)",
            "leicht- und metallverp.",
            "dsd",  # Duales System Deutschland, the packaging round
            "wertstoff",
            "wertstoffcontainer",
            "leicht- und metallverpackungen",
            "leicht- u. metallverpackungen",
            "metallverpackungen",
            "lvp",
            "verpackungen",
            "wertstoffsack",
            "kunststoffe & metalle",
            # Silage wrap and the other agricultural films rural Austrian and
            # German municipalities collect for plastics recycling.
            "silofolie",
            "silofolien",
            "landwirtschaftsfolien",
        ],
        "fr": ["recyclables", "emballages", "tri sélectif", "bac jaune"],
        "it": ["imballaggi", "plastica e lattine", "multimateriale"],
        "nl": ["pmd", "plastic", "verpakkingen", "plastic verpakkingen"],
        "sl": ["mešana embalaža", "embalaža", "embalaza", "emb", "emb."],
        "da": ["genbrug"],
        "hr": [
            "reciklabilni otpad",
            "ambalaža",
            "reciklaža",
            "miješana ambalaža",
        ],
        "hu": ["szelektív", "szelektív hulladékgyűjtés"],
    },
)

ORGANIC = WasteType(
    id="organic",
    icon="mdi:leaf",
    color="#4CAF50",
    names={
        "fi": "Biojäte",
        "sv": "Organiskt avfall",
        "nb": "Bioavfall",
        "en": "Organic Waste",
        "de": "Biomüll",
        "fr": "Biodéchets",
        "it": "Organico",
        "nl": "GFT-afval",
        "sl": "Biološki odpadki",
        "da": "Organisk affald",
        "sk": "Biologický odpad",
        "hr": "Biorazgradivi otpad",
        "pl": "Odpady biodegradowalne",
        "es": "Residuos orgánicos",
        "eu": "Hondakin organikoak",
        "hu": "Biohulladék",
    },
    aliases={
        "en": ["organic", "biowaste", "fogo", "food and garden"],
        "de": [
            "bioabfall",
            "bioabfälle",
            "biotonne",
            "bio",
            "komposttonne",
            "bioenergietonne",
            "biogut",
            "bioabfalltonne",
            "saisonbiotonne",
            "bioabfall-saison",
        ],
        "fr": ["déchets organiques"],
        "it": ["umido", "frazione organica"],
        "nl": ["gft", "groente fruit tuinafval", "bioafval"],
        "sl": [
            "biološki odpadki",
            "bio odpadki",
            "biološki",
            "bioloski",
            "bio",
            "bio.",
        ],
        "da": ["organisk"],
        "hr": [
            "biootpad",
            "biološki otpad",
            "organski otpad",
        ],
    },
)

PAPER = WasteType(
    id="paper",
    icon="mdi:package-variant",
    color="#795548",
    names={
        "fi": "Paperi ja kartonki",
        "sv": "Papper och kartong",
        "nb": "Papp og papir",
        "en": "Paper & Cardboard",
        "de": "Altpapier",
        "fr": "Papier",
        "it": "Carta e cartone",
        "nl": "Papier en karton",
        "sl": "Papir",
        "da": "Pap og papir",
        "sk": "Papier",
        "hr": "Papir i karton",
        "pl": "Papier i tektura",
        "es": "Papel y cartón",
        "eu": "Papera eta kartoia",
        "hu": "Papír és karton",
    },
    aliases={
        "en": ["paper", "cardboard", "paper and card", "blue bin"],
        "de": [
            "papier",
            "papiertonne",
            "papiertonne 1100",  # 1,100 l container, Nürnberg (#8388)
            "altpapiertonne",
            "altpapier, papiertonne",
            "altpapier blaue tonne",
            "papierabfuhr",
            "papierbündel",
            "blaue tonne",
            "pappe",
            "papier und pappe",
            "papier & pappe",
            "papier, pappe, kartonagen",
            "papier, pappe und kartonagen",
            "pappe, papier und kartonage",
            "papierabfall",
            "papiercontainer",
            "papiersammlung",
            "papiertonne / container",
            "kartonagensammlung",
            "ppk",
        ],
        "fr": ["carton", "papiers", "papier et carton"],
        "it": ["carta", "cartone"],
        "nl": ["papier", "oud papier", "karton"],
        "sl": ["papir", "papir in karton", "karton", "pap", "pap."],
        "da": ["papir", "pap"],
        "nb": [
            "papir",
            "papp og papir",
            "papir og papp",
            "papp",
            "papp/papir",
            "papiravfall",
            "papir, papp og kartong",
            "papp, papir og kartong",
        ],
        "hr": [
            "papir",
            "karton",
            "papir i karton",
        ],
        "hu": ["papír", "papírhulladék"],
    },
)

GLASS = WasteType(
    id="glass",
    icon="mdi:bottle-wine",
    color="#009688",
    names={
        "fi": "Lasi",
        "sv": "Glasförpackningar",
        "nb": "Glassemballasje",
        "en": "Glass",
        "de": "Glas",
        "fr": "Verre",
        "it": "Vetro",
        "nl": "Glas",
        "sl": "Steklo",
        "da": "Glas",
        "sk": "Sklo",
        "hr": "Staklo",
        "pl": "Szkło",
        "es": "Vidrio",
        "eu": "Beira",
        "hu": "Üveg",
    },
    aliases={
        "en": ["glass bottles"],
        "de": ["altglas", "glascontainer"],
        "it": ["vetro e lattine"],
        "nl": ["glasbak"],
        "sl": ["steklo", "stek."],
        "da": ["glasflasker", "glasbeholdere"],
        "hr": [
            "staklena ambalaža",
            "staklo",
        ],
        "hu": ["üveghulladék"],
    },
)

FOOD_WASTE = WasteType(
    id="food_waste",
    icon="mdi:food-apple",
    color="#FF9800",
    names={
        "fi": "Ruokajäte",
        "sv": "Matavfall",
        "nb": "Matavfall",
        "en": "Food Waste",
        "de": "Lebensmittelabfall",
        "fr": "Déchets alimentaires",
        "it": "Rifiuto alimentare",
        "nl": "Etensresten",
        "sl": "Ostanki hrane",
        "da": "Madaffald",
        "sk": "Kuchynský bioodpad",
        "hr": "Kuhinjski otpad",
        "pl": "Odpady kuchenne",
        "es": "Residuos alimentarios",
        "eu": "Elikagai-hondakinak",
        "hu": "Élelmiszer-hulladék",
    },
    aliases={
        "en": ["food", "food scraps", "food caddy"],
        "de": ["speisereste", "küchenabfälle"],
        "it": ["scarti alimentari"],
        "nl": ["etensresten", "voedselresten", "keukenafval"],
        "sl": ["ostanki hrane", "kuhinjski odpadki"],
        "da": ["mad", "madaffald"],
        "nb": ["matavfall", "våtorganisk", "våtorganisk avfall"],
        "hr": [
            "prehrambeni otpad",
            "biootpad iz kuhinje",
            "kuhinjski biootpad",
            "ostaci hrane",
        ],
        "hu": ["élelmiszerhulladék", "konyhai hulladék"],
    },
)

GARDEN_WASTE = WasteType(
    id="garden_waste",
    icon="mdi:tree",
    color="#2E7D32",
    names={
        "fi": "Puutarhajäte",
        "sv": "Trädgårdsavfall",
        "nb": "Hageavfall",
        "en": "Garden Waste",
        "de": "Grünschnitt",
        "fr": "Déchets verts",
        "it": "Rifiuto verde",
        "nl": "Tuinafval",
        "sl": "Zeleni odrez",
        "da": "Haveaffald",
        "sk": "Záhradný bioodpad",
        "hr": "Vrtni otpad",
        "pl": "Odpady zielone",
        "es": "Residuos de jardinería",
        "eu": "Lorategiko hondakinak",
        "hu": "Zöldhulladék",
    },
    aliases={
        "en": [
            "green waste",
            "garden",
            "yard waste",
            "yard trimmings",
            "grass clippings",
            "christmas tree",
            "christmas trees",
            "leaves",
        ],
        "de": [
            "gartenabfall",
            "grünabfall",
            "gartenabfälle",
            "baum- und strauchschnitt",
            "strauchschnitt",
            "strauchschnittsammlung",
            "grünschnittsammlung",
            "laub",
            "laubsäcke",
            "abfuhr laubsäcke",
            "abfuhr weihnachtsbäume",
            "weihnachtsbäume",
            "weihnachtsbaum",
            "tannenbaum",
            "tannenbäume",
            "christbaum",
            "christbäume",
            "christbaumsammlung",
            "sammlung tannenbäume",
            "gehölzschnitt",
            "grüngutbündelsammlung",
            "grüngut",
            "grünabfallsammlung",
            "baumschnitt",
            "häckselgut",
            "strauchgut",
            "strauchwerkbündel",
            "laubsammlung",
            "mobile laubsammlung",
            "weihnachtsbaumabfuhr",
            "weihnachtsbaumabholung",
            "weihnachtsbaumsammlung",
            "weihnachtsbaum-sammlung",
            "sammlung weihnachtsbäume",
            "christbaumabfuhr",
            "christbaumabholung",
            "grünschnitt / weihnachtsbäume",
            "tannenbaumabfuhr",
            "gruenschnitt-strassensammlung",
        ],
        "fr": ["déchets de jardin", "sapins de noël"],
        "it": ["sfalci e potature", "verde"],
        "nl": [
            "tuinafval",
            "snoeiafval",
            "groenafval",
            "takken",
            "kerstboom",
            "kerstbomen",
        ],
        "sl": ["zeleni odrez", "vrtni odpadki", "vejevje", "listje"],
        "da": ["blade", "have affald"],
        "nb": ["hageavfall", "juletre"],
        "hr": [
            "zeleni otpad",
            "zelena biomasa",
            "otpad iz vrta",
            "zeleno rezanje",
            "lišće",
        ],
        "hu": ["zöld hulladék", "kerti hulladék"],
    },
)

BULKY_WASTE = WasteType(
    id="bulky_waste",
    icon="mdi:sofa",
    color="#607D8B",
    names={
        "fi": "Suurikokoinen jäte",
        "sv": "Grovavfall",
        "nb": "Grovavfall",
        "en": "Bulky Waste",
        "de": "Sperrmüll",
        "fr": "Encombrants",
        "it": "Ingombranti",
        "nl": "Grofvuil",
        "sl": "Kosovni odpadki",
        "da": "Storskrald",
        "sk": "Objemný odpad",
        "hr": "Glomazni otpad",
        "pl": "Odpady wielkogabarytowe",
        "es": "Residuos voluminosos",
        "eu": "Hondakin handiak",
        "hu": "Lomtalanítás",
    },
    aliases={
        "en": ["bulky", "bulk waste", "hard waste", "large items"],
        "de": ["sperrgut", "grobmüll", "sperrmüllabfuhr"],
        "fr": ["objets encombrants"],  # codespell:ignore objets
        "it": ["rifiuti ingombranti"],
        "nl": ["grofvuil", "grof huishoudelijk afval"],
        "sl": ["kosovni odpadki", "kosovni"],
        "da": ["stort affald"],
        "nb": ["grovavfall"],
        "hr": [
            "glomazni",
            "krupni otpad",
        ],
        "hu": ["lomhulladék", "lom"],
    },
)

HAZARDOUS = WasteType(
    id="hazardous",
    icon="mdi:biohazard",
    color="#E53935",
    names={
        "fi": "Vaarallinen jäte",
        "sv": "Farligt avfall",
        "nb": "Farlig avfall",
        "en": "Hazardous Waste",
        "de": "Problemstoff",
        "fr": "Déchets dangereux",
        "it": "Rifiuti pericolosi",
        "nl": "Klein chemisch afval",
        "sl": "Nevarni odpadki",
        "da": "Farligt affald",
        "sk": "Nebezpečný odpad",
        "hr": "Opasni otpad",
        "pl": "Odpady niebezpieczne",
        "es": "Residuos peligrosos",
        "eu": "Hondakin arriskutsuak",
        "hu": "Veszélyes hulladék",
    },
    aliases={
        "en": ["hazardous", "household hazardous waste", "hhw", "chemicals"],
        "de": [
            "problemstoffe",
            "schadstoff",
            "schadstoffe",
            "sonderabfall",
            "sondermüll",
            "sondermülltag",
            "schadstoffmobil",
            "giftmüll",
            "problemmüll",
            "giftmobil",
            "mobile problemabfallsammlung",
            "problemabfallsammlung",
            "problemmüllsammlung",
            "problemstoffmobil",
            "schadstoffsammlung",
            "umweltmobil",
            "mobile schadstoffsammlung",
        ],
        "fr": ["déchets toxiques"],
        "nl": ["kca", "chemisch afval", "klein chemisch afval"],
        "sl": ["nevarni odpadki"],
        "da": ["kemisk affald", "maling"],
        "nb": ["farlig avfall", "spesialavfall"],
        "hr": [
            "opasni kućanski otpad",
            "kemikalije",
        ],
    },
)

ELECTRONICS = WasteType(
    id="electronics",
    icon="mdi:television-classic",
    color="#5E35B1",
    names={
        "fi": "Sähkö- ja elektroniikkaromu",
        "sv": "Elavfall",
        "nb": "EE-avfall",
        "en": "Electronic Waste",
        "de": "Elektroschrott",
        "fr": "Déchets électroniques",
        "it": "Rifiuti elettronici",
        "nl": "Elektronisch afval",
        "sl": "Elektronski odpadki",
        "da": "Elektronikaffald",
        "sk": "Elektroodpad",
        "hr": "Elektronički otpad",
        "pl": "Elektroodpady",
        "es": "Residuos de aparatos eléctricos y electrónicos",
        "eu": "Gailu elektriko eta elektronikoen hondakinak",
        "hu": "Elektronikai hulladék",
    },
    aliases={
        "en": ["electronics", "e-waste", "weee", "white goods", "appliances"],
        "de": [
            "elektro",
            "elektrogeräte",
            "elektroaltgeräte",
            "e-schrott",
            "weiße ware",
            "weiße waren",
            "kühlgeräte",
            "elektronikschrott",
        ],
        "fr": ["deee", "électroménager"],
        "it": ["raee"],
        "nl": ["e-waste", "elektrische apparaten", "wit- en bruingoed", "elektronica"],
        "sl": ["elektronski odpadki", "e-odpadki", "odpadna električna oprema"],
        "da": ["gammel elektronik", "elektronik til genbrug"],
        "nb": ["ee-avfall", "elektrisk og elektronisk avfall"],
        "hr": [
            "ee otpad",
            "e-otpad",
            "električni i elektronički otpad",
            "elektronika",
        ],
    },
)

TEXTILES = WasteType(
    id="textiles",
    icon="mdi:hanger",
    color="#EC407A",
    names={
        "fi": "Tekstiilit",
        "sv": "Textil",
        "nb": "Tekstiler",
        "en": "Textiles",
        "de": "Altkleider",
        # "Abiti usati" (used clothing), deliberately not "Tessili". Italian
        # providers use "tessili sanitari" for nappies and hygiene absorbents,
        # which is residual waste, and naming this type "Tessili" would invite
        # someone to alias that in. Do not add "tessili" or "tessili sanitari"
        # here (#7097).
        "it": "Abiti usati",
        "fr": "Textiles",
        "nl": "Textiel",
        "sl": "Tekstil",
        "da": "Tekstiler",
        "sk": "Textil",
        "hr": "Tekstil",
        "pl": "Tekstylia",
        "es": "Textiles",
        "eu": "Ehungaiak",
        "hu": "Textil",
    },
    aliases={
        "en": [
            "textile",
            "textile collection",
            "clothing",
            "clothes",
            "clothes collection",
            "used clothing",
        ],
        # Altkleider is strictly a subset of Wertstoffe (RECYCLABLES), and some
        # providers collect it on the recycling round. Precedence: when a label
        # names clothing or textiles specifically, it is TEXTILES; RECYCLABLES
        # is for a label that names the mixed stream. A provider that really
        # collects both together maps the label in its own type_value_map.
        "de": [
            "alttextilien",
            "altkleidersammlung",
            "altkleider/textilien",
            "kleidersammlung",
            "textilien",
            "textilsammlung",
        ],
        "fr": ["vieux vêtements", "vêtements", "textiles usagés"],
        "it": ["abiti", "indumenti", "indumenti usati", "abbigliamento"],
        "nl": ["kleding", "oude kleding", "textielinzameling"],
        "sl": ["tekstil", "oblačila", "stara oblačila"],
        "da": ["tekstil", "stof"],
        "nb": ["tekstiler", "klær og sko", "tekstiler, klær og sko"],
        "hr": [
            "tekstilni otpad",
            "odjeća",
        ],
        "hu": ["textilhulladék"],
    },
)

# METAL, PLASTIC and CARTONS are source-mapped (auto_resolve=False) and carry
# no aliases (#7604). They exist for providers that collect these materials as
# separate rounds, e.g. Danish municipalities, which sort them as separate
# fractions nationwide. Precedence: RECYCLABLES stays the default. A provider
# with one recycling round is RECYCLABLES even if it labels that round
# "Plastic"; a mixed round (plastic + metal + cartons) is RECYCLABLES; cartons
# collected with paper are PAPER. Map to a specific type only when that
# material is a collection of its own, e.g. RECYCLABLES + METAL for a mixed
# round plus a separate metal round, or PLASTIC + METAL when both are
# collected separately. METAL is packaging metal (cans, tins), not scrap.
METAL = WasteType(
    id="metal",
    icon="mdi:nail",
    color="#C2C8CC",
    names={
        "fi": "Metalli",
        "sv": "Metallförpackningar",
        "nb": "Metallemballasje",
        "en": "Metal",
        "de": "Metall",
        "it": "Metallo",
        "fr": "Métal",
        "nl": "Metaal",
        "sl": "Kovina",
        "da": "Metal",
        "sk": "Kovy",
        "hr": "Metal",
        "pl": "Metale",
        "es": "Metal",
        "eu": "Metala",
        "hu": "Fém",
    },
    aliases={},
    auto_resolve=False,
)

PLASTIC = WasteType(
    id="plastic",
    icon="mdi:recycle-variant",
    color="#3587BD",
    names={
        "fi": "Muovi",
        "sv": "Plastförpackningar",
        "nb": "Plastemballasje",
        "en": "Plastic",
        "de": "Plastik",
        "it": "Plastica",
        "fr": "Plastique",
        "nl": "Plastic",
        "sl": "Plastika",
        "da": "Plastik",
        "sk": "Plast",
        "hr": "Plastika",
        "pl": "Tworzywa sztuczne",
        "es": "Plástico",
        "eu": "Plastikoa",
        "hu": "Műanyag",
    },
    aliases={},
    auto_resolve=False,
)

CARTONS = WasteType(
    id="cartons",
    icon="mdi:recycle-variant",
    color="#5D9B75",
    names={
        "fi": "Elintarvike- ja juomapakkaukset",
        "sv": "Mat- och dryckeskartonger",
        "nb": "Drikkekartong",
        "en": "Food and beverage cartons",
        "de": "Lebensmittel- und Getränkekartons",
        "it": "Cartoni per alimenti e bevande",
        "fr": "Briques alimentaires et boissons",
        "nl": "Drank- en voedselkartons",
        "sl": "Kartonska embalaža za živila in pijače",
        "da": "Mad- og drikkekartoner",
        "sk": "Nápojové kartóny",
        "hr": "Kartonska ambalaža za piće",
        "pl": "Kartony po napojach",
        "es": "Envases de cartón para alimentos y bebidas",
        "eu": "Janari- eta edari-kartoizko ontziak",
        "hu": "Élelmiszer- és italoskartonok",
    },
    aliases={},
    auto_resolve=False,
)

OTHER = WasteType(
    id="other",
    icon="mdi:calendar",
    color="#9E9E9E",
    names={
        "fi": "Muu jäte",
        "sv": "Övrigt",
        "nb": "Annet",
        "en": "Other",
        "de": "Sonstiges",
        "fr": "Autres",
        "it": "Altro",
        "nl": "Overig",
        "sl": "Drugo",
        "da": "Andet",
        "sk": "Iné",
        "hr": "Ostalo",
        "pl": "Inne",
        "es": "Otros",
        "eu": "Beste batzuk",
        "hu": "Egyéb",
    },
    auto_resolve=False,
)

ALL_TYPES = [
    GENERAL_WASTE,
    RECYCLABLES,
    ORGANIC,
    PAPER,
    GLASS,
    FOOD_WASTE,
    GARDEN_WASTE,
    BULKY_WASTE,
    HAZARDOUS,
    ELECTRONICS,
    TEXTILES,
    METAL,
    PLASTIC,
    CARTONS,
    OTHER,
]


def _norm(label: str) -> str:
    """Normalise a label for matching: trim, lower-case, collapse whitespace."""
    return " ".join(str(label).strip().lower().split())


def _build_index() -> dict[str, WasteType]:
    """Index every canonical type's display names + aliases by normalised label.

    Types with ``auto_resolve=False`` are excluded: a source reaches them only
    by mapping to them explicitly, so their names cannot collide with labels
    other types already resolve. OTHER is one of them (it's only used when a
    source maps to it explicitly), as are METAL, PLASTIC and CARTONS.
    First definition wins on collisions, with a warning, so the vocabulary stays
    unambiguous.
    """
    index: dict[str, WasteType] = {}
    for waste_type in ALL_TYPES:
        if not waste_type.auto_resolve:
            continue
        labels = list(waste_type.names.values())
        for synonyms in waste_type.aliases.values():
            labels.extend(synonyms)
        for label in labels:
            key = _norm(label)
            existing = index.get(key)
            if existing is not None and existing is not waste_type:
                _LOGGER.warning(
                    "Ambiguous waste-type alias %r (%s vs %s); keeping %s",
                    label,
                    existing.id,
                    waste_type.id,
                    existing.id,
                )
                continue
            index[key] = waste_type
    return index


_INDEX = _build_index()


def resolve(label: str) -> WasteType | None:
    """Return the canonical WasteType for a raw label (any language), or None.

    Matches the normalised label against every type's display names and aliases.
    """
    return _INDEX.get(_norm(label))


def preserved(label: str) -> WasteType:
    """Return an ad-hoc WasteType that carries an unrecognised label verbatim.

    Used as the no-loss fallback when ``resolve`` finds nothing: the original
    text is shown in every locale (we can't translate it), the id is prefixed
    ``preserved:`` so it's distinguishable, and it borrows OTHER's icon/colour.

    The id and the display name are derived from the **same** whitespace-
    normalised text (trim + collapse internal runs), preserving the original
    case. Previously the id was fully normalised (``_norm``: also lower-cased)
    while the name kept the raw casing/spacing, so two variants of one label
    collapsed to a single id but with an arbitrary surviving label (#7024).
    Deriving both from one value makes the label deterministic: variants that
    differ only in incidental whitespace merge to one type shown verbatim,
    while case-distinct labels stay distinct (and are still shown as-is).
    """
    text = " ".join(str(label).strip().split())
    return WasteType(
        id=f"preserved:{text}",
        icon=OTHER.icon,
        color=OTHER.color,
        names=dict.fromkeys(SUPPORTED_LANGUAGES, text),
    )
