"""WM account lookup when an address does not identify exactly one account.

The cassette only covers a single-match address, so the multi-match and Customer
ID paths are exercised here with a mocked session.
"""

import json
import os
import sys
from unittest.mock import MagicMock

import pytest

sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(__file__),
        "../custom_components/waste_collection_schedule",
    ),
)

from waste_collection_schedule.exceptions import (
    SourceArgumentNotFound,
    SourceArgumentRequired,
)
from waste_collection_schedule.service.WasteManagementCalendar import (
    _CalendarClient,
)


def _session(status: int, body: dict | None = None, text: str = "") -> MagicMock:
    response = MagicMock(status_code=status, text=text)
    response.content = json.dumps(body).encode() if body is not None else b""
    response.json.return_value = body
    session = MagicMock()
    session.get.return_value = response
    return session


def _account(ezpay_id, status="ACTIVE", line="RESIDENTIAL"):
    return {"ezpayId": ezpay_id, "status": status, "lineOfBusiness": line}


def _search(session, customer_id=None):
    client = _CalendarClient(
        "1 Main St", "Town", "MI", "00000", customer_id=customer_id
    )
    return client._search_account(MagicMock(session=session, params={}))


def test_narrow_search_asks_for_customer_id():
    body = {"accountsError": {"Error": "Narrow Search", "code": 206}}
    with pytest.raises(SourceArgumentRequired) as err:
        _search(_session(206, body))
    assert err.value.argument == "customer_id"


def test_no_match_still_reports_the_address():
    with pytest.raises(SourceArgumentNotFound) as err:
        _search(_session(204))
    assert err.value.argument == "street"


@pytest.mark.parametrize(
    "accounts",
    [
        [_account("a")],
        [_account("old", status="CANCELLED"), _account("a")],
        [_account("bin", line="ROLLOFF"), _account("a")],
        [_account("a"), _account("a")],
        [_account("a", status="CANCELLED")],
    ],
)
def test_unambiguous_accounts_are_selected(accounts):
    assert _search(_session(200, {"accounts": accounts})) == "a"


def test_several_usable_accounts_ask_for_customer_id():
    body = {"accounts": [_account("a"), _account("b")]}
    with pytest.raises(SourceArgumentRequired) as err:
        _search(_session(200, body))
    assert err.value.argument == "customer_id"


def test_customer_id_is_searched_as_fifteen_digits():
    session = _session(200, {"accounts": [_account("a")]})
    assert _search(session, customer_id="1-23456-78901") == "a"
    assert session.get.call_args.kwargs["params"]["ezpayId"] == "000012345678901"


@pytest.mark.parametrize("status", [204, 400, 403])
def test_rejected_customer_id(status):
    with pytest.raises(SourceArgumentNotFound) as err:
        _search(_session(status, text="explicit deny"), customer_id="1-23456-78901")
    assert err.value.argument == "customer_id"


def test_blocked_request_is_not_reported_as_a_bad_customer_id():
    session = _session(403, text="<HTML>Request blocked</HTML>")
    session.get.return_value.raise_for_status.side_effect = RuntimeError("403")
    with pytest.raises(RuntimeError):
        _search(session, customer_id="1-23456-78901")


def test_malformed_customer_id_is_not_sent():
    session = _session(200)
    with pytest.raises(SourceArgumentNotFound):
        _search(session, customer_id="abc")
    session.get.assert_not_called()
