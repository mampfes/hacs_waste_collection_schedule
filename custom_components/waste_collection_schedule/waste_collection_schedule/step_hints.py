"""Short guidance for a source whose address is chosen from drop-downs.

``HOWTO`` explains how to *type* the arguments: where to look a name up, how it
is spelled, which settlement needs which field. In the ``cascading_select``
wizard the values are offered as lists, one level per view, so most of that is
answered already. A source that declares :class:`StepHints` gets a sentence or
two per level there instead, and what only matters in one settlement is shown
only to those who chose it::

    STEP_HINTS = StepHints(
        places={
            "Eger": {
                "district": {
                    "en": "Choose 'társasházas' if you live in a block of flats.",
                    "hu": "Ha társasházban laksz, válaszd ezt: „társasházas”.",
                }
            }
        }
    )

``HOWTO`` is still shown wherever the values are typed (the provider could not
be reached, a reconfigure) and in the source's documentation, which every hint
links to.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from waste_collection_schedule.lookups import normalize_loose

Text = Mapping[str, str]  # {"en": ..., "hu": ...}

# The wizard's closing view, which shows the chosen address.
CONFIRM = "confirm"

_DOCS_URL = (
    "https://github.com/mampfes/hacs_waste_collection_schedule"
    "/blob/master/doc/source/{source}.md"
)
_DETAILS: Text = {"en": "Detailed guide", "hu": "Részletes útmutató"}

_SETTLEMENT: Text = {
    "en": "Choose your settlement. If the collection days differ there by "
    "district or street, the next step asks for yours.",
    "hu": "Válaszd ki a településedet. Ha a gyűjtési napok ott körzetenként vagy "
    "utcánként eltérnek, a következő lépésben azt is kiválaszthatod.",
}
# As the first level, where nothing is known yet.
_FIRST: Mapping[str, Text] = {
    "municipality": _SETTLEMENT,
    "city": _SETTLEMENT,
    "street": {"en": "Choose your street.", "hu": "Válaszd ki az utcádat."},
    "postcode": {
        "en": "Choose your postal code. If the collection days differ there by "
        "district, the next step asks for yours.",
        "hu": "Válaszd ki az irányítószámodat. Ha a gyűjtési napok ott "
        "körzetenként eltérnek, a következő lépésben azt is kiválaszthatod.",
    },
    "area": {
        "en": "Choose your settlement or district.",
        "hu": "Válaszd ki a településedet vagy a körzetedet.",
    },
}
_NEEDED: Mapping[str, Text] = {
    "district": {
        "en": "The collection days differ by district here. Choose yours.",
        "hu": "Itt a gyűjtési napok körzetenként eltérnek. Válaszd ki a tiédet.",
    },
    "street": {
        "en": "The collection days differ by street here. Choose yours.",
        "hu": "Itt a gyűjtési napok utcánként eltérnek. Válaszd ki a tiédet.",
    },
    "postcode": {
        "en": "There is a calendar per postal code here. Choose yours.",
        "hu": "Itt irányítószámonként külön naptár van. Válaszd ki a tiédet.",
    },
    "house_number": {
        "en": "Choose your house number.",
        "hu": "Válaszd ki a házszámodat.",
    },
}
_OPTIONAL: Mapping[str, Text] = {
    "district": {
        "en": "Choose your district. If you leave it empty, some collection dates "
        "may be missing.",
        "hu": "Válaszd ki a körzetedet. Ha üresen hagyod, egyes dátumok hiányozhatnak.",
    },
    "street": {
        "en": "Choose your street. If you leave it empty, some collection dates "
        "may be missing.",
        "hu": "Válaszd ki az utcádat. Ha üresen hagyod, egyes dátumok hiányozhatnak.",
    },
}
_CHOOSE: Mapping[str, Text] = {
    "district": {"en": "Choose your district.", "hu": "Válaszd ki a körzetedet."},
    "street": _FIRST["street"],
}
# Options that name a district per waste type ("Sz1; K2; Z1").
_COMBINED: Text = {
    "en": "The waste types have districts of their own here, separated by ';' in "
    "the list. Choose the line in which all of them are yours.",
    "hu": "Itt a hulladékfajtáknak külön körzeteik vannak, a listában "
    "pontosvesszővel elválasztva. Azt a sort válaszd, amelyikben mindegyik a "
    "tiéd.",
}


# Sentences several sources need.
NO_MIXED_DATES: Text = {
    "en": "The mixed waste dates are not shown here, because they cannot be read "
    "from the calendar for certain.",
    "hu": "Itt a vegyes hulladék dátumai nem jelennek meg, mert a naptárból nem "
    "olvashatók ki biztosan.",
}
STREETS_IN_CALENDAR: Text = {
    "en": "The provider's calendar lists the streets of each district.",
    "hu": "A szolgáltató naptára felsorolja, melyik utca melyik körzethez tartozik.",
}
HOUSE_NUMBER_IF_SPLIT: Text = {
    "en": "Fill in the house number only if the calendar splits your street by "
    "house number.",
    "hu": "A házszámot csak akkor töltsd ki, ha a naptár házszám szerint osztja "
    "fel az utcádat.",
}


def _in(language: str, text: Text) -> str:
    return text.get(language) or text["en"]


class StepHints:
    """The sentences to show at each level of a source's wizard.

    Args:
        places: ``{settlement: {level: text}}`` (a tuple of settlements shares
            the texts), added after the level's own
            sentence for those who chose the settlement (the first level). The
            level ``"confirm"`` is the closing view: what the calendar of that
            settlement does not tell belongs there.
        levels: ``level=text`` in place of the standard sentence of a level.
            ``confirm=text`` is shown to everyone in the closing view.
    """

    def __init__(
        self,
        *,
        places: Mapping[str | tuple[str, ...], Mapping[str, Text]] | None = None,
        **levels: Text,
    ) -> None:
        self.places = {
            normalize_loose(name): dict(texts)
            for place, texts in (places or {}).items()
            for name in ((place,) if isinstance(place, str) else place)
        }
        self.levels = levels

    def texts(self) -> Iterable[Text]:
        """Every text declared here, for the tests."""
        yield from self.levels.values()
        for place in self.places.values():
            yield from place.values()

    def _of_place(
        self, level: str, selections: Mapping[str, object], language: str
    ) -> list[str]:
        first = next((v for v in selections.values() if v not in (None, "")), "")
        text = self.places.get(normalize_loose(first), {}).get(level)
        return [_in(language, text)] if text else []

    def step(
        self,
        level: str,
        selections: Mapping[str, object],
        options: Iterable[str],
        optional: bool,
        language: str,
    ) -> str:
        """What to say above the list of ``level``."""
        if level in self.levels:
            standard: Text | None = self.levels[level]
        elif not selections:
            standard = _FIRST.get(level)
        else:
            standard = (_OPTIONAL if optional else _NEEDED).get(level)
        of_place = self._of_place(level, selections, language)
        if of_place and optional and level not in self.levels:
            # What an empty answer means there is for the settlement's own text.
            standard = _CHOOSE.get(level)
        said = [_in(language, standard)] if standard else []
        if level == "district" and any("; " in option for option in options):
            said.append(_in(language, _COMBINED))
        return " ".join(said + of_place)

    def closing(self, selections: Mapping[str, object], language: str) -> str:
        """What to say below the chosen address."""
        said = [_in(language, self.levels[CONFIRM])] if CONFIRM in self.levels else []
        return " ".join(self._of_place(CONFIRM, selections, language) + said)

    def details(self, source: str, language: str) -> str:
        """A markdown link to the source's documentation."""
        return f"[{_in(language, _DETAILS)}]({_DOCS_URL.format(source=source)})"
