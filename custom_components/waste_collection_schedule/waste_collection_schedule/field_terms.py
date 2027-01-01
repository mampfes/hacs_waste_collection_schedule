"""Standard config-field terms: the canonical vocabulary for form fields.

A source's config fields are standard *concepts* (municipality, street, house
number, ...). The only thing that varies per source is the *wire name* (the
property the value is sent to the server as / the ``__init__`` kwarg). So a
field is defined once here, with its label and help text in every supported
language, and a source references the concept and binds it to a wire name::

    PARAMS = [municipality(field="f_id_kommune"), street(field="f_id_strasse")]

This is the single source of truth for pipeline-source field i18n. Both the
label and the help text are all-or-nothing across languages (a term that
carries help carries it in every supported language), so the config form is
consistently localised without per-source translation dicts. The legacy
``default_translations.py`` (field-name keyed) is the deprecated adapter for the
~600 legacy sources; the pipeline runs off this catalogue.

To add a field concept: add a ``FieldTerm`` here (all languages) and a thin
factory in ``config_params``. To add a language: add it here and to
``waste_types.SUPPORTED_LANGUAGES`` / the config-flow allowlist.

The non-English label/help strings are AI-drafted and welcome a native review.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from waste_collection_schedule.waste_types import SUPPORTED_LANGUAGES

_LANGS = (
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

    ``labels`` must cover every language in ``waste_types.SUPPORTED_LANGUAGES``.
    ``descriptions`` (the per-field help text shown under the input) is optional,
    but when present must cover every supported language too.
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


def _term(
    key: str,
    en: str,
    de: str,
    fr: str,
    it: str,
    nl: str,
    sl: str,
    da: str,
    fi: str,
    sv: str,
    nb: str,
    sk: str,
    hr: str,
    pl: str,
    es: str,
    eu: str,
    hu: str,
    *,
    desc: tuple[
        str, str, str, str, str, str, str, str, str, str, str, str, str, str, str, str
    ]
    | None = None,
    coerce: "Callable[[Any], Any] | None" = None,
) -> FieldTerm:
    """Define a term. ``desc`` is the help text as ``(en, de, fr, it, nl, sl, da, fi, sv, nb, sk, hr, pl, es, eu, hu)``."""
    return FieldTerm(
        key=key,
        labels={
            "en": en,
            "de": de,
            "fr": fr,
            "it": it,
            "nl": nl,
            "sl": sl,
            "da": da,
            "fi": fi,
            "sv": sv,
            "nb": nb,
            "sk": sk,
            "hr": hr,
            "pl": pl,
            "es": es,
            "eu": eu,
            "hu": hu,
        },
        descriptions=dict(zip(_LANGS, desc, strict=True)) if desc else {},
        coerce=coerce,
    )


# --- Place / address concepts ------------------------------------------------
MUNICIPALITY = _term(
    "municipality",
    "Municipality",
    "Gemeinde",
    "Commune",
    "Comune",
    "Gemeente",
    "Občina",
    "Kommune",
    "Kunta",
    "Kommun",
    "Kommune",
    "Obec",
    "Općina",
    "Gmina",
    "Municipio",
    "Udalerria",
    "Település",
    desc=(
        "The name of your municipality, as shown on the provider's website.",
        "Der Name Ihrer Gemeinde, wie auf der Website des Anbieters angezeigt.",
        "Le nom de votre commune, tel qu'il apparaît sur le site du fournisseur.",
        "Il nome del vostro comune, come indicato sul sito del fornitore.",
        "De naam van uw gemeente, zoals weergegeven op de website van de aanbieder.",
        "Ime vaše občine, kot je prikazano na spletni strani ponudnika.",
        "Navnet på din kommune, som vist på din leverandørs hjemmeside.",  # codespell:ignore vist,som
        "Kuntasi nimi palveluntarjoajan verkkosivuston mukaisesti.",
        "Namnet på din kommun, som det visas på leverantörens webbplats.",  # codespell:ignore som
        "Navnet på kommunen din, slik det står på leverandørens nettside.",
        "Názov vašej obce tak, ako je uvedený na webovej stránke poskytovateľa.",
        "Naziv vaše općine, kako je naveden na web-stranici pružatelja usluge.",
        "Nazwa Twojej gminy, tak jak jest podana na stronie usługodawcy.",
        "El nombre de tu municipio, tal como aparece en el sitio web del proveedor.",
        "Zure udalerriaren izena, hornitzailearen webgunean agertzen den bezala.",
        "A település neve, ahogyan a szolgáltató weboldalán szerepel.",
    ),
)
CITY = _term(
    "city",
    "City",
    "Stadt",
    "Ville",
    "Città",
    "Plaats",
    "Mesto",
    "By",
    "Kaupunki",
    "Ort",
    "Sted",
    "Mesto",
    "Grad",
    "Miasto",
    "Localidad",
    "Herria",
    "Város",
    desc=(
        "Your city or town.",
        "Ihre Stadt oder Gemeinde.",
        "Votre ville ou village.",
        "La vostra città o paese.",
        "Uw stad of dorp.",  # codespell:ignore dorp
        "Vaše mesto ali kraj.",
        "Din by",
        "Kaupunkisi tai paikkakuntasi.",
        "Din stad eller ort.",
        "Byen eller tettstedet ditt.",
        "Vaše mesto alebo obec.",
        "Vaš grad ili mjesto.",
        "Twoje miasto lub miejscowość.",
        "Tu ciudad o localidad.",
        "Zure hiria edo herria.",
        "A városod vagy településed.",
    ),
)
VILLAGE = _term(
    "village",
    "Village",
    "Dorf",
    "Village",
    "Frazione",
    "Dorp",  # codespell:ignore dorp
    "Vas",  # codespell:ignore vas
    "Landsby",
    "Kylä",
    "By",
    "Landsby",
    "Obec",
    "Selo",
    "Miejscowość",
    "Localidad",
    "Herria",
    "Falu",
    desc=(
        "The village you live in.",
        "Das Dorf, in dem Sie wohnen.",
        "Le village où vous habitez.",
        "La frazione in cui abitate.",
        "Het dorp waar u woont.",  # codespell:ignore dorp
        "Vas, v kateri živite.",  # codespell:ignore vas
        "Den landsby, du bor i.",
        "Kylä, jossa asut.",
        "Byn du bor i.",
        "Landsbyen du bor i.",
        "Obec, v ktorej bývate.",
        "Selo u kojem živite.",
        "Miejscowość, w której mieszkasz.",
        "La localidad en la que vives.",
        "Bizi zaren herria.",
        "A falu, ahol laksz.",
    ),
)

DISTRICT = _term(
    "district",
    "District",
    "Ortsteil",
    "Quartier",
    "Quartiere",
    "Wijk",
    "Naselje",
    "Distrikt",
    "Kaupunginosa",
    "Distrikt",
    "Område",
    "Okres",
    "Četvrt",
    "Dzielnica",
    "Distrito",
    "Barrutia",
    "Körzet",
    desc=(
        "Your district or part of the municipality.",
        "Ihr Ortsteil oder Stadtteil.",
        "Votre quartier ou partie de la commune.",
        "Il vostro quartiere o parte del comune.",
        "Uw wijk of deel van de gemeente.",
        "Vaše naselje ali del občine.",
        "Dit distrikt eller del af kommunen",
        "Kaupunginosasi tai kunnan osa.",
        "Ditt distrikt eller del av kommunen.",
        "Bydelen eller delen av kommunen du bor i.",
        "Váš okres alebo časť obce.",
        "Vaša četvrt ili dio općine.",
        "Twoja dzielnica lub część gminy.",
        "Tu distrito o zona del municipio.",
        "Zure barrutia edo udalerriko eremua.",
        "A körzeted vagy a településrész, ahol laksz.",
    ),
)
STREET = _term(
    "street",
    "Street",
    "Straße",
    "Rue",
    "Via",
    "Straat",
    "Ulica",
    "Gade",
    "Katu",
    "Gata",
    "Gate",
    "Ulica",
    "Ulica",
    "Ulica",
    "Calle",  # codespell:ignore Calle,calle
    "Kalea",
    "Utca",
    desc=(
        "Your street name.",
        "Ihr Straßenname.",
        "Le nom de votre rue.",
        "Il nome della vostra via.",
        "Uw straatnaam.",
        "Ime vaše ulice.",
        "Dit gadenavn",
        "Kadun nimi.",
        "Ditt gatunamn.",
        "Gatenavnet ditt.",
        "Názov vašej ulice.",
        "Naziv vaše ulice.",
        "Nazwa Twojej ulicy.",
        "El nombre de tu calle.",  # codespell:ignore calle
        "Zure kalearen izena.",
        "Az utca neve.",
    ),
)
HOUSE_NUMBER = _term(
    "house_number",
    "House Number",
    "Hausnummer",
    "Numéro",
    "Numero civico",
    "Huisnummer",
    "Hišna številka",
    "Husnummer",
    "Talon numero",
    "Husnummer",
    "Husnummer",
    "Číslo domu",
    "Kućni broj",
    "Numer domu",
    "Número",
    "Etxe-zenbakia",
    "Házszám",
    desc=(
        "Your house number.",
        "Ihre Hausnummer.",
        "Votre numéro de rue.",
        "Il vostro numero civico.",
        "Uw huisnummer.",
        "Vaša hišna številka.",
        "Dit husnummer",
        "Talon numero.",
        "Ditt husnummer.",
        "Husnummeret ditt.",
        "Vaše číslo domu.",
        "Vaš kućni broj.",
        "Twój numer domu.",
        "El número de tu domicilio.",
        "Zure etxearen zenbakia.",
        "A házszámod.",
    ),
    # YAML types a bare `4` as an int, and a house number is text everywhere it
    # is sent (it may be "4a"), so normalise rather than leave each source to.
    coerce=as_text,
)
POSTCODE = _term(
    "postcode",
    "Postcode",
    "Postleitzahl",
    "Code postal",
    "CAP",
    "Postcode",
    "Poštna številka",
    "Postnummer",
    "Postinumero",
    "Postnummer",
    "Postnummer",
    "Poštové smerovacie číslo",
    "Poštanski broj",
    "Kod pocztowy",
    "Código postal",
    "Posta-kodea",
    "Irányítószám",
    desc=(
        "Your postcode.",
        "Ihre Postleitzahl.",
        "Votre code postal.",
        "Il vostro codice postale (CAP).",
        "Uw postcode.",
        "Vaša poštna številka.",
        "Dit postnummer",
        "Postinumerosi.",
        "Ditt postnummer.",
        "Postnummeret ditt.",
        "Vaše Poštové smerovacie číslo.",
        "Vaš poštanski broj.",
        "Twój kod pocztowy.",
        "Tu código postal.",
        "Zure posta-kodea.",
        "Az irányítószámod.",
    ),
)
ADDRESS = _term(
    "address",
    "Address",
    "Adresse",
    "Adresse",
    "Indirizzo",
    "Adres",  # codespell:ignore adres
    "Naslov",
    "Adresse",
    "Osoite",
    "Adress",  # codespell:ignore adress
    "Adresse",
    "Adresa",
    "Adresa",
    "Adres",  # codespell:ignore adres
    "Dirección",
    "Helbidea",
    "Cím",
    desc=(
        "Your full address.",
        "Ihre vollständige Adresse.",
        "Votre adresse complète.",
        "Il vostro indirizzo completo.",
        "Uw volledige adres.",  # codespell:ignore adres
        "Vaš celoten naslov.",
        "Din fulde adresse",
        "Koko osoitteesi.",
        "Din fullständiga adress.",  # codespell:ignore adress
        "Hele adressen din.",
        "Vaša úplná adresa.",
        "Vaša potpuna adresa.",
        "Twój pełny adres.",  # codespell:ignore adres
        "Tu dirección completa.",
        "Zure helbide osoa.",
        "A teljes címed.",
    ),
    # A pasted address routinely carries leading or trailing whitespace, which
    # breaks an exact-match lookup for a reason the user cannot see.
    coerce=as_text,
)
REGION = _term(
    "region",
    "Region",
    "Region",
    "Région",
    "Regione",
    "Regio",
    "Regija",
    "Region",
    "Alue",  # codespell:ignore alue
    "Region",
    "Region",
    "Región",
    "Regija",
    "Region",
    "Región",
    "Eskualdea",
    "Régió",
)
# Administrative levels above the municipality (used by German platforms whose
# cascade is Bundesland -> Landkreis -> Kommune). fr/it/nl labels keep the
# German "Land"/"Landkreis" where there is no close equivalent; review welcome.
STATE = _term(
    "state",
    "Federal State",
    "Bundesland",
    "Land",
    "Land",
    "Deelstaat",
    "Zvezna dežela",
    "Region",
    "Osavaltio",
    "Delstat",
    "Delstat",
    "Štát",
    "Savezna država",
    "Województwo",
    "Estado federado",
    "Estatu federatua",
    "Tartomány",
)
# COUNTY and DISTRICT sit at opposite ends of the same hierarchy, so keep the
# English labels distinct: a COUNTY (Landkreis) contains municipalities, while a
# DISTRICT (Ortsteil) is a part of one. Both said "District" in English until
# 2026-08, which made the choice a coin flip for anyone reading only that label,
# and the German UI then said Landkreis where Ortsteil was meant.
COUNTY = _term(
    "county",
    "County",
    "Landkreis",
    "Arrondissement",
    "Circondario",
    "Landkreis",
    "Okraj",
    "Region",
    "Maakunta",
    "Län",
    "Fylke",
    "Okres",
    "Županija",
    "Powiat",
    "Condado",
    "Konderria",
    "Megye",
)

# --- Coordinates -------------------------------------------------------------
_MAP_HELP = (
    "Select your location on the map.",
    "Wählen Sie Ihren Standort auf der Karte.",
    "Sélectionnez votre emplacement sur la carte.",
    "Selezionate la vostra posizione sulla mappa.",
    "Selecteer uw locatie op de kaart.",
    "Izberite svojo lokacijo na zemljevidu.",
    "Vælg din lokation på kortet.",
    "Valitse sijaintisi kartalta.",
    "Välj din plats på kartan.",
    "Velg posisjonen din på kartet.",
    "Vyberte svoju polohu na mape.",  # codespell:ignore mape
    "Odaberite svoju lokaciju na karti.",
    "Wybierz swoją lokalizację na mapie.",
    "Selecciona tu ubicación en el mapa.",
    "Hautatu zure kokapena mapan.",
    "Válaszd ki a helyet a térképen.",
)
LATITUDE = _term(
    "latitude",
    "Latitude",
    "Breitengrad",
    "Latitude",
    "Latitudine",
    "Breedtegraad",
    "Zemljepisna širina",
    "Breddegrad",
    "Leveysaste",
    "Latitud",
    "Breddegrad",
    "Zemepisná šírka",
    "Geografska širina",
    "Szerokość geograficzna",
    "Latitud",
    "Latitudea",
    "Földrajzi szélesség",
    desc=_MAP_HELP,
)
LONGITUDE = _term(
    "longitude",
    "Longitude",
    "Längengrad",
    "Longitude",
    "Longitudine",
    "Lengtegraad",
    "Zemljepisna dolžina",
    "Længdegrad",
    "Pituusaste",
    "Longitud",
    "Lengdegrad",
    "Zemepisná dĺžka",
    "Geografska dužina",
    "Długość geograficzna",
    "Longitud",
    "Longitudea",
    "Földrajzi hosszúság",
    desc=_MAP_HELP,
)
LOCATION = _term(
    "location",
    "Collection location",
    "Abholort",
    "Point de collecte",
    "Posizione di raccolta",
    "Locatie van afvalinzameling",
    "Lokacija zbiranja",
    "Afhentningssted",
    "Keräyspaikka",
    "Hämtningsplats",
    "Hentested",
    "Miesto zberu",
    "Lokacija odvoza",
    "Miejsce odbioru",
    "Lugar de recogida",
    "Bilketako kokapena",
    "Gyűjtési hely",
    desc=_MAP_HELP,
)
GREEN_BIN_VOLUME = _term(
    "green_bin_volume",
    "Garden waste bin volume (litres)",
    "Volumen der Grünabfalltonne (Liter)",
    "Volume du bac à déchets verts (litres)",
    "Volume del contenitore per rifiuti verdi (litri)",
    "Inhoud van de tuinafvalcontainer (liter)",
    "Prostornina zabojnika za zeleni odrez (litri)",
    "Haveaffaldsbeholderens volumen (liter)",
    "Puutarhajäteastian tilavuus (litraa)",
    "Trädgårdskärlets volym (liter)",
    "Hageavfallsdunkens volum (liter)",
    "Objem nádoby na záhradný odpad (litre)",
    "Volumen spremnika za vrtni otpad (litre)",
    "Pojemność pojemnika na odpady zielone (litry)",
    "Volumen del contenedor de residuos de jardín (litros)",
    "Lorategiko hondakinen edukiontziaren bolumena (litroak)",
    "Zöldhulladékos kuka mérete (liter)",
)
GARDEN_WASTE_PLAN = _term(
    "garden_waste_plan",
    "Garden waste collection",
    "Grüngutabholung",
    "Collecte des déchets végétaux",
    "Raccolta dei rifiuti vegetali",
    "Inzameling van tuinafval",
    "Zbiranje zelenega odpada",
    "Haveaffaldsindsamling",
    "Puutarhajätteen keräys",
    "Trädgårdsavfallsinsamling",
    "Hageavfallsinnsamling",
    "Zber záhradného odpadu",
    "Odvoz vrtnog otpada",
    "Odbiór odpadów zielonych",
    "Recogida de residuos de jardín",
    "Lorategiko hondakinen bilketa",
    "Zöldhulladék-gyűjtés",
)

# --- Identifiers -------------------------------------------------------------
UPRN = _term(
    "uprn",
    "UPRN",
    "UPRN",
    "UPRN",
    "UPRN",
    "UPRN",
    "UPRN",
    "UPRN",
    "UPRN",
    "UPRN",
    "UPRN",
    "UPRN",
    "UPRN",
    "UPRN",
    "UPRN",
    "UPRN",
    "UPRN",
    desc=(
        "Your Unique Property Reference Number. Find it at https://www.findmyaddress.co.uk/",
        "Ihre Unique Property Reference Number (UPRN). Finden Sie sie unter https://www.findmyaddress.co.uk/",
        "Votre Unique Property Reference Number (UPRN). Trouvez-le sur https://www.findmyaddress.co.uk/",
        "Il vostro Unique Property Reference Number (UPRN). Lo trovate su https://www.findmyaddress.co.uk/",
        "Uw Unique Property Reference Number (UPRN). Vind het op https://www.findmyaddress.co.uk/",
        "Vaša edinstvena referenčna številka nepremičnine (UPRN). Najdete jo na https://www.findmyaddress.co.uk/",
        "Din Unique Property Reference Number. Find den på https://www.findmyaddress.co.uk/",
        "Kiinteistösi yksilöllinen UPRN-tunnus. Löydät sen osoitteesta https://www.findmyaddress.co.uk/",
        "Ditt Unique Property Reference Number. Hitta det på https://www.findmyaddress.co.uk/",
        "Ditt Unique Property Reference Number. Finn det på https://www.findmyaddress.co.uk/",
        "Vaše Unikátne referenčné číslo nehnuteľnosti (UPRN). Nájdete ho na https://www.findmyaddress.co.uk/",
        "Vaš Unique Property Reference Number (UPRN). Pronađite ga na https://www.findmyaddress.co.uk/",
        "Twój Unique Property Reference Number (UPRN). Znajdziesz go na stronie https://www.findmyaddress.co.uk/",
        "El número de referencia único de tu inmueble (UPRN). Puedes encontrarlo en https://www.findmyaddress.co.uk/",
        "Zure higiezinaren erreferentzia-zenbaki bakarra (UPRN). https://www.findmyaddress.co.uk/ helbidean aurki dezakezu.",
        "Az ingatlan egyedi brit azonosítója (Unique Property Reference Number). Itt keresheted meg: https://www.findmyaddress.co.uk/",
    ),
    # A UPRN is a run of digits, but YAML types an unquoted one as an int and
    # every provider wants it as text. This was the single most repeated
    # coercion in the sources before it moved here.
    coerce=as_text,
)
LOCATION_ID = _term(
    "location_id",
    "Location ID",
    "Standort-ID",
    "ID d'emplacement",
    "ID posizione",
    "Locatie-ID",
    "ID lokacije",
    "Lokations-ID",
    "Sijainnin tunnus",
    "Plats-ID",
    "Lokasjons-ID",
    "ID polohy",
    "ID lokacije",
    "ID lokalizacji",
    "ID de ubicación",
    "Kokapenaren IDa",
    "Helyazonosító",
)
AREA_ID = _term(
    "area_id",
    "Area ID",
    "Bereichs-ID",
    "ID de zone",
    "ID area",
    "Gebied-ID",
    "ID območja",
    "Område-ID",
    "Alueen tunnus",
    "Områdes-ID",
    "Område-ID",
    "ID oblasti",
    "ID područja",
    "ID obszaru",
    "ID de zona",
    "Eremuaren IDa",
    "Területazonosító",
)
CITY_ID = _term(
    "city_id",
    "City ID",
    "Stadt-ID",
    "ID de ville",
    "ID città",
    "Plaats-ID",
    "ID mesta",
    "By-ID",
    "Kaupungin tunnus",
    "Ort-ID",
    "Steds-ID",
    "ID mesta",
    "ID grada",
    "ID miasta",
    "ID de localidad",
    "Herriaren IDa",
    "Városazonosító",
)
SERVICE_ID = _term(
    "service_id",
    "Service ID",
    "Service-ID",
    "ID de service",
    "ID servizio",
    "Service-ID",
    "ID storitve",
    "Service-ID",
    "Palvelun tunnus",
    "Tjänste-ID",
    "Tjeneste-ID",
    "ID služby",
    "ID usluge",
    "ID usługi",
    "ID del servicio",
    "Zerbitzuaren IDa",
    "Szolgáltatásazonosító",
)
CUSTOMER_NUMBER = _term(
    "customer_number",
    "Customer Number",
    "Kundennummer",
    "Numéro de client",
    "Numero cliente",  # codespell:ignore cliente
    "Klantnummer",
    "Šifra stranke",
    "Kundenummer",
    "Asiakasnumero",
    "Kundnummer",
    "Kundenummer",
    "Číslo zákazníka",
    "Broj korisnika",
    "Numer klienta",
    "Número de cliente",  # codespell:ignore cliente
    "Bezero-zenbakia",
    "Ügyfélszám",
)
API_KEY = _term(
    "api_key",
    "API Key",
    "API-Schlüssel",
    "Clé API",
    "Chiave API",
    "API-sleutel",
    "API ključ",
    "API nøgle",
    "API-avain",
    "API-nyckel",
    "API-nøkkel",
    "Kľúč API",
    "API ključ",
    "Klucz API",
    "Clave de API",
    "API gakoa",
    "API-kulcs",
)

# --- Waste-specific ----------------------------------------------------------
WASTE_TYPES = _term(
    "waste_types",
    "Waste Types",
    "Abfallarten",
    "Types de déchets",
    "Tipi di rifiuto",
    "Afvalsoorten",
    "Tipi odpadkov",
    "Affaldstyper",
    "Jätelajit",
    "Avfallstyper",
    "Avfallstyper",
    "Druhy odpadu",
    "Vrste otpada",
    "Rodzaje odpadów",
    "Tipos de residuos",
    "Hondakin motak",
    "Hulladékfajták",
    desc=(
        "Optional filter: the waste types to include.",
        "Optionaler Filter: die einzuschließenden Abfallarten.",
        "Filtre facultatif : les types de déchets à inclure.",
        "Filtro facoltativo: i tipi di rifiuto da includere.",
        "Optioneel filter: de op te nemen afvalsoorten.",
        "Opcijski filter: tipi odpadkov, ki naj bodo vključeni.",
        "Valgfrit filter: affaldstyperne du vil inkludere.",
        "Valinnainen suodatin: sisällytettävät jätelajit.",
        "Valfritt filter: de avfallstyper som ska tas med.",  # codespell:ignore som
        "Valgfritt filter: avfallstypene som skal tas med.",  # codespell:ignore som
        "Voliteľný filter: druhy odpadu, ktoré sa majú zahrnúť.",
        "Neobavezni filtar: vrste otpada koje treba uključiti.",
        "Opcjonalny filtr: rodzaje odpadów, które mają zostać uwzględnione.",
        "Filtro opcional: los tipos de residuos que se incluirán.",
        "Aukerako iragazkia: sartu beharreko hondakin motak.",
        "Nem kötelező szűrő: a megjelenítendő hulladékfajták.",
    ),
    # Rendered as a plain text field (no generic multi-select), so the
    # config-flow UI stores what the visitor typed as one comma separated
    # string rather than a real list; a caller iterating the raw value would
    # otherwise get one character per iteration for a UI-entered filter.
    coerce=as_list,
)

WASTE_SECTOR = _term(
    "waste_sector",
    "Waste sector",
    "Abfallsektor",
    "Secteur ordure ménagère",
    "Settore rifiuti",
    "Afvalsector",
    "Sektor za odpadke",
    "Restaffaldssektor",
    "Sekajätealue",
    "Avfallssektor",
    "Avfallssektor",
    "Sektor odpadu",
    "Sektor otpada",
    "Sektor odpadów",
    "Sector de residuos",
    "Hondakinen sektorea",
    "Vegyes hulladék körzete",
    desc=(
        "This is the default sector.",
        "Dies ist der Standardsektor.",
        "Ce secteur est utilisé par défault",
        "Questo è il settore predefinito.",
        "Dit is de standaardsector.",
        "To je privzeti sektor.",
        "Dette er standardsektoren.",
        "Tämä on oletusalue.",
        "Detta är standardsektorn.",
        "Dette er standardsektoren.",
        "Toto je predvolený sektor.",
        "Ovo je zadani sektor.",
        "To jest domyślny sektor.",
        "Este es el sector predeterminado.",
        "Hau da sektore lehenetsia.",
        "Ez az alapértelmezett körzet.",
    ),
)


RECYCLING_SECTOR = _term(
    "recycling_sector",
    "Recycling sector",
    "Recyclingsektor",
    "Secteur recyclage",
    "Settore riciclaggio",
    "Recyclingsector",
    "Sektor za recikliranje",
    "Genbrugssektor",
    "Kierrätysalue",
    "Återvinningssektor",
    "Gjenvinningssektor",
    "Sektor recyklovateľného odpadu",
    "Sektor reciklabilnog otpada",
    "Sektor recyklingu",
    "Sector de reciclaje",
    "Birziklatzearen sektorea",
    "Szelektív hulladék körzete",
    desc=(
        "If value is different from waste sector.",
        "Wenn der Wert vom Abfallsektor abweicht.",
        "Si différent du secteur des ordures ménagères.",
        "Se il valore è diverso dal settore dei rifiuti.",
        "Alleen als deze afwijkt van de afvalsector.",
        "Če se razlikuje od sektorja za odpadke.",
        "Hvis den er forskellig fra restaffaldssektoren.",
        "Jos alue eroaa sekajätealueesta.",  # codespell:ignore alue
        "Om värdet skiljer sig från avfallssektorn.",
        "Hvis verdien er forskjellig fra avfallssektoren.",
        "Ak sa hodnota líši od sektora odpadu.",
        "Ako se vrijednost razlikuje od sektora otpada.",
        "Jeśli wartość różni się od sektora odpadów.",
        "Si el valor es distinto del sector de residuos.",
        "Balioa hondakinen sektorearen ezberdina bada.",
        "Csak akkor töltsd ki, ha eltér a vegyes hulladék körzetétől.",
    ),
)


BULKY_ITEMS_SECTOR = _term(
    "bulky_sector",
    "Bulky items sector",
    "Sperrmüllsektor",
    "Secteur item encombrants",
    "Settore rifiuti ingombranti",
    "Grofvuilsector",
    "Sektor za kosovne odpadke",
    "Storskraldssektor",
    "Suurjätealue",
    "Grovavfallssektor",
    "Grovavfallssektor",
    "Sektor objemného odpadu",
    "Sektor glomaznog otpada",
    "Sektor odpadów wielkogabarytowych",
    "Sector de residuos voluminosos",
    "Hondakin handien sektorea",
    "Lomtalanítás körzete",
    desc=(
        "If value is different from waste sector.",
        "Wenn der Wert vom Abfallsektor abweicht.",
        "Si différent du secteur des ordures ménagères.",
        "Se il valore è diverso dal settore dei rifiuti.",
        "Alleen als deze afwijkt van de afvalsector.",
        "Če se razlikuje od sektorja za odpadke.",
        "Hvis den er forskellig fra restaffaldssektoren.",
        "Jos alue eroaa sekajätealueesta.",  # codespell:ignore alue
        "Om värdet skiljer sig från avfallssektorn.",
        "Hvis verdien er forskjellig fra avfallssektoren.",
        "Ak sa hodnota líši od sektora odpadu.",
        "Ako se vrijednost razlikuje od sektora otpada.",
        "Jeśli wartość różni się od sektora odpadów.",
        "Si el valor es distinto del sector de residuos.",
        "Balioa hondakinen sektorearen ezberdina bada.",
        "Csak akkor töltsd ki, ha eltér a vegyes hulladék körzetétől.",
    ),
)


FOOD_WASTE_SECTOR = _term(
    "food_sector",
    "Food waste sector",
    "Biomüllsektor",
    "Secteur compost",
    "Settore rifiuti organici",
    "Voedselafvalsector",
    "Sektor za živilske odpadke",
    "Madaffaldssektor",
    "Ruokajätealue",
    "Matavfallssektor",
    "Matavfallssektor",
    "Sektor kuchynského odpadu",
    "Sektor kuhinjskog otpada",
    "Sektor odpadów kuchennych",
    "Sector de residuos alimentarios",
    "Elikagai-hondakinen sektorea",
    "Élelmiszer-hulladék körzete",
    desc=(
        "If value is different from waste sector.",
        "Wenn der Wert vom Abfallsektor abweicht.",
        "Si différent du secteur des ordures ménagères.",
        "Se il valore è diverso dal settore dei rifiuti.",
        "Alleen als deze afwijkt van de afvalsector.",
        "Če se razlikuje od sektorja za odpadke.",
        "Hvis den er forskellig fra restaffaldssektoren.",
        "Jos alue eroaa sekajätealueesta.",  # codespell:ignore alue
        "Om värdet skiljer sig från avfallssektorn.",
        "Hvis verdien er forskjellig fra avfallssektoren.",
        "Ak sa hodnota líši od sektora odpadu.",
        "Ako se vrijednost razlikuje od sektora otpada.",
        "Jeśli wartość różni się od sektora odpadów.",
        "Si el valor es distinto del sector de residuos.",
        "Balioa hondakinen sektorearen ezberdina bada.",
        "Csak akkor töltsd ki, ha eltér a vegyes hulladék körzetétől.",
    ),
)


GREEN_WASTE_SECTOR = _term(
    "green_sector",
    "Greens and leafs sector",
    "Grünabfallsektor",
    "Secteur résiduts verts et feuilles mortes",
    "Settore rifiuti verdi",
    "Sector voor tuinafval en bladeren",
    "Sektor za zeleni odpad in listje",
    "Haveaffalds- og løvsektor",
    "Puutarhajätteen ja lehtien alue",  # codespell:ignore alue
    "Sektor för trädgårdsavfall och löv",
    "Sektor for hageavfall og løv",
    "Sektor zeleného odpadu a lístia",
    "Sektor zelenog otpada i lišća",
    "Sektor odpadów zielonych i liści",
    "Sector de residuos vegetales y hojas",
    "Hondakin berdeen eta hostoen sektorea",
    "Zöldhulladék és falevél körzete",
    desc=(
        "If value is different from waste sector.",
        "Wenn der Wert vom Abfallsektor abweicht.",
        "Si différent du secteur des ordures ménagères.",
        "Se il valore è diverso dal settore dei rifiuti.",
        "Alleen als deze afwijkt van de afvalsector.",
        "Če se razlikuje od sektorja za odpadke.",
        "Hvis den er forskellig fra restaffaldssektoren.",
        "Jos alue eroaa sekajätealueesta.",  # codespell:ignore alue
        "Om värdet skiljer sig från avfallssektorn.",
        "Hvis verdien er forskjellig fra avfallssektoren.",
        "Ak sa hodnota líši od sektora odpadu.",
        "Ako se vrijednost razlikuje od sektora otpada.",
        "Jeśli wartość różni się od sektora odpadów.",
        "Si el valor es distinto del sector de residuos.",
        "Balioa hondakinen sektorearen ezberdina bada.",
        "Csak akkor töltsd ki, ha eltér a vegyes hulladék körzetétől.",
    ),
)


SERVICE_PROVIDER = _term(
    "provider",
    "Provider",
    "Anbieter",
    "Prestataire",
    "Gestore",
    "Aanbieder",
    "Ponudnik",
    "Udbyder",
    "Palveluntarjoaja",
    "Leverantör",
    "Leverandør",
    "Poskytovateľ",
    "Pružatelj usluge",
    "Dostawca",
    "Proveedor",
    "Hornitzailea",
    "Szolgáltató",
    desc=(
        "The company or authority that collects your waste.",
        "Der Entsorger oder Zweckverband, der Ihren Müll abholt.",
        "L'entreprise ou la collectivité qui collecte vos déchets.",
        "L'azienda o l'ente che raccoglie i tuoi rifiuti.",
        "Het bedrijf of de instantie die uw afval ophaalt.",
        "Podjetje ali organ, ki odvaža vaše odpadke.",
        "Det selskab eller den myndighed, der henter dit affald.",
        "Yritys tai viranomainen, joka kerää jätteesi.",
        "Företaget eller myndigheten som hämtar ditt avfall.",  # codespell:ignore som
        "Selskapet eller myndigheten som henter avfallet ditt.",  # codespell:ignore som
        "Spoločnosť alebo úrad, ktorý zváža váš odpad.",
        "Tvrtka ili tijelo koje odvozi vaš otpad.",
        "Firma lub urząd, który odbiera Twoje odpady.",
        "La empresa o entidad que recoge sus residuos.",
        "Zure hondakinak biltzen dituen enpresa edo erakundea.",
        "A hulladékot elszállító cég vagy hatóság.",
    ),
)
COLLECTION_RHYTHM = _term(
    "rhythm",
    "Collection frequency",
    "Abfuhrrhythmus",
    "Fréquence de collecte",
    "Frequenza di raccolta",
    "Inzamelfrequentie",
    "Pogostost odvoza",
    "Tømningsfrekvens",
    "Tyhjennysväli",
    "Tömningsintervall",
    "Tømmefrekvens",
    "Frekvencia vývozu",
    "Učestalost odvoza",
    "Częstotliwość odbioru",
    "Frecuencia de recogida",
    "Bilketa-maiztasuna",
    "Elszállítás gyakorisága",
    desc=(
        "How often your waste is collected, as specified by your provider.",
        "Wie oft Ihr Abfall laut Entsorger abgeholt wird.",
        "Fréquence de collecte indiquée par votre prestataire.",
        "Frequenza di raccolta indicata dal gestore.",
        "Hoe vaak uw afval volgens de inzamelaar wordt opgehaald.",
        "Pogostost odvoza, ki jo navaja izvajalec.",
        "Hvor ofte dit affald hentes ifølge din udbyder.",
        "Palveluntarjoajan ilmoittama tyhjennysväli.",
        "Hur ofta ditt avfall hämtas enligt din leverantör.",
        "Hvor ofte avfallet hentes ifølge leverandøren.",
        "Ako často sa odpad vyváža podľa poskytovateľa.",
        "Učestalost odvoza prema navodima pružatelja usluge.",
        "Częstotliwość odbioru odpadów podana przez firmę.",
        "Frecuencia de recogida indicada por el proveedor.",
        "Hornitzaileak adierazitako bilketa-maiztasuna.",
        "A szolgáltató által megadott elszállítási gyakoriság.",
    ),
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


def _check_coverage() -> None:
    """Labels (always) and descriptions (when present) cover every language."""
    for term in ALL_TERMS:
        missing = [lang for lang in SUPPORTED_LANGUAGES if lang not in term.labels]
        if missing:
            raise ValueError(f"FieldTerm {term.key!r} missing labels: {missing}")
        if term.descriptions:
            missing = [
                lang for lang in SUPPORTED_LANGUAGES if lang not in term.descriptions
            ]
            if missing:
                raise ValueError(
                    f"FieldTerm {term.key!r} missing descriptions: {missing}"
                )


_check_coverage()
