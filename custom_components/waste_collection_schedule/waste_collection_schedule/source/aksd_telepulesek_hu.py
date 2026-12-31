"""A.K.S.D. Kft., the settlements around Debrecen (Hungary).

https://www.aksd.hu/dokumentumtar links one PDF per settlement and year, named in the
link text: "2027. évi hulladéknaptár - Álmosd". Létavértes and Nyíradony have one per
postal code ("Létavértes 4281"), so far with the same days; the name alone selects the
first, and the name with its code that one.

The calendars are MOHU-template PDFs, read by
:class:`~waste_collection_schedule.service.HuCalendarGrid.GridCalendarParser`; the bulky
waste days beside the table by
:class:`~waste_collection_schedule.service.HuBulkyDays.WithBulkyDays`.

In seven settlements the mixed waste day depends on the street. The calendar prints the
weekdays there and refers to the street finder of https://www.aksd.hu/hulladeknaptar for
whose they are, so with a ``street`` its list is read too. A street it lists under two
days, or under a day the calendar does not print, gets no mixed waste dates.

Debrecen has no such calendar: see ``aksd_hu``.
"""

import re
from typing import Any, ClassVar, final
from urllib.parse import urljoin

from waste_collection_schedule import lookups, parsers, retrievers
from waste_collection_schedule import waste_types as wt
from waste_collection_schedule.base_source import BaseSource
from waste_collection_schedule.config_params import municipality, street
from waste_collection_schedule.service import HuBulkyDays as bulky
from waste_collection_schedule.service import HuCalendarGrid as grid
from waste_collection_schedule.service.MohuProviderFinder import PROVIDER_FINDER
from waste_collection_schedule.transformers import ICSTransformer

_INDEX_URL = "https://www.aksd.hu/dokumentumtar"
_STREETS_URL = "https://www.aksd.hu/hulladeknaptar"
_LINK_TEXT = re.compile(r"(20\d\d)\. évi hulladéknaptár - (.+?)(?: (\d{4}))?")

# The street finder asks for a postal code. Every code of a settlement has one list.
_POSTAL_CODES = {
    "Álmosd": "4285",
    "Bagamér": "4286",
    "Ebes": "4211",
    "Fülöp": "4266",
    "Hajdúbagos": "4273",
    "Hajdúszovát": "4212",
    "Hosszúpályi": "4274",
    "Kokad": "4284",
    "Létavértes": "4281",
    "Mikepércs": "4271",
    "Monostorpályi": "4275",
    "Nagyhegyes": "4064",
    "Nyírábrány": "4264",
    "Nyíracsád": "4262",
    "Nyíradony": "4254",
    "Nyírmártonfalva": "4263",
    "Sáránd": "4272",
    "Újléta": "4288",
    "Vámospércs": "4287",
}


def _targets(response: Any, *_keys: Any, **params: Any) -> list[str]:
    """The settlement's calendars and, with a street, the street finder."""
    found: dict[str, dict[int, str]] = {}
    for anchor in parsers.HtmlParser("a[href$='.pdf']")(response):
        match = _LINK_TEXT.fullmatch(" ".join(anchor.get_text(" ").split()))
        if not match:
            continue
        year, name, code = match.groups()
        url = urljoin(_INDEX_URL, str(anchor["href"]))
        # The lowest postal code is linked first and stands for the bare name.
        found.setdefault(name, {}).setdefault(int(year), url)
        if code:
            found.setdefault(f"{name} {code}", {})[int(year)] = url
    if not found:
        raise ValueError(f"no waste calendar linked on {_INDEX_URL}")
    urls = grid.current_calendars(found, params["municipality"])
    return [*urls, _STREETS_URL] if params.get("street") else urls


def _postal_code(*_keys: Any, municipality: str, **_params: Any) -> dict[str, str]:
    """The form that sets the street finder to the settlement."""
    code = re.search(r"\b\d{4}$", municipality.strip())
    return {
        "zip": code[0]
        if code
        else lookups.resolve(
            _POSTAL_CODES,
            municipality,
            argument="municipality",
            normalize=lookups.normalize_loose,
        ),
        "type": "residential",
        "close": "false",
    }


@final
class Source(BaseSource):
    TITLE = "A.K.S.D. Városgazd. Kft. (Debrecen környéke)"
    DESCRIPTION = (
        "Source for A.K.S.D. Kft. waste calendars: 19 settlements around Debrecen, "
        "Hungary. For Debrecen itself use the source 'A.K.S.D. Városgazd. Kft. "
        "(Debrecen)'."
    )
    URL = "https://www.aksd.hu"
    COUNTRY = "hu"
    SOURCE_CODEOWNERS: ClassVar[list] = ["@adkulik"]
    RAISE_ON_EMPTY = True

    WASTE_TYPES: ClassVar[list] = [
        wt.GENERAL_WASTE,
        wt.RECYCLABLES,
        wt.GARDEN_WASTE,
        wt.BULKY_WASTE,
    ]

    TEST_CASES: ClassVar[dict] = {
        "Hosszúpályi": {"municipality": "Hosszúpályi"},
        "Létavértes 4281, Ady Endre utca": {
            "municipality": "Létavértes 4281",
            "street": "Ady Endre utca",
        },
        "Nyírábrány, Ady Endre utca (moved Fridays)": {
            "municipality": "nyirabrany",
            "street": "ady endre utca",
        },
        "Nyíradony 4252, without street": {"municipality": "Nyíradony 4252"},
    }

    ERROR_TEST_CASES: ClassVar[dict] = {
        "Unknown settlement": {"municipality": "Budapest"},
        "Unknown street": {"municipality": "Ebes", "street": "Nincsilyen utca"},
    }

    PARAMS = (municipality(), street(optional=True))

    HOWTO: ClassVar[dict] = {
        "en": (
            "Choose your settlement as listed under 'hulladéknaptár' on "
            "https://www.aksd.hu/dokumentumtar (accents optional, e.g. "
            "'Hosszúpályi').\n\n"
            "Leave 'Street' empty except in Ebes, Létavértes, Mikepércs, Nyírábrány, "
            "Nyíracsád, Nyíradony and Vámospércs. The mixed waste day depends on the "
            "street there: enter it as in the street finder of "
            "https://www.aksd.hu/hulladeknaptar to get those dates too. A street the "
            "finder lists under two days gets none.\n\n"
            "In January only Christmas trees are taken as garden waste."
            + PROVIDER_FINDER["en"]
        ),
        "hu": (
            "A települést úgy írd be, ahogy a https://www.aksd.hu/dokumentumtar oldalon "
            "a hulladéknaptáraknál szerepel (az ékezetek elhagyhatók), például "
            "„Hosszúpályi”.\n\n"
            "Az „Utca” mezőt csak Ebesen, Létavértesen, Mikepércsen, Nyírábrányban, "
            "Nyíracsádon, Nyíradonyban és Vámospércsen töltsd ki. Ott a vegyes hulladék "
            "napja utcánként más: a dátumaihoz írd be az utcát úgy, ahogy a "
            "https://www.aksd.hu/hulladeknaptar utcakeresőjében szerepel. Ha a kereső "
            "két napot ír egy utcához, ahhoz nincs vegyes dátum.\n\n"
            "Zöldhulladékként januárban csak a fenyőfát viszik el."
            + PROVIDER_FINDER["hu"]
        ),
    }

    retrieve = retrievers.FanOutRetriever(
        prepare=retrievers.Lookup(_INDEX_URL, pick=_targets),
        targets=lambda source, urls: urls,
        fetch=retrievers.Request(
            lambda url, urls, _chosen, **_: url,
            before=(
                retrievers.Lookup(
                    "https://www.aksd.hu/ajax/save_customer_zip",
                    method="POST",
                    data=_postal_code,
                    when=lambda url, urls, **_: url == _STREETS_URL,
                    pick=lambda response, *_keys, **_: response.json()["success"],
                ),
            ),
        ),
    )
    parse = bulky.WithBulkyDays(
        grid.GridCalendarParser(
            district=None, street="street", street_lists=r"/hulladeknaptar$"
        )
    )
    transform = ICSTransformer(
        type_value_map={
            grid.MIXED: wt.GENERAL_WASTE,
            grid.SELECTIVE: wt.RECYCLABLES,
            grid.GREEN: wt.GARDEN_WASTE,
            bulky.BULKY: wt.BULKY_WASTE,
        }
    )
