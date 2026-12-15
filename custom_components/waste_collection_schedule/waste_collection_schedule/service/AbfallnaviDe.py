#!/usr/bin/env python3

from datetime import date, datetime
from typing import TYPE_CHECKING, Any, ClassVar

import requests

from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.parsers import Parser
from waste_collection_schedule.retrievers import RetrieverFunc

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource


DEFAULT_TIMEOUT = 20


class AbfallnaviDe:
    # Services where the per-service subdomain DNS is dead;
    # use the shared domain directly to avoid DNS timeout.
    SHARED_DOMAIN_SERVICES: ClassVar = {
        "unna",
        "frankenthal",
        "awvlippe",
        "kranenburg",
        "mannheim",
    }

    # The source's field names, used as the ``argument`` of the errors below so
    # the config flow can put the message and suggestions on the right form
    # field. Defaults are abfallnavi_de's; a source naming its fields
    # differently passes its own through AbfallnaviRetriever.
    DEFAULT_ARGUMENTS: ClassVar = {
        "service": "service",
        "city": "ort",
        "street": "strasse",
        "house_number": "hausnummer",
    }

    def __init__(self, service_domain, known_services=None, arguments=None):
        self._service_domain = service_domain
        self._arguments = {**self.DEFAULT_ARGUMENTS, **(arguments or {})}
        # Valid service ids for the 404 "did you mean" suggestion. Supplied by
        # the retriever from the source's REGIONS, so the provider registry
        # lives in the source and this service module holds no provider list.
        self._known_services = known_services or []
        if service_domain in self.SHARED_DOMAIN_SERVICES:
            self._service_url = (
                f"https://abfallapp.regioit.de/abfall-app-{service_domain}/rest"
            )
            self._service_url_fallback = (
                f"https://{service_domain}"
                f"-abfallapp.regioit.de/"
                f"abfall-app-{service_domain}/rest"
            )
        else:
            self._service_url = (
                f"https://{service_domain}"
                f"-abfallapp.regioit.de/"
                f"abfall-app-{service_domain}/rest"
            )
            self._service_url_fallback = (
                f"https://abfallapp.regioit.de/abfall-app-{service_domain}/rest"
            )
        self._session = requests.Session()

    def _fetch(self, path, params=None):
        try:
            r = self._session.get(
                f"{self._service_url}/{path}", params=params, timeout=DEFAULT_TIMEOUT
            )
        except requests.exceptions.ConnectionError:
            self._service_url = self._service_url_fallback
            r = self._session.get(
                f"{self._service_url}/{path}", params=params, timeout=DEFAULT_TIMEOUT
            )
        r.encoding = "utf-8"  # requests doesn't guess the encoding correctly
        if r.status_code == 404:
            raise SourceArgumentNotFoundWithSuggestions(
                self._arguments["service"],
                self._service_domain,
                self._known_services,
            )
        r.raise_for_status()
        return r

    def _fetch_json(self, path, params=None):
        return self._fetch(path, params=params).json()

    def get_cities(self):
        """Return all cities of service domain."""
        cities = self._fetch_json("orte")
        return {city["id"]: city["name"] for city in cities}

    def get_city_id(self, city):
        """Return id for given city string."""
        cities = self.get_cities()
        city_id = self._find_in_inverted_dict(cities, city)
        if not city_id:
            # NOTE: the "argument" passed to SourceArgumentNotFoundWithSuggestions
            # must match the corresponding Source.__init__ keyword exactly
            # (e.g. "ort"), not some other internal name. The config flow
            # UI matches errors/suggestions back to the form field by this
            # name; a mismatch means the UI silently fails to show any error
            # or suggestion to the user (see issue #4426).
            raise SourceArgumentNotFoundWithSuggestions(
                self._arguments["city"], city, list(cities.values())
            )
        return city_id

    def get_streets(self, city_id):
        """Return all streets of a city."""
        streets = self._fetch_json(f"orte/{city_id}/strassen")
        return {street["id"]: street["name"] for street in streets}

    def get_street_ids(self, city_id, street):
        """Return ids for given street string.

        may return multiple on change of id (may occur on year change)
        """
        streets = self.get_streets(city_id)
        if len(streets) == 1:
            return list(streets.keys())
        if street is None:
            # NOTE: the "argument" must match the Source.__init__ keyword
            # exactly, see comment in get_city_id above.
            raise SourceArgumentRequiredWithSuggestions(
                self._arguments["street"],
                "street is required of this city",
                list(streets.values()),
            )
        matches = [id for id, name in streets.items() if name == street]
        if len(matches) == 0:
            matches = [
                id
                for id, name in streets.items()
                if name.casefold() == street.casefold()
            ]
        if len(matches) == 0:
            raise SourceArgumentNotFoundWithSuggestions(
                self._arguments["street"], street, list(streets.values())
            )
        return matches

    def get_house_numbers(self, street_id):
        """Return all house numbers of a street."""
        house_numbers = self._fetch_json(f"strassen/{street_id}")
        result = {}
        for hausNr in house_numbers.get("hausNrList", {}):
            # {"id":5985445,"name":"Adalbert-Stifter-Straße","hausNrList":[{"id":5985446,"nr":"1"},
            result[hausNr["id"]] = hausNr["nr"]
        return result

    def get_house_number_id(self, street_id, house_number):
        """Return id for given house number string."""
        house_numbers = self.get_house_numbers(street_id)
        if len(house_numbers) == 0:
            return None
        if len(house_numbers) == 1:
            return next(iter(house_numbers.keys()))
        if house_number is None:
            # NOTE: the "argument" must match the Source.__init__ keyword
            # exactly, see comment in get_city_id above.
            raise SourceArgumentRequiredWithSuggestions(
                self._arguments["house_number"],
                "house number is required for this street",
                list(house_numbers.values()),
            )
        house_number_id = self._find_in_inverted_dict(house_numbers, house_number)
        if house_number_id is None:
            raise SourceArgumentNotFoundWithSuggestions(
                self._arguments["house_number"],
                house_number,
                list(house_numbers.values()),
            )

        return house_number_id

    def get_waste_types(self):
        waste_types = self._fetch_json("fraktionen")
        return {waste_type["id"]: waste_type["name"] for waste_type in waste_types}

    def _find_in_inverted_dict(self, mydict, value):
        """Look ``value`` up by name: an exact match first, then ignoring case."""
        inverted_dict = {v: k for k, v in mydict.items()}
        if value in inverted_dict:
            return inverted_dict[value]
        if not isinstance(value, str):
            return None
        folded = {str(v).casefold(): k for k, v in mydict.items()}
        return folded.get(value.casefold())


# --------------------------------------------------------------------------- #
# Pipeline components (BaseSource architecture)
#
# regio iT / Abfallnavi resolves a place across several requests (city -> id,
# street -> id, house -> id) before fetching the date feed, and the date feed
# only carries a ``fraktionId`` that has to be decoded against a separate
# ``fraktionen`` reference list. The split:
#
#     retrieve = AbfallnaviRetriever(service="service", city="city", ...)
#     parse    = AbfallnaviParser()
#
# AbfallnaviRetriever performs the multi-request acquisition and returns the two
# *raw* payloads it gathered, bundled: the ``termine`` feed and the ``fraktionen``
# reference map. AbfallnaviParser does no I/O — it cross-references the two into
# ``(date, label)`` rows. Acquisition (many requests) and interpretation stay
# separate; a plain ICSTransformer then maps each label onto a canonical type.
# --------------------------------------------------------------------------- #


class AbfallnaviRetriever(RetrieverFunc):
    """Resolve the place and return the raw ``termine`` feed + ``fraktionen`` map.

    Args are the ``source.params`` field names holding the regio iT service id,
    the city, the street and (optionally) the house number. A source bound to
    one service (a provider's own app) pins it with ``service_id`` instead, and
    then need not declare a service field at all.
    """

    def __init__(
        self,
        service: str = "service",
        city: str = "city",
        street: str = "street",
        house_number: str = "house_number",
        *,
        service_id: str | None = None,
    ):
        self.service = service
        self.city = city
        self.street = street
        self.house_number = house_number
        self.service_id = service_id

    def __call__(self, source: "BaseSource") -> dict[str, Any]:
        params = source.params
        # Valid service ids come from the source's own REGIONS (the registry
        # lives in the source); passed in so the client can suggest them on a
        # bad service id without this module holding a provider list. Resolved
        # via the class (REGIONS may be a staticmethod, a plain function, or a
        # list) so instance access does not bind ``self``.
        regions: Any = getattr(type(source), "REGIONS", [])
        if callable(regions):
            regions = regions()
        known_services = [r.params.get(self.service) for r in regions]
        client = AbfallnaviDe(
            self.service_id or params[self.service],
            known_services=known_services,
            arguments={
                "service": self.service,
                "city": self.city,
                "street": self.street,
                "house_number": self.house_number,
            },
        )

        city_id = client.get_city_id(params.get(self.city))
        street_ids = client.get_street_ids(city_id, params.get(self.street))
        fraktionen = client.get_waste_types()

        termine: list[dict] = []
        not_found_errors: list[SourceArgumentNotFoundWithSuggestions] = []
        for street_id in street_ids:
            try:
                house_number_id = client.get_house_number_id(
                    street_id, params.get(self.house_number)
                )
            except SourceArgumentNotFoundWithSuggestions as e:
                # Some providers split a single street name into multiple
                # entries covering different house-number ranges (e.g. by
                # city district; see Solingen "Katternberger Straße" in
                # issue #4701, where "Mitte" and "Burg-Höhscheid" share the
                # same street name but cover disjoint house numbers). If the
                # requested house number isn't part of this particular
                # split, skip it and keep trying the other matches instead
                # of aborting the whole fetch.
                if len(street_ids) > 1:
                    not_found_errors.append(e)
                    continue
                raise
            if house_number_id is not None:
                target, object_id = "hausnummern", house_number_id
            else:
                target, object_id = "strassen", street_id
            args = [("fraktion", fraktion_id) for fraktion_id in fraktionen]
            termine += client._fetch_json(f"{target}/{object_id}/termine", params=args)

        if not termine and not_found_errors:
            # None of the split street entries contained the requested house
            # number: raise with the combined suggestions from all of them.
            suggestions: list = []
            for err in not_found_errors:
                for s in err.suggestions:
                    if s not in suggestions:
                        suggestions.append(s)
            raise SourceArgumentNotFoundWithSuggestions(
                self.house_number, params.get(self.house_number), suggestions
            )

        return {"termine": termine, "fraktionen": fraktionen}


class AbfallnaviParser(Parser["list[tuple[date, str]]"]):
    """Decode the raw ``termine`` feed into ``(date, label)`` rows.

    Cross-references each entry's ``fraktionId`` against the ``fraktionen``
    reference map gathered by the retriever. Does no I/O, so it runs standalone
    against a cached ``{"termine": ..., "fraktionen": ...}`` fixture.
    """

    def __call__(
        self, raw: dict[str, Any], source: "BaseSource | None" = None
    ) -> list[tuple[date, str]]:
        from waste_collection_schedule import response_shape

        response_shape.expect(
            isinstance(raw, dict) and "termine" in raw and "fraktionen" in raw,
            source_name=response_shape.source_name(source),
            detail="Abfallnavi response missing 'termine'/'fraktionen'",
            raw=raw,
        )
        fraktionen = raw["fraktionen"]
        rows: list[tuple[date, str]] = []
        for entry in raw["termine"]:
            collection_date = datetime.strptime(entry["datum"], "%Y-%m-%d").date()
            label = fraktionen.get(entry["bezirk"]["fraktionId"], "")
            rows.append((collection_date, label))
        return rows
