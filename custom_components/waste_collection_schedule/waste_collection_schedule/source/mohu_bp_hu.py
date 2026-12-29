from typing import ClassVar, final

from bs4 import BeautifulSoup
from waste_collection_schedule import date_parsers, field_terms, parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import SuggestedChoices
from waste_collection_schedule.config_params import boolean, cascading_select
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.retrievers import Lookup
from waste_collection_schedule.service.OctoberCms import handler, partial_html
from waste_collection_schedule.step_hints import StepHints
from waste_collection_schedule.transformers import RowTransformer

_URL = "https://mohubudapest.hu/hulladeknaptar"


def _options(html: str) -> list[str]:
    """The choices of a select, without its "please choose" first option."""
    return [
        option.decode_contents()
        for option in BeautifulSoup(html, "html.parser").find_all("option")[1:]
    ]


def _districts(response, *_, **__) -> list[tuple[str, str]]:
    """The postcodes with their district: ("1114 (Budapest XI.)", "1114")."""
    options = parsers.HtmlParser('select[name="district"] option[value]')(response)
    return [
        (f"{code} ({option.get_text(strip=True).removesuffix(code).strip()})", code)
        for option in options
        if (code := str(option["value"])).isdigit()
    ]


def _street_value(street: str) -> str:
    """The select's value for a street: its last space is written ``---``."""
    return street[::-1].replace(" ", "---", 1)[::-1]


def _streets(response, *_, district, street=None, **__) -> list[str]:
    html = partial_html(response, ".publicPlaces", "ajax/publicPlaces")
    if not html or BeautifulSoup(html, "html.parser").find("div", class_="alert"):
        raise SourceArgumentNotFound("district", district)
    streets = _options(html)
    if not street:
        raise SourceArgumentRequiredWithSuggestions(
            "street", "the collection days differ by address", streets
        )
    return streets


def _house_numbers(response, streets, *_, street, house_number=None, **__) -> list[str]:
    """The house numbers of the chosen street; the street is saved in the session."""
    html = partial_html(response, ".houseNumbers", "ajax/houseNumbers")
    soup = BeautifulSoup(html, "html.parser")
    if (
        response.status_code >= 400
        or not html
        or soup.find("div", class_="alert")
        or soup.find("option", string="Kérem, előbb válasszon közterületet")
    ):
        raise SourceArgumentNotFoundWithSuggestions("street", street, streets)
    numbers = _options(html)
    if house_number in (None, ""):
        if not numbers:
            # Szent Gellért tér: the calendar has its numbers, the list does not.
            # The form then takes the number as text.
            raise ValueError(f"no house numbers are listed for {street}: give yours")
        raise SourceArgumentRequiredWithSuggestions(
            "house_number", "the collection days differ by address", numbers
        )
    return numbers


@final
class Source(BaseSource):
    TITLE = "MOHU Budapest"
    DESCRIPTION = "Source script for www.mohubudapest.hu"
    URL = "https://www.mohubudapest.hu"
    COUNTRY = "hu"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Test_3": {"district": 1202, "street": "Bölön utca", "house_number": 5},
        "Test_2": {"district": 1114, "street": "Szent Gellért tér", "house_number": 3},
    }

    PARAMS = (
        cascading_select(
            ("district", field_terms.DISTRICT),
            ("street", field_terms.STREET),
            ("house_number", field_terms.HOUSE_NUMBER),
        ),
        # Kept so configurations that set it keep loading; certificates are
        # always verified now.
        boolean("verify", default=True, term=field_terms.VERIFY_SSL),
    )

    get_choices = SuggestedChoices(district=Lookup(_URL, pick=_districts))
    STEP_HINTS = StepHints(
        district={
            "en": "Choose the postal code of your address.",
            "hu": "Válaszd ki a címed irányítószámát.",
        },
    )

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your district (its postcode, e.g. 1114), street and house "
            "number as the calendar at https://www.mohubudapest.hu/hulladeknaptar "
            "writes them. `verify` is no longer used."
        ),
        "hu": (
            "Add meg a kerületedet (az irányítószámával, például 1114), az utcát és a "
            "házszámot úgy, ahogy a https://www.mohubudapest.hu/hulladeknaptar "
            "oldalon lévő naptár írja. A `verify` beállítást a forrás már nem "
            "használja."
        ),
    }

    # The handlers keep their state in the session: the district narrows the street
    # list, the street narrows the house numbers, and the search then answers for
    # the chosen house number.
    retrieve = handler(
        _URL,
        "onSearch",
        "ajax/calSearchResults",
        lambda streets, numbers, house_number, **_: {"houseNumber": house_number},
        before=(
            Lookup(
                handler(
                    _URL,
                    "onSelectDistricts",
                    "ajax/publicPlaces",
                    lambda district, **_: {"district": district},
                ),
                pick=_streets,
            ),
            Lookup(
                handler(
                    _URL,
                    "onSavePublicPlace",
                    "ajax/houseNumbers",
                    lambda streets, street, **_: {"publicPlace": _street_value(street)},
                    raise_for_status=False,
                ),
                pick=_house_numbers,
            ),
        ),
    )
    parse = parsers.HtmlLabelledDates(
        "tr",
        label="td div",
        date="td:nth-of-type(2)",
        date_pattern=r"(\d{4}\.\d{2}\.\d{2})",
        all_labels=True,
        from_json_key=".results",
    )
    transform = RowTransformer(
        parse_date=date_parsers.for_format("%Y.%m.%d"),
        type_value_map={
            "Kommunális": wt.GENERAL_WASTE,
            "Szelektív": wt.RECYCLABLES,
            "Zöld": wt.GARDEN_WASTE,
        },
    )
