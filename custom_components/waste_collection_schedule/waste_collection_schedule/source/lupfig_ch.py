from datetime import datetime
import requests
from waste_collection_schedule import Collection
from waste_collection_schedule.service.ICS import ICS
from waste_collection_schedule.icons import Icons

TITLE = "Werkhof Birrfeld (Lupfig)"
DESCRIPTION = "Waste collection schedule for Lupfig / Werkhof Birrfeld (Switzerland)."
URL = "https://www.lupfig.ch"

# Falls ein ICS-Link genutzt wird, hier eintragen; sonst in fetch() anpassen
ICS_URL = ""

ICON_MAP = {
    "Kehricht": Icons.GENERAL_WASTE,
    "Hauskehricht": Icons.GENERAL_WASTE,
    "Grüngut": Icons.ORGANIC,
    "Gartenabfall": Icons.GARDEN,
    "Papier": Icons.PAPER,
    "Karton": Icons.PAPER,
    "Metall": Icons.METAL,
    "Glas": Icons.GLASS,
    "Sperrgut": Icons.BULKY,
    "Sonderabfall": Icons.HAZARDOUS,
    "Elektro": Icons.ELECTRONICS,
    "Batterien": Icons.BATTERY,
    "Textilien": Icons.TEXTILE,
}

HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": "No arguments required.",
    "de": "Es sind keine Argumente erforderlich.",
}

PARAM_DESCRIPTIONS = {}


class Source:
    def __init__(self):
        self._ics = ICS()

    def fetch(self) -> list[Collection]:
        if not ICS_URL:
            raise NotImplementedError(
                "Bitte ICS_URL hinterlegen oder fetch() an die Datenquelle anpassen."
            )

        response = requests.get(ICS_URL, timeout=30)
        response.raise_for_status()

        dates = self._ics.convert(response.text)
        entries: list[Collection] = []

        for date_entry in dates:
            raw_type = str(date_entry[1]).strip()
            collection_date = date_entry[0]
            if isinstance(collection_date, datetime):
                collection_date = collection_date.date()

            icon = Icons.GENERAL_WASTE
            for key, mapped_icon in ICON_MAP.items():
                if key.lower() in raw_type.lower():
                    icon = mapped_icon
                    break

            entries.append(
                Collection(
                    date=collection_date,
                    t=raw_type,
                    icon=icon,
                )
            )

        return entries
