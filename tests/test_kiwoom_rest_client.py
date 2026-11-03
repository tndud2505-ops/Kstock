from __future__ import annotations

import io
import json
import os
import tempfile
import traceback
import unittest
import urllib.error
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

import pandas as pd
import requests

from domains.market_data.kiwoom_rest_client import (
    KiwoomRestApiError,
    KiwoomRestAuthenticationError,
    KiwoomRestConfig,
    KiwoomRestMarketDataClient,
    KiwoomRestNetworkError,
    KiwoomRestProtocolRedirectError,
    KiwoomRestReadOnlyViolation,
    KiwoomRestTransport,
    _NoRedirectHandler,
    _UrllibSession,
)
from domains.market_data.provider_factory import load_key_value_env
from domains.market_data.provider_factory import create_market_data_client


class _FakeResponse:
    def __init__(
        self,
        payload: dict,
        *,
        status_code: int = 200,
        headers: dict[str, str] | None = None,
        json_error: Exception | None = None,
        content: bytes = b"",
    ) -> None:
        self._payload = payload
        self.status_code = status_code
        self.headers = headers or {}
        self._json_error = json_error
        self.content = content

    def json(self) -> dict:
        if self._json_error is not None:
            raise self._json_error
        return self._payload


class _FakeSession:
    def __init__(self, responses: list[Any]) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    def request(self, **kwargs):
        self.calls.append(kwargs)
        if not self.responses:
            raise AssertionError("unexpected HTTP request")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def _config() -> KiwoomRestConfig:
    return KiwoomRestConfig(
        base_url="https://mockapi.kiwoom.com",
        app_key="test-app-key-value",
        app_secret="test-app-secret-value",
        requests_per_second=4.0,
        timeout_seconds=3.0,
        max_retries=2,
    )


class KiwoomRestTransportTest(unittest.TestCase):
    def test_short_list_absence_requires_a_verified_list_field(self) -> None:
        for body, expected_error in (
            ({"return_code": 0, "shrts_trnsn": []}, False),
            ({"return_code": 0}, True),
            ({"return_code": 0, "shrts_trnsn": "invalid"}, True),
            ({"return_code": 0, "shrts_trnsn": None}, True),
            ({"return_code": 0, "shrts_trnsn": {}}, True),
            ({"return_code": 0, "shrts_trnsn": [None]}, True),
        ):
            with self.subTest(body=body):
                session = _FakeSession([
                    _FakeResponse({"token": "test-token", "expires_dt": "20991231235959"}),
                    _FakeResponse(body),
                ])
                client = KiwoomRestMarketDataClient(KiwoomRestTransport(_config(), session=session, sleeper=lambda _: None))
                if expected_error:
                    with self.assertRaises(KiwoomRestApiError):
                        client.get_short_sale_trend("005930", "20260701", "20260714")
                else:
                    self.assertEqual(client.get_short_sale_trend("005930", "20260701", "20260714"), [])

    def test_default_requests_transport_preserves_read_only_timeout_and_redirect_policy(self) -> None:
        session = _FakeSession([
            _FakeResponse({"token": "test-token", "expires_dt": "20991231235959"}),
            _FakeResponse({"return_code": 0}),
        ])
        with patch("domains.market_data.kiwoom_rest_client.requests.Session", return_value=session):
            transport = KiwoomRestTransport(_config(), sleeper=lambda _: None)
            transport.request("ka10099", "/api/dostk/stkinfo", {})
            with self.assertRaises(KiwoomRestReadOnlyViolation):
                transport.request("kt10000", "/api/dostk/ordr", {})
        self.assertEqual(len(session.calls), 2)
        self.assertTrue(all(call["allow_redirects"] is False for call in session.calls))
        self.assertTrue(all(call["timeout"] == 3.0 for call in session.calls))

    def test_default_requests_network_retries_do_not_expose_request_secrets(self) -> None:
        secret = "test-app-secret-value"
        session = _FakeSession([
            requests.exceptions.ConnectionError(f"request failed with secretkey={secret}")
            for _ in range(3)
        ])
        with patch("domains.market_data.kiwoom_rest_client.requests.Session", return_value=session):
            transport = KiwoomRestTransport(_config(), sleeper=lambda _: None)
            try:
                transport.ensure_token()
            except KiwoomRestAuthenticationError:
                diagnostic = traceback.format_exc()
            else:
                self.fail("expected sanitized network failure")
        self.assertNotIn(secret, diagnostic)
        self.assertEqual(len(session.calls), 3)
        self.assertEqual(transport.retry_metrics()["by_api"], {"oauth2": 2})

    def test_urllib_transport_preserves_302_instead_of_following_to_html(self) -> None:
        location = "http://api.kiwoom.com/start.html?secret=query-value"
        redirect_error = urllib.error.HTTPError(
            "https://api.kiwoom.com/oauth2/token",
            302,
            "Found",
            {"Location": location, "Content-Type": "text/html"},
            io.BytesIO(b"redirect body"),
        )
        opener = Mock()
        opener.open.side_effect = redirect_error

        with (
            patch("urllib.request.build_opener", return_value=opener) as build_opener,
            patch("urllib.request.urlopen") as legacy_urlopen,
        ):
            response = _UrllibSession().request(
                method="POST",
                url="https://api.kiwoom.com/oauth2/token",
                headers={"Content-Type": "application/json"},
                json={"secretkey": "test-app-secret-value"},
                timeout=3.0,
                allow_redirects=False,
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], location)
        self.assertTrue(any(isinstance(arg, _NoRedirectHandler) for arg in build_opener.call_args.args))
        legacy_urlopen.assert_not_called()

    def test_oauth_protocol_redirect_retries_once_and_sanitizes_location(self) -> None:
        redirect = lambda: _FakeResponse(
            {},
            status_code=302,
            headers={
                "Location": (
                    "http://test-app-key-value:test-app-secret-value@api.kiwoom.com/"
                    "start/test-app-secret-value?secret=test-app-secret-value#private"
                )
            },
            json_error=ValueError("redirect HTML"),
            content=b"test-app-secret-value body must not be reported",
        )
        session = _FakeSession([redirect(), redirect(), redirect()])
        sleeps: list[float] = []
        transport = KiwoomRestTransport(_config(), session=session, sleeper=sleeps.append)

        with self.assertRaises(KiwoomRestProtocolRedirectError) as raised:
            transport.ensure_token()

        error = raised.exception
        self.assertEqual(error.classification, "oauth_protocol_redirect")
        self.assertEqual(error.status_code, 302)
        self.assertEqual(error.location_scheme, "http")
        self.assertEqual(error.location_host, "api.kiwoom.com")
        self.assertEqual(error.location_path, "/start/[redacted]")
        self.assertEqual(len(session.calls), 2)
        self.assertTrue(all(call["allow_redirects"] is False for call in session.calls))
        self.assertEqual(sleeps, [0.5])
        self.assertEqual(transport.retry_metrics()["by_api"], {"oauth2": 1})
        message = str(error)
        self.assertIn("oauth_protocol_redirect", message)
        self.assertIn("location_scheme=http", message)
        self.assertIn("location_host=api.kiwoom.com", message)
        self.assertIn("location_path=/start/[redacted]", message)
        self.assertNotIn("query-value", message)
        self.assertNotIn("secret=", message)
        self.assertNotIn("private", message)
        self.assertNotIn("body must not be reported", message)
        self.assertNotIn("test-app-key-value", message)
        self.assertNotIn("test-app-secret-value", message)

    def test_oauth_protocol_redirect_can_recover_on_single_confirmation(self) -> None:
        session = _FakeSession(
            [
                _FakeResponse(
                    {},
                    status_code=302,
                    headers={"Location": "http://api.kiwoom.com/start.html"},
                ),
                _FakeResponse(
                    {
                        "return_code": 0,
                        "token": "access-token",
                        "token_type": "bearer",
                        "expires_dt": "20991231235959",
                    }
                ),
            ]
        )
        transport = KiwoomRestTransport(_config(), session=session, sleeper=lambda _: None)

        self.assertEqual(transport.ensure_token(), "access-token")
        self.assertEqual(len(session.calls), 2)
        self.assertEqual(transport.retry_metrics()["by_api"], {"oauth2": 1})

    def test_oauth_rate_limit_and_server_error_keep_existing_retry_policy(self) -> None:
        session = _FakeSession(
            [
                _FakeResponse(
                    {"return_code": 1700, "return_msg": "rate limited"},
                    status_code=429,
                    headers={"Retry-After": "0.25"},
                ),
                _FakeResponse(
                    {"return_code": -1, "return_msg": "temporary upstream error"},
                    status_code=503,
                ),
                _FakeResponse(
                    {
                        "return_code": 0,
                        "token": "access-token",
                        "token_type": "bearer",
                        "expires_dt": "20991231235959",
                    }
                ),
            ]
        )
        sleeps: list[float] = []
        transport = KiwoomRestTransport(_config(), session=session, sleeper=sleeps.append)

        self.assertEqual(transport.ensure_token(), "access-token")
        self.assertEqual(sleeps, [0.25, 1.0])
        self.assertEqual(transport.retry_metrics()["by_api"], {"oauth2": 2})
        self.assertTrue(all(call["allow_redirects"] is False for call in session.calls))

    def test_oauth_and_read_only_headers_are_applied_without_secret_repr(self) -> None:
        session = _FakeSession(
            [
                _FakeResponse(
                    {
                        "return_code": 0,
                        "token": "access-token",
                        "token_type": "bearer",
                        "expires_dt": "20991231235959",
                    }
                ),
                _FakeResponse({"return_code": 0, "list": []}),
            ]
        )
        transport = KiwoomRestTransport(_config(), session=session, sleeper=lambda _: None)

        response = transport.request("ka10099", "/api/dostk/stkinfo", {"mrkt_tp": "0"})

        self.assertEqual(response.body["return_code"], 0)
        self.assertEqual(session.calls[0]["url"], "https://mockapi.kiwoom.com/oauth2/token")
        self.assertEqual(session.calls[1]["headers"]["api-id"], "ka10099")
        self.assertEqual(session.calls[1]["headers"]["authorization"], "Bearer access-token")
        self.assertNotIn("test-app-key-value", repr(transport))
        self.assertNotIn("test-app-secret-value", repr(transport))
        self.assertNotIn("test-app-secret-value", repr(_config()))

    def test_continuation_headers_are_forwarded(self) -> None:
        session = _FakeSession(
            [
                _FakeResponse(
                    {
                        "return_code": 0,
                        "token": "access-token",
                        "token_type": "bearer",
                        "expires_dt": "20991231235959",
                    }
                ),
                _FakeResponse(
                    {"return_code": 0, "list": [{"code": "005930"}]},
                    headers={"cont-yn": "Y", "next-key": "cursor-1"},
                ),
                _FakeResponse(
                    {"return_code": 0, "list": [{"code": "000660"}]},
                    headers={"cont-yn": "N"},
                ),
            ]
        )
        transport = KiwoomRestTransport(_config(), session=session, sleeper=lambda _: None)

        pages = list(
            transport.iter_pages(
                "ka10099",
                "/api/dostk/stkinfo",
                {"mrkt_tp": "0"},
                max_pages=3,
            )
        )

        self.assertEqual(len(pages), 2)
        self.assertEqual(session.calls[2]["headers"]["cont-yn"], "Y")
        self.assertEqual(session.calls[2]["headers"]["next-key"], "cursor-1")

    def test_rate_limit_response_retries_with_retry_after(self) -> None:
        sleeps: list[float] = []
        session = _FakeSession(
            [
                _FakeResponse(
                    {
                        "return_code": 0,
                        "token": "access-token",
                        "token_type": "bearer",
                        "expires_dt": "20991231235959",
                    }
                ),
                _FakeResponse({"return_code": 1700, "return_msg": "rate limited"}, status_code=429, headers={"Retry-After": "0.25"}),
                _FakeResponse({"return_code": 0, "list": []}),
            ]
        )
        transport = KiwoomRestTransport(_config(), session=session, sleeper=sleeps.append)

        response = transport.request("ka10099", "/api/dostk/stkinfo", {"mrkt_tp": "0"})

        self.assertEqual(response.body["return_code"], 0)
        self.assertIn(0.25, sleeps)
        self.assertEqual(transport.retry_metrics()["by_api"]["ka10099"], 1)

    def test_transient_network_errors_retry_for_oauth_and_data_requests(self) -> None:
        sleeps: list[float] = []
        session = _FakeSession(
            [
                KiwoomRestNetworkError("temporary oauth network failure"),
                _FakeResponse(
                    {
                        "return_code": 0,
                        "token": "access-token",
                        "token_type": "bearer",
                        "expires_dt": "20991231235959",
                    }
                ),
                KiwoomRestNetworkError("temporary data network failure"),
                _FakeResponse({"return_code": 0, "list": []}),
            ]
        )
        transport = KiwoomRestTransport(_config(), session=session, sleeper=sleeps.append)

        response = transport.request("ka10099", "/api/dostk/stkinfo", {"mrkt_tp": "0"})

        self.assertEqual(response.body["return_code"], 0)
        self.assertEqual(len(session.calls), 4)
        self.assertGreaterEqual(sleeps.count(0.5), 2)
        self.assertEqual(transport.retry_metrics()["total"], 2)
        self.assertEqual(transport.retry_metrics()["by_api"], {"ka10099": 1, "oauth2": 1})

    def test_oauth_retries_transient_non_json_success_response(self) -> None:
        sleeps: list[float] = []
        session = _FakeSession(
            [
                _FakeResponse(
                    {},
                    headers={"Content-Type": "text/html"},
                    json_error=ValueError("empty HTML"),
                ),
                _FakeResponse(
                    {
                        "return_code": 0,
                        "token": "access-token",
                        "token_type": "bearer",
                        "expires_dt": "20991231235959",
                    }
                ),
            ]
        )
        transport = KiwoomRestTransport(
            _config(),
            session=session,
            sleeper=sleeps.append,
        )

        self.assertEqual(transport.ensure_token(), "access-token")
        self.assertEqual(len(session.calls), 2)
        self.assertEqual(sleeps, [0.5])
        self.assertEqual(transport.retry_metrics()["by_api"], {"oauth2": 1})

    def test_oauth_non_json_response_fails_as_authentication_after_retry_limit(self) -> None:
        response = lambda: _FakeResponse(
            {},
            headers={"Content-Type": "text/html"},
            json_error=ValueError("empty HTML"),
            content=b"<html></html>",
        )
        session = _FakeSession([response(), response(), response()])
        transport = KiwoomRestTransport(
            _config(),
            session=session,
            sleeper=lambda _: None,
        )

        with self.assertRaisesRegex(
            KiwoomRestAuthenticationError,
            "not valid JSON",
        ) as raised:
            transport.ensure_token()

        self.assertEqual(len(session.calls), 3)
        self.assertEqual(transport.retry_metrics()["by_api"], {"oauth2": 2})
        self.assertIn("bytes=13", str(raised.exception))
        self.assertNotIn("test-app-secret-value", str(raised.exception))

    def test_base_url_rejects_non_official_hosts_before_credentials_can_be_sent(self) -> None:
        with self.assertRaisesRegex(ValueError, "official Kiwoom HTTPS origin"):
            KiwoomRestConfig(
                base_url="https://api.kiwoom.com.attacker.example",
                app_key="test-app-key-value",
                app_secret="test-app-secret-value",
            )

    def test_auth_refresh_is_one_shot_even_when_rate_limit_follows(self) -> None:
        session = _FakeSession(
            [
                _FakeResponse(
                    {
                        "return_code": 0,
                        "token": "first-token",
                        "token_type": "bearer",
                        "expires_dt": "20991231235959",
                    }
                ),
                _FakeResponse({"return_code": 8005, "return_msg": "expired"}),
                _FakeResponse(
                    {
                        "return_code": 0,
                        "token": "second-token",
                        "token_type": "bearer",
                        "expires_dt": "20991231235959",
                    }
                ),
                _FakeResponse({"return_code": 1700, "return_msg": "rate limited"}, status_code=429),
                _FakeResponse({"return_code": 0, "list": []}),
            ]
        )
        transport = KiwoomRestTransport(_config(), session=session, sleeper=lambda _: None)

        response = transport.request("ka10099", "/api/dostk/stkinfo", {"mrkt_tp": "0"})

        self.assertEqual(response.body["return_code"], 0)
        oauth_calls = [call for call in session.calls if call["url"].endswith("/oauth2/token")]
        self.assertEqual(len(oauth_calls), 2)
        self.assertEqual(session.calls[-1]["headers"]["authorization"], "Bearer second-token")

    def test_order_tr_is_rejected_before_network_access(self) -> None:
        session = _FakeSession([])
        transport = KiwoomRestTransport(_config(), session=session, sleeper=lambda _: None)

        with self.assertRaises(KiwoomRestReadOnlyViolation):
            transport.request("kt10000", "/api/dostk/ordr", {})

        self.assertEqual(session.calls, [])


class _FakeTransport:
    def __init__(self) -> None:
        self.fail = False
        self.calls: list[tuple[str, str, dict]] = []

    def ensure_token(self) -> str:
        return "token"

    def token_is_valid(self) -> bool:
        return True

    def collect_list(self, api_id: str, path: str, body: dict, list_key: str, **kwargs) -> list[dict]:
        self.calls.append((api_id, path, body))
        if self.fail:
            raise RuntimeError("provider failed")
        self.asserted_list_key = list_key
        return [
            {
                "dt": "20260714",
                "cur_prc": "-70000",
                "open_pric": "+69000",
                "high_pric": "71000",
                "low_pric": "68000",
                "trde_qty": "1,200",
                "trde_prica": "84000",
            },
            {
                "dt": "20260715",
                "cur_prc": "+72000",
                "open_pric": "70000",
                "high_pric": "+73000",
                "low_pric": "-69500",
                "trde_qty": "1,500",
                "trde_prica": "108000",
            },
        ]


class _FakeQuoteTransport:
    def __init__(self, prices: dict[str, Any]) -> None:
        self.prices = dict(prices)
        self.calls: list[tuple[str, str, dict]] = []

    def request(self, api_id: str, path: str, body: dict):
        self.calls.append((api_id, path, dict(body)))
        code = str(body.get("stk_cd") or "")
        return type("QuoteResponse", (), {"body": {"return_code": 0, "cur_prc": self.prices.get(code)}})()


class KiwoomRestMarketDataClientTest(unittest.TestCase):
    def test_foreign_buy_average_uses_ka10059_buy_amount_and_quantity(self) -> None:
        class _ForeignBuyTransport:
            def __init__(self) -> None:
                self.calls: list[tuple[str, str, dict, str]] = []

            def collect_list(self, api_id, path, body, list_key, **_kwargs):
                self.calls.append((api_id, path, dict(body), list_key))
                if body["amt_qty_tp"] == "1":
                    return [
                        {"dt": "20260714", "cur_prc": "10000", "frgnr_invsr": "2"},
                        {"dt": "20260715", "cur_prc": "11000", "frgnr_invsr": "3"},
                    ]
                return [
                    {"dt": "20260714", "cur_prc": "10000", "frgnr_invsr": "200"},
                    {"dt": "20260715", "cur_prc": "11000", "frgnr_invsr": "250"},
                ]

        transport = _ForeignBuyTransport()
        with tempfile.TemporaryDirectory() as tmp:
            client = KiwoomRestMarketDataClient(transport, cache_dir=Path(tmp))
            client.get_daily = Mock(
                return_value=pd.DataFrame(
                    {
                        "date": ["20260714", "20260715"],
                        "close": [10000.0, 11000.0],
                    }
                )
            )

            source = client.get_foreign_avg_price_source("005930", "20260715", count=40)
            prices = client.get_foreign_avg_prices("005930", "20260715", windows=(1, 2, 40))

        self.assertEqual(len(transport.calls), 2)
        self.assertTrue(all(call[0] == "ka10059" for call in transport.calls))
        self.assertTrue(all(call[1] == "/api/dostk/stkinfo" for call in transport.calls))
        self.assertTrue(all(call[2]["trde_tp"] == "1" for call in transport.calls))
        self.assertEqual(source[-1]["foreign_buy_qty"], 250.0)
        self.assertEqual(source[-1]["foreign_buy_amt"], 3_000_000.0)
        self.assertEqual(source[-1]["source_api_id"], "ka10059")
        self.assertEqual(prices["1"], 12000.0)
        self.assertAlmostEqual(prices["2"], 5_000_000.0 / 450.0)
        self.assertIsNone(prices["40"])

    def test_current_prices_use_ka10001_and_normalize_signed_values(self) -> None:
        transport = _FakeQuoteTransport({"005930": "-72,000", "000660": "+198500"})
        client = KiwoomRestMarketDataClient(transport)

        prices = client.get_current_prices(["A005930", "000660", "005930"])

        self.assertEqual(prices, {"005930": 72000.0, "000660": 198500.0})
        self.assertEqual(
            transport.calls,
            [
                ("ka10001", "/api/dostk/stkinfo", {"stk_cd": "005930"}),
                ("ka10001", "/api/dostk/stkinfo", {"stk_cd": "000660"}),
            ],
        )

    def test_current_price_returns_none_for_missing_or_zero_price(self) -> None:
        transport = _FakeQuoteTransport({"005930": "0", "000660": ""})
        client = KiwoomRestMarketDataClient(transport)

        self.assertIsNone(client.get_current_price("005930"))
        self.assertIsNone(client.get_current_price("000660"))

    def test_daily_rows_are_normalized_and_cached_atomically(self) -> None:
        transport = _FakeTransport()
        with tempfile.TemporaryDirectory() as tmp:
            client = KiwoomRestMarketDataClient(transport, cache_dir=Path(tmp))

            frame = client.get_daily("005930", "20260715", force_refresh=True)

            self.assertEqual(list(frame.columns[:6]), ["date", "open", "high", "low", "close", "volume"])
            self.assertEqual(frame.iloc[-1]["close"], 72000)
            self.assertEqual(frame.iloc[-1]["low"], 69500)

    def test_today_mtime_does_not_reuse_a_daily_cache_with_an_old_market_date(self) -> None:
        transport = _FakeTransport()
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "005930.pkl"
            pd.DataFrame(
                {
                    "date": ["20260101", "20260102"],
                    "open": [1, 1],
                    "high": [1, 1],
                    "low": [1, 1],
                    "close": [1, 1],
                    "volume": [1, 1],
                }
            ).to_pickle(cache_path)
            client = KiwoomRestMarketDataClient(transport, cache_dir=Path(tmp))

            frame = client.get_daily("005930", "20260715")

            self.assertEqual(len(transport.calls), 1)
            self.assertEqual(frame.iloc[-1]["date"], "20260715")
            self.assertTrue((Path(tmp) / "005930.pkl").is_file())
            self.assertEqual(transport.calls[0][0], "ka10081")

    def test_previous_day_mtime_reuses_cache_when_the_market_date_is_current(self) -> None:
        transport = _FakeTransport()
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            client = KiwoomRestMarketDataClient(transport, cache_dir=cache_dir)
            expected = client.get_daily("005930", "20260715", force_refresh=True)
            os.utime(cache_dir / "005930.pkl", (0, 0))

            actual = client.get_daily("005930", "20260715")

            self.assertEqual(len(transport.calls), 1)
            pd.testing.assert_frame_equal(actual, expected)

    def test_refresh_records_a_revised_stored_bar_without_blocking(self) -> None:
        transport = _FakeTransport()
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            client = KiwoomRestMarketDataClient(transport, cache_dir=cache_dir)
            client.get_daily("005930", "20260715", force_refresh=True)
            self.assertIsNone(client.last_daily_revisions)  # first fill has nothing to compare
            client.get_daily("005930", "20260715", force_refresh=True)
            self.assertIsNone(client.last_daily_revisions)  # identical refresh is not a revision
            stored = pd.read_pickle(cache_dir / "005930.pkl")
            stored.loc[stored["date"] == "20260714", ["close", "volume"]] = [70180.0, 1100.0]  # provisional capture
            stored.to_pickle(cache_dir / "005930.pkl")

            frame = client.get_daily("005930", "20260715", force_refresh=True)

            self.assertEqual(frame.loc[frame["date"] == "20260714", "close"].item(), 70000)
            revision = client.last_daily_revisions
            self.assertEqual((revision["code"], revision["count"]), ("005930", 1))
            self.assertEqual(revision["latest"][0], {"date": "20260714", "changes": {
                "close": [70180.0, 70000.0], "volume": [1100.0, 1200.0]}})
            lines = [json.loads(line) for path in (cache_dir / "revisions").glob("*.jsonl")
                     for line in path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([(line["code"], line["count"], line["basis"]) for line in lines], [("005930", 1, "KRX")])

    def test_failed_refresh_preserves_last_valid_cache(self) -> None:
        transport = _FakeTransport()
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            client = KiwoomRestMarketDataClient(transport, cache_dir=cache_dir)
            expected = client.get_daily("005930", "20260715", force_refresh=True)
            transport.fail = True

            with self.assertRaises(RuntimeError):
                client.get_daily("005930", "20260715", force_refresh=True)

            actual = pd.read_pickle(cache_dir / "005930.pkl")
            pd.testing.assert_frame_equal(actual, expected)

    def test_preopen_zero_volume_placeholder_is_not_stored_or_returned(self) -> None:
        # November2: ka10081 returned a pre-open row for the new session
        # (volume0, OHLC=prior close) for delisting symbols; it disabled the
        # chart lane and made the cache look current.
        from datetime import datetime as _dt
        from domains.market_data import kiwoom_rest_client as module

        class _PlaceholderTransport(_FakeTransport):
            volume = "0"

            def collect_list(self, *args, **kwargs):
                return [*super().collect_list(*args, **kwargs), {
                    "dt": "20260716", "cur_prc": "72000", "open_pric": "72000", "high_pric": "72000",
                    "low_pric": "72000", "trde_qty": self.volume, "trde_prica": "0"}]

        preopen = _dt(2026, 7, 16, 7, 0, tzinfo=module.KST)
        intraday = _dt(2026, 7, 16, 10, 0, tzinfo=module.KST)
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            transport = _PlaceholderTransport()
            client = KiwoomRestMarketDataClient(transport, cache_dir=cache_dir)
            with patch.object(module, "_daily_now", return_value=preopen):
                frame = client.get_daily("005930", "20260715", force_refresh=True)
            self.assertEqual(frame["date"].iloc[-1], "20260715")
            self.assertEqual(pd.read_pickle(cache_dir / "005930.pkl")["date"].iloc[-1], "20260715")
            self.assertEqual(frame.attrs["basis_verified_through"], "20260715")
            self.assertEqual(frame.attrs["basis_fetched_at"], preopen.isoformat(timespec="seconds"))

            # A placeholder already stored by an older version is ignored on read.
            stored = pd.read_pickle(cache_dir / "005930.pkl")
            placeholder = {"date": "20260716", "open": 72000.0, "high": 72000.0, "low": 72000.0,
                           "close": 72000.0, "volume": 0.0, "trade_value": 0.0}
            pd.concat([stored, pd.DataFrame([placeholder])], ignore_index=True).to_pickle(cache_dir / "005930.pkl")
            calls = len(transport.calls)
            with patch.object(module, "_daily_now", return_value=preopen):
                cached = client.get_daily("005930", "20260716")
            self.assertEqual(cached["date"].iloc[-1], "20260715")
            self.assertEqual(len(transport.calls), calls)

            # An intraday row with actual volume keeps the existing behavior.
            transport.volume = "500"
            with patch.object(module, "_daily_now", return_value=intraday):
                live = client.get_daily("005930", "20260716", force_refresh=True)
            self.assertEqual((live["date"].iloc[-1], live["volume"].iloc[-1]), ("20260716", 500.0))

    def test_from_env_requires_explicit_read_only_configuration(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "KIWOOM_REST_BASE_URL": "https://mockapi.kiwoom.com",
                "KIWOOM_REST_APP_KEY": "env-app-key",
                "KIWOOM_REST_APP_SECRET": "env-app-secret",
                "KIWOOM_REST_REQUESTS_PER_SECOND": "4",
                "KIWOOM_REST_LIVE_ORDERS": "0",
            },
            clear=False,
        ):
            config = KiwoomRestConfig.from_env()

        self.assertEqual(config.base_url, "https://mockapi.kiwoom.com")
        self.assertFalse(config.live_orders_enabled)

    def test_env_loader_reports_names_without_exposing_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "kiwoom.rest.env"
            env_path.write_text(
                "KIWOOM_REST_APP_KEY=private-key-value\nKIWOOM_REST_APP_SECRET=private-secret-value\n",
                encoding="utf-8",
            )
            target: dict[str, str] = {}

            loaded = load_key_value_env(env_path, required=True, environ=target)

        self.assertEqual(loaded, ("KIWOOM_REST_APP_KEY", "KIWOOM_REST_APP_SECRET"))
        self.assertEqual(target["KIWOOM_REST_APP_KEY"], "private-key-value")
        self.assertNotIn("private-key-value", repr(loaded))

    def test_factory_uses_supplied_environment_without_mutating_process_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "kiwoom.rest.env"
            env_path.write_text(
                "KIWOOM_REST_APP_KEY=file-key\nKIWOOM_REST_APP_SECRET=file-secret\n",
                encoding="utf-8",
            )
            supplied = {
                "KIWOOM_MARKET_DATA_PROVIDER": "rest",
                "KIWOOM_REST_BASE_URL": "https://mockapi.kiwoom.com",
                "KIWOOM_REST_REQUESTS_PER_SECOND": "3",
                "KIWOOM_REST_LIVE_ORDERS": "0",
            }

            client = create_market_data_client(environ=supplied, env_file=env_path, cache_dir=Path(tmp) / "cache")

        self.assertEqual(client.transport.config.app_key, "file-key")
        self.assertEqual(client.transport.config.requests_per_second, 3.0)
        self.assertNotIn("KIWOOM_REST_APP_KEY", supplied)


if __name__ == "__main__":
    unittest.main()
