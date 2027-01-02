import datetime
from typing import TYPE_CHECKING

from bs4 import BeautifulSoup
from curl_cffi import requests
from curl_cffi.requests.exceptions import HTTPError

from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.retrievers import RetrieverFunc
from waste_collection_schedule.service.ICS import ICS

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource


def _mojibake(term: str) -> str:
    """Re-encode a term to work around a server-side double UTF-8 decode.

    Some Sitepark installations (e.g. hilchenbach.de) mis-decode the
    ``term`` query parameter, so a correctly UTF-8-encoded term containing
    umlauts or "ß" never matches (e.g. "Am Bühl" or "Dammstraße" return no
    results at all). Re-encoding the term as UTF-8 bytes and decoding those
    bytes as Latin-1 reproduces the same mis-decoding the server applies,
    which cancels it out and lets the match succeed. Other installations
    (e.g. ab-peine.de) decode correctly already and this would break them,
    so it is only tried as a fallback, not applied unconditionally.
    """
    return term.encode("utf-8").decode("latin-1")


def _shorten(term: str) -> str:
    """Cut a search term at the first "(", "," or double space.

    "Am alten Gymnasium (Neuruppin)" becomes "Am alten Gymnasium": the street
    part of a "Street (Place)" label, which is what the autocomplete endpoint
    matches on.
    """
    short = term
    for sep in ("(", ",", "  "):
        short = short.split(sep)[0]
    return short.strip()


def _place_of(label: str) -> tuple[str, str]:
    """Split "Street (Place)" into street and place.

    The place is the trailing, balanced pair of parentheses, so nested ones
    ("Street (Neustadt (Dosse))") stay intact. It is empty when the label does
    not end in parentheses.
    """
    text = label.strip()
    depth = 0
    for index in range(len(text) - 1, -1, -1):
        if text[index] == ")":
            depth += 1
        elif text[index] == "(":
            depth -= 1
        if depth == 0:
            if index == len(text) - 1:
                break
            return text[:index].strip(), text[index + 1 : -1].strip()
    return text, ""


def match_icon(waste_type: str, icon_map: dict):
    """Return the first icon whose key is contained in the waste type.

    The Sitepark feeds often append a rhythm suffix to the waste type
    (e.g. "Restmülltonne 14-täglichen Rhythmus"), so a substring match is
    used instead of an exact lookup.
    """
    lowered = waste_type.lower()
    for key, icon in icon_map.items():
        if key.lower() in lowered:
            return icon
    return None


class SiteparkIES:
    """Shared client for the Sitepark IES / abto waste-calendar platform.

    A number of German municipalities run the same Sitepark "iKISS" CMS with
    the abto waste module. They all share two endpoints:

    * ``/output/autocomplete.php?out=json&type=abto&select=2&term=<street>``
      returns ``[[pois, "Street (Place)"], ...]`` for a street search. Some
      installations require a ``refid`` (district/municipality id); others
      return all streets across the district when none is given and
      disambiguate by the "(Place)" suffix.
    * ``/output/options.php?ModID=48&call=ical&pois=<pois>`` returns an ICS
      calendar for the resolved point of interest.

    Every request must send a ``Referer`` header pointing at the base domain,
    otherwise the server answers ``403``.
    """

    def __init__(
        self,
        base_url: str,
        *,
        refid: str | None = None,
        download_params: dict | None = None,
        ics: ICS | None = None,
        places_page_url: str | None = None,
        places_value_prefix: str | None = None,
    ):
        self._base_url = base_url.rstrip("/")
        self._refid = refid
        self._download_params = download_params or {}
        self._ics = ics or ICS()
        self._places_page_url = places_page_url
        self._places_value_prefix = places_value_prefix
        self._session = requests.Session(impersonate="chrome")

    @property
    def _headers(self) -> dict:
        return {
            "Referer": self._base_url + "/",
            "X-Requested-With": "XMLHttpRequest",
        }

    def autocomplete(self, term: str | None, refid: str | None = None) -> list[list]:
        """Query the abto autocomplete endpoint and return ``[[pois, label], ...]``."""
        params = {
            "out": "json",
            "type": "abto",
            "select": "2",
            "term": term or "",
        }
        rid = refid if refid is not None else self._refid
        if rid is not None:
            params["refid"] = rid

        r = self._session.get(
            f"{self._base_url}/output/autocomplete.php",
            params=params,
            headers=self._headers,
            timeout=30,
        )
        r.raise_for_status()
        # The endpoint answers JSON ``null`` (instead of ``[]``) for some
        # searches, e.g. terms with parentheses or when a refid is required.
        data = r.json()
        return data if isinstance(data, list) else []

    def street_choices(self, refid: str | None = None) -> list[str]:
        """Return every street label ("Street (Place)") the installation knows.

        Uses the same autocomplete endpoint as the lookup, with an empty term,
        which most installations answer with the complete list. The labels are
        exactly what :meth:`get_pois` matches on, so a picked label resolves
        back to a single pois. Installations that need a dynamic refid answer
        an empty term with nothing (``[]``) and are not covered.

        Places without a street list are missing from that answer. With a
        ``places_page_url`` they are added as "Place (Place)".
        """
        labels = {str(item[1]).strip() for item in self.autocomplete("", refid=refid)}
        if self._places_page_url is not None:
            listed = {_place_of(label)[1] for label in labels}
            places = self.place_options(
                self._places_page_url, self._places_value_prefix
            )
            labels |= {f"{name} ({name})" for name in places if name not in listed}
        return sorted(label for label in labels if label)

    def resolve_refid(
        self,
        ort: str,
        page_url: str,
        value_prefix: str | None = None,
    ) -> str:
        """Resolve an "Ort" to its refid via the ``sf_locid`` dropdown on a page."""
        options = self.place_options(page_url, value_prefix)

        # exact match first, then case-insensitive containment
        if ort in options:
            return options[ort]
        for name, value in options.items():
            if ort.lower() in name.lower():
                return value

        raise SourceArgumentNotFoundWithSuggestions("ort", ort, list(options.keys()))

    def place_options(
        self, page_url: str, value_prefix: str | None = None
    ) -> dict[str, str]:
        """Return ``{place name: refid}`` from the ``sf_locid`` dropdown."""
        r = self._session.get(
            page_url, headers={"Referer": self._base_url + "/"}, timeout=30
        )
        r.raise_for_status()

        soup = BeautifulSoup(r.text, "html.parser")
        select = soup.find("select", id="sf_locid")
        options: dict = {}
        if select is not None:
            for option in select.find_all("option"):
                value = str(option.get("value") or "").strip()
                name = option.get_text(strip=True)
                if not value or not name:
                    continue
                if value_prefix is not None and not value.startswith(value_prefix):
                    continue
                options[name] = value
        return options

    def _streetless_pois(
        self, strasse: str, ort: str | None, candidates: list[list]
    ) -> str | None:
        """Resolve a place that has no street list to its pois.

        Such a place never shows up in the district-wide autocomplete. Asked
        with its own refid, the endpoint answers any term with a single
        "Place - alle Straßen" entry.
        """
        if self._places_page_url is None:
            return None

        street, place = _place_of(strasse)
        if ort:
            if place and place.lower() != ort.lower():
                return None
            names = [ort]
        else:
            # A real street of that name takes precedence over the place.
            if not place and any(
                _place_of(item[1])[0].lower() == street.lower() for item in candidates
            ):
                return None
            # The whole input first: "Goldbeck (Neustadt)" is a place name.
            names = [strasse.strip(), place]
        wanted = [name.lower() for name in names if name]

        # Places listed by the district-wide search have streets of their own.
        if any(_place_of(item[1])[1].lower() in wanted for item in candidates):
            return None

        places = {
            name.lower(): refid
            for name, refid in self.place_options(
                self._places_page_url, self._places_value_prefix
            ).items()
        }
        for name in wanted:
            if name in places:
                results = self.autocomplete("", refid=places[name])
                if len(results) == 1 and "alle Straßen" in results[0][1]:
                    return results[0][0]
        return None

    def get_pois(
        self,
        strasse: str | None = None,
        ort: str | None = None,
        refid: str | None = None,
    ) -> str:
        """Resolve a street (and optional place) to a single pois id."""
        results = self._query(strasse, refid=refid)

        candidates = results
        if strasse:
            filtered = [item for item in results if strasse.lower() in item[1].lower()]
            if filtered:
                candidates = filtered
        if ort:
            # An "ort" that matches nothing must not silently fall back to a
            # same-named street elsewhere.
            candidates = [item for item in candidates if ort.lower() in item[1].lower()]

        wanted = (strasse or "").strip().lower()
        if strasse and not any(
            item[1].strip().lower() == wanted for item in candidates
        ):
            pois = self._streetless_pois(strasse, ort, candidates)
            if pois:
                return pois

            # The shortened search term drops the "(Place)" the user gave, so
            # a same-named street elsewhere must not be accepted in its place.
            place = _place_of(strasse)[1].lower()
            if place and not any(wanted in item[1].lower() for item in candidates):
                labelled = [item for item in candidates if "(" in item[1]]
                matching = [
                    item
                    for item in labelled
                    if place in item[1].partition("(")[2].lower()
                ]
                if labelled:
                    candidates = matching

        if not candidates:
            # Re-query without a term to build a helpful suggestion list.
            suggestions = self.street_choices(refid=refid)
            raise SourceArgumentNotFoundWithSuggestions(
                "strasse", strasse or "", suggestions or [item[1] for item in results]
            )

        if len(candidates) > 1:
            # Prefer an exact match on the full label ("Street (Place)", as
            # offered by the config-flow dropdown). A plain substring match
            # also catches e.g. "Straße nach Gühlen (Lindow (Mark))" for
            # "Gühlen (Lindow (Mark))".
            exact_label = [
                item for item in candidates if item[1].strip().lower() == wanted
            ]
            if len(exact_label) == 1:
                return exact_label[0][0]
            # Then an exact match on the street part (the bit before " (Place)").
            exact = [
                item
                for item in candidates
                if item[1].split(" (")[0].strip().lower() == wanted
            ]
            if len(exact) == 1:
                return exact[0][0]
            raise SourceArgAmbiguousWithSuggestions(
                "strasse", strasse or "", [item[1] for item in candidates]
            )

        return candidates[0][0]

    def _query(self, term: str | None, refid: str | None) -> list[list]:
        """Autocomplete with fallbacks for terms the endpoint cannot match.

        The abto endpoint returns an empty result for some inputs: umlauts
        or "ß" on installations affected by the double-decode bug (see
        ``_mojibake``), or a trailing space, parentheses or a comma on any
        installation. When that happens, retry with a more tolerant form of
        the term and let the caller filter the (broader) result set locally.

        Some installations (e.g. ostprignitz-ruppin.de) answer a full
        "Street (Place)" label with HTTP 403 instead of an empty result. That
        is retried with the shortened term too, but only when shortening
        changes the term, so a genuine error for a plain street name is still
        raised.
        """
        try:
            results = self.autocomplete(term, refid=refid)
        except HTTPError:
            short = _shorten(term or "")
            if not short or short == term:
                raise
            return self._query(short, refid=refid)
        if results or not term:
            return results

        if not term.isascii():
            results = self.autocomplete(_mojibake(term), refid=refid)
            if results:
                return results

        short = _shorten(term)
        if short and short != term:
            results = self.autocomplete(short, refid=refid)
        return results

    def fetch_ics_response(self, pois: str):
        """Download the raw ICS calendar response for a pois id.

        Split out from :meth:`fetch_ics` so the retrieve and parse steps stay
        separate: a pipeline source's ``retrieve`` delegates to this and hands
        the raw response to the shared ``parsers.IcsParser``. Legacy callers keep
        using :meth:`fetch_ics`, which parses the same response.
        """
        params = {"ModID": "48", "call": "ical", "pois": pois}
        params.update(self._download_params)

        r = self._session.get(
            f"{self._base_url}/output/options.php",
            params=params,
            headers={"Referer": self._base_url + "/"},
            timeout=30,
        )
        r.raise_for_status()
        return r

    def fetch_ics(self, pois: str) -> list[tuple[datetime.date, str]]:
        """Download and parse the ICS calendar for a pois id."""
        return self._ics.convert(self.fetch_ics_response(pois).text)

    def fetch(
        self,
        strasse: str | None = None,
        ort: str | None = None,
        pois: str | None = None,
        refid: str | None = None,
    ) -> list[tuple[datetime.date, str]]:
        """Resolve the pois (unless given directly) and return parsed dates."""
        if not pois:
            pois = self.get_pois(strasse=strasse, ort=ort, refid=refid)
        return self.fetch_ics(pois)


class SiteparkIESRetriever(RetrieverFunc):
    """Resolve the address to a pois and return the raw ICS response.

    The pipeline retrieve step for Sitepark IES sources. It runs the shared
    client's autocomplete/pois lookup (including its typed ``SourceArgument*``
    exceptions on a bad or ambiguous street) and returns the raw ICS response
    for ``parsers.IcsParser`` to convert. A source built on this needs no
    ``retrieve`` override and no hand-rolled request params.

    Two flavours of installation are supported:

    * The common one, where the refid is static (a construction-time ``refid``,
      or none at all) and the Ort, when the user gives one, narrows the
      autocomplete labels ("Street (Place)") locally.
    * Installations that require a *dynamic* per-request refid, where the Ort
      is a ``<select id="sf_locid">`` dropdown on the calendar page rather than
      a label suffix (e.g. landkreis-wittmund.de). Set ``refid_page_url`` and
      the Ort is resolved to its refid against that page first, then used for
      the street lookup. Because the Ort has already selected the district, it
      is not applied a second time as a label filter.

    Args:
        base_url: The municipality's Sitepark base URL.
        refid: Optional static district/municipality id for the autocomplete
            endpoint.
        refid_page_url: Optional page carrying the ``sf_locid`` dropdown. When
            set, the Ort is resolved to a refid there on every request instead
            of using ``refid``.
        refid_value_prefix: Optional prefix an ``sf_locid`` option value must
            start with to be considered (installations that mix other ids into
            the same dropdown).
        download_params: Extra query params for the ICS download (e.g. kat/alarm).
        strasse: The ``source.params`` field holding the street.
        ort: The ``source.params`` field holding the place/Ortsteil.
        pois: Optional ``source.params`` field holding a pois id supplied
            directly by the user (some municipalities print it on the
            household's collection card). When that field carries a value the
            address lookup is skipped entirely and the id is downloaded as
            given. Leave unset on an installation that does not publish the id.
        places_page_url: Optional page carrying the ``sf_locid`` dropdown, for
            installations whose district-wide search omits places without a
            street list. Those places are then offered and resolved too.
        places_value_prefix: Like ``refid_value_prefix``, for that dropdown.
    """

    def __init__(
        self,
        base_url: str,
        *,
        refid: str | None = None,
        refid_page_url: str | None = None,
        refid_value_prefix: str | None = None,
        download_params: dict | None = None,
        strasse: str = "strasse",
        ort: str = "ort",
        pois: str | None = None,
        places_page_url: str | None = None,
        places_value_prefix: str | None = None,
    ):
        self._base_url = base_url
        self._refid = refid
        self._refid_page_url = refid_page_url
        self._refid_value_prefix = refid_value_prefix
        self._download_params = download_params
        self._strasse = strasse
        self._ort = ort
        self._pois = pois
        self._places_page_url = places_page_url
        self._places_value_prefix = places_value_prefix

    def street_choices(self) -> list[str]:
        """Street labels for a config-flow dropdown (see ``SiteparkIES``).

        Runs before any ``Source`` exists, so it only uses the construction-time
        ``refid`` and needs no source params.
        """
        client = SiteparkIES(
            self._base_url,
            refid=self._refid,
            places_page_url=self._places_page_url,
            places_value_prefix=self._places_value_prefix,
        )
        return client.street_choices()

    def __call__(self, source: "BaseSource"):
        client = SiteparkIES(
            self._base_url,
            refid=self._refid,
            download_params=self._download_params,
            places_page_url=self._places_page_url,
            places_value_prefix=self._places_value_prefix,
        )
        if self._pois is not None:
            given = source.params.get(self._pois)
            if given:
                return client.fetch_ics_response(given)
        ort = source.params.get(self._ort)
        refid = None
        if self._refid_page_url is not None and ort:
            # Only resolve a refid when an Ort was actually given: an
            # installation whose Ort is optional (a default district applies
            # when it's omitted) has no dropdown value to resolve without one,
            # and should fall through to the static/no-refid lookup below
            # exactly as it did before refid_page_url was configured.
            refid = client.resolve_refid(
                ort, self._refid_page_url, self._refid_value_prefix
            )
            # The Ort picked the district; the labels behind that refid do not
            # repeat it, so filtering on it again would drop every candidate.
            ort = None
        pois = client.get_pois(
            strasse=source.params.get(self._strasse),
            ort=ort,
            refid=refid,
        )
        return client.fetch_ics_response(pois)
