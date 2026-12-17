"""Source for Sunderland City Council bin collection information."""

from __future__ import annotations

import base64
import json
import logging
import re
from datetime import date as date_cls
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from curl_cffi import requests
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions

_LOGGER = logging.getLogger(__name__)

# Sunderland publishes Christmas / New Year collection changes on a separate
# page; the back-office futureJobs keep the normal pattern.
HOLIDAY_URLS = (
    "https://www.sunderland.gov.uk/christmas-bins",
    "https://www.sunderland.gov.uk/article/14902/Christmas-bin-days",
)
MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ],
        1,
    )
}
WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
_HOLIDAY_DATE = (
    r"(?:(" + "|".join(WEEKDAYS) + r")\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+"
    r"(january|february|march|april|may|june|july|august|september|october|november|december)"
    r"(?:\s+(\d{4}))?"
)
HOLIDAY_MOVE_RE = re.compile(
    _HOLIDAY_DATE + r"[^0-9]{0,80}?\bmoves?\s+to\s+" + _HOLIDAY_DATE, re.I
)

# ============================================================================
# WASTE COLLECTION SCHEDULE SOURCE METADATA
# ============================================================================

TITLE = "Sunderland City Council"

DESCRIPTION = "Source for Sunderland City Council bin collection schedules."

URL = "https://www.sunderland.gov.uk/bindays?ccp=true"

COUNTRY = "uk"

TEST_CASES = {
    "Test_001": {"postcode": "SR4 7PU", "address": "191 Cleveland Road"},
    "Test_002": {"postcode": "SR3 2DW", "address": "43 Hill Street"},
    "Test_003": {"postcode": "SR4 8RJ", "address": "17 Sutherland Drive"},
}

PARAM_TRANSLATIONS = {
    "en": {
        "postcode": "Postcode",
        "address": "Address",
    }
}

PARAM_DESCRIPTIONS = {
    "en": {
        "postcode": "The postcode for the property.",
        "address": "The full address of the property.",
    }
}


# ============================================================================
# SUNDERLAND / GOSS CONFIGURATION
# ============================================================================

BASE_URL = "https://www.sunderland.gov.uk"

BIN_DAYS_URL = f"{BASE_URL}/bindays?ccp=true"

FORM_PREFIX = "BINCOLLECTIONCHECKERNEWV3"

POSTCODE_FIELD = f"{FORM_PREFIX}_ADDRESSSEARCH_SCCPOSTCODE"

ADDRESS_FIELD = f"{FORM_PREFIX}_ADDRESSSEARCH_SCCLISTOFADDRESSES"

POSTCODE_TRIGGER = f"{FORM_PREFIX}_ADDRESSSEARCH_POSTCODETRIGGER"

FORM_ACTION_NEXT = f"{FORM_PREFIX}_FORMACTION_NEXT"

UPRN_FIELD = f"{FORM_PREFIX}_ADDRESSSEARCH_UPRN"

POSTCODE_RESULT_FIELD = f"{FORM_PREFIX}_ADDRESSSEARCH_POSTCODE"

ADDRESS_TEXT_FIELD = f"{FORM_PREFIX}_ADDRESSSEARCH_ADDRESSTEXT"

FORM_DATA_PATTERN = re.compile(r'BINCOLLECTIONCHECKERNEWV3FormData\s*=\s*"([^"]+)"')

MAX_REDIRECTS = 10

# Labels used by the rendered results page.
ICON_MAP = {
    "Household Green Bin": Icons.GENERAL_WASTE,
    "Blue Recycling Bin": Icons.RECYCLING,
    "Garden Waste": Icons.GARDEN,
}

# The serialized form data exposes free-text ``binName`` values which do not
# always match the rendered labels above, so fall back to keyword matching to
# keep the canonical icons. Order matters: "Garden Waste" must match GARDEN
# before the generic "waste" keyword.
ICON_KEYWORDS: tuple[tuple[str, Icons], ...] = (
    ("garden", Icons.GARDEN),
    ("recycl", Icons.RECYCLING),
    ("blue", Icons.RECYCLING),
    ("bulky", Icons.BULKY),
    ("household", Icons.GENERAL_WASTE),
    ("green", Icons.GENERAL_WASTE),
    ("residual", Icons.GENERAL_WASTE),
    ("refuse", Icons.GENERAL_WASTE),
    ("waste", Icons.GENERAL_WASTE),
)


class Source:
    """Sunderland City Council source."""

    def __init__(self, postcode: str, address: str):
        self._postcode = self._normalise_postcode(postcode)
        self._address = address

        self._session = requests.Session(impersonate="chrome")

    # =========================================================================
    # HELPERS
    # =========================================================================

    @staticmethod
    def _normalise_postcode(
        postcode: str,
    ) -> str:
        """Normalise a UK postcode."""

        return re.sub(
            r"\s+",
            " ",
            str(postcode).strip().upper(),
        )

    @staticmethod
    def _normalise_address(address: str) -> str:
        """Normalise address text for matching provider results."""

        return " ".join(re.sub(r"[^\w]+", " ", str(address)).split()).casefold()

    @staticmethod
    def _icon_for(bin_name: str) -> Icons | None:
        """Return the canonical icon for a Sunderland bin name."""

        icon = ICON_MAP.get(bin_name)

        if icon is not None:
            return icon

        lowered = bin_name.casefold()

        for keyword, candidate in ICON_KEYWORDS:
            if keyword in lowered:
                return candidate

        return None

    @staticmethod
    def _follow_redirects(
        session,
        location: str,
    ):
        """
        Follow Sunderland/GOSS redirects manually.

        Sunderland uses a mixture of 303 and 302 redirects
        and the intermediate pages must retain the same
        session/cookies.
        """

        response = None

        for _ in range(MAX_REDIRECTS):
            response = session.get(
                location,
                allow_redirects=False,
                timeout=30,
            )

            if response.status_code not in (
                301,
                302,
                303,
                307,
                308,
            ):
                response.raise_for_status()

                return response

            redirect = response.headers.get("Location")

            if not redirect:
                return response

            location = urljoin(
                response.url,
                redirect,
            )

        # Too many hops: hand the last response back so the caller raises an
        # argument-specific error rather than looping forever.
        return response

    @staticmethod
    def _element_value(
        element,
    ) -> str:
        """Return the value of a form element."""

        if element.name == "textarea":
            return element.text or ""

        if element.name == "select":
            selected = element.find(
                "option",
                selected=True,
            )

            if selected:
                return selected.get(
                    "value",
                    "",
                )

            return ""

        return element.get(
            "value",
            "",
        )

    @classmethod
    def _build_form_data(
        cls,
        form,
        include_buttons: bool = False,
    ) -> dict[str, str]:
        """Build POST data from a GOSS form."""

        data = {}

        for element in form.find_all(
            [
                "input",
                "select",
                "textarea",
                "button",
            ]
        ):
            name = element.get("name")

            if not name:
                continue

            element_type = (element.get("type") or "").lower()

            # Buttons are only included when explicitly
            # requested. The postcode form needs its
            # NEXT button.
            if element.name == "button":
                if not include_buttons:
                    continue

                if name != FORM_ACTION_NEXT:
                    continue

            if element_type in (
                "submit",
                "button",
                "image",
            ):
                if not include_buttons:
                    continue

            if element_type in (
                "checkbox",
                "radio",
            ):
                if not element.has_attr("checked"):
                    continue

            data[name] = cls._element_value(element)

        return data

    # =========================================================================
    # STEP 1 - INITIAL PAGE
    # =========================================================================

    def _get_initial_page(self):
        """Open the Sunderland bin checker."""

        response = self._session.get(
            BIN_DAYS_URL,
            timeout=30,
        )

        response.raise_for_status()

        return response

    def _find_postcode_form(
        self,
        html: str,
    ):
        """Find the postcode search form."""

        soup = BeautifulSoup(
            html,
            "html.parser",
        )

        postcode = soup.find(
            "input",
            {
                "name": POSTCODE_FIELD,
            },
        )

        if postcode is None:
            raise SourceArgumentNotFoundWithSuggestions("postcode", self._postcode, [])

        form = postcode.find_parent("form")

        if form is None:
            raise SourceArgumentNotFoundWithSuggestions("postcode", self._postcode, [])

        return form

    # =========================================================================
    # STEP 2 - POSTCODE LOOKUP
    # =========================================================================

    def _lookup_postcode(
        self,
    ):
        """Submit the postcode and retrieve addresses."""

        initial = self._get_initial_page()

        form = self._find_postcode_form(initial.text)

        action = form.get("action")

        if not action:
            raise SourceArgumentNotFoundWithSuggestions("postcode", self._postcode, [])

        process_url = urljoin(
            initial.url,
            action,
        )

        data = self._build_form_data(
            form,
            include_buttons=True,
        )

        # Exact postcode entered by the user.
        data[POSTCODE_FIELD] = self._postcode

        # Exact action used by the working
        # standalone Sunderland flow.
        data[FORM_ACTION_NEXT] = POSTCODE_TRIGGER

        response = self._session.post(
            process_url,
            data=data,
            allow_redirects=False,
            timeout=30,
        )

        response.raise_for_status()

        if response.status_code not in (
            301,
            302,
            303,
            307,
            308,
        ):
            raise SourceArgumentNotFoundWithSuggestions(
                "postcode",
                self._postcode,
                [],
            )

        location = response.headers.get("Location")

        if not location:
            raise SourceArgumentNotFoundWithSuggestions("postcode", self._postcode, [])

        location = urljoin(
            response.url,
            location,
        )

        return self._follow_redirects(
            self._session,
            location,
        )

    # =========================================================================
    # STEP 3 - ADDRESS LIST
    # =========================================================================

    @staticmethod
    def _get_addresses(
        html: str,
    ):
        """Extract addresses returned by Sunderland."""

        soup = BeautifulSoup(
            html,
            "html.parser",
        )

        select = soup.find(
            "select",
            {
                "name": ADDRESS_FIELD,
            },
        )

        if select is None:
            return []

        addresses = []

        for option in select.find_all("option"):
            value = option.get(
                "value",
                "",
            ).strip()

            text = option.get_text(
                " ",
                strip=True,
            )

            if value:
                addresses.append(
                    (
                        value,
                        text,
                    )
                )

        return addresses

    # =========================================================================
    # STEP 4 - SUBMIT SELECTED ADDRESS
    # =========================================================================

    def _submit_address(
        self,
        html: str,
        uprn: str,
        address: str,
    ):
        """Submit the selected UPRN."""

        soup = BeautifulSoup(
            html,
            "html.parser",
        )

        select = soup.find(
            "select",
            {
                "name": ADDRESS_FIELD,
            },
        )

        if select is None:
            raise SourceArgumentNotFoundWithSuggestions("address", self._address, [])

        form = select.find_parent("form")

        if form is None:
            raise SourceArgumentNotFoundWithSuggestions("address", self._address, [])

        action = form.get("action")

        if not action:
            raise SourceArgumentNotFoundWithSuggestions("address", self._address, [])

        process_url = urljoin(
            BASE_URL,
            action,
        )

        data = self._build_form_data(
            form,
            include_buttons=False,
        )

        # These exactly reproduce the Javascript
        # event handler from Sunderland:
        #
        # helper.setFieldValue(
        #     "POSTCODE",
        #     helper.getFieldValue("SCCPOSTCODE")
        # )
        #
        # helper.setFieldValue("UPRN", value)
        #
        # helper.setFieldValue(
        #     "ADDRESSTEXT",
        #     selected address
        # )
        #
        # helper.triggerActionButton("NEXT")

        data[ADDRESS_FIELD] = uprn

        data[POSTCODE_RESULT_FIELD] = self._postcode

        data[UPRN_FIELD] = uprn

        data[ADDRESS_TEXT_FIELD] = address

        data[FORM_ACTION_NEXT] = POSTCODE_TRIGGER

        response = self._session.post(
            process_url,
            data=data,
            allow_redirects=False,
            timeout=30,
        )

        response.raise_for_status()

        if response.status_code not in (
            301,
            302,
            303,
            307,
            308,
        ):
            raise SourceArgumentNotFoundWithSuggestions(
                "address",
                self._address,
                [],
            )

        location = response.headers.get("Location")

        if not location:
            raise SourceArgumentNotFoundWithSuggestions("address", self._address, [])

        location = urljoin(
            response.url,
            location,
        )

        return self._follow_redirects(
            self._session,
            location,
        )

    # =========================================================================
    # STEP 5 - SERIALIZED FORM DATA
    # =========================================================================

    def _extract_form_data(
        self,
        html: str,
    ):
        """Extract BINCOLLECTIONCHECKERNEWV3FormData."""

        match = FORM_DATA_PATTERN.search(html)

        if not match:
            raise SourceArgumentNotFoundWithSuggestions("address", self._address, [])

        encoded = match.group(1)

        try:
            decoded = base64.b64decode(encoded).decode("utf-8")
        except (ValueError, UnicodeDecodeError) as error:
            raise SourceArgumentNotFoundWithSuggestions(
                "address", self._address, []
            ) from error

        try:
            return json.loads(decoded)
        except json.JSONDecodeError as error:
            raise SourceArgumentNotFoundWithSuggestions(
                "address", self._address, []
            ) from error

    def _extract_result(
        self,
        form_data,
    ):
        """Extract result from DATARETURNED."""

        address_search = form_data.get(
            "ADDRESSSEARCH_1",
            {},
        )

        raw = address_search.get("DATARETURNED")

        if not raw:
            raise SourceArgumentNotFoundWithSuggestions("address", self._address, [])

        if isinstance(raw, dict):
            return raw.get(
                "result",
                raw,
            )

        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError as error:
            raise SourceArgumentNotFoundWithSuggestions(
                "address", self._address, []
            ) from error

        return decoded.get(
            "result",
            decoded,
        )

    # =========================================================================
    # STEP 6 - COLLECTION PARSING
    # =========================================================================

    @staticmethod
    def _parse_date(
        value,
    ):
        """Parse Sunderland's ISO date."""

        if not value:
            return None

        try:
            parsed = datetime.fromisoformat(
                str(value).replace(
                    "Z",
                    "+00:00",
                )
            )

            # WCS requires datetime.date objects,
            # not datetime.datetime objects.
            return parsed.date()

        except ValueError:
            return None

    @classmethod
    def _create_collections(
        cls,
        result,
    ):
        """Convert Sunderland schedules into Collections."""

        collections = []

        schedules = result.get(
            "schedules",
            [],
        )

        for schedule in schedules:
            status = str(
                schedule.get(
                    "status",
                    "",
                )
            ).upper()

            # Sunderland can return PLANNED services
            # such as garden waste and bulky collections.
            #
            # Only IN SERVICE schedules represent actual
            # active household collection schedules.
            if status != "IN SERVICE":
                continue

            bin_name = (
                schedule.get("binName") or schedule.get("jobName") or "Bin Collection"
            )

            future_jobs = schedule.get(
                "futureJobs",
                [],
            )

            for date_value in future_jobs:
                date = cls._parse_date(date_value)

                if date is None:
                    continue

                collections.append(
                    Collection(
                        date,
                        bin_name,
                        icon=cls._icon_for(bin_name),
                    )
                )

        return collections

    # =========================================================================
    # STEP 7 - HOLIDAY MOVES
    # The council back-office futureJobs keep the normal pattern over
    # Christmas. Revised days are only published on the Christmas bin days
    # page as "Friday 25 December 2026 | Collections move to Monday 28
    # December 2026". Read that page and move matching dates. Any failure
    # here is logged and ignored, so normal dates still come through.
    # =========================================================================

    @staticmethod
    def _parse_holiday_moves(text, today=None):
        """Return {from_date: to_date} parsed from the Christmas page text."""

        today = today or datetime.now().date()
        text = re.sub(r"\s+", " ", text)
        moves = {}

        def resolve(weekday, day, month, year, around):
            """Return the date, taking a missing year as the one nearest around.

            The weekday has to match when the year is missing, so a page left
            over from last year does not move this year's collections.
            """
            years = [int(year)] if year else range(around.year - 1, around.year + 2)
            options = []
            for y in years:
                try:
                    option = date_cls(y, MONTHS[month.lower()], int(day))
                except ValueError:
                    continue
                if year or not weekday or WEEKDAYS[option.weekday()] == weekday.lower():
                    options.append(option)
            return min(options, key=lambda d: abs((d - around).days), default=None)

        for m in HOLIDAY_MOVE_RE.finditer(text):
            groups = m.groups()
            src = resolve(*groups[:4], today)
            dst = resolve(*groups[4:], src) if src else None
            if src is None or dst is None:
                continue
            if abs((dst - src).days) <= 14 and src != dst:
                moves[src] = dst

        return moves

    def _holiday_moves(self):
        """Fetch the council Christmas page and parse any date moves."""

        for url in HOLIDAY_URLS:
            try:
                response = self._session.get(url, timeout=30)
                if response.status_code != 200:
                    _LOGGER.warning(
                        "Sunderland holiday moves fetch failed (%s): HTTP %s",
                        url,
                        response.status_code,
                    )
                    continue
                text = BeautifulSoup(response.text, "html.parser").get_text(" ")
                moves = self._parse_holiday_moves(text)
                if moves:
                    return moves
            except Exception as error:
                _LOGGER.warning(
                    "Sunderland holiday moves fetch failed (%s): %s", url, error
                )
        return {}

    def _apply_holiday_moves(self, collections):
        """Move collections that fall on a council-published holiday date."""

        # The page only covers Christmas / New Year: skip the request otherwise.
        if not any(collection.date.month in (12, 1) for collection in collections):
            return collections

        try:
            moves = self._holiday_moves()
        except Exception as error:
            _LOGGER.warning("Sunderland holiday moves failed: %s", error)
            return collections

        if not moves:
            return collections

        moved = []
        for collection in collections:
            new_date = moves.get(collection.date)
            if new_date:
                _LOGGER.info(
                    "Sunderland holiday move: %s %s -> %s",
                    collection.type,
                    collection.date,
                    new_date,
                )
                moved.append(
                    Collection(new_date, collection.type, icon=collection.icon)
                )
            else:
                moved.append(collection)
        return moved

    # =========================================================================
    # MAIN WCS ENTRY POINT
    # =========================================================================

    def fetch(self):
        """Fetch all available Sunderland collections."""

        if not self._postcode:
            raise SourceArgumentNotFoundWithSuggestions("postcode", self._postcode, [])

        # -------------------------------------------------------------
        # Postcode lookup
        # -------------------------------------------------------------

        address_page = self._lookup_postcode()

        addresses = self._get_addresses(address_page.text)

        if not addresses:
            raise SourceArgumentNotFoundWithSuggestions(
                "postcode",
                self._postcode,
                [],
            )

        # -------------------------------------------------------------
        # Address selection
        # -------------------------------------------------------------

        requested_address = self._normalise_address(self._address or "")
        normalised_addresses = [
            (uprn, address_text, self._normalise_address(address_text))
            for uprn, address_text in addresses
        ]

        matches = [
            (uprn, address_text)
            for uprn, address_text, key in normalised_addresses
            if key == requested_address
        ]
        if not matches and requested_address:
            matches = [
                (uprn, address_text)
                for uprn, address_text, key in normalised_addresses
                if requested_address in key
            ]

        if len(matches) != 1:
            raise SourceArgumentNotFoundWithSuggestions(
                "address",
                self._address,
                [address_text for _, address_text in addresses],
            )

        uprn, address = matches[0]
        # -------------------------------------------------------------
        # Address submission
        # -------------------------------------------------------------

        final_page = self._submit_address(
            address_page.text,
            uprn,
            address,
        )

        # -------------------------------------------------------------
        # Extract serialized GOSS data
        # -------------------------------------------------------------

        form_data = self._extract_form_data(final_page.text)

        # -------------------------------------------------------------
        # Extract API result
        # -------------------------------------------------------------

        result = self._extract_result(form_data)

        # -------------------------------------------------------------
        # Convert schedules into WCS collections
        # -------------------------------------------------------------

        collections = self._create_collections(result)
        collections = self._apply_holiday_moves(collections)

        # -------------------------------------------------------------
        # Remove duplicates
        # -------------------------------------------------------------

        unique = {}

        for collection in collections:
            key = (
                collection.date,
                collection.type,
            )

            unique[key] = collection

        collections = list(unique.values())

        # -------------------------------------------------------------
        # Sort chronologically
        # -------------------------------------------------------------

        collections.sort(key=lambda collection: collection.date)

        return collections
