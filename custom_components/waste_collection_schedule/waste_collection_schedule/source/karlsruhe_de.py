"""City of Karlsruhe (karlsruhe.de).

Composes: :class:`~waste_collection_schedule.retrievers.FirstMatchRetriever`.
The city publishes the same ICS export on two load-balanced hosts
(``web4``/``web6``), and which one is live is only discoverable by asking, so
the source POSTs each in turn and keeps the first that comes back with events.
That candidate-fallback shape is now a shared retriever rather than a
source-local loop; everything else (``IcsParser`` + ``ICSTransformer``) is
standard.

The legacy comment recorded a ``SSLCertVerificationError`` with
``verify=True`` and worked around it with ``verify=False``. Re-checked live
during the pipeline conversion: both curl_cffi (browser impersonation) and
plain ``requests`` reach every host with default TLS verification now, so
``verify=False`` is not carried forward — the provider's certificate has
apparently since been fixed.
"""

from typing import ClassVar, final

from waste_collection_schedule import parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import house_number, street, text_field
from waste_collection_schedule.transformers import ICSTransformer

_API_URL = "https://web{i}.karlsruhe.de/service/abfall/akal/akal.php"


def _clean_first_segment(label: str) -> str:
    """Keep only the text before the first comma (legacy behaviour)."""
    return label.split(",")[0].strip()


def _has_events(response) -> bool:
    """True once a candidate answers with a populated calendar.

    A host that has not been given the file answers 200 with an empty calendar
    rather than an error, so the status code cannot tell the candidates apart.
    """
    return "BEGIN:VEVENT" in response.text


@final
class Source(BaseSource):
    TITLE = "City of Karlsruhe"
    DESCRIPTION = "Source for City of Karlsruhe."
    URL = "https://www.karlsruhe.de/"
    COUNTRY = "de"

    TEST_CASES: ClassVar[dict] = {
        "Östliche Rheinbrückenstraße 1": {
            "street": "Östliche Rheinbrückenstraße",
            "hnr": 1,
        },
        "Habichtweg 4": {"street": "Habichtweg", "hnr": 4},
        "Machstraße 5": {"street": "Machstraße", "hnr": 5},
        "Bernsteinstraße 10 ladeort 1": {
            "street": "Bernsteinstraße",
            "hnr": 10,
            "ladeort": 1,
        },
        "Bernsteinstraße 10 ladeort 2": {
            "street": "Bernsteinstraße",
            "hnr": 10,
            "ladeort": 2,
        },
    }

    PARAMS = (
        street("street"),
        house_number("hnr"),
        text_field("ladeort", label="Ladeort", optional=True),
    )

    retrieve = retrievers.FirstMatchRetriever(
        candidates=[4, 6],
        url=lambda candidate, **_: _API_URL.format(i=candidate),
        method="POST",
        data=lambda candidate, street, hnr, ladeort=None, **_: {
            "strasse_n": street,
            "hausnr": hnr,
            "ical": "+iCalendar",
            "ladeort": ladeort,
        },
        params=lambda candidate, hnr, **_: {"hausnr": hnr},
        accept=_has_events,
    )
    parse = parsers.IcsParser()
    transform = ICSTransformer(
        type_value_map={
            "Restmüll": wt.GENERAL_WASTE,
            "Bioabfall": wt.ORGANIC,
            "Papier": wt.PAPER,
            "Wertstoff": wt.RECYCLABLES,
            "Sperrmüllabholung": wt.BULKY_WASTE,
        },
        clean=_clean_first_segment,
    )
