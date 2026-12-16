import re

import requests
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import SourceArgumentNotFound
from waste_collection_schedule.service.ICS import ICS

TITLE = "Abfallwirtschaft Nürnberger Land"
DESCRIPTION = "Source for Nürnberger Land"
URL = "https://nuernberger-land.de"
TEST_CASES = {
    "Schwarzenbruck, Mühlbergstraße": {"id": 16952001},
    "Burgthann, Brunhildstr": {"id": 14398001},
    "Kirchensittenbach, Erlenweg": {"id": 15192001},
    "Id with tour group, as in the calendar link": {"id": "88-14592001"},
}

API_URL = "https://abfuhrkalender.nuernberger-land.de/waste_calendar"
FILTER = "rm:bio:p:dsd:poison"

ICON_MAP = {
    "Restmüll": Icons.GENERAL_WASTE,
    "Biotonne": Icons.BIO_KITCHEN,
    "Gelber Sack": Icons.PLASTIC_PACKAGING,
    "Papier": Icons.PAPER,
    "Giftmobil": Icons.HAZARDOUS,
}


class Source:
    def __init__(self, id):
        self._id = id
        self._ics = ICS(split_at="/")

    def fetch(self):
        # the ical id is "<tour group>-<section>"; the group is part of the calendar
        # data, which is looked up by section. The configured id may have either format.
        section = str(self._id).strip().split("-")[-1]
        r = requests.get(f"{API_URL}/get_calendar_data", params={"id": section})
        r.raise_for_status()
        match = re.search(r'id="tg_group_id"[^>]*value="(\d+)"', r.text)
        if not match:
            raise SourceArgumentNotFound("id", self._id)

        # fetch the ical
        r = requests.get(
            f"{API_URL}/ical?id={match.group(1)}-{section}&filter={FILTER}"
        )
        r.raise_for_status()

        # replace non-ascii character in UID, otherwise ICS converter will fail
        ics = ""
        for line in r.text.splitlines():
            if line.startswith("UID"):
                line = line.replace("ä", "ae")
                line = line.replace("ö", "oe")
                line = line.replace("ü", "ue")
            ics += line.strip()
            ics += "\n"

        dates = self._ics.convert(ics)

        entries = []

        for d in dates:
            entries.append(Collection(date=d[0], t=d[1], icon=ICON_MAP.get(d[1])))

        return entries
