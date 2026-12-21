from typing import ClassVar, final

from waste_collection_schedule import date_parsers, field_terms
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import cascading_select, text_field
from waste_collection_schedule.regions import Region, region
from waste_collection_schedule.service.CMCityMedia import (
    CMCityMediaParser,
    CMCityMediaRetriever,
    list_districts,
)
from waste_collection_schedule.transformers import JsonTransformer

# Declarative source on the CM City Media components (CMCityMediaRetriever +
# CMCityMediaParser). The provider registry lives here, in the source that owns
# it; each entry carries the homepage id (hpid) the user selects and the realm
# the API needs. The transformer resolves each item's German type name onto a
# canonical WasteType via the shared multilingual vocabulary.

URL = "https://cmcitymedia.de"

_PROVIDERS = [
    {"hpid": 415, "realm": 41500, "region": "Gemeinde Blankenheim", "disabled": True},
    {
        "hpid": 95,
        "realm": 9501,
        "region": "Landkreis Schwäbisch Hall",
        "disabled": True,
    },
    {"hpid": 1, "realm": 100, "region": "Gemeinde Bühlerzell", "disabled": True},
    {
        "hpid": 107,
        "realm": 10701,
        "region": "Gemeinde Kressbronn am Bodensee",
        "disabled": True,
    },
    {"hpid": 168, "realm": 16801, "region": "Hohenlohekreis", "disabled": True},
    {
        "hpid": 225,
        "realm": 22500,
        "region": "Gemeinde Deggenhausertal",
        "disabled": True,
    },
    {"hpid": 233, "realm": 23301, "region": "Stadt Kraichtal", "disabled": True},
    {"hpid": 248, "realm": 24800, "region": "Gemeinde Kappelrodeck", "disabled": True},
    {"hpid": 331, "realm": 33100, "region": "Gemeinde Schutterwald", "disabled": True},
    {"hpid": 374, "realm": 37401, "region": "Gemeinde Aschheim", "disabled": True},
    {
        "hpid": 390,
        "realm": 39000,
        "region": "Gemeinde Mittelbiberach",
        "disabled": True,
    },
    {"hpid": 391, "realm": 39100, "region": "Stadt Ehingen", "disabled": True},
    {
        "hpid": 420,
        "realm": 42000,
        "region": "Gemeinde Senden (Westfalen)",
        "disabled": True,
    },
    {"hpid": 421, "realm": 42100, "region": "Stadt Emden", "disabled": True},
    {"hpid": 424, "realm": 42400, "region": "Stadt Emmendingen", "disabled": True},
    {"hpid": 426, "realm": 42600, "region": "Gemeinde Kalletal", "disabled": True},
    {"hpid": 441, "realm": 44100, "region": "Stadt Messstetten", "disabled": True},
    {"hpid": 447, "realm": 44700, "region": "Gemeinde Oberstadion", "disabled": True},
]


def _resolve_realm(hpid, realmid):
    """The realm the API needs: an explicit override, or the registry's."""
    if realmid is not None:
        return realmid
    provider = next((p for p in _PROVIDERS if p["hpid"] == hpid), None)
    return provider["realm"] if provider is not None else None


@final
class Source(BaseSource):
    TITLE = "CM City Media - Müllkalender"
    DESCRIPTION = "Source script for cmcitymedia.de"
    URL = URL
    COUNTRY = "de"
    # A fixed-provider source: an empty schedule is a legitimate "no collections
    # in the window" result, so do not RAISE_ON_EMPTY (matches the legacy source
    # which returned []).
    # The transformer resolves open-ended German labels via the shared
    # vocabulary; the canonical types the enabled providers actually emit
    # (verified by cassette replay) are declared here.
    WASTE_TYPES: ClassVar[list] = [
        wt.GARDEN_WASTE,
        wt.GENERAL_WASTE,
        wt.HAZARDOUS,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    # Both cases exercise the Blankenheim provider (district-based and
    # realmid-override paths). The CM City Media API has been offline since
    # October 2026 (#8002), so all providers are disabled and these fail live.
    TEST_CASES: ClassVar[dict] = {
        "Blankenheim - Bezirk F: Lindweiler, Rohr": {"hpid": 415, "district": 1371},
        "Blankenheim": {"hpid": 415, "realmid": 41500},
    }

    PARAMS = (
        text_field("hpid", "Homepage ID"),
        text_field("realmid", "Realm ID (optional override)", optional=True),
        cascading_select(("district", field_terms.DISTRICT)),
    )

    retrieve = CMCityMediaRetriever()
    parse = CMCityMediaParser()
    transform = JsonTransformer(
        date_key="date",
        type_key="name",
        parse_date=date_parsers.for_format("%Y-%m-%d"),
        type_value_map={"Sondermüll Rewe-Parkplatz": wt.HAZARDOUS},
    )

    @staticmethod
    def REGIONS() -> list[Region]:
        return [
            region(p["region"], url=URL, hpid=p["hpid"])
            for p in _PROVIDERS
            if not p.get("disabled", False)
        ]

    def __init__(self, hpid, realmid=None, district=None):
        # Resolve the realm the API needs from the provider registry (the user
        # selects only the hpid); realmid stays an explicit override.
        realm = _resolve_realm(hpid, realmid)
        super().__init__(hpid=hpid, realmid=realmid, district=district, realm=realm)

    @classmethod
    def get_choices(cls, field: str, selections: dict) -> list[tuple[str, str]]:
        """Live district list for the given hpid, once it is known.

        Implements the config_params.cascading_select() contract. hpid is not a
        cascade level itself (it comes from the region the user picked, or is
        typed by hand), so this reads it from ``selections`` the same way
        abfall_io reads its ``key`` (see config_flow's cascade level context).
        """
        if field != "district":
            return []
        hpid = selections.get("hpid")
        if not hpid:
            return []
        realm = _resolve_realm(hpid, selections.get("realmid"))
        if realm is None:
            return []
        return list_districts(hpid, realm)
