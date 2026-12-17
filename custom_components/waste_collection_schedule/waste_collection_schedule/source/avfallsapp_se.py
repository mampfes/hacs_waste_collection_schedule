import logging
from datetime import datetime
from uuid import uuid4

import requests
from waste_collection_schedule import Collection, Icons
from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentExceptionMultiple,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequired,
    SourceArgumentRequiredWithSuggestions,
)

TITLE = "Avfallsapp.se - Multi Source"
DESCRIPTION = (
    "Source for all Avfallsapp waste collection sources. "
    "This includes multiple municipalities in Sweden."
)
URL = "https://www.avfallsapp.se"
COUNTRY = "se"

TEST_CASES = {
    "Söderköping - Söderköping Kommun": {
        "api_key": "!secret avfallsapp_se_api_key",
        "service_provider": "soderkoping",
    },
    "Teknik i Väst - Arvika/Eda": {
        "api_key": "!secret avfallsapp_se_teknikivast_api_key",
        "token": "!secret avfallsapp_se_teknikivast_token",
        "service_provider": "teknikivast",
    },
    "Nodra - Norrköping": {
        "api_key": "!secret avfallsapp_se_nodra_api_key",
        "service_provider": "nodra",
    },
}

HOW_TO_GET_ARGUMENTS_DESCRIPTION = {
    "en": (
        "You can enter a search address in the street address field and click continue. "
        "You will see an error at the api_key input field. But you should be able to "
        "select a generated key from the dropdown and continue."
        "Enter at least 3 characters of the street address and continue. Select the "
        "generated device ID from the api_key suggestions, then continue. If you "
        "entered only part of the address, select the matching street_address "
        "suggestion when it appears."
    ),
}

PARAM_TRANSLATIONS = {
    "en": {
        "service_provider": "Service provider",
        "api_key": "API key / device ID",
        "street_address": "Street address",
        "token": "Bearer token",
    },
}

PARAM_DESCRIPTIONS = {
    "en": {
        "service_provider": "Name of the Avfallsapp provider.",
        "api_key": "API key or device ID used by the mobile app.",
        "street_address": "Street address used for address lookup and registration.",
        "token": "Bearer token required by some providers.",
    },
}

_LOGGER = logging.getLogger(__name__)

ICON_MAP = {
    "Tunna 1": Icons.RECYCLING,
    "Tunna 2": Icons.RECYCLING,
    "Kärl 1": Icons.RECYCLING,
    "Kärl 2": Icons.RECYCLING,
    "Hushållsavfall": Icons.GENERAL_WASTE,
    "Färgat glas": Icons.GLASS,
    "Ofärgat glas": Icons.GLASS,
    "Metall": Icons.METAL,
    "Papper": Icons.PAPER,
    "Plast": Icons.PLASTIC_PACKAGING,
    "Tidning": Icons.NEWSPAPER,
    "Deponi": Icons.GENERAL_WASTE,
    # Teknik i Väst (Arvika/Eda)
    "Mat- och restavfall": Icons.GENERAL_WASTE,
    "Papp och plast": Icons.RECYCLING,
    # TEMAB (Tierp)
    "Restavfall": Icons.GENERAL_WASTE,
    "Matavfall": Icons.BIO_KITCHEN,
    "Papper plast": Icons.RECYCLING,
    # Tyresö
    "Mat/Rest": Icons.GENERAL_WASTE,
    "Plast/Papper": Icons.RECYCLING,
    "Glas OF/FG": Icons.GLASS,
}

SERVICE_PROVIDERS = {
    "soderkoping": {
        "title": "Söderköping",
        "url": "https://soderkoping.se",
        "api_url": "https://soderkoping.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
    },
    "motala": {
        "title": "Motala",
        "url": "https://www.motala.se/",
        "api_url": "https://motala.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
    },
    "vanersborg": {
        "title": "Vänersborg",
        "url": "https://www.vanersborg.se/",
        "api_url": "https://vanersborg.avfallsapp.se/api/nova/v1/",
        "supports_registration": False,
        "requires_token": True,
        "app_version": "3.0.0.0",
    },
    "upplands-bro": {
        "title": "Upplands-Bro",
        "url": "https://www.upplands-bro.se/",
        "api_url": "https://upplands-bro.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
        "app_version": "2.1.3",
    },
    "sigtuna": {
        "title": "Sigtuna (Sivab)",
        "url": "https://www.sivab.se/",
        "api_url": "https://sigtuna.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
    },
    "teknikivast": {
        "title": "Teknik i Väst (Arvika/Eda)",
        "url": "https://teknikivast.se",
        "api_url": "https://teknikivast.avfallsapp.se/api/nova/v1/",
        "supports_registration": False,
        "requires_token": True,
        "app_version": "1.0.1.0",
    },
    "nodra": {
        "title": "Nodra (Norrköping)",
        "url": "https://nodra.se",
        "api_url": "https://nodra.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": False,
        "requires_token": False,
        # Public client token shipped inside the Nodra app, not a user secret.
        "app_token": "U2lXIFK6e8mVI1kU8V0F9TDpWXhwx3QwsL2t36rZPc8PPtKXmhker6nze73chWyX",
    },
    "atvidaberg": {
        "title": "Åtvidaberg",
        "url": "https://www.atvidaberg.se/",
        "api_url": "https://atvidaberg.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
    },
    "boras": {
        "title": "Borås",
        "url": "https://www.boras.se/",
        "api_url": "https://boras.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
    },
    "finspang": {
        "title": "Finspång",
        "url": "https://www.finspang.se/",
        "api_url": "https://finspang.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
    },
    "habo": {
        "title": "Håbo",
        "url": "https://www.habo.se/",
        "api_url": "https://habo.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
    },
    "kil": {
        "title": "Kil",
        "url": "https://www.kil.se/",
        "api_url": "https://kil.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
    },
    "kinda": {
        "title": "Kinda",
        "url": "https://www.kinda.se/",
        "api_url": "https://kinda.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
    },
    "knivsta": {
        "title": "Knivsta",
        "url": "https://www.knivsta.se/",
        "api_url": "https://knivsta.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
    },
    "kungsbacka": {
        "title": "Kungsbacka",
        "url": "https://www.kungsbacka.se/",
        "api_url": "https://kungsbacka.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
    },
    "vallentuna": {
        "title": "Vallentuna",
        "url": "https://www.vallentuna.se/",
        "api_url": "https://vallentuna.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
    },
    "dalavatten": {
        "title": "Dala Vatten och Avfall",
        "url": "https://www.dalavatten.se/",
        "api_url": "https://dalavatten.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
    },
    "vafab": {
        "title": "Vafab Miljö",
        "url": "https://www.vafabmiljo.se/",
        "api_url": "https://vafab.avfallsapp.se/wp-json/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
    },
    "temab": {
        "title": "TEMAB (Tierp)",
        "url": "https://temab.tierp.se/",
        "api_url": "https://temab.avfallsapp.se/api/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
        "app_version": "1.0.4",
        "app_token": "p6MxFSL8l5EPujrCOxkDbwYVLq5BDsF5pACWCn3Ucaf805f3",
        "app_token_as_bearer": True,
    },
    "tyreso": {
        "title": "Tyresö",
        "url": "https://www.tyreso.se/",
        "api_url": "https://tyreso.avfallsapp.se/api/nova/v1/",
        "supports_registration": True,
        "requires_token": False,
        "app_version": "1.0.4",
        # Public client token shipped inside the Tyresö app, not a user secret.
        "app_token": "MymvVG6ww3RNGsWlvUMvJ4LFi5tIWkZJG3WD0yaQ3235c7ec",
        "app_token_as_bearer": True,
    },
}

EXTRA_INFO = [
    {
        "title": data["title"],
        "url": data["url"],
        "default_params": {"service_provider": provider},
    }
    for provider, data in SERVICE_PROVIDERS.items()
]


class Source:
    def __init__(
        self,
        service_provider: str,
        api_key: str | None = None,
        street_address: str | None = None,
        token: str | None = None,
    ):
        if not api_key and not street_address:
            raise SourceArgumentExceptionMultiple(
                ["street_address", "api_key"],
                "You must provide either a street_address or an api_key",
            )

        self._service_provider = service_provider.lower()
        cfg = SERVICE_PROVIDERS.get(self._service_provider)
        if cfg is None:
            raise SourceArgumentNotFoundWithSuggestions(
                "service_provider",
                service_provider,
                SERVICE_PROVIDERS.keys(),
            )

        self._api_key = api_key
        self._street_address = street_address
        self._token = token

        self._url = cfg["api_url"].rstrip("/")
        self._requires_token = cfg.get("requires_token", False)
        self._supports_registration = cfg.get("supports_registration", True)
        self._app_version = cfg.get("app_version")
        self._app_token = cfg.get("app_token")
        self._app_token_as_bearer = cfg.get("app_token_as_bearer", False)

        if self._requires_token and not self._api_key:
            raise SourceArgumentRequired(
                "api_key",
                "This provider requires a pre-existing device ID. "
                "Find it in the mobile app under 'Om appen'.",
            )

        if self._requires_token and not self._token:
            raise SourceArgumentRequired(
                "token",
                "This provider requires a bearer token. "
                "Find it by inspecting the mobile app's network requests.",
            )

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}

        if self._app_version:
            headers["X-App-Version"] = self._app_version

        if self._app_token:
            if self._app_token_as_bearer:
                headers["Authorization"] = f"Bearer {self._app_token}"
            else:
                headers["X-App-Token"] = self._app_token

        if self._api_key:
            headers["X-App-Identifier"] = self._api_key

        if self._requires_token and self._token:
            headers["Authorization"] = f"Bearer {self._token}"

        return headers

    def _safe_json(self, response: requests.Response):
        try:
            return response.json()
        except ValueError:
            _LOGGER.debug("Non-JSON response from %s: %s", response.url, response.text)
            return None

    def _register_device(self):
        if not self._supports_registration:
            raise SourceArgumentRequired(
                "api_key",
                "This provider requires a pre-existing device ID. "
                "Find it in the mobile app under 'Om appen'.",
            )

        if not self._street_address:
            raise SourceArgumentRequired(
                "street_address", "Street address required to register device"
            )

        device_id = uuid4().hex[:16]
        url = self._url + "/register"

        # Registration happens before self._api_key is set, so include the
        # newly generated device ID directly.
        headers = {"Accept": "application/json", "X-App-Identifier": device_id}
        if self._app_version:
            headers["X-App-Version"] = self._app_version
        if self._app_token:
            if self._app_token_as_bearer:
                headers["Authorization"] = f"Bearer {self._app_token}"
            else:
                headers["X-App-Token"] = self._app_token

        payload = {
            "identifier": device_id,
            "uuid": device_id,
            "platform": "android",
            "version": self._app_version or "2.2.0.0",
            "os_version": "14",
            "model": "sdk_gphone64_x86_64",
            "test": False,
        }

        response = requests.post(
            url,
            json=payload,
            timeout=30,
            headers=headers,
        )

        if not response.ok:
            raise SourceArgumentException(
                "api_key",
                f"Failed to register new API key: {response.text}",
            )

        self._api_key = device_id
        _LOGGER.info("Registered new API key %s", device_id)

    def _register_address(self):
        if not self._supports_registration:
            raise SourceArgumentRequired(
                "api_key",
                "This provider requires a pre-existing device ID. "
                "Find it in the mobile app under 'Om appen'.",
            )

        if not self._street_address:
            raise SourceArgumentRequired(
                "street_address", "Street address required to register address"
            )

        search_address = self._street_address.strip()
        if len(search_address) < 3:
            raise SourceArgumentException(
                "street_address",
                "Enter at least 3 characters to search for an address",
            )

        params = {"address": search_address}
        url = self._url + "/next-pickup/search"

        response = requests.get(
            url,
            params=params,
            headers=self._headers(),
            timeout=30,
        )
        response.raise_for_status()
        address_data = self._safe_json(response)

        if isinstance(address_data, list) and not address_data:
            raise SourceArgumentNotFoundWithSuggestions(
                "street_address",
                search_address,
                [],
            )

        if not isinstance(address_data, dict):
            raise SourceArgumentException(
                "street_address", "Address search returned an invalid response"
            )

        addresses = [
            item
            for address_list in address_data.values()
            if isinstance(address_list, list)
            for item in address_list
            if isinstance(item, dict)
            and isinstance(item.get("address"), str)
            and item.get("plant_number") is not None
        ]
        normalized_search = "".join(search_address.casefold().split())
        address = next(
            (
                candidate
                for candidate in addresses
                if "".join(candidate["address"].casefold().split()) == normalized_search
            ),
            None,
        )

        if not address:
            raise SourceArgumentNotFoundWithSuggestions(
                "street_address",
                search_address,
                [item["address"] for item in addresses],
            )

        payload = {
            "plant_id": address["plant_number"],
            "address_enabled": True,
            "notification_enabled": False,
        }

        response = requests.post(
            self._url + "/next-pickup/set-status",
            json=payload,
            headers=self._headers(),
            timeout=30,
        )
        response.raise_for_status()

        if response.ok:
            _LOGGER.info(
                "Registered new address %s with plant-id %s to API key %s",
                address["address"],
                address["plant_number"],
                self._api_key,
            )
        else:
            raise SourceArgumentException(
                "street_address",
                f"Failed to register new address: {response.text}",
            )

    def fetch_for_config_flow(self):
        if not self._api_key:
            self._register_device()
            raise SourceArgumentRequiredWithSuggestions(
                "api_key",
                "Select the generated api_key from list",
                [self._api_key],
            )

        if self._supports_registration and self._street_address:
            self._register_address()

        return self.fetch()

    def _fetch_list(self, endpoint: str):
        url = f"{self._url}/next-pickup/{endpoint}"
        response = requests.get(
            url,
            headers=self._headers(),
            timeout=30,
        )
        response.raise_for_status()

        data = self._safe_json(response)
        if data is None:
            return []

        if isinstance(data, list):
            return data

        if isinstance(data, dict):
            if "data" in data and isinstance(data["data"], list):
                return data["data"]
            if "items" in data and isinstance(data["items"], list):
                return data["items"]

        _LOGGER.debug("Unexpected pickup payload from %s: %s", url, data)
        return []

    def fetch(self):
        if not self._api_key:
            self._register_device()
            self._register_address()
            raise SourceArgumentRequiredWithSuggestions(
                "api_key",
                "Select the generated api_key from list",
                [self._api_key],
            )

        data = self._fetch_list("list")

        if not data:
            _LOGGER.debug("No data from list, trying listV2")
            data = self._fetch_list("listV2")

        multi_config = isinstance(data, list) and len(data) > 1
        entries = []

        for entry in data:
            address = entry.get("address", "")
            bins = entry.get("bins", [])

            if not isinstance(bins, list):
                _LOGGER.debug("Skipping entry with unexpected bins payload: %s", entry)
                continue

            for waste_bin in bins:
                waste_type = waste_bin.get("type")
                pickup_date = waste_bin.get("pickup_date")

                if not waste_type or not pickup_date:
                    continue

                try:
                    pickup_date = datetime.strptime(pickup_date, "%Y-%m-%d").date()
                except ValueError:
                    _LOGGER.debug(
                        "Skipping entry with unexpected date format: %s", pickup_date
                    )
                    continue

                # Some providers (e.g. Kil) use 1000-01-01 as "no pickup" placeholder
                if pickup_date.year < 2000:
                    continue

                icon = ICON_MAP.get(waste_type, Icons.GENERAL_WASTE)

                if multi_config and address:
                    waste_type = f"{address} {waste_type}"

                entries.append(
                    Collection(
                        date=pickup_date,
                        t=waste_type,
                        icon=icon,
                    )
                )

        return entries
