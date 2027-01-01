import csv
import io
from typing import ClassVar, final

from waste_collection_schedule import date_parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown, text_field
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.transformers import RowTransformer

_DATASET_URL = "https://ckan.pf-sapporo.jp/api/3/action/package_show"
_DATASET_ID = "281fc9c2-7ca5-4aed-a728-0b588e509686"

_WARDS = {
    "chuo": "中央区",
    "kita": "北区",
    "higashi": "東区",
    "shiroishi": "白石区",
    "atsubetsu": "厚別区",
    "toyohira": "豊平区",
    "kiyota": "清田区",
    "minami": "南区",
    "nishi": "西区",
    "teine": "手稲区",
}

# Numbers used in the calendar, from the table that comes with the dataset. 0 and
# an empty cell mean that nothing is collected.
_WASTE = {
    "1": "燃やせるごみ",
    "2": "燃やせないごみ",
    "8": "びん・缶・ペット",
    "9": "容器プラ",
    "10": "雑がみ",
    "11": "枝・葉・草",
}


def _calendars(response, *_, **__) -> list[str]:
    # A calendar runs from October to September and gets a new file every year.
    return [
        resource["url"]
        for resource in response.json()["result"]["resources"]
        if "収集日カレンダー" in resource["name"]
    ]


def _rows(responses, source) -> list[tuple[str, str]]:
    ward = _WARDS[source.params["ward"]]
    number = str(source.params["calendar"]).strip()
    days: dict[str, str] = {}
    numbers: set[str] = set()
    for response in responses:
        for row in csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))):
            numbers.update(c.removeprefix(ward) for c in row if c.startswith(ward))
            if code := row.get(f"{ward}{number}"):
                days[row["日付"]] = code.strip()
    if number not in numbers:
        raise SourceArgumentNotFoundWithSuggestions("calendar", number, sorted(numbers))
    return [(day, _WASTE.get(c, c)) for day, c in days.items() if c not in ("", "0")]


@final
class Source(BaseSource):
    TITLE = "Sapporo City (札幌市)"
    DESCRIPTION = "Source for household waste collection in Sapporo, Japan."
    URL = "https://www.city.sapporo.jp"
    COUNTRY = "jp"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@Timmy5314"]
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Chuo-ku 1": {"ward": "chuo", "calendar": "1"},
    }

    PARAMS = (
        dropdown("ward", list(_WARDS), label="Ward"),
        text_field("calendar", "Calendar number"),
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Pick your ward and enter the number of your calendar. The number is "
            "on the calendar you got from the city (for example 中央区1) and next "
            "to your address on the page of your ward: "
            "https://www.city.sapporo.jp/kurashi/seiso/gomi/calendar/ku/index.html"
        ),
    }

    WASTE_TYPES: ClassVar[list] = [
        wt.GARDEN_WASTE,
        wt.GENERAL_WASTE,
        wt.PAPER,
        wt.PLASTIC,
        wt.RECYCLABLES,
    ]

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(
            _DATASET_URL, params={"id": _DATASET_ID}, pick=_calendars
        ),
        targets=lambda source, calendars: calendars,
        fetch=retrievers.Request(lambda url, *_, **__: url),
    )

    parse = staticmethod(_rows)

    transform = RowTransformer(
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        type_value_map={
            "燃やせるごみ": wt.GENERAL_WASTE,
            "燃やせないごみ": wt.GENERAL_WASTE,
            "びん・缶・ペット": wt.RECYCLABLES,
            "容器プラ": wt.PLASTIC,
            "雑がみ": wt.PAPER,
            "枝・葉・草": wt.GARDEN_WASTE,
        },
        # Burnable and non-burnable share a type, so keep the name of the city.
        carry_raw_label=True,
    )
