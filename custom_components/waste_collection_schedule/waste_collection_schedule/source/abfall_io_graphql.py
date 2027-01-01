from typing import ClassVar, final

from waste_collection_schedule import field_terms, regions
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import (
    api_key,
    cascading_select,
    waste_types,
)
from waste_collection_schedule.service.AbfallIOGraphQL import (
    AbfallIoGraphQLParser,
    AbfallIoGraphQLRetriever,
    list_choices,
)
from waste_collection_schedule.transformers import JsonTransformer

# Declarative source on the abfall.io v3 GraphQL components (AbfallIoGraphQL-
# Retriever + AbfallIoGraphQLParser). The transformer turns each appointment into a
# Collection, resolving the waste-type name through the shared multilingual
# vocabulary. The provider registry lives here, in the source that owns it.


# Providers on this platform name the same bin in many local ways: with a
# frequency or volume suffix ("Restmüll (2-wöchentlich)", "Restmüll 120l/240l"),
# with a village ("Schadstoffe Hüfingen") or by colour ("Braune Tonne"). Reduce
# such a label to its core term so the map below resolves it; anything else
# passes through unchanged to the shared vocabulary.
_TYPE_VALUE_MAP = {
    "restmüll": wt.GENERAL_WASTE,
    "bioabfall": wt.ORGANIC,
    "altpapier": wt.PAPER,
    "schadstoff": wt.HAZARDOUS,
    # Deadline and fee reminders are calendar entries, not collections.
    "keine abfuhr": None,
}


def _clean(label: str) -> str:
    text = label.lower()
    if "fristende" in text or "fälligkeit" in text:
        return "keine abfuhr"
    if "restmüll" in text or "restabfall" in text:
        return "restmüll"
    if (
        "biomüll" in text
        or "bioabfall" in text
        or "biotonne" in text
        or "komposttonne" in text
        or "braune tonne" in text
    ):
        return "bioabfall"
    if text.startswith("papier"):
        return "altpapier"
    if "schadstoff" in text:
        return "schadstoff"
    # AVR Kommunal names its bins by product and size ("Glasbox", "Grüne Tonne
    # plus 2-/4-Radbehälter 14-täglich"); "Grüne Tonne plus" takes packaging and
    # paper together.
    if text.startswith("glasbox"):
        return "glas"
    if text.startswith("grüne tonne plus"):
        return "wertstoffe"
    # ZAOE names its packaging bins by size ("Gelbe Tonne 1.100l Behälter").
    if text.startswith("gelbe tonne"):
        return "wertstoffe"
    if text.startswith("sperrmüll"):
        return "sperrmüll"
    if text.startswith("alttextilien"):
        return "alttextilien"
    return label


@final
class Source(BaseSource):
    TITLE = "Abfall.IO / AbfallPlus (GraphQL)"
    DESCRIPTION = "Source for AbfallPlus.de waste collection using the v3 GraphQL API."
    URL = "https://www.abfallplus.de"
    COUNTRY = "de"
    RAISE_ON_EMPTY = True
    # Canonical types observed across the registered providers; the transformer
    # resolves each provider's German labels through the shared vocabulary.
    WASTE_TYPES: ClassVar[list] = [
        wt.BULKY_WASTE,
        wt.ELECTRONICS,
        wt.GARDEN_WASTE,
        wt.GENERAL_WASTE,
        wt.GLASS,
        wt.HAZARDOUS,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.TEXTILES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Altlandsberg": {
            "key": "efb75cbd1f08fae1d4e47ae72a85c655",
            "idHouseNumber": 4136,
        },
        "Strausberg": {
            "key": "efb75cbd1f08fae1d4e47ae72a85c655",
            "idHouseNumber": 5985,
        },
        "Graz (Rudersdorfer Straße 60)": {
            "key": "1c230a689579b6d3ddb9ceb5a56c6072",
            "idHouseNumber": 31972,
        },
        "Landkreis Reutlingen, Wannweil, Bahnhofstraße 5": {
            "key": "15f69fab91c4cae50d9dbb5bcfd383f0",
            "idHouseNumber": 58444,
        },
        "Entsorgungsbetriebe Essen": {
            "key": "51be67f3758f1fb57b420efe065c0663",
            "idHouseNumber": 74629,
        },
        "KELL Kommunalentsorgung Landkreis Leipzig GmbH, Großpösna": {
            "key": "0d7a92192ba3ae914c028ac37d73e222",
            "idHouseNumber": 1257,
        },
        "Wirtschaftsbetriebe Duisburg (WBD), Buchholz, Altenbrucher Damm 8": {
            "key": "80acad6c77fe9342ebafad29a8c58bf6",
            "idHouseNumber": 72827,
        },
        "Landkreis Göttingen, Scheden": {
            "key": "4b5702d771c82b611c386ebbc7629026",
            "idHouseNumber": 641,
        },
        "Landkreis Böblingen, Böblingen, Dagersheim": {
            "key": "76bdaac8568082d77e7a90cb41129f9b",
            "idHouseNumber": 1057,
        },
        "ASG Nordsachsen, Delitzsch-Beerendorf": {
            "key": "2085afd95285e645e15ee9623d0c5172",
            "idHouseNumber": 360435,
        },
        "Schwarzwald-Baar-Kreis, Königsfeld": {
            "key": "30628292bdd8b43db86a48f7e0d85f85",
            "idHouseNumber": 16437,
        },
        "ASO Abfall-Service Osterholz, Osterholz-Scharmbeck, Ahrensfelder Damm 4": {
            "key": "8b016df0116d1d5094fa339bebea0c65",
            "idHouseNumber": 6644,
        },
        # The whole cascade, as the config flow stores it.
        "ASO Abfall-Service Osterholz, Lübberstedt, Kampstraße 5": {
            "key": "8b016df0116d1d5094fa339bebea0c65",
            "idCity": 2654,
            "idDistrict": 24527,
            "idStreet": 24565,
            "idHouseNumber": 24717,
        },
        "AWG Calw, Altensteig, Altensteigdorf": {
            "key": "0813ea99f520c462373386564a99a51e",
            "idHouseNumber": 14814,
        },
        "Landkreis Bayreuth, Ahorntal, Adlitz": {
            "key": "41cec8bb0482f3002c699cc11a9ea678",
            "idHouseNumber": 360487,
        },
        "Landkreis Ostallgäu, Aitrang, Aggensteinstr.": {
            "key": "254ef8a2f4aa7cd1bff7f372d5dcfc53",
            "idHouseNumber": 10460,
        },
        "Landkreis Sigmaringen, Bad Saulgau, Adalbert-Stifter-Straße": {
            "key": "b24ea660ffd230210376afd62f54bdda",
            "idHouseNumber": 286,
        },
        "Landratsamt Traunstein, Altenmarkt a.d. Alz": {
            "key": "4f015b3440c907b8ed7d46fc0f09c02a",
            "idHouseNumber": 3309,
        },
        "Landkreis Limburg-Weilburg, Bad Camberg, Adolf-Just-Straße": {
            "key": "29727e74d11041d98df0c0d013a846c6",
            "idHouseNumber": 249,
        },
        "Landkreis Rottweil, Aichhalden, Ahornweg": {
            "key": "30f9958cb64ca47a83f40e0a738ddea0",
            "idHouseNumber": 18576,
        },
        "ZAOE, Pirna, Am Markt": {
            "key": "9742dc0df3b9e10f87b2e68d17a6c91f",
            "idHouseNumber": 1308,
        },
        "AVR Kommunal, Sinsheim, Dietmar-Hopp-Straße 8": {
            "key": "d844c959fa3b5e77aaefe2fd14686546",
            "idHouseNumber": 111056,
        },
        "REMONDIS Rheinland, Wilnsdorf, Niederdielfen, Ahornstraße": {
            "key": "1f4b995923bf4672893a59abbdd84b16",
            "idHouseNumber": 4115,
        },
    }

    # The config flow walks city -> (district) -> (street) -> (house number)
    # and stores the idHouseNumber the retriever reads as the last level, so a
    # configuration.yaml entry with only key + idHouseNumber keeps working.
    PARAMS = (
        api_key("key"),
        cascading_select(
            ("idCity", field_terms.CITY),
            ("idDistrict", field_terms.DISTRICT),
            ("idStreet", field_terms.STREET),
            ("idHouseNumber", field_terms.HOUSE_NUMBER),
        ),
        waste_types("wasteTypes"),
    )

    retrieve = AbfallIoGraphQLRetriever()
    parse = AbfallIoGraphQLParser()
    transform = JsonTransformer(
        date_key="date",
        type_key=lambda r: r["wasteType"]["name"],
        type_value_map=_TYPE_VALUE_MAP,
        clean=_clean,
    )

    REGIONS = regions.from_yaml(
        "abfall_io_graphql", country="country", key="service_id"
    )

    @classmethod
    def get_choices(cls, field: str, selections: dict) -> list[tuple[str, str]]:
        """Options for one cascade level given the levels chosen so far.

        Implements the config_params.cascading_select contract: (visible name,
        stored id) pairs walked live from the v3 GraphQL API, or [] when this
        level does not apply to the current selections.
        """
        key = selections.get("key")
        if not key:
            return []
        return list_choices(cls, str(key), field, selections)
