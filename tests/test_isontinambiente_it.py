import sys
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.append(
    str(Path(__file__).parents[1] / "custom_components" / "waste_collection_schedule")
)

from waste_collection_schedule.source import isontinambiente_it

HEADER = """
<div class="d-flex justify-content-between align-items-center mt-5">
<a href="?month=11&amp;year=2026&amp;indirizzo=1172"><i class="fa-solid fa-chevron-left"></i></a>
<h3>Dicembre 2026</h3>
<a href="?month=1&amp;year=2027&amp;indirizzo=1172"><i class="fa-solid fa-chevron-right"></i></a>
</div>
"""

TABLE = """
<table class="calendar">
<thead><tr><th>Lunedì</th><th>Martedì</th></tr></thead>
<tbody><tr>
<td>1 <div class="dot marrone"></div></td>
<td>2 <div class="dot viola"></div><div class="dot grigio"></div></td>
</tr></tbody>
</table>
"""

LEGEND = """
<div class="row g-0 legend">
<div class="col align-items-center"><span class="dot viola"></span> Carta e cartone</div>
<div class="col align-items-center"><span class="dot marrone"></span> Organico umido</div>
<div class="col align-items-center"><span class="dot grigio"></span> Secco residuo</div>
</div>
"""

# Before December 2026 the table sat directly between header and legend; the
# site now wraps it in a scrollable div (issue #8368).
PAGES = {
    "unwrapped": f"<div>{HEADER}{TABLE}{LEGEND}</div>",
    "wrapped": f'<div>{HEADER}<div class="calendar-scroll">{TABLE}</div>{LEGEND}</div>',
}


class Response:
    def __init__(self, text: str):
        self.text = text

    def raise_for_status(self) -> None:
        return None


@pytest.mark.parametrize("layout", PAGES)
def test_fetch_reads_calendar(layout: str) -> None:
    with patch.object(
        isontinambiente_it.requests, "get", return_value=Response(PAGES[layout])
    ):
        entries = isontinambiente_it.Source(address_id=1172).fetch()

    assert [(e.date, e.type) for e in entries] == [
        (date(2026, 12, 1), "Organico umido"),
        (date(2026, 12, 2), "Carta e cartone"),
        (date(2026, 12, 2), "Secco residuo"),
    ]
