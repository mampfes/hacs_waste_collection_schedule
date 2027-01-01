"""RSAG Rhein-Sieg Abfallwirtschaftsgesellschaft (rsag.de).

A JSON id cascade feeding an ICS download: the city id narrows the street
list, the street id addresses the calendar, and the calendar path also carries
the selected waste-type ids and the months wanted. Each level needs the one above it,
so the shared ``LookupChainRetriever`` runs the lookups in order and builds
the download URL from them, with the indices of the months that have a
calendar from ``activemonths``. Each lookup is a declared
``retrievers.Lookup``; the source only says which field holds the id.

The waste-type labels returned (e.g. "Restmülltonne 4-wö.",
"Bio-Container Regelabfuhr für Wohnanlagen") don't match the canonical
vocabulary exactly, so ``clean`` normalises each label to the short generic
term the legacy substring-matching ICON_MAP effectively grouped it under
(Restmüll / Biotonne / Papier / Wertstoff / Weihnachtsbaum) before mapping.
"""

from typing import ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import ConfigParam, city, street
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)
from waste_collection_schedule.parsers import IcsParser
from waste_collection_schedule.retrievers import (
    Lookup,
    LookupChainRetriever,
    Request,
    detached_source,
)
from waste_collection_schedule.transformers import ICSTransformer

_API_BASE = "https://www.rsag.de/api"
_WASTE_TYPES = Request(f"{_API_BASE}/wastetype/all")


def _normalise(s: str) -> str:
    """Lowercase and strip for fuzzy matching."""
    return s.strip().lower()


def _clean_type(label: str) -> str:
    """Group a verbose RSAG label under the short term it belongs to.

    Mirrors the legacy substring-matching ICON_MAP: the API returns labels
    like "Restmülltonne 4-wö." or "Bio-Container Regelabfuhr für
    Wohnanlagen" for what is, for icon/type purposes, plain Restmüll/Biotonne.
    """
    lower = label.lower()
    if "restmüll" in lower:
        return "Restmüll"
    if "bio" in lower:
        return "Biotonne"
    if "papier" in lower:
        return "Papier"
    if "wertstoff" in lower:
        return "Wertstoff"
    if "weihnachtsbaum" in lower:
        return "Weihnachtsbaum"
    return label


def _pick_id(entries: list[dict], wanted: str, id_key: str, argument: str) -> int:
    """Return the id of the entry whose ``name`` matches ``wanted``."""
    names = []
    for entry in entries:
        names.append(entry["name"])
        if _normalise(entry["name"]) == _normalise(wanted):
            return entry[id_key]
    raise SourceArgumentNotFoundWithSuggestions(argument, wanted, names)


def _waste_types(response) -> list[tuple[str, str, bool]]:
    """Return original names, selector values and initial check states."""
    rows = response.json()
    if not isinstance(rows, list) or not rows:
        raise ValueError("RSAG returned no waste types")
    choices = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid RSAG waste type")
        name = row.get("name")
        value = str(row.get("wastetype_id"))
        default = row.get("selected_default", False)
        if (
            not isinstance(name, str)
            or not name.strip()
            or not value.isascii()
            or not value.isdecimal()
            or value in seen
            or not isinstance(default, bool)
        ):
            raise ValueError("Invalid RSAG waste type")
        seen.add(value)
        choices.append((name, value, default))
    return choices


def _selected_ids(response, *keys, waste_type_ids=None, **params) -> str:
    available = {value for _, value, _ in _waste_types(response)}
    # Older entries and YAML without a selection requested every container.
    if waste_type_ids is None:
        selected = available
    else:
        selected = {str(value) for value in waste_type_ids}
        if missing := selected - available:
            raise SourceArgumentNotFound(
                "waste_type_ids",
                sorted(missing),
                "check https://www.rsag.de/api/wastetype/all for current IDs.",
            )
    return ",".join(sorted(selected, key=int))


def _month_indices(response, *keys, **params) -> str:
    """The numeric indices of the months that have a calendar, comma-joined.

    The calendar path takes these ``index`` values from ``activemonths``, not
    ``YYYY-MM``: with ``YYYY-MM`` the API returns the current month only.
    """
    return ",".join(str(entry["index"]) for entry in response.json())


@final
class Source(BaseSource):
    TITLE = "RSAG Rhein-Sieg Abfallwirtschaftsgesellschaft"
    DESCRIPTION = "Source for RSAG waste collection in the Rhein-Sieg-Kreis, Germany."
    URL = "https://www.rsag.de"
    COUNTRY = "de"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Königswinter, Winzerstraße": {
            "city": "Königswinter",
            "street": "Winzerstraße",
        },
        "Siegburg, Annostraße": {
            "city": "Siegburg",
            "street": "Annostraße",
        },
    }

    HOWTO: ClassVar[dict] = {
        "en": (
            "Visit https://www.rsag.de/abfallkalender/abfuhrtermine and select "
            "your city and street. Use the exact city and street names shown "
            "in the form. Enable collection event customization to choose "
            "containers and collection frequencies. Quick setup uses RSAG’s "
            "defaults. Use Reconfigure to change your selection."
        ),
        "de": (
            "Besuchen Sie https://www.rsag.de/abfallkalender/abfuhrtermine und "
            "wählen Sie Ihren Ort und Ihre Straße. Verwenden Sie die genauen "
            "Namen wie in der Auswahlliste. Aktivieren Sie im nächsten Schritt "
            "„Mülltyp Anpassungsmenü Anzeigen“, um Behälter und Abfuhrrhythmus auszuwählen. "
            "Andernfalls gilt die Vorauswahl der RSAG. "
            "Bestehende Einträge ohne Auswahl berücksichtigen alle Behälter. "
            "Über „Neu konfigurieren“ können Sie die Auswahl ändern."
        ),
    }

    DOC_NOTES = """
## Choosing containers in YAML

Find your containers, collection frequencies and special collections in
[RSAG’s waste type list](https://www.rsag.de/api/wastetype/all). Match each
`name` to its `wastetype_id` and add those IDs to `waste_type_ids` under `args`.
Use at least one ID. Numbers and quoted IDs are both accepted.

Home Assistant’s quick setup uses the entries marked `selected_default`.
If none are marked, you must choose at least one. Existing entries and YAML
configurations without `waste_type_ids` keep all collections, including communal
containers. This can add dates for bins you do not use.

Container selection determines which dates RSAG sends. Sensor filters apply
afterwards, when different bins and frequencies already share categories
such as `Papier`.

### Residential bins

```yaml
waste_collection_schedule:
  sources:
    - name: rsag_de
      args:
        city: Königswinter
        street: Winzerstraße
        waste_type_ids: [1, 6, 7]
```

### Communal containers

```yaml
waste_collection_schedule:
  sources:
    - name: rsag_de
      args:
        city: Siegburg
        street: Annostraße
        waste_type_ids: [10, 12, 16]
```
"""

    PARAMS = (
        city(field="city"),
        street(field="street"),
        ConfigParam(
            fields={"waste_type_ids": "Container types and collection frequencies"},
            widget="multi_select",
            required=False,
            labels={
                "en": {"waste_type_ids": "Container types and collection frequencies"},
                "de": {"waste_type_ids": "Behälter und Abfuhrrhythmus"},
            },
            descriptions={
                "en": {
                    "waste_type_ids": "Select at least one available RSAG container or special collection. Check the collection frequency."
                },
                "de": {
                    "waste_type_ids": "Wählen Sie mindestens einen verfügbaren RSAG-Behälter oder eine Sonderabfuhr aus. Achten Sie auf den Abfuhrrhythmus."
                },
            },
        ),
    )

    @staticmethod
    def get_multi_choices(field: str) -> list[tuple[str, str, bool]]:
        return _waste_types(_WASTE_TYPES(detached_source()))

    retrieve = LookupChainRetriever(
        steps=(
            Lookup(
                f"{_API_BASE}/city/all",
                pick=lambda response, city, **_: _pick_id(
                    response.json(), city, "city_id", "city"
                ),
            ),
            Lookup(
                lambda city_id, **_: f"{_API_BASE}/street/filter/{city_id}",
                pick=lambda response, city_id, street, **_: _pick_id(
                    response.json(), street, "street_id", "street"
                ),
            ),
            Lookup(_WASTE_TYPES, pick=_selected_ids),
            Lookup(f"{_API_BASE}/pickup/activemonths", pick=_month_indices),
        ),
        url=lambda city_id, street_id, selected_ids, month_indices, **_: (
            f"{_API_BASE}/pickup/filter/{street_id}/{selected_ids}/{month_indices}/ics"
        ),
        raise_for_status=True,
    )
    parse = IcsParser()
    transform = ICSTransformer(
        clean=_clean_type,
        type_value_map={"Wertstoff": wt.RECYCLABLES, "Weihnachtsbaum": wt.GARDEN_WASTE},
    )
