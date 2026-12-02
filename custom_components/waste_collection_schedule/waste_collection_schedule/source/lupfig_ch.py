import datetime

from waste_collection_schedule import Collection, Icons

TITLE = "Werkhof Birrfeld (Lupfig)"
DESCRIPTION = "Waste collection schedule for 5242 Lupfig and Scherz (Abfallkalender 2026)"
URL = "https://werkhof-birrfeld.ch"
COUNTRY = "ch"
SOURCE_CODEOWNERS = ["@mc-gl89"]

TEST_CASES = {
    "Lupfig": {"district": "Lupfig", "year": 2026},
    "Scherz": {"district": "Scherz", "year": 2026},
}

ICON_MAP = {
    "Hauskehricht": Icons.GENERAL_WASTE,
    "Sperrgut": Icons.BULKY_WASTE,
    "Weihnachtsbaum": Icons.CHRISTMAS_TREE,
    "Papier, Karton": Icons.PAPER,
    "Grüngut, Küchenabfälle": Icons.ORGANIC,
    "Häckseldienst": Icons.LEAF,
    "Altmetall, Alteisen": Icons.SCRAP_METAL,
    "Bauschutt": Icons.RUBBLE,
}

# Fixe Termine 2026 (MM, DD)
PAPER_CARDBOARD_2026 = {
    "Lupfig": [
        (2, 21),
        (5, 5),
        (8, 22),
        (11, 10),
    ],
    "Scherz": [
        (2, 21),
        (5, 9),
        (8, 14),
        (11, 14),
    ],
}

GREEN_WASTE_BIWEEKLY_2026 = [
    (1, 9),
    (1, 23),
    (2, 6),
    (2, 20),
    (3, 6),
    (3, 20),
    (4, 4),
    (12, 4),
    (12, 18),
]

CHIPPING_START_2026 = {
    "Lupfig": [
        (3, 9),
        (4, 27),
        (10, 12),
        (11, 16),
    ],
    "Scherz": [
        (3, 10),
        (4, 28),
        (10, 13),
        (11, 17),
    ],
}

METAL_AND_RUBBLE_2026 = [
    (2, 17),
    (5, 16),
    (8, 26),
    (11, 21),
]


class Source:
    def __init__(self, district: str = "Lupfig", year: int = 2026):
        self._district = district.strip().capitalize()
        if self._district not in ("Lupfig", "Scherz"):
            raise ValueError(f"Unsupported district: {district}. Use 'Lupfig' or 'Scherz'.")
        self._year = int(year)

    def _add_entry(
        self,
        entries: list[Collection],
        dt: datetime.date,
        waste_type: str,
    ) -> None:
        entries.append(
            Collection(
                date=dt,
                t=waste_type,
                icon=ICON_MAP.get(waste_type),
            )
        )

    def fetch(self) -> list[Collection]:
        if self._year != 2026:
            raise ValueError(
                f"Schedule data is currently defined for year 2026, got {self._year}."
            )

        entries: list[Collection] = []
        year = self._year

        # 1. Wöchentlicher Hauskehricht & Sperrgut (Mittwochs) + Weihnachtsbaumabfuhr
        current = datetime.date(year, 1, 1)
        end = datetime.date(year, 12, 31)
        while current <= end:
            if current.weekday() == 2:  # Mittwoch
                self._add_entry(entries, current, "Hauskehricht")
                self._add_entry(entries, current, "Sperrgut")

            # Grüngut wöchentlich April - November (Freitags)
            if 4 <= current.month <= 11 and current.weekday() == 4:  # Freitag
                self._add_entry(entries, current, "Grüngut, Küchenabfälle")

            current += datetime.timedelta(days=1)

        self._add_entry(entries, datetime.date(year, 1, 9), "Weihnachtsbaum")

        # 2. Grüngut zweiwöchentlich (Dezember - März gemäss Kalender)
        for month, day in GREEN_WASTE_BIWEEKLY_2026:
            self._add_entry(
                entries, datetime.date(year, month, day), "Grüngut, Küchenabfälle"
            )

        # 3. Papier und Karton (ortspezifisch)
        for month, day in PAPER_CARDBOARD_2026[self._district]:
            self._add_entry(entries, datetime.date(year, month, day), "Papier, Karton")

        # 4. Häckseldienst (Startwoche/-tag)
        for month, day in CHIPPING_START_2026[self._district]:
            self._add_entry(entries, datetime.date(year, month, day), "Häckseldienst")

        # 5. Altmetall / Alteisen & Bauschutt (Kiesplatz hinter Mehrzweckhalle Lupfig)
        for month, day in METAL_AND_RUBBLE_2026:
            dt = datetime.date(year, month, day)
            self._add_entry(entries, dt, "Altmetall, Alteisen")
            self._add_entry(entries, dt, "Bauschutt")

        entries.sort(key=lambda x: (x.date, x.t))
        return entries
