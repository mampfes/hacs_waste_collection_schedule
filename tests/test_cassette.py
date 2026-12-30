"""Unit tests for the record/replay harness itself (``tests/cassette.py``).

The harness is what every offline source test trusts, so the properties it has
to hold are worth asserting directly rather than inferring from 682 green
replays. The ones here are the subject of #7102:

* a recording stores the request body, on both capture paths;
* replay refuses a request whose body differs from the recorded one;
* a cassette recorded before bodies were stored replays exactly as before.

Everything runs offline: ``replaying`` patches both HTTP stacks, so the requests
these tests issue never leave the process.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import typing

import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))

import cassette


def test_dardanup_scrubber_keeps_calendar_vectors_and_text():
    from io import BytesIO
    from types import SimpleNamespace

    import cassette_scrubbers
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    from waste_collection_schedule.parsers import PdfWordLayoutParser

    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    writer.add_blank_page(width=300, height=200)
    for _ in range(5):
        page = writer.add_blank_page(width=300, height=200)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        stream.set_data(
            b"q 1 0 0 rg 20 20 10 10 re f Q BT /F1 10 Tf 10 170 Td (3-BIN SERVICE 2026) Tj ET BT /F1 8 Tf 22 22 Td (1) Tj ET"
        )
        page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    interactions = [
        {
            "url": "https://example.org/guide.pdf",
            "content_b64": base64.b64encode(output.getvalue()).decode(),
        }
    ]
    cassette_scrubbers.SCRUBBERS["dardanup_wa_gov_au"](interactions, {}, "2026-10-26")
    response = SimpleNamespace(content=base64.b64decode(interactions[0]["content_b64"]))
    layout = PdfWordLayoutParser(min_vectors=5)(response)[0]
    assert {v.page for v in layout.vectors} == set(range(5))
    assert all(v.fill_color == (1, 0, 0) for v in layout.vectors)
    assert len([w for w in layout.words if w.text == "1"]) == 5


@pytest.mark.parametrize(
    "fault,expected_error",
    [
        ("", None),
        ("budget", "above the ceiling"),
        ("completion", "not replayed to completion"),
        ("counters", "missing replay counters"),
        ("worker", "missing results from"),
        ("duplicate", "replayed by multiple workers"),
        ("manifest", "workers disagree on replay budget"),
        ("filtered", None),
    ],
)
def test_parallel_replay_checks_all_worker_results(tmp_path, fault, expected_error):
    """Worker-local success must not conceal an aggregate replay failure."""
    pytest.importorskip("xdist")
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / "test_offline_fixtures.py").write_text(
        """
import os
from types import SimpleNamespace
import pytest

FAULT = os.environ["REPLAY_TEST_FAULT"]
_FIXTURES = [("source", name, os.path.abspath(name)) for name in ("a", "b")]
_CHOICE_FIXTURES = []
_ERROR_FIXTURES = []
_COMPLETED = set()
FALLBACK_BUDGET = 1
cassette = SimpleNamespace(REPLAY_FALLBACKS={}, REPLAY_MATCHES={})

@pytest.mark.parametrize("path", [case[2] for case in _FIXTURES])
def test_offline_replay(path):
    if FAULT != "completion":
        _COMPLETED.add(path)
    if FAULT == "duplicate":
        _COMPLETED.update(case[2] for case in _FIXTURES)
    if FAULT != "counters":
        cassette.REPLAY_FALLBACKS[path] = 1 if FAULT == "budget" else 0
        cassette.REPLAY_MATCHES[path] = 1

def test_the_replay_fallback_budget_is_not_exceeded():
    pytest.fail("the controller must run this check, not a worker")
""",
        encoding="utf-8",
    )
    (tmp_path / "fault_injection.py").write_text(
        """
import os
import pytest

@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session, exitstatus):
    if hasattr(session.config, "workerinput"):
        if os.environ["REPLAY_TEST_FAULT"] == "worker":
            session.config.workeroutput.pop("offline_replay", None)
        if os.environ["REPLAY_TEST_FAULT"] == "manifest" and session.config.workerinput["workerid"] == "gw0":
            session.config.workeroutput["offline_replay"]["budget"] += 1
""",
        encoding="utf-8",
    )
    env = dict(
        os.environ,
        REPLAY_TEST_FAULT=fault,
        PYTHONPATH=os.pathsep.join([os.path.dirname(__file__), str(tmp_path)]),
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "offline_replay",
            "-p",
            "fault_injection",
            "-n",
            "2",
            "-q",
            *(["-k", "replay_fallback_budget"] if fault == "filtered" else []),
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert "cassette replay validation" in result.stdout
    if fault == "filtered":
        assert result.returncode == 0, result.stdout + result.stderr
        assert "Filtered replay run" in result.stdout
        return
    assert "2 passed" in result.stdout, result.stdout + result.stderr
    if expected_error is None:
        assert result.returncode == 0, result.stdout + result.stderr
        assert "0 of 2 replayed requests" in result.stdout
    else:
        assert result.returncode == 1, result.stdout + result.stderr
        assert expected_error in result.stdout


URL = "https://example.invalid/api"


def _b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode("ascii")


def _interaction(**overrides) -> dict:
    it = {
        "key": "",
        "method": "POST",
        "url": URL,
        "final_url": URL,
        "status": 200,
        "encoding": "utf-8",
        "headers": {},
        "content_b64": base64.b64encode(b"ok").decode("ascii"),
    }
    it.update(overrides)
    return it


def _cassette(tmp_path, *interactions: dict, name: str = "case.json") -> str:
    path = os.path.join(tmp_path, name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"recorded_at": "2026-01-01", "interactions": list(interactions)}, fh)
    return path


# --------------------------------------------------------------------------
# Canonical rendering
# --------------------------------------------------------------------------


def test_body_rendering_ignores_key_order():
    """The same payload in a different key order is the same request."""
    assert cassette._body({"json": {"a": 1, "b": 2}}) == cassette._body(
        {"json": {"b": 2, "a": 1}}
    )
    assert cassette._body({"data": {"a": "1", "b": "2"}}) == cassette._body(
        {"data": {"b": "2", "a": "1"}}
    )
    assert cassette._body({"params": {"z": "1", "a": "2"}}) == cassette._body(
        {"params": {"a": "2", "z": "1"}}
    )


def test_body_rendering_is_the_same_however_the_body_was_built():
    """``data=`` as a dict, as a query string and as bytes are one request.

    This is what keeps the fix from making honest refactors look like behaviour
    changes: moving a hand-built body onto ``data=`` must still match.
    """
    as_dict = cassette._body({"data": {"a": 1, "b": "x y"}})
    as_string = cassette._body({"data": "b=x+y&a=1"})
    as_bytes = cassette._body({"data": b"a=1&b=x%20y"})
    assert as_dict == as_string == as_bytes


def test_a_prepared_body_renders_like_the_request_that_produced_it():
    """The ``Session.send`` path and the ``Session.request`` path agree."""

    class _Req:
        body = b'{"b": 2, "a": 1}'

    assert cassette._prepared_body(_Req()) == cassette._body({"json": {"a": 1, "b": 2}})

    class _Form:
        body = "b=2&a=1"

    assert cassette._prepared_body(_Form()) == cassette._body(
        {"data": {"a": 1, "b": 2}}
    )


def test_body_rendering_covers_every_payload_slot():
    """``params`` beside ``json`` is in the body even though the hash misses it.

    ``_body_hash`` returns on the first of json/data/params it finds, so a
    source sending both had its params compared nowhere at all.
    """
    with_params = cassette._body({"json": {"a": 1}, "params": {"page": "2"}})
    without = cassette._body({"json": {"a": 1}, "params": {"page": "3"}})
    assert with_params != without
    assert cassette._body({"json": {"a": 1}, "params": {"page": "2"}}, False) == (
        cassette._body({"json": {"a": 1}, "params": {"page": "3"}}, False)
    )


def test_a_multipart_boundary_does_not_defeat_matching():
    """requests invents a fresh boundary per request; it must not be compared."""

    class _Req:
        body = (
            "--a1b2c3d4e5f6\r\n"
            'Content-Disposition: form-data; name="x"\r\n\r\n1\r\n'
            "--a1b2c3d4e5f6--\r\n"
        )

    class _Same:
        body = _Req.body.replace("a1b2c3d4e5f6", "999888777666")

    assert cassette._prepared_body(_Req()) == cassette._prepared_body(_Same())


def test_an_undecodable_body_still_renders_deterministically():
    class _Req:
        body = b"\xff\xfe\x00binary"

    rendered = cassette._prepared_body(_Req())
    assert "base64:" in rendered
    assert rendered == cassette._prepared_body(_Req())


# --------------------------------------------------------------------------
# Recording
# --------------------------------------------------------------------------


def test_a_capture_always_stores_a_body_field():
    """Empty string included, so an absent field means "recorded before this"."""

    class _Resp:
        status_code = 200
        encoding = "utf-8"
        headers: typing.ClassVar[dict] = {}
        content = b"ok"
        url = URL

    posted = cassette._capture(_Resp(), "post", URL, {"json": {"a": 1}})
    assert json.loads(posted["body"]) == {"body": {"a": 1}}

    plain = cassette._capture(_Resp(), "get", URL, {})
    assert plain["body"] == ""


# --------------------------------------------------------------------------
# Replay
# --------------------------------------------------------------------------


def test_a_matching_body_replays(tmp_path):
    body = cassette._body({"json": {"a": 1}})
    path = _cassette(tmp_path, _interaction(key="k", body=body))
    with cassette.replaying(path):
        resp = requests.Session().request("POST", URL, json={"a": 1})
    assert resp.content == b"ok"


def test_a_changed_body_fails_and_prints_both_sides(tmp_path):
    """The whole point of #7102: a changed body must not replay green."""
    path = _cassette(
        tmp_path, _interaction(key="k", body=cassette._body({"json": {"a": 1}}))
    )
    with pytest.raises(AssertionError) as excinfo:
        with cassette.replaying(path):
            requests.Session().request("POST", URL, json={"a": 2})
    message = str(excinfo.value)
    assert "recorded" in message and "sent" in message
    assert '"a":1' in message and '"a":2' in message


def test_a_changed_get_param_fails(tmp_path):
    """Not only POSTs: the params on a GET were never compared either."""
    path = _cassette(
        tmp_path,
        _interaction(
            key="k", method="GET", body=cassette._body({"params": {"id": "1"}})
        ),
    )
    with pytest.raises(AssertionError):
        with cassette.replaying(path):
            requests.Session().request("GET", URL, params={"id": "2"})


def test_a_cassette_with_no_body_field_replays_as_before(tmp_path):
    """Additive: the 682 cassettes recorded before this keep working untouched."""
    path = _cassette(tmp_path, _interaction(key="mismatched-on-purpose"))
    with cassette.replaying(path):
        resp = requests.Session().request("POST", URL, json={"anything": "at all"})
    assert resp.content == b"ok"


def test_positional_pairing_of_same_url_posts_is_stopped(tmp_path):
    """Two POSTs to one URL were paired by position, not by what was sent.

    The fallback takes the first *unused* interaction with a matching
    method+url, so a body change did not merely fail to be noticed: it could
    hand a request the response recorded for a different one.
    """
    first = cassette._body({"data": {"step": "1"}})
    second = cassette._body({"data": {"step": "2"}})
    path = _cassette(
        tmp_path,
        _interaction(key="a", body=first, content_b64=_b64("one")),
        _interaction(key="b", body=second, content_b64=_b64("two")),
    )
    # Asked for step 2 first, the old matcher handed back step 1's response.
    with cassette.replaying(path):
        resp = requests.Session().request("POST", URL, data={"step": "2"})
    assert resp.content == b"two"


def test_the_fallback_count_is_recorded(tmp_path):
    """The budget gate reads this; an exact-key hit must not be counted."""
    path = _cassette(tmp_path, _interaction(key="not-the-key-we-will-send"))
    with cassette.replaying(path):
        requests.Session().request("POST", URL, json={"a": 1})
    assert cassette.REPLAY_FALLBACKS[os.path.abspath(path)] == 1

    exact = cassette._key("POST", URL, {"json": {"a": 1}})
    path2 = _cassette(tmp_path, _interaction(key=exact), name="exact.json")
    with cassette.replaying(path2):
        requests.Session().request("POST", URL, json={"a": 1})
    assert cassette.REPLAY_FALLBACKS[os.path.abspath(path2)] == 0


# --------------------------------------------------------------------------
# Recording a failure path (expect_exception)
# --------------------------------------------------------------------------
#
# A recording was only ever kept for a clean fetch(), so a source whose guard
# rejects an out-of-area address had no way to pin that path. These assert the
# three outcomes directly; no HTTP is issued, only the persistence decision is
# under test.


class _Rejected(Exception):
    """Stand-in for the SourceArgumentException family."""


def test_an_expected_exception_is_recorded_and_re_raised(tmp_path):
    path = os.path.join(tmp_path, "_error_out_of_area.json")
    with pytest.raises(_Rejected):
        with cassette.recording(path, "2026-01-01", expect_exception=_Rejected):
            raise _Rejected("no such address")

    with open(path, encoding="utf-8") as fh:
        saved = json.load(fh)
    assert saved["expected_error"] == {
        "type": "_Rejected",
        "message": "no such address",
    }
    assert saved["interactions"] == []


def test_an_unexpected_exception_still_discards_the_recording(tmp_path):
    """Unchanged behaviour: only the named family is pinned as 'expected'."""
    path = os.path.join(tmp_path, "_error_out_of_area.json")
    with pytest.raises(ValueError):
        with cassette.recording(path, "2026-01-01", expect_exception=_Rejected):
            raise ValueError("something else broke")
    assert not os.path.exists(path)


def test_a_clean_run_records_no_expected_error(tmp_path):
    """A case that stops raising must not leave a cassette claiming it raised."""
    path = os.path.join(tmp_path, "case.json")
    with cassette.recording(path, "2026-01-01", expect_exception=_Rejected):
        pass
    with open(path, encoding="utf-8") as fh:
        assert "expected_error" not in json.load(fh)


def test_the_http_stacks_are_restored_after_an_expected_exception(tmp_path):
    """The patch is undone on the failure path too, not only the clean one."""
    original = requests.Session.request
    path = os.path.join(tmp_path, "_error_out_of_area.json")
    with pytest.raises(_Rejected):
        with cassette.recording(path, "2026-01-01", expect_exception=_Rejected):
            raise _Rejected("no such address")
    assert requests.Session.request is original


def test_abfallplus_replay_restores_recorded_client_ids_and_pins_app(tmp_path):
    import uuid

    sys.path.insert(
        0,
        os.path.join(
            os.path.dirname(__file__), "../custom_components/waste_collection_schedule"
        ),
    )
    from waste_collection_schedule.service import AppAbfallplusDe

    original = AppAbfallplusDe._new_client_id
    original_uuid4 = uuid.uuid4
    ids = [str(uuid.UUID(int=1)), str(uuid.UUID(int=2))]
    url = "https://app.abfallplus.de/config.xml"
    interactions = [
        _interaction(
            url=url,
            body=cassette._body(
                {"data": {"app_id": "de.abfallplus.ahe", "client": client_id}}
            ),
        )
        for client_id in ids
    ]
    path = _cassette(tmp_path, *interactions)
    with cassette.replaying(path):
        # Only the service's seam is patched; uuid4 stays random for everyone.
        assert uuid.uuid4 is original_uuid4
        for expected in ids:
            client_id = AppAbfallplusDe._new_client_id()
            assert client_id == expected
            assert (
                requests.post(
                    url, data={"app_id": "de.abfallplus.ahe", "client": client_id}
                ).text
                == "ok"
            )
    assert AppAbfallplusDe._new_client_id is original

    with cassette.replaying(path):
        with pytest.raises(
            AssertionError, match="recorded request body does not match"
        ):
            requests.post(
                url,
                data={
                    "app_id": "wrong.app",
                    "client": AppAbfallplusDe._new_client_id(),
                },
            )
    assert AppAbfallplusDe._new_client_id is original


@pytest.mark.parametrize("address", ["MATCH", "MATCH INVERCARGILL", "missing"])
def test_wastenet_scrubber_keeps_matches_and_original_fallback_suggestions(address):
    import cassette_scrubbers

    rows = [{"address": f"other {i}"} for i in range(8)] + [
        {"address": "MATCH, Invercargill"},
        {"address": "MATCH nearby"},
    ]
    interaction = _interaction(
        url="https://www.wastenet.org.nz/client-api/icc/rubbish/address-list",
        content_b64=_b64(json.dumps(rows)),
    )
    original_body = interaction.get("body")
    scrub = cassette_scrubbers.for_case(
        "wastenet_org_nz", {"address": address}, "2026-10-25"
    )
    assert scrub is not None
    scrub(
        [interaction],
    )
    kept = json.loads(base64.b64decode(interaction["content_b64"]))
    wanted = address.replace(" INVERCARGILL", ", Invercargill").lower()
    assert kept == [
        row for i, row in enumerate(rows) if i < 5 or wanted in row["address"].lower()
    ]
    assert interaction.get("body") == original_body


def test_replayed_headers_are_case_insensitive():
    response = cassette.CassetteResponse(
        {
            "status": 303,
            "content_b64": "",
            "headers": {"location": "/next", "Content-Type": "text/html"},
        }
    )
    assert response.headers["Location"] == "/next"
    assert response.headers.get("content-type") == "text/html"


def test_ritl_scrubber_removes_information_pages_and_preserves_calendar_marks():
    from io import BytesIO
    from pathlib import Path

    import cassette_scrubbers
    from fixtures_support import fixture_path
    from pypdf import PdfReader, PdfWriter
    from waste_collection_schedule.source.ritl_ca import Source

    data = json.loads(
        Path(fixture_path("ritl_ca", "Lac-Supérieur Secteur 1")).read_text()
    )
    item = next(item for item in data["interactions"] if ".pdf" in item["url"])
    writer = PdfWriter()
    writer.add_page(PdfReader(BytesIO(base64.b64decode(item["content_b64"]))).pages[0])
    writer.add_blank_page(width=800, height=600)
    output = BytesIO()
    writer.write(output)
    item["content_b64"] = base64.b64encode(output.getvalue()).decode()
    expected = Source.parse([cassette.CassetteResponse(item)])
    body, url = item.get("body"), item["url"]
    cassette_scrubbers.for_case("ritl_ca", {}, "2026-10-26")([item])
    assert len(PdfReader(BytesIO(base64.b64decode(item["content_b64"]))).pages) == 1
    assert Source.parse([cassette.CassetteResponse(item)]) == expected
    assert (item.get("body"), item["url"]) == (body, url)


def test_shropshire_scrubber_empties_service_images_and_keeps_schedules():
    import cassette_scrubbers

    body = {
        "propertyInfo": {"id": "1"},
        "activeServices": [
            {
                "serviceName": "General Waste Collection",
                "serviceImage": "data:image/jpeg;base64,AAAA",
                "serviceSchedules": [{"currentScheduledDate": "2026-12-19"}],
            }
        ],
    }
    item = {
        "content_b64": base64.b64encode(json.dumps(body).encode()).decode(),
        "url": "https://bins.shropshire.gov.uk/api/getCollectionDays",
    }
    cassette_scrubbers.SCRUBBERS["shropshire_gov_uk"]([item], {}, "2026-12-15")
    scrubbed = json.loads(base64.b64decode(item["content_b64"]))
    body["activeServices"][0]["serviceImage"] = ""
    assert scrubbed == body


def test_hu_calendar_scrubber_keeps_text_and_the_request_nonce():
    import cassette_scrubbers

    page = (
        b"<!DOCTYPE html><html><head><style>p{}</style><script>track()</script>"
        b'<script>var naptar27T1ajax = {"ajaxurl":"x","nonce":"1"};</script></head>'
        b'<body><a style="color:red" href="a.pdf">Elek</a></body></html>'
    )
    item = {"content_b64": base64.b64encode(page).decode("ascii")}
    cassette_scrubbers.SCRUBBERS["tappe_hu"]([item], {}, "2026-12-26")
    assert base64.b64decode(item["content_b64"]) == (
        b"<!DOCTYPE html><html><head>"
        b'<script>var naptar27T1ajax = {"ajaxurl":"x","nonce":"1"};</script></head>'
        b'<body><a href="a.pdf">Elek</a></body></html>'
    )


def test_bfhullkft_scrubber_keeps_the_own_table_and_all_headings():
    import cassette_scrubbers

    def fold(name):
        rows = "".join(f"<tr><td>{name} {n}</td></tr>" for n in range(4))
        return f"<details><summary>{name}</summary><table>{rows}</table></details>"

    page = "<html>" + fold("Tihany") + fold("Zánka") + "</html>"
    item = {"content_b64": base64.b64encode(page.encode()).decode("ascii")}
    cassette_scrubbers.SCRUBBERS["bfhullkft_hu"](
        [item], {"municipality": "tihany"}, "2026-12-26"
    )
    kept = base64.b64decode(item["content_b64"]).decode()
    assert "Tihany 3" in kept and "Zánka 1" in kept and "Zánka 2" not in kept


def test_hu_calendar_scrubber_drops_the_author_even_from_a_small_pdf():
    from io import BytesIO

    import cassette_scrubbers
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=10, height=10)
    writer.add_metadata({"/Author": "Jane Doe"})
    output = BytesIO()
    writer.write(output)
    item = {"content_b64": base64.b64encode(output.getvalue()).decode("ascii")}
    cassette_scrubbers.SCRUBBERS["tappe_hu"]([item], {}, "2026-12-26")
    kept = base64.b64decode(item["content_b64"])
    assert b"Jane Doe" not in kept
    assert len(PdfReader(BytesIO(kept)).pages) == 1
