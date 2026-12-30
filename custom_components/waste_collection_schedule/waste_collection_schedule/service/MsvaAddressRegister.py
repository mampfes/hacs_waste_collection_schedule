"""Pick one property out of the address register msva.se publishes.

The MSVA "När kommer sopbilen?" widget downloads every address with its next
pickups in one request and matches in the browser, so the matching happens here.
"""

from collections.abc import Callable, Iterable
from typing import Any

from waste_collection_schedule import lookups
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.exceptions import (
    SourceArgumentRequiredWithSuggestions,
)
from waste_collection_schedule.preprocessors import Preprocessor

Record = dict[str, Any]


def _group(
    records: Iterable[Record], key: Callable[[Record], Any]
) -> dict[str, list[Record]]:
    groups: dict[str, list[Record]] = {}
    for record in records:
        groups.setdefault(str(key(record) or "").strip(), []).append(record)
    return groups


def _compact(value: object) -> str:
    """Ignore case and spacing, so "854 61" matches "85461"."""
    return "".join(str(value).split()).casefold()


def _address_field(field: str) -> Callable[[Record], Any]:
    return lambda record: record["address"].get(field)


class SelectAddress(Preprocessor[Any, Any]):
    """Keep the records of the configured property.

    Narrows by ``street``, ``house_number`` and ``postal_code`` in turn, so a
    miss names the argument that is wrong and lists the values that would work.
    ``additional_information`` (a house letter or unit) is only needed when the
    number has several units and none of them is unlabelled.
    """

    def __call__(
        self, records: Any, source: "BaseSource | None" = None
    ) -> list[Record]:
        params = source.params if source is not None else {}
        matches: list[Record] = records
        for argument, field in (
            ("street", "street"),
            ("house_number", "houseNumber"),
            ("postal_code", "postalCode"),
        ):
            matches = lookups.resolve(
                _group(matches, _address_field(field)),
                params.get(argument),
                argument=argument,
                normalize=_compact,
            )

        units = _group(matches, lambda record: record.get("additionalInformation"))
        unit = str(params.get("additional_information") or "").strip()
        if not unit:
            if "" in units:
                return units[""]
            if len(units) == 1:
                return matches
            raise SourceArgumentRequiredWithSuggestions(
                "additional_information",
                "this house number has several units; please name one.",
                sorted(units),
            )
        return lookups.resolve(
            units, unit, argument="additional_information", normalize=_compact
        )
