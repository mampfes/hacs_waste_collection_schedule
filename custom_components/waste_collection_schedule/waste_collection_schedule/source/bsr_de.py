import datetime
from typing import Any, ClassVar, final

from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.collection import Collection
from waste_collection_schedule.config_params import text_field
from waste_collection_schedule.parsers import JsonParser
from waste_collection_schedule.preprocessors import FlattenGroups
from waste_collection_schedule.retrievers import HttpGetRetriever

# Berliner Stadtreinigungsbetriebe (BSR) publishes a per-address collection
# schedule behind an OData endpoint keyed by a "schedule_id" (AddrKey). The
# response carries a ``dates`` object mapping an ISO date to a list of pickups;
# each pickup names a category code and the disposal company. We resolve each
# code onto a canonical WasteType, preserving the original label verbatim when a
# non-BSR company runs the round (so the user still sees who is collecting).

ENDPOINT_PICKUPS = "https://umnewforms.bsr.de/p/de.bsr.adressen.app/abfuhrEvents"
FILTERTEMPLATE_PICKUPS = (
    "AddrKey eq '{id}' and "
    "DateFrom eq datetime'{year_from}-{month:02d}-01T00:00:00' and "
    "DateTo eq datetime'{year_to}-{month:02d}-01T00:00:00'"
)

# BSR category code -> (canonical WasteType, German display label). The label is
# the verbatim text BSR uses; it is carried along when another company runs
# the round, so the codes map straight to a type here rather than going through
# the shared resolver. Names for the commercial/public codes come from the
# "divisionTitle" map in the bsr.de website bundle. A ``None`` type has no
# canonical match and keeps its label verbatim via ``wt.preserved``.
_CATEGORIES: dict[str, tuple[wt.WasteType | None, str]] = {
    "BI": (wt.ORGANIC, "Biogut"),
    "HM": (wt.GENERAL_WASTE, "Hausmüll"),
    "LT": (wt.GARDEN_WASTE, "Laubtonne"),
    "WS": (wt.RECYCLABLES, "Wertstoffe"),
    "WB": (wt.GARDEN_WASTE, "Weihnachtsbaum"),
    "BM": (wt.GENERAL_WASTE, "Restabfall"),
    "BB": (wt.ORGANIC, "Bioabfall"),
    "BK": (wt.ORGANIC, "Bioabfall Gewerbe"),
    "IK": (wt.ORGANIC, "Bioabfall Gewerbe"),
    "WG": (wt.RECYCLABLES, "Leichtverpackung"),
    "WT": (wt.RECYCLABLES, "Wertstoffe"),
    "MT": (wt.HAZARDOUS, "Medi-Tonne"),
    "IG": (None, "Industrie-/Gewerbeabfall"),
    "GA": (None, "Gewerbeabfall"),
}


def _filter(schedule_id: str, **_: Any) -> dict[str, str]:
    now = datetime.datetime.now()
    return {
        "filter": FILTERTEMPLATE_PICKUPS.format(
            id=schedule_id,
            year_from=now.year,
            month=now.month,
            year_to=now.year + 1,
        )
    }


@final
class Source(BaseSource):
    TITLE = "Berliner Stadtreinigungsbetriebe"
    DESCRIPTION = "Source for Berliner Stadtreinigungsbetriebe waste collection."
    URL = "https://bsr.de"
    COUNTRY = "de"
    # An empty result for a valid schedule_id is a genuine "no collections in the
    # window" answer, but the schedule_id is the only address-lookup input, so a
    # typo yields nothing useful — raise to surface a clear error in the UI.
    RAISE_ON_EMPTY = True
    # classify() may preserve an unknown company-suffixed label, so the produced
    # set is open-ended beyond the canonical types the codes resolve to.
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.ORGANIC,
        wt.GARDEN_WASTE,
        wt.HAZARDOUS,
    ]

    HOWTO: ClassVar[dict] = {
        "en": (
            "Visit https://www.bsr.de/abfuhrkalender and enter your street "
            "(Straße) and house number (Hausnummer) in the form (you may need "
            "to pick your postal code from a list). You'll then see a calendar "
            'with your pickup dates. Click the "Downloads" button directly '
            "above the calendar, then hover your mouse over either of the two "
            "links in the popup (PDF or ICS) and read the link shown at the "
            "very bottom of your browser window: part of it is a 24-digit "
            "number - that's your schedule_id. On some browsers you can "
            "instead right-click a link and copy its address to read the "
            "number from there."
        ),
        "de": (
            "Gehen Sie zu https://www.bsr.de/abfuhrkalender und geben Sie Ihre "
            "Straße und Hausnummer in das Formular ein (ggf. müssen Sie Ihre "
            "Postleitzahl aus einer Liste auswählen). Anschließend sehen Sie "
            "einen Kalender mit Ihren Abholterminen. Klicken Sie auf die "
            "Schaltfläche „Downloads“ direkt oberhalb des Kalenders, fahren "
            "Sie dann mit der Maus über einen der beiden Links im Popup (PDF "
            "oder ICS) und lesen Sie den Link am unteren Rand Ihres "
            "Browserfensters ab: Ein Teil davon ist eine 24-stellige Zahl - "
            "das ist Ihre schedule_id. In manchen Browsern können Sie "
            "stattdessen mit der rechten Maustaste auf einen Link klicken und "
            "die Adresse kopieren, um die Nummer daraus abzulesen."
        ),
    }

    TEST_CASES: ClassVar[dict] = {
        "Hufeland_45a": {"schedule_id": "04901100010300413840045A"},
        "Marktstr_1": {"schedule_id": "049011000105000297900010"},
        "Rathausstr_15": {"schedule_id": "049011000101004480500150"},
    }

    PARAMS = (text_field("schedule_id", "Schedule id"),)

    retrieve = HttpGetRetriever(url=ENDPOINT_PICKUPS, params=_filter)
    parse = JsonParser("dates")
    # ``dates`` maps an ISO date to a list of pickups; flatten to one record per
    # pickup so classify() handles each individually. Each pickup repeats its own
    # date in ``serviceDate_actual``, so dropping the grouping key loses nothing.
    preprocess = FlattenGroups()

    def classify(self, record: dict[str, Any]) -> Collection | None:
        date = datetime.datetime.strptime(
            record["serviceDate_actual"], "%d.%m.%Y"
        ).date()
        waste_type, label = _CATEGORIES.get(
            record["category"],
            (None, f"Unbekannter Müll ({record['category']})"),
        )
        company = record.get("disposalComp")
        if company and company != "BSR":
            # Another company runs this round: keep the company-tagged label
            # visible and filterable next to the canonical type.
            tagged = f"{label} ({company})"
            collection = Collection(
                date=date, waste_type=waste_type or wt.preserved(tagged)
            )
            collection.set_description_from_raw_label(tagged)
            return collection
        return Collection(date=date, waste_type=waste_type or wt.preserved(label))
