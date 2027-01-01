"""Maintained common sensor UI strings applied before provider generation."""

from copy import deepcopy

from sensor_translation_labels import COMMON_LABELS

CUSTOMIZE_RESET_LABELS = {
    "en": (
        "Reset individual settings (optional)",
        "Selected settings return to their defaults, even if a value is entered above. Other edits are applied normally.",
        "Alias",
        "Icon",
        "Picture",
        "Color",
        "Dedicated calendar title",
        "Day offset",
    ),
    "de": (
        "Einzelne Einstellungen zurücksetzen (optional)",
        "Ausgewählte Einstellungen werden auf Standard zurückgesetzt, auch wenn oben ein Wert eingetragen ist. Andere Änderungen werden wie gewohnt übernommen.",
        "Alias",
        "Icon",
        "Bild",
        "Farbe",
        "Titel des eigenen Kalenders",
        "Tagesoffset",
    ),
    "fr": (
        "Réinitialiser des réglages (facultatif)",
        "Les réglages sélectionnés reprennent leur valeur par défaut, même si une valeur est saisie ci-dessus. Les autres modifications sont appliquées normalement.",
        "Alias",
        "Icône",
        "Image",
        "Couleur",
        "Titre du calendrier dédié",
        "Décalage en jours",
    ),
    "it": (
        "Ripristina singole impostazioni (facoltativo)",
        "Le impostazioni selezionate tornano ai valori predefiniti anche se sopra è inserito un valore. Le altre modifiche vengono applicate normalmente.",
        "Alias",
        "Icona",
        "Immagine",
        "Colore",
        "Titolo del calendario dedicato",
        "Offset giorni",
    ),
    "nl": (
        "Afzonderlijke instellingen herstellen (optioneel)",
        "Geselecteerde instellingen krijgen hun standaardwaarde terug, ook als hierboven een waarde is ingevuld. Andere wijzigingen worden normaal toegepast.",
        "Alias",
        "Icoon",
        "Afbeelding",
        "Kleur",
        "Titel van eigen kalender",
        "Dagverschuiving",
    ),
    "sl": (
        "Ponastavi posamezne nastavitve (izbirno)",
        "Izbrane nastavitve se ponastavijo na privzete vrednosti, tudi če je zgoraj vnesena vrednost. Druge spremembe se uporabijo običajno.",
        "Vzdevek",
        "Ikona",
        "Slika",
        "Barva",
        "Naslov namenskega koledarja",
        "Zamik dni",
    ),
    "da": (
        "Nulstil enkelte indstillinger (valgfrit)",
        "Valgte indstillinger nulstilles til standardværdier, også hvis der er angivet en værdi ovenfor. Andre ændringer anvendes som normalt.",  # codespell:ignore som
        "Alias",
        "Ikon",
        "Billede",
        "Farve",
        "Dedikeret kalendertitel",
        "Dagsforskydning",
    ),
    "es": (
        "Restablecer ajustes individuales (opcional)",
        "Los ajustes seleccionados recuperan sus valores predeterminados aunque se haya introducido un valor arriba. Los demás cambios se aplican normalmente.",
        "Alias",
        "Icono",
        "Imagen",
        "Color",
        "Título del calendario dedicado",
        "Desplazamiento de días",
    ),
    "fi": (
        "Palauta yksittäiset asetukset (valinnainen)",
        "Valitut asetukset palautetaan oletusarvoihin, vaikka yllä olisi annettu arvo. Muut muutokset otetaan käyttöön normaalisti.",
        "Alias",
        "Kuvake",
        "Kuva",
        "Väri",
        "Erillisen kalenterin nimi",
        "Päiväsiirtymä",
    ),
    "hr": (
        "Vrati pojedinačne postavke (neobavezno)",
        "Odabrane postavke vraćaju se na zadane vrijednosti čak i ako je iznad unesena vrijednost. Ostale promjene primjenjuju se uobičajeno.",
        "Pseudonim",
        "Ikona",
        "Slika",
        "Boja",
        "Naslov zasebnog kalendara",
        "Pomak dana",
    ),
    "nb": (
        "Tilbakestill enkelte innstillinger (valgfritt)",
        "Valgte innstillinger tilbakestilles til standardverdier, selv om en verdi er angitt ovenfor. Andre endringer brukes som normalt.",  # codespell:ignore selv,som
        "Alias",
        "Ikon",
        "Bilde",
        "Farge",
        "Tittel på egen kalender",
        "Dagsforskyvning",
    ),
    "pl": (
        "Przywróć ustawienia domyślne (opcjonalnie)",
        "Wybrane ustawienia wrócą do wartości domyślnych, nawet jeśli powyżej wpisano wartość. Pozostałe zmiany są stosowane normalnie.",
        "Alias",
        "Ikona",
        "Obraz",
        "Kolor",
        "Tytuł osobnego kalendarza",
        "Przesunięcie dni",
    ),
    "sk": (
        "Obnoviť jednotlivé nastavenia (voliteľné)",
        "Vybrané nastavenia sa obnovia na predvolené hodnoty, aj keď je vyššie zadaná hodnota. Ostatné zmeny sa použijú normálne.",
        "Alias",
        "Ikona",
        "Obrázok",
        "Farba",
        "Názov samostatného kalendára",
        "Posun dní",
    ),
    "sv": (
        "Återställ enskilda inställningar (valfritt)",
        "Valda inställningar återställs till standardvärden även om ett värde har angetts ovan. Övriga ändringar tillämpas som vanligt.",  # codespell:ignore som
        "Alias",
        "Ikon",
        "Bild",
        "Färg",
        "Titel på separat kalender",  # codespell:ignore separat
        "Dagförskjutning",
    ),
    "eu": (
        "Berrezarri banakako ezarpenak (aukerakoa)",
        "Hautatutako ezarpenak balio lehenetsietara itzultzen dira, goian balio bat sartu bada ere. Gainerako aldaketak ohiko moduan aplikatzen dira.",
        "Alias",
        "Ikonoa",
        "Irudia",
        "Kolorea",
        "Egutegi bereiziaren izenburua",
        "Egunen desplazamendua",
    ),
    "hu": (
        "Egyes beállítások visszaállítása (nem kötelező)",
        "A kijelölt beállítások visszaállnak az alapértelmezett értékükre, akkor is, ha fent megadtál egy értéket. A többi módosítás a szokásos módon érvényesül.",
        "Megjelenített név",
        "Ikon",
        "Kép",
        "Szín",
        "Külön naptár neve",
        "Dátum eltolása (nap)",
    ),
}


CUSTOMIZE_UI_HINTS = {
    "en": (
        "To restore the default color, select Color in the reset list.",
        "Choose a mode for each waste type. Use the advanced rule selection separately to configure provider labels or wildcard patterns.",
    ),
    "de": (
        "Wähle Farbe in der Liste zum Zurücksetzen, um die Standardfarbe wiederherzustellen.",
        "Wähle für jede Abfallart einen Modus. Verwende die erweiterte Regelauswahl getrennt davon, um Anbieterbezeichnungen oder Platzhaltermuster zu konfigurieren.",
    ),
    "fr": (
        "Pour restaurer la couleur par défaut, sélectionnez Couleur dans la liste de réinitialisation.",
        "Choisissez un mode pour chaque type de déchet. Utilisez séparément la sélection avancée pour configurer les libellés du fournisseur ou les motifs avec caractères génériques.",
    ),
    "it": (
        "Per ripristinare il colore predefinito, seleziona Colore nell'elenco di ripristino.",
        "Scegli una modalità per ogni tipo di rifiuto. Usa separatamente la selezione avanzata per configurare le denominazioni del fornitore o i caratteri jolly.",
    ),
    "nl": (
        "Selecteer Kleur in de herstellijst om de standaardkleur terug te zetten.",
        "Kies een modus voor elk afvaltype. Gebruik de geavanceerde regelselectie afzonderlijk om leveranciersnamen of jokerpatronen te configureren.",
    ),
    "sl": (
        "Za obnovitev privzete barve izberi Barva na seznamu za ponastavitev.",
        "Izberi način za vsako vrsto odpadkov. Uporabi napredno izbiro pravil ločeno za nastavitev oznak ponudnika ali vzorcev z nadomestnimi znaki.",
    ),
    "da": (
        "Vælg Farve på nulstillingslisten for at gendanne standardfarven.",
        "Vælg en tilstand for hver affaldstype. Brug det avancerede regelvalg separat til at konfigurere udbyderens betegnelser eller mønstre med jokertegn.",  # codespell:ignore separat
    ),
    "es": (
        "Para recuperar el color predeterminado, selecciona Color en la lista de restablecimiento.",
        "Elige un modo para cada tipo de residuo. Usa por separado la selección avanzada de reglas para configurar las etiquetas del proveedor o patrones con comodines.",
    ),
    "fi": (
        "Palauta oletusväri valitsemalla Väri palautusluettelosta.",
        "Valitse kullekin jätelajille tila. Käytä sääntöjen lisävalintaa erikseen palveluntarjoajan nimien tai jokerimerkkien määrittämiseen.",
    ),
    "hr": (
        "Za vraćanje zadane boje odaberite Boja na popisu za vraćanje postavki.",
        "Odaberite način za svaku vrstu otpada. Napredni odabir pravila koristite zasebno za postavljanje oznaka pružatelja ili uzoraka sa zamjenskim znakovima.",
    ),
    "nb": (
        "Velg Farge i tilbakestillingslisten for å gjenopprette standardfargen.",
        "Velg en modus for hver avfallstype. Bruk det avanserte regelvalget separat for å konfigurere leverandørens betegnelser eller mønstre med jokertegn.",  # codespell:ignore separat
    ),
    "pl": (
        "Aby przywrócić domyślny kolor, wybierz Kolor na liście przywracania ustawień.",
        "Wybierz tryb dla każdego rodzaju odpadów. Użyj zaawansowanego wyboru reguł osobno, aby skonfigurować nazwy dostawcy lub wzorce z symbolami wieloznacznymi.",
    ),
    "sk": (
        "Ak chcete obnoviť predvolenú farbu, vyberte Farba v zozname obnovenia nastavení.",
        "Vyberte režim pre každý druh odpadu. Rozšírený výber pravidiel použite samostatne na nastavenie označení poskytovateľa alebo vzorov so zástupnými znakmi.",
    ),
    "sv": (
        "Välj Färg i återställningslistan för att återställa standardfärgen.",
        "Välj ett läge för varje avfallstyp. Använd det avancerade regelvalet separat för att konfigurera leverantörens beteckningar eller mönster med jokertecken.",  # codespell:ignore separat
    ),
    "eu": (
        "Kolore lehenetsia berreskuratzeko, hautatu Kolorea berrezartzeko zerrendan.",
        "Aukeratu modu bat hondakin mota bakoitzerako. Erabili arauen hautaketa aurreratua bereizita hornitzailearen etiketak edo komodinak dituzten ereduak konfiguratzeko.",
    ),
    "hu": (
        "Az alapértelmezett szín visszaállításához válaszd a Szín lehetőséget a visszaállítási listában.",
        "Válassz módot minden hulladékfajtához. A szolgáltatói megnevezések és a helyettesítő karakteres minták beállításához használd külön a speciális szabálykijelölést.",
    ),
}

# Home Assistant renders data_description under its field. A custom state
# template replaces the rendered state, so "State text" and "Language" have no
# effect on that sensor while one is set; the form never said so (#8815).
CUSTOM_TEMPLATE_HINTS = {
    "en": "While a custom state template is set, it replaces the state text and Language has no effect on that sensor.",
    "de": "Solange eine eigene Statusvorlage gesetzt ist, ersetzt sie den Statustext und Sprache wirkt bei diesem Sensor nicht.",
    "fr": "Tant qu’un modèle d’état personnalisé est défini, il remplace le texte d’état et la langue n’a aucun effet sur ce capteur.",  # codespell:ignore remplace
    "it": "Finché è impostato un modello di stato personalizzato, sostituisce il testo dello stato e la lingua non ha effetto su questo sensore.",
    "nl": "Zolang een eigen statussjabloon is ingesteld, vervangt dat de statustekst en heeft Taal geen effect op deze sensor.",
    "sl": "Dokler je nastavljena predloga stanja po meri, nadomesti besedilo stanja in jezik ne vpliva na ta senzor.",
    "da": "Så længe en brugerdefineret tilstandsskabelon er angivet, erstatter den statusteksten, og Sprog har ingen virkning på denne sensor.",
    "fi": "Niin kauan kuin mukautettu tilamalli on asetettu, se korvaa tilan tekstin eikä kielellä ole vaikutusta tähän anturiin.",
    "sv": "Så länge en egen tillståndsmall är angiven ersätter den tillståndstexten och Språk har ingen effekt på den här sensorn.",  # codespell:ignore effekt
    "nb": "Så lenge en egendefinert tilstandsmal er angitt, erstatter den tilstandsteksten og Språk har ingen virkning på denne sensoren.",
    "sk": "Kým je nastavená vlastná šablóna stavu, nahrádza text stavu a jazyk na tento senzor nemá vplyv.",
    "hr": "Dok je postavljen prilagođeni predložak stanja, zamjenjuje tekst stanja i jezik ne utječe na ovaj senzor.",  # codespell:ignore tekst
    "pl": "Dopóki ustawiony jest własny szablon stanu, zastępuje on tekst stanu, a język nie ma wpływu na ten czujnik.",  # codespell:ignore tekst
    "es": "Mientras haya una plantilla de estado personalizada, sustituye al texto del estado y el idioma no afecta a este sensor.",
    "eu": "Egoera-txantiloi pertsonalizatua ezarrita dagoen bitartean, hark ordezten du egoeraren testua eta hizkuntzak ez du eraginik sentsore honetan.",
    "hu": "Amíg egyéni állapotsablon van beállítva, az helyettesíti az állapot szövegét, a nyelv pedig nem hat erre az érzékelőre.",
}


def apply_customize_reset_translations(translations, language):
    """Keep reset and color controls shared across setup and options UI."""
    label, description, *fields = CUSTOMIZE_RESET_LABELS.get(
        language, CUSTOMIZE_RESET_LABELS["en"]
    )
    steps = {
        context: (
            translations.setdefault(context, {})
            .setdefault("step", {})
            .setdefault("customize", {})
        )
        for context in ("config", "options")
    }
    keys = (
        "alias",
        "icon",
        "picture",
        "color",
        "dedicated_calendar_title",
        "day_offset",
    )
    fallback = dict(zip(keys, fields, strict=True))
    labels = {
        key: steps["options"].get("data", {}).get(key)
        or steps["config"].get("data", {}).get(key)
        or fallback[key]
        for key in keys
    }
    # Prefer the translated fallback over an untranslated English field.
    english_fields = dict(zip(keys, CUSTOMIZE_RESET_LABELS["en"][2:], strict=True))
    for key in keys:
        if labels[key] == english_fields[key]:
            labels[key] = fallback[key]
    labels["color"] = fallback["color"]
    color_hint, _ = CUSTOMIZE_UI_HINTS.get(language, CUSTOMIZE_UI_HINTS["en"])
    for step in steps.values():
        step.setdefault("data", {}).update(labels)
        step["data"]["reset_fields"] = label
        step.setdefault("data_description", {}).update(
            reset_fields=description, color=color_hint
        )
    translations.setdefault("selector", {})["customize_reset_fields"] = {
        "options": labels
    }


FIELD_LABELS = {
    "en": (
        "Name",
        "Enabled",
        "State text",
        "Language",
        "Date format",
        "Details format",
        "Count",
        "Lead time (days)",
        "Each type only once",
        "Exclude types",
        "Advanced settings",
        "Action",
        "Waste types",
        "Sensor kind",
    ),
    "es": (
        "Nombre",
        "Activado",
        "Texto del estado",
        "Idioma",
        "Formato de fecha",
        "Formato de los detalles",
        "Cantidad",
        "Antelación (días)",
        "Cada tipo solo una vez",
        "Excluir tipos",
        "Configuración avanzada",
        "Acción",
        "Tipos de residuo",
        "Tipo de sensor",
    ),
    "de": (
        "Name",
        "Aktiviert",
        "Statustext",
        "Sprache",
        "Datumsformat",
        "Detailformat",
        "Anzahl",
        "Vorlaufzeit (Tage)",
        "Jede Art nur einmal",
        "Arten ausschließen",
        "Erweiterte Einstellungen",
        "Aktion",  # codespell:ignore aktion
        "Abfallarten",
        "Sensorart",
    ),
    "fr": (
        "Nom",
        "Activé",
        "Texte d'état",
        "Langue",
        "Format de date",
        "Format des détails",
        "Nombre",
        "Délai (jours)",
        "Chaque type une seule fois",
        "Types exclus",
        "Paramètres avancés",
        "Action",
        "Types de déchets",
        "Type de capteur",
    ),
    "it": (
        "Nome",
        "Abilitato",
        "Testo dello stato",
        "Lingua",
        "Formato data",
        "Formato dettagli",
        "Numero",
        "Anticipo (giorni)",
        "Ogni tipo una sola volta",
        "Tipi esclusi",
        "Impostazioni avanzate",
        "Azione",
        "Tipi di rifiuti",
        "Tipo di sensore",
    ),
    "eu": (
        "Izena",
        "Gaituta",
        "Egoeraren testua",
        "Hizkuntza",
        "Data-formatua",
        "Xehetasunen formatua",
        "Kopurua",
        "Aurrerapena (egunak)",
        "Mota bakoitza behin bakarrik",
        "Baztertu motak",
        "Ezarpen aurreratuak",
        "Ekintza",
        "Hondakin motak",
        "Sentsore mota",
    ),
    "nl": (
        "Naam",
        "Ingeschakeld",
        "Statustekst",
        "Taal",
        "Datumnotatie",
        "Detailnotatie",
        "Aantal",
        "Vooruitblik (dagen)",
        "Elk type één keer",
        "Typen uitsluiten",
        "Geavanceerde instellingen",
        "Actie",
        "Afvaltypen",
        "Sensortype",
    ),
    "sl": (
        "Ime",
        "Omogočeno",
        "Besedilo stanja",
        "Jezik",
        "Oblika datuma",
        "Oblika podrobnosti",
        "Število",
        "Čas vnaprej (dni)",
        "Vsaka vrsta samo enkrat",
        "Izključene vrste",
        "Napredne nastavitve",
        "Dejanje",
        "Vrste odpadkov",
        "Vrsta senzorja",
    ),
    "da": (
        "Navn",
        "Aktiveret",
        "Statustekst",
        "Sprog",
        "Datoformat",
        "Detaljeformat",
        "Antal",
        "Fremtidig periode (dage)",  # codespell:ignore periode
        "Hver type kun én gang",
        "Udelad typer",
        "Avancerede indstillinger",
        "Handling",
        "Affaldstyper",
        "Sensortype",
    ),
    "fi": (
        "Nimi",
        "Käytössä",
        "Tilan teksti",
        "Kieli",
        "Päivämäärän muoto",
        "Tietojen muoto",
        "Määrä",
        "Ennakkoaika (päivää)",
        "Jokainen jätelaji vain kerran",
        "Poissuljetut jätelajit",
        "Lisäasetukset",
        "Toiminto",
        "Jätelajit",
        "Anturin tyyppi",
    ),
    "sv": (
        "Namn",
        "Aktiverad",
        "Tillståndstext",
        "Språk",
        "Datumformat",
        "Detaljformat",
        "Antal",
        "Framförhållning (dagar)",
        "Varje typ endast en gång",
        "Uteslut typer",
        "Avancerade inställningar",
        "Åtgärd",
        "Avfallstyper",
        "Sensortyp",
    ),
    "nb": (
        "Navn",
        "Aktivert",
        "Tilstandstekst",
        "Språk",
        "Datoformat",
        "Detaljformat",
        "Antall",
        "Se fremover (dager)",
        "Hver type bare én gang",
        "Utelat typer",
        "Avanserte innstillinger",
        "Handling",
        "Avfallstyper",
        "Sensortype",
    ),
    "pl": (
        "Nazwa",
        "Włączone",
        "Tekst stanu",  # codespell:ignore tekst
        "Język",
        "Format daty",  # codespell:ignore daty
        "Format szczegółów",
        "Liczba",
        "Wyprzedzenie (dni)",
        "Każdy rodzaj tylko raz",
        "Wyklucz rodzaje",
        "Ustawienia zaawansowane",
        "Akcja",
        "Rodzaje odpadów",
        "Typ sensora",
    ),
    "sk": (
        "Názov",
        "Zapnuté",
        "Text stavu",
        "Jazyk",
        "Formát dátumu",
        "Formát podrobností",
        "Počet",
        "Predstih (dni)",
        "Každý typ iba raz",
        "Vylúčiť typy",
        "Rozšírené nastavenia",
        "Akcia",
        "Druhy odpadu",
        "Typ senzora",
    ),
    "hr": (
        "Naziv",
        "Omogućeno",
        "Tekst stanja",  # codespell:ignore tekst
        "Jezik",
        "Format datuma",
        "Format pojedinosti",
        "Broj",
        "Unaprijed (dana)",
        "Svaka vrsta samo jednom",
        "Isključi vrste",
        "Napredne postavke",
        "Radnja",
        "Vrste otpada",
        "Vrsta senzora",
    ),
    "hu": (
        "Név",
        "Bekapcsolva",
        "Állapot szövege",
        "Nyelv",
        "Dátumformátum",
        "Részletek formátuma",
        "Darabszám",
        "Előretekintés (nap)",
        "Minden hulladékfajta csak egyszer",
        "Kizárt hulladékfajták",
        "Speciális beállítások",
        "Művelet",
        "Hulladékfajták",
        "Érzékelő típusa",
    ),
}
FIELD_KEYS = (
    "name",
    "enabled",
    "state_format",
    "language",
    "date_format",
    "details_format",
    "count",
    "leadtime",
    "unique_types",
    "exclude_types",
    "advanced",
    "action",
    "types",
    "kind",
)
# The further sources a sensor merges with its own; only the options form has it.
INCLUDED_SOURCES_LABELS = {
    "en": "Also include these sources",
    "de": "Auch diese Quellen einbeziehen",
    "fr": "Inclure aussi ces sources",
    "it": "Includi anche queste fonti",
    "nl": "Ook deze bronnen meenemen",
    "sl": "Vključi tudi te vire",
    "da": "Medtag også disse kilder",
    "fi": "Sisällytä myös nämä lähteet",
    "sv": "Ta även med dessa källor",
    "nb": "Ta også med disse kildene",
    "sk": "Zahrnúť aj tieto zdroje",
    "hr": "Uključi i ove izvore",
    "pl": "Uwzględnij też te źródła",
    "es": "Incluir también estas fuentes",
    "eu": "Sartu iturri hauek ere",
    "hu": "Ezek a források is",
}
MENUS = {
    "en": (
        "Source settings",
        "Sensors",
        "Waste types",
        "Edit sensor",
        "Predefined sensors",
        "Device controls",
        "Automatically add newly discovered types",
    ),
    "es": (
        "Configuración de la fuente",
        "Sensores",
        "Tipos de residuo",
        "Editar sensor",
        "Sensores predefinidos",
        "Controles del dispositivo",  # codespell:ignore controles
        "Añadir automáticamente los nuevos tipos detectados",
    ),
    "de": (
        "Quelleneinstellungen",
        "Sensoren",
        "Abfallarten",
        "Sensor bearbeiten",
        "Vordefinierte Sensoren",
        "Gerätesteuerung",
        "Neu erkannte Arten automatisch hinzufügen",
    ),
    "fr": (
        "Paramètres de la source",
        "Capteurs",
        "Types de déchets",
        "Modifier le capteur",
        "Capteurs prédéfinis",
        "Commandes par appareil",  # codespell:ignore appareil
        "Ajouter automatiquement les nouveaux types",
    ),
    "it": (
        "Impostazioni della fonte",
        "Sensori",
        "Tipi di rifiuti",
        "Modifica sensore",
        "Sensori predefiniti",
        "Controlli del dispositivo",
        "Aggiungi automaticamente i nuovi tipi",
    ),
    "eu": (
        "Iturriaren ezarpenak",
        "Sentsoreak",
        "Hondakin motak",
        "Editatu sentsorea",
        "Aurrez definitutako sentsoreak",
        "Gailuaren kontrolak",
        "Gehitu automatikoki aurkitutako mota berriak",
    ),
    "nl": (
        "Broninstellingen",
        "Sensoren",
        "Afvaltypen",
        "Sensor bewerken",
        "Voorgedefinieerde sensoren",
        "Apparaatbediening",
        "Nieuwe typen automatisch toevoegen",
    ),
    "sl": (
        "Nastavitve vira",
        "Senzorji",
        "Vrste odpadkov",
        "Uredi senzor",
        "Vnaprej določeni senzorji",
        "Upravljanje naprave",
        "Samodejno dodaj nove vrste",
    ),
    "da": (
        "Kildeindstillinger",
        "Sensorer",
        "Affaldstyper",
        "Rediger sensor",
        "Foruddefinerede sensorer",
        "Enhedsstyring",
        "Tilføj automatisk nye typer",
    ),
    "fi": (
        "Lähteen asetukset",
        "Anturit",
        "Jätelajit",
        "Muokkaa anturia",
        "Esimääritetyt anturit",
        "Laitteen ohjaimet",
        "Lisää uudet jätelajit automaattisesti",
    ),
    "sv": (
        "Källinställningar",
        "Sensorer",
        "Avfallstyper",
        "Redigera sensor",
        "Fördefinierade sensorer",
        "Enhetskontroller",
        "Lägg automatiskt till nya typer",
    ),
    "nb": (
        "Kildeinnstillinger",
        "Sensorer",
        "Avfallstyper",
        "Rediger sensor",
        "Forhåndsdefinerte sensorer",
        "Enhetskontroller",
        "Legg til nye typer automatisk",
    ),
    "pl": (
        "Ustawienia źródła",
        "Sensory",
        "Rodzaje odpadów",
        "Edytuj sensor",
        "Wstępnie zdefiniowane sensory",
        "Elementy sterujące urządzenia",
        "Automatycznie dodawaj nowo wykryte rodzaje",
    ),
    "sk": (
        "Nastavenia zdroja",
        "Senzory",
        "Druhy odpadu",
        "Upraviť senzor",
        "Preddefinované senzory",
        "Ovládacie prvky zariadenia",
        "Automaticky pridávať novo zistené typy",
    ),
    "hr": (
        "Postavke izvora",
        "Senzori",
        "Vrste otpada",
        "Uredi senzor",
        "Unaprijed definirani senzori",
        "Kontrole uređaja",
        "Automatski dodaj novo otkrivene vrste",
    ),
    "hu": (
        "Forrás beállításai",
        "Érzékelők",
        "Hulladékfajták",
        "Érzékelő szerkesztése",
        "Előre megadott érzékelők",
        "Eszközvezérlők",
        "Újonnan észlelt hulladékfajták automatikus hozzáadása",
    ),
}
CHOICE_LABELS = {
    "types_in_days": "Types and countdown",
    "in_days": "Countdown",
    "relative": "Today / Tomorrow / in N days",
    "date": "Collection date",
    "types": "Collection types",
    "days": "Number of days",
    "custom": "Custom template",
    "dmy": "DD.MM.YYYY",
    "weekday_dmy": "Weekday, DD.MM.YYYY",
    "mdy": "MM/DD/YYYY",
    "weekday_mdy": "Weekday, MM/DD/YYYY",
    "iso": "YYYY-MM-DD",
    "weekday_iso": "Weekday, YYYY-MM-DD",
    "upcoming": "Upcoming dates",
    "appointment_types": "Next date per type",
    "generic": "Structured records",
    "hidden": "Hide details",
    "schedule": "Collection schedule",
    "days_to": "Days until collection",
    "last_update": "Last update",
    "auto": "Home Assistant language",
    "en": "English",
    "de": "Deutsch",
    "fr": "Français",
    "it": "Italiano",
    "nl": "Nederlands",
    "sl": "Slovenščina",
    "da": "Dansk",
    "fi": "Suomi",
    "sv": "Svenska",
    "nb": "Norsk bokmål",
    "sk": "Slovenčina",
    "hr": "Hrvatski",
    "pl": "Polski",
    "es": "Español",
    "eu": "Euskara",
    "hu": "Magyar",
    "add_custom": "Add custom sensor",
    "save": "Save",
    "reset": "Reset to defaults",
    "duplicate": "Duplicate as custom sensor",
    "delete": "Delete custom sensor",
}


def apply_sensor_translations(translations, language):
    """Update common UI strings without editing generated provider translations."""
    ui = COMMON_LABELS.get(language, COMMON_LABELS["en"])
    translations.setdefault("options", {}).setdefault("abort", {})["sensor_removed"] = (
        ui["sensor_removed"]
    )
    choice_labels = {key: ui.get(key, value) for key, value in CHOICE_LABELS.items()}
    for key, pattern in (
        ("weekday_dmy", "DD.MM.YYYY"),
        ("weekday_mdy", "MM/DD/YYYY"),
        ("weekday_iso", "YYYY-MM-DD"),
    ):
        choice_labels[key] = ui["weekday"] + ", " + pattern
    labels = dict(
        zip(FIELD_KEYS, FIELD_LABELS.get(language, FIELD_LABELS["en"]), strict=True)
    )
    source, sensors, waste, edit, predefined, devices, automatic = MENUS.get(
        language, MENUS["en"]
    )
    options = translations.setdefault("options", {}).setdefault("step", {})
    old_init = deepcopy(options.get("init", {}))
    source_form = options.get("source_settings", old_init)
    source_form["title"] = source
    for group in ("data", "data_description"):
        for key in ("sensor_select", "customize_select", "default_sensors"):
            source_form.get(group, {}).pop(key, None)
    source_form.setdefault("data", {})["random_fetch_time_offset"] = ui["random_offset"]
    options["source_settings"] = source_form
    options["init"] = {
        "title": translations.get("title", "Waste Collection Schedule"),
        "menu_options": {
            "source_settings": source,
            "sensors": sensors,
            "waste_types": waste,
        },
    }
    options["sensors"] = {
        "title": sensors,
        "data": {
            "predefined": predefined,
            "edit_sensor": edit,
            "device_controls": devices,
            "auto_add_types": automatic,
        },
    }
    options["edit_sensor"] = {
        "title": edit,
        "data": {
            **labels,
            "sources": INCLUDED_SOURCES_LABELS.get(
                language, INCLUDED_SOURCES_LABELS["en"]
            ),
        },
    }
    advanced_labels = {
        key: ui[key]
        for key in ("event_index", "value_template", "date_template", "color")
    }
    options["sensor_advanced"] = {"title": labels["advanced"], "data": advanced_labels}
    selectors = translations.setdefault("selector", {})
    # The templates (or existing UI files) own localized overview strings.
    # Older translations without the selector receive the complete English UI.
    if "waste_type_mode" in selectors:
        overview = options.get("waste_types", {})
    else:
        overview = {}
        selectors["waste_type_mode"] = {
            "options": {
                "disabled": "Disabled",
                "standard": "Enabled (defaults)",
                "individual": "Enabled (customized)",
                "keep": "Existing rules (edit separately)",
            }
        }
    options["waste_types"] = {
        "title": waste,
        "description": overview.get(
            "description",
            "Defaults remove the individual rule and its dedicated calendar, if any. "
            "Disabling retains its settings. Use the optional advanced selection to edit "
            "existing or wildcard rules separately from overview changes.",
        ),
        "data": {
            "types": overview.get("data", {}).get(
                "types", "Advanced rule selection (optional)"
            )
        },
    }
    errors = translations["options"].setdefault("error", {})
    errors.setdefault("invalid_waste_type_mode", "Choose a valid waste type mode.")
    errors.setdefault(
        "waste_type_selection_conflict",
        "Change the overview or use the advanced selection, not both at once.",
    )
    config = translations.setdefault("config", {})
    config.setdefault("step", {})["waste_types"] = deepcopy(options["waste_types"])
    config["step"]["waste_types"]["description"] = CUSTOMIZE_UI_HINTS.get(
        language, CUSTOMIZE_UI_HINTS["en"]
    )[1]
    config["step"].pop("customize_select", None)
    for key in ("invalid_waste_type_mode", "waste_type_selection_conflict"):
        config.setdefault("error", {})[key] = errors[key]
    options.pop("sensor", None)
    apply_customize_reset_translations(translations, language)
    for context in ("config", "options"):
        translations.setdefault(context, {}).setdefault("error", {})[
            "invalid_sensor"
        ] = ui["invalid_sensor"]
    setup = translations["config"]["step"].get("flow_type", {})
    for group in ("data", "data_description"):
        setup.get(group, {}).pop("show_sensor_config", None)
    translations["config"]["step"].pop("sensor", None)
    translations.setdefault("issues", {})["legacy_sensors"] = {
        "title": ui["repair_title"],
        "fix_flow": {
            "step": {
                "confirm": {
                    "title": ui["confirm_title"],
                    "description": (
                        ui["repair_description"] + "\n\n" + ui["confirm_description"]
                    ),
                }
            }
        },
    }
    for key in (
        "state_format",
        "date_format",
        "language",
        "details_format",
        "kind",
        "action",
    ):
        selectors[key] = {"options": choice_labels}
    entities = translations.setdefault("entity", {})
    control_labels = {**labels, **advanced_labels}
    control_labels["count"] += " (0 = ∞)"
    control_labels["leadtime"] += " (-1 = ∞)"
    platforms = {
        "select": ("state_format", "language", "date_format", "details_format"),
        "number": ("count", "leadtime", "event_index"),
        "switch": ("enabled", "unique_types", "advanced"),
        "text": ("name", "value_template", "date_template", "color"),
    }
    for platform, keys in platforms.items():
        for key in keys:
            definition = {"name": control_labels[key]}
            if platform == "select":
                definition["state"] = choice_labels
            entities.setdefault(platform, {})[key] = definition
    entities.setdefault("button", {})["create_sensor"] = {"name": ui["create_sensor"]}
    entities["button"]["delete"] = {"name": ui["delete"]}
    errors = translations.setdefault("exceptions", {})
    for key in ("type_unavailable", "custom_template_required"):
        errors[key] = {"message": ui[key]}
    # A custom state template replaces the rendered state, so "State text" and
    # "Language" have no effect on that sensor while one is set. The form never
    # said so (#8815, where the maintainer asked for the hint).
    custom_template_hint = CUSTOM_TEMPLATE_HINTS.get(
        language, CUSTOM_TEMPLATE_HINTS["en"]
    )
    options["edit_sensor"]["data_description"] = {"language": custom_template_hint}
    options["sensor_advanced"]["data_description"] = {
        "value_template": custom_template_hint
    }
