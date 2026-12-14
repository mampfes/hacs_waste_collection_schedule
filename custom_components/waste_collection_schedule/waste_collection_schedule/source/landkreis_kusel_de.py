from datetime import datetime, timedelta
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, NavigableString
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.service.ICS import ICS

TITLE = "Landkreis Kusel"
DESCRIPTION = "Source for Landkreis Kusel."
URL = "https://www.landkreis-kusel.de/"
TEST_CASES = {
    "Adenbach": {"ortsgemeinde": "Adenbach"},
    "St. Julian - Eschenau": {"ortsgemeinde": "St. Julian - Eschenau"},
    "rutsweiler glan (wrong spelling)": {"ortsgemeinde": "rutsweiler glan"},
    "Kusel": {"ortsgemeinde": "Kusel"},
}


ICON_MAP = {
    "restmüll": Icons.GENERAL_WASTE,
    "lvp-abfälle": Icons.PLASTIC_PACKAGING,
    "glas": Icons.GLASS,
    "bioabfall": Icons.BIO_KITCHEN,
    "papier": Icons.PAPER,
    "wertstoffsäcke": Icons.RECYCLING,
    "umweltmobil": Icons.BULKY,
}


API_URL = "https://abfallwirtschaft.landkreis-kusel.de"


def make_comparable(ortsgemeinde: str) -> str:
    return (
        ortsgemeinde.lower()
        .replace("-", "")
        .replace(".", "")
        .replace("/", "")
        .replace(" ", "")
    )


class Source:
    def __init__(self, ortsgemeinde: str):
        self._ortsgemeinde: str = make_comparable(ortsgemeinde)
        self._ics = ICS()

    def fetch(self):
        entries = self.get_data(API_URL)
        try:
            if (
                sorted(entries, key=lambda x: x.date)[0].date.year
                != datetime.now().year
            ):
                entries += self.get_data(
                    API_URL.replace(
                        "abfallwirtschaft", f"abfall{str(datetime.now().year)[2:]}"
                    )
                )
        except Exception:
            pass
        return entries

    def get_data(self, api_url):
        s = requests.Session()
        # get json file
        r = s.get(api_url)
        r.raise_for_status()

        soup = BeautifulSoup(r.text, "html.parser")
        select = soup.find("select", {"class": "form-select"})

        if not select or isinstance(select, NavigableString):
            raise Exception("Invalid response from API")

        pickup_id = None
        for option in select.find_all("option"):
            if make_comparable(option.text) == self._ortsgemeinde:
                pickup_id = option["value"]
                break

        if not pickup_id:
            raise SourceArgumentNotFoundWithSuggestions(
                "ortsgemeinde",
                self._ortsgemeinde,
                [option.text for option in select.find_all("option")],
            )

        # The iCal endpoint expects an opaque location key that can not be derived
        # reliably from the option, so submit the search form and follow the
        # iCal link of the result page.
        form = select.find_parent("form")
        if form is None:
            raise Exception("Invalid response from API: search form not found")

        now = datetime.now()
        data = [
            (i["name"], i.get("value", ""))
            for i in form.select("input[type=hidden][name], input[type=checkbox][name]")
        ]
        data += [
            (select["name"], pickup_id),
            ("waste_calendar[startDate]", now.strftime("%Y-%m-%d")),
            (
                "waste_calendar[endDate]",
                (now + timedelta(days=365)).strftime("%Y-%m-%d"),
            ),
            ("waste_calendar[submit]", ""),
        ]
        r = s.post(urljoin(r.url, form.get("action") or ""), data=data)
        r.raise_for_status()

        link = BeautifulSoup(r.text, "html.parser").select_one('a[href*="/ical?"]')
        if link is None:
            raise Exception("Invalid response from API: iCal link not found")

        r = s.get(urljoin(r.url, link["href"]))
        r.raise_for_status()

        dates = self._ics.convert(r.text)
        entries = []
        for d in dates:
            entries.append(
                Collection(
                    d[0], d[1].split(" ")[0], ICON_MAP.get(d[1].split(" ")[0].lower())
                )
            )

        return entries
