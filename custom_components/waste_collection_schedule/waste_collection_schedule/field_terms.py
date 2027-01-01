"""Standard config-field terms: the canonical vocabulary for form fields.

A source's config fields are standard *concepts* (municipality, street, house
number, ...). The only thing that varies per source is the *wire name* (the
property the value is sent to the server as / the ``__init__`` kwarg). So a
field is defined once here, with its label and help text in every supported
language, and a source references the concept and binds it to a wire name::

    PARAMS = [municipality(field="f_id_kommune"), street(field="f_id_strasse")]

Use explicit language codes. English is required for labels and for any
help text provided. Missing translations fall back to English independently.
Add new concepts here and expose a factory in config_params when useful.

The non-English label/help strings are AI-drafted and welcome a native review.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from waste_collection_schedule.waste_types import SUPPORTED_LANGUAGES


def as_text(value: object) -> str:
    """Normalise a user-entered scalar to a stripped string.

    YAML types a bare ``4`` as an int and a UPRN as a large int, while every
    provider wants the digits as text, so the concepts that are always textual
    declare this as their ``coerce``.
    """
    return str(value).strip()


def as_list(value: object) -> object:
    """Accept a comma separated string in place of a real list.

    A multi-value filter concept renders as a plain text widget (there is no
    generic multi-select), so the config-flow UI stores whatever the visitor
    typed as one string ("31,17,19,218") rather than a real list; YAML config
    still provides a genuine list. Splitting only the string form means a
    caller can iterate the result either way without getting one character
    per iteration from the UI-entered form.
    """
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return value


@dataclass(frozen=True)
class FieldTerm:
    """A standard config field: a stable key plus localised label and help.

    Labels and optional help use language codes with an English fallback.
    """

    key: str
    labels: dict[str, str]
    descriptions: dict[str, str] = field(default_factory=dict)
    coerce: "Callable[[Any], Any] | None" = None
    """How to normalise a supplied value, if this concept has one right form.

    Normalisation belongs to the concept rather than to each source: a UPRN is
    digits as text whoever asks for it, so ``uprn()`` carries ``as_text`` and no
    source needs to remember ``str(uprn).strip()``. Applied to a non-None value
    only, so an unset optional field stays None instead of becoming ``"None"``.
    """

    def __post_init__(self) -> None:
        for name, texts in (
            ("labels", self.labels),
            ("descriptions", self.descriptions),
        ):
            if name == "descriptions" and not texts:
                continue
            if not texts.get("en", "").strip():
                raise ValueError(f"{self.key}.{name} requires English text")
            unknown = texts.keys() - set(SUPPORTED_LANGUAGES)
            if unknown:
                raise ValueError(
                    f"{self.key}.{name} unsupported languages: {sorted(unknown)}"
                )
            # Resolve once so all consumers see the same complete language map.
            resolved = {
                lang: texts[lang] if texts.get(lang, "").strip() else texts["en"]
                for lang in SUPPORTED_LANGUAGES
            }
            object.__setattr__(self, name, resolved)


# --- Place / address concepts ------------------------------------------------
MUNICIPALITY = FieldTerm(
    key="municipality",
    labels={
        "en": "Municipality",
        "de": "Gemeinde",
        "fr": "Commune",
        "it": "Comune",
        "nl": "Gemeente",
        "sl": "Občina",
        "da": "Kommune",
        "fi": "Kunta",
        "sv": "Kommun",
        "nb": "Kommune",
        "sk": "Obec",
        "hr": "Općina",
        "pl": "Gmina",
        "es": "Municipio",
        "eu": "Udalerria",
        "hu": "Település",
    },
    descriptions={
        "en": "The name of your municipality, as shown on the provider's website.",
        "de": "Der Name Ihrer Gemeinde, wie auf der Website des Anbieters angezeigt.",
        "fr": "Le nom de votre commune, tel qu'il apparaît sur le site du fournisseur.",
        "it": "Il nome del vostro comune, come indicato sul sito del fornitore.",
        "nl": "De naam van uw gemeente, zoals weergegeven op de website van de aanbieder.",
        "sl": "Ime vaše občine, kot je prikazano na spletni strani ponudnika.",
        "da": "Navnet på din kommune, som vist på din leverandørs hjemmeside.",  # codespell:ignore vist,som
        "fi": "Kuntasi nimi palveluntarjoajan verkkosivuston mukaisesti.",
        "sv": "Namnet på din kommun, som det visas på leverantörens webbplats.",  # codespell:ignore som
        "nb": "Navnet på kommunen din, slik det står på leverandørens nettside.",
        "sk": "Názov vašej obce tak, ako je uvedený na webovej stránke poskytovateľa.",
        "hr": "Naziv vaše općine, kako je naveden na web-stranici pružatelja usluge.",
        "pl": "Nazwa Twojej gminy, tak jak jest podana na stronie usługodawcy.",
        "es": "El nombre de tu municipio, tal como aparece en el sitio web del proveedor.",
        "eu": "Zure udalerriaren izena, hornitzailearen webgunean agertzen den bezala.",
        "hu": "A település neve, ahogyan a szolgáltató weboldalán szerepel.",
    },
)
CITY = FieldTerm(
    key="city",
    labels={
        "en": "City",
        "de": "Stadt",
        "fr": "Ville",
        "it": "Città",
        "nl": "Plaats",
        "sl": "Mesto",
        "da": "By",
        "fi": "Kaupunki",
        "sv": "Ort",
        "nb": "Sted",
        "sk": "Mesto",
        "hr": "Grad",
        "pl": "Miasto",
        "es": "Localidad",
        "eu": "Herria",
        "hu": "Város",
    },
    descriptions={
        "en": "Your city or town.",
        "de": "Ihre Stadt oder Gemeinde.",
        "fr": "Votre ville ou village.",
        "it": "La vostra città o paese.",
        "nl": "Uw stad of dorp.",  # codespell:ignore dorp
        "sl": "Vaše mesto ali kraj.",
        "da": "Din by",
        "fi": "Kaupunkisi tai paikkakuntasi.",
        "sv": "Din stad eller ort.",
        "nb": "Byen eller tettstedet ditt.",
        "sk": "Vaše mesto alebo obec.",
        "hr": "Vaš grad ili mjesto.",
        "pl": "Twoje miasto lub miejscowość.",
        "es": "Tu ciudad o localidad.",
        "eu": "Zure hiria edo herria.",
        "hu": "A városod vagy településed.",
    },
)
VILLAGE = FieldTerm(
    key="village",
    labels={
        "en": "Village",
        "de": "Dorf",
        "fr": "Village",
        "it": "Frazione",
        "nl": "Dorp",  # codespell:ignore dorp
        "sl": "Vas",  # codespell:ignore vas
        "da": "Landsby",
        "fi": "Kylä",
        "sv": "By",
        "nb": "Landsby",
        "sk": "Obec",
        "hr": "Selo",
        "pl": "Miejscowość",
        "es": "Localidad",
        "eu": "Herria",
        "hu": "Falu",
    },
    descriptions={
        "en": "The village you live in.",
        "de": "Das Dorf, in dem Sie wohnen.",
        "fr": "Le village où vous habitez.",
        "it": "La frazione in cui abitate.",
        "nl": "Het dorp waar u woont.",  # codespell:ignore dorp
        "sl": "Vas, v kateri živite.",  # codespell:ignore vas
        "da": "Den landsby, du bor i.",
        "fi": "Kylä, jossa asut.",
        "sv": "Byn du bor i.",
        "nb": "Landsbyen du bor i.",
        "sk": "Obec, v ktorej bývate.",
        "hr": "Selo u kojem živite.",
        "pl": "Miejscowość, w której mieszkasz.",
        "es": "La localidad en la que vives.",
        "eu": "Bizi zaren herria.",
        "hu": "A falu, ahol laksz.",
    },
)

DISTRICT = FieldTerm(
    key="district",
    labels={
        "en": "District",
        "de": "Ortsteil",
        "fr": "Quartier",
        "it": "Quartiere",
        "nl": "Wijk",
        "sl": "Naselje",
        "da": "Distrikt",
        "fi": "Kaupunginosa",
        "sv": "Distrikt",
        "nb": "Område",
        "sk": "Okres",
        "hr": "Četvrt",
        "pl": "Dzielnica",
        "es": "Distrito",
        "eu": "Barrutia",
        "hu": "Körzet",
    },
    descriptions={
        "en": "Your district or part of the municipality.",
        "de": "Ihr Ortsteil oder Stadtteil.",
        "fr": "Votre quartier ou partie de la commune.",
        "it": "Il vostro quartiere o parte del comune.",
        "nl": "Uw wijk of deel van de gemeente.",
        "sl": "Vaše naselje ali del občine.",
        "da": "Dit distrikt eller del af kommunen",
        "fi": "Kaupunginosasi tai kunnan osa.",
        "sv": "Ditt distrikt eller del av kommunen.",
        "nb": "Bydelen eller delen av kommunen du bor i.",
        "sk": "Váš okres alebo časť obce.",
        "hr": "Vaša četvrt ili dio općine.",
        "pl": "Twoja dzielnica lub część gminy.",
        "es": "Tu distrito o zona del municipio.",
        "eu": "Zure barrutia edo udalerriko eremua.",
        "hu": "A körzeted vagy a településrész, ahol laksz.",
    },
)
STREET = FieldTerm(
    key="street",
    labels={
        "en": "Street",
        "de": "Straße",
        "fr": "Rue",
        "it": "Via",
        "nl": "Straat",
        "sl": "Ulica",
        "da": "Gade",
        "fi": "Katu",
        "sv": "Gata",
        "nb": "Gate",
        "sk": "Ulica",
        "hr": "Ulica",
        "pl": "Ulica",
        "es": "Calle",  # codespell:ignore Calle,calle
        "eu": "Kalea",
        "hu": "Utca",
    },
    descriptions={
        "en": "Your street name.",
        "de": "Ihr Straßenname.",
        "fr": "Le nom de votre rue.",
        "it": "Il nome della vostra via.",
        "nl": "Uw straatnaam.",
        "sl": "Ime vaše ulice.",
        "da": "Dit gadenavn",
        "fi": "Kadun nimi.",
        "sv": "Ditt gatunamn.",
        "nb": "Gatenavnet ditt.",
        "sk": "Názov vašej ulice.",
        "hr": "Naziv vaše ulice.",
        "pl": "Nazwa Twojej ulicy.",
        "es": "El nombre de tu calle.",  # codespell:ignore calle
        "eu": "Zure kalearen izena.",
        "hu": "Az utca neve.",
    },
)
HOUSE_NUMBER = FieldTerm(
    key="house_number",
    labels={
        "en": "House Number",
        "de": "Hausnummer",
        "fr": "Numéro",
        "it": "Numero civico",
        "nl": "Huisnummer",
        "sl": "Hišna številka",
        "da": "Husnummer",
        "fi": "Talon numero",
        "sv": "Husnummer",
        "nb": "Husnummer",
        "sk": "Číslo domu",
        "hr": "Kućni broj",
        "pl": "Numer domu",
        "es": "Número",
        "eu": "Etxe-zenbakia",
        "hu": "Házszám",
    },
    descriptions={
        "en": "Your house number.",
        "de": "Ihre Hausnummer.",
        "fr": "Votre numéro de rue.",
        "it": "Il vostro numero civico.",
        "nl": "Uw huisnummer.",
        "sl": "Vaša hišna številka.",
        "da": "Dit husnummer",
        "fi": "Talon numero.",
        "sv": "Ditt husnummer.",
        "nb": "Husnummeret ditt.",
        "sk": "Vaše číslo domu.",
        "hr": "Vaš kućni broj.",
        "pl": "Twój numer domu.",
        "es": "El número de tu domicilio.",
        "eu": "Zure etxearen zenbakia.",
        "hu": "A házszámod.",
    },
    # YAML types a bare `4` as an int, and a house number is text everywhere it
    # is sent (it may be "4a"), so normalise rather than leave each source to.
    coerce=as_text,
)
POSTCODE = FieldTerm(
    key="postcode",
    labels={
        "en": "Postcode",
        "de": "Postleitzahl",
        "fr": "Code postal",
        "it": "CAP",
        "nl": "Postcode",
        "sl": "Poštna številka",
        "da": "Postnummer",
        "fi": "Postinumero",
        "sv": "Postnummer",
        "nb": "Postnummer",
        "sk": "Poštové smerovacie číslo",
        "hr": "Poštanski broj",
        "pl": "Kod pocztowy",
        "es": "Código postal",
        "eu": "Posta-kodea",
        "hu": "Irányítószám",
    },
    descriptions={
        "en": "Your postcode.",
        "de": "Ihre Postleitzahl.",
        "fr": "Votre code postal.",
        "it": "Il vostro codice postale (CAP).",
        "nl": "Uw postcode.",
        "sl": "Vaša poštna številka.",
        "da": "Dit postnummer",
        "fi": "Postinumerosi.",
        "sv": "Ditt postnummer.",
        "nb": "Postnummeret ditt.",
        "sk": "Vaše Poštové smerovacie číslo.",
        "hr": "Vaš poštanski broj.",
        "pl": "Twój kod pocztowy.",
        "es": "Tu código postal.",
        "eu": "Zure posta-kodea.",
        "hu": "Az irányítószámod.",
    },
)
ADDRESS = FieldTerm(
    key="address",
    labels={
        "en": "Address",
        "de": "Adresse",
        "fr": "Adresse",
        "it": "Indirizzo",
        "nl": "Adres",  # codespell:ignore adres
        "sl": "Naslov",
        "da": "Adresse",
        "fi": "Osoite",
        "sv": "Adress",  # codespell:ignore adress
        "nb": "Adresse",
        "sk": "Adresa",
        "hr": "Adresa",
        "pl": "Adres",  # codespell:ignore adres
        "es": "Dirección",
        "eu": "Helbidea",
        "hu": "Cím",
    },
    descriptions={
        "en": "Your full address.",
        "de": "Ihre vollständige Adresse.",
        "fr": "Votre adresse complète.",
        "it": "Il vostro indirizzo completo.",
        "nl": "Uw volledige adres.",  # codespell:ignore adres
        "sl": "Vaš celoten naslov.",
        "da": "Din fulde adresse",
        "fi": "Koko osoitteesi.",
        "sv": "Din fullständiga adress.",  # codespell:ignore adress
        "nb": "Hele adressen din.",
        "sk": "Vaša úplná adresa.",
        "hr": "Vaša potpuna adresa.",
        "pl": "Twój pełny adres.",  # codespell:ignore adres
        "es": "Tu dirección completa.",
        "eu": "Zure helbide osoa.",
        "hu": "A teljes címed.",
    },
    # A pasted address routinely carries leading or trailing whitespace, which
    # breaks an exact-match lookup for a reason the user cannot see.
    coerce=as_text,
)
REGION = FieldTerm(
    key="region",
    labels={
        "en": "Region",
        "de": "Region",
        "fr": "Région",
        "it": "Regione",
        "nl": "Regio",
        "sl": "Regija",
        "da": "Region",
        "fi": "Alue",  # codespell:ignore alue
        "sv": "Region",
        "nb": "Region",
        "sk": "Región",
        "hr": "Regija",
        "pl": "Region",
        "es": "Región",
        "eu": "Eskualdea",
        "hu": "Régió",
    },
)
# Administrative levels above the municipality (used by German platforms whose
# cascade is Bundesland -> Landkreis -> Kommune). fr/it/nl labels keep the
# German "Land"/"Landkreis" where there is no close equivalent; review welcome.
STATE = FieldTerm(
    key="state",
    labels={
        "en": "Federal State",
        "de": "Bundesland",
        "fr": "Land",
        "it": "Land",
        "nl": "Deelstaat",
        "sl": "Zvezna dežela",
        "da": "Region",
        "fi": "Osavaltio",
        "sv": "Delstat",
        "nb": "Delstat",
        "sk": "Štát",
        "hr": "Savezna država",
        "pl": "Województwo",
        "es": "Estado federado",
        "eu": "Estatu federatua",
        "hu": "Tartomány",
    },
)
# COUNTY and DISTRICT sit at opposite ends of the same hierarchy, so keep the
# English labels distinct: a COUNTY (Landkreis) contains municipalities, while a
# DISTRICT (Ortsteil) is a part of one. Both said "District" in English until
# 2026-08, which made the choice a coin flip for anyone reading only that label,
# and the German UI then said Landkreis where Ortsteil was meant.
COUNTY = FieldTerm(
    key="county",
    labels={
        "en": "County",
        "de": "Landkreis",
        "fr": "Arrondissement",
        "it": "Circondario",
        "nl": "Landkreis",
        "sl": "Okraj",
        "da": "Region",
        "fi": "Maakunta",
        "sv": "Län",
        "nb": "Fylke",
        "sk": "Okres",
        "hr": "Županija",
        "pl": "Powiat",
        "es": "Condado",
        "eu": "Konderria",
        "hu": "Megye",
    },
)

# --- Coordinates -------------------------------------------------------------
_MAP_HELP = {
    "en": "Select your location on the map.",
    "de": "Wählen Sie Ihren Standort auf der Karte.",
    "fr": "Sélectionnez votre emplacement sur la carte.",
    "it": "Selezionate la vostra posizione sulla mappa.",
    "nl": "Selecteer uw locatie op de kaart.",
    "sl": "Izberite svojo lokacijo na zemljevidu.",
    "da": "Vælg din lokation på kortet.",
    "fi": "Valitse sijaintisi kartalta.",
    "sv": "Välj din plats på kartan.",
    "nb": "Velg posisjonen din på kartet.",
    "sk": "Vyberte svoju polohu na mape.",  # codespell:ignore mape
    "hr": "Odaberite svoju lokaciju na karti.",
    "pl": "Wybierz swoją lokalizację na mapie.",
    "es": "Selecciona tu ubicación en el mapa.",
    "eu": "Hautatu zure kokapena mapan.",
    "hu": "Válaszd ki a helyet a térképen.",
}
LATITUDE = FieldTerm(
    key="latitude",
    labels={
        "en": "Latitude",
        "de": "Breitengrad",
        "fr": "Latitude",
        "it": "Latitudine",
        "nl": "Breedtegraad",
        "sl": "Zemljepisna širina",
        "da": "Breddegrad",
        "fi": "Leveysaste",
        "sv": "Latitud",
        "nb": "Breddegrad",
        "sk": "Zemepisná šírka",
        "hr": "Geografska širina",
        "pl": "Szerokość geograficzna",
        "es": "Latitud",
        "eu": "Latitudea",
        "hu": "Földrajzi szélesség",
    },
    descriptions=_MAP_HELP,
)
LONGITUDE = FieldTerm(
    key="longitude",
    labels={
        "en": "Longitude",
        "de": "Längengrad",
        "fr": "Longitude",
        "it": "Longitudine",
        "nl": "Lengtegraad",
        "sl": "Zemljepisna dolžina",
        "da": "Længdegrad",
        "fi": "Pituusaste",
        "sv": "Longitud",
        "nb": "Lengdegrad",
        "sk": "Zemepisná dĺžka",
        "hr": "Geografska dužina",
        "pl": "Długość geograficzna",
        "es": "Longitud",
        "eu": "Longitudea",
        "hu": "Földrajzi hosszúság",
    },
    descriptions=_MAP_HELP,
)
LOCATION = FieldTerm(
    key="location",
    labels={
        "en": "Collection location",
        "de": "Abholort",
        "fr": "Point de collecte",
        "it": "Posizione di raccolta",
        "nl": "Locatie van afvalinzameling",
        "sl": "Lokacija zbiranja",
        "da": "Afhentningssted",
        "fi": "Keräyspaikka",
        "sv": "Hämtningsplats",
        "nb": "Hentested",
        "sk": "Miesto zberu",
        "hr": "Lokacija odvoza",
        "pl": "Miejsce odbioru",
        "es": "Lugar de recogida",
        "eu": "Bilketako kokapena",
        "hu": "Gyűjtési hely",
    },
    descriptions=_MAP_HELP,
)
GREEN_BIN_VOLUME = FieldTerm(
    key="green_bin_volume",
    labels={
        "en": "Garden waste bin volume (litres)",
        "de": "Volumen der Grünabfalltonne (Liter)",
        "fr": "Volume du bac à déchets verts (litres)",
        "it": "Volume del contenitore per rifiuti verdi (litri)",
        "nl": "Inhoud van de tuinafvalcontainer (liter)",
        "sl": "Prostornina zabojnika za zeleni odrez (litri)",
        "da": "Haveaffaldsbeholderens volumen (liter)",
        "fi": "Puutarhajäteastian tilavuus (litraa)",
        "sv": "Trädgårdskärlets volym (liter)",
        "nb": "Hageavfallsdunkens volum (liter)",
        "sk": "Objem nádoby na záhradný odpad (litre)",
        "hr": "Volumen spremnika za vrtni otpad (litre)",
        "pl": "Pojemność pojemnika na odpady zielone (litry)",
        "es": "Volumen del contenedor de residuos de jardín (litros)",
        "eu": "Lorategiko hondakinen edukiontziaren bolumena (litroak)",
        "hu": "Zöldhulladékos kuka mérete (liter)",
    },
)
GARDEN_WASTE_PLAN = FieldTerm(
    key="garden_waste_plan",
    labels={
        "en": "Garden waste collection",
        "de": "Grüngutabholung",
        "fr": "Collecte des déchets végétaux",
        "it": "Raccolta dei rifiuti vegetali",
        "nl": "Inzameling van tuinafval",
        "sl": "Zbiranje zelenega odpada",
        "da": "Haveaffaldsindsamling",
        "fi": "Puutarhajätteen keräys",
        "sv": "Trädgårdsavfallsinsamling",
        "nb": "Hageavfallsinnsamling",
        "sk": "Zber záhradného odpadu",
        "hr": "Odvoz vrtnog otpada",
        "pl": "Odbiór odpadów zielonych",
        "es": "Recogida de residuos de jardín",
        "eu": "Lorategiko hondakinen bilketa",
        "hu": "Zöldhulladék-gyűjtés",
    },
)

# --- Identifiers -------------------------------------------------------------
UPRN = FieldTerm(
    key="uprn",
    labels={
        "en": "UPRN",
        "de": "UPRN",
        "fr": "UPRN",
        "it": "UPRN",
        "nl": "UPRN",
        "sl": "UPRN",
        "da": "UPRN",
        "fi": "UPRN",
        "sv": "UPRN",
        "nb": "UPRN",
        "sk": "UPRN",
        "hr": "UPRN",
        "pl": "UPRN",
        "es": "UPRN",
        "eu": "UPRN",
        "hu": "UPRN",
    },
    descriptions={
        "en": "Your Unique Property Reference Number. Find it at https://www.findmyaddress.co.uk/",
        "de": "Ihre Unique Property Reference Number (UPRN). Finden Sie sie unter https://www.findmyaddress.co.uk/",
        "fr": "Votre Unique Property Reference Number (UPRN). Trouvez-le sur https://www.findmyaddress.co.uk/",
        "it": "Il vostro Unique Property Reference Number (UPRN). Lo trovate su https://www.findmyaddress.co.uk/",
        "nl": "Uw Unique Property Reference Number (UPRN). Vind het op https://www.findmyaddress.co.uk/",
        "sl": "Vaša edinstvena referenčna številka nepremičnine (UPRN). Najdete jo na https://www.findmyaddress.co.uk/",
        "da": "Din Unique Property Reference Number. Find den på https://www.findmyaddress.co.uk/",
        "fi": "Kiinteistösi yksilöllinen UPRN-tunnus. Löydät sen osoitteesta https://www.findmyaddress.co.uk/",
        "sv": "Ditt Unique Property Reference Number. Hitta det på https://www.findmyaddress.co.uk/",
        "nb": "Ditt Unique Property Reference Number. Finn det på https://www.findmyaddress.co.uk/",
        "sk": "Vaše Unikátne referenčné číslo nehnuteľnosti (UPRN). Nájdete ho na https://www.findmyaddress.co.uk/",
        "hr": "Vaš Unique Property Reference Number (UPRN). Pronađite ga na https://www.findmyaddress.co.uk/",
        "pl": "Twój Unique Property Reference Number (UPRN). Znajdziesz go na stronie https://www.findmyaddress.co.uk/",
        "es": "El número de referencia único de tu inmueble (UPRN). Puedes encontrarlo en https://www.findmyaddress.co.uk/",
        "eu": "Zure higiezinaren erreferentzia-zenbaki bakarra (UPRN). https://www.findmyaddress.co.uk/ helbidean aurki dezakezu.",
        "hu": "Az ingatlan egyedi brit azonosítója (Unique Property Reference Number). Itt keresheted meg: https://www.findmyaddress.co.uk/",
    },
    # A UPRN is a run of digits, but YAML types an unquoted one as an int and
    # every provider wants it as text. This was the single most repeated
    # coercion in the sources before it moved here.
    coerce=as_text,
)
LOCATION_ID = FieldTerm(
    key="location_id",
    labels={
        "en": "Location ID",
        "de": "Standort-ID",
        "fr": "ID d'emplacement",
        "it": "ID posizione",
        "nl": "Locatie-ID",
        "sl": "ID lokacije",
        "da": "Lokations-ID",
        "fi": "Sijainnin tunnus",
        "sv": "Plats-ID",
        "nb": "Lokasjons-ID",
        "sk": "ID polohy",
        "hr": "ID lokacije",
        "pl": "ID lokalizacji",
        "es": "ID de ubicación",
        "eu": "Kokapenaren IDa",
        "hu": "Helyazonosító",
    },
)
AREA_ID = FieldTerm(
    key="area_id",
    labels={
        "en": "Area ID",
        "de": "Bereichs-ID",
        "fr": "ID de zone",
        "it": "ID area",
        "nl": "Gebied-ID",
        "sl": "ID območja",
        "da": "Område-ID",
        "fi": "Alueen tunnus",
        "sv": "Områdes-ID",
        "nb": "Område-ID",
        "sk": "ID oblasti",
        "hr": "ID područja",
        "pl": "ID obszaru",
        "es": "ID de zona",
        "eu": "Eremuaren IDa",
        "hu": "Területazonosító",
    },
)
CITY_ID = FieldTerm(
    key="city_id",
    labels={
        "en": "City ID",
        "de": "Stadt-ID",
        "fr": "ID de ville",
        "it": "ID città",
        "nl": "Plaats-ID",
        "sl": "ID mesta",
        "da": "By-ID",
        "fi": "Kaupungin tunnus",
        "sv": "Ort-ID",
        "nb": "Steds-ID",
        "sk": "ID mesta",
        "hr": "ID grada",
        "pl": "ID miasta",
        "es": "ID de localidad",
        "eu": "Herriaren IDa",
        "hu": "Városazonosító",
    },
)
SERVICE_ID = FieldTerm(
    key="service_id",
    labels={
        "en": "Service ID",
        "de": "Service-ID",
        "fr": "ID de service",
        "it": "ID servizio",
        "nl": "Service-ID",
        "sl": "ID storitve",
        "da": "Service-ID",
        "fi": "Palvelun tunnus",
        "sv": "Tjänste-ID",
        "nb": "Tjeneste-ID",
        "sk": "ID služby",
        "hr": "ID usluge",
        "pl": "ID usługi",
        "es": "ID del servicio",
        "eu": "Zerbitzuaren IDa",
        "hu": "Szolgáltatásazonosító",
    },
)
CUSTOMER_NUMBER = FieldTerm(
    key="customer_number",
    labels={
        "en": "Customer Number",
        "de": "Kundennummer",
        "fr": "Numéro de client",
        "it": "Numero cliente",  # codespell:ignore cliente
        "nl": "Klantnummer",
        "sl": "Šifra stranke",
        "da": "Kundenummer",
        "fi": "Asiakasnumero",
        "sv": "Kundnummer",
        "nb": "Kundenummer",
        "sk": "Číslo zákazníka",
        "hr": "Broj korisnika",
        "pl": "Numer klienta",
        "es": "Número de cliente",  # codespell:ignore cliente
        "eu": "Bezero-zenbakia",
        "hu": "Ügyfélszám",
    },
)
API_KEY = FieldTerm(
    key="api_key",
    labels={
        "en": "API Key",
        "de": "API-Schlüssel",
        "fr": "Clé API",
        "it": "Chiave API",
        "nl": "API-sleutel",
        "sl": "API ključ",
        "da": "API nøgle",
        "fi": "API-avain",
        "sv": "API-nyckel",
        "nb": "API-nøkkel",
        "sk": "Kľúč API",
        "hr": "API ključ",
        "pl": "Klucz API",
        "es": "Clave de API",
        "eu": "API gakoa",
        "hu": "API-kulcs",
    },
)

# --- Waste-specific ----------------------------------------------------------
WASTE_TYPES = FieldTerm(
    key="waste_types",
    labels={
        "en": "Waste Types",
        "de": "Abfallarten",
        "fr": "Types de déchets",
        "it": "Tipi di rifiuto",
        "nl": "Afvalsoorten",
        "sl": "Tipi odpadkov",
        "da": "Affaldstyper",
        "fi": "Jätelajit",
        "sv": "Avfallstyper",
        "nb": "Avfallstyper",
        "sk": "Druhy odpadu",
        "hr": "Vrste otpada",
        "pl": "Rodzaje odpadów",
        "es": "Tipos de residuos",
        "eu": "Hondakin motak",
        "hu": "Hulladékfajták",
    },
    descriptions={
        "en": "Optional filter: the waste types to include.",
        "de": "Optionaler Filter: die einzuschließenden Abfallarten.",
        "fr": "Filtre facultatif : les types de déchets à inclure.",
        "it": "Filtro facoltativo: i tipi di rifiuto da includere.",
        "nl": "Optioneel filter: de op te nemen afvalsoorten.",
        "sl": "Opcijski filter: tipi odpadkov, ki naj bodo vključeni.",
        "da": "Valgfrit filter: affaldstyperne du vil inkludere.",
        "fi": "Valinnainen suodatin: sisällytettävät jätelajit.",
        "sv": "Valfritt filter: de avfallstyper som ska tas med.",  # codespell:ignore som
        "nb": "Valgfritt filter: avfallstypene som skal tas med.",  # codespell:ignore som
        "sk": "Voliteľný filter: druhy odpadu, ktoré sa majú zahrnúť.",
        "hr": "Neobavezni filtar: vrste otpada koje treba uključiti.",
        "pl": "Opcjonalny filtr: rodzaje odpadów, które mają zostać uwzględnione.",
        "es": "Filtro opcional: los tipos de residuos que se incluirán.",
        "eu": "Aukerako iragazkia: sartu beharreko hondakin motak.",
        "hu": "Nem kötelező szűrő: a megjelenítendő hulladékfajták.",
    },
    # Rendered as a plain text field (no generic multi-select), so the
    # config-flow UI stores what the visitor typed as one comma separated
    # string rather than a real list; a caller iterating the raw value would
    # otherwise get one character per iteration for a UI-entered filter.
    coerce=as_list,
)

WASTE_SECTOR = FieldTerm(
    key="waste_sector",
    labels={
        "en": "Waste sector",
        "de": "Abfallsektor",
        "fr": "Secteur ordure ménagère",
        "it": "Settore rifiuti",
        "nl": "Afvalsector",
        "sl": "Sektor za odpadke",
        "da": "Restaffaldssektor",
        "fi": "Sekajätealue",
        "sv": "Avfallssektor",
        "nb": "Avfallssektor",
        "sk": "Sektor odpadu",
        "hr": "Sektor otpada",
        "pl": "Sektor odpadów",
        "es": "Sector de residuos",
        "eu": "Hondakinen sektorea",
        "hu": "Vegyes hulladék körzete",
    },
    descriptions={
        "en": "This is the default sector.",
        "de": "Dies ist der Standardsektor.",
        "fr": "Ce secteur est utilisé par défault",
        "it": "Questo è il settore predefinito.",
        "nl": "Dit is de standaardsector.",
        "sl": "To je privzeti sektor.",
        "da": "Dette er standardsektoren.",
        "fi": "Tämä on oletusalue.",
        "sv": "Detta är standardsektorn.",
        "nb": "Dette er standardsektoren.",
        "sk": "Toto je predvolený sektor.",
        "hr": "Ovo je zadani sektor.",
        "pl": "To jest domyślny sektor.",
        "es": "Este es el sector predeterminado.",
        "eu": "Hau da sektore lehenetsia.",
        "hu": "Ez az alapértelmezett körzet.",
    },
)


RECYCLING_SECTOR = FieldTerm(
    key="recycling_sector",
    labels={
        "en": "Recycling sector",
        "de": "Recyclingsektor",
        "fr": "Secteur recyclage",
        "it": "Settore riciclaggio",
        "nl": "Recyclingsector",
        "sl": "Sektor za recikliranje",
        "da": "Genbrugssektor",
        "fi": "Kierrätysalue",
        "sv": "Återvinningssektor",
        "nb": "Gjenvinningssektor",
        "sk": "Sektor recyklovateľného odpadu",
        "hr": "Sektor reciklabilnog otpada",
        "pl": "Sektor recyklingu",
        "es": "Sector de reciclaje",
        "eu": "Birziklatzearen sektorea",
        "hu": "Szelektív hulladék körzete",
    },
    descriptions={
        "en": "If value is different from waste sector.",
        "de": "Wenn der Wert vom Abfallsektor abweicht.",
        "fr": "Si différent du secteur des ordures ménagères.",
        "it": "Se il valore è diverso dal settore dei rifiuti.",
        "nl": "Alleen als deze afwijkt van de afvalsector.",
        "sl": "Če se razlikuje od sektorja za odpadke.",
        "da": "Hvis den er forskellig fra restaffaldssektoren.",
        "fi": "Jos alue eroaa sekajätealueesta.",  # codespell:ignore alue
        "sv": "Om värdet skiljer sig från avfallssektorn.",
        "nb": "Hvis verdien er forskjellig fra avfallssektoren.",
        "sk": "Ak sa hodnota líši od sektora odpadu.",
        "hr": "Ako se vrijednost razlikuje od sektora otpada.",
        "pl": "Jeśli wartość różni się od sektora odpadów.",
        "es": "Si el valor es distinto del sector de residuos.",
        "eu": "Balioa hondakinen sektorearen ezberdina bada.",
        "hu": "Csak akkor töltsd ki, ha eltér a vegyes hulladék körzetétől.",
    },
)


BULKY_ITEMS_SECTOR = FieldTerm(
    key="bulky_sector",
    labels={
        "en": "Bulky items sector",
        "de": "Sperrmüllsektor",
        "fr": "Secteur item encombrants",
        "it": "Settore rifiuti ingombranti",
        "nl": "Grofvuilsector",
        "sl": "Sektor za kosovne odpadke",
        "da": "Storskraldssektor",
        "fi": "Suurjätealue",
        "sv": "Grovavfallssektor",
        "nb": "Grovavfallssektor",
        "sk": "Sektor objemného odpadu",
        "hr": "Sektor glomaznog otpada",
        "pl": "Sektor odpadów wielkogabarytowych",
        "es": "Sector de residuos voluminosos",
        "eu": "Hondakin handien sektorea",
        "hu": "Lomtalanítás körzete",
    },
    descriptions={
        "en": "If value is different from waste sector.",
        "de": "Wenn der Wert vom Abfallsektor abweicht.",
        "fr": "Si différent du secteur des ordures ménagères.",
        "it": "Se il valore è diverso dal settore dei rifiuti.",
        "nl": "Alleen als deze afwijkt van de afvalsector.",
        "sl": "Če se razlikuje od sektorja za odpadke.",
        "da": "Hvis den er forskellig fra restaffaldssektoren.",
        "fi": "Jos alue eroaa sekajätealueesta.",  # codespell:ignore alue
        "sv": "Om värdet skiljer sig från avfallssektorn.",
        "nb": "Hvis verdien er forskjellig fra avfallssektoren.",
        "sk": "Ak sa hodnota líši od sektora odpadu.",
        "hr": "Ako se vrijednost razlikuje od sektora otpada.",
        "pl": "Jeśli wartość różni się od sektora odpadów.",
        "es": "Si el valor es distinto del sector de residuos.",
        "eu": "Balioa hondakinen sektorearen ezberdina bada.",
        "hu": "Csak akkor töltsd ki, ha eltér a vegyes hulladék körzetétől.",
    },
)


FOOD_WASTE_SECTOR = FieldTerm(
    key="food_sector",
    labels={
        "en": "Food waste sector",
        "de": "Biomüllsektor",
        "fr": "Secteur compost",
        "it": "Settore rifiuti organici",
        "nl": "Voedselafvalsector",
        "sl": "Sektor za živilske odpadke",
        "da": "Madaffaldssektor",
        "fi": "Ruokajätealue",
        "sv": "Matavfallssektor",
        "nb": "Matavfallssektor",
        "sk": "Sektor kuchynského odpadu",
        "hr": "Sektor kuhinjskog otpada",
        "pl": "Sektor odpadów kuchennych",
        "es": "Sector de residuos alimentarios",
        "eu": "Elikagai-hondakinen sektorea",
        "hu": "Élelmiszer-hulladék körzete",
    },
    descriptions={
        "en": "If value is different from waste sector.",
        "de": "Wenn der Wert vom Abfallsektor abweicht.",
        "fr": "Si différent du secteur des ordures ménagères.",
        "it": "Se il valore è diverso dal settore dei rifiuti.",
        "nl": "Alleen als deze afwijkt van de afvalsector.",
        "sl": "Če se razlikuje od sektorja za odpadke.",
        "da": "Hvis den er forskellig fra restaffaldssektoren.",
        "fi": "Jos alue eroaa sekajätealueesta.",  # codespell:ignore alue
        "sv": "Om värdet skiljer sig från avfallssektorn.",
        "nb": "Hvis verdien er forskjellig fra avfallssektoren.",
        "sk": "Ak sa hodnota líši od sektora odpadu.",
        "hr": "Ako se vrijednost razlikuje od sektora otpada.",
        "pl": "Jeśli wartość różni się od sektora odpadów.",
        "es": "Si el valor es distinto del sector de residuos.",
        "eu": "Balioa hondakinen sektorearen ezberdina bada.",
        "hu": "Csak akkor töltsd ki, ha eltér a vegyes hulladék körzetétől.",
    },
)


GREEN_WASTE_SECTOR = FieldTerm(
    key="green_sector",
    labels={
        "en": "Greens and leafs sector",
        "de": "Grünabfallsektor",
        "fr": "Secteur résiduts verts et feuilles mortes",
        "it": "Settore rifiuti verdi",
        "nl": "Sector voor tuinafval en bladeren",
        "sl": "Sektor za zeleni odpad in listje",
        "da": "Haveaffalds- og løvsektor",
        "fi": "Puutarhajätteen ja lehtien alue",  # codespell:ignore alue
        "sv": "Sektor för trädgårdsavfall och löv",
        "nb": "Sektor for hageavfall og løv",
        "sk": "Sektor zeleného odpadu a lístia",
        "hr": "Sektor zelenog otpada i lišća",
        "pl": "Sektor odpadów zielonych i liści",
        "es": "Sector de residuos vegetales y hojas",
        "eu": "Hondakin berdeen eta hostoen sektorea",
        "hu": "Zöldhulladék és falevél körzete",
    },
    descriptions={
        "en": "If value is different from waste sector.",
        "de": "Wenn der Wert vom Abfallsektor abweicht.",
        "fr": "Si différent du secteur des ordures ménagères.",
        "it": "Se il valore è diverso dal settore dei rifiuti.",
        "nl": "Alleen als deze afwijkt van de afvalsector.",
        "sl": "Če se razlikuje od sektorja za odpadke.",
        "da": "Hvis den er forskellig fra restaffaldssektoren.",
        "fi": "Jos alue eroaa sekajätealueesta.",  # codespell:ignore alue
        "sv": "Om värdet skiljer sig från avfallssektorn.",
        "nb": "Hvis verdien er forskjellig fra avfallssektoren.",
        "sk": "Ak sa hodnota líši od sektora odpadu.",
        "hr": "Ako se vrijednost razlikuje od sektora otpada.",
        "pl": "Jeśli wartość różni się od sektora odpadów.",
        "es": "Si el valor es distinto del sector de residuos.",
        "eu": "Balioa hondakinen sektorearen ezberdina bada.",
        "hu": "Csak akkor töltsd ki, ha eltér a vegyes hulladék körzetétől.",
    },
)


SERVICE_PROVIDER = FieldTerm(
    key="provider",
    labels={
        "en": "Provider",
        "de": "Anbieter",
        "fr": "Prestataire",
        "it": "Gestore",
        "nl": "Aanbieder",
        "sl": "Ponudnik",
        "da": "Udbyder",
        "fi": "Palveluntarjoaja",
        "sv": "Leverantör",
        "nb": "Leverandør",
        "sk": "Poskytovateľ",
        "hr": "Pružatelj usluge",
        "pl": "Dostawca",
        "es": "Proveedor",
        "eu": "Hornitzailea",
        "hu": "Szolgáltató",
    },
    descriptions={
        "en": "The company or authority that collects your waste.",
        "de": "Der Entsorger oder Zweckverband, der Ihren Müll abholt.",
        "fr": "L'entreprise ou la collectivité qui collecte vos déchets.",
        "it": "L'azienda o l'ente che raccoglie i tuoi rifiuti.",
        "nl": "Het bedrijf of de instantie die uw afval ophaalt.",
        "sl": "Podjetje ali organ, ki odvaža vaše odpadke.",
        "da": "Det selskab eller den myndighed, der henter dit affald.",
        "fi": "Yritys tai viranomainen, joka kerää jätteesi.",
        "sv": "Företaget eller myndigheten som hämtar ditt avfall.",  # codespell:ignore som
        "nb": "Selskapet eller myndigheten som henter avfallet ditt.",  # codespell:ignore som
        "sk": "Spoločnosť alebo úrad, ktorý zváža váš odpad.",
        "hr": "Tvrtka ili tijelo koje odvozi vaš otpad.",
        "pl": "Firma lub urząd, który odbiera Twoje odpady.",
        "es": "La empresa o entidad que recoge sus residuos.",
        "eu": "Zure hondakinak biltzen dituen enpresa edo erakundea.",
        "hu": "A hulladékot elszállító cég vagy hatóság.",
    },
)
COLLECTION_RHYTHM = FieldTerm(
    key="rhythm",
    labels={
        "en": "Collection frequency",
        "de": "Abfuhrrhythmus",
        "fr": "Fréquence de collecte",
        "it": "Frequenza di raccolta",
        "nl": "Inzamelfrequentie",
        "sl": "Pogostost odvoza",
        "da": "Tømningsfrekvens",
        "fi": "Tyhjennysväli",
        "sv": "Tömningsintervall",
        "nb": "Tømmefrekvens",
        "sk": "Frekvencia vývozu",
        "hr": "Učestalost odvoza",
        "pl": "Częstotliwość odbioru",
        "es": "Frecuencia de recogida",
        "eu": "Bilketa-maiztasuna",
        "hu": "Elszállítás gyakorisága",
    },
    descriptions={
        "en": "How often your waste is collected, as specified by your provider.",
        "de": "Wie oft Ihr Abfall laut Entsorger abgeholt wird.",
        "fr": "Fréquence de collecte indiquée par votre prestataire.",
        "it": "Frequenza di raccolta indicata dal gestore.",
        "nl": "Hoe vaak uw afval volgens de inzamelaar wordt opgehaald.",
        "sl": "Pogostost odvoza, ki jo navaja izvajalec.",
        "da": "Hvor ofte dit affald hentes ifølge din udbyder.",
        "fi": "Palveluntarjoajan ilmoittama tyhjennysväli.",
        "sv": "Hur ofta ditt avfall hämtas enligt din leverantör.",
        "nb": "Hvor ofte avfallet hentes ifølge leverandøren.",
        "sk": "Ako často sa odpad vyváža podľa poskytovateľa.",
        "hr": "Učestalost odvoza prema navodima pružatelja usluge.",
        "pl": "Częstotliwość odbioru odpadów podana przez firmę.",
        "es": "Frecuencia de recogida indicada por el proveedor.",
        "eu": "Hornitzaileak adierazitako bilketa-maiztasuna.",
        "hu": "A szolgáltató által megadott elszállítási gyakoriság.",
    },
)

ALL_TERMS = [
    WASTE_SECTOR,
    RECYCLING_SECTOR,
    BULKY_ITEMS_SECTOR,
    FOOD_WASTE_SECTOR,
    GREEN_WASTE_SECTOR,
    MUNICIPALITY,
    CITY,
    VILLAGE,
    DISTRICT,
    STREET,
    HOUSE_NUMBER,
    POSTCODE,
    ADDRESS,
    REGION,
    STATE,
    COUNTY,
    LATITUDE,
    LONGITUDE,
    LOCATION,
    GREEN_BIN_VOLUME,
    GARDEN_WASTE_PLAN,
    UPRN,
    LOCATION_ID,
    AREA_ID,
    CITY_ID,
    SERVICE_ID,
    CUSTOMER_NUMBER,
    API_KEY,
    WASTE_TYPES,
    SERVICE_PROVIDER,
    COLLECTION_RHYTHM,
]
