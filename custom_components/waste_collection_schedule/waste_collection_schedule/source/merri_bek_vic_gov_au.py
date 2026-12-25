import re
from datetime import date
from typing import Any, ClassVar, final

from waste_collection_schedule import parsers, preprocessors, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import street_address
from waste_collection_schedule.date_parsers import for_format
from waste_collection_schedule.exceptions import SourceArgumentNotFound
from waste_collection_schedule.service.ArcGis import ArcGisQueryError
from waste_collection_schedule.transformers import RowTransformer

# Three requests, mirroring the council's calendar page:
# 1. an ArcGIS FeatureServer resolves the address to a point and rate/zone codes;
# 2. the current year's calendar page carries the CMS page id, which selects the
#    date range AddressDetails answers with (an old id serves an expired range);
# 3. Merri-bek's AddressDetails REST API returns the schedule.

FEATURE_QUERY_URL = "https://services-ap1.arcgis.com/GjgB2AceLD14EccZ/arcgis/rest/services/WasteServices4Bin/FeatureServer/0/query"
CALENDAR_PAGE_URL = "https://www.merri-bek.vic.gov.au/living-in-merri-bek/waste-and-recycling/bins-and-collection-services/waste-calendar"
ADDRESS_DETAILS_URL = "https://www.merri-bek.vic.gov.au/api/AddressDetails"

# AddressDetails response key -> waste-type key emitted for that key's dates.
ALL_BIN_DAYS = "allBinDays"
ALL_RECYCLE_DAYS = "allRecycleDays"
ALL_FOGO_DAYS = "allFogoDays"
ALL_GLASS_DAYS = "allGlassDays"

_TYPE_MAP = {
    ALL_BIN_DAYS: wt.GENERAL_WASTE,
    ALL_RECYCLE_DAYS: wt.RECYCLABLES,
    ALL_FOGO_DAYS: wt.ORGANIC,
    ALL_GLASS_DAYS: wt.GLASS,
}


def _lookup_params(*_: Any, address: str) -> dict[str, str]:
    escaped = address.replace("'", "''")
    return {
        "where": f"EZI_Address LIKE '{escaped}%'",
        "outFields": (
            "EZI_Address,Waste_Rate_Code,Recycling_Rate_Code,"
            "FOGO_Rate_Code,Glass_Rate_Code,Day,Zone,GlassWeek"
        ),
        "returnGeometry": "true",
        # AddressDetails takes MGA zone 55 coordinates.
        "outSR": "28355",
        "f": "json",
    }


def _pick_feature(response: Any, *_: Any, address: str) -> dict:
    body = response.json()
    # ArcGIS reports failures (e.g. "Token Required") with HTTP 200.
    if "error" in body:
        raise ArcGisQueryError(f"Merri-bek address lookup failed: {body['error']}")
    features = body.get("features")
    if not features:
        raise SourceArgumentNotFound("address", address)
    return features[0]


def _calendar_page_url(*_: Any, **__: Any) -> str:
    return f"{CALENDAR_PAGE_URL}{date.today():%y}/"


def _pick_page_id(response: Any, *_: Any, **__: Any) -> str:
    match = re.search(r'id="pageId"[^>]*value="(\d+)"', response.text)
    if not match:
        raise ValueError("No page id found on the Merri-bek waste calendar page")
    return match.group(1)


def _schedule_params(feature: dict, page_id: str, **_: Any) -> dict[str, Any]:
    attr = feature["attributes"]
    geom = feature["geometry"]
    params = {
        "xPoint": geom["x"],
        "yPoint": geom["y"],
        "wasteDay": attr["Day"],
        "wasteRateCode": attr["Waste_Rate_Code"],
        "recycleRateCode": attr["Recycling_Rate_Code"],
        "fogoRateCode": attr["FOGO_Rate_Code"],
        "glassRateCode": attr["Glass_Rate_Code"],
        "zone": attr["Zone"],
        "glassWeekNumber": attr["GlassWeek"],
        "address": attr["EZI_Address"],
        "cpage": page_id,
    }
    # The website sends a missing code as an empty value, not "None".
    return {key: "" if value is None else value for key, value in params.items()}


@final
class Source(BaseSource):
    TITLE = "Merri-bek City Council"
    DESCRIPTION = "Source for Merri-bek City Council (VIC) rubbish collection."
    URL = "https://www.merri-bek.vic.gov.au"
    COUNTRY = "au"
    RAISE_ON_EMPTY = True

    TEST_CASES: ClassVar[dict] = {
        "Monday": {"address": "1 Vincent Street Oak Park 3046"},
        "Tuesday": {"address": "10 Gaffney Street Coburg North 3058"},
    }

    PARAMS = (street_address(),)

    retrieve = retrievers.LookupChainRetriever(
        steps=(
            retrievers.Lookup(
                FEATURE_QUERY_URL,
                params=_lookup_params,
                pick=_pick_feature,
                raise_for_status=True,
            ),
            retrievers.Lookup(
                _calendar_page_url, pick=_pick_page_id, raise_for_status=True
            ),
        ),
        url=ADDRESS_DETAILS_URL,
        params=_schedule_params,
        raise_for_status=True,
    )
    # AddressDetails answers with a single-element list whose one object holds a
    # date array per round; the arrays repeat a date when a round is listed
    # twice, hence the Deduplicate.
    parse = parsers.KeyedDateListsParser(0, fields=_TYPE_MAP)
    preprocess = preprocessors.Deduplicate()
    transform = RowTransformer(
        parse_date=for_format("%d-%m-%Y"),
        type_value_map=_TYPE_MAP,
    )
