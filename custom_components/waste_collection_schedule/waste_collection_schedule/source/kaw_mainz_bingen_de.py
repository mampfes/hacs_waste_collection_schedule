from typing import ClassVar, final

from waste_collection_schedule import preprocessors
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import municipality
from waste_collection_schedule.service.MuellmaxDe import MuellmaxRetriever
from waste_collection_schedule.source.muellmax_de import Source as MuellmaxSource


@final
class Source(BaseSource):
    TITLE = "KAW Mainz und Mainz-Bingen AöR (Deprecated)"
    DESCRIPTION = "Deprecated source for KAW Mainz und Mainz-Bingen AöR. Please use Müllmax (muellmax_de) with service Mzb instead."
    URL = "https://kaw-mainz-bingen.de/lk/abfuhrtermine"
    COUNTRY = "de"
    TEST_CASES: ClassVar[dict] = {
        "Stadt Ingelheim Ingelheim Süd": {"ort": "Ingelheim Süd"},
        "Verbandsgemeinde Rhein-Selz, Mommenheim": {"ort": "mOmMenHeiM"},
        "Stadt Bingen, Bingen-Stadt": {"ort": "Bingen-Stadt"},
    }
    PARAMS = (municipality("ort"),)
    # What KAW's Müllmax calendar yields, not all that muellmax_de's map can.
    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.ORGANIC,
        wt.PAPER,
        wt.RECYCLABLES,
        wt.HAZARDOUS,
    ]
    # KAW moved the calendar of Landkreis Mainz-Bingen to Müllmax (service id
    # "Mzb", #8400), which selects it by town alone. BaseSource still accepts the
    # saved legacy `bezirk` and `strasse` kwargs, so existing configurations keep
    # working; neither is offered as a UI field any more.
    HOWTO: ClassVar[dict] = {
        "en": "This source is deprecated: KAW moved the calendar of Landkreis Mainz-Bingen to Müllmax. Use muellmax_de with service Mzb and mm_frm_ort_sel set to your town as in the Ort list of https://www.muellmax.de/abfallkalender/mzb/res/MzbStart.php. Existing bezirk, ort and saved strasse arguments remain accepted; only ort is used. Sources set up in the UI are switched to muellmax_de automatically (same entities); YAML configurations have to be changed by hand."
    }

    retrieve = MuellmaxRetriever(service="Mzb", city="ort")
    parse = MuellmaxSource.parse
    preprocess = preprocessors.LogOnce(
        "kaw_mainz_bingen_de is deprecated; use muellmax_de with service Mzb instead",
        logger=__name__,
    )
    transform = MuellmaxSource.transform
