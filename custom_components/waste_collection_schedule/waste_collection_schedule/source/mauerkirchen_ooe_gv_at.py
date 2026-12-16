from typing import ClassVar, final

from waste_collection_schedule import preprocessors
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import dropdown
from waste_collection_schedule.service.RiSKommunalAT import (
    RiSKommunalParser,
    RiSKommunalRetriever,
)
from waste_collection_schedule.transformers import ICSTransformer

_BASE_URL = "https://www.mauerkirchen.ooe.gv.at"
RESTABFALL_CADENCES = ["2-wöchentlich", "4-wöchentlich"]


def _keep_selected(record, source) -> bool:
    """Keep only the Restabfall cadence the household pays for.

    The town-wide calendar lists both Restabfall cadences; which one applies
    is the subscribed (billed) service, not an address property, so the
    user's ``restabfall`` selection decides. Non-Restabfall labels pass
    untouched. Runs before the transform, so it sees the raw labels.
    """
    _, label = record
    lowered = str(label).casefold()
    if "restabfall" not in lowered:
        return True
    cadence = str(source.params.get("restabfall") or "").casefold() if source else ""
    return lowered.endswith(cadence)


@final
class Source(BaseSource):
    TITLE = "Mauerkirchen"
    DESCRIPTION = "Source for Mauerkirchen, Austria."
    URL = _BASE_URL
    COUNTRY = "at"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@Switthle"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Restabfall 2-wöchentlich": {"restabfall": "2-wöchentlich"},
        "Restabfall 4-wöchentlich": {"restabfall": "4-wöchentlich"},
    }

    PARAMS = (dropdown("restabfall", RESTABFALL_CADENCES),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "Mauerkirchen publishes one town-wide waste calendar: every "
            "address follows the same schedule, so there is nothing to look "
            "up. Residual waste (Restabfall) is the one choice you have to "
            "make: it is collected either every two weeks or every four "
            "weeks, depending on which service your household subscribes to "
            "(i.e. pays for) — it is not a property of your address. Select "
            "'2-wöchentlich' (fortnightly) or '4-wöchentlich' (every four "
            "weeks) for the Restabfall service you pay for. All other waste "
            "types (Gelber Sack, Altpapier, Bioabfall) apply to every "
            "household."
        ),
        "de": (
            "Mauerkirchen veröffentlicht einen einzigen gemeindeweiten "
            "Müllkalender: alle Adressen folgen demselben Plan, daher gibt "
            "es nichts nachzuschlagen. Beim Restabfall haben Sie eine "
            "Auswahl zu treffen: Er wird entweder zweiwöchentlich oder "
            "vierwöchentlich abgeholt, je nachdem, welchen Dienst Ihr "
            "Haushalt gebucht hat (d. h. wofür Sie zahlen) — das ist keine "
            "Eigenschaft Ihrer Adresse. Wählen Sie '2-wöchentlich' oder "
            "'4-wöchentlich' für den Restabfall-Service, für den Sie "
            "zahlen. Alle anderen Abfallarten (Gelber Sack, Altpapier, "
            "Bioabfall) gelten für jeden Haushalt."
        ),
    }

    retrieve = RiSKommunalRetriever(
        base_url=_BASE_URL,
        query_params={
            "bdatum": "31.12.9999",
            "blnr": "",
            "gnr_search": "0",
            "menuonr": "227103803",
            "sprache": "1",
            "umkreis": "",
            "useronr": "0",
        },
        vdatum_today=True,
    )
    parse = RiSKommunalParser()
    preprocess = preprocessors.RowFilter(_keep_selected)

    # "Restabfall N-wöchentlich" is cadence-suffixed and does not match the
    # shared vocabulary's plain "restabfall" alias verbatim; Bioabfall,
    # Altpapier and Gelber Sack resolve unmapped.
    transform = ICSTransformer(
        type_value_map={
            "Restabfall 2-wöchentlich": wt.GENERAL_WASTE,
            "Restabfall 4-wöchentlich": wt.GENERAL_WASTE,
        },
    )
