"""Die NÖ Umweltverbände (``<district>.umweltverbaende.at``).

The Lower Austrian waste associations each run a WordPress site on the
``umweltverbaende.at`` platform, and the sites do not all publish their schedule
the same way. Which way a district uses is only known by asking the site, so
:class:`UmweltverbaendeRetriever` probes it and follows what it finds:

1. **Old site** (light blue header, green buttons): ``/?kat=32&jahr=<year>`` lists the
   municipalities as ``a.weblink`` links, each leading to a page whose rows
   (``div.tunterlegt``) read ``<weekday>  <dd.mm.yyyy>  <type>``. A municipality with
   several calendars (streets, "Rayons") lists them all, so ``calendar`` filters them.
2. **New site** (dark blue header): one of a few known paths (``abholtermine/`` ...)
   that holds either

   * direct ``.ics`` links, flat or grouped per municipality in an accordion
     (``div.el-item`` with an ``a.el-title``): the chosen calendar is downloaded; or
   * a form whose ``select#gemeinde`` and a WordPress ``admin-ajax.php`` endpoint
     (protected by a nonce embedded in the page) resolve municipality, town, postal
     code, street, house number and addition one level at a time and answer with
     the ``zones`` (waste type and dates) of the household, optionally asking for
     the ``fraktionen`` (waste fractions) first.
3. **New Site API**: The site added a json API that can be queried and is documented here:
    https://github.com/mampfes/hacs_waste_collection_schedule/discussions/4767#discussioncomment-20872381
    Unfortunately, the API does not work for all districts supported by the New Site version.
    For example Baden publishes a list of ICS files for each collection region, the New Site
    parser can handle this and retrieves the ICS files, but Baden does not support the API (yet?).
    Therefore, this source will first try to use the API, and if it fails, it will fall back to the New Site parser.


A district that answers the new-site probe but yields nothing is read as an old site.
The result is always a list of ``(date, label)`` rows that the shared ICS transformer
turns into collections, so a source is the district it serves and its type map.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, datetime
from typing import (
    TYPE_CHECKING,
    Any,
    Literal,
    NamedTuple,
    TypedDict,
    TypeGuard,
)
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.retrievers import RetrieverFunc

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

#: district id (the subdomain) -> title. Districts that left the platform or only
#: publish PDFs are not listed; see ``UNSUPPORTED``.
DISTRICTS: dict[str, str] = {
    "baden": "GVA Baden",
    "gmuend": "GV Gmünd",
    "gaenserndorf": "GVU Bezirk Gänserndorf",
    "hollabrunn": "Abfallverband Hollabrunn",
    "horn": "Gemeindeverband Horn",
    "korneuburg": "Abfallverband Korneuburg",
    "krems": "GV Krems",
    "lilienfeld": "GVA Lilienfeld",
    "laa": "GAUL Laa an der Thaya",
    "moedling": "GVA Mödling",
    "melk": "GVU Melk",
    "mistelbach": "GAUM Mistelbach",
    "stpoeltenland": "GVU St. Pölten",
    "waidhofen": "GVA Waidhofen/Thaya",
    "zwettl": "GV Zwettl",
    "scheibbs": "GVU Scheibbs",
    "tulln": "GVA Tulln",  # API only
}

#: Districts a configuration may still name, with why they are not served here.
UNSUPPORTED: dict[str, str] = {
    "kremsstadt": (
        "kremsstadt is not supported by this source, follow the documentation of "
        "the City of Krems ICS source"
    ),
    "bruck": "bruck only publishes PDF files and is not supported",
    "neunkirchen": "neunkirchen lists no schedules and is not supported",
    "schwechat": "schwechat moved to the Infeo platform: use the infeo_at source",
    "klosterneuburg": "klosterneuburg publishes its schedule on its own site",
    "amstetten": "amstetten only publishes PDF files and is not supported",
    "wrneustadt": "wrneustadt does not publish its schedule but refers to the individual municipalities and is therefore not supported",
}

_COLLECTION_PATHS = (
    "muellabfuhrkalender/",  # Mödling
    "abholtermine-preview/",  # Hollabrunn
    "fuer-die-bevoelkerung/abholtermine/",
    "abfall-entsorgung/abfuhrtermine/",
    "fuer-die-bevoelkerung/abfuhrterminkalender/",
    "entsorgung-und-termine/abholtermine/",
)

_LOCATION_KEYS = (
    "search[ort]",
    "search[postleitzahl]",
    "search[strasse]",
    "search[hausnummer]",
    "search[zusatz]",
)

_NONCE = re.compile(r'"nonce":"([a-zA-Z0-9]+)"')

_FORMAT_OR_YEAR = re.compile(r"\b(?:ics|20\d\d)\b", re.IGNORECASE)


class Schedule(NamedTuple):
    """What the retriever found: ``(date, label)`` rows."""

    rows: list[tuple[date, str]]

    @property
    def text(self) -> str:  # for the shape checks that want a body to log
        return "\n".join(f"{d} {t}" for d, t in self.rows)


def same(first: str, second: str) -> bool:
    """Whether two names are the same, case, spaces and commas aside."""

    def norm(text: str) -> str:
        return text.strip().lower().replace(" ", "").replace(",", "").casefold()

    return norm(first) == norm(second)


def bounded_substring(needle: str, haystack: str) -> bool:
    """Substring match with non-word boundaries, so "Abfuhrbereich II" does not
    match "Abfuhrbereich III" (issue #4675). Unicode-aware like :func:`same`."""
    pattern = r"(?<!\w)" + re.escape(needle.casefold()) + r"(?!\w)"
    return re.search(pattern, haystack.casefold()) is not None


def old_rows(
    html: str,
    calendars: list[str] | None,
    title_separator: str,
    splitter: str | None,
) -> list[tuple[date, str]]:
    """The rows of an old-site municipality page, filtered by ``calendars``."""
    rows: list[tuple[date, str]] = []
    for day in BeautifulSoup(html, "html.parser").select("div.tunterlegt"):
        # A run of 2+ whitespace characters (spaces and/or non-breaking spaces)
        # separates the columns, in both the old and the newer markup.
        txt = re.split(r"[  ]{2,}", day.text.strip())
        if len(txt) == 1:
            words = day.text.strip().split(" ")
            txt = [
                words[0].strip(","),
                words[1].strip(","),
                " ".join(w.strip() for w in words[2:]).strip(","),
            ]
        if calendars:
            if not any(c.upper() in txt[2].upper() for c in calendars):
                continue
            for part in [txt[2]] if splitter is None else txt[2].split(splitter):
                rows.append(
                    (_old_date(txt[1]), part.split(title_separator)[-1].strip())
                )
        else:
            rows.append((_old_date(txt[1]), txt[2].strip()))
    return rows


def _old_date(text: str) -> date:
    return datetime.strptime(text.strip().strip(",:"), "%d.%m.%Y").date()


def calendar_name(text: str) -> str:
    """A calendar's name without its file format and year.

    "ICS Abfuhrbereich 1", "Abfuhrbereich 1 ICS 2026" and "Abfuhrbereich 1 ICS
    2027" are the same calendar: a site that lists two years has one link each.
    """
    return " ".join(_FORMAT_OR_YEAR.sub(" ", text).split()) or text.strip()


def ics_links(scope: Any, base: str) -> dict[str, str]:
    """The ``.ics`` links (by link text) inside a soup scope."""
    links: dict[str, str] = {}
    for a in scope.find_all("a", href=True):
        href = a["href"]
        if not href.endswith(".ics"):
            continue
        if href.startswith("http"):
            url = href
        elif href.startswith("/"):
            url = base.rstrip("/") + href
        else:
            url = base.rstrip("/") + "/" + href
        links[a.text.strip()] = url
    return links


def choose_ics_links(
    soup: Any, base: str, municipal: str | None, calendars: list[str] | None
) -> list[str]:
    """The ICS links of the configured municipal and calendar(s), of every year.

    Raises ``LookupError`` when the page carries no ICS link at all, so the caller
    can read the page as the form variant instead.
    """
    sections = [
        item for item in soup.select("div.el-item") if item.select_one("a.el-title")
    ]
    if sections and municipal:
        matched = [
            item
            for item in sections
            if same(municipal, item.select_one("a.el-title").get_text())
        ]
        if not matched:
            raise SourceArgumentNotFoundWithSuggestions(
                "municipal",
                municipal,
                [s.select_one("a.el-title").get_text().strip() for s in sections],
            )
        links: dict[str, str] = {}
        for section in matched:
            links.update(ics_links(section, base))
    else:
        links = ics_links(soup, base)
        if municipal:
            # Some districts list every municipality's calendars in one flat
            # list: narrow down to the municipal where its name appears (#7428).
            scoped = {n: u for n, u in links.items() if bounded_substring(municipal, n)}
            if scoped:
                links = scoped

    if not links:
        raise LookupError("no ics links")

    # One calendar can have a link per year.
    by_name: dict[str, list[str]] = {}
    for name, url in links.items():
        by_name.setdefault(calendar_name(name), []).append(url)

    chosen: list[str] = []
    if calendars:
        wanted = [calendar_name(cal) for cal in calendars]
        for cal in wanted:
            chosen += [u for n, urls in by_name.items() if same(cal, n) for u in urls]
        if not chosen:
            for cal in wanted:
                chosen += [
                    u
                    for n, urls in by_name.items()
                    if bounded_substring(cal, n)
                    for u in urls
                ]
        if not chosen and len(by_name) == 1:
            chosen = list(links.values())
    elif len(by_name) == 1:
        chosen = list(links.values())
    else:
        raise SourceArgumentRequiredWithSuggestions("calendar", None, list(by_name))

    if not chosen:
        raise SourceArgumentNotFoundWithSuggestions(
            "calendar", calendars, list(by_name)
        )
    # Two configured names can mean the same calendar ("... 2026", "... 2027").
    return list(dict.fromkeys(chosen))


class ErrorResponseData(TypedDict):
    code: Literal[
        "invalid_parameter",
        "missing_parameter",
        "address_not_found",
        "fraction_not_found",
        "year_not_available",
        "calendar_not_available",
        "route_not_found",
        "rate_limited",
        "server_error",
        "maintenance",
        "unavailable",
    ]
    message: str
    parameter: str | None
    options: list[str] | None


class APIResponseSucces[T](TypedDict):
    success: Literal[True]
    data: T


class APIResponseFailure(TypedDict):
    success: Literal[False]
    data: ErrorResponseData


type APIResponse[T] = APIResponseSucces[T] | APIResponseFailure


def is_success_response[T](response: APIResponse[T]) -> TypeGuard[APIResponseSucces[T]]:
    return response["success"] is True


def is_failure_response[T](response: APIResponse[T]) -> TypeGuard[APIResponseFailure]:
    return response["success"] is False


class CommunitiesResponseData(TypedDict):
    year: int
    communities: list[str]


type CommunitiesResponse = APIResponse[CommunitiesResponseData]


class AddressData(TypedDict):
    town: str | None
    postal_code: str | None
    street: str | None
    house_number: str | None
    addition: str | None


class DatePeriodData(TypedDict):
    id: str
    description: str


class DateData(TypedDict):
    date: str
    fraction: str
    period: DatePeriodData | None
    selected_by_default: bool
    bin_washing: bool


class DatesResponseData(TypedDict):
    year: int
    address: AddressData
    dates: list[DateData]


type DatesResponse = APIResponse[DatesResponseData]


class PeriodData(TypedDict):
    community: str
    fraction: str
    period: DatePeriodData
    selected_by_default: bool


class PeriodsResponseData(TypedDict):
    year: int
    periods: list[PeriodData]


PARAMETER_MAP = {
    "community": "municipal",
    "town": "town",
    "postal_code": "plz",
    "street": "street",
    "house_number": "hnr",
    "addition": "addition",
}


def check_and_handle_error[T](
    api_response: APIResponse[T], params: dict[str, str]
) -> APIResponseSucces[T]:
    if is_success_response(api_response):
        return api_response
    assert is_failure_response(api_response)

    intern_param = (
        PARAMETER_MAP.get(api_response["data"]["parameter"])
        if api_response["data"]["parameter"]
        else None
    )

    match api_response["data"]["code"]:
        case (
            "invalid_parameter"
            | "fraction_not_found"
            | "year_not_available"
            | "calendar_not_available"
            | "route_not_found"
        ):
            raise Exception(
                f"API Error or district not supported: {api_response['data']['message']}"
            )
        case "rate_limited":
            raise Exception(f"API Rate limited: {api_response['data']['message']}")
        case "server_error" | "maintenance" | "unavailable":
            raise Exception(f"API Server error: {api_response['data']['message']}")
        case "missing_parameter":
            if not intern_param:
                raise Exception(f"API Error: {api_response['data']['message']}")
            raise SourceArgumentRequiredWithSuggestions(
                intern_param,
                f"{intern_param} is needed for this address",
                api_response["data"]["options"] or [],
            )
        case "address_not_found":
            if not intern_param:
                raise Exception(f"API Error: {api_response['data']['message']}")
            raise SourceArgumentNotFoundWithSuggestions(
                intern_param,
                # ``params`` is keyed by the API's own parameter names.
                params.get(api_response["data"]["parameter"] or ""),
                api_response["data"]["options"] or [],
            )


class UmweltverbaendeRetriever(RetrieverFunc):
    """Probe the district's site and read the schedule from whichever variant it is.

    Args:
        district: name of the ``source.params`` field holding the district id, or
            a literal district id when ``fixed_district`` is set.
        municipal: field holding the municipality (``None``: not used).
        fixed_district: serve this district whatever the params say.
        optional: names of the other, optional fields: ``town``, ``plz``,
            ``street``, ``hnr``, ``addition``, ``calendar``,
            ``calendar_title_separator`` and ``calendar_splitter``.
    """

    def __init__(
        self,
        *,
        district: str = "district",
        municipal: str = "municipal",
        fixed_district: str | None = None,
        town: str = "town",
        plz: str = "plz",
        street: str = "street",
        hnr: str = "hnr",
        addition: str = "addition",
        calendar: str = "calendar",
        calendar_title_separator: str = "calendar_title_separator",
        calendar_splitter: str = "calendar_splitter",
    ):
        self.district = district
        self.municipal = municipal
        self.fixed_district = fixed_district
        self.fields = {
            "town": town,
            "plz": plz,
            "street": street,
            "hnr": hnr,
            "addition": addition,
        }
        self.new_api_fields = {
            "town": town,
            "postal_code": plz,
            "street": street,
            "house_number": hnr,
            "addition": addition,
        }
        self.calendar = calendar
        self.title_separator = calendar_title_separator
        self.splitter = calendar_splitter

    def __call__(self, source: BaseSource) -> Schedule | list[DateData]:
        params = source.params
        district = str(self.fixed_district or params[self.district]).lower()
        if district in UNSUPPORTED:
            raise SourceArgumentException(self.district, UNSUPPORTED[district])
        if district not in DISTRICTS:
            raise SourceArgumentNotFoundWithSuggestions(
                self.district, district, list(DISTRICTS)
            )

        try:
            return APIFetch(
                session=source.session,
                district=district,
                municipal=params.get(self.municipal),
                args={k: params.get(v) for k, v in self.new_api_fields.items()},
            ).fetch()
        except SourceArgumentException:
            raise
        except Exception:
            pass  # Try old method

        source.logger.info(
            "API fetch failed, falling back to New Site / Old Site parsing",
        )

        cal = params.get(self.calendar)
        calendars = (
            [c.lower() for c in cal]
            if isinstance(cal, list)
            else [cal.lower()]
            if cal
            else None
        )
        return _Fetch(
            session=source.session,
            district=district,
            municipal=params.get(self.municipal),
            args={k: params.get(v) for k, v in self.fields.items()},
            calendars=calendars,
            separator=params.get(self.title_separator) or ":",
            splitter=params.get(self.splitter),
        ).schedule()


class APIFetch:
    """Fetches New API"""

    def __init__(
        self,
        *,
        session: Any,
        district: str,
        municipal: str | None,
        args: dict[str, str | None],
    ):
        self._base_url = f"https://{district}.umweltverbaende.at/wp-json/public/v1/"
        self._session = session
        self._municipal = municipal
        self._args = {k: v for k, v in args.items() if v is not None}

    def fetch(
        self,
    ) -> list[DateData]:

        now = datetime.now()
        ex: Exception | None = None
        try:
            first_fetch = self.fetch_year(now.year)["dates"]
        except Exception as e:
            if now.month != 12:
                raise  # If it's december and the current year fails, try next year regardless
            first_fetch = []
            ex = e
        if now.month == 12:
            try:
                return first_fetch + self.fetch_year(now.year + 1)["dates"]
            except Exception as e:
                if ex is not None:
                    raise ex from e
        return first_fetch

    def fetch_year(self, year: int) -> DatesResponseData:
        r = self._session.get(self._base_url + "communities", params={"year": year})
        communities_response: CommunitiesResponse = r.json()
        communities = check_and_handle_error(communities_response, self._args)
        if len(communities["data"]["communities"]) == 1 and not self._municipal:
            community = communities["data"]["communities"][0]
        elif not self._municipal:
            raise SourceArgumentRequiredWithSuggestions(
                "municipal",
                "municipal is required for this district",
                communities["data"]["communities"],
            )
        else:
            communtie_match = [
                c
                for c in communities["data"]["communities"]
                if same(c, self._municipal)
            ]
            if not communtie_match:
                raise SourceArgumentNotFoundWithSuggestions(
                    "municipal",
                    self._municipal,
                    communities["data"]["communities"],
                )
            community = communtie_match[0]

        r = self._session.get(
            self._base_url + "dates",
            params={"year": year, "community": community, **self._args},
        )
        dates_response: DatesResponse = r.json()
        return check_and_handle_error(dates_response, self._args)["data"]


class _Fetch:
    """One fetch of one source.

    The retriever is a class attribute shared by every instance of the source,
    and two of them can fetch at the same time, so nothing about a fetch may be
    kept on the retriever.
    """

    def __init__(
        self,
        *,
        session: Any,
        district: str,
        municipal: str | None,
        args: dict[str, str | None],
        calendars: list[str] | None,
        separator: str,
        splitter: str | None,
    ):
        self._session = session
        self._district = district
        self._home = f"https://{district}.umweltverbaende.at/"
        self._municipal = municipal
        self._args = args
        self._calendars = calendars
        self._sep = separator
        self._split = splitter

    def schedule(self) -> Schedule:
        page = self._find_collection_page()
        now = datetime.now()
        years = [now.year] + ([now.year + 1] if now.month == 12 else [])
        if page is None:
            return Schedule(self._old(years))
        try:
            rows = self._new(page, years)
        except SourceArgumentException:
            raise
        except Exception as error:
            try:
                return Schedule(self._old(years))
            except Exception:
                raise error from None
        return Schedule(rows or self._old(years))

    # -- discovery -----------------------------------------------------------

    def _find_collection_page(self) -> str | None:
        year = datetime.now().year
        paths = (
            *_COLLECTION_PATHS,
            f"fuer-die-bevoelkerung/abholtermine-{year + 1}/",  # Zwettl
            f"fuer-die-bevoelkerung/abholtermine-{year}/",
        )
        for path in paths:
            response = self._session.get(f"{self._home}{path}")
            if response.status_code == 200:
                parsed = urlparse(str(response.url))
                self._home = f"{parsed.scheme}://{parsed.netloc}/"
                return str(response.url)
        return None

    # -- old site ------------------------------------------------------------

    def _old(self, years: list[int]) -> list[tuple[date, str]]:
        rows = self._old_year(years[0])
        for year in years[1:]:
            try:
                rows += self._old_year(year)
            except Exception:
                pass
        return rows

    def _old_year(self, year: int) -> list[tuple[date, str]]:
        base = f"https://{self._district}.umweltverbaende.at/"
        listing = self._session.get(f"{base}?kat=32&jahr={year}")
        html = listing.text
        if self._municipal:
            soup = BeautifulSoup(listing.text, "html.parser")
            for col in soup.select("div.col-sm-9"):
                for link in col.select("a.weblink"):
                    if self._municipal in link.text:
                        html = self._session.get(f"{base}{link['href']}").text
        return old_rows(html, self._calendars, self._sep, self._split)

    # -- new site ------------------------------------------------------------

    def _new(self, url: str, years: list[int]) -> list[tuple[date, str]]:
        rows, per_year = self._new_year(url, years[0])
        if not per_year:
            # ICS links are the same for every year: asking again for next year
            # would download the same files and return every row twice (#8321).
            return rows
        for year in years[1:]:
            try:
                rows += self._new_year(url, year)[0]
            except Exception:
                pass
        return rows

    def _new_year(self, url: str, year: int) -> tuple[list[tuple[date, str]], bool]:
        """The rows for ``year`` and whether ``year`` made a difference (only the
        form does; the ICS links are the same whatever the year)."""
        page = self._session.get(url)
        soup = BeautifulSoup(page.text, "html.parser")
        try:
            links = choose_ics_links(soup, self._home, self._municipal, self._calendars)
        except LookupError:
            pass
        else:
            from waste_collection_schedule.service.ICS import ICS

            rows: list[tuple[date, str]] = []
            for link in links:
                rows += ICS().convert(self._session.get(link).text)
            return rows, False
        return self._ajax(page.text, soup, year), True

    def _post(self, data: Any) -> Any:
        response = self._session.post(f"{self._home}wp-admin/admin-ajax.php", data=data)
        response.raise_for_status()
        return response.json()

    def _level(
        self,
        data: dict[str, str],
        argument: str,
        value: str | None,
        element: str,
        following: Any,
    ) -> dict[str, str]:
        """Resolve one dropdown level, then the levels below it."""
        data["element"] = element
        options = BeautifulSoup(
            (self._post(data)["options"] or "").strip(), "html.parser"
        ).select("option")
        if not options:
            return data
        if len(options) == 1:
            data[f"search[{element}]"] = options[0]["value"]
            return following(data)
        names = [o.text.strip() for o in options]
        if not value:
            raise SourceArgumentRequiredWithSuggestions(argument, value, names)
        match = next((o for o in options if same(value, o.text)), None)
        if match is None:
            raise SourceArgumentNotFoundWithSuggestions(argument, value, names)
        data[f"search[{element}]"] = match["value"]
        return following(data)

    def _ajax(self, text: str, soup: Any, year: int) -> list[tuple[date, str]]:
        nonce_match = _NONCE.search(text)
        if not nonce_match:
            raise ValueError("Could not find the nonce on the collection page")
        nonce = nonce_match.group(1)

        select = soup.select_one("select#gemeinde")
        if not select:
            raise ValueError("Could not find the list of municipalities")
        options = [o for o in select.select("option") if o["value"]]
        match = next(
            (o for o in options if self._municipal and same(self._municipal, o.text)),
            None,
        )
        if match is None:
            raise SourceArgumentNotFoundWithSuggestions(
                "municipal", self._municipal, [o.text.strip() for o in options]
            )
        municipal = match["value"]

        data: dict[str, str] = {
            "action": "get_zone_and_abfuhrtermine",
            "nonce": nonce,
            "element": "",
            "jahr": str(year),
            "search[gemeinde]": municipal,
        }
        args = self._args

        def addition(d: dict[str, str]) -> dict[str, str]:
            return self._level(d, "addition", args["addition"], "zusatz", lambda x: x)

        def number(d: dict[str, str]) -> dict[str, str]:
            return self._level(d, "hnr", args["hnr"], "hausnummer", addition)

        def street(d: dict[str, str]) -> dict[str, str]:
            return self._level(d, "street", args["street"], "strasse", number)

        def plz(d: dict[str, str]) -> dict[str, str]:
            return self._level(d, "plz", args["plz"], "postleitzahl", street)

        try:
            located = self._level(
                {
                    "action": "get_dropdown_data",
                    "nonce": nonce,
                    "element": "ort",
                    "search[gemeinde]": municipal,
                    "jahr": str(year),
                },
                "town",
                args["town"],
                "ort",
                plz,
            )
            # Keep every filter from the dropdown chain so the household's own
            # schedule is returned, not a broad default.
            for key in _LOCATION_KEYS:
                if key in located:
                    data[key] = located[key]
        except Exception:
            # Continue with just the municipality: the household filter is a
            # refinement, and the municipality's own zones are still a schedule.
            pass

        answer = self._post(data)
        zones = answer.get("zones", []) if answer.get("success") else []
        if not isinstance(zones, list):
            zones = []

        if not zones:
            zones = self._zones_by_fraction(nonce, year, municipal, data)

        rows: list[tuple[date, str]] = []
        for zone in zones:
            fraction = zone.get("fraktion")
            # Some zones come back with a fraction but no (or empty) "dates".
            if not fraction or not zone.get("dates"):
                continue
            for entry in zone["dates"]:
                rows.append(
                    (datetime.strptime(entry["date"], "%Y-%m-%d").date(), fraction)
                )
        return rows

    def _zones_by_fraction(
        self, nonce: str, year: int, municipal: str, data: dict[str, str]
    ) -> list[Any]:
        """Older districts: ask for the checked fractions, then for their zones."""
        fractions = {
            "action": "get_fraktionen",
            "nonce": nonce,
            "element": "",
            "jahr": str(year),
            "search[gemeinde]": municipal,
            **{k: data[k] for k in _LOCATION_KEYS if k in data},
        }
        answer = self._post(fractions)
        if not answer.get("html"):
            return []
        boxes = BeautifulSoup(answer["html"], "html.parser").select(
            "input[type=checkbox][name='fraktionen[]']"
        )
        checked = [b["value"] for b in boxes if b.has_attr("checked")]
        if not checked:
            return []
        body: list[tuple[str, str]] = [
            ("action", "get_zone_and_abfuhrtermine"),
            ("nonce", nonce),
            ("element", ""),
            ("jahr", str(year)),
            ("search[gemeinde]", municipal),
            *[(k, data[k]) for k in _LOCATION_KEYS if k in data],
            *[("fraktionen[]", c) for c in checked],
        ]
        answer = self._post(body)
        zones = answer.get("zones", []) if answer.get("success") else []
        return zones if isinstance(zones, list) else []


class UmweltverbaendeParser(Parser["Iterable[tuple[date, str]]"]):
    """The ``(date, label)`` rows the retriever found."""

    def __call__(
        self, response: Schedule | list[DateData], source: BaseSource | None = None
    ) -> Iterable[tuple[date, str]]:
        if isinstance(response, Schedule):
            yield from (
                r
                for r in response.rows
                if not r[1].lower().strip().startswith("asz")
                # ASZ = Abfall-Sammelzentrum, not a collection
            )
        else:
            yield from UmweltverbaendeAPIParser()(response, source)


class UmweltverbaendeAPIParser:
    """The ``(date, label)`` rows the retriever found."""

    def __call__(
        self, response: list[DateData], source: BaseSource | None = None
    ) -> Iterable[tuple[date, str]]:
        for date_entry in response:
            if date_entry["fraction"].lower().strip().startswith("asz"):
                # ASZ = Abfall-Sammelzentrum, not a collection
                continue
            yield (
                datetime.strptime(date_entry["date"], "%Y-%m-%d").date(),
                date_entry["fraction"],
            )
