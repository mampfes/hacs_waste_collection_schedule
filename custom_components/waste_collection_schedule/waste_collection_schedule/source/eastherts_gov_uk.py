from typing import ClassVar, final

from waste_collection_schedule import date_parsers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import uprn
from waste_collection_schedule.service.AchieveForms import (
    AchieveFormsDynamicRowsPreprocessor,
    AchieveFormsRetriever,
    AchieveFormsRowsParser,
    LookupStep,
)
from waste_collection_schedule.transformers import RowTransformer

_HOSTNAME = "eastherts-self.achieveservice.com"
# The bin form's page, which embeds the ticket its lookup requires.
_FORM_PAGE = (
    f"https://{_HOSTNAME}/en/AchieveForms/?form_uri=sandbox-publish://"
    "AF-Process-98782935-6101-4962-9a55-5923e76057b6/"
    "AF-Stage-dcd0ec18-dfb4-496a-a266-bd8fadaa28a7/definition.json"
    "&redirectlink=/en&cancelRedirectLink=/en&consentMessage=yes"
)
# "<Bin>NextDate" is "Wednesday 11th November" (no year): its next occurrence.
_NEXT_DATE = date_parsers.without_ordinals(date_parsers.next_weekday("%A %d %B"))
# "<Bin>LastDateRaw" is an ISO timestamp ("2026-11-04T06:00:00+00:00"); only its
# date part is meaningful, as in the portal's own display logic.
_LAST_DATE = date_parsers.auto
_ANY_DATE = date_parsers.first_of(_NEXT_DATE, _LAST_DATE)


@final
class Source(BaseSource):
    TITLE = "East Herts Council"
    DESCRIPTION = "Source for www.eastherts.gov.uk services for East Herts Council."
    URL = "https://www.eastherts.gov.uk"
    COUNTRY = "uk"
    RAISE_ON_EMPTY = True
    WASTE_TYPES: ClassVar[list] = [
        wt.FOOD_WASTE,
        wt.GENERAL_WASTE,
        wt.PAPER,
        wt.RECYCLABLES,
    ]

    TEST_CASES: ClassVar[dict] = {
        "UPRN only": {"uprn": "100080738904"},
        "UPRN 10033104539": {"uprn": "10033104539"},
    }

    PARAMS = (uprn(),)

    HOWTO: ClassVar[dict] = {
        "en": (
            "You can find your UPRN by visiting https://www.findmyaddress.co.uk/ "
            "and entering in your address details."
        ),
    }

    retrieve = AchieveFormsRetriever(
        hostname=_HOSTNAME,
        initial_url=_FORM_PAGE,
        steps=[
            LookupStep(
                "6accfd6441228",
                section="Collection Days",
                form_values=lambda ctx, source: {
                    "inputUPRN": {"value": source.params["uprn"]}
                },
                no_retry="true",
            ),
        ],
    )
    parse = AchieveFormsRowsParser()
    # One row with a "<Bin>NextDate" per bin ("Tuesday 6th October") and a
    # "<Bin>LastDateRaw" (ISO timestamp). keep_today uses the latter only when
    # it is today's collection and NextDate is not already today.
    preprocess = AchieveFormsDynamicRowsPreprocessor(
        r"^(.+?)(?:NextDate|LastDateRaw)$",
        parse_date=_ANY_DATE,
        keep_today=("LastDateRaw", "NextDate"),
    )
    transform = RowTransformer(
        type_value_map={
            "Refuse": wt.GENERAL_WASTE,
            "Recycling": wt.RECYCLABLES,
            "Paper": wt.PAPER,
            "Food": wt.FOOD_WASTE,
            "GW": wt.GARDEN_WASTE,
        },
    )
