from datetime import datetime

import requests
from bs4 import BeautifulSoup
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import SourceArgumentNotFound

TITLE = "North Yorkshire Council - Harrogate"
DESCRIPTION = "Source for North Yorkshire Council - Harrogate."
URL = "https://northyorks.gov.uk"
TEST_CASES = {
    "Test_001": {"uprn": 100050389710},
    "Test_002": {"uprn": "100050389725"},
    "Test_003": {"uprn": 100050394291},
    "Test_004": {"uprn": "10003019065"},
}
ICON_MAP = {
    "Household waste": Icons.GENERAL_WASTE,
    "Recycling": Icons.RECYCLING,
    "Garden waste": Icons.GARDEN,
}

API_URL = (
    "https://www.northyorks.gov.uk/bin-calendar/Harrogate/results/{uprn}/ajax"
    "?_wrapper_format=drupal_ajax"
)

HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": "You can find your Unique Property Reference Number (UPRN) by visiting the [North Yorkshire Council - Harrogate](https://www.northyorks.gov.uk/bin-calendar/lookup) website and entering your address details. You should now see your collection dates. Your UPRN will be in the URL of the page. For example, if the URL is `https://www.northyorks.gov.uk/bin-calendar/Harrogate/results/100050389710`, then your UPRN is `100050389710`.",
}


class Source:
    def __init__(self, uprn: str | int):
        self._uprn: str = str(uprn)

    def fetch(self):
        r = requests.post(API_URL.format(uprn=self._uprn))
        r.raise_for_status()

        html = None
        for res in r.json():
            if "data" in res and isinstance(res["data"], str):
                html = res["data"]
                break
        if not html or "Unfortunately we were unable to find your property" in html:
            raise SourceArgumentNotFound("uprn", self._uprn)
        soup = BeautifulSoup(html, "html.parser")

        rows = (
            soup.find("div", id="upcoming-collection")
            .find("table")
            .find("tbody")
            .find_all("tr")
        )

        entries = []
        for row in rows:
            tds = row.find_all("td")

            if not tds or len(tds) < 3:
                continue
            date_str = tds[0].text
            date = datetime.strptime(date_str, "%d %B %Y").date()
            bin_types = [br.next_sibling.strip() for br in tds[2].find_all("i")]
            if not bin_types:
                continue

            for bin_type in bin_types:
                icon = ICON_MAP.get(bin_type)
                entries.append(Collection(date=date, t=bin_type, icon=icon))

        return entries
