from typing import ClassVar, final

from waste_collection_schedule import preprocessors
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.source.kaw_mainz_bingen_de import Source as KawSource


@final
class Source(BaseSource):
    TITLE = "Abfallwirtschaftsbetrieb LK Mainz-Bingen (Deprecated)"
    DESCRIPTION = "Deprecated source for Abfallwirtschaftsbetrieb LK Mainz-Bingen. Please use Müllmax (muellmax_de) with service Mzb instead."
    TEST_CASES: ClassVar[dict] = {
        "Stadt Ingelheim Ingelheim Süd": {"ort": "Ingelheim Süd"},
        "Verbandsgemeinde Rhein-Selz, Mommenheim": {"ort": "mOmMenHeiM"},
        "Stadt Bingen, Bingen-Stadt": {"ort": "Bingen-Stadt"},
    }
    URL = KawSource.URL
    COUNTRY = "de"
    ERROR_TEST_CASES: ClassVar[dict] = {"Unknown town": {"ort": "zzzznotreal"}}
    PARAMS = KawSource.PARAMS
    WASTE_TYPES = KawSource.WASTE_TYPES
    HOWTO: ClassVar[dict] = {
        "en": "This legacy source name remains deprecated: KAW moved the calendar of Landkreis Mainz-Bingen to Müllmax. Use muellmax_de with service Mzb and mm_frm_ort_sel set to your town as in the Ort list of https://www.muellmax.de/abfallkalender/mzb/res/MzbStart.php. Existing bezirk, ort and saved strasse arguments remain accepted; only ort is used. Sources set up in the UI are switched to muellmax_de automatically (same entities); YAML configurations have to be changed by hand."
    }
    retrieve = KawSource.retrieve
    parse = KawSource.parse
    # Its own notice only: KawSource.preprocess would add the kaw_mainz_bingen_de one.
    preprocess = preprocessors.LogOnce(
        "awb_mainz_bingen_de is deprecated; use muellmax_de with service Mzb instead",
        logger=__name__,
    )
    transform = KawSource.transform
