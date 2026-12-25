"""Read PDF pages as pdfminer and pypdf do, but faster.

A printed calendar is mostly vector artwork: hundreds of thousands of path
operators, each a few numbers and a keyword. pdfminer passes every one of those
tokens through a general state machine in pure Python, which is most of the time
spent on such a PDF. :class:`FastPageInterpreter` reads an operator whose
operands are all plain numbers with one regular expression, and leaves
everything else (strings, names, arrays, inline images, tokens split between two
content streams) to pdfminer's own parser. The resulting layout is the same.

Use :func:`extract_pages` instead of the ``pdfminer.high_level`` one, and
:func:`text_pages` instead of ``PdfReader(...).pages`` when only
``extract_text`` is called on the pages: pypdf parses the same artwork just to
ignore it, so it is taken out of the content streams first.
"""

import re
from collections.abc import Container, Iterator, Sequence
from io import BytesIO
from typing import TYPE_CHECKING, Any

from pdfminer.converter import PDFPageAggregator
from pdfminer.layout import LAParams, LTPage
from pdfminer.pdfinterp import (
    PDFContentParser,
    PDFPageInterpreter,
    PDFResourceManager,
)
from pdfminer.pdfpage import PDFPage
from pdfminer.pdftypes import stream_value
from pdfminer.psparser import PSEOF, PSKeyword, keyword_name

if TYPE_CHECKING:
    from pypdf import PageObject

_SPACE = rb"[\t\n\x0c\r ]"
_NOT_SPACE = rb"[^\t\n\x0c\r ]"
_NUMBER = rb"[-+]?(?:\d++(?:\.\d*+)?|\.\d++)"
# Numbers, then an operator name. The lookahead keeps an operator that may
# continue in the next chunk away from here; true/false are values and BI/ID
# start an inline image, all of which pdfminer handles.
_OPERATION = re.compile(
    _SPACE
    + rb"*+((?:"
    + _NUMBER
    + _SPACE
    + rb"++)*+)(?!(?:true|false|BI|ID)"
    + _SPACE
    + rb")([A-Za-z]++\*?)(?="
    + _SPACE
    + rb")"
)


# What the artwork remover has to tell apart in a content stream: a string,
# which is kept whole whatever it contains; something it does not read (a nested
# parenthesis, a comment, an inline image); and a run of path operators.
_ARTWORK = re.compile(
    rb"(?P<string>\((?:[^()\\]++|\\.)*+\)|<[^<>]*+>)"
    rb"|(?P<unread>[(%]|(?<!"
    + _NOT_SPACE
    + rb")BI(?="
    + _SPACE
    + rb"))|(?<!"
    + _NOT_SPACE
    + rb")(?:(?:"
    + _NUMBER
    + _SPACE
    + rb"++)*+(?:re|[mlcvyhSsFn]|[fBbW]\*?)(?="
    + _SPACE
    + rb")"
    + _SPACE
    + rb"*+)++",
    re.DOTALL,
)


class _ContentParser(PDFContentParser):
    BUFSIZ = 65536
    charpos: int

    def next_operation(self) -> "tuple[str, list[int | float]] | None":
        """The next operator with only numeric operands, or None.

        None says nothing about what follows: call ``nextobject`` then.
        """
        if (
            self.results
            or self._tokens
            or self.curstack
            or self.context
            or self._parse1 != self._parse_main
        ):
            return None  # in the middle of something
        match = _OPERATION.match(self.buf, self.charpos)
        if match is None:
            return None
        self.charpos = match.end()
        operands, name = match.groups()
        return name.decode("ascii"), [
            float(number) if b"." in number else int(number)
            for number in operands.split()
        ]


class FastPageInterpreter(PDFPageInterpreter):
    """pdfminer's interpreter with a short cut for purely numeric operators."""

    def execute(self, streams: Sequence[object]) -> None:
        if not hasattr(self, "parent_stream_ids"):
            # A pdfminer release without the guard against circular forms.
            super().execute(streams)
            return
        # The same guard as in pdfminer: skip a stream that is already running.
        self.stream_ids.clear()
        valid_streams = []
        for obj in streams:
            stream = stream_value(obj)
            if stream.objid is None or stream.objid in self.parent_stream_ids:
                continue
            valid_streams.append(stream)
            self.stream_ids.add(stream.objid)

        parser = _ContentParser(valid_streams)
        operators: dict[str, tuple[Any, int]] = {}
        while True:
            operation = parser.next_operation()
            if operation is not None:
                name, operands = operation
                self.argstack.extend(operands)
            else:
                try:
                    _, obj = parser.nextobject()
                except PSEOF:
                    return
                if not isinstance(obj, PSKeyword):
                    self.push(obj)
                    continue
                name = str(keyword_name(obj))
            if name not in operators:
                method = name.replace("*", "_a").replace('"', "_w").replace("'", "_q")
                func = getattr(self, f"do_{method}", None)
                operators[name] = (
                    func,
                    func.__code__.co_argcount - 1 if func is not None else 0,
                )
            func, count = operators[name]
            if func is None:
                continue
            if count:
                args = self.pop(count)
                if len(args) == count:
                    func(*args)
            else:
                func()


def extract_pages(
    pdf_file: BytesIO,
    *,
    page_numbers: "Container[int] | None" = None,
    laparams: "LAParams | None" = None,
    group_text: bool = True,
) -> Iterator[LTPage]:
    """``pdfminer.high_level.extract_pages`` with :class:`FastPageInterpreter`.

    ``group_text=False`` leaves the characters as they are drawn instead of
    grouping them into lines and boxes, for a reader of the shapes only.
    """
    resources = PDFResourceManager()
    device = PDFPageAggregator(
        resources, laparams=(laparams or LAParams()) if group_text else None
    )
    interpreter = FastPageInterpreter(resources, device)
    for page in PDFPage.get_pages(pdf_file, page_numbers):
        interpreter.process_page(page)
        yield device.get_result()


class _UnreadContent(Exception):
    pass


def _without_artwork(content: bytes) -> bytes:
    """``content`` without its path operators, or unchanged if in doubt."""

    def keep(match: "re.Match[bytes]") -> bytes:
        if match["unread"]:
            raise _UnreadContent
        return match["string"] or b""

    try:
        return _ARTWORK.sub(keep, content)
    except _UnreadContent:
        return content


def _strip_forms(resources: Any, seen: "set[int]") -> None:
    """Replace the form XObjects of ``resources`` by ones without artwork."""
    from pypdf.generic import (
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
        StreamObject,
    )

    resources = resources.get_object() if resources is not None else None
    if not isinstance(resources, DictionaryObject) or id(resources) in seen:
        return
    seen.add(id(resources))
    forms = resources.get("/XObject")
    forms = forms.get_object() if forms is not None else None
    if not isinstance(forms, DictionaryObject) or id(forms) in seen:
        return
    seen.add(id(forms))
    for name in list(forms):
        form = forms[name]
        if not isinstance(form, StreamObject) or form.get("/Subtype") != "/Form":
            continue
        stripped = DecodedStreamObject()
        for key, value in form.items():
            if key not in ("/Filter", "/DecodeParms", "/Length"):
                stripped[key] = value
        stripped.set_data(_without_artwork(form.get_data()))
        forms[NameObject(name)] = stripped
        _strip_forms(form.get("/Resources"), seen)


def text_pages(content: bytes) -> "Iterator[PageObject]":
    """The pypdf pages of a PDF, fit for ``extract_text`` and nothing else."""
    from pypdf import PdfReader
    from pypdf.generic import (
        ArrayObject,
        DecodedStreamObject,
        NameObject,
        StreamObject,
    )

    seen: set[int] = set()
    for page in PdfReader(BytesIO(content)).pages:
        contents = page.get("/Contents")
        contents = contents.get_object() if contents is not None else None
        parts = contents if isinstance(contents, ArrayObject) else [contents]
        streams = [part.get_object() for part in parts if part is not None]
        # Anything unusual is left for pypdf to deal with.
        if streams and all(isinstance(part, StreamObject) for part in streams):
            stripped = DecodedStreamObject()
            stripped.set_data(
                _without_artwork(b"".join(part.get_data() + b"\n" for part in streams))
            )
            page[NameObject("/Contents")] = stripped
        _strip_forms(page.get("/Resources"), seen)
        yield page
