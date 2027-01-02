"""The config flow's drop-downs read from a source's own suggestions."""

from types import SimpleNamespace
from typing import ClassVar

import pytest
from waste_collection_schedule import field_terms
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import (
    NOT_GIVEN,
    SuggestedChoices,
    suggested_select,
)
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)

_STREETS = {"Ajka": ["Út 10.", "Út 2.", "Ács utca"], "Barcs": ["Fő utca"], "Csót": []}


class _Session:
    """Counts what is really sent."""

    sent: ClassVar[list[str]] = []

    def get(self, url, **_kwargs):
        self.sent.append(url)
        return SimpleNamespace(status_code=200, url=url)


class _Town(BaseSource):
    TITLE = "Town"
    PARAMS = (
        suggested_select(
            ("municipality", field_terms.MUNICIPALITY),
            ("street", field_terms.STREET),
        ),
    )
    get_choices = SuggestedChoices()

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._session = _Session()

    def fetch(self):
        self.session.get("index")
        town = self.params.get("municipality")
        if town not in _STREETS:
            raise SourceArgumentNotFoundWithSuggestions(
                "municipality", town, list(_STREETS)
            )
        self.session.get(town)
        street = self.params.get("street")
        streets = _STREETS[town]
        # Ajka needs the street, Barcs works without, Csót has no list.
        if street is None and town == "Ajka":
            raise SourceArgumentRequiredWithSuggestions("street", "", streets)
        if street is not None and streets and street not in streets:
            raise SourceArgumentNotFoundWithSuggestions("street", street, streets)
        return []


@pytest.fixture(autouse=True)
def _nothing_sent():
    _Session.sent = []


def test_the_first_level_lists_what_the_source_suggests():
    assert _Town.get_choices("municipality", {}) == ["Ajka", "Barcs", "Csót"]


def test_a_required_level_is_sorted_by_name_and_number():
    offered = _Town.get_choices("street", {"municipality": "Ajka"})
    assert offered == ["Ács utca", "Út 2.", "Út 10."]


def test_a_level_the_source_works_without_can_be_left_out():
    offered = _Town.get_choices("street", {"municipality": "Barcs"})
    assert offered == [NOT_GIVEN, "Fő utca"]
    source = _Town(municipality="Barcs", street=NOT_GIVEN)
    assert source.params["street"] is None


def test_a_level_the_source_does_not_ask_about_is_skipped():
    assert _Town.get_choices("street", {"municipality": "Csót"}) == []


def test_one_walk_downloads_nothing_twice_and_the_next_starts_afresh():
    for _walk in range(2):
        _Session.sent = []
        _Town.get_choices("municipality", {})
        _Town.get_choices("street", {"municipality": "Barcs"})
        assert _Session.sent == ["index", "Barcs"]


def test_a_walk_started_during_another_does_not_disturb_it():
    class Crossed(_Town):
        get_choices = SuggestedChoices()
        cross = True
        sessions: ClassVar[list] = []

        def fetch(self):
            mine = self.session
            self.sessions.append(mine)
            if Crossed.cross and self.params.get("municipality") == "Barcs":
                Crossed.cross = False
                # Someone else opens the form and reaches the same step.
                Crossed.get_choices("municipality", {})
                Crossed.get_choices("street", {"municipality": "Barcs"})
            assert self.session is mine
            return super().fetch()

    Crossed.get_choices("municipality", {})
    first = Crossed.sessions[0]
    offered = Crossed.get_choices("street", {"municipality": "Barcs"})
    assert offered == [NOT_GIVEN, "Fő utca"]
    # street: without a value, then (after the other walk) with an unknown one
    assert Crossed.sessions[1] is first
    assert Crossed.sessions[-1] is first
    assert all(session is not first for session in Crossed.sessions[2:-1])


def test_abandoned_walks_do_not_pile_up():
    class Left(_Town):
        get_choices = SuggestedChoices()
        PARAMS = (suggested_select("municipality", "street", "house_number"),)

    for number in range(20):
        Left.get_choices("street", {"municipality": f"Town {number}"})
    assert len(vars(Left)["get_choices"]._walks) == 4


def test_a_retry_within_one_fetch_is_sent_again():
    class Busy(_Town):
        get_choices = SuggestedChoices()

        def fetch(self):
            assert self.session.get("page") is not self.session.get("page")
            raise SourceArgumentNotFoundWithSuggestions("municipality", "", ["A"])

    assert Busy.get_choices("municipality", {}) == ["A"]
    assert _Session.sent == ["page", "page"]


def test_a_source_that_names_no_first_level_is_left_to_the_text_form():
    class Silent(_Town):
        get_choices = SuggestedChoices()

        def fetch(self):
            return []

    with pytest.raises(ValueError, match="names no municipality"):
        Silent.get_choices("municipality", {})


def test_a_value_the_source_does_not_suggest_can_be_offered():
    class Offering(_Town):
        get_choices = SuggestedChoices(offers={"street": {"Csót": ["Tanya"]}})

    offered = Offering.get_choices("street", {"municipality": "Csót"})
    assert offered == [NOT_GIVEN, "Tanya"]
    offered = Offering.get_choices("street", {"municipality": "Barcs"})
    assert offered == [NOT_GIVEN, "Fő utca"]
