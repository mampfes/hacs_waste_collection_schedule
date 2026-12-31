"""Resolve Separation (spot) colour fills to CMYK in a PDF content stream.

Some published calendars paint a day marker with a named spot colour (a
PANTONE tint). pdfminer only reports the tint value for such a fill, so every
spot colour reads the same and a palette cannot tell them apart. Rewriting the
fill to DeviceCMYK, using the colour the Separation colour space itself defines,
gives every colour a distinct numeric value again, so the existing palette
comparison in MarkedPdfCalendarParser works unchanged.
"""

from __future__ import annotations

import re
from io import BytesIO

_FILL = re.compile(r"/(?P<name>[A-Za-z0-9]+)\s+cs\s+(?P<tint>[0-9.]+)\s+scn")


def resolve_separation_colors(content: bytes) -> bytes:
    """Rewrite spot colour fills in every page to DeviceCMYK.

    Returns the original bytes unchanged when the document defines no
    Separation colour space, so callers can pass every PDF through it.
    """
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject

    reader = PdfReader(BytesIO(content))
    writer = PdfWriter()
    changed = False
    for page in reader.pages:
        resources = page.get("/Resources") or {}
        spaces = resources.get("/ColorSpace") if hasattr(resources, "get") else None
        lookup: dict[str, list[float]] = {}
        if spaces is not None:
            for name, obj in spaces.get_object().items():
                spec = obj.get_object()
                if str(spec[0]) != "/Separation":
                    continue
                try:
                    lookup[str(name)] = [float(v) for v in spec[3].get_object()["/C1"]]
                except (KeyError, TypeError, ValueError):
                    continue
        if not lookup:
            writer.add_page(page)
            continue

        try:
            data = page.get_contents().get_data().decode("latin-1")
        except Exception:
            writer.add_page(page)
            continue

        def replace(
            match: re.Match[str], lookup: dict[str, list[float]] = lookup
        ) -> str:
            color = lookup.get("/" + match.group("name"))
            if color is None:
                return match.group(0)
            tint = float(match.group("tint"))
            return " ".join(str(round(v * tint, 6)) for v in color) + " k"

        new, count = _FILL.subn(replace, data)
        if count:
            changed = True
            stream = DecodedStreamObject()
            stream.set_data(new.encode("latin-1"))
            page[NameObject("/Contents")] = stream
        writer.add_page(page)

    if not changed:
        return content
    out = BytesIO()
    writer.write(out)
    return out.getvalue()
