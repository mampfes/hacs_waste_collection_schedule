import datetime
import hashlib
import json
import logging
import re
from collections.abc import Mapping
from typing import (
    TYPE_CHECKING,
    Any,
    Literal,
    NotRequired,
    TypedDict,
    get_args,
)

from waste_collection_schedule import response_shape
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.retrievers import RetrieverFunc

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource

_LOGGER = logging.getLogger(__name__)

API_URL = "https://ecoharmonogram.pl/api/api.php"
JSON_RESPONSE_ATTEMPTS = 2

SUPPORTED_APPS_LITERAL = Literal[
    None,
    "eco-przyszlosc",
    "ogrodzieniec",
    "gdansk",
    "hajnowka",
    "niemce",
    "zgk-info",
    "ilza",
    "swietochlowice",
    "popielow",
    "mierzecice",
    "bialapodlaska",
    "slupsk",
    "trzebownisko",
    "zory",
    "opole",
    "legnica",
]

SUPPORTED_APPS = get_args(SUPPORTED_APPS_LITERAL)

SUPPORTED_LANGUAGES_LITERAL = Literal["pl", "en", "uk", "ru"]
SUPPORTED_LANGUAGES = get_args(SUPPORTED_LANGUAGES_LITERAL)


class Town(TypedDict):
    id: str
    communityId: str
    name: str
    district: str
    province: str
    icon: str
    isStrNmrReq: str
    schedulePeriodId: int


class Towns(TypedDict):
    towns: list[Town]


class SchedulePeriod(TypedDict):
    id: str
    startDate: str
    endDate: str
    changeDate: str


class SchedulePeriods(TypedDict):
    schedulePeriods: list[SchedulePeriod]


class Street(TypedDict):
    id: str
    name: str
    region: str
    numbers: str
    numberFrom: str
    numberTo: str
    sides: str
    g1: str
    g2: str
    g3: str
    g4: str
    g5: str
    townName: str
    townDistrict: str
    townProvince: str


class StreetGroup(TypedDict):
    streetName: str
    name: str
    choosedStreetIds: str


class StreetGroups(TypedDict):
    items: list[StreetGroup]
    groupId: str


class StreetResponse(TypedDict):
    streets: list[Street]
    groups: StreetGroups


class Schedule(TypedDict):
    id: str
    month: str
    days: str
    year: str
    scheduleDescriptionId: str


class ScheduleDescription(TypedDict):
    id: str
    month: str
    days: str
    year: str
    scheduleDescriptionId: str
    name: str
    description: str
    typeId: str
    color: str
    notificationType: str
    notificationText: str
    notificationDaysBefore: str
    visInCompl: str
    customTextWhenNoDates: str
    doNotShowDates: str


class Search(TypedDict):
    number: str


class ScheduleResponse(TypedDict):
    schedules: list[Schedule]
    scheduleDescription: list[ScheduleDescription]
    street: Street
    town: Town
    schedulePeriod: SchedulePeriod
    name: str
    id: str
    groupname: str
    search: Search
    footer: str
    # Set by the retriever when the user picked this report by housing type.
    housing_type: NotRequired[str]


# --------------------------------------------------------------------------- #
# Pipeline components (BaseSource architecture)
#
#     retrieve = EcoharmonogramRetriever()
#     parse    = EcoharmonogramParser()
#
# Ecoharmonogram.pl resolves a place across a genuine multi-step cascade: a
# town lookup (disambiguated by district, optionally scoped to a "community"),
# then every schedule period in force, then - per period - a street lookup
# that may itself branch through up to five named "groups" (g1..g5, matched
# against the API's own group ids) and an "additional sides matcher" that
# narrows an ambiguous street list, then finally the schedules for the
# resolved street id(s). All of that HTTP + resolution (and every
# SourceArgument* it can raise) lives in EcoharmonogramRetriever, which
# returns the raw ``ScheduleResponse`` payloads it gathered (undecoded).
# EcoharmonogramParser does no I/O: it applies the one purely-content-based
# filter left (the "sides" substring match used to decide which fetched
# response's rows to keep) and decodes the schedule + scheduleDescription
# cross-reference into ``(date, label)`` rows, deduplicated across every
# report.
# --------------------------------------------------------------------------- #


class EcoharmonogramClient:
    """Thin HTTP client for the Ecoharmonogram.pl API (api/api.php).

    Every request goes through the caller-supplied ``session`` (the shared
    ``source.session``), so this class holds no session of its own. Used
    exclusively by :class:`EcoharmonogramRetriever`.
    """

    def __init__(
        self,
        session: Any,
        app: "str | None" = None,
        language: str = "pl",
        client_seed: str = "",
    ):
        self._session = session
        self._headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Requested-With": "XMLHttpRequest",
        }
        self._app = app or None
        self._language = language if language in SUPPORTED_LANGUAGES else "pl"
        # The API wants an opaque per-client id. It is derived from the caller's
        # seed (the address) rather than drawn at random, so a given
        # configuration always sends the same request and its recorded cassette
        # can pin the request body.
        self._client_id = hashlib.sha256(client_seed.encode("utf-8")).hexdigest()[:16]

    def _do_request(
        self, action: str, payload: Mapping[str, "str | int"], url: str = API_URL
    ) -> Any:
        params = dict(payload)
        params["action"] = action
        if self._app:
            params["customApp"] = self._app
        params["funcVersion"] = 3
        params["appVersion"] = 107
        params["systemId"] = 1
        params["clientId"] = self._client_id
        params["lng"] = self._language

        for attempt in range(1, JSON_RESPONSE_ATTEMPTS + 1):
            response = self._session.post(url, headers=self._headers, data=params)
            response.raise_for_status()

            try:
                # Ecoharmonogram prefixes JSON with a UTF-8 BOM and declares it
                # as text/html. curl_cffi's Response.json() parses the raw bytes
                # and rejects that otherwise valid payload, so decode it
                # explicitly before handing it to the standard JSON parser.
                return json.loads(response.content.decode("utf-8-sig"))
            except (UnicodeDecodeError, json.JSONDecodeError) as err:
                if attempt < JSON_RESPONSE_ATTEMPTS:
                    _LOGGER.warning(
                        "Ecoharmonogram returned invalid JSON for %s; retrying once",
                        action,
                    )
                    continue

                content_type = response.headers.get("content-type", "unknown")
                raise ValueError(
                    "Ecoharmonogram returned invalid JSON for "
                    f"{action} after {JSON_RESPONSE_ATTEMPTS} attempts "
                    f"(status {response.status_code}, content type {content_type}, "
                    f"{len(response.content)} bytes)"
                ) from err

        raise AssertionError("unreachable")

    def fetch_schedules(self, sp: SchedulePeriod, street_id: str) -> ScheduleResponse:
        return self._do_request(
            "getSchedules", {"streetId": street_id, "schedulePeriodId": sp["id"]}
        )

    def fetch_streets(
        self,
        sp: SchedulePeriod,
        town: Town,
        street: str,
        house_number: "str | int",
        group_id: "int | str" = "1",
        choosed_street_ids: str = "",
    ) -> StreetResponse:
        payload: dict[str, str | int] = {
            "streetName": str(street),
            "number": str(house_number),
            "townId": town["id"],
            "schedulePeriodId": sp["id"],
            "groupId": group_id,
            "choosedStreetIds": choosed_street_ids,
        }
        return self._do_request("getStreets", payload)

    def fetch_scheduled_periods(self, town: Town) -> SchedulePeriods:
        return self._do_request("getSchedulePeriods", {"townId": town["id"]})

    def fetch_town(self, town_input: str) -> Towns:
        return self._do_request("getTowns", {"townName": town_input})

    def fetch_town_with_community(self, community: str) -> Towns:
        return self._do_request(
            action="getTownsForCommunity", payload={"communityId": community}
        )


_HOUSE_NUMBER_RE = re.compile(r"(\d+)")


def _extract_house_number(value: str) -> "int | None":
    """Return the leading integer from a house-number string, e.g. '317E' -> 317."""
    m = _HOUSE_NUMBER_RE.match(value.strip())
    return int(m.group(1)) if m else None


def _filter_streets_by_house_number(
    streets: "list[Street]", house_number_input: str
) -> "list[Street]":
    """Narrow candidate streets to those matching the configured house number.

    The API returns all streets in a group regardless of the searched house
    number. When multiple streets in the same group carry different
    schedules (e.g. Rzeszów - Krakowska has per-house-number routes), only
    the street(s) that best match the user's house number are kept.

    Matching priority:
    1. Exact match on ``numbers`` field (e.g. "7/B" == "7/B").
    2. Exact match on ``numberFrom`` field.
    3. Range match: ``numberFrom`` <= house_number <= ``numberTo``
       (open upper bound when ``numberTo`` is empty).
    Falls back to the full list when nothing matches.
    """
    if len(streets) <= 1 or not house_number_input:
        return streets

    hn = house_number_input.strip()
    hn_int = _extract_house_number(hn)

    exact = [s for s in streets if s.get("numbers", "").strip() == hn]
    if exact:
        return exact

    exact_from = [s for s in streets if s.get("numberFrom", "").strip() == hn]
    if exact_from:
        return exact_from

    if hn_int is not None:
        range_match = []
        for s in streets:
            from_val = _extract_house_number(s.get("numberFrom", ""))
            to_val = _extract_house_number(s.get("numberTo", ""))
            if from_val is None:
                continue
            if from_val <= hn_int and (to_val is None or hn_int <= to_val):
                range_match.append(s)
        if range_match:
            return range_match

    return streets


# Some towns (e.g. Zabrze) bundle single-family and multi-family housing as two
# ids of one street, with identical ``sides``. The only thing telling them apart
# is the housing letter starting the schedule's ``name``, e.g.
# "Hjb_1;Hjp_15;..." (jednorodzinna) vs "Hwb_1;Hwmb_15;..." (wielorodzinna).
_HOUSING_TYPE_RE = re.compile(r"^H([jw])")
_HOUSING_TYPE_LABELS = {
    "j": "Zabudowa jednorodzinna",
    "w": "Zabudowa wielorodzinna",
}


def _housing_type(report: "ScheduleResponse") -> str:
    """Return the housing type encoded in a schedule's name, or ""."""
    match = _HOUSING_TYPE_RE.match(str(report.get("name") or ""))
    return _HOUSING_TYPE_LABELS[match.group(1)] if match else ""


class EcoharmonogramRetriever(RetrieverFunc):
    """Resolve a town/street/house number on Ecoharmonogram.pl and gather the
    raw schedule payload(s) for every schedule period in force.

    Field names are the ``source.params`` wire names holding each piece of
    the address. ``g1``..``g5`` are always read under those literal names:
    they are not a naming convention this source chose, they are the group
    ids the API itself returns (``streets["groups"]["groupId"]``).
    """

    def __init__(
        self,
        town: str = "town",
        district: str = "district",
        street: str = "street",
        house_number: str = "house_number",
        additional_sides_matcher: str = "additional_sides_matcher",
        region: str = "region",
        community: str = "community",
        app: str = "app",
        language: str = "language",
    ):
        self.town = town
        self.district = district
        self.street = street
        self.house_number = house_number
        self.additional_sides_matcher = additional_sides_matcher
        self.region = region
        self.community = community
        self.app = app
        self.language = language

    def __call__(self, source: "BaseSource") -> dict[str, Any]:
        params = source.params
        town_input = str(params.get(self.town) or "")
        district_input = str(params.get(self.district) or "")
        street_input = str(params.get(self.street) or "")
        house_number_input = str(params.get(self.house_number) or "")
        matcher_input = str(params.get(self.additional_sides_matcher) or "")
        region_input = str(params.get(self.region) or "")
        community_input = str(params.get(self.community) or "")
        app = params.get(self.app) or None
        language = params.get(self.language) or "pl"
        groups = {f"g{i}": str(params.get(f"g{i}") or "") for i in range(1, 6)}

        client_seed = "|".join(
            (
                town_input,
                district_input,
                street_input,
                house_number_input,
                community_input,
            )
        )
        client = EcoharmonogramClient(
            source.session, app=app, language=language, client_seed=client_seed
        )

        town = self._resolve_town(client, town_input, district_input, community_input)
        schedule_periods = client.fetch_scheduled_periods(town).get(
            "schedulePeriods", []
        )

        reports: list[ScheduleResponse] = []
        for sp in schedule_periods:
            reports.extend(
                self._gather_reports(
                    client,
                    sp,
                    town,
                    street_input,
                    house_number_input,
                    matcher_input,
                    groups,
                    region_input,
                )
            )

        return {"reports": reports, "additional_sides_matcher": matcher_input}

    def _resolve_town(
        self,
        client: EcoharmonogramClient,
        town_input: str,
        district_input: str,
        community_input: str,
    ) -> Town:
        if community_input == "":
            town_data = client.fetch_town(town_input)
        else:
            town_data = client.fetch_town_with_community(community_input)

        matching_towns = [
            t
            for t in town_data.get("towns", [])
            if town_input.lower() in t.get("name", "").lower()
        ]
        if not matching_towns:
            raise SourceArgumentNotFoundWithSuggestions(
                self.town,
                town_input,
                {t.get("name") for t in town_data.get("towns", [])},
            )

        matching_towns_district = [
            t
            for t in matching_towns
            if district_input.lower() in t.get("district", "").lower()
        ]
        if not matching_towns_district:
            raise SourceArgumentNotFoundWithSuggestions(
                self.district,
                district_input,
                {t.get("district") for t in matching_towns},
            )

        if len(matching_towns_district) == 1:
            return matching_towns_district[0]

        exact = [
            t
            for t in matching_towns_district
            if town_input.lower() == t.get("name", "").lower()
            and district_input.lower() == t.get("district", "").lower()
        ]
        if not exact:
            matches = [
                f"town: {t.get('name')}, district:{t.get('district')}"
                for t in matching_towns_district
            ]
            raise SourceArgAmbiguousWithSuggestions(self.town, town_input, matches)
        return exact[0]

    def _resolve_streets(
        self,
        client: EcoharmonogramClient,
        sp: SchedulePeriod,
        town: Town,
        street_input: str,
        house_number_input: str,
        matcher_input: str,
        groups: "dict[str, str]",
        region_input: str = "",
    ) -> StreetResponse:
        group_id: str = "1"
        choosed_street_ids = ""
        streets: StreetResponse = {
            "streets": [],
            "groups": {"items": [], "groupId": ""},
        }
        for _ in range(6):  # a deployment nests at most a handful of groups
            streets = client.fetch_streets(
                sp,
                town,
                street_input,
                house_number_input,
                group_id,
                choosed_street_ids,
            )
            group_id = streets["groups"]["groupId"]
            if group_id == "":
                break
            if streets["groups"]["items"] and group_id in groups:
                value = groups[group_id]
                if value == "":
                    raise SourceArgumentRequiredWithSuggestions(
                        group_id,
                        value,
                        {g["name"] for g in streets["groups"]["items"]},
                    )
                match = next(
                    (
                        g
                        for g in streets["groups"]["items"]
                        if g["name"].strip().casefold() == value.strip().casefold()
                    ),
                    None,
                )
                if match is None:
                    raise SourceArgumentNotFoundWithSuggestions(
                        group_id,
                        value,
                        {g["name"] for g in streets["groups"]["items"]},
                    )
                choosed_street_ids = match["choosedStreetIds"]
        else:
            raise RuntimeError(
                "Infinite loop detected while fetching Ecoharmonogram street groups"
            )

        if len(streets["streets"]) == 1:
            return streets
        if len(streets["streets"]) == 0:
            raise SourceArgumentNotFound(self.street, street_input)

        narrowed: list[Street] = []
        for st in streets["streets"]:
            if st["sides"] == "":
                narrowed.append(st)
            elif matcher_input != "" and (
                st["sides"].strip().casefold() == matcher_input.strip().casefold()
            ):
                narrowed.append(st)

        if not narrowed:
            sides_suggestions = {st["sides"] for st in streets["streets"]}
            if matcher_input == "":
                raise SourceArgumentRequiredWithSuggestions(
                    self.additional_sides_matcher, matcher_input, sides_suggestions
                )
            raise SourceArgumentNotFoundWithSuggestions(
                self.additional_sides_matcher, matcher_input, sides_suggestions
            )

        return {
            **streets,
            "streets": self._narrow_by_region(
                narrowed, region_input, house_number_input
            ),
        }

    def _narrow_by_region(
        self, candidates: "list[Street]", region_input: str, house_number_input: str
    ) -> "list[Street]":
        """Pick the sub-region of a town (e.g. "Nowy Ramiszów").

        Some towns list one street once per collection area, distinguished only
        by ``region``. Without a ``region`` the user is asked for one, but only
        when the candidates left after house-number narrowing sit in more than
        one *named* region: streets without a region, or a house number that
        already selects a single region (Rzeszów, Krakowska 317E), keep working
        without it.
        """
        wanted = region_input.strip().casefold()
        if wanted:
            matched = [
                st
                for st in candidates
                if (st.get("region") or "").strip().casefold() == wanted
            ]
            if not matched:
                raise SourceArgumentNotFoundWithSuggestions(
                    self.region,
                    region_input,
                    sorted(
                        {(st.get("region") or "").strip() for st in candidates} - {""}
                    ),
                )
            return matched

        named = {
            (st.get("region") or "").strip()
            for st in _filter_streets_by_house_number(candidates, house_number_input)
        } - {""}
        if len(named) > 1:
            raise SourceArgumentRequiredWithSuggestions(
                self.region, region_input, sorted(named)
            )
        return candidates

    def _gather_reports(
        self,
        client: EcoharmonogramClient,
        sp: SchedulePeriod,
        town: Town,
        street_input: str,
        house_number_input: str,
        matcher_input: str,
        groups: "dict[str, str]",
        region_input: str = "",
    ) -> "list[ScheduleResponse]":
        streets = self._resolve_streets(
            client,
            sp,
            town,
            street_input,
            house_number_input,
            matcher_input,
            groups,
            region_input,
        )
        streets_list = _filter_streets_by_house_number(
            streets["streets"], house_number_input
        )

        reports: list[ScheduleResponse] = []
        for street in streets_list:
            fetched = [
                client.fetch_schedules(sp, street_id)
                for street_id in street["id"].split(",")
            ]
            reports.extend(self._select_housing_type(fetched, matcher_input))
            if matcher_input == "":
                # No sides matcher: only the first street's schedule(s) are
                # used, matching the pre-refactor behaviour (avoids mixing in
                # other candidate streets left over in the same group).
                return reports
        return reports

    def _select_housing_type(
        self, fetched: "list[ScheduleResponse]", matcher_input: str
    ) -> "list[ScheduleResponse]":
        """Make the user choose when one street's ids differ by housing type.

        Ids that ``sides`` can tell apart are left to the sides matcher, and ids
        of a single (or no known) housing type belong to one calendar.
        """
        labels = [_housing_type(report) for report in fetched]
        offered = sorted(set(labels) - {""})
        sides = {
            str(report.get("street", {}).get("sides") or "").casefold()
            for report in fetched
        }
        if len(sides) > 1 or len(offered) < 2:
            return fetched

        if matcher_input == "":
            raise SourceArgumentRequiredWithSuggestions(
                self.additional_sides_matcher, matcher_input, offered
            )
        wanted = matcher_input.strip().casefold()
        selected: list[ScheduleResponse] = [
            {**report, "housing_type": label}
            for report, label in zip(fetched, labels, strict=True)
            if label.casefold() == wanted
        ]
        if not selected:
            raise SourceArgumentNotFoundWithSuggestions(
                self.additional_sides_matcher, matcher_input, offered
            )
        return selected


class EcoharmonogramRecord(TypedDict):
    date: datetime.date
    type: str
    color: str | None


class EcoharmonogramParser(Parser["list[EcoharmonogramRecord]"]):
    """Decode the raw ``reports`` gathered by :class:`EcoharmonogramRetriever`
    into dated records, retaining each description's display color.

    Applies the one purely-content-based filter left after the retriever's
    resolution (the "additional sides matcher" SUBSTRING match against each
    fetched schedule response's own ``street.sides`` value - the pre-refactor
    decode-time check, distinct from the EXACT-match street narrowing already
    applied by the retriever before any schedule was even fetched), then
    cross-references each schedule against its ``scheduleDescription`` to
    resolve its name. Raises when the matcher fits none of the fetched
    responses. Deduplicates by (date, name) across every report. Does
    no I/O, so it runs standalone against a cached
    ``{"reports": [...], "additional_sides_matcher": ...}`` fixture.
    """

    def __call__(
        self, raw: "dict[str, Any]", source: "BaseSource | None" = None
    ) -> "list[EcoharmonogramRecord]":
        response_shape.expect(
            isinstance(raw, dict) and "reports" in raw,
            source_name=response_shape.source_name(source),
            detail="Ecoharmonogram response missing 'reports'",
            raw=raw,
        )

        matcher = str(raw.get("additional_sides_matcher") or "").strip().lower()
        entries: list[EcoharmonogramRecord] = []
        seen: set[tuple[datetime.date, str]] = set()

        # A report picked by housing type is matched on that, not on ``sides``.
        offered = [
            str(
                report.get("housing_type")
                or report.get("street", {}).get("sides")
                or ""
            )
            for report in raw["reports"]
        ]
        if offered and not any(matcher in sides.lower() for sides in offered):
            # The provider renamed or dropped the configured choice. Without this
            # the calendar would just be empty.
            raise SourceArgumentNotFoundWithSuggestions(
                "additional_sides_matcher",
                raw["additional_sides_matcher"],
                sorted(set(offered) - {""}),
            )

        for schedules_response, sides in zip(raw["reports"], offered, strict=True):
            if matcher not in sides.lower():
                continue

            descriptions = {
                d["id"]: d for d in schedules_response.get("scheduleDescription", [])
            }
            for sch in schedules_response.get("schedules", []):
                description = descriptions.get(sch["scheduleDescriptionId"])
                if description is None:
                    continue
                name = description["name"]
                year, month = sch["year"], sch["month"]
                for day in sch["days"].split(";"):
                    day = day.strip()
                    if not day:
                        continue
                    try:
                        date = datetime.date(int(year), int(month), int(day))
                    except ValueError:
                        _LOGGER.warning(
                            "ecoharmonogram_pl: skipping invalid date %s-%s-%s for %s",
                            year,
                            month,
                            day,
                            name,
                        )
                        continue
                    key = (date, name)
                    if key in seen:
                        continue
                    seen.add(key)
                    entries.append(
                        EcoharmonogramRecord(
                            date=date, type=name, color=description.get("color")
                        )
                    )

        return entries
