"""Resolve Separation (spot) colour fills to DeviceCMYK in a PDF content stream.

Some published calendars paint a day marker with a named spot colour (a
PANTONE tint). pdfminer only reports the tint value for such a fill, so every
spot colour reads the same and a palette cannot tell them apart. Rewriting the
operator that selects the tint to DeviceCMYK, using the colour the Separation
colour space itself defines, gives every colour a distinct numeric value
again, so the existing palette comparison in MarkedPdfCalendarParser works
unchanged.

A colour space is only resolved when its alternate space is /DeviceCMYK and its
tint transform is a type 2 (exponential) function; anything else is left
alone. The active colour space is tracked across cs/CS and the DeviceGray,
DeviceRGB and DeviceCMYK operators (g, rg, k and their stroke forms), so a
tint is only rewritten while its Separation space is the one in effect.
Painting operators inside Form XObjects are not rewritten.
"""

from __future__ import annotations

from io import BytesIO
from typing import Any


def _spaces(page: Any) -> dict[str, tuple[list[float], list[float], float]]:
    """Map each resolvable Separation colour space name to its tint function."""
    resources = page.get("/Resources")
    if resources is None:
        return {}
    colors = resources.get_object().get("/ColorSpace")
    if colors is None:
        return {}
    found: dict[str, tuple[list[float], list[float], float]] = {}
    for name, obj in colors.get_object().items():
        spec = obj.get_object()
        if str(spec[0]) != "/Separation" or str(spec[2]) != "/DeviceCMYK":
            continue
        function = spec[3].get_object()
        if int(function.get("/FunctionType", 0)) != 2:
            continue
        try:
            c0 = [float(value) for value in function.get("/C0", [0.0] * 4)]
            c1 = [float(value) for value in function["/C1"]]
            exponent = float(function.get("/N", 1))
        except (KeyError, TypeError, ValueError):
            continue
        if len(c0) != 4 or len(c1) != 4:
            continue
        found[str(name)] = (c0, c1, exponent)
    return found


def _cmyk(space: tuple[list[float], list[float], float], tint: float) -> list[float]:
    c0, c1, exponent = space
    weight = tint**exponent
    return [c0[i] + weight * (c1[i] - c0[i]) for i in range(4)]


def resolve_separation_colors(content: bytes) -> bytes:
    """Rewrite spot colour operators in every page to DeviceCMYK.

    Returns the original bytes unchanged when no page defines a resolvable
    Separation colour space, so callers can pass every PDF through it.
    """
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import FloatObject

    reader = PdfReader(BytesIO(content))
    writer = PdfWriter()
    changed = False
    for page in reader.pages:
        writer.add_page(page)
        page = writer.pages[-1]
        spaces = _spaces(page)
        stream = page.get_contents() if spaces else None
        if stream is None:
            continue

        fill: str | None = None
        stroke: str | None = None
        stack: list[tuple[str | None, str | None]] = []
        operations = []
        rewritten = False
        for operands, operator in stream.operations:
            if operator == b"q":
                stack.append((fill, stroke))
            elif operator == b"Q":
                if stack:
                    fill, stroke = stack.pop()
            elif operator == b"cs":
                fill = str(operands[0]) if operands else None
            elif operator == b"CS":
                stroke = str(operands[0]) if operands else None
            elif operator in (b"g", b"rg", b"k"):
                fill = None
            elif operator in (b"G", b"RG", b"K"):
                stroke = None
            elif operator in (b"sc", b"scn") and fill in spaces and len(operands) == 1:
                operations.append(
                    (
                        [
                            FloatObject(v)
                            for v in _cmyk(spaces[fill], float(operands[0]))
                        ],
                        b"k",
                    )
                )
                rewritten = True
                continue
            elif (
                operator in (b"SC", b"SCN") and stroke in spaces and len(operands) == 1
            ):
                operations.append(
                    (
                        [
                            FloatObject(v)
                            for v in _cmyk(spaces[stroke], float(operands[0]))
                        ],
                        b"K",
                    )
                )
                rewritten = True
                continue
            operations.append((operands, operator))

        if rewritten:
            stream.operations = operations
            page.replace_contents(stream)
            changed = True

    if not changed:
        return content
    out = BytesIO()
    writer.write(out)
    return out.getvalue()
