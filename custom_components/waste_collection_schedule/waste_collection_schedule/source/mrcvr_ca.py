"""MRC de La Vallée-du-Richelieu citizen portal collection calendars."""

import re
from typing import ClassVar, final

from bs4 import BeautifulSoup
from waste_collection_schedule import config_params, lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.transformers import ICSTransformer

_URL = "https://www.mrcvr.ca"
_PORTAL_URL = "https://citoyen.mrcvr.ca"
_FORM_URL = f"{_PORTAL_URL}/calendrier-de-collectes"
_ICS_URL = f"{_PORTAL_URL}/avis/collectes/v2/calendrier.ics"
_CIVIC_PARTIAL = "addressPicker::dropdown_civic"
# Public town hall addresses, using the portal's street names.
_TOWN_HALLS = {
    "Beloeil": ("Rue Laurier", "777"),
    "Carignan": ("Chemin de Chambly", "2379"),
    "McMasterville": ("Boulevard Constable", "255"),
    "Mont-Saint-Hilaire": ("Rue du Centre-Civique", "100"),
    "Otterburn Park": ("Chemin Ozias-Leduc", "601"),
    "Saint-Antoine-sur-Richelieu": ("Rue du Moulin-Payet", "1060"),
    "Saint-Basile-le-Grand": ("Rue Principale", "204"),
    "Saint-Charles-sur-Richelieu": ("Chemin des Patriotes", "405"),
    "Saint-Denis-sur-Richelieu": ("Avenue de Yamaska", "129"),
    "Saint-Jean-Baptiste": ("Rue Principale", "3041"),
    "Saint-Marc-sur-Richelieu": ("Rue de la Fabrique", "102"),
    "Saint-Mathieu-de-Beloeil": ("Rue des Loisirs", "5000"),
}
_COLLECT_IDS = re.compile(
    r'calendrier\.ics\?collects=([0-9]+(?:,[0-9]+)*)(?=["&<\s]|$)'
)


def _town_hall(municipalite: str) -> tuple[str, tuple[str, str]]:
    return lookups.resolve(
        {city: (city, address) for city, address in _TOWN_HALLS.items()},
        municipalite,
        argument="municipalite",
        normalize=lookups.normalize_loose,
    )


def _street_form(municipalite: str) -> dict[str, str]:
    city, (street, _) = _town_hall(municipalite)
    return {"addresses_city": city, "addresses_street": street}


def _pick_civic_id(response, municipalite: str) -> str:
    _, (_, civic) = _town_hall(municipalite)
    html = response.json().get(_CIVIC_PARTIAL, "")
    for option in BeautifulSoup(html, "html.parser").select("option[value]"):
        if option.get_text(strip=True) == civic and option["value"]:
            return str(option["value"])
    raise ValueError(f"MRCVR returned no town hall address for {municipalite!r}")


def _address_form(civic_id: str, municipalite: str) -> dict[str, str]:
    return {**_street_form(municipalite), "addresses_civic": civic_id}


def _pick_collect_ids(response, civic_id: str, municipalite: str) -> str:
    schedule = response.json().get("#schedule", "")
    match = _COLLECT_IDS.search(schedule)
    if match is None:
        raise ValueError(f"MRCVR returned no calendar link for {municipalite!r}")
    return match.group(1)


@final
class Source(BaseSource):
    TITLE = "MRC de La Vallée-du-Richelieu"
    DESCRIPTION = (
        "Source for the MRC de La Vallée-du-Richelieu (Québec) collection calendars."
    )
    URL = _URL
    COUNTRY = "ca"
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.BULKY_WASTE,
        wt.FOOD_WASTE,
        wt.GARDEN_WASTE,
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Otterburn Park": {"municipalite": "Otterburn Park"},
        "Saint-Basile-le-Grand": {"municipalite": "Saint-Basile-le-Grand"},
    }

    PARAMS = (config_params.municipality("municipalite"),)

    HOWTO: ClassVar[dict[str, str]] = {
        "en": (
            "Enter your municipality as listed on "
            "https://citoyen.mrcvr.ca/calendrier-de-collectes, "
            "for example `Otterburn Park`."
        ),
        "fr": (
            "Indiquez votre municipalité telle qu'elle figure sur "
            "https://citoyen.mrcvr.ca/calendrier-de-collectes, "
            "par exemple `Otterburn Park`."  # codespell:ignore exemple
        ),
    }

    retrieve = retrievers.LookupChainRetriever(
        steps=(
            retrievers.Lookup(
                _FORM_URL,
                method="POST",
                data=_street_form,
                headers={
                    "X-Requested-With": "XMLHttpRequest",
                    "X-OCTOBER-REQUEST-HANDLER": "addressPicker::onChangeStreet",
                    "X-OCTOBER-REQUEST-PARTIALS": _CIVIC_PARTIAL,
                },
                pick=_pick_civic_id,
                timeout=60,
            ),
            retrievers.Lookup(
                _FORM_URL,
                method="POST",
                data=_address_form,
                headers={
                    "X-Requested-With": "XMLHttpRequest",
                    "X-OCTOBER-REQUEST-HANDLER": (
                        "avisComposanteCollectes0::onSubmitAddressFromPicker"
                    ),
                },
                pick=_pick_collect_ids,
                timeout=60,
            ),
        ),
        url=_ICS_URL,
        params=lambda civic_id, collects, **_: {"collects": collects},
        raise_for_status=True,
        timeout=60,
    )
    parse = parsers.IcsParser(min_events=1)
    transform = ICSTransformer(
        type_value_map={
            "Résidus alimentaires": wt.FOOD_WASTE,
            "Récupération": wt.RECYCLABLES,
            "Ordures": wt.GENERAL_WASTE,
            "Résidus verts": wt.GARDEN_WASTE,
            "Encombrants": wt.BULKY_WASTE,
            "Arbre de Noël": wt.GARDEN_WASTE,
        }
    )
