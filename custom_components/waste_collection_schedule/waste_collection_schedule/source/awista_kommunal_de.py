import json
import re
from collections.abc import Iterator
from typing import Literal

from curl_cffi import requests
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequired,
)

from ..service.ICS import ICS

TITLE = "AWISTA Kommunal GmbH (Düsseldorf)"
DESCRIPTION = "Source for AWISTA Kommunal GmbH, Düsseldorf, Germany."
URL = "https://www.awista-kommunal.de/abfallkalender"
COUNTRY = "de"

TEST_CASES = {
    "Merkurstraße 45": {"street": "Merkurstraße", "house_number": "45"},
    "Freiligrathstraße 19": {"street": "Freiligrathstraße", "house_number": "19"},
    "Sommersstraße 9 (UUID)": {"uuid": "5d1c4832-fd49-4fa7-a4e3-60dbe116cbc0"},
}

HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": (
        "Provide your 'street' and 'house_number' as you would type them into the "
        "address search at https://www.awista-kommunal.de/abfallkalender. "
        "Alternatively, search for your address on that page and copy the UUID "
        "from the browser URL bar (e.g. "
        "https://www.awista-kommunal.de/abfallkalender/<uuid>) into the 'uuid' "
        "argument; if 'uuid' is given, the address arguments are ignored."
    ),
    "de": (
        "Geben Sie 'street' (Straße) und 'house_number' (Hausnummer) so an, wie Sie "
        "sie in die Adresssuche auf "
        "https://www.awista-kommunal.de/abfallkalender eingeben würden. "
        "Alternativ können Sie Ihre Adresse auf dieser Seite suchen und die UUID aus "
        "der Adresszeile des Browsers kopieren (z. B. "
        "https://www.awista-kommunal.de/abfallkalender/<uuid>) und als Argument "
        "'uuid' angeben; wird 'uuid' angegeben, werden die Adressargumente ignoriert."
    ),
}

PARAM_TRANSLATIONS = {
    "en": {
        "street": "Street",
        "house_number": "House number",
        "uuid": "UUID (optional)",
    },
    "de": {
        "street": "Straße",
        "house_number": "Hausnummer",
        "uuid": "UUID (optional)",
    },
}

PARAM_DESCRIPTIONS = {
    "en": {
        "street": "Street name, e.g. 'Merkurstraße'.",
        "house_number": "House number, e.g. '45'.",
        "uuid": "Pre-resolved address UUID. If set, the address lookup is skipped.",
    },
    "de": {
        "street": "Straßenname, z. B. 'Merkurstraße'.",
        "house_number": "Hausnummer, z. B. '45'.",
        "uuid": "Vorab aufgelöste Adress-UUID. Wenn gesetzt, entfällt die Adresssuche.",
    },
}

SOURCE_CODEOWNERS = ["@Zaunei"]

ICON_MAP = {
    "Restmüll": Icons.GENERAL_WASTE,
    "Bioabfall": Icons.BIO_KITCHEN,
    "Papier": Icons.PAPER,
    "Wertstoff": Icons.RECYCLING,
    "Wertstofftonne": Icons.RECYCLING,
}

DOMAIN = "https://www.awista-kommunal.de"
BASE_URL = f"{DOMAIN}/abfallkalender"

# The validated ``searchAddressAction`` id is shared across all instances of
# this module (i.e. all configured addresses), so subsequent fetches and
# reloaded instances do not re-scrape the page and its JS chunks.
_NEXT_ACTION_CACHE: str | None = None

# HTTP status codes indicating WAF challenges, rate limiting, or upstream
# outages rather than a stale Next.js action id or missing chunk.
_UPSTREAM_ERROR_STATUSES = (403, 429, 502, 503, 504)

# The site sits behind a Vercel bot protection that answers plain HTTP
# clients with a 429 challenge based on the TLS fingerprint. Impersonating
# Chrome (as done e.g. by the ics source's ``impersonate`` argument) passes
# the challenge.
IMPERSONATE: Literal["chrome"] = "chrome"


def _build_session() -> requests.Session:
    return requests.Session(impersonate=IMPERSONATE)


class Source:
    def __init__(
        self,
        street: str | None = None,
        house_number: str | None = None,
        uuid: str | None = None,
    ):
        self._street = street
        self._house_number = house_number
        self._uuid = uuid
        self._ics = ICS()

        if not uuid and not (street and house_number):
            raise SourceArgumentRequired(
                "street",
                "either 'uuid' or both 'street' and 'house_number' must be provided.",
            )

    def _iter_action_id_candidates(self, session: requests.Session) -> Iterator[str]:
        """Yield candidate Next.js server-action ids lazily from the page's JS chunks.

        The bundles contain several 40+ hex strings tagged ``searchAddressAction``
        (the current id plus stale ones from older builds), so we yield each
        candidate in turn and let the caller stop downloading further chunks as
        soon as a working id is found (keeping chunk downloads low so we do not
        trigger the site's HTTP 429 rate limiter).
        """
        page = session.get(BASE_URL, timeout=30)
        page.raise_for_status()

        # Chunks have lived under both `/_next/static/chunks/` and
        # `/_next/static/immutable/chunks/`, so accept any `.js` path below
        # `/_next/static/`. Script tags may carry a `?dpl=<deployment>` query
        # suffix, so allow (and discard) a trailing query string.
        chunk_paths = re.findall(
            r'src="(/_next/static/[^"?]+\.js)(?:\?[^"]*)?"', page.text
        )

        seen: set[str] = set()
        for path in dict.fromkeys(chunk_paths):
            try:
                chunk = session.get(DOMAIN + path, timeout=30)
                chunk.raise_for_status()
            except requests.RequestsError as exc:
                response = getattr(exc, "response", None)
                if (
                    response is not None
                    and response.status_code in _UPSTREAM_ERROR_STATUSES
                ):
                    raise
                continue

            for match in re.finditer(
                r'"([0-9a-f]{40,})"[\s\S]{0,120}?searchAddressAction', chunk.text
            ):
                candidate = match.group(1)
                if candidate not in seen:
                    seen.add(candidate)
                    yield candidate

    def _search_address(
        self, session: requests.Session, action: str, address: str
    ) -> dict | None:
        """Run the address search for one action id.

        Returns the parsed payload if ``action`` is honored by the live
        deployment, or ``None`` if the id is stale/invalid so the caller can
        fall through to the next candidate. Rate-limit and upstream-error
        responses are raised instead of being treated as stale ids.
        """
        response = session.post(
            BASE_URL,
            headers={
                "content-type": "text/plain;charset=UTF-8",
                "accept": "text/x-component",
                "next-action": action,
            },
            data=json.dumps([address]),
            timeout=30,
        )
        if response.status_code in _UPSTREAM_ERROR_STATUSES:
            response.raise_for_status()
        if response.status_code != 200:
            return None

        for line in response.text.splitlines():
            if line.startswith("1:"):
                return json.loads(line[2:])
        return None

    def _resolve_uuid(self, session: requests.Session) -> str:
        global _NEXT_ACTION_CACHE
        address = f"{self._street} {self._house_number}"

        payload: dict | None = None
        tried: set[str] = set()

        if _NEXT_ACTION_CACHE is not None:
            cached_action = _NEXT_ACTION_CACHE
            tried.add(cached_action)
            payload = self._search_address(session, cached_action, address)
            if payload is None:
                # Cached id was rejected; the deployment likely rotated it, so
                # invalidate and immediately re-scrape below.
                _NEXT_ACTION_CACHE = None

        if payload is None:
            for action in self._iter_action_id_candidates(session):
                if action in tried:
                    continue
                tried.add(action)
                payload = self._search_address(session, action, address)
                if payload is not None:
                    _NEXT_ACTION_CACHE = action
                    break

        if payload is None:
            raise RuntimeError(
                "Could not find a working searchAddressAction id at "
                f"{BASE_URL}; the site layout may have changed."
            )

        items = payload.get("items") or []
        if not items and payload.get("addressIdForQuery"):
            return payload["addressIdForQuery"]

        if not items:
            raise SourceArgumentNotFoundWithSuggestions(
                "street",
                address,
                [],
            )

        return items[0]["id"]

    def fetch(self) -> list[Collection]:
        with _build_session() as session:
            uuid = self._uuid or self._resolve_uuid(session)

            response = session.get(f"{BASE_URL}/{uuid}/calendar.ics", timeout=30)
            response.raise_for_status()

        dates = self._ics.convert(response.text)

        entries: list[Collection] = []
        for d, summary in dates:
            # Summaries look like "Restmüll (Vollservice)"; strip the service-tier suffix.
            waste_type = summary.split(" (")[0].strip()
            icon = ICON_MAP.get(waste_type)
            entries.append(Collection(d, waste_type, icon=icon))

        return entries
