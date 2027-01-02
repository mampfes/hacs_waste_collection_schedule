"""Per-source trimming of a cassette at record time.

Some providers answer with one feed for every customer and offer no way to ask
for less (``sica_lu``'s ``/pickup-date`` lists every commune's collections,
about 7 MB). Recording that verbatim makes a multi-megabyte cassette per test
case. A scrubber registered here is run by ``record_fixtures.py`` on the live
interactions before they are written, and cuts such a response down to what the
test case actually reads, so re-recording reproduces the same trimmed cassette.

A scrubber only *removes* records, unused document pages or sensitive headers
from a recorded response; it never invents collection data. Keep trimming
limited to data the provider cannot filter server side.
"""

from __future__ import annotations

import base64
import datetime
import difflib
import html
import json
import re
from collections.abc import Callable
from typing import Any

Scrubber = Callable[[list[dict], dict[str, Any], str], None]


def _json(interaction: dict) -> Any:
    return json.loads(base64.b64decode(interaction["content_b64"]))


def _set_json(interaction: dict, value: Any) -> None:
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    interaction["content_b64"] = base64.b64encode(raw.encode("utf-8")).decode("ascii")


def _app_abfallplus_de(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Pin the wall-clock consent timestamp the wizard sends to ``finish/``.

    ``f_datenschutz`` (sent with the wizard's final ``finish/`` request) is
    ``datetime.now()`` at recording time, but replay freezes the clock to the recording date (midnight), so the recorded request would
    never match. Rewrite it to midnight of the recording day and recompute the
    key hash the way ``cassette._prepared_key`` does.
    """
    import hashlib

    import requests

    for interaction in interactions:
        if not interaction["url"].endswith("/finish/"):
            continue
        payload = json.loads(interaction["body"])
        pairs = [
            (k, today.replace("-", "") + "000000" if k == "f_datenschutz" else v)
            for k, v in payload["body"]
        ]
        payload["body"] = [list(pair) for pair in pairs]
        interaction["body"] = json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        )
        prepared = requests.Request(
            interaction["method"], interaction["url"], data=pairs
        ).prepare()
        digest = hashlib.sha1(repr(prepared.body).encode("utf-8")).hexdigest()[:10]
        interaction["key"] = f"{interaction['method']} {interaction['url']} {digest}"


def _dardanup_wa_gov_au(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Retain all calendar pages and their dated colour grids, without photos."""
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter
    from pypdf.constants import ImageType

    for interaction in interactions:
        if ".pdf" not in interaction["url"].lower():
            continue
        reader = PdfReader(BytesIO(base64.b64decode(interaction["content_b64"])))
        writer = PdfWriter()
        for page in reader.pages:
            text = page.extract_text() or ""
            if re.search(r"[23]-BIN SERVICE", text) and "202" in text:
                writer.add_page(page)
        if len(writer.pages) != 5:
            raise ValueError(
                "Expected all five Dardanup calendar pages before trimming"
            )
        writer.remove_images(ImageType.XOBJECT_IMAGES | ImageType.INLINE_IMAGES)
        for page in writer.pages:
            page.compress_content_streams()
        writer.compress_identical_objects()
        output = BytesIO()
        writer.write(output)
        interaction["content_b64"] = base64.b64encode(output.getvalue()).decode("ascii")


def _gelbe_tonne_muenchen_west_de(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Keep both text pages of each calendar PDF, without the photos and logos."""
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter
    from pypdf.constants import ImageType

    for interaction in interactions:
        if not interaction["url"].lower().endswith(".pdf"):
            continue
        raw = base64.b64decode(interaction["content_b64"])
        writer = PdfWriter(clone_from=PdfReader(BytesIO(raw)))
        writer.remove_images(ImageType.XOBJECT_IMAGES | ImageType.INLINE_IMAGES)
        for page in writer.pages:
            page.compress_content_streams()
        writer.compress_identical_objects()
        output = BytesIO()
        writer.write(output)
        interaction["content_b64"] = base64.b64encode(output.getvalue()).decode("ascii")


def _hvcgroep_nl(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Leave the sorting guide (long HTML texts) out of the list of waste types."""
    for interaction in interactions:
        if interaction["url"].endswith("/afvalstromen"):
            _set_json(
                interaction,
                [{"id": w["id"], "title": w["title"]} for w in _json(interaction)],
            )


def _ca_pso_fr(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep the calendar pages without the pictures and the editor's own data.

    Most of each 7 MB file is Illustrator's private copy of the artwork
    (``/PieceInfo``), its XMP metadata and the gradients of the decoration;
    the calendar is plain text and flat fills.
    """
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter
    from pypdf.constants import ImageType
    from pypdf.generic import DictionaryObject, IndirectObject

    for interaction in interactions:
        if not interaction["url"].lower().endswith(".pdf"):
            continue
        reader = PdfReader(BytesIO(base64.b64decode(interaction["content_b64"])))
        seen: set[int] = set()
        pending: list[Any] = list(reader.pages)
        while pending:
            item = pending.pop()
            if isinstance(item, IndirectObject):
                if item.idnum in seen:
                    continue
                seen.add(item.idnum)
                item = item.get_object()
            if isinstance(item, DictionaryObject):
                for key in ("/PieceInfo", "/Metadata", "/Shading", "/Pattern"):
                    item.pop(key, None)
                pending.extend(v for k, v in item.items() if k != "/Parent")
            elif isinstance(item, list):
                pending.extend(item)
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        writer.remove_images(ImageType.XOBJECT_IMAGES | ImageType.INLINE_IMAGES)
        for page in writer.pages:
            page.compress_content_streams()
        writer.compress_identical_objects(remove_orphans=True)
        output = BytesIO()
        writer.write(output)
        interaction["content_b64"] = base64.b64encode(output.getvalue()).decode("ascii")


def _cbcity_nsw_gov_au(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Keep address matches and the first suggestions from the city-wide feed."""
    import gzip

    from waste_collection_schedule.service.CanterburyBankstown import _normalise

    wanted = _normalise(args["address"])
    for interaction in interactions:
        if not interaction["url"].endswith("streetData.json.gz"):
            continue
        rows = json.loads(gzip.decompress(base64.b64decode(interaction["content_b64"])))
        matching = [
            row for row in rows if wanted in _normalise(row.get("fullAddress", ""))
        ][:10]
        retained = [row for row in rows if row in matching or row in rows[:5]]
        payload = json.dumps(
            retained, ensure_ascii=False, separators=(",", ":")
        ).encode()
        interaction["content_b64"] = base64.b64encode(
            gzip.compress(payload, mtime=0)
        ).decode("ascii")


def _sunshinecoast_qld_gov_au(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Discard unused framework code from asset discovery, keeping its prefix."""
    for interaction in interactions:
        if not interaction["url"].endswith(".js"):
            continue
        raw = base64.b64decode(interaction["content_b64"])
        if b'__name:"BinCollection"' not in raw or b"/streets/" not in raw:
            interaction["content_b64"] = base64.b64encode(raw[:64]).decode("ascii")


def _strathfield_nsw_gov_au(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Keep the dated calendar page and its vector colours, dropping the guide."""
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter
    from pypdf.constants import ImageType

    for interaction in interactions:
        if not interaction["url"].lower().endswith(".pdf"):
            continue
        raw = base64.b64decode(interaction["content_b64"])
        reader = PdfReader(BytesIO(raw))
        writer = PdfWriter()
        writer.add_page(reader.pages[0])
        writer.remove_images(ImageType.XOBJECT_IMAGES | ImageType.INLINE_IMAGES)
        writer.pages[0].compress_content_streams()
        writer.compress_identical_objects()
        output = BytesIO()
        writer.write(output)
        interaction["content_b64"] = base64.b64encode(output.getvalue()).decode("ascii")


def _keep_rows(interactions: list[dict], column: int, wanted: str) -> None:
    """Keep the rows of one area in a CSV file of the whole city."""
    import csv
    import io

    for interaction in interactions:
        if not interaction["url"].endswith(".csv"):
            continue
        # latin-1 keeps every byte, the files are not all in the same encoding.
        text = base64.b64decode(interaction["content_b64"]).decode("latin-1")
        header, *rows = csv.reader(io.StringIO(text, newline=""))
        # Some years of Tamba have an extra column in front.
        index = column + (header[0] == "_id")
        out = io.StringIO(newline="")
        csv.writer(out).writerows(
            [header, *(r for r in rows if len(r) > index and r[index] == wanted)]
        )
        interaction["content_b64"] = base64.b64encode(
            out.getvalue().encode("latin-1")
        ).decode("ascii")


def _city_oita_jp(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    _keep_rows(interactions, 1, str(args["calendar"]))


def _city_tamba_jp(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    from waste_collection_schedule.source.city_tamba_jp import _AREAS

    _keep_rows(interactions, 1, _AREAS[args["area"]])


def _sica_lu(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep the configured commune's collections from the recording day on."""
    wanted = str(args["municipality"]).lower()
    ids = {
        item["name"]["en"].lower(): item["id"]
        for interaction in interactions
        if interaction["url"].endswith("/community")
        for community in _json(interaction).get("data", [])
        for item in [community, *community.get("children", [])]
        if not item["isDisabled"] and not item.get("children", [])
    }
    for interaction in interactions:
        if interaction["url"].endswith("/pickup-date"):
            _set_json(
                interaction,
                [
                    entry
                    for entry in _json(interaction)
                    if not entry["isDisabled"]
                    and entry["community_id"] == ids.get(wanted)
                    and entry["date"][:10] >= today
                ],
            )


def _luxembourg_lu_choices(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Keep one row per distinct commune/locality/street (enough for get_choices)."""
    import csv

    for interaction in interactions:
        if "data.public.lu" not in interaction["url"]:
            continue
        text = base64.b64decode(interaction["content_b64"]).decode("utf-8-sig")
        kept = []
        seen: set[tuple[str, str, str]] = set()
        for number, line in enumerate(text.splitlines()):
            if number == 0:
                kept.append(line)
                continue
            _date, _kind, commune, locality, street = next(
                csv.reader([line], delimiter=";")
            )
            key = (commune, locality, street)
            if key in seen:
                continue
            seen.add(key)
            kept.append(line)
        raw = "\n".join(kept) + "\n"
        interaction["content_b64"] = base64.b64encode(raw.encode("utf-8-sig")).decode(
            "ascii"
        )


def _taiwan_stops(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep the stops in the street of the configured one, out of a whole city."""
    district = args["district"].split("(")[1].rstrip(")")
    street = args["stop"][:3]
    for interaction in interactions:
        text = base64.b64decode(interaction["content_b64"]).decode("utf-8-sig")
        header, *lines = text.splitlines()
        kept = [line for line in lines if district in line and street in line]
        raw = "\n".join([header, *kept]) + "\n"
        interaction["content_b64"] = base64.b64encode(raw.encode()).decode("ascii")


def _luxembourg_lu(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep the rows of the configured commune, locality and street, from today on."""
    import csv
    import datetime

    wanted = [
        str(args.get(key) or "").strip() for key in ("commune", "localite", "rue")
    ]
    for interaction in interactions:
        if "data.public.lu" not in interaction["url"]:
            continue
        text = base64.b64decode(interaction["content_b64"]).decode("utf-8-sig")
        kept = []
        for number, line in enumerate(text.splitlines()):
            if number == 0:
                kept.append(line)
                continue
            date, _, commune, locality, street = next(csv.reader([line], delimiter=";"))
            day = datetime.datetime.strptime(date, "%d/%m/%Y").date().isoformat()
            if (
                commune == wanted[0]
                and day >= today
                and locality in ("", wanted[1])
                and street in ("", "Toutes les rues", wanted[2])
            ):
                kept.append(line)
        raw = "\n".join(kept) + "\n"
        interaction["content_b64"] = base64.b64encode(raw.encode("utf-8-sig")).decode(
            "ascii"
        )


def _chesterfield_gov_uk(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Keep only the Aura ``context`` of the Lightning Out bootstrap (~450 KB)."""
    for interaction in interactions:
        if interaction["url"].endswith(".app"):
            context = _json(interaction)["auraConfig"]["context"]
            _set_json(interaction, {"auraConfig": {"context": context}})


def _afvalstoffendienst_nl(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Keep only the waste streams the calendars refer to (each carries an SVG)."""
    used = {
        entry["afvalstroom_id"]
        for interaction in interactions
        if "/kalender/" in interaction["url"]
        for entry in _json(interaction)
    }
    for interaction in interactions:
        if interaction["url"].endswith("/afvalstromen"):
            _set_json(interaction, [s for s in _json(interaction) if s["id"] in used])


def _cem_ambiente_it(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Keep only the configured municipality and street of the two index lists.

    ``listComuni`` carries every municipality's full profile (~400 KB) and
    ``listVie`` every street; the schedule request is the only thing a replay
    needs besides the two rows that resolve the arguments.
    """
    wanted = {"listComuni": args["city"], "listVie": args["street"]}
    for interaction in interactions:
        endpoint = interaction["url"].rsplit("/", 1)[-1]
        if endpoint in wanted:
            data = _json(interaction)
            name = str(wanted[endpoint]).strip().casefold()
            data["body"] = [
                row for row in data["body"] if str(row["nome"]).casefold() == name
            ]
            _set_json(interaction, data)


def _czystyregion_pl(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Cut each page of the cascade (~250 KB of site chrome apiece) to what is read.

    The form page keeps its CSRF token, the commune dropdown and the ``regiony``
    list, the result page its schedule table, the schedule page its ``events``.
    """
    patterns = (
        r'name="_token" value="[^"]*"',
        r'id="gminy"[^>]*>.*?</select>',
        r"var regiony = \[.*?\];",
        r'<table id="harmonogramy".*?</table>',
        r"events:\s*JSON\.parse\(`.*?`\)",
    )
    for interaction in interactions:
        text = base64.b64decode(interaction["content_b64"]).decode("utf-8")
        kept = [
            match.group(0)
            for pattern in patterns
            for match in [re.search(pattern, text, re.S)]
            if match
        ]
        raw = "<html><body>" + "\n".join(kept) + "</body></html>"
        interaction["content_b64"] = base64.b64encode(raw.encode("utf-8")).decode(
            "ascii"
        )


_PLAIN_DAY = re.compile(
    r'\s*<td data-date="[^"]*" class="(?![^"]*highlighted)[^"]*">\d+</td>'
)


def _gmina_sroda_slaska_pl(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Drop the calendar cells that are not collection days, and page chrome."""
    for interaction in interactions:
        html = base64.b64decode(interaction["content_b64"]).decode("utf-8")
        html = _PLAIN_DAY.sub("", html)
        html = re.sub(r"[^\n]*data:image/[^\n]*\n", "", html)
        html = re.sub(r'<ul class="nav-bar vertical">.*?</ul>', "", html, flags=re.S)
        html = re.sub(r"<script.*?</script>", "", html, flags=re.S)
        interaction["content_b64"] = base64.b64encode(html.encode("utf-8")).decode(
            "ascii"
        )


def _smiecioplan_pl(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Drop the ICS export's reminder alarms and events before the recording day."""
    day = today.replace("-", "")
    for interaction in interactions:
        if not interaction["url"].endswith("/export/ics"):
            continue
        text = base64.b64decode(interaction["content_b64"]).decode("utf-8")
        text = re.sub(r"BEGIN:VALARM.*?END:VALARM\r?\n", "", text, flags=re.S)
        text = re.sub(
            r"BEGIN:VEVENT(?:(?!END:VEVENT).)*?DTSTART;VALUE=DATE:(\d{8})"
            r"(?:(?!END:VEVENT).)*?END:VEVENT\r?\n",
            lambda m: m.group(0) if m.group(1) >= day else "",
            text,
            flags=re.S,
        )
        interaction["content_b64"] = base64.b64encode(text.encode("utf-8")).decode(
            "ascii"
        )


def _valorlux_lu(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep only the configured commune of the all-communes calendar (~80 KB)."""
    for interaction in interactions:
        if interaction["url"].endswith("/api/calendar/all"):
            cities = _json(interaction)["cities"]
            commune = args["commune"]
            _set_json(interaction, {"cities": {commune: cities[commune]}})


def _provas_dk(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep only a dummy token for replay of the anonymous WasteHero login."""
    for interaction in interactions:
        if interaction["url"].endswith("/login") and "token" in _json(interaction):
            _set_json(interaction, {"token": "REDACTED"})


def _potsdam_de(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep only the configured street of the 17 MB all-streets page data."""

    def norm(value: Any) -> str:
        return str(value or "").lower().strip()

    for interaction in interactions:
        if not interaction["url"].endswith("page-data.json"):
            continue
        payload = _json(interaction)
        dbapi = payload["result"]["data"]["dbapi"]
        region = dbapi["allRegionen"][0]["regionen"][0]
        region["ortsteile"] = [
            {
                **district,
                "strassen": [
                    street
                    for street in district["strassen"]
                    if norm(street["name"]) == norm(args["strasse"])
                ],
            }
            for district in region["ortsteile"]
            if norm(district["name"]) == norm(args["ortsteil"])
        ]
        dbapi["allFeiertage"] = []
        _set_json(interaction, payload)


def _eth_erd_hu(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep the configured street's assignments from the city-wide JS feed."""
    pattern = re.compile(r"telep === '([^']+)'(.+?)(?=telep === '|\Z)", re.S)
    for interaction in interactions:
        if "telepvegleges" not in interaction["url"]:
            continue
        text = base64.b64decode(interaction["content_b64"]).decode("utf-8")
        matches = list(pattern.finditer(text))
        if any(m.group(1) == args["street"] for m in matches):
            text = pattern.sub(
                lambda m: m.group(0) if m.group(1) == args["street"] else "", text
            )
            interaction["content_b64"] = base64.b64encode(text.encode()).decode()


def _aksd_hu(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep the requested street's rules and the holiday rule's paragraph.

    The session cookie names the recording machine's address.
    """
    from waste_collection_schedule.service.AksdCalendar import _normalize

    _without_response_cookies(interactions, args, today)
    wanted = _normalize(args["street"])
    pattern = re.compile(r"const wasteCalendarStreets = (\[.*?\]);\s*\n", re.S)
    for interaction in interactions:
        text = base64.b64decode(interaction["content_b64"]).decode("utf-8")
        if "unnepi-nyitva-tartas" in interaction["url"]:
            rule = re.search(
                r"<p\b(?:(?!</p>).)*augusztus(?:(?!</p>).)*</p>", text, re.S
            )
            if rule:
                interaction["content_b64"] = base64.b64encode(
                    rule.group(0).encode()
                ).decode()
            continue
        match = pattern.search(text)
        if not match:
            continue
        streets = json.loads(match.group(1))
        kept = [
            street
            for street in streets
            if wanted == _normalize(street["label"])
            or wanted in [_normalize(value) for value in street.get("searchValues", [])]
        ]
        if kept:
            text = (
                text[: match.start(1)]
                + json.dumps(kept, ensure_ascii=False)
                + text[match.end(1) :]
            )
            interaction["content_b64"] = base64.b64encode(text.encode()).decode()


def _aksd_telepulesek_hu(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Keep the calendar links and the street finder's town and streets.

    The session cookie holds the IP address of the recording machine.
    """
    _without_response_cookies(interactions, args, today)
    kept = {
        "/dokumentumtar": r"<a\b[^>]*hulladeknaptar[^>]*\.pdf[^>]*>.*?</a>",
        "/hulladeknaptar": r'<div class="city">.*?</div>'
        r"|<script>\s*const emptyWaste.*?</script>",
    }
    for interaction in interactions:
        for path, pattern in kept.items():
            if interaction["url"].endswith(path):
                text = base64.b64decode(interaction["content_b64"]).decode("utf-8")
                parts = [m[0] for m in re.finditer(pattern, text, re.S)]
                text = "\n".join(parts) + "\n"
                interaction["content_b64"] = base64.b64encode(text.encode()).decode()


def _vattenmiljoresurs_se(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Keep the address rows used by the Sitevision widget's calendar."""
    from waste_collection_schedule.service.SitevisionGarbageCalendar import (
        _matches,
        _same_house,
    )

    for interaction in interactions:
        if "/allAddresses" not in interaction["url"]:
            continue
        payload = _json(interaction)
        payload["allAddresses"] = [
            entry
            for entry in payload.get("allAddresses", [])
            if _matches(args["street_address"], entry)
            or _same_house(args["street_address"], entry)
        ]
        _set_json(interaction, payload)


def _bundaberg_qld_gov_au(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Keep the header and the configured street's rows of the 3.6 MB CSV."""
    street = " " + " ".join(str(args["street_name"]).upper().split()) + " "
    for interaction in interactions:
        if not interaction["url"].endswith("/bin-dates/data.csv"):
            continue
        text = base64.b64decode(interaction["content_b64"]).decode("utf-8-sig")
        lines = text.splitlines()
        kept = lines[:1] + [line for line in lines[1:] if street in line.upper()]
        interaction["content_b64"] = base64.b64encode(
            ("\r\n".join(kept) + "\r\n").encode()
        ).decode()


def _data_montpellier3m_fr(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Keep only matching property rows from the metropolitan CSV reference."""
    import csv
    import io

    from waste_collection_schedule.service.MontpellierCollectionReference import (
        _normalize_street,
    )

    wanted = _normalize_street(args["street_name"])
    for interaction in interactions:
        if "MMM_MMM_ReferentielCollecte.csv" not in interaction["url"]:
            continue
        text = base64.b64decode(interaction["content_b64"]).decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        rows = [
            row
            for row in reader
            if _normalize_street((row.get("nom_voie") or "").strip()) == wanted
            and (
                not args.get("commune")
                or row.get("commune", "").strip().upper()
                == args["commune"].strip().upper()
            )
            and (
                args.get("house_number") is None
                or (row.get("numero") or "").strip()
                == str(args["house_number"]).strip()
            )
        ]
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=reader.fieldnames or [])
        writer.writeheader()
        writer.writerows(rows)
        interaction["content_b64"] = base64.b64encode(
            output.getvalue().encode("utf-8-sig")
        ).decode()


def _nwrrr_com_au(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Drop zone geometry from the unfiltered all-councils feed; retain every property."""
    for interaction in interactions:
        if interaction["url"].endswith("/assets/all_councils.geojson"):
            payload = _json(interaction)
            for feature in payload.get("features", []):
                feature.pop("geometry", None)
                feature.pop("bbox", None)
            _set_json(interaction, payload)


def _awb_bad_kreuznach_de(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Keep the configured address's options and the calendars' rules, not the lists.

    Every ``filterRegion`` answer lists all 121 cities; the calendar answer
    carries the holidays list besides the rules and stations the source reads.
    """

    def same(name: Any, wanted: Any) -> bool:
        def norm(value: Any) -> str:
            return str(value).lower().replace(" ", "").replace("-", "")

        return norm(name) == norm(wanted)

    levels = {
        "citys": "ort",
        "partOfCitys": "stadtteil",
        "streets": "strasse",
        "houseNumbers": "nummer",
    }
    for interaction in interactions:
        if "filterRegion" in interaction["url"]:
            payload = _json(interaction)
            for key, argument in levels.items():
                options = payload["data"].get(key)
                if not options:
                    continue
                # An unset level is not read at that step (the city answer
                # also lists up to 1000 streets and house numbers).
                payload["data"][key] = [
                    option
                    for option in options
                    if args.get(argument) is not None
                    and same(option["name"], args[argument])
                ]
            _set_json(interaction, payload)
        elif "getAllGarbageCalendar" in interaction["url"]:
            payload = _json(interaction)
            payload["data"].pop("holidays", None)
            # The source reads moves within its one-year window; the list repeats
            # each holiday once per tour (the shift is the same for every tour).
            first = datetime.date.fromisoformat(today) - datetime.timedelta(days=3)
            last = first + datetime.timedelta(days=370)
            kept: dict[tuple, dict] = {}
            for view in payload["data"].get("holidayViews", []):
                day = datetime.datetime.fromtimestamp(
                    view["holiday"] / 1000, datetime.UTC
                ).date()
                if first <= day <= last:
                    kept.setdefault((view["holiday"], view["shiftTo"]), view)
            payload["data"]["holidayViews"] = list(kept.values())
            _set_json(interaction, payload)


def _segreguj_gliwice_eu(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Keep the download page's file links and the configured street's rows.

    The page is ~120 KB of site chrome around the links ``yearly_links`` reads;
    the workbook has a row per street (~600) on each of its sheets. Each sheet
    keeps its header row and the rows of the configured street, or of the
    streets it is the bare name of ("Rolników" for "Rolników od nr 237 ...").
    """
    import io
    import zipfile

    from lxml import etree

    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    wanted = " ".join(str(args.get("street", "")).split()).casefold()

    def keep(name: str) -> bool:
        name = " ".join(name.split()).casefold()
        return name == wanted or name.startswith(wanted + " ")

    for interaction in interactions:
        content = base64.b64decode(interaction["content_b64"])
        if not zipfile.is_zipfile(io.BytesIO(content)):
            links = re.findall(
                r"<a\b[^>]*\.(?:xlsx|pdf)\"[^>]*>.*?</a>", content.decode("utf-8"), re.S
            )
            raw = ("<html><body>" + "\n".join(links) + "</body></html>").encode("utf-8")
        else:
            out = io.BytesIO()
            with (
                zipfile.ZipFile(io.BytesIO(content)) as src,
                zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst,
            ):
                shared = [
                    "".join(t.text or "" for t in si.iter(f"{ns}t"))
                    for si in etree.fromstring(src.read("xl/sharedStrings.xml"))
                ]
                for info in src.infolist():
                    data = src.read(info)
                    if info.filename.startswith("xl/worksheets/sheet"):
                        sheet = etree.fromstring(data)
                        for row in list(sheet.iter(f"{ns}row")):
                            first = row.find(f"{ns}c")
                            value = first.find(f"{ns}v") if first is not None else None
                            name = (
                                shared[int(value.text)]
                                if value is not None and first.get("t") == "s"
                                else ""
                            )
                            if row.get("r") != "1" and not keep(name):
                                row.getparent().remove(row)
                        data = etree.tostring(
                            sheet,
                            xml_declaration=True,
                            encoding="UTF-8",
                            standalone=True,
                        )
                    dst.writestr(info, data)
            raw = out.getvalue()
        interaction["content_b64"] = base64.b64encode(raw).decode("ascii")


def _montreal_ca(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep the configured sectors' features, without their geometry.

    The five city-wide GeoJSON files hold every sector with its map polygon.
    """
    sectors = {
        args[field]
        for field in ("sector", "recycling", "bulky", "food", "green")
        if args.get(field)
    }
    for interaction in interactions:
        if interaction["url"].endswith(".geojson"):
            payload = _json(interaction)
            payload["features"] = [
                {key: value for key, value in feature.items() if key != "geometry"}
                for feature in payload["features"]
                if feature["properties"]["SECTEUR"] in sectors
            ]
            _set_json(interaction, payload)


def _wastenet_org_nz(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Keep address matches and the fallback suggestions, not the whole registry."""
    wanted = (
        str(args["address"]).replace(" INVERCARGILL", ", Invercargill").strip().lower()
    )
    for interaction in interactions:
        if interaction["url"].endswith("/address-list"):
            rows = _json(interaction)
            _set_json(
                interaction,
                [
                    row
                    for index, row in enumerate(rows)
                    if index < 5 or wanted in row["address"].lower()
                ],
            )


def _portapporta_it(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Drop zone polygons and the per-day copies of each trash type's guide.

    The calendar repeats every trash type's full sorting guide (what goes in,
    what does not) on every collection day, and the operator record carries its
    app styling; only the zone list and the slugs are read.
    """
    for interaction in interactions:
        if interaction["status"] != 200:
            continue
        if interaction["url"].endswith("/zones.geojson"):
            payload = _json(interaction)
            payload["features"] = [
                {key: value for key, value in feature.items() if key != "geometry"}
                for feature in payload["features"]
            ]
            _set_json(interaction, payload)
        elif "/calendar/z/" in interaction["url"]:
            payload = _json(interaction)
            data = payload.get("data") or {}
            for key in ("zone", "company"):
                if isinstance(data.get(key), dict):
                    data[key] = {
                        field: data[key][field]
                        for field in ("id", "name", "label", "comune")
                        if field in data[key]
                    }
            calendar = data.get("calendar")
            for entries in calendar.values() if isinstance(calendar, dict) else []:
                for entry in entries:
                    entry["trash_types"] = [
                        {
                            field: trash_type[field]
                            for field in ("id", "slug", "name")
                            if field in trash_type
                        }
                        for trash_type in entry.get("trash_types") or []
                    ]
            _set_json(interaction, payload)


def _ritl_ca(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep the annual calendar page; remove the unrelated information pages.

    The source's PDF parser is explicitly configured for page zero. Preserve
    its vector marks, fonts and printed dates rather than rasterising the PDF.
    """
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter

    for interaction in interactions:
        if ".pdf" not in interaction["url"].lower():
            continue
        reader = PdfReader(BytesIO(base64.b64decode(interaction["content_b64"])))
        writer = PdfWriter()
        writer.add_page(reader.pages[0])
        writer.compress_identical_objects()
        writer.pages[0].compress_content_streams()
        output = BytesIO()
        writer.write(output)
        interaction["content_b64"] = base64.b64encode(output.getvalue()).decode("ascii")


def _airdrie_ca(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep the configured community's events of the city-wide feed (~300 KB)."""

    def key(name: str) -> str:
        return " ".join(name.replace("'", "").upper().split())

    wanted = key(str(args["community"]))
    for interaction in interactions:
        if interaction["url"].split("?")[0].endswith("/WasteRecycling/getEvents"):
            _set_json(
                interaction,
                [
                    event
                    for event in _json(interaction)
                    if wanted
                    in {
                        key(name)
                        for name in event["extendedProps"]["communities"].split(",")
                    }
                ],
            )


def _tkeliai_lt(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep the index page's PDF links and the PDF pages naming the location.

    The index page is site chrome around a handful of links; the town and
    village notices are about 600 KB each, two notices per page. A page is
    kept when it names the configured street or village, together with the
    page after it (a long village list runs onto the next page); a PDF with
    no such page keeps its first, so it still parses.
    """
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter
    from pypdf.constants import ImageType
    from waste_collection_schedule.source.tkeliai_lt import (
        _compact,
        _split_location,
    )

    wanted = _compact(_split_location(str(args["location"]).split(",")[0])[0])
    for interaction in interactions:
        content = base64.b64decode(interaction["content_b64"])
        if not content.startswith(b"%PDF"):
            html = content.decode("utf-8", "replace")
            kept = re.findall(r"<base\b[^>]*>", html) + re.findall(
                r"<a\b[^>]*\.pdf\"[^>]*>.*?</a>", html, re.S
            )
            raw = "<html><head>" + "\n".join(kept) + "</head></html>"
            interaction["content_b64"] = base64.b64encode(raw.encode("utf-8")).decode(
                "ascii"
            )
            continue
        reader = PdfReader(BytesIO(content))
        hits = [
            index
            for index, page in enumerate(reader.pages)
            if wanted in _compact(page.extract_text() or "")
        ]
        keep = sorted({i for hit in hits for i in (hit, hit + 1)} or {0})
        writer = PdfWriter()
        for index in keep:
            if index < len(reader.pages):
                writer.add_page(reader.pages[index])
        writer.remove_images(ImageType.XOBJECT_IMAGES | ImageType.INLINE_IMAGES)
        for page in writer.pages:
            page.compress_content_streams()
        writer.compress_identical_objects()
        output = BytesIO()
        writer.write(output)
        interaction["content_b64"] = base64.b64encode(output.getvalue()).decode("ascii")


def _tamax(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep only the download sections of a TAMAX municipality page.

    The page is ~300 KB of site chrome around the accordion ``CalendarLink``
    reads: each ``.elementor-tab-title`` and the panel it controls. The PDF
    calendars are kept as recorded.
    """
    from bs4 import BeautifulSoup

    for interaction in interactions:
        if ".pdf" in interaction["url"].lower():
            continue
        html = base64.b64decode(interaction["content_b64"]).decode("utf-8")
        soup = BeautifulSoup(html, "html.parser")
        kept = []
        for title in soup.select(".elementor-tab-title"):
            panel = soup.find(id=title.get("aria-controls"))
            if panel is not None:
                kept += [str(title), str(panel)]
        if not kept:
            raise ValueError("TAMAX page has no download sections to keep")
        raw = "<html><body>" + "\n".join(kept) + "</body></html>"
        interaction["content_b64"] = base64.b64encode(raw.encode("utf-8")).decode(
            "ascii"
        )


def _vannas_se(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Cut the page to the address register the source reads (~212 KB of chrome)."""
    from waste_collection_schedule.lookups import normalize_loose

    wanted = normalize_loose(args["address"])
    for interaction in interactions:
        if "hemsortering/en--och-tvafamiljshus" not in interaction["url"]:
            continue
        html = base64.b64decode(interaction["content_b64"]).decode("utf-8")
        decoder = json.JSONDecoder()
        for match in re.finditer(r"registerInitialState\('12\.[0-9a-f]+',\s*", html):
            try:
                state, _ = decoder.raw_decode(html, match.end())
            except ValueError:
                continue
            if not isinstance(state, dict) or not isinstance(
                state.get("addressList"), dict
            ):
                continue
            body = state["addressList"].get("body") or []
            kept = [address for address in body if normalize_loose(address) == wanted]
            if not kept:
                # A case naming an address the register does not know (the
                # not-found path): keep the addresses the recorded error's
                # suggestions come from, so the replay raises the same ones.
                kept = (
                    difflib.get_close_matches(args["address"], body, n=5, cutoff=0.5)
                    or body[:5]
                )
            state["addressList"]["body"] = (
                kept + [address for address in body if address not in kept][:4]
            )
            raw = (
                "<html><body><script>AppRegistry."
                + match.group(0).strip()
                + json.dumps(state, ensure_ascii=False)
                + ");</script></body></html>"
            )
            interaction["content_b64"] = base64.b64encode(raw.encode("utf-8")).decode(
                "ascii"
            )
            break


def _citymobile(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep the links and holiday exception rows of a citymobile.ch / a-region.ch page.

    ``ARegionRetriever`` reads ``<a href>`` elements (tour tiles with their
    title, icon and ``apparentid`` links, district tiles, the ``webcal`` link)
    plus ``.elementEventDates .theRow`` entries that carry an
    ``exceptionNoteText`` (holiday cancellations/replacements); each page is
    ~60-100 KB of widget chrome around them. The ICS calendars are kept as
    recorded.
    """
    from bs4 import BeautifulSoup

    for interaction in interactions:
        if "ical.php" in interaction["url"]:
            continue
        html = base64.b64decode(interaction["content_b64"]).decode("utf-8", "replace")
        soup = BeautifulSoup(html, "html.parser")
        parts = [str(link) for link in soup.find_all("a", href=True)]
        exceptions = [
            row
            for row in soup.select(".elementEventDates .theRow")
            if row.select_one(".exceptionNoteText")
        ]
        if exceptions:
            parts.append(
                "<div class='elementEventDates'>"
                + "\n".join(str(row) for row in exceptions)
                + "</div>"
            )
        raw = "<html><body>" + "\n".join(parts) + "</body></html>"
        interaction["content_b64"] = base64.b64encode(raw.encode("utf-8")).decode(
            "ascii"
        )


def _drop_service_images(value: Any) -> Any:
    """``value`` with every ``serviceImage`` emptied, wherever it nests."""
    if isinstance(value, dict):
        return {
            key: "" if key == "serviceImage" else _drop_service_images(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_drop_service_images(item) for item in value]
    return value


def _shropshire_gov_uk(
    interactions: list[dict], args: dict[str, Any], today: str
) -> None:
    """Empty the base64 ``serviceImage`` icons of ``getCollectionDays`` (~200 KB).

    Every active service embeds its picture as a data URI; the source reads
    ``serviceName`` and ``serviceSchedules`` only.
    """
    for interaction in interactions:
        if "serviceImage" in base64.b64decode(interaction["content_b64"]).decode(
            "utf-8", "replace"
        ):
            _set_json(interaction, _drop_service_images(_json(interaction)))


def _without_response_cookies(
    interactions: list[dict], _args: dict[str, Any], _today: str
) -> None:
    """Drop response cookies that the source does not use during replay."""
    for interaction in interactions:
        interaction["headers"] = {
            name: value
            for name, value in interaction["headers"].items()
            if name.casefold() != "set-cookie"
        }


def _howard_county_md_us(
    interactions: list[dict], _args: dict[str, Any], _today: str
) -> None:
    """Keep the search controls, pickup labels and holiday tables for replay."""
    import cassette
    from bs4 import BeautifulSoup
    from waste_collection_schedule.source.howard_county_md_us import _RESULT_SELECTOR

    controls: list[str] = []
    for interaction in interactions:
        interaction["headers"] = {
            key: value
            for key, value in interaction["headers"].items()
            if key.casefold() == "content-type"
        }
        url = interaction["url"]
        if url.endswith("/FetchAddress"):
            # Discard coordinates and unused parcel details, preserving field count.
            payload = _json(interaction)
            payload["d"] = [row.rsplit("-", 4)[0] + "----" for row in payload["d"]]
            _set_json(interaction, payload)
            continue
        raw = base64.b64decode(interaction["content_b64"])
        soup = BeautifulSoup(raw, "html.parser")
        if "holidayinclement-weather" in url:
            tags = soup.select("table")
        elif interaction["method"] == "GET":
            # Omit ASP.NET state from both the form and its matching POST.
            form = soup.select_one("form#form1")
            inputs = form.select('input[name]:not([name^="__"])')
            controls = [str(field["name"]) for field in inputs]
            form.clear()
            form.extend(inputs)
            tags = [form]
        else:
            posted = dict(json.loads(interaction["body"])["body"])
            kwargs = {"data": {name: posted[name] for name in controls}}
            interaction["body"] = cassette._body(kwargs)
            interaction["key"] = cassette._key("POST", url, kwargs)
            tags = soup.select(_RESULT_SELECTOR)
        body = "\n".join(map(str, tags)).encode("utf-8")
        interaction["content_b64"] = base64.b64encode(body).decode("ascii")
        interaction["encoding"] = "utf-8"


def _charlotte_nc_us(
    interactions: list[dict], _args: dict[str, Any], _today: str
) -> None:
    """Keep only the calendar and holiday cards of the city's large pages."""
    from bs4 import BeautifulSoup

    for interaction in interactions:
        interaction["headers"] = {
            key: value
            for key, value in interaction["headers"].items()
            if key.casefold() == "content-type"
        }
        if "charlottenc.gov" not in interaction["url"]:
            continue
        raw = base64.b64decode(interaction["content_b64"])
        tags = BeautifulSoup(raw, "html.parser").select("h1, #months, .tile-menu-item")
        body = "\n".join(map(str, tags)).encode("utf-8")
        interaction["content_b64"] = base64.b64encode(body).decode("ascii")
        interaction["encoding"] = "utf-8"


def _without_font_programs(root: Any) -> None:
    """Drop what no text or line needs: private data and embedded font programs.

    A font program goes only where the font tells its characters without it (a
    ``/ToUnicode`` map, or a simple TrueType font with an ``/Encoding``); the
    widths are in the font dictionary either way.
    """
    from pypdf.generic import DictionaryObject, IndirectObject

    seen: set[int] = set()
    pending: list[Any] = [root]
    while pending:
        item = pending.pop()
        if isinstance(item, IndirectObject):
            if item.idnum in seen:
                continue
            seen.add(item.idnum)
            item = item.get_object()
        if isinstance(item, DictionaryObject):
            for key in ("/PieceInfo", "/Metadata", "/StructTreeRoot", "/Outlines"):
                item.pop(key, None)
            told = "/ToUnicode" in item or (
                item.get("/Subtype") == "/TrueType" and "/Encoding" in item
            )
            if item.get("/Type") == "/Font" and told:
                fonts = [item]
                for child in item.get("/DescendantFonts") or []:
                    fonts.append(child.get_object())
                for font in fonts:
                    descriptor = font.get("/FontDescriptor")
                    if descriptor is not None:
                        for key in ("/FontFile", "/FontFile2", "/FontFile3"):
                            descriptor.get_object().pop(key, None)
            pending.extend(v for k, v in item.items() if k != "/Parent")
        elif isinstance(item, list):
            pending.extend(item)


def _hu_calendar(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep the text and lines of Hungarian calendar PDFs and the markup of pages.

    A PDF is mostly a photo background, logos and embedded fonts; a page is
    mostly inlined styles and scripts. The script that carries TAPPE's request
    nonce stays, and the one with the settlements of NHSZ Szolnok.
    """
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter
    from pypdf.constants import ImageType

    for interaction in interactions:
        raw = base64.b64decode(interaction["content_b64"])
        if raw.startswith(b"%PDF"):
            writer = PdfWriter(clone_from=PdfReader(BytesIO(raw)))
            writer.metadata = None  # names the person who made the file
            writer.remove_images(ImageType.XOBJECT_IMAGES | ImageType.INLINE_IMAGES)
            _without_font_programs(writer.root_object)
            for page in writer.pages:
                page.compress_content_streams()
            writer.compress_identical_objects()
            output = BytesIO()
            writer.write(output)
            trimmed = output.getvalue()
        elif re.match(
            rb"\s*(?:<!--.*?-->\s*)*<(?:!doctype html|html)", raw, re.I | re.S
        ):
            trimmed = re.sub(
                rb"<script\b(?:(?!</script>).)*</script>",
                lambda m: m[0] if re.search(rb"ajaxurl|NHSZ_PICKER=", m[0]) else b"",
                raw,
                flags=re.I | re.S,
            )
            trimmed = re.sub(
                rb"<(style|svg)\b.*?</\1>|<!--.*?-->|"
                rb"\s(?:style|srcset|sizes)=(?:\"[^\"]*\"|'[^']*')|(?<=\s)[ \t\r\n]+",
                b"",
                trimmed,
                flags=re.I | re.S,
            )
        else:
            continue
        interaction["content_b64"] = base64.b64encode(trimmed).decode("ascii")


def _kozszolg_hu(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Remove session cookies before trimming the calendar documents."""
    _without_response_cookies(interactions, args, today)
    _hu_calendar(interactions, args, today)


def _dtkh_hu(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Like the others, and only the slides' text of Gyál's presentation."""
    from io import BytesIO
    from zipfile import ZIP_DEFLATED, ZipFile

    _hu_calendar(interactions, args, today)
    for interaction in interactions:
        raw = base64.b64decode(interaction["content_b64"])
        if not raw.startswith(b"PK"):
            continue
        output = BytesIO()
        with (
            ZipFile(BytesIO(raw)) as archive,
            ZipFile(output, "w", ZIP_DEFLATED) as kept,
        ):
            for name in archive.namelist():
                if re.fullmatch(r"ppt/slides/slide\d+\.xml", name):
                    kept.writestr(name, archive.read(name))
        interaction["content_b64"] = base64.b64encode(output.getvalue()).decode("ascii")


def _bfhullkft_hu(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep the case's own street table; of the other 30 the heading and one row.

    The page cannot be asked for one settlement. The headings stay because the
    season limits are read from all of them.
    """
    _hu_calendar(interactions, args, today)
    from waste_collection_schedule.lookups import normalize_loose

    wanted = normalize_loose(args.get("municipality", ""))
    for interaction in interactions:
        text = base64.b64decode(interaction["content_b64"])
        if text.startswith(b"%PDF"):
            continue
        parts = re.split(r"(<summary\b[^>]*>.*?</summary>)", text.decode(), flags=re.S)
        for index in range(1, len(parts), 2):
            title = html.unescape(re.sub(r"<[^>]+>", "", parts[index]))
            if normalize_loose(title) != wanted:
                parts[index + 1] = re.sub(
                    r"((?:<table\b(?:(?!<tr\b).)*)(?:<tr\b.*?</tr>\s*){1,2})"
                    r"(?:<tr\b.*?</tr>\s*)*",
                    r"\1",
                    parts[index + 1],
                    flags=re.S,
                )
        interaction["content_b64"] = base64.b64encode("".join(parts).encode()).decode(
            "ascii"
        )


def _neunkirchen_de(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Drop the unused back page and the pictures of each calendar PDF."""
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter
    from pypdf.constants import ImageType

    for interaction in interactions:
        if not interaction["url"].lower().endswith(".pdf"):
            continue
        reader = PdfReader(BytesIO(base64.b64decode(interaction["content_b64"])))
        writer = PdfWriter()
        for page in reader.pages[:3]:
            writer.add_page(page)
        writer.remove_images(ImageType.XOBJECT_IMAGES | ImageType.INLINE_IMAGES)
        for page in writer.pages:
            for key in ("/PieceInfo", "/Thumb", "/Metadata"):
                if key in page:
                    del page[key]
            page.compress_content_streams()
        writer.compress_identical_objects()
        output = BytesIO()
        writer.write(output)
        interaction["content_b64"] = base64.b64encode(output.getvalue()).decode("ascii")


def _rlk_abfall_de(interactions: list[dict], args: dict[str, Any], today: str) -> None:
    """Keep the linked script and its address index, dropping unrelated site data.

    The script embeds all schedules, the fee calculator and images. Collection
    dates are read from the separate ICS response, which stays intact.
    """
    for item in interactions:
        text = base64.b64decode(item["content_b64"]).decode("utf-8")
        script = re.search(
            r'<script [^>]*id="rlk-abfall-daten-js"[^>]*></script>', text
        )
        if script:
            text = script[0]
        elif "window.__RLK_DATA__ =" in text:
            prefix = "window.__RLK_DATA__ = "
            data, _ = json.JSONDecoder().raw_decode(text.split(prefix, 1)[1])
            index = {
                "orte": {town: {} for town in data["orte"]},
                "streets": data["streets"],
            }
            text = (
                prefix
                + json.dumps(index, ensure_ascii=False, separators=(",", ":"))
                + ";"
            )
        else:
            continue
        item["content_b64"] = base64.b64encode(text.encode()).decode("ascii")


SCRUBBERS: dict[str, Scrubber] = {
    "rlk_abfall_de": _rlk_abfall_de,
    "neunkirchen_de": _neunkirchen_de,
    "charlotte_nc_us": _charlotte_nc_us,
    "avarajkakft_hu": _hu_calendar,
    "balkom_hu": _hu_calendar,
    "bfhullkft_hu": _bfhullkft_hu,
    "collectviridis_hu": _hu_calendar,
    "delkom_hu": _hu_calendar,
    "dkkozuzemi_hu": _hu_calendar,
    "dtkh_hu": _dtkh_hu,
    "eakhulladek_hu": _hu_calendar,
    "geo_tapolca_hu": _hu_calendar,
    "godihulladek_hu": _hu_calendar,
    "inno_szolnok_hu": _hu_calendar,
    "khg_hu": _hu_calendar,
    "kisalfoldikhk_hu": _hu_calendar,
    "kozszolg_hu": _kozszolg_hu,
    "mohu_agglomeracio_hu": _hu_calendar,
    "mohumiskolc_hu": _hu_calendar,
    "stkh_hu": _hu_calendar,
    "mtksz_hu": _hu_calendar,
    "nhszszolnok_hu": _hu_calendar,
    "nhsztatabanya_hu": _hu_calendar,
    "nhsztisza_hu": _hu_calendar,
    "pelsokom_hu": _hu_calendar,
    "szegedihulladek_hu": _hu_calendar,
    "szelektivkft_hu": _hu_calendar,
    "szova_hu": _hu_calendar,
    "tappe_hu": _hu_calendar,
    "vertikalgroup_hu": _hu_calendar,
    "viridis_pannonia_hu": _hu_calendar,
    "vknk_hu": _hu_calendar,
    "zalaispa_hu": _hu_calendar,
    "zhk_hu": _hu_calendar,
    "zkn_hu": _hu_calendar,
    "zoldvolgy_hu": _hu_calendar,
    "howard_county_md_us": _howard_county_md_us,
    "shropshire_gov_uk": _shropshire_gov_uk,
    "a_region_ch": _citymobile,
    "anne_arundel_county_md_us": _without_response_cookies,
    "monaloga_de": _without_response_cookies,
    "koeniz_ch": _citymobile,
    "winterthur_ch": _citymobile,
    "zab_ch": _citymobile,
    "gaf_fricktal_ch": _citymobile,
    "tamax_net_pl": _tamax,
    "tamax_imielno_pl": _tamax,
    "tamax_janow_pl": _tamax,
    "tamax_lelow_pl": _tamax,
    "tamax_szczekociny_pl": _tamax,
    "tamax_wlodowice_pl": _tamax,
    "tamax_bochnia_pl": _tamax,
    "tamax_koniusza_pl": _tamax,
    "tamax_ksiaz_wielki_pl": _tamax,
    "tamax_sedziszow_pl": _tamax,
    "tamax_wieliczka_pl": _tamax,
    "portapporta_it": _portapporta_it,
    "ritl_ca": _ritl_ca,
    "wastenet_org_nz": _wastenet_org_nz,
    "montreal_ca": _montreal_ca,
    "strathfield_nsw_gov_au": _strathfield_nsw_gov_au,
    "sunshinecoast_qld_gov_au": _sunshinecoast_qld_gov_au,
    "cbcity_nsw_gov_au": _cbcity_nsw_gov_au,
    "dardanup_wa_gov_au": _dardanup_wa_gov_au,
    "awb_bad_kreuznach_de": _awb_bad_kreuznach_de,
    "segreguj_gliwice_eu": _segreguj_gliwice_eu,
    "eth_erd_hu": _eth_erd_hu,
    "aksd_hu": _aksd_hu,
    "aksd_telepulesek_hu": _aksd_telepulesek_hu,
    "vattenmiljoresurs_se": _vattenmiljoresurs_se,
    "data_montpellier3m_fr": _data_montpellier3m_fr,
    "bundaberg_qld_gov_au": _bundaberg_qld_gov_au,
    "potsdam_de": _potsdam_de,
    "provas_dk": _provas_dk,
    "valorlux_lu": _valorlux_lu,
    "smiecioplan_pl": _smiecioplan_pl,
    "afvalstoffendienst_nl": _afvalstoffendienst_nl,
    "cem_ambiente_it": _cem_ambiente_it,
    "czystyregion_pl": _czystyregion_pl,
    "gmina_sroda_slaska_pl": _gmina_sroda_slaska_pl,
    "city_oita_jp": _city_oita_jp,
    "city_tamba_jp": _city_tamba_jp,
    "sica_lu": _sica_lu,
    "nwrrr_com_au": _nwrrr_com_au,
    "luxembourg_lu": _luxembourg_lu,
    "city_newtaipei_tw": _taiwan_stops,
    "city_taipei_tw": _taiwan_stops,
    "chesterfield_gov_uk": _chesterfield_gov_uk,
    "prezero_bielsko_pl": _without_response_cookies,
    "airdrie_ca": _airdrie_ca,
    "tkeliai_lt": _tkeliai_lt,
    "vannas_se": _vannas_se,
    "gelbe_tonne_muenchen_west_de": _gelbe_tonne_muenchen_west_de,
    "ca_pso_fr": _ca_pso_fr,
    "cc_plainedelain_fr": _ca_pso_fr,
    "hvcgroep_nl": _hvcgroep_nl,
    "abfall_io_graphql": _without_response_cookies,
    "app_abfallplus_de": _app_abfallplus_de,
    "suburbanwastemn_com": _gelbe_tonne_muenchen_west_de,
    "zgkim_golina_pl": _gelbe_tonne_muenchen_west_de,
}

CHOICE_SCRUBBERS = {
    "rlk_abfall_de": _rlk_abfall_de,
    "luxembourg_lu": _luxembourg_lu_choices,
    "gelbe_tonne_muenchen_west_de": _gelbe_tonne_muenchen_west_de,
}


def for_case(
    module_name: str, args: dict[str, Any], today: str
) -> Callable[[list[dict]], None] | None:
    """The scrubber for one test case of ``module_name``, if it has one."""
    scrubber = SCRUBBERS.get(module_name)
    if scrubber is None:
        return None
    return lambda interactions: scrubber(interactions, args, today)


def for_choices(module_name: str) -> Callable[[list[dict]], None] | None:
    """The scrubber for a ``get_choices`` walk of ``module_name``, if it has one."""
    scrubber = CHOICE_SCRUBBERS.get(module_name)
    if scrubber is None:
        return None
    return lambda interactions: scrubber(interactions, {}, "")
