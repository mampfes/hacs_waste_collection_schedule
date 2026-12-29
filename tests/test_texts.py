"""Texts that no translation file reaches: errors, sensor names, attribution."""

import datetime

import pytest
from waste_collection_schedule.exceptions import (
    Localized,
    SourceArgAmbiguousWithSuggestions,
    SourceArgumentException,
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequired,
    SourceArgumentRequiredWithSuggestions,
)

from custom_components.waste_collection_schedule.sensor_model import LANGUAGES
from custom_components.waste_collection_schedule.texts import (
    _ERRORS,
    attribution,
    error_message,
    sensor_names,
)

_REASON = Localized("days differ", hu="A napok eltérnek.")


def test_every_language_has_every_text():
    languages = set(LANGUAGES) - {"auto"}
    assert set(_ERRORS) == languages - {"en"}
    for language in languages - {"en"}:
        assert all(sensor_names(language)) and all(_ERRORS[language])
        assert sensor_names(language) != sensor_names("en")
        assert all("{value}" in text for text in _ERRORS[language][:2])


@pytest.mark.parametrize(
    ("error", "english", "hungarian"),
    [
        (
            SourceArgumentNotFoundWithSuggestions("street", "Kis", ["Fő utca"]),
            "We could not find values for the argument 'street' with the value 'Kis'",
            "A(z) „Kis” nem található. Válassz a listából.",
        ),
        (
            SourceArgumentNotFound("street", "Kis"),
            (
                "We could not find values for the argument 'street' with the value "
                "'Kis', please check the spelling and try again."
            ),
            "A(z) „Kis” nem található. Ellenőrizd a helyesírást.",
        ),
        (
            SourceArgAmbiguousWithSuggestions("street", "Fő", ["Fő tér", "Fő utca"]),
            "Multiple values found for the argument 'street' with the value 'Fő'",
            "A(z) „Fő” több bejegyzésre is illik. Válassz a listából.",
        ),
        (
            SourceArgumentRequiredWithSuggestions("district", _REASON, ["I.", "II."]),
            "Argument 'district' must be provided, days differ",
            "Ezt a mezőt is ki kell tölteni. A napok eltérnek. Válassz a listából.",
        ),
        (
            SourceArgumentRequired("street", "only English"),
            "Argument 'street' must be provided, only English",
            "Ezt a mezőt is ki kell tölteni.",
        ),
        (
            SourceArgumentException("street", _REASON),
            "days differ",
            "A napok eltérnek.",
        ),
        (SourceArgumentException("street", "Own words."), "Own words.", "Own words."),
    ],
)
def test_an_error_is_told_in_home_assistants_language(error, english, hungarian):
    assert error_message(error, "en-GB") == english
    assert error_message(error, "hu") == hungarian
    # A language without the source's own words does not get English ones.
    assert error_message(error, "xx") == english


def test_the_attribution_follows_the_language():
    fetched = datetime.datetime(2026, 12, 29, 11, 34, 35)
    assert attribution(fetched, "en") == "Last update: 12/29/26 11:34:35"
    assert attribution(fetched, "hu") == "Utolsó frissítés: 2026. dec. 29. 11:34:35"
    assert attribution(None, "hu") == "Utolsó frissítés: "
