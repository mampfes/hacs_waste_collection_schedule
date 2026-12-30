"""A UK council "Next.js bins portal" (``/api/getPropertySearch``).

Shropshire (bins.shropshire.gov.uk) runs it: a Next.js front end over a small
JSON API that every council deployment shares and tells apart by a numeric
``councilId`` (Shropshire is ``"32"``)::

    retrieve = bins_portal_retriever(API, council_id="32")
    parse = parsers.JsonParser("activeServices")
    preprocess = ExplodeList(upcoming_dates, into="date")
    transform = JsonTransformer(date_key="date", type_key="serviceName", ...)

``getPropertySearch`` (a postcode) lists the properties as
``{name, id, uprn}``; ``getCollectionDays`` (the property ``id``) lists the
active services, each with its schedule. Both are unauthenticated POSTs.
"""

from typing import Any

from waste_collection_schedule import retrievers
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentNotFoundWithSuggestions,
)


def _pick_point_id(
    response: Any,
    *keys: Any,
    postcode: str,
    address: str | None = None,
    uprn: str | None = None,
    **_: Any,
) -> str:
    """The property id for the configured UPRN or address within the postcode."""
    properties = response.json().get("data") or []
    if not properties:
        raise SourceArgumentNotFound("postcode", postcode)
    if uprn:
        matches = [p for p in properties if str(p.get("uprn")) == str(uprn)]
    elif address:
        wanted = " ".join(address.lower().split())
        matches = [
            p for p in properties if wanted in " ".join(p["name"].lower().split())
        ]
    else:
        matches = properties
    if len(matches) == 1:
        return str(matches[0]["id"])
    raise SourceArgumentNotFoundWithSuggestions(
        "uprn" if uprn else "address",
        uprn or address or "",
        [p["name"] for p in (matches or properties)],
    )


def bins_portal_retriever(api_url: str, council_id: str) -> retrievers.Request:
    """Resolve the postcode to a property, then fetch its collection days."""
    return retrievers.Request(
        f"{api_url}/getCollectionDays",
        method="POST",
        json=lambda point_id, **_: {
            "councilId": council_id,
            "pointId": point_id,
            "pointType": "PointAddress",
        },
        before=(
            retrievers.Lookup(
                f"{api_url}/getPropertySearch",
                method="POST",
                json=lambda postcode, **_: {
                    "councilId": council_id,
                    "searchQuery": postcode,
                },
                pick=_pick_point_id,
            ),
        ),
    )


def upcoming_dates(service: Any, source: BaseSource | None = None) -> list[str]:
    """Dates of a collection service not yet completed (``ExplodeList`` key).

    Delivery services (bag deliveries) are not collections and give no dates.
    """
    if not str(service.get("serviceName", "")).endswith("Collection"):
        return []
    return [
        schedule["currentScheduledDate"]
        for schedule in service.get("serviceSchedules", [])
        if schedule.get("currentScheduledDate") and not schedule.get("completedDate")
    ]
