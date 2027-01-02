"""Default sensors created for a config entry.

One place decides what a default sensor is, so the config flow (new entry) and
the options flow (adding defaults to an existing entry) create the same ones.
"""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .sensor_model import SensorConfig, catalogue_id

# Keep the stored setup-choice names while creating catalogue records.
KIND_LEGACY = "legacy"

# Exact former per-type template, used to recognize defaults during migration.
LEGACY_VALUE_TEMPLATE = (
    'on {{value.date.strftime("%a")}}, {{value.date.strftime("%d.%m.%Y")}}'
)

# The sensors that expose language-neutral raw values for cards and templates.
KIND_NEW = "new"

# The overview sensors: next collection, days until collection, last update. A new
# sensor is named in Home Assistant's language; its name is then a stored setting
# and is not changed again. Identity comes from origin, not from the name.
OVERVIEW_NAMES = {
    "en": ("Next collection", "Days until collection", "Last update"),
    "de": ("Nächste Abholung", "Tage bis zur Abholung", "Letzte Aktualisierung"),
    "fr": ("Prochaine collecte", "Jours avant la collecte", "Dernière mise à jour"),
    "it": ("Prossima raccolta", "Giorni alla raccolta", "Ultimo aggiornamento"),
    "nl": ("Volgende inzameling", "Dagen tot inzameling", "Laatste update"),
    "sl": ("Naslednji odvoz", "Dni do odvoza", "Zadnja posodobitev"),
    "da": ("Næste afhentning", "Dage til afhentning", "Seneste opdatering"),
    "fi": ("Seuraava keräys", "Päiviä keräykseen", "Viimeisin päivitys"),
    "sv": ("Nästa hämtning", "Dagar till hämtning", "Senaste uppdatering"),
    "nb": ("Neste henting", "Dager til henting", "Siste oppdatering"),
    "sk": ("Najbližší odvoz", "Dní do odvozu", "Posledná aktualizácia"),
    "hr": ("Sljedeći odvoz", "Dana do odvoza", "Zadnje ažuriranje"),
    "pl": ("Następny wywóz", "Dni do wywozu", "Ostatnia aktualizacja"),
    "es": ("Próxima recogida", "Días hasta la recogida", "Última actualización"),
    "eu": ("Hurrengo bilketa", "Bilketara arteko egunak", "Azken eguneratzea"),
    "hu": ("Következő gyűjtés", "Napok száma a gyűjtésig", "Utolsó frissítés"),
}
NEXT_COLLECTION_NAME, DAYS_TO_NAME, LAST_UPDATE_NAME = OVERVIEW_NAMES["en"]
NEW_SENSOR_NAMES = (NEXT_COLLECTION_NAME, DAYS_TO_NAME, LAST_UPDATE_NAME)

DEFAULT_SENSOR_KINDS = (KIND_LEGACY, KIND_NEW)


def default_sensors_selector() -> SelectSelector:
    """Multi-select over the default sensor sets, labelled by translation."""
    return SelectSelector(
        SelectSelectorConfig(
            options=[SelectOptionDict(label=k, value=k) for k in DEFAULT_SENSOR_KINDS],
            multiple=True,
            mode=SelectSelectorMode.LIST,
            translation_key="default_sensors",
        )
    )


def overview_names(language: str | None) -> tuple[str, str, str]:
    """The overview sensors' names in one of Home Assistant's languages."""
    base = (language or "en").replace("_", "-").split("-")[0].lower()
    return OVERVIEW_NAMES.get(base, OVERVIEW_NAMES["en"])


def catalogue(
    type_labels: dict[str, str], language: str | None = None
) -> dict[str, dict[str, Any]]:
    """Offer one sensor per canonical category and the three overview sensors."""
    records = {}
    for type_id, label in type_labels.items():
        origin = "type:" + type_id
        records[origin] = SensorConfig(
            name=label,
            id=catalogue_id(origin),
            origin=origin,
            types=[type_id],
            state_format="relative",
            language="auto",
        ).as_dict()
    next_collection, days_until, last_update = overview_names(language)
    for origin, name, kind, state_format in (
        ("next_collection", next_collection, "schedule", "types"),
        ("days_until", days_until, "days_to", "days"),
        ("last_update", last_update, "last_update", "types_in_days"),
    ):
        records[origin] = SensorConfig(
            name=name,
            id=origin,
            origin=origin,
            kind=kind,
            state_format=state_format,
            language="auto",
            details_format="hidden",
        ).as_dict()
    return records


def build_default_sensors(
    kinds, fetched_types: dict[str, str], existing=(), language: str | None = None
):
    """Materialize missing catalogue records, deduplicating by origin, not name."""
    kinds = set(kinds)
    present = {s.get("origin") for s in existing}
    return [
        r
        for origin, r in catalogue(fetched_types, language).items()
        if origin not in present
        and (
            (origin.startswith("type:") and KIND_LEGACY in kinds)
            or (not origin.startswith("type:") and KIND_NEW in kinds)
        )
    ]
