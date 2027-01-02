import os
import sys
from unittest.mock import MagicMock

import pytest

sys.path.append(
    os.path.abspath(
        os.path.join(
            os.path.dirname(__file__),
            "..",
            "custom_components",
            "waste_collection_schedule",
        )
    )
)

from waste_collection_schedule.exceptions import SourceArgumentNotFoundWithSuggestions
from waste_collection_schedule.service.SiteparkIES import SiteparkIES


def _client_returning(results: list[list]):
    client = SiteparkIES("https://example.invalid")
    client.autocomplete = MagicMock(return_value=results)
    return client


def test_explicit_place_in_strasse_rejects_mismatched_place():
    client = _client_returning([["123.4", "Havelberger Straße (Neustadt (Dosse))"]])

    with pytest.raises(SourceArgumentNotFoundWithSuggestions):
        client.get_pois(strasse="Havelberger Straße (Breddin)")


def test_explicit_ort_rejects_mismatched_place():
    client = _client_returning([["123.4", "Havelberger Straße (Neustadt (Dosse))"]])

    with pytest.raises(SourceArgumentNotFoundWithSuggestions):
        client.get_pois(strasse="Havelberger Straße", ort="Breddin")


def test_matching_strasse_and_ort_still_resolve():
    client = _client_returning([["123.4", "Havelberger Straße (Neustadt (Dosse))"]])

    assert client.get_pois(strasse="Havelberger Straße", ort="Neustadt (Dosse)") == (
        "123.4"
    )
    assert client.get_pois(strasse="Havelberger Straße (Neustadt (Dosse))") == "123.4"


def test_plain_strasse_without_place_still_resolves():
    client = _client_returning([["99.1", "Am alten Gymnasium (Neuruppin)"]])

    assert client.get_pois(strasse="Am alten Gymnasium") == "99.1"
