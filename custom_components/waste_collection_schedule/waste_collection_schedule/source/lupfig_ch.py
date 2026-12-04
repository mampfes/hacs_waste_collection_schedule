from datetime import date, datetime, timedelta
import calendar
from waste_collection_schedule import Collection
from waste_collection_schedule.icons import Icons

TITLE = "Werkhof Birrfeld (Lupfig)"
DESCRIPTION = "Waste collection schedule for Lupfig / Werkhof Birrfeld (Switzerland)."
URL = "https://www.lupfig.ch"

HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": "No arguments required.",
    "de": "Es sind keine Argumente erforderlich.",
}

PARAM_DESCRIPTIONS = {}


def _dates_for_weekday_range(
    start_date: date, end_date: date, weekday: int, step_weeks: int = 1
) -> list[date]:
    result: list[date] = []
    days_ahead = (weekday - start_date.weekday()) % 7
    current = start_date + timedelta(days=days_ahead)
    step = timedelta(weeks=step_weeks)
    while current <= end_date:
        result.append(current)
        current += step
    return result


def _last_weekday_of_month(year: int, month: int, weekday: int) -> date:
    last_day = calendar.monthrange(year, month)[1]
    d = date(year, month, last_day)
    offset = (d.weekday() - weekday) % 7
    return d - timedelta(days=offset)


def _generate_2026_entries() -> list[Collection]:
    entries: list[Collection] = []

    # 1. Hauskehricht & Sperrgut: woechentlich am Mittwoch (2026)
    for d in _dates_for_weekday_range(date(2026, 1, 1), date(2026, 12, 31), 2, 1):
        entries.append(Collection(date=d, t="Hauskehricht", icon=Icons.GENERAL_WASTE))
        entries.append(Collection(date=d, t="Sperrgut", icon=Icons.BULKY))

    # 2. Weihnachtsbaumabfuhr: Freitag, 09.01.2026
    entries.append(
        Collection(
            date=date(2026, 1, 9),
            t="Weihnachtsbaumabfuhr",
            icon=Icons.CHRISTMAS_TREE,
        )
    )

    # 3. Gruengut / Kuechenabfaelle:
    #    - Jan-Maerz & Dez: zweiwoechentlich Freitag (09.01. bis 20.03., 04.12., 18.12.)
    #    - Apr-Nov: woechentlich Freitag (03.04. bis 27.11.)
    winter_dates = [
        date(2026, 1, 9),
        date(2026, 1, 23),
        date(2026, 2, 6),
        date(2026, 2, 20),
        date(2026, 3, 6),
        date(2026, 3, 20),
        date(2026, 12, 4),
        date(2026, 12, 18),
    ]
    summer_dates = _dates_for_weekday_range(date(2026, 4, 3), date(2026, 11, 27), 4, 1)
    for d in winter_dates + summer_dates:
        entries.append(
            Collection(date=d, t="Grüngut / Küchenabfälle", icon=Icons.ORGANIC)
        )

    # 4. Papier & Karton (Lupfig): 21.02.2026, 05.05.2026, 22.08.2026, 10.11.2026
    for d in [
        date(2026, 2, 21),
        date(2026, 5, 5),
        date(2026, 8, 22),
        date(2026, 11, 10),
    ]:
        entries.append(Collection(date=d, t="Papier & Karton", icon=Icons.PAPER))

    # 5. Haeckseldienst (Anmeldung beim Werkhof Birrfeld):
    #    09.03.2026, 27.04.2026, 12.10.2026, 16.11.2026
    for d in [
        date(2026, 3, 9),
        date(2026, 4, 27),
        date(2026, 10, 12),
        date(2026, 11, 16),
    ]:
        entries.append(Collection(date=d, t="Häckseldienst", icon=Icons.ORGANIC))

    # 6. Altmetall, Alteisen & Bauschutt (Kiesplatz hinter Mehrzweckhalle Lupfig):
    #    17.02.2026, 16.05.2026, 26.08.2026, 21.11.2026
    for d in [
        date(2026, 2, 17),
        date(2026, 5, 16),
        date(2026, 8, 26),
        date(2026, 11, 21),
    ]:
        entries.append(
            Collection(
                date=d,
                t="Altmetall, Alteisen & Bauschutt",
                icon=Icons.METAL,
            )
        )

    return entries


class Source:
    def __init__(self):
        pass

    def fetch(self) -> list[Collection]:
        today = date.today()
        entries = _generate_2026_entries()

        # Falls das Jahr 2027 erreicht wird und noch kein neuer Kalender gepflegt ist,
        # wöchentliche/monatliche Muster fortführen, damit Sensoren nicht leerlaufen.
        if today.year >= 2027:
            for year in range(2027, today.year + 2):
                for d in _dates_for_weekday_range(
                    date(year, 1, 1), date(year, 12, 31), 2, 1
                ):
                    entries.append(
                        Collection(date=d, t="Hauskehricht", icon=Icons.GENERAL_WASTE)
                    )
                    entries.append(
                        Collection(date=d, t="Sperrgut", icon=Icons.BULKY)
                    )
                for d in _dates_for_weekday_range(
                    date(year, 4, 1), date(year, 11, 30), 4, 1
                ):
                    entries.append(
                        Collection(
                            date=d, t="Grüngut / Küchenabfälle", icon=Icons.ORGANIC
                        )
                    )
                for month in range(1, 13):
                    entries.append(
                        Collection(
                            date=_last_weekday_of_month(year, month, 2),
                            t="Papier & Karton",
                            icon=Icons.PAPER,
                        )
                    )

        return entries
