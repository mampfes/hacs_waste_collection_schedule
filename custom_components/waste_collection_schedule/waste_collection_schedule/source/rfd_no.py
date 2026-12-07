import datetime
import re

import requests
from bs4 import BeautifulSoup
from waste_collection_schedule import Collection, Icons
from waste_collection_schedule.exceptions import (
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)

TITLE = "Renovasjonsselskapet for Drammensregionen IKS (RfD)"
DESCRIPTION = "Source for RfD waste collection schedules"
URL = "https://www.rfd.no"
COUNTRY = "no"

TEST_CASES = {
    "Bragernes Torg 13": {
        "address": "Bragernes Torg 13, Drammen",
    }
}

API_URL = "https://www.rfd.no/_/service/com.enonic.app.rfd"
WEBSITE_URL = "https://www.rfd.no/avfallshenting"
SEARCH_URL = f"{WEBSITE_URL}/_/service/com.enonic.app.rfd/collectionDaySearch"
DEFAULT_DAYS = 114
REQUEST_TIMEOUT = 30

FRACTION_MAP = {
    1: "Mat- og restavfall",
    2: "Papiravfall",
    4: "Glass- og metallemballasje",
    5: "Hageavfall",
    7: "Plastemballasje",
    11: "Mat- og restavfall",
}

# Fraction names on the rfd.no schedule page. Residual waste (Restavfall) and
# food waste (Matavfall) are listed separately there and follow different
# schedules, so they are kept apart. The other names are mapped to the names
# used for the pickupDays API so sensors keep working whichever path answers.
WEBSITE_FRACTION_MAP = {
    "Restavfall": "Restavfall",
    "Matavfall": "Matavfall",
    "Papiravfall": "Papiravfall",
    "Glass/metall": "Glass- og metallemballasje",
    "Hageavfall": "Hageavfall",
    "Plastemballasje": "Plastemballasje",
}

MONTHS = {
    "januar": 1,
    "februar": 2,
    "mars": 3,
    "april": 4,
    "mai": 5,
    "juni": 6,
    "juli": 7,
    "august": 8,
    "september": 9,
    "oktober": 10,
    "november": 11,
    "desember": 12,
}

ICON_MAP = {
    "Mat- og restavfall": Icons.GENERAL_WASTE,
    "Restavfall": Icons.GENERAL_WASTE,
    "Matavfall": Icons.ORGANIC,
    "Papiravfall": Icons.PAPER,
    "Glass- og metallemballasje": Icons.GLASS,
    "Hageavfall": Icons.GARDEN,
    "Plastemballasje": Icons.PLASTIC_PACKAGING,
}

HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": (
        "Search for your address at rfd.no/avfallshenting. Use the address exactly "
        "as shown in the result list, for example 'Bragernes Torg 13, Drammen'."
    )
}

PARAM_DESCRIPTIONS = {
    "en": {
        "address": "Address as shown in the RfD address search results.",
    }
}

PARAM_TRANSLATIONS = {
    "en": {
        "address": "Address",
    }
}


def _normalize(value: str) -> str:
    return "".join(value.casefold().replace(".", "").replace(",", "").split())


def _house_number(value: str) -> tuple[str, str]:
    """Split '7', '14A', '39 A og B' or '9, Idrettshall' into number and letter."""
    match = re.match(r"\s*(\d+)\s*([a-zæøå]?)(?![a-zæøå])", value.casefold())
    return (match.group(1), match.group(2)) if match else ("", "")


def _address_forms(address: dict) -> set[str]:
    """Return the normalized spellings accepted for an address result."""
    street = (
        f"{address.get('GateNavn', '')} "
        f"{address.get('AdresseHusNummer', '')}{address.get('AdresseBokstav') or ''}"
    )
    forms = {address.get("Text", "")}
    for place in (
        address.get("KommuneNavn"),
        f"{address.get('PostNummer', '')} {address.get('PostSted', '')}",
    ):
        if place and street.strip():
            forms.add(f"{street}, {place}")
    return {_normalize(form) for form in forms if form}


def _parse_address(value: str) -> dict:
    """Parse an RfD address label into the fields used by the website path."""
    match = re.match(
        r"\s*(.+?)\s+(\d+)(?:\s*([a-zæøå](?:\s+og\s+[a-zæøå])*))?"
        r"\s*(?:,\s*(.*))?$",
        value,
        re.IGNORECASE,
    )
    if match is None:
        return {}
    place = match.group(4) or ""
    postcode = re.search(r"\b\d{4}\b", place)
    return {
        "GateNavn": match.group(1),
        "AdresseHusNummer": match.group(2),
        "AdresseBokstav": match.group(3),
        "PostNummer": postcode.group(0) if postcode else None,
        "Sted": re.sub(r"\b\d{4}\b", "", place).strip(),
        "SammensattHusnummer": bool(
            match.group(3) and re.search(r"\bog\b", match.group(3), re.IGNORECASE)
        ),
    }


class Source:
    def __init__(self, address: str):
        self._address = address

    def fetch(self) -> list[Collection]:
        try:
            address = self._lookup_address()
        except requests.HTTPError as err:
            # addressLookup has returned HTTP 500 since December 2026, while the
            # website search still works.
            parsed = _parse_address(self._address)
            if err.response is None or err.response.status_code < 500 or not parsed:
                raise
            return self._fetch_from_website(parsed, strict_address=True)
        args = {
            "address": address["Text"],
            "postCode": address["PostNummer"],
            "region_id": address["KommuneNummer"],
            "street_code": address["GateId"],
            "street": address["GateNavn"],
            "house_number": address["AdresseHusNummer"],
            "days": DEFAULT_DAYS,
        }
        if address.get("AdresseBokstav"):
            args["address_letter"] = address["AdresseBokstav"]

        response = requests.get(
            f"{API_URL}/pickupDays", params=args, timeout=REQUEST_TIMEOUT
        )
        response.raise_for_status()
        data = response.json()

        if data.get("message"):
            raise SourceArgumentNotFound("address", self._address, data["message"])

        fetch_days = data.get("fetchDays", [])
        if not fetch_days:
            # The pickupDays API has returned no days for any address since
            # autumn 2026, while the schedule page on rfd.no still lists them.
            return self._fetch_from_website(address)

        entries = []
        for item in fetch_days:
            fraction_id = item.get("fraksjonId")
            waste_type = FRACTION_MAP.get(fraction_id)
            if waste_type is None:
                continue

            for date_value in item.get("tommedatoer", []):
                date = datetime.datetime.fromisoformat(date_value).date()
                entries.append(
                    Collection(
                        date=date,
                        t=waste_type,
                        icon=ICON_MAP.get(waste_type),
                    )
                )

        if not entries:
            raise SourceArgumentNotFound(
                "address", self._address, "No supported collection types found"
            )

        return entries

    def _lookup_address(self) -> dict:
        response = requests.get(
            f"{API_URL}/addressLookup",
            params={"address": self._address, "size": 10, "source": "pickup"},
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        addresses = response.json().get("addresses", [])

        if not addresses:
            raise SourceArgumentNotFoundWithSuggestions("address", self._address, [])

        if len(addresses) == 1:
            return addresses[0]

        address_normalized = _normalize(self._address)
        exact_matches = [
            address
            for address in addresses
            if address_normalized in _address_forms(address)
        ]

        if len(exact_matches) == 1:
            return exact_matches[0]

        suggestions = [address["Text"] for address in addresses if address.get("Text")]
        if exact_matches:
            suggestions = [
                address["Text"] for address in exact_matches if address.get("Text")
            ]

        raise SourceArgAmbiguousWithSuggestions(
            "address",
            self._address,
            suggestions,
        )

    def _fetch_from_website(
        self, address: dict, *, strict_address: bool = False
    ) -> list[Collection]:
        number = str(address["AdresseHusNummer"])
        letter = (address.get("AdresseBokstav") or "").casefold()
        response = requests.get(
            SEARCH_URL,
            params={"q": f"{address['GateNavn']} {number}{letter}"},
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        postcode = address.get("PostNummer")
        place = _normalize(address.get("Sted") or "")
        suggestions = [
            suggestion
            for suggestion in response.json().get("suggestions", [])
            if (not postcode or suggestion.get("postalCode") == postcode)
            and _normalize(suggestion.get("street", ""))
            == _normalize(address["GateNavn"])
            and _house_number(suggestion.get("number", ""))[0] == number
        ]
        if not postcode and place:
            matching_place = [
                s for s in suggestions if _normalize(s.get("city", "")) == place
            ]
            if strict_address and not matching_place:
                raise SourceArgumentNotFoundWithSuggestions(
                    "address", self._address, [c["label"] for c in suggestions]
                )
            suggestions = matching_place or suggestions
        exact = [
            suggestion
            for suggestion in suggestions
            if (
                _normalize(suggestion["number"])
                == _normalize(f"{number} {address['AdresseBokstav']}")
                if strict_address and address.get("SammensattHusnummer")
                else _house_number(suggestion["number"])[1] == letter
            )
        ]
        if strict_address and letter and not exact:
            raise SourceArgumentNotFoundWithSuggestions(
                "address", self._address, [c["label"] for c in suggestions]
            )
        candidates = exact or suggestions
        if not candidates:
            raise SourceArgumentNotFound(
                "address", self._address, "No collection schedule found"
            )
        if (
            strict_address
            and len(
                {
                    (
                        _normalize(c.get("number", "")),
                        c.get("postalCode"),
                    )
                    for c in candidates
                }
            )
            > 1
        ):
            raise SourceArgAmbiguousWithSuggestions(
                "address", self._address, [c["label"] for c in candidates]
            )
        if not strict_address and len({c.get("postalCode") for c in candidates}) > 1:
            raise SourceArgAmbiguousWithSuggestions(
                "address", self._address, [c["label"] for c in candidates]
            )

        response = requests.get(
            f"{WEBSITE_URL}{candidates[0]['url']}&utskrift=1",
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")

        entries = []
        seen = set()
        for pickup_list in soup.select("ul.navigationlist--pickup"):
            title = pickup_list.select_one("li.navigationlist__item--title")
            if title is None:
                continue
            name = title.get_text(strip=True)
            waste_type = WEBSITE_FRACTION_MAP.get(name, name)
            for item in pickup_list.select("li.navigationlist__item--pickup"):
                match = re.search(
                    r"(\d{1,2})\.\s*([a-zæøå]+)\s+(\d{4})", item.get_text().casefold()
                )
                if match is None or match.group(2) not in MONTHS:
                    continue
                date = datetime.date(
                    int(match.group(3)), MONTHS[match.group(2)], int(match.group(1))
                )
                if (date, waste_type) in seen:
                    continue
                seen.add((date, waste_type))
                entries.append(
                    Collection(date=date, t=waste_type, icon=ICON_MAP.get(waste_type))
                )

        if not entries:
            raise SourceArgumentNotFound(
                "address", self._address, "No collection schedule found"
            )

        return entries
