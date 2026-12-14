from __future__ import annotations

from datetime import date
from typing import Any

import requests
from waste_collection_schedule import Collection, Icons  # type: ignore[attr-defined]
from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentNotFound,
    SourceArgumentRequired,
)

TITLE = "AWV: Abfallwirtschaftszweckverband Ostthüringen"
DESCRIPTION = "Offizielle API-Anbindung für den AWV Ostthüringen."
URL = "https://awv-ot.de/"

API_BASE_URL = "https://prod.api.awv-ot.de"

# TODO (AWV): Auf die finale Registrierungs-/Kontakt-URL für den API-Key anpassen
REGISTRATION_URL = "https://awv-ot.de/api-zugang"

# Keine echten API-Keys im öffentlichen Repository hinterlegen
TEST_CASES: dict[str, dict[str, str]] = {}

HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": (
        f"Request your personal API key (Bearer token) at {REGISTRATION_URL}. "
        "Enter city, street and house number exactly as shown in the AWV collection calendar."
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

ICON_MAP = {
    "Hausmüll": Icons.GENERAL_WASTE,
    "Bio": Icons.BIO_KITCHEN,
    "Papier": Icons.PAPER,
    "LVP": Icons.PLASTIC_PACKAGING,
}

CLIENT_HEADER = "homeassistant-waste-collection-schedule/1.0.0"
REQUEST_TIMEOUT = 15


def _extract_problem_detail(resp: requests.Response) -> str:
    """Liest RFC-7807 Problem-Details (application/problem+json), falls vorhanden."""
    try:
        body = resp.json()
    except ValueError:
        return ""
    if not isinstance(body, dict):
        return ""
    parts = [str(body[k]).strip() for k in ("title", "detail") if body.get(k)]
    return " – ".join(parts)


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
            f"Bitte persönlichen API-Key unter {REGISTRATION_URL} beantragen.",
        )
        if raw_key.lower() == "bearer":
            raw_key = ""
        elif raw_key.lower().startswith("bearer "):
            raw_key = raw_key[7:].strip()
        if not raw_key:
            raise SourceArgumentRequired(
                "api_key",
                f"Bitte persönlichen API-Key unter {REGISTRATION_URL} beantragen.",
            )
        self._api_key = raw_key

    @staticmethod
    def _validate_param(
        name: str,
        value: str | int | None,
        min_len: int,
        max_len: int,
        missing_hint: str | None = None,
    ) -> str:
        text = "" if value is None else str(value).strip()
        if len(text) < min_len:
            raise SourceArgumentRequired(
                name, missing_hint or f"Parameter '{name}' darf nicht leer sein."
            )
        if len(text) > max_len:
            raise SourceArgumentException(
                name, f"Parameter '{name}' darf maximal {max_len} Zeichen lang sein."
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
            raise RuntimeError(
                "AWV-API Zugriff verweigert (API-Key ungültig, abgelaufen oder gesperrt)."
            )
        if resp.status_code == 404:
            raise SourceArgumentNotFound(
                "hnr",
                f"Adresse '{self._street} {self._hnr}, {self._city}' wurde in der AWV-API nicht gefunden.",
            )
        if resp.status_code == 429:
            retry_after = resp.headers.get("Retry-After", "unbekannt")
            raise RuntimeError(
                f"AWV-API Rate-Limit erreicht (Retry-After: {retry_after})."
            )
        if resp.status_code in (400, 422):
            detail = _extract_problem_detail(resp)
            raise ValueError(
                f"Ungültige Adressparameter ({resp.status_code})"
                + (f": {detail}" if detail else ".")
            )

        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict):
            raise RuntimeError("AWV-API lieferte kein gültiges JSON-Objekt.")
        return data

    def fetch(self) -> list[Collection]:
        data = self._fetch_collections_json()

        fractions = data.get("fractions")
        if not isinstance(fractions, list):
            raise RuntimeError(
                "AWV-API Antwort enthält kein gültiges Feld 'fractions'."
            )

        entries: list[Collection] = []
        for item in fractions:
            if not isinstance(item, dict):
                continue

            bin_type = str(item.get("fraction") or "").strip()
            raw_dates = item.get("dates")
            if not bin_type or not isinstance(raw_dates, list):
                continue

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
            raise RuntimeError(
                f"Für '{self._street} {self._hnr}, {self._city}' sind derzeit keine Abfuhrtermine hinterlegt."
            )

        return entries
