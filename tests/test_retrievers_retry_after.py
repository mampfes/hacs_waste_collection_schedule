"""Offline unit tests for Retry-After handling in shared retrievers."""

from __future__ import annotations

import datetime
import os
import sys
from email.utils import format_datetime
from unittest.mock import MagicMock, patch

import pytest
from curl_cffi.requests.exceptions import HTTPError

sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(__file__), "../custom_components/waste_collection_schedule"
    ),
)

from waste_collection_schedule import retrievers


@pytest.fixture(autouse=True)
def _reset_cooldowns():
    retrievers.clear_rate_limit_cooldowns()
    yield
    retrievers.clear_rate_limit_cooldowns()


def _source(**params):
    source = MagicMock()
    source.params = params
    source.API_URL = "https://api.example.test/schedule"
    source._params = None
    source._data = None
    source._json = None
    source._headers = None
    source.TIMEOUT = 30
    return source


class TestParseRetryAfter:
    def test_parses_integer_and_zero_seconds(self):
        assert retrievers._parse_retry_after({"Retry-After": "120"}) == 120.0
        assert retrievers._parse_retry_after({"retry-after": " 0 "}) == 0.0
        assert retrievers._parse_retry_after({"RETRY-AFTER": "2.5"}) == 2.5

    def test_parses_http_date_and_clamps_past_to_zero(self):
        now = datetime.datetime(2026, 12, 21, 22, 0, 0, tzinfo=datetime.UTC)
        future = format_datetime(now + datetime.timedelta(seconds=45), usegmt=True)
        past = format_datetime(now - datetime.timedelta(seconds=30), usegmt=True)

        assert retrievers._parse_retry_after(
            {"Retry-After": future}, now=now.timestamp()
        ) == pytest.approx(45.0)
        assert (
            retrievers._parse_retry_after({"Retry-After": past}, now=now.timestamp())
            == 0.0
        )

    def test_rejects_missing_negative_or_invalid_values(self):
        assert retrievers._parse_retry_after(None) is None
        assert retrievers._parse_retry_after({}) is None
        assert retrievers._parse_retry_after({"Retry-After": ""}) is None
        assert retrievers._parse_retry_after({"Retry-After": "-5"}) is None
        assert retrievers._parse_retry_after({"Retry-After": "nan"}) is None
        assert retrievers._parse_retry_after({"Retry-After": "inf"}) is None
        assert retrievers._parse_retry_after({"Retry-After": "not-a-date"}) is None

    @pytest.mark.parametrize(
        "value",
        ["31536000", "99999999999999", "1e300", "Fri, 31 Dec 9999 23:59:59 GMT"],
    )
    def test_clamps_excessive_values_to_one_day(self, value):
        assert retrievers._parse_retry_after({"Retry-After": value}) == 86400.0


class TestRequestRetryAfter:
    def test_short_429_retry_after_waits_and_retries_once(self):
        source = _source()
        limited = MagicMock(status_code=429, headers={"Retry-After": "3"})
        ok = MagicMock(status_code=200, headers={}, text="ok")
        source.session.get.side_effect = [limited, ok]

        with patch.object(retrievers.time, "sleep") as sleep_mock:
            response = retrievers.Request("https://api.example.test/items")(source)

        assert response is ok
        assert source.session.get.call_count == 2
        sleep_mock.assert_called_once_with(3.0)

    def test_short_429_http_date_waits_and_retries_once(self):
        source = _source()
        now = datetime.datetime(2026, 12, 21, 22, 0, 0, tzinfo=datetime.UTC)
        header_date = format_datetime(now + datetime.timedelta(seconds=4), usegmt=True)
        limited = MagicMock(status_code=429, headers={"Retry-After": header_date})
        ok = MagicMock(status_code=200, headers={}, text="ok")
        source.session.get.side_effect = [limited, ok]

        with (
            patch.object(retrievers.time, "time", return_value=now.timestamp()),
            patch.object(retrievers.time, "sleep") as sleep_mock,
        ):
            response = retrievers.Request("https://api.example.test/items")(source)

        assert response is ok
        assert source.session.get.call_count == 2
        sleep_mock.assert_called_once_with(4.0)

    def test_short_429_retry_still_rate_limited_raises_without_second_retry(self):
        source = _source()
        first = MagicMock(status_code=429, headers={"Retry-After": "2"})
        second = MagicMock(status_code=429, headers={"Retry-After": "60"})
        source.session.get.side_effect = [first, second]

        with (
            patch.object(retrievers.time, "sleep") as sleep_mock,
            pytest.raises(retrievers.RateLimitedError) as raised,
        ):
            retrievers.Request("https://api.example.test/items")(source)

        assert isinstance(raised.value, HTTPError)
        assert raised.value.response is second
        assert raised.value.retry_after == 60.0
        assert raised.value.retry_at is not None
        assert "HTTP 429" in str(raised.value)
        assert "60 s" in str(raised.value)
        assert source.session.get.call_count == 2
        sleep_mock.assert_called_once_with(2.0)

    def test_long_429_retry_after_fails_fast_and_remembers_host_cooldown(self):
        source = _source()
        limited = MagicMock(status_code=429, headers={"Retry-After": "120"})
        source.session.get.return_value = limited

        with (
            patch.object(retrievers.time, "sleep") as sleep_mock,
            pytest.raises(retrievers.RateLimitedError) as first_err,
        ):
            retrievers.Request("https://api.example.test/cities")(source)

        sleep_mock.assert_not_called()
        assert source.session.get.call_count == 1
        assert "rate-limited" in str(first_err.value)
        assert "120 s" in str(first_err.value)

        # Follow-up request to the same host fails fast without hitting the network.
        with pytest.raises(retrievers.RateLimitedError) as second_err:
            retrievers.Request("https://api.example.test/cities/15/collections")(source)

        assert source.session.get.call_count == 1
        assert "Skipping request" in str(second_err.value)
        assert "api.example.test" in str(second_err.value)
        assert second_err.value.response is None

        # A different host is unaffected.
        ok = MagicMock(status_code=200, headers={})
        source.session.get.return_value = ok
        assert retrievers.Request("https://other.example.test/items")(source) is ok
        assert source.session.get.call_count == 2

    def test_host_cooldown_expires_after_deadline(self):
        source = _source()
        limited = MagicMock(status_code=429, headers={"Retry-After": "60"})
        ok = MagicMock(status_code=200, headers={})
        source.session.get.side_effect = [limited, ok]

        now_mono = 1000.0
        with (
            patch.object(retrievers.time, "monotonic", side_effect=lambda: now_mono),
            pytest.raises(retrievers.RateLimitedError),
        ):
            retrievers.Request("https://api.example.test/a")(source)

        now_mono = 1061.0
        with patch.object(retrievers.time, "monotonic", side_effect=lambda: now_mono):
            assert retrievers.Request("https://api.example.test/b")(source) is ok
        assert source.session.get.call_count == 2

    def test_429_without_retry_after_raises_clear_error_and_sets_no_cooldown(self):
        source = _source()
        limited = MagicMock(status_code=429, headers={})
        ok = MagicMock(status_code=200, headers={})
        source.session.get.side_effect = [limited, ok]

        with pytest.raises(retrievers.RateLimitedError) as raised:
            retrievers.Request("https://api.example.test/a")(source)

        assert isinstance(raised.value, HTTPError)
        assert raised.value.retry_after is None
        assert "HTTP 429" in str(raised.value)

        # No cooldown was recorded, so the next request still goes through.
        assert retrievers.Request("https://api.example.test/b")(source) is ok
        assert source.session.get.call_count == 2

    def test_503_with_retry_after_is_honored_while_bare_503_passes_through(self):
        source = _source()
        unavailable = MagicMock(status_code=503, headers={"Retry-After": "2"})
        ok = MagicMock(status_code=200, headers={})
        source.session.get.side_effect = [unavailable, ok]

        with patch.object(retrievers.time, "sleep") as sleep_mock:
            assert retrievers.Request("https://api.example.test/a")(source) is ok
        sleep_mock.assert_called_once_with(2.0)

        bare_503 = MagicMock(status_code=503, headers={})
        bare_503.raise_for_status.side_effect = HTTPError("503", response=bare_503)
        source.session.get.side_effect = [bare_503]
        with pytest.raises(HTTPError) as raised:
            retrievers.Request("https://api.example.test/b")(source)
        assert not isinstance(raised.value, retrievers.RateLimitedError)

    def test_excessive_retry_after_raises_rate_limited_error(self):
        source = _source()
        source.session.get.return_value = MagicMock(
            status_code=429, headers={"Retry-After": "99999999999999"}
        )

        for _ in range(2):
            with pytest.raises(retrievers.RateLimitedError):
                retrievers.Request("https://api.example.test/a")(source)
        assert source.session.get.call_count == 1

    @pytest.mark.parametrize("extra", [{}, {"Retry-After": "2"}])
    def test_cloudflare_challenge_keeps_its_own_error(self, extra):
        source = _source()
        source.session.get.return_value = MagicMock(
            status_code=429, headers={"cf-mitigated": "challenge", **extra}
        )

        with (
            patch.object(retrievers.time, "sleep") as sleep_mock,
            pytest.raises(retrievers.CloudflareChallengeError),
        ):
            retrievers.Request("https://api.example.test/a")(source)
        sleep_mock.assert_not_called()

    def test_opt_out_disables_retry_after_and_cooldown(self):
        source = _source()
        limited = MagicMock(status_code=429, headers={"Retry-After": "120"})
        source.session.get.return_value = limited

        response = retrievers.Request(
            "https://api.example.test/a",
            raise_for_status=False,
            honor_retry_after=False,
        )(source)
        assert response is limited
        assert source.session.get.call_count == 1

    def test_negative_max_retry_after_rejected(self):
        with pytest.raises(ValueError, match="max_retry_after"):
            retrievers.Request("https://api.example.test/a", max_retry_after=-1)
        with pytest.raises(ValueError, match="max_retry_after"):
            retrievers.HttpGetRetriever(
                "https://api.example.test/a", max_retry_after=-1
            )
        with pytest.raises(ValueError, match="max_retry_after"):
            retrievers.HttpPostRetriever(
                "https://api.example.test/a", max_retry_after=-1
            )


class TestHttpRetrieversRetryAfter:
    def test_http_get_retriever_retries_short_429_and_preserves_404(self):
        source = _source()
        limited = MagicMock(status_code=429, headers={"Retry-After": "1"})
        not_found = MagicMock(status_code=404, headers={})
        source.session.get.side_effect = [limited, not_found]

        retriever = retrievers.HttpGetRetriever(
            "https://svozodpadu.eu/api/cities/999/collections"
        )
        with patch.object(retrievers.time, "sleep") as sleep_mock:
            response = retriever(source)

        assert response is not_found
        sleep_mock.assert_called_once_with(1.0)
        assert source.session.get.call_count == 2

    def test_http_post_retriever_shares_host_cooldown_with_request(self):
        source = _source()
        limited = MagicMock(status_code=429, headers={"Retry-After": "90"})
        source.session.post.return_value = limited

        post = retrievers.HttpPostRetriever(
            "https://api.example.test/search", json={"q": "x"}
        )
        with pytest.raises(retrievers.RateLimitedError):
            post(source)

        with pytest.raises(retrievers.RateLimitedError):
            retrievers.Request("https://api.example.test/other")(source)
        source.session.get.assert_not_called()

    def test_default_http_get_and_post_honor_retry_after(self):
        source = _source()
        limited = MagicMock(status_code=429, headers={"Retry-After": "1"})
        ok = MagicMock(status_code=200, headers={})
        source.session.get.side_effect = [limited, ok]

        with patch.object(retrievers.time, "sleep") as sleep_mock:
            assert retrievers.http_get(source) is ok
        sleep_mock.assert_called_once_with(1.0)

        source.session.post.side_effect = [limited, ok]
        with patch.object(retrievers.time, "sleep") as sleep_mock:
            assert retrievers.http_post(source) is ok
        sleep_mock.assert_called_once_with(1.0)

    def test_legacy_http_get_and_post_honor_retry_after(self):
        source = _source()
        limited = MagicMock(status_code=429, headers={"Retry-After": "1"})
        ok = MagicMock(status_code=200, headers={})

        with (
            patch.object(
                retrievers._plain_requests, "get", side_effect=[limited, ok]
            ) as get_mock,
            patch.object(retrievers.time, "sleep") as sleep_mock,
        ):
            response = retrievers.LegacyHttpGetRetriever(
                "https://legacy.example.test/a"
            )(source)
        assert response is ok
        assert get_mock.call_count == 2
        sleep_mock.assert_called_once_with(1.0)

        with (
            patch.object(
                retrievers._plain_requests, "post", side_effect=[limited, ok]
            ) as post_mock,
            patch.object(retrievers.time, "sleep") as sleep_mock,
        ):
            response = retrievers.LegacyHttpPostRetriever(
                "https://legacy.example.test/b"
            )(source)
        assert response is ok
        assert post_mock.call_count == 2
        sleep_mock.assert_called_once_with(1.0)
