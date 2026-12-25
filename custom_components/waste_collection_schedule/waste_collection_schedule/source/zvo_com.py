"""ZVO Entsorgung - Zweckverband Ostholstein."""

from typing import ClassVar, final

from waste_collection_schedule import field_terms, regions
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import text_field
from waste_collection_schedule.service.ZvoCalendar import ZvoCalendarRetriever
from waste_collection_schedule.transformers import RowTransformer


@final
class Source(BaseSource):
    TITLE = "ZVO Entsorgung - Zweckverband Ostholstein"
    DESCRIPTION = "Source for ZVO waste collection schedule in Ostholstein, Germany."
    URL = "https://www.zvo.com"
    COUNTRY = "de"
    TEST_CASES: ClassVar[dict] = {
        "Bad Schwartau, Lindenstraße 1": {
            "city": "Bad Schwartau",
            "street": "Lindenstraße",
            "housenumber": "1",
        },
        "Eutin, Bahnhofstraße": {
            "city": "Eutin",
            "street": "Bahnhofstraße",
            "housenumber": "1",
        },
        "Curau (a district of Stockelsdorf)": {
            "city": "Stockelsdorf",
            "street": "Alter Kirchweg",
            "housenumber": "1",
        },
        "Ahrensbök, Plöner Straße 75": {
            "city": "Ahrensbök",
            "street": "Plöner Straße",
            "housenumber": "75",
        },
        "Malente, Bahnhofstraße 1": {
            "city": "Malente",
            "street": "Bahnhofstraße",
            "housenumber": "1",
        },
    }
    HOWTO: ClassVar[dict[str, str]] = {
        "en": "Find your city, street and house number at "
        "https://www.zvo.com/abfuhrkalender. The house number decides which "
        "round your street is collected on. Smaller villages are districts of "
        "their municipality in this calendar, so search for the municipality "
        "when your village is not found (Curau, for example, is under "
        "Stockelsdorf).",
        "de": "Finden Sie Ihren Ort, Ihre Straße und Ihre Hausnummer unter "
        "https://www.zvo.com/abfuhrkalender. Die Hausnummer entscheidet, auf "
        "welcher Tour Ihre Straße abgefahren wird. Kleinere Orte sind in "
        "diesem Kalender Ortsteile ihrer Gemeinde; suchen Sie nach der "
        "Gemeinde, wenn Ihr Ort nicht gefunden wird (Curau gehört zum "
        "Beispiel zu Stockelsdorf).",
    }
    RAISE_ON_EMPTY = True

    PARAMS = (
        text_field("city", term=field_terms.MUNICIPALITY),
        text_field("street", term=field_terms.STREET),
        text_field("housenumber", term=field_terms.HOUSE_NUMBER),
    )
    REGIONS = regions.from_yaml("zvo_com", country="country")
    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown city": {
            "city": "__unknown_city__",
            "street": "Lindenstraße",
            "housenumber": "1",
        }
    }
    WASTE_TYPES: ClassVar[list] = [
        wt.RECYCLABLES,
        wt.ORGANIC,
        wt.GENERAL_WASTE,
        wt.PAPER,
        wt.GARDEN_WASTE,
    ]
    retrieve = ZvoCalendarRetriever()
    parse = staticmethod(lambda rows, source: rows)
    transform = RowTransformer(
        type_value_map={
            "Gelbe Tonne": wt.RECYCLABLES,
            "Biotonne": wt.ORGANIC,
            "Restmülltonne": wt.GENERAL_WASTE,
            "Papiertonne": wt.PAPER,
            "Tannenbaumabfuhr": wt.GARDEN_WASTE,
        },
        carry_raw_label=True,
    )
