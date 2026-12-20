"""Shared HTTP operations for KTS Ekologie collection data."""

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from threading import Lock
from time import monotonic

from curl_cffi.requests import Session
from curl_cffi.requests.exceptions import HTTPError

from waste_collection_schedule.retrievers import HttpGetRetriever

API = "https://svozodpadu.eu/api"
_HEADERS = {"User-Agent": "ha-kts-wcs/1.0"}
_TIMEOUT = 15
_lock = Lock()
_retry_at = 0.0


def _retry_delay(value: str | None) -> float:
    if value is not None:
        try:
            return max(0, int(value))
        except ValueError:
            try:
                retry_at = parsedate_to_datetime(value)
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=UTC)
                return max(0, (retry_at - datetime.now(UTC)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass
    return 60


def _get(request):
    """Stop requests to both endpoints until the server's cooldown expires."""
    global _retry_at
    with _lock:
        if monotonic() < _retry_at:
            raise HTTPError("KTS rate limit cooldown is still active")
    response = request()
    if response.status_code == 429:
        with _lock:
            _retry_at = max(
                _retry_at,
                monotonic() + _retry_delay(response.headers.get("Retry-After")),
            )
    response.raise_for_status()
    return response


def city_choices() -> list[tuple[str, str]]:
    """Return user-facing collection areas and their stable IDs."""
    with Session() as session:
        response = _get(
            lambda: session.get(f"{API}/cities", headers=_HEADERS, timeout=_TIMEOUT)
        )
        return [
            (
                f"{city['name']} — {city['note']}"
                if city.get("note")
                else city["name"],
                str(city["id"]),
            )
            for city in response.json()
        ]


class KtsRetriever(HttpGetRetriever):
    """Fetch one schedule using WCS's regular HTTP pipeline and the cooldown."""

    def __init__(self, url):
        super().__init__(url, headers=_HEADERS, timeout=_TIMEOUT)

    def __call__(self, source):
        fetch = super().__call__
        return _get(lambda: fetch(source))
