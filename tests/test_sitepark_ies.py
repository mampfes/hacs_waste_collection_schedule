"""Offline tests for the shared Sitepark IES client (no network access)."""

import os
import sys

import pytest
from curl_cffi.requests.exceptions import HTTPError

sys.path.append(
    os.path.join(
        os.path.dirname(__file__), "../custom_components/waste_collection_schedule"
    )
)

from waste_collection_schedule.exceptions import (  # isort:skip
    SourceArgAmbiguousWithSuggestions,
)
from waste_collection_schedule.service.SiteparkIES import SiteparkIES  # isort:skip

_STREETS = [
    ["1", "Am alten Gymnasium (Neuruppin)"],
    ["2", "Gühlen (Lindow (Mark))"],
    ["3", "Straße nach Gühlen (Lindow (Mark))"],
    ["4", "Gühlen (Rheinsberg)"],
]


def _client(forbid_labels: bool, calls: list[str]) -> SiteparkIES:
    """A client whose autocomplete fakes an installation that answers 403 (or,
    if forbid_labels is false, an empty list) for any term carrying a "(Place)"
    suffix, and otherwise substring-matches the labels."""
    client = SiteparkIES("https://example.invalid")

    def autocomplete(term, refid=None):
        calls.append(term or "")
        if "(" in (term or ""):
            if forbid_labels:
                raise HTTPError("HTTP Error 403: Forbidden", 403)
            return []
        return [s for s in _STREETS if (term or "").lower() in s[1].lower()]

    client.autocomplete = autocomplete  # type: ignore[method-assign]
    return client


def _always_forbidden(calls: list[str]) -> SiteparkIES:
    client = SiteparkIES("https://example.invalid")

    def autocomplete(term, refid=None):
        calls.append(term)
        raise HTTPError("HTTP Error 403: Forbidden", 403)

    client.autocomplete = autocomplete  # type: ignore[method-assign]
    return client


@pytest.mark.parametrize("forbid_labels", [True, False])
def test_full_label_resolves_after_403_or_empty_result(forbid_labels: bool) -> None:
    calls: list[str] = []
    client = _client(forbid_labels, calls)
    assert client.get_pois(strasse="Am alten Gymnasium (Neuruppin)") == "1"
    assert calls == ["Am alten Gymnasium (Neuruppin)", "Am alten Gymnasium"]


def test_http_error_without_separator_is_not_hidden() -> None:
    calls: list[str] = []
    client = _always_forbidden(calls)
    with pytest.raises(HTTPError):
        client.get_pois(strasse="Am alten Gymnasium")
    assert calls == ["Am alten Gymnasium"]


def test_http_error_of_shortened_term_is_raised() -> None:
    calls: list[str] = []
    client = _always_forbidden(calls)
    with pytest.raises(HTTPError):
        client.get_pois(strasse="Am alten Gymnasium (Neuruppin)")
    assert calls == ["Am alten Gymnasium (Neuruppin)", "Am alten Gymnasium"]


def test_exact_full_label_wins_over_substring_match() -> None:
    client = _client(True, [])
    assert client.get_pois(strasse="Gühlen (Lindow (Mark))") == "2"


def test_bare_street_keeps_street_part_preference() -> None:
    client = _client(True, [])
    # "Gühlen" is the exact street part of two labels, so it stays ambiguous.
    with pytest.raises(SourceArgAmbiguousWithSuggestions):
        client.get_pois(strasse="Gühlen")
    # The place narrows it to one.
    assert client.get_pois(strasse="Gühlen", ort="Rheinsberg") == "4"
