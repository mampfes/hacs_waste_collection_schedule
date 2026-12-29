"""Texts Home Assistant shows as they are, so no translation file reaches them.

The names of the overview sensors, the attribution and the errors a source
raises. Every language of the integration is covered (tests/test_texts.py).
"""

from __future__ import annotations

from babel.dates import format_datetime

from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequired,
    SourceArgumentRequiredWithSuggestions,
    SourceArgumentSuggestionsExceptionBase,
)

# next collection, days until collection, last update
_SENSORS = {
    "en": ("Next collection", "Days until collection", "Last update"),
    "de": ("Nächste Abholung", "Tage bis zur Abholung", "Letzte Aktualisierung"),
    "fr": ("Prochaine collecte", "Jours avant la collecte", "Dernière mise à jour"),
    "it": ("Prossima raccolta", "Giorni alla raccolta", "Ultimo aggiornamento"),
    "nl": ("Volgende inzameling", "Dagen tot inzameling", "Laatste update"),
    "sl": ("Naslednji odvoz", "Dni do odvoza", "Zadnja posodobitev"),
    "da": ("Næste afhentning", "Dage til afhentning", "Sidst opdateret"),
    "fi": ("Seuraava tyhjennys", "Päiviä tyhjennykseen", "Viimeisin päivitys"),
    "sv": ("Nästa hämtning", "Dagar till hämtning", "Senast uppdaterad"),
    "nb": (
        "Neste henting",
        "Dager til henting",
        "Sist oppdatert",  # codespell:ignore sist
    ),  # codespell:ignore sist
    "sk": ("Najbližší odvoz", "Dni do odvozu", "Posledná aktualizácia"),
    "hr": ("Sljedeći odvoz", "Dana do odvoza", "Zadnje ažuriranje"),
    "pl": ("Następny odbiór", "Dni do odbioru", "Ostatnia aktualizacja"),
    "es": ("Próxima recogida", "Días hasta la recogida", "Última actualización"),
    "eu": ("Hurrengo bilketa", "Bilketara arteko egunak", "Azken eguneratzea"),
    "hu": ("Következő gyűjtés", "Napok a gyűjtésig", "Utolsó frissítés"),
}

# value not found, value matches several, value missing, choose from the list,
# check the spelling
_ERRORS = {
    "de": (
        "„{value}“ wurde nicht gefunden.",
        "„{value}“ passt zu mehreren Einträgen.",  # codespell:ignore passt
        "Diese Angabe wird benötigt.",
        "Wähle einen Eintrag aus der Liste.",
        "Prüfe die Schreibweise.",
    ),
    "fr": (
        "« {value} » est introuvable.",
        "« {value} » correspond à plusieurs entrées.",
        "Ce champ est nécessaire.",
        "Choisissez une valeur dans la liste.",
        "Vérifiez l'orthographe.",
    ),
    "it": (
        "“{value}” non è stato trovato.",
        "“{value}” corrisponde a più voci.",
        "Questo campo è necessario.",
        "Scegli un valore dall'elenco.",
        "Controlla l'ortografia.",
    ),
    "nl": (
        "'{value}' is niet gevonden.",
        "'{value}' komt met meerdere items overeen.",
        "Dit veld is nodig.",
        "Kies een waarde uit de lijst.",
        "Controleer de spelling.",
    ),
    "sl": (
        "Vrednosti »{value}« ni mogoče najti.",
        "Vrednost »{value}« ustreza več vnosom.",
        "To polje je potrebno.",
        "Izberite vrednost s seznama.",
        "Preverite črkovanje.",
    ),
    "da": (
        '"{value}" blev ikke fundet.',
        '"{value}" passer til flere poster.',
        "Dette felt er nødvendigt.",
        "Vælg en værdi fra listen.",
        "Kontrollér stavemåden.",
    ),
    "fi": (
        "Arvoa ”{value}” ei löytynyt.",
        "Arvo ”{value}” vastaa useaa kohdetta.",
        "Tämä kenttä tarvitaan.",
        "Valitse arvo luettelosta.",
        "Tarkista kirjoitusasu.",
    ),
    "sv": (
        "”{value}” hittades inte.",
        "”{value}” matchar flera poster.",
        "Det här fältet behövs.",
        "Välj ett värde i listan.",
        "Kontrollera stavningen.",
    ),
    "nb": (
        "«{value}» ble ikke funnet.",
        "«{value}» passer til flere oppføringer.",
        "Dette feltet er nødvendig.",
        "Velg en verdi fra listen.",
        "Kontroller skrivemåten.",
    ),
    "sk": (
        "Hodnota „{value}“ sa nenašla.",
        "Hodnota „{value}“ zodpovedá viacerým položkám.",
        "Toto pole je potrebné.",
        "Vyberte hodnotu zo zoznamu.",
        "Skontrolujte pravopis.",
    ),
    "hr": (
        "Vrijednost „{value}” nije pronađena.",
        "Vrijednost „{value}” odgovara više unosa.",
        "Ovo je polje potrebno.",
        "Odaberite vrijednost s popisa.",
        "Provjerite pravopis.",
    ),
    "pl": (
        "Nie znaleziono wartości „{value}”.",
        "Wartość „{value}” pasuje do kilku pozycji.",
        "To pole jest wymagane.",
        "Wybierz wartość z listy.",
        "Sprawdź pisownię.",
    ),
    "es": (
        "No se encontró «{value}».",
        "«{value}» coincide con varias entradas.",
        "Este campo es necesario.",
        "Elige un valor de la lista.",
        "Comprueba la ortografía.",
    ),
    "eu": (
        "Ez da «{value}» aurkitu.",
        "«{value}» hainbat sarrerarekin bat dator.",
        "Eremu hau beharrezkoa da.",
        "Aukeratu zerrendako balio bat.",
        "Egiaztatu ortografia.",
    ),
    "hu": (
        "A(z) „{value}” nem található.",
        "A(z) „{value}” több bejegyzésre is illik.",
        "Ezt a mezőt is ki kell tölteni.",
        "Válassz a listából.",
        "Ellenőrizd a helyesírást.",
    ),
}


def _base(language: str | None) -> str:
    """The integration's language for one of Home Assistant's ("hu", "de-CH")."""
    base = (language or "en").replace("-", "_").split("_")[0].lower()
    return base if base in _SENSORS else "en"


def sensor_names(language: str | None) -> tuple[str, str, str]:
    """The overview sensors' names: next collection, days until, last update."""
    return _SENSORS[_base(language)]


def attribution(refreshtime, language: str | None) -> str:
    """When the dates were last fetched, below a sensor's attributes."""
    base = _base(language)
    if base == "en":
        shown = refreshtime.strftime("%x %X") if refreshtime else ""
    else:
        shown = (
            format_datetime(
                refreshtime, "medium", tzinfo=refreshtime.tzinfo, locale=base
            )
            if refreshtime
            else ""
        )
    return f"{_SENSORS[base][2]}: {shown}"


def error_message(error: Exception, language: str | None) -> str:
    """What to tell the user about a source's error.

    An error the source words itself is shown in its own words, which are
    English unless the source gives them as ``exceptions.Localized``.
    """
    base = _base(language)
    english = (
        error.simple_message
        if isinstance(error, SourceArgumentSuggestionsExceptionBase)
        else str(error)
    )
    if base == "en":
        return english
    not_found, ambiguous, required, choose, spelling = _ERRORS[base]
    suggested = isinstance(error, SourceArgumentSuggestionsExceptionBase) and bool(
        list(error.suggestions)
    )
    own = getattr(getattr(error, "wording", None), "translations", {}).get(base)
    if isinstance(
        error, SourceArgumentNotFound | SourceArgumentNotFoundWithSuggestions
    ):
        first = not_found.format(value=error.value)
        return f"{first} {own or (choose if suggested else spelling)}"
    if isinstance(error, SourceArgAmbiguousWithSuggestions):
        return f"{ambiguous.format(value=error.value)} {choose}"
    if isinstance(
        error, SourceArgumentRequired | SourceArgumentRequiredWithSuggestions
    ):
        return " ".join(
            part for part in (required, own, choose if suggested else None) if part
        )
    return own or english
