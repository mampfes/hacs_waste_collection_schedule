"""The ``com_sita`` schedule component of prezero-bielsko.pl (formerly SITA).

One endpoint, ``/harmonogramy/index.php?option=com_sita``, answers every lookup
and the schedule itself, each for the year in its ``rok`` field. The schedule
reads ``eval({"dane": [{"data_m": "01", "data_d": "15", "rodzaj": "gabaryty"},],
"data_akt": "17-12-2026 12:54"})``: days without a year, and the time the
schedule was last updated.

A year that is not published is not refused. The endpoint answers it with the
schedule of 2023, which would put wrong dates in the calendar, and only the old
``data_akt`` tells the two apart. :class:`SitaScheduleParser` therefore takes the
year from the request URL and rejects a schedule last updated before the year
preceding it.
"""

import datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urlsplit

from requests import Response

from waste_collection_schedule.parsers import Parser, eval_json

if TYPE_CHECKING:
    from waste_collection_schedule.base_source import BaseSource


class SitaScheduleParser(Parser["list[dict[str, Any]]"]):
    """The rows of one year's schedule, each with its full ``date``.

    Request the schedule with GET, so that ``rok`` is part of the response URL.
    Raises ``ValueError`` for a year the provider has not published. Wrap it in
    ``EachResponse(..., skip_failures_from=1)`` behind a ``YearlyRetriever``:
    next year's schedule is optional, this year's is not.
    """

    def __call__(
        self, response: Response, source: "BaseSource | None" = None
    ) -> "list[dict[str, Any]]":
        reply = eval_json(response)
        year = int(parse_qs(urlsplit(str(response.url)).query)["rok"][0])
        updated = datetime.datetime.strptime(reply["data_akt"], "%d-%m-%Y %H:%M")
        if updated.year < year - 1:
            raise ValueError(
                f"the {year} schedule is not published: the provider answered with "
                f"one last updated on {updated.date()}"
            )
        return [
            {
                **row,
                "date": datetime.date(year, int(row["data_m"]), int(row["data_d"])),
            }
            for row in reply["dane"]
        ]
