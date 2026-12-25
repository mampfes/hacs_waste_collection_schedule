"""Lay out the pages of a PDF without what a viewer would not show.

pdfminer reports every character and path of a content stream, visible or not.
A calendar re-made from an earlier year's artwork can keep the old grid under a
clipping path or under the new shapes, where it reads like a second,
contradicting calendar.

Two things are left out: items whose centre lies outside a clip in force where
they are drawn (a clip is taken as the bounding box of its path, as design
tools clip to rectangles), and characters a shape filled afterwards covers.
"""

from collections.abc import Iterator
from io import BytesIO
from typing import Any

from pdfminer.converter import PDFPageAggregator
from pdfminer.layout import LAParams, LTChar, LTContainer, LTPage
from pdfminer.pdfinterp import PDFResourceManager
from pdfminer.pdfpage import PDFPage
from pdfminer.utils import apply_matrix_pt

from waste_collection_schedule.service.PdfPages import FastPageInterpreter

_UNCLIPPED = (float("-inf"), float("-inf"), float("inf"), float("inf"))
# Narrower or lower fills are marks and glyph-sized art, not covers.
_MIN_COVER = 25.0


def _paint_over(container: Any, cover: Any) -> None:
    """Remove the characters drawn so far whose centre ``cover`` contains."""
    kept = []
    for item in container._objs:
        if isinstance(item, LTContainer):
            _paint_over(item, cover)
        elif isinstance(item, LTChar) and (
            cover.x0 < (item.x0 + item.x1) / 2 < cover.x1
            and cover.y0 < (item.y0 + item.y1) / 2 < cover.y1
        ):
            continue
        kept.append(item)
    container._objs = kept


class _VisibleAggregator(PDFPageAggregator):
    """Collect only the items whose centre the current clip box contains."""

    clip: tuple[float, float, float, float] = _UNCLIPPED

    def _drop_clipped(self, start: int) -> None:
        x0, y0, x1, y1 = self.clip
        added = self.cur_item._objs[start:]
        self.cur_item._objs[start:] = [
            item
            for item in added
            if x0 <= (item.x0 + item.x1) / 2 <= x1
            and y0 <= (item.y0 + item.y1) / 2 <= y1
        ]

    def render_char(self, *args: Any, **kwargs: Any) -> float:
        start = len(self.cur_item)
        advance = super().render_char(*args, **kwargs)
        self._drop_clipped(start)
        return advance

    def paint_path(self, *args: Any, **kwargs: Any) -> None:
        start = len(self.cur_item)
        super().paint_path(*args, **kwargs)
        self._drop_clipped(start)
        for shape in self.cur_item._objs[start:]:
            if (
                getattr(shape, "fill", False)
                and shape.width > _MIN_COVER
                and shape.height > _MIN_COVER
            ):
                # self._stack holds the page and forms around the current one.
                _paint_over(self._stack[0] if self._stack else self.cur_item, shape)


class _ClippingInterpreter(FastPageInterpreter):
    """Keep the device's clip box in step with W, q, Q and Do."""

    device: _VisibleAggregator

    def init_state(self, ctm: Any) -> None:
        super().init_state(ctm)
        self._clips: list[tuple[float, float, float, float]] = []

    def do_q(self) -> None:
        self._clips.append(self.device.clip)
        super().do_q()

    def do_Q(self) -> None:
        if self._clips:
            self.device.clip = self._clips.pop()
        super().do_Q()

    def do_W(self) -> None:
        points = [
            apply_matrix_pt(self.ctm, (float(x), float(y)))
            for segment in self.curpath
            for x, y in zip(segment[1::2], segment[2::2], strict=True)
        ]
        if points:
            x0, y0, x1, y1 = self.device.clip
            xs, ys = zip(*points, strict=True)
            self.device.clip = (
                max(x0, min(xs)),
                max(y0, min(ys)),
                min(x1, max(xs)),
                min(y1, max(ys)),
            )
        super().do_W()

    def do_W_a(self) -> None:
        self.do_W()

    def do_Do(self, xobjid_arg: Any) -> None:
        # A form's own clips end with the form.
        clip = self.device.clip
        super().do_Do(xobjid_arg)
        self.device.clip = clip


def visible_pages(content: bytes, laparams: LAParams) -> Iterator[LTPage]:
    """``pdfminer.high_level.extract_pages``, honouring clipping paths."""
    resources = PDFResourceManager()
    device = _VisibleAggregator(resources, laparams=laparams)
    interpreter = _ClippingInterpreter(resources, device)
    for page in PDFPage.get_pages(BytesIO(content)):
        device.clip = _UNCLIPPED
        interpreter.process_page(page)
        yield device.get_result()
