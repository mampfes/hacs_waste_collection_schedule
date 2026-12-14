import json
import logging
from datetime import datetime, timedelta

import requests
from waste_collection_schedule import Collection  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions

_LOGGER = logging.getLogger(__name__)

TITLE = "Potsdam"
DESCRIPTION = "Source for Potsdam."
URL = "https://www.potsdam.de"
TEST_CASES = {
    "Golm Akazienweg mixed ": {
        "ortsteil": "Golm",
        "strasse": "Akazienweg",
        "rest_rhythm": 4,
        "papier_rhythm": 2,
        "bio_rhythm": 3,
    },
    "Teltower Vorstadt Kurze Str.": {
        "ortsteil": "Teltower Vorstadt",
        "strasse": "Kurze Str.",
        "rest_rhythm": 1,
        "papier_rhythm": 3,
        "bio_rhythm": 5,
    },
    "Uetz-Paaren Kanalweg": {
        "ortsteil": "Uetz-Paaren",
        "strasse": "Kanalweg",
        "rest_rhythm": 4,
        "papier_rhythm": 4,
        "bio_rhythm": 2,
    },
}


ICON_MAP = {
    1: "mdi:trash-can",
    2: "mdi:leaf",
    3: "mdi:recycle",
    4: "mdi:package-variant",
    5: "mdi:shower-head",
    6: "mdi:pine-tree",
    7: "mdi:leaf",
}

TYPE_MAP = {
    1: "Restabfall",
    2: "Bioabfall",
    3: "Leichtverpackungen",
    4: "Altpapier",
    5: "Biotonnenreinigung",
    6: "Weihnachtsbaumabholung",
    7: "Grünabfallsammlung",
}

RHYTHM_MAP = {
    1: "2x pro Woche",
    2: "wöchentlich",
    3: "14-tägig",
    4: "4-wöchentlich",
    5: "Kombileerung",
}


API_URL = "https://www.geben-und-nehmen-markt.de/abfallkalender/potsdam/{year}/page-data/index/page-data.json"

PARAM_TRANSLATIONS = {
    "de": {
        "ortsteil": "Ortsteil",
        "strasse": "Straße",
        "rest_rhythm": "Restabfall Rhythmus",
        "papier_rhythm": "Papier Rhythmus",
        "bio_rhythm": "Bio Rhythmus",
        "gelb_rhythm": "Gelb Rhythmus",
    },
    "en": {
        "ortsteil": "District",
        "strasse": "Street",
        "rest_rhythm": "General waste rhythm",
        "papier_rhythm": "Paper rhythm",
        "bio_rhythm": "Organics rhythm",
        "gelb_rhythm": "Recycling rhythm",
    },
}


def _parse_exceptions(raw: str | None) -> dict[datetime, datetime]:
    try:
        entries = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {}

    if not isinstance(entries, dict):
        return {}

    exceptions: dict[datetime, datetime] = {}
    for original, moved_to in entries.items():
        try:
            original_date = datetime.strptime(original, "%d.%m.%Y")
            moved_date = datetime.strptime(moved_to, "%d.%m.%Y")
        except (ValueError, TypeError):
            _LOGGER.warning(
                "Ignoring invalid Potsdam collection rescheduling entry %r -> %r",
                original,
                moved_to,
            )
            continue
        exceptions[original_date] = moved_date
    return exceptions


class Source:
    def __init__(
        self,
        ortsteil: str,
        strasse: str,
        rest_rhythm: int = 0,
        papier_rhythm: int = 0,
        bio_rhythm: int = 0,
        gelb_rhythm: int = 3,
    ):
        self._ortsteil: str = ortsteil
        self._strasse: str = strasse
        self._rhythms = {
            1: int(rest_rhythm),
            2: int(bio_rhythm),
            3: int(gelb_rhythm),
            4: int(papier_rhythm),
        }

    def __get_entries_for_street(
        self, year: int, today: datetime
    ) -> list[dict[str, str | int]] | None:
        try:
            # get json file
            r = requests.get(API_URL.format(year=year))
            r.raise_for_status()
        except Exception:
            if year == today.year:
                raise Exception("Could not get data from URL") from None
            return None

        try:
            data = r.json()["result"]["data"]["dbapi"]
        except Exception as e:
            raise Exception("Could not decode server response") from e

        ortsteile = data["allRegionen"][0]["regionen"][0]["ortsteile"]
        for ortsteil in ortsteile:
            if ortsteil["name"].lower().strip() != self._ortsteil.lower().strip():
                continue
            for strasse in ortsteil["strassen"]:
                if strasse["name"].lower().strip() != self._strasse.lower().strip():
                    continue
                return strasse["eintraege"]
            # districts and streets are reorganised between years, so only
            # report unknown values for the current year
            if year == today.year:
                raise SourceArgumentNotFoundWithSuggestions(
                    "strasse",
                    self._strasse,
                    sorted(s["name"] for s in ortsteil["strassen"]),
                )
            return None

        if year == today.year:
            raise SourceArgumentNotFoundWithSuggestions(
                "ortsteil", self._ortsteil, sorted(o["name"] for o in ortsteile)
            )
        return None

    # generate dates, typematch and date_is_collection* are nearly 1:1 implementation of teir original crappy js code
    def __generate_dates(self, start, end):
        while start <= end:
            yield start
            start += timedelta(days=1)

    def __typematch(self, partm, partd, bin_type, turnus, schwarz, gruen, blau):
        startkombi = "0401"
        endekombi = "1031"

        return (
            ((bin_type == 1) and (schwarz == turnus))
            or (
                (bin_type == 2)
                and (
                    (gruen == turnus)
                    or (
                        (gruen == 5)
                        and (
                            (
                                (turnus == 2)
                                and (partm + partd >= startkombi)
                                and (partm + partd <= endekombi)
                            )
                            or (
                                (turnus == 3)
                                and (
                                    (partm + partd < startkombi)
                                    or (partm + partd > endekombi)
                                )
                            )
                        )
                    )
                )
            )
            or ((bin_type == 4) and (blau == turnus))
            or (bin_type == 3)
        )

    def __date_is_collection(self, node, day: datetime, exceptions) -> bool:
        return (
            self.__date_is_collection_1_to_4(node, day, exceptions)
            or self.__date_is_collection5_6(node, day)
            or self.__date_is_collection7(node, day)
        )

    def __date_is_collection5_6(self, node, day: datetime) -> bool:
        if node["typ"] not in (5, 6):
            return False
        termin1 = datetime.fromisoformat(node["termin1"].replace("Z", "+00:00")).date()
        termin2 = datetime.fromisoformat(node["termin2"].replace("Z", "+00:00")).date()
        day_date = day.date()
        return (termin1 == day_date) or (termin2 == day_date)

    def __date_is_collection7(self, node, day: datetime) -> bool:
        if node["typ"] != 7:
            return False
        termin1 = datetime.fromisoformat(node["termin1"].replace("Z", "+00:00")).date()
        return termin1 == day.date()

    def __date_is_collection_1_to_4(
        self, node, day: datetime, exceptions, check_exception=True
    ) -> bool:
        weekno = day.isocalendar()[1]
        weekeven = weekno % 2 == 0
        dow = day.weekday() + 1

        if check_exception:
            ausnahme_from = False
            for e_from, e_to in exceptions.items():
                if day == e_to:
                    return self.__date_is_collection_1_to_4(
                        node, e_from, exceptions, check_exception=False
                    )
                if day == e_from:
                    ausnahme_from = True
            if ausnahme_from:
                return False

        return (
            (
                (
                    (node["rhythmus"] == 1)
                    and self.__typematch(
                        day.strftime("%m"),
                        day.strftime("%d"),
                        node["typ"],
                        2,
                        self._rhythms[1],
                        self._rhythms[2],
                        self._rhythms[4],
                    )
                )
                and (
                    ((node["tag1"] == dow) and (node["tag2"] == 0))
                    or (
                        ((node["tag1"] == dow) and not weekeven)
                        or ((node["tag2"] == dow) and weekeven)
                    )
                )
            )
            or (
                (
                    (node["rhythmus"] == 2)
                    and self.__typematch(
                        day.strftime("%m"),
                        day.strftime("%d"),
                        node["typ"],
                        3,
                        self._rhythms[1],
                        self._rhythms[2],
                        self._rhythms[4],
                    )
                )
                and (
                    ((node["woche"] == 2) and not weekeven)
                    or ((node["woche"] == 3) and weekeven)
                )
                and (node["tag1"] == dow)
            )
            or (
                (
                    (node["rhythmus"] == 3)
                    and self.__typematch(
                        day.strftime("%m"),
                        day.strftime("%d"),
                        node["typ"],
                        4,
                        self._rhythms[1],
                        self._rhythms[2],
                        self._rhythms[4],
                    )
                )
                and ((weekno - node["beginn"]) % 4 == 0)
                and (node["tag1"] == dow)
            )
            or (
                (
                    (
                        (node["rhythmus"] == 4)
                        and self.__typematch(
                            day.strftime("%m"),
                            day.strftime("%d"),
                            node["typ"],
                            1,
                            self._rhythms[1],
                            self._rhythms[2],
                            self._rhythms[4],
                        )
                    )
                    and (
                        (node["tag1"] == dow)
                        or ((node["tag2"] > 0) and (node["tag2"] == dow))
                    )
                )
                and (weekno >= node["beginn"])
            )
        )

    def fetch(self):
        today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        collections: list[Collection] = []

        years = [today.year]
        if today.month == 12:
            years.append(today.year + 1)

        for year in years:
            entries = self.__get_entries_for_street(year, today)
            if today.year != year:
                today = datetime(year, 1, 1)

            if entries is None:
                continue

            for entry in entries:
                exceptions = _parse_exceptions(entry["ausnahmen"])
                icon = ICON_MAP.get(entry["typ"])
                type = TYPE_MAP.get(entry["typ"])
                rhythm_type = self._rhythms.get(entry["typ"])
                if rhythm_type in RHYTHM_MAP:
                    type += " (" + RHYTHM_MAP.get(rhythm_type) + ")"

                for day in self.__generate_dates(today, datetime(year, 12, 31)):
                    if not self.__date_is_collection(entry, day, exceptions):
                        continue

                    collections.append(Collection(date=day.date(), t=type, icon=icon))

        collections.sort(key=lambda x: x.date)
        return collections
