"""The config flow's drop-downs read from a source's own suggestions."""

from types import SimpleNamespace
from typing import ClassVar

import pytest
from waste_collection_schedule import field_terms
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.choices import (
    OptionalChoices,
    PagedNames,
    SuggestedChoices,
)
from waste_collection_schedule.config_params import cascading_select
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFoundWithSuggestions,
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.step_hints import StepHints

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
        cascading_select(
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
    assert not isinstance(offered, OptionalChoices)


def test_a_level_the_source_works_without_may_be_left_empty():
    offered = _Town.get_choices("street", {"municipality": "Barcs"})
    assert offered == ["Fő utca"]
    assert isinstance(offered, OptionalChoices)


def test_a_level_the_source_does_not_ask_about_is_skipped():
    assert _Town.get_choices("street", {"municipality": "Csót"}) == []


def test_one_walk_downloads_nothing_twice_and_the_next_starts_afresh():
    for _walk in range(2):
        _Session.sent = []
        _Town.get_choices("municipality", {})
        _Town.get_choices("street", {"municipality": "Barcs"})
        assert _Session.sent == ["index", "Barcs"]


def test_a_level_an_earlier_answer_settles_is_not_asked():
    class Settled(_Town):
        PARAMS = (
            cascading_select(
                ("municipality", field_terms.MUNICIPALITY),
                ("street", field_terms.STREET),
                ("district", field_terms.DISTRICT),
            ),
        )
        get_choices = SuggestedChoices(settled_by={"district": "street"})

        def fetch(self):
            street = self.params.get("street")
            district = self.params.get("district")
            if street in (None, "Fő tér") and district is None:
                raise SourceArgumentRequiredWithSuggestions("district", "", ["K1"])
            if district not in (None, "K1"):
                raise SourceArgumentNotFoundWithSuggestions("district", "", ["K1"])
            return []

    town = {"municipality": "Barcs"}
    assert Settled.get_choices("district", town) == ["K1"]
    # This street does not tell the district, the other does.
    assert Settled.get_choices("district", {**town, "street": "Fő tér"}) == ["K1"]
    assert Settled.get_choices("district", {**town, "street": "Fő utca"}) == []


def test_a_source_that_names_no_first_level_is_left_to_the_text_form():
    class Silent(_Town):
        get_choices = SuggestedChoices()

        def fetch(self):
            return []

    with pytest.raises(ValueError, match="names no municipality"):
        Silent.get_choices("municipality", {})


def test_a_retry_within_one_fetch_is_sent_again():
    class Busy(_Town):
        get_choices = SuggestedChoices()

        def fetch(self):
            assert self.session.get("page") is not self.session.get("page")
            raise SourceArgumentNotFoundWithSuggestions("municipality", "", ["A"])

    assert Busy.get_choices("municipality", {}) == ["A"]
    assert _Session.sent == ["page", "page"]


def test_a_listed_level_reads_every_page_once(monkeypatch):
    pages = {"1": (["B"], "2"), "2": (["A", "B"], "1")}
    names = PagedNames(lambda _source: ["1"], pick=pages.__getitem__)
    monkeypatch.setattr(names, "_page", lambda _source, url: url)

    class Listed(_Town):
        get_choices = SuggestedChoices(municipality=names)

    assert Listed.get_choices("municipality", {}) == ["A", "B"]


@pytest.mark.parametrize(
    ("rows", "offered"),
    [
        # Each district names every type's: one name is a complete answer.
        (
            [
                ("Vegyes", "I."),
                ("Vegyes", "II."),
                ("Szelektív", "I."),
                ("Szelektív", "II."),
            ],
            ["I.", "II."],
        ),
        # The types have districts of their own: one of each, joined.
        (
            [("Szelektív", "SZ1"), ("Szelektív", "SZ2"), ("Vegyes", "V1")],
            ["SZ1; V1", "SZ2; V1"],
        ),
        # "Kelet" has no selective round.
        (
            [
                ("Szelektív", "Falu"),
                ("Vegyes", "Falu"),
                ("Vegyes", "Kelet"),
                ("Zöldhulladék", "Falu"),
                ("Zöldhulladék", "Város"),
            ],
            ["Falu", "Kelet; Város"],
        ),
    ],
)
def test_a_missing_hungarian_district_suggests_complete_answers(rows, offered):
    import datetime

    from waste_collection_schedule.service import HuCalendarGrid as grid

    dated = [(datetime.date(2027, 1, 4), kind, name) for kind, name in rows]
    with pytest.raises(SourceArgumentRequiredWithSuggestions) as error:
        grid.choose_districts(dated, None)
    assert list(error.value.suggestions) == offered
    for answer in offered:
        assert grid.choose_districts(dated, answer)


# --- the short texts above the lists -----------------------------------------

_HINTS = StepHints(
    places={
        ("Eger", "Gyöngyös"): {"district": {"en": "Flats: T.", "hu": "Társasház: T."}},
        "Tab": {"confirm": {"en": "No mixed waste.", "hu": "Nincs vegyes."}},
    },
    house_number={"en": "Your number.", "hu": "A számod."},
)


def test_a_hint_is_for_the_level_and_the_settlement():
    first = _HINTS.step("municipality", {}, ["Eger", "Tab"], False, "hu")
    assert first.startswith("Válaszd ki a településedet.")
    needed = _HINTS.step(
        "district", {"municipality": "Tab"}, ["I.", "II."], False, "hu"
    )
    assert needed == "Itt a gyűjtési napok körzetenként eltérnek. Válaszd ki a tiédet."
    eger = _HINTS.step("district", {"municipality": "EGER"}, ["T"], True, "hu")
    assert eger == "Válaszd ki a körzetedet. Társasház: T."
    tab = _HINTS.step("district", {"municipality": "Tab"}, ["T"], True, "hu")
    assert tab.startswith("Válaszd ki a körzetedet. Ha üresen hagyod")
    # A language without the text gets the English one.
    assert (
        _HINTS.step("house_number", {"street": "x"}, [], False, "de") == "Your number."
    )


def test_a_district_per_waste_type_is_explained():
    hint = _HINTS.step("district", {"municipality": "Elek"}, ["Sz1; Z1"], False, "en")
    assert "separated by ';'" in hint


def test_the_closing_view_tells_what_is_missing():
    assert _HINTS.closing({"municipality": "Tab"}, "en") == "No mixed waste."
    assert _HINTS.closing({"municipality": "Eger"}, "en") == ""


def _sources_with_hints():
    import importlib
    import pkgutil

    from waste_collection_schedule import source

    for module in pkgutil.iter_modules(source.__path__):
        if module.name.endswith("_hu"):
            cls = importlib.import_module(f"{source.__name__}.{module.name}").Source
            if getattr(cls, "STEP_HINTS", None) is not None:
                yield pytest.param(cls, id=module.name)


@pytest.mark.parametrize("source_cls", _sources_with_hints())
def test_a_sources_hints_fit_its_levels(source_cls):
    hints = source_cls.STEP_HINTS
    levels = {
        field
        for param in source_cls.PARAMS
        if param.widget == "cascading_select"
        for field in param.fields
    } | {"confirm"}
    assert set(hints.levels) <= levels
    for texts in hints.places.values():
        assert set(texts) <= levels
    for text in hints.texts():
        assert set(text) >= {"en", "hu"}
        assert all(0 < len(value) < 420 for value in text.values())


def test_a_value_the_source_does_not_suggest_can_be_offered():
    class Offering(_Town):
        get_choices = SuggestedChoices(offers={"street": {"Csót": ["Tanya"]}})

    offered = Offering.get_choices("street", {"municipality": "Csót"})
    assert offered == ["Tanya"]
    assert isinstance(offered, OptionalChoices)
    assert Offering.get_choices("street", {"municipality": "Barcs"}) == ["Fő utca"]
