from datetime import date
from typing import Any

import requests
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentExceptionMultiple,
    SourceArgumentRequired,
)

TITLE = "AWV: Abfallwirtschaftszweckverband Ostthüringen"
DESCRIPTION = "Source for AWV Ostthüringen via the official AWV API."
URL = "https://awv-ot.de/"
COUNTRY = "de"
SOURCE_CODEOWNERS = ["@awv-ot"]

API_BASE_URL = "https://prod.api.awv-ot.de"

# TODO (AWV): Replace with the final registration URL for personal API keys
REGISTRATION_URL = "https://awv-ot.de/api-zugang"

TEST_CASES = {
    "Gera, Ebelingstraße 10": {
        "city": "Gera",
        "street": "Ebelingstraße",
        "hnr": "10",
        "api_key": "!secret awv_ot_de_api_key",
    },
    "Gera, Ebelingstraße 10/1": {
        "city": "Gera",
        "street": "Ebelingstraße",
        "hnr": "10/1",
        "api_key": "!secret awv_ot_de_api_key",
    },
}

HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": (
        f"Request your personal API key (Bearer token) at {REGISTRATION_URL}. "
        "Enter city, street and house number as shown in the AWV collection calendar."
    ),
    "de": (
        f"Beantragen Sie Ihren persönlichen API-Key (Bearer-Token) unter {REGISTRATION_URL}. "
        "Geben Sie Ort, Straße und Hausnummer wie in der AWV-Abfuhrterminauskunft an."
    ),
}

PARAM_TRANSLATIONS = {
    "de": {
        "city": "Ort",
        "street": "Straße",
        "hnr": "Hausnummer",
        "api_key": "API-Key",
    },
    "en": {
        "city": "City",
        "street": "Street",
        "hnr": "House number",
        "api_key": "API Key",
    },
}

PARAM_DESCRIPTIONS = {
    "de": {
        "city": "Ort bzw. Ortsteil (1–100 Zeichen, z. B. Gera oder Kraftsdorf OT Oberndorf)",
        "street": "Straßenname (1–100 Zeichen, z. B. Ebelingstraße)",
        "hnr": "Hausnummer (1–20 Zeichen, z. B. 10, 10/1 oder 15A)",
        "api_key": "Ihr persönlicher API-Key (Bearer-Token) vom AWV Ostthüringen",
    },
    "en": {
        "city": "Town / city (1–100 characters)",
        "street": "Street name (1–100 characters)",
        "hnr": "House number (1–20 characters)",
        "api_key": "Your personal API key (Bearer token) issued by AWV Ostthüringen",
    },
}

FRACTION_NAME_MAP = {
    "Hausmüll": "Hausmuelltonne",
    "Bio": "Biotonne",
    "Papier": "Papiertonne",
    "LVP": "Gelbe Tonne",
}

ICON_MAP = {
    "Hausmuelltonne": Icons.GENERAL_WASTE,
    "Biotonne": Icons.BIO_KITCHEN,
    "Papiertonne": Icons.PAPER,
    "Gelbe Tonne": Icons.PLASTIC_PACKAGING,
}

CLIENT_HEADER = "homeassistant-waste-collection-schedule/1.0.0"
REQUEST_TIMEOUT = 15


def _extract_problem_detail(resp: requests.Response) -> str:
    """Extract RFC 7807 problem details (application/problem+json) if present."""
    try:
        body = resp.json()
    except ValueError:
        return ""
    if not isinstance(body, dict):
        return ""
    parts = [str(body[k]).strip() for k in ("title", "detail") if body.get(k)]
    return " - ".join(parts)


class Source:
    def __init__(
        self,
        city: str,
        street: str,
        hnr: str,
        api_key: str,
    ):
        self._city = self._validate_param("city", city, 1, 100)
        self._street = self._validate_param("street", street, 1, 100)
        self._hnr = self._validate_param("hnr", hnr, 1, 20)

        raw_key = self._validate_param(
            "api_key",
            api_key,
            1,
            2048,
            f"request your personal API key at {REGISTRATION_URL}",
        )
        if raw_key.lower() == "bearer":
            raw_key = ""
        elif raw_key.lower().startswith("bearer "):
            raw_key = raw_key[7:].strip()
        if not raw_key:
            raise SourceArgumentRequired(
                "api_key",
                f"request your personal API key at {REGISTRATION_URL}",
            )
        self._api_key = raw_key

    @staticmethod
    def _validate_param(
        name: str,
        value: str | int | None,
        min_len: int,
        max_len: int,
        missing_reason: str | None = None,
    ) -> str:
        text = "" if value is None else str(value).strip()
        if len(text) < min_len:
            raise SourceArgumentRequired(
                name, missing_reason or "value must not be empty"
            )
        if len(text) > max_len:
            raise SourceArgumentException(
                name, f"Parameter '{name}' must be at most {max_len} characters long."
            )
        return text

    def _fetch_collections_json(self) -> dict[str, Any]:
        resp = requests.get(
            f"{API_BASE_URL}/v1/objects/collections",
            params={
                "place": self._city,
                "street": self._street,
                "houseNumber": self._hnr,
            },
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Accept": "application/json, application/problem+json",
                "X-AWV-Client": CLIENT_HEADER,
                "User-Agent": "HomeAssistant-WasteCollectionSchedule-AWV/1.0",
            },
            timeout=REQUEST_TIMEOUT,
            allow_redirects=False,
        )

        if resp.status_code in (401, 403):
            raise SourceArgumentException(
                "api_key",
                "AWV API access denied (API key invalid, expired, or revoked).",
            )
        if resp.status_code == 404:
            raise SourceArgumentExceptionMultiple(
                ["city", "street", "hnr"],
                f"Address '{self._street} {self._hnr}, {self._city}' was not found in the AWV API.",
            )
        if resp.status_code in (400, 422):
            detail = _extract_problem_detail(resp)
            message = f"Invalid address parameters ({resp.status_code})"
            if detail:
                message = f"{message}: {detail}"
            raise SourceArgumentExceptionMultiple(["city", "street", "hnr"], message)

        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict):
            raise ValueError("AWV API did not return a valid JSON object.")
        return data

    def fetch(self) -> list[Collection]:
        data = self._fetch_collections_json()

        fractions = data.get("fractions")
        if not isinstance(fractions, list):
            raise ValueError("AWV API response is missing a valid 'fractions' list.")

        entries: list[Collection] = []
        for item in fractions:
            if not isinstance(item, dict):
                continue

            raw_bin_type = str(item.get("fraction") or "").strip()
            raw_dates = item.get("dates")
            if not raw_bin_type or not isinstance(raw_dates, list):
                continue

            bin_type = FRACTION_NAME_MAP.get(raw_bin_type, raw_bin_type)
            icon = ICON_MAP.get(bin_type)

            for raw_date in raw_dates:
                if not isinstance(raw_date, str) or len(raw_date) < 10:
                    continue
                try:
                    pickup_date = date.fromisoformat(raw_date[:10])
                except ValueError:
                    continue
                entries.append(Collection(date=pickup_date, t=bin_type, icon=icon))

        if not entries:
            raise SourceArgumentExceptionMultiple(
                ["city", "street", "hnr"],
                f"No collection dates found for '{self._street} {self._hnr}, {self._city}'.",
            )

        return entries
