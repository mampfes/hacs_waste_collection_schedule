"""MieszkaniecINFO (2ClickPortal): the schedule page of Polish municipal portals.

Every municipality on the platform serves the same public page on its own
domain, ``https://<domain>/harmonogram-wywozu-odpadow/``. A drop-down lists every
address area as one entry, and picking one reloads the page with
``?street=<option id>`` and a card per waste type listing up to eight upcoming
dates. The form also asks for a house number, which the server does not use.

How an entry is worded is each municipality's own choice ("Stronno ul.
Łabędzia", "Dobiegniew, Szkolna", "Piastów"), so a source supplies the ``pick``
that finds the configured address in :func:`address_options`::

    _PAGE = MieszkaniecInfo.page("https://example.pl/harmonogram-wywozu-odpadow/")

    retrieve = MieszkaniecInfo.schedule(_PAGE, pick=_option_id)
    parse = MieszkaniecInfo.schedule_parser()
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from waste_collection_schedule import date_parsers, parsers
from waste_collection_schedule.retrievers import Lookup, Request

SCHEDULE_PATH = "/harmonogram-wywozu-odpadow/"


def page(url: Callable[..., str] | str) -> Request:
    """The page without an address chosen, which holds the drop-down."""
    return Request(url)


def schedule(address_page: Request, *, pick: Callable[..., str]) -> Request:
    """Resolve the address to its option id, then fetch its schedule page.

    A ``Request`` rather than a ``LookupChainRetriever``: the hosts rate limit
    bursts (HTTP 429 with a short Retry-After), which ``Request`` waits out.
    """
    url = address_page.url

    return Request(
        # The page's URL takes only the params, not the option id.
        (lambda _option_id, **params: url(**params)) if callable(url) else url,
        before=(Lookup(address_page, pick=pick),),
        params=lambda option_id, **_: {"street": option_id},
    )


def address_options(response: Any) -> dict[str, str]:
    """Drop-down entry -> option id, as listed on the page."""
    return {
        option.get_text(strip=True): str(option["value"])
        for option in parsers.HtmlParser('select[name="street"] option[value]')(
            response
        )
        if option["value"]
    }


def schedule_parser() -> parsers.HtmlLabelledDates:
    """``(date, waste type name)`` rows, one per date on each waste type's card."""
    return parsers.HtmlLabelledDates(
        "div.waste__container",
        label="div.waste__name",
        date="div.waste__value_container",
        date_pattern=r"\d{2}-\d{2}-\d{4}",
        all_dates=True,
        parse_date=date_parsers.for_format("%d-%m-%Y"),
    )
