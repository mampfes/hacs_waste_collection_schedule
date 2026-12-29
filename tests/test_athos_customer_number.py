"""The conditional customer number page of the Athos wizard (bmv_at, #8822).

No test address is protected, so the cassettes only cover the flow without it.
"""

from types import SimpleNamespace

import pytest
from waste_collection_schedule.exceptions import (
    SourceArgumentException,
    SourceArgumentRequired,
)
from waste_collection_schedule.source.bmv_at import Source

ADDRESS = {"ort": "ORT", "strasse": "STRASSE", "hausnummer": 1}


def _page(name: str, value: str = "") -> str:
    return f'<input type="HIDDEN" name="PageName" value="{name}">{value}'


PROMPT = _page("Prompt", '<input type="text" name="KundenNrBlock">')
CALENDAR = "BEGIN:VCALENDAR"


class _Session:
    def __init__(self, *pages: str) -> None:
        self.pages = list(pages)
        self.posted: list[dict] = []

    def _response(self) -> SimpleNamespace:
        return SimpleNamespace(
            text=self.pages.pop(0), status_code=200, raise_for_status=lambda: None
        )

    def get(self, url, **kwargs):
        return self._response()

    def post(self, url, data=None, **kwargs):
        self.posted.append(data)
        return self._response()


def _retrieve(session: _Session, **params):
    # BaseSource.session is read-only; the retriever only needs these two.
    source = SimpleNamespace(session=session, params=Source(**ADDRESS, **params).params)
    return Source.retrieve(source)


def test_no_prompt_skips_the_customer_number_step():
    session = _Session(
        _page("Start"), _page("Ort"), _page("Strasse"), _page("List"), CALENDAR
    )

    assert _retrieve(session, kundennummer="123").text == CALENDAR
    assert len(session.posted) == 4
    assert all("KundenNrBlock" not in data for data in session.posted)
    assert session.posted[-1]["PageName"] == "Terminliste"


def test_prompt_is_answered_from_its_own_page_state():
    session = _Session(
        _page("Start"),
        _page("Ort"),
        _page("Strasse"),
        PROMPT,
        _page("List", '<input type="hidden" name="Token" value="new">'),
        CALENDAR,
    )

    assert _retrieve(session, kundennummer=" 123 ").text == CALENDAR
    prompt, download = session.posted[-2:]
    assert prompt["PageName"] == "Prompt"
    assert prompt["KundenNrBlock"] == "123"
    assert prompt["SubmitAction"] == "forward"
    assert download["Token"] == "new"
    assert download["SubmitAction"] == "filedownload_ICAL"
    assert "KundenNrBlock" not in download


def test_prompt_without_customer_number_asks_for_it():
    session = _Session(_page("Start"), _page("Ort"), _page("Strasse"), PROMPT)

    with pytest.raises(SourceArgumentRequired) as error:
        _retrieve(session)
    assert error.value.argument == "kundennummer"


def test_rejected_customer_number_is_not_echoed():
    session = _Session(_page("Start"), _page("Ort"), _page("Strasse"), PROMPT, PROMPT)

    with pytest.raises(SourceArgumentException) as error:
        _retrieve(session, kundennummer="987654")
    assert error.value.argument == "kundennummer"
    assert "987654" not in str(error.value)
