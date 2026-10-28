from __future__ import annotations

import unittest
from datetime import datetime
from typing import Any

from domains.execution.kiwoom_rest_execution_adapter import (
    KST,
    KiwoomRestAuthorizedOrderIntent,
    KiwoomRestExecutionAdapter,
    KiwoomRestExecutionAuthenticationError,
    KiwoomRestExecutionConfig,
    KiwoomRestExecutionError,
    KiwoomRestOrderIntent,
    KiwoomRestPilotOrderContext,
)
from domains.execution.kiwoom_session_port import KiwoomSessionPort


class _FakeResponse:
    def __init__(
        self,
        payload: dict[str, Any],
        *,
        status_code: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        self._payload = payload
        self.status_code = status_code
        self.headers = headers or {}

    def json(self) -> dict[str, Any]:
        return self._payload


class _FakeSession:
    def __init__(self, responses: list[Any], *, timeline: list[str] | None = None) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []
        self.timeline = timeline

    def post(self, url: str, **kwargs: Any) -> _FakeResponse:
        call = {"url": url, **kwargs}
        self.calls.append(call)
        if self.timeline is not None:
            api_id = str(kwargs.get("headers", {}).get("api-id") or "oauth")
            self.timeline.append(f"post:{api_id}")
        if not self.responses:
            raise AssertionError("unexpected HTTP POST")
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


def _token_response(token: str = "execution-token") -> _FakeResponse:
    return _FakeResponse(
        {
            "return_code": 0,
            "token": token,
            "token_type": "bearer",
            "expires_dt": "20991231235959",
        }
    )


def _account_response(account_no: str = "1234567890") -> _FakeResponse:
    return _FakeResponse({"return_code": 0, "acctNo": account_no})


def _authorize(intent: KiwoomRestOrderIntent) -> KiwoomRestAuthorizedOrderIntent:
    return KiwoomRestAuthorizedOrderIntent(intent=intent, authorization_id="policy-decision-1")


_DEFAULT_AUTHORIZER = object()


def _config(*, live_orders_enabled: bool = False) -> KiwoomRestExecutionConfig:
    return KiwoomRestExecutionConfig(
        app_key="trading-app-key",
        app_secret="trading-app-secret",
        live_orders_enabled=live_orders_enabled,
    )


def _adapter(
    responses: list[Any],
    *,
    live_orders_enabled: bool = False,
    idempotency_guard=None,
    order_authorizer: Any = _DEFAULT_AUTHORIZER,
    order_result_recorder: Any = _DEFAULT_AUTHORIZER,
    pre_submit_guard: Any = _DEFAULT_AUTHORIZER,
    timeline: list[str] | None = None,
    market_data_client: Any | None = None,
) -> tuple[KiwoomRestExecutionAdapter, _FakeSession]:
    session = _FakeSession(responses, timeline=timeline)
    if order_authorizer is _DEFAULT_AUTHORIZER:
        order_authorizer = _authorize if live_orders_enabled else None
    if order_result_recorder is _DEFAULT_AUTHORIZER:
        order_result_recorder = (lambda _intent, _result: None) if live_orders_enabled else None
    if pre_submit_guard is _DEFAULT_AUTHORIZER:
        pre_submit_guard = (lambda _intent: True) if live_orders_enabled else None
    adapter = KiwoomRestExecutionAdapter(
        _config(live_orders_enabled=live_orders_enabled),
        session=session,
        idempotency_guard=idempotency_guard,
        order_authorizer=order_authorizer,
        order_result_recorder=order_result_recorder,
        pre_submit_guard=pre_submit_guard,
        market_data_client=market_data_client,
        now=lambda: datetime(2026, 7, 16, 9, 0, tzinfo=KST),
    )
    return adapter, session


class KiwoomRestExecutionConfigTest(unittest.TestCase):
    def test_config_is_live_origin_only_and_secrets_are_not_in_repr(self) -> None:
        config = _config()

        self.assertEqual(config.base_url, "https://api.kiwoom.com")
        self.assertFalse(config.live_orders_enabled)
        self.assertNotIn("trading-app-key", repr(config))
        self.assertNotIn("trading-app-secret", repr(config))
        with self.assertRaisesRegex(ValueError, "live Kiwoom HTTPS origin"):
            KiwoomRestExecutionConfig(
                base_url="https://mockapi.kiwoom.com",
                app_key="key",
                app_secret="secret",
            )

    def test_from_env_uses_only_trading_specific_credentials(self) -> None:
        config = KiwoomRestExecutionConfig.from_env(
            {
                "KIWOOM_REST_TRADING_APP_KEY": "dedicated-key",
                "KIWOOM_REST_TRADING_APP_SECRET": "dedicated-secret",
                "KIWOOM_REST_TRADING_LIVE_ORDERS": "1",
                "KIWOOM_REST_APP_KEY": "market-data-key",
                "KIWOOM_REST_APP_SECRET": "market-data-secret",
            }
        )

        self.assertTrue(config.live_orders_enabled)
        self.assertEqual(config.app_key, "dedicated-key")
        with self.assertRaisesRegex(ValueError, "trading App Key"):
            KiwoomRestExecutionConfig.from_env(
                {
                    "KIWOOM_REST_APP_KEY": "market-data-key",
                    "KIWOOM_REST_APP_SECRET": "market-data-secret",
                }
            )


class KiwoomRestExecutionReadTest(unittest.TestCase):
    def test_adapter_satisfies_session_port_and_caches_oauth_token(self) -> None:
        adapter, session = _adapter(
            [
                _token_response(),
                _FakeResponse({"return_code": 0, "acctNo": "1234567890; 2222333344;"}),
                _FakeResponse({"return_code": 0, "acctno": ["1234567890", "2222333344"]}),
            ]
        )

        self.assertIsInstance(adapter, KiwoomSessionPort)
        self.assertIsNone(adapter.raw_client)
        self.assertEqual(adapter.get_account_numbers(), ["1234567890", "2222333344"])
        self.assertEqual(adapter.get_account_numbers(), ["1234567890", "2222333344"])
        self.assertTrue(adapter.is_connected())
        self.assertEqual(adapter.get_server_gubun(), "0")
        status = adapter.backend_status()
        self.assertFalse(status["capabilities"]["interactive_login"])
        self.assertFalse(status["capabilities"]["account_password_required"])
        self.assertTrue(status["capabilities"]["strict_account_query_errors"])
        self.assertEqual(sum(call["url"].endswith("/oauth2/token") for call in session.calls), 1)
        self.assertEqual(session.calls[1]["headers"]["api-id"], "ka00001")
        self.assertEqual(session.calls[1]["json"], {})

    def test_account_scope_fails_closed_on_any_malformed_entry(self) -> None:
        adapter, _ = _adapter(
            [
                _token_response(),
                _FakeResponse(
                    {"return_code": 0, "acctNo": ["1234567890", "malformed"]}
                ),
            ]
        )

        with self.assertRaisesRegex(Exception, "invalid account entry"):
            adapter.get_account_numbers()

    def test_oauth_transport_error_redacts_dedicated_credentials(self) -> None:
        adapter, _ = _adapter([OSError("trading-app-key trading-app-secret")])

        with self.assertRaises(KiwoomRestExecutionAuthenticationError) as raised:
            adapter.ensure_login()

        self.assertNotIn("trading-app-key", str(raised.exception))
        self.assertNotIn("trading-app-secret", str(raised.exception))
        self.assertIsNone(raised.exception.__cause__)

    def test_expired_token_read_invalidates_reauthenticates_and_retries_once(self) -> None:
        adapter, session = _adapter(
            [
                _token_response("expired-token"),
                _FakeResponse({"return_code": 8005, "return_msg": "Token is invalid"}),
                _token_response("replacement-token"),
                _account_response(),
            ]
        )

        self.assertEqual(adapter.get_account_numbers(), ["1234567890"])
        self.assertTrue(adapter.is_connected())
        self.assertEqual(
            [call["url"].endswith("/oauth2/token") for call in session.calls],
            [True, False, True, False],
        )
        self.assertEqual(session.calls[1]["headers"]["authorization"], "Bearer expired-token")
        self.assertEqual(session.calls[3]["headers"]["authorization"], "Bearer replacement-token")

    def test_expired_token_read_retries_at_most_once_and_leaves_token_invalid(self) -> None:
        adapter, session = _adapter(
            [
                _token_response("expired-token"),
                _FakeResponse({"return_code": 8005, "return_msg": "Token is invalid"}),
                _token_response("still-invalid-token"),
                _FakeResponse({"return_code": 8005, "return_msg": "Token is invalid again"}),
            ]
        )

        with self.assertRaisesRegex(Exception, "8005|invalid again"):
            adapter.get_account_numbers()

        self.assertFalse(adapter.is_connected())
        self.assertEqual(len(session.calls), 4)
        self.assertEqual(sum(call["url"].endswith("/oauth2/token") for call in session.calls), 2)

    def test_wrapped_8005_read_invalidates_reauthenticates_and_retries_once(self) -> None:
        adapter, session = _adapter(
            [
                _token_response("expired-token"),
                _FakeResponse(
                    {
                        "return_code": 3,
                        "return_msg": "인증에 실패했습니다 [8005:Token이 유효하지 않습니다]",
                    }
                ),
                _token_response("replacement-token"),
                _account_response(),
            ]
        )

        self.assertEqual(adapter.get_account_numbers(), ["1234567890"])
        self.assertTrue(adapter.is_connected())
        self.assertEqual(
            [call["url"].endswith("/oauth2/token") for call in session.calls],
            [True, False, True, False],
        )
        self.assertEqual(
            session.calls[3]["headers"]["authorization"],
            "Bearer replacement-token",
        )

    def test_wrapped_8005_read_retries_at_most_once_and_leaves_token_invalid(self) -> None:
        adapter, session = _adapter(
            [
                _token_response("expired-token"),
                _FakeResponse(
                    {
                        "return_code": 3,
                        "return_msg": "인증에 실패했습니다 [8005:Token이 유효하지 않습니다]",
                    }
                ),
                _token_response("still-invalid-token"),
                _FakeResponse(
                    {
                        "return_code": 3,
                        "return_msg": "인증에 실패했습니다 [8005:Token이 유효하지 않습니다]",
                    }
                ),
            ]
        )

        with self.assertRaisesRegex(Exception, "8005|유효하지"):
            adapter.get_account_numbers()

        self.assertFalse(adapter.is_connected())
        self.assertEqual(len(session.calls), 4)
        self.assertEqual(
            sum(call["url"].endswith("/oauth2/token") for call in session.calls),
            2,
        )

    def test_private_read_transport_rejects_order_targets_before_network(self) -> None:
        adapter, session = _adapter([])

        with self.assertRaises(KiwoomRestExecutionError):
            adapter._post_api("kt10000", "/api/dostk/ordr", {})

        self.assertEqual(session.calls, [])

    def test_account_overview_normalizes_cash_and_evaluation_fields(self) -> None:
        adapter, session = _adapter(
            [
                _token_response(),
                _FakeResponse(
                    {
                        "return_code": "0",
                        "entr": "+1,234,000",
                        "ord_alow_amt": "1,000,000",
                        "wthd_alowa": "+900,000",
                        "d2_entra": "-800,000",
                    }
                ),
                _FakeResponse(
                    {
                        "return_code": 0,
                        "tot_evlt_amt": "+2,500,000",
                        "tot_pur_amt": "2,000,000",
                        "tot_evlt_pl": "+500,000",
                        "tot_prft_rt": "+25.00",
                    }
                ),
            ]
        )

        result = adapter.get_account_overview(account_no="1234567890", password="ignored")

        self.assertEqual(
            result,
            {
                "deposit": 1_234_000.0,
                "orderable_cash": 1_000_000.0,
                "withdrawable_cash": 900_000.0,
                "d2_estimated_cash": -800_000.0,
                "total_eval_amount": 2_500_000.0,
                "total_buy_amount": 2_000_000.0,
                "total_pnl_amount": 500_000.0,
                "total_return_pct": 25.0,
            },
        )
        self.assertEqual(session.calls[1]["headers"]["api-id"], "kt00001")
        self.assertEqual(session.calls[1]["json"], {"qry_tp": "3"})
        self.assertEqual(session.calls[2]["headers"]["api-id"], "kt00018")
        self.assertEqual(session.calls[2]["json"], {"qry_tp": "1", "dmst_stex_tp": "KRX"})

    def test_holdings_normalize_signed_and_comma_values(self) -> None:
        adapter, _ = _adapter(
            [
                _token_response(),
                _FakeResponse(
                    {
                        "return_code": 0,
                        "acnt_evlt_remn_indv_tot": [
                            {
                                "stk_cd": "A005930",
                                "stk_nm": "Samsung",
                                "rmnd_qty": "+2",
                                "trde_able_qty": "1",
                                "pur_pric": "+70,000",
                                "cur_prc": "-72,000",
                                "prft_rt": "+2.85",
                                "evltv_prft": "+4,000",
                            },
                            {"stk_cd": "000660", "rmnd_qty": "0"},
                        ],
                    }
                ),
            ]
        )

        rows = adapter.get_account_holdings(account_no="1234567890")

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["code"], "005930")
        self.assertEqual(rows[0]["qty"], 2)
        self.assertEqual(rows[0]["sellable_qty"], 1)
        self.assertEqual(rows[0]["avg_price"], 70_000.0)
        self.assertEqual(rows[0]["current_price"], 72_000.0)
        self.assertEqual(rows[0]["unrealized_pct"], 2.85)

    def test_open_orders_follow_continuation_and_normalize_rows(self) -> None:
        adapter, session = _adapter(
            [
                _token_response(),
                _FakeResponse(
                    {
                        "return_code": 0,
                        "oso": [
                            {
                                "acnt_no": "1234567890",
                                "ord_no": "0000011",
                                "stk_cd": "005930",
                                "stk_nm": "Samsung",
                                "io_tp_nm": "+매수",
                                "ord_qty": "2",
                                "oso_qty": "1",
                                "ord_pric": "+70,000",
                                "ord_stt": "접수",
                                "tm": "090001",
                            }
                        ],
                    },
                    headers={"cont-yn": "Y", "next-key": "next-1"},
                ),
                _FakeResponse({"return_code": 0, "oso": []}, headers={"cont-yn": "N"}),
            ]
        )

        rows = adapter.get_open_orders(account_no="1234567890")

        self.assertEqual(rows[0]["source"], "ka10075")
        self.assertEqual(rows[0]["action"], "buy")
        self.assertEqual(rows[0]["remaining_qty"], 1)
        self.assertEqual(rows[0]["filled_qty_total"], 1)
        self.assertEqual(
            session.calls[1]["json"],
            {"all_stk_tp": "0", "trde_tp": "0", "stk_cd": "", "stex_tp": "1"},
        )
        self.assertEqual(session.calls[2]["headers"]["cont-yn"], "Y")
        self.assertEqual(session.calls[2]["headers"]["next-key"], "next-1")

    def test_recent_fills_use_ka10076_and_normalize_rows(self) -> None:
        adapter, session = _adapter(
            [
                _token_response(),
                _FakeResponse(
                    {
                        "return_code": 0,
                        "cntr": [
                            {
                                "ord_no": "0000037",
                                "stk_cd": "005930",
                                "stk_nm": "Samsung",
                                "io_tp_nm": "-매도",
                                "ord_qty": "1",
                                "cntr_qty": "+1",
                                "oso_qty": "0",
                                "ord_pric": "158,200",
                                "cntr_pric": "+158,200",
                                "ord_stt": "체결",
                                "ord_tm": "153815",
                            }
                        ],
                    }
                ),
            ]
        )

        rows = adapter.get_recent_order_history(
            account_no="1234567890",
            order_date="20260716",
        )

        self.assertEqual(rows[0]["source"], "ka10076")
        self.assertEqual(rows[0]["action"], "sell")
        self.assertEqual(rows[0]["fill_price"], 158_200.0)
        self.assertEqual(rows[0]["filled_qty_total"], 1)
        self.assertEqual(rows[0]["order_date"], "20260716")
        self.assertEqual(session.calls[1]["headers"]["api-id"], "ka10076")
        self.assertEqual(
            session.calls[1]["json"],
            {"stk_cd": "", "qry_tp": "0", "sell_tp": "0", "ord_no": "", "stex_tp": "1"},
        )

    def test_cancelled_partial_fill_uses_broker_fill_quantity_not_zero_remaining(self) -> None:
        adapter, _ = _adapter(
            [
                _token_response(),
                _FakeResponse(
                    {
                        "return_code": 0,
                        "cntr": [
                            {
                                "ord_no": "0000037",
                                "stk_cd": "005930",
                                "sell_tp": "2",
                                "ord_qty": "10",
                                "cntr_qty": "3",
                                "oso_qty": "0",
                                "ord_stt": "CANCELLED",
                            }
                        ],
                    }
                ),
            ]
        )

        rows = adapter.get_recent_order_history(
            account_no="1234567890",
            order_date="20260716",
        )

        self.assertEqual(rows[0]["remaining_qty"], 0)
        self.assertEqual(rows[0]["filled_qty_total"], 3)

    def test_historical_query_uses_date_bound_evidence_without_relabeling_current_fills(self) -> None:
        adapter, session = _adapter([_token_response(), _FakeResponse({"return_code": 0,
            "acnt_ord_cntr_prps_dtl": [{"ord_no": "0000037", "stk_cd": "005930",
                "io_tp_nm": "현금매수", "ord_qty": "2", "cntr_qty": "2",
                "ord_remnq": "0", "cntr_uv": "70000"}]})])
        rows = adapter.get_recent_order_history(account_no="1234567890", order_date="20260715")
        self.assertEqual(session.calls[1]["headers"]["api-id"], "kt00007")
        self.assertEqual(session.calls[1]["json"]["ord_dt"], "20260715")
        self.assertEqual(len(session.calls), 2)
        self.assertEqual(rows[0]["source"], "kt00007")
        self.assertEqual(rows[0]["order_date"], "20260715")
        self.assertEqual(rows[0]["filled_qty_total"], 2)

    def test_current_history_cannot_relabel_rows_across_midnight(self) -> None:
        adapter, session = _adapter([_token_response(), _FakeResponse({"return_code": 0, "cntr": []})])
        original_post = session.post
        def cross_midnight(url, **kwargs):
            response = original_post(url, **kwargs)
            if kwargs.get("headers", {}).get("api-id") == "ka10076":
                adapter._now = lambda: datetime(2026, 7, 17, 0, 0, tzinfo=KST)
            return response
        session.post = cross_midnight
        with self.assertRaisesRegex(KiwoomRestExecutionError, "session boundary"):
            adapter.get_recent_order_history(account_no="1234567890", order_date="20260716")

    def test_dated_history_requires_explicit_full_cancel_confirmation(self) -> None:
        from domains.execution.order_store_infra import OrderStore
        from pathlib import Path
        from tempfile import TemporaryDirectory

        base = {"ord_no": "0000037", "stk_cd": "A012790", "io_tp_nm": "\ud604\uae08\ub9e4\ub3c4 K",
                "ord_qty": "38", "cntr_qty": "0", "ord_remnq": "0", "acpt_tp": "\uc811\uc218"}
        cancel = dict(base, ord_no="0000042", ori_ord="0000037", mdfy_cncl="\ucde8\uc18c\ud655\uc778", cnfm_qty="38")
        adapter, session = _adapter([_token_response(), _FakeResponse({"return_code": 0,
            "acnt_ord_cntr_prps_dtl": [base, dict(cancel, cnfm_qty="37"), cancel]})])
        rows = adapter.get_order_history_details(account_no="1234567890", order_date="20261001")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "CANCEL_CONFIRMED")
        self.assertEqual(rows[0]["filled_qty_total"], 0)
        self.assertEqual(session.calls[1]["headers"]["api-id"], "kt00007")
        self.assertEqual(session.calls[1]["json"]["ord_dt"], "20261001")
        with TemporaryDirectory() as temp_dir:
            store = OrderStore(Path(temp_dir) / "orders.json")
            store.add({"ts": "2026-10-01T14:34:36+09:00", "broker_mode": "real",
                       "account_no": "1234567890", "order_no": "0000037", "code": "012790",
                       "action": "SELL", "qty": 38, "order_qty": 38, "status": "SUBMITTED",
                       "filled_qty": 0, "remaining_qty": 38, "fill_pending": True})
            store.apply_order_history(rows)
            self.assertEqual(store.list_pending(), [])
            terminal = store.list_all()[0]
            self.assertEqual(terminal["order_no"], "0000037")
            self.assertEqual(terminal["status"], "CANCELLED")
            self.assertEqual(terminal["filled_qty"], 0)
            self.assertEqual(terminal["sync_source"], "kt00007")
            self.assertEqual(terminal["order_date"], "20261001")

    def test_dated_history_rejects_contradictory_quantities(self) -> None:
        adapter, _ = _adapter([_token_response(), _FakeResponse({"return_code": 0,
            "acnt_ord_cntr_prps_dtl": [{"ord_qty": "38", "cntr_qty": "39", "ord_remnq": "0"}]})])
        with self.assertRaisesRegex(KiwoomRestExecutionError, "contradictory"):
            adapter.get_order_history_details(account_no="1234567890", order_date="20261001")

    def test_recent_history_rejects_impossible_fill_quantities(self) -> None:
        for fill_qty in ("11", "-1"):
            with self.subTest(fill_qty=fill_qty):
                adapter, _ = _adapter(
                    [
                        _token_response(),
                        _FakeResponse(
                            {
                                "return_code": 0,
                                "cntr": [
                                    {
                                        "ord_no": "0000037",
                                        "stk_cd": "005930",
                                        "sell_tp": "2",
                                        "ord_qty": "10",
                                        "cntr_qty": fill_qty,
                                        "oso_qty": "0",
                                        "ord_stt": "CANCELLED",
                                    }
                                ],
                            }
                        ),
                    ]
                )

                with self.assertRaisesRegex(Exception, "fill quantity"):
                    adapter.get_recent_order_history(
                        account_no="1234567890",
                        order_date="20260716",
                    )

    def test_execution_lists_fail_closed_when_required_list_field_is_missing(self) -> None:
        adapter, _ = _adapter([_token_response(), _FakeResponse({"return_code": 0})])

        with self.assertRaisesRegex(Exception, "missing required field oso"):
            adapter.get_open_orders(account_no="1234567890")

    def test_execution_reads_fail_closed_when_return_code_is_missing(self) -> None:
        adapter, _ = _adapter([_token_response(), _FakeResponse({"oso": []})])

        with self.assertRaisesRegex(Exception, "missing return_code"):
            adapter.get_open_orders(account_no="1234567890")

    def test_execution_lists_fail_closed_when_a_row_is_malformed(self) -> None:
        adapter, _ = _adapter(
            [
                _token_response(),
                _FakeResponse(
                    {
                        "return_code": 0,
                        "oso": [
                            {
                                "ord_no": "0000011",
                                "stk_cd": "005930",
                                "io_tp_nm": "+매수",
                                "ord_qty": "1",
                                "oso_qty": "not-a-number",
                            }
                        ],
                    }
                ),
            ]
        )

        with self.assertRaisesRegex(Exception, "invalid remaining quantity"):
            adapter.get_open_orders(account_no="1234567890")

    def test_current_price_uses_safe_basic_info_read_and_abs_value(self) -> None:
        adapter, session = _adapter(
            [_token_response(), _FakeResponse({"return_code": 0, "cur_prc": "-72,100"})]
        )

        price = adapter.get_current_price("A005930")

        self.assertEqual(price, 72_100.0)
        self.assertEqual(session.calls[1]["headers"]["api-id"], "ka10001")
        self.assertEqual(session.calls[1]["url"], "https://api.kiwoom.com/api/dostk/stkinfo")
        self.assertEqual(session.calls[1]["json"], {"stk_cd": "005930"})

    def test_current_price_rejects_a_quote_that_has_not_traded_today(self) -> None:
        import json as _json
        import os as _os
        import tempfile as _tempfile
        from pathlib import Path as _Path
        from unittest.mock import patch as _patch

        before_open = {"return_code": 0, "cur_prc": "15,200", "trde_qty": "0", "open_pric": "0",
                       "high_pric": "0", "low_pric": "0", "base_pric": "16,190"}
        traded = {"return_code": 0, "cur_prc": "+15,700", "trde_qty": "1,250", "open_pric": "+15,700",
                  "high_pric": "+15,700", "low_pric": "+15,700", "base_pric": "16,190"}
        with _tempfile.TemporaryDirectory() as events, _patch.dict(_os.environ, {"KSTOCK_RUNTIME_EVENT_DIR": events}):
            adapter, _ = _adapter([_token_response(), _FakeResponse(before_open), _FakeResponse(before_open),
                                   _FakeResponse(traded)])
            self.assertIsNone(adapter.get_current_price("143240"))
            self.assertEqual(adapter.get_quote_evidence("143240")["status"], "not_traded_today")
            self.assertEqual(adapter.get_current_prices(["143240"]), {"143240": None})
            self.assertEqual(adapter.get_current_price("143240"), 15_700.0)  # next cycle recovers
            self.assertEqual(adapter.get_quote_evidence("143240")["status"], "today_traded")
            records = [_json.loads(line) for path in _Path(events).glob("*.jsonl")
                       for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["event"] for r in records], ["stale_quote_rejected", "quote_recovered_after_stale"])
        self.assertEqual(records[0]["payload"]["code"], "143240")
        self.assertEqual(records[0]["severity"], "WARN")

    def test_current_price_rejects_a_price_outside_todays_range_and_keeps_unknown_schema(self) -> None:
        outside = {"return_code": 0, "cur_prc": "15,200", "trde_qty": "3,000", "open_pric": "15,700",
                   "high_pric": "15,900", "low_pric": "15,370"}
        unknown = {"return_code": 0, "cur_prc": "15,200"}
        malformed = {"return_code": 0, "cur_prc": "15,200", "trde_qty": "", "open_pric": "n/a"}
        adapter, _ = _adapter([_token_response(), _FakeResponse(outside), _FakeResponse(unknown), _FakeResponse(malformed)])
        self.assertIsNone(adapter.get_current_price("143240"))
        self.assertEqual(adapter.get_quote_evidence("143240")["status"], "outside_today_range")
        self.assertEqual(adapter.get_current_price("143240"), 15_200.0)
        self.assertEqual(adapter.get_quote_evidence("143240")["status"], "unverified")
        self.assertEqual(adapter.get_current_price("143240"), 15_200.0)

    def test_current_price_reuses_execution_token_when_daily_delegate_is_present(self) -> None:
        class _DailyClient:
            def get_current_price(self, _code: str) -> float:
                raise AssertionError("live quotes must not issue a second market-data token")

        adapter, session = _adapter(
            [_token_response(), _FakeResponse({"return_code": 0, "cur_prc": "72,100"})],
            live_orders_enabled=True,
            market_data_client=_DailyClient(),
        )

        self.assertEqual(adapter.get_current_price("005930"), 72_100.0)
        self.assertEqual(sum(call["url"].endswith("/oauth2/token") for call in session.calls), 1)
        self.assertEqual(session.calls[1]["headers"]["api-id"], "ka10001")

    def test_daily_read_is_explicitly_delegated(self) -> None:
        class _DailyClient:
            def __init__(self) -> None:
                self.calls: list[tuple[str, str | None]] = []

            def get_daily(self, code: str, end_yyyymmdd: str | None = None) -> list[str]:
                self.calls.append((code, end_yyyymmdd))
                return ["delegated"]

        daily = _DailyClient()
        adapter, session = _adapter([], market_data_client=daily)

        self.assertEqual(adapter.get_daily("005930", "20260716"), ["delegated"])
        self.assertEqual(daily.calls, [("005930", "20260716")])
        self.assertEqual(session.calls, [])


class KiwoomRestExecutionOrderTest(unittest.TestCase):
    def test_general_market_buy_cannot_bypass_notional_cap(self) -> None:
        session = _FakeSession([])
        adapter = KiwoomRestExecutionAdapter(
            KiwoomRestExecutionConfig(
                app_key="trading-app-key",
                app_secret="trading-app-secret",
                live_orders_enabled=True,
                execution_mode="general",
                max_order_qty=10_000,
                max_buy_notional=1_000_000,
            ),
            session=session,
            idempotency_guard=lambda _key, _record: True,
            order_authorizer=_authorize,
            order_result_recorder=lambda _intent, _result: None,
            pre_submit_guard=lambda _intent: True,
            now=lambda: datetime(2026, 7, 16, 9, 0, tzinfo=KST),
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=10_000,
            price=0,
            hoga="03",
            rqname="general-market-buy",
        )

        self.assertEqual(result["status"], "REJECTED")
        self.assertIn("limit orders", result["reason"])
        self.assertEqual(session.calls, [])

    def test_general_quantity_headroom_does_not_bypass_buy_notional_cap(self) -> None:
        session = _FakeSession(
            [
                _token_response(),
                _account_response(),
                _FakeResponse({"return_code": 0, "ord_no": "0001000"}),
            ]
        )
        adapter = KiwoomRestExecutionAdapter(
            KiwoomRestExecutionConfig(
                app_key="trading-app-key",
                app_secret="trading-app-secret",
                live_orders_enabled=True,
                execution_mode="general",
                max_order_qty=10_000,
                max_buy_notional=1_000_000,
            ),
            session=session,
            idempotency_guard=lambda _key, _record: True,
            order_authorizer=_authorize,
            order_result_recorder=lambda _intent, _result: None,
            pre_submit_guard=lambda _intent: True,
            now=lambda: datetime(2026, 7, 16, 9, 0, tzinfo=KST),
        )

        over_cap = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=501,
            price=2_000,
            rqname="buy-over-notional-cap",
        )
        at_cap = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=500,
            price=2_000,
            rqname="buy-at-notional-cap",
        )

        self.assertEqual(over_cap["status"], "REJECTED")
        self.assertIn("1000000 KRW cap", over_cap["reason"])
        self.assertTrue(at_cap["accepted"])
        self.assertEqual(at_cap["status"], "SUBMITTED")
        order_calls = [
            call
            for call in session.calls
            if call.get("headers", {}).get("api-id") == "kt10000"
        ]
        self.assertEqual(len(order_calls), 1)
        self.assertEqual(order_calls[0]["json"]["ord_qty"], "500")

    def test_live_order_requires_final_pre_submit_guard(self) -> None:
        adapter, session = _adapter(
            [],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
            pre_submit_guard=None,
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            rqname="buy-no-final-guard",
        )

        self.assertEqual(result["status"], "PRE_SUBMIT_GUARD_REQUIRED")
        self.assertFalse(adapter.backend_status()["capabilities"]["buy_submit"])
        self.assertEqual(session.calls, [])

    def test_live_order_requires_persistent_result_recorder(self) -> None:
        adapter, session = _adapter(
            [],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
            order_result_recorder=None,
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            rqname="buy-no-recorder",
        )

        self.assertEqual(result["status"], "ORDER_RESULT_RECORDER_REQUIRED")
        self.assertFalse(adapter.backend_status()["capabilities"]["buy_submit"])
        self.assertEqual(session.calls, [])

    def test_pilot_context_is_part_of_the_exact_authorized_intent(self) -> None:
        seen: list[KiwoomRestOrderIntent] = []

        def authorize(intent: KiwoomRestOrderIntent) -> KiwoomRestAuthorizedOrderIntent:
            seen.append(intent)
            return KiwoomRestAuthorizedOrderIntent(intent=intent, authorization_id="sealed-pilot")

        context = KiwoomRestPilotOrderContext(
            arm_nonce="nonce-1",
            strategy="pullback",
            stop_loss=67_000,
            planned_loss=3_000,
            is_preclose=False,
            is_topup=False,
            is_reentry=False,
            ctx_enabled=True,
            ctx_entry_allowed=True,
        )
        adapter, _ = _adapter(
            [_token_response(), _account_response(), _FakeResponse({"return_code": 0, "ord_no": "0000999"})],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
            order_authorizer=authorize,
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            rqname="buy-context",
            pilot_context=context,
        )

        self.assertTrue(result["accepted"])
        self.assertEqual(seen[0].pilot_context, context)

    def test_result_persistence_failure_for_accepted_order_requires_reconciliation(self) -> None:
        adapter, _ = _adapter(
            [_token_response(), _account_response(), _FakeResponse({"return_code": 0, "ord_no": "0000888"})],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
            order_result_recorder=lambda _intent, _result: (_ for _ in ()).throw(RuntimeError("disk failed")),
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            rqname="buy-recorder-failure",
        )

        self.assertEqual(result["status"], "RECONCILIATION_REQUIRED")
        self.assertTrue(result["submitted"])
        self.assertEqual(result["ord_no"], "0000888")

    def test_disabled_orders_block_before_oauth_or_order_network(self) -> None:
        adapter, session = _adapter([])

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            hoga="00",
            rqname="buy-1",
        )

        self.assertFalse(result["accepted"])
        self.assertFalse(result["submitted"])
        self.assertEqual(result["status"], "LIVE_SUBMIT_BLOCKED")
        self.assertEqual(session.calls, [])

    def test_buy_safety_contract_rejects_before_network(self) -> None:
        guard = lambda _key, _record: True
        adapter, session = _adapter([], live_orders_enabled=True, idempotency_guard=guard)
        cases = [
            ({"side": "modify", "qty": 1, "price": 70_000, "hoga": "00", "rqname": "x1"}, "REJECTED"),
            ({"side": "buy", "qty": 2, "price": 40_000, "hoga": "00", "rqname": "x2"}, "REJECTED"),
            ({"side": "buy", "qty": 1, "price": 0, "hoga": "00", "rqname": "x3"}, "REJECTED"),
            ({"side": "buy", "qty": 1, "price": 100_001, "hoga": "00", "rqname": "x4"}, "REJECTED"),
            ({"side": "buy", "qty": 1, "price": 70_000, "hoga": "03", "rqname": "x5"}, "REJECTED"),
            ({"side": "buy", "qty": 1, "price": 70_000.5, "hoga": "00", "rqname": "x6"}, "REJECTED"),
            ({"side": "buy", "qty": 1, "price": float("nan"), "hoga": "00", "rqname": "x7"}, "REJECTED"),
            ({"side": "buy", "qty": 1, "price": float("inf"), "hoga": "00", "rqname": "x8"}, "REJECTED"),
            ({"side": "buy", "qty": True, "price": 70_000, "hoga": "00", "rqname": "x9"}, "REJECTED"),
            ({"side": "buy", "qty": -1, "price": 70_000, "hoga": "00", "rqname": "x10"}, "REJECTED"),
            ({"side": "buy", "qty": 1, "price": 70_000, "hoga": "00", "rqname": None}, "IDEMPOTENCY_KEY_REQUIRED"),
        ]

        for values, expected_status in cases:
            with self.subTest(values=values):
                result = adapter.submit_stock_order(
                    account_no="1234567890",
                    code="005930",
                    **values,
                )
                self.assertFalse(result["accepted"])
                self.assertFalse(result["submitted"])
                self.assertEqual(result["status"], expected_status)
        self.assertEqual(session.calls, [])

    def test_live_order_requires_persistent_idempotency_guard(self) -> None:
        adapter, session = _adapter([], live_orders_enabled=True)

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            rqname="buy-1",
        )

        self.assertEqual(result["status"], "IDEMPOTENCY_GUARD_REQUIRED")
        self.assertEqual(session.calls, [])

    def test_live_order_requires_exact_sealed_authorized_intent(self) -> None:
        adapter, session = _adapter(
            [],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
            order_authorizer=None,
        )

        missing = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            rqname="buy-no-authorizer",
        )

        def mismatched(intent: KiwoomRestOrderIntent) -> KiwoomRestAuthorizedOrderIntent:
            wrong = KiwoomRestOrderIntent(
                account_no=intent.account_no,
                code="000660",
                side=intent.side,
                qty=intent.qty,
                price=intent.price,
                hoga=intent.hoga,
                order_no=intent.order_no,
                idempotency_key=intent.idempotency_key,
            )
            return KiwoomRestAuthorizedOrderIntent(intent=wrong, authorization_id="wrong-intent")

        other, other_session = _adapter(
            [],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
            order_authorizer=mismatched,
        )
        mismatch = other.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            rqname="buy-mismatch",
        )

        self.assertEqual(missing["status"], "ORDER_AUTHORIZER_REQUIRED")
        self.assertEqual(mismatch["status"], "ORDER_AUTHORIZATION_MISMATCH")
        self.assertFalse(adapter.backend_status()["capabilities"]["buy_submit"])
        self.assertEqual(session.calls, [])
        self.assertEqual(other_session.calls, [])

    def test_duplicate_or_failed_idempotency_reservation_blocks_before_network(self) -> None:
        for guard, status in (
            (lambda _key, _record: False, "IDEMPOTENCY_KEY_CONFLICT"),
            (lambda _key, _record: None, "IDEMPOTENCY_GUARD_FAILED"),
            (
                lambda _key, _record: (_ for _ in ()).throw(RuntimeError("store unavailable")),
                "IDEMPOTENCY_GUARD_FAILED",
            ),
        ):
            with self.subTest(status=status):
                adapter, session = _adapter([], live_orders_enabled=True, idempotency_guard=guard)
                result = adapter.submit_stock_order(
                    account_no="1234567890",
                    code="005930",
                    side="buy",
                    qty=1,
                    price=70_000,
                    rqname="buy-1",
                )
                self.assertEqual(result["status"], status)
                self.assertEqual(session.calls, [])

    def test_active_token_account_scope_must_match_before_order_post(self) -> None:
        adapter, session = _adapter(
            [_token_response(), _account_response("9999888877")],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            rqname="wrong-token-account",
        )

        self.assertEqual(result["status"], "ACCOUNT_SCOPE_MISMATCH")
        self.assertFalse(result["submitted"])
        self.assertEqual(session.calls[1]["headers"]["api-id"], "ka00001")
        self.assertFalse(any(call.get("headers", {}).get("api-id") == "kt10000" for call in session.calls))

        multiple, multiple_session = _adapter(
            [_token_response(), _account_response("1234567890;9999888877;")],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
        )
        multiple_result = multiple.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            rqname="ambiguous-token-account",
        )
        self.assertEqual(multiple_result["status"], "ACCOUNT_SCOPE_MISMATCH")
        self.assertFalse(any(call.get("headers", {}).get("api-id") == "kt10000" for call in multiple_session.calls))

    def test_live_order_8005_invalidates_token_without_resubmitting(self) -> None:
        adapter, session = _adapter(
            [
                _token_response("order-token"),
                _account_response(),
                _FakeResponse({"return_code": 8005, "return_msg": "Token is invalid"}),
            ],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            hoga="00",
            rqname="order-token-invalid",
        )

        self.assertFalse(result["submitted"])
        self.assertEqual(result["status"], "REJECTED")
        self.assertFalse(adapter.is_connected())
        self.assertEqual(len(session.calls), 3)
        self.assertEqual(sum(call["url"].endswith("/api/dostk/ordr") for call in session.calls), 1)
        self.assertEqual(sum(call["url"].endswith("/oauth2/token") for call in session.calls), 1)

    def test_live_order_wrapped_8005_invalidates_token_without_resubmitting(self) -> None:
        adapter, session = _adapter(
            [
                _token_response("order-token"),
                _account_response(),
                _FakeResponse(
                    {
                        "return_code": 3,
                        "return_msg": "인증에 실패했습니다 [8005:Token이 유효하지 않습니다]",
                    }
                ),
            ],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            hoga="00",
            rqname="order-wrapped-token-invalid",
        )

        self.assertFalse(result["submitted"])
        self.assertEqual(result["status"], "REJECTED")
        self.assertFalse(adapter.is_connected())
        self.assertEqual(
            sum(call["url"].endswith("/api/dostk/ordr") for call in session.calls),
            1,
        )
        self.assertEqual(
            sum(call["url"].endswith("/oauth2/token") for call in session.calls),
            1,
        )

    def test_pre_submit_account_read_reauth_uses_replacement_token_for_order(self) -> None:
        adapter, session = _adapter(
            [
                _token_response("expired-token"),
                _FakeResponse({"return_code": 8005, "return_msg": "Token is invalid"}),
                _token_response("replacement-token"),
                _account_response(),
                _FakeResponse({"return_code": 0, "return_msg": "accepted", "ord_no": "0000123"}),
            ],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            hoga="00",
            rqname="pre-submit-token-refresh",
        )

        self.assertTrue(result["submitted"])
        self.assertEqual(session.calls[-1]["headers"]["authorization"], "Bearer replacement-token")
        self.assertEqual(sum(call["url"].endswith("/api/dostk/ordr") for call in session.calls), 1)

    def test_limit_buy_reserves_idempotency_before_post_and_maps_order_number(self) -> None:
        timeline: list[str] = []
        reservations: list[tuple[str, dict[str, Any]]] = []

        def guard(key: str, record: dict[str, Any]) -> bool:
            timeline.append("guard")
            reservations.append((key, record))
            return True

        def authorize(intent: KiwoomRestOrderIntent) -> KiwoomRestAuthorizedOrderIntent:
            timeline.append("authorize")
            return KiwoomRestAuthorizedOrderIntent(intent=intent, authorization_id="policy-decision-1")

        adapter, session = _adapter(
            [
                _token_response(),
                _account_response(),
                _FakeResponse({"return_code": 0, "return_msg": "accepted", "ord_no": "0000123"}),
            ],
            live_orders_enabled=True,
            idempotency_guard=guard,
            order_authorizer=authorize,
            timeline=timeline,
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="A005930",
            side="BUY",
            qty=1,
            price=99_900,
            hoga="00",
            rqname="buy-005930-20260716-1",
        )

        self.assertEqual(
            timeline,
            ["authorize", "guard", "post:oauth", "post:ka00001", "post:kt10000"],
        )
        self.assertEqual(reservations[0][0], "buy-005930-20260716-1")
        self.assertEqual(reservations[0][1]["api_id"], "kt10000")
        self.assertEqual(session.calls[2]["url"], "https://api.kiwoom.com/api/dostk/ordr")
        self.assertEqual(
            session.calls[1]["headers"]["authorization"],
            session.calls[2]["headers"]["authorization"],
        )
        self.assertEqual(
            session.calls[2]["json"],
            {
                "dmst_stex_tp": "KRX",
                "stk_cd": "005930",
                "ord_qty": "1",
                "ord_uv": "99900",
                "trde_tp": "0",
                "cond_uv": "",
            },
        )
        self.assertTrue(result["accepted"])
        self.assertTrue(result["submitted"])
        self.assertTrue(adapter.backend_status()["capabilities"]["buy_submit"])
        self.assertTrue(adapter.backend_status()["capabilities"]["sell_submit"])
        self.assertTrue(adapter.backend_status()["capabilities"]["order_cancel"])
        self.assertEqual(result["status"], "SUBMITTED")
        self.assertEqual(result["ord_no"], "0000123")
        self.assertEqual(result["request_name"], "0000123")
        self.assertEqual(result["request_id"], "buy-005930-20260716-1")

    def test_sell_uses_regular_cash_order_api(self) -> None:
        adapter, session = _adapter(
            [_token_response(), _account_response(), _FakeResponse({"return_code": 0, "ord_no": "0000124"})],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="sell",
            qty=2,
            price=0,
            hoga="03",
            rqname="sell-1",
        )

        self.assertTrue(result["accepted"])
        self.assertEqual(session.calls[2]["headers"]["api-id"], "kt10001")
        self.assertEqual(session.calls[2]["json"]["trde_tp"], "3")
        self.assertEqual(session.calls[2]["json"]["ord_uv"], "")

    def test_market_buy_uses_domestic_market_trade_type_and_zero_price(self) -> None:
        adapter, session = _adapter(
            [_token_response(), _account_response(), _FakeResponse({"return_code": 0, "ord_no": "0000125"})],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="012860",
            side="buy",
            qty=1,
            price=0,
            hoga="03",
            rqname="buy-market-012860-1",
        )

        self.assertTrue(result["accepted"])
        self.assertEqual(session.calls[2]["headers"]["api-id"], "kt10000")
        self.assertEqual(
            session.calls[2]["json"],
            {
                "dmst_stex_tp": "KRX",
                "stk_cd": "012860",
                "ord_qty": "1",
                "ord_uv": "",
                "trde_tp": "3",
                "cond_uv": "",
            },
        )

    def test_cancel_uses_cancel_api_and_original_order_number(self) -> None:
        adapter, session = _adapter(
            [_token_response(), _account_response(), _FakeResponse({"return_code": 0, "ord_no": "0000200"})],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="cancel_buy",
            qty=1,
            order_no="0000123",
            rqname="cancel-1",
        )

        self.assertTrue(result["accepted"])
        self.assertEqual(session.calls[2]["headers"]["api-id"], "kt10003")
        self.assertEqual(
            session.calls[2]["json"],
            {
                "dmst_stex_tp": "KRX",
                "orig_ord_no": "0000123",
                "stk_cd": "005930",
                "cncl_qty": "1",
            },
        )

    def test_order_network_ambiguity_is_not_retried(self) -> None:
        adapter, session = _adapter(
            [_token_response(), _account_response(), TimeoutError("trading-app-secret timed out after send")],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            rqname="buy-ambiguous",
        )

        order_calls = [call for call in session.calls if call.get("headers", {}).get("api-id") == "kt10000"]
        self.assertEqual(len(order_calls), 1)
        self.assertFalse(result["accepted"])
        self.assertTrue(result["submitted"])
        self.assertEqual(result["status"], "RECONCILIATION_REQUIRED")
        self.assertNotIn("trading-app-secret", result["reason"])

    def test_success_without_order_number_requires_reconciliation(self) -> None:
        adapter, _ = _adapter(
            [_token_response(), _account_response(), _FakeResponse({"return_code": 0, "return_msg": "accepted"})],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            rqname="buy-no-order-number",
        )

        self.assertFalse(result["accepted"])
        self.assertTrue(result["submitted"])
        self.assertEqual(result["status"], "RECONCILIATION_REQUIRED")

    def test_malformed_success_response_requires_reconciliation(self) -> None:
        malformed_responses = [
            _FakeResponse([]),  # type: ignore[arg-type]
            _FakeResponse({"ord_no": "0000123"}),
            _FakeResponse({"return_code": 0, "ord_no": 123}),
            _FakeResponse({"return_code": 0, "ord_no": "not-a-number"}),
        ]
        for index, malformed in enumerate(malformed_responses):
            with self.subTest(index=index):
                adapter, _ = _adapter(
                    [_token_response(), _account_response(), malformed],
                    live_orders_enabled=True,
                    idempotency_guard=lambda _key, _record: True,
                )

                result = adapter.submit_stock_order(
                    account_no="1234567890",
                    code="005930",
                    side="buy",
                    qty=1,
                    price=70_000,
                    rqname=f"buy-malformed-response-{index}",
                )

                self.assertFalse(result["accepted"])
                self.assertTrue(result["submitted"])
                self.assertEqual(result["status"], "RECONCILIATION_REQUIRED")

    def test_explicit_api_rejection_is_not_marked_submitted(self) -> None:
        recorded = []
        adapter, session = _adapter(
            [_token_response(), _account_response(), _FakeResponse({"return_code": -300, "return_msg": "rejected"})],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
            order_result_recorder=lambda _intent, result: recorded.append(result),
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            rqname="buy-rejected",
        )

        self.assertEqual(len([c for c in session.calls if c.get("headers", {}).get("api-id") == "kt10000"]), 1)
        self.assertFalse(result["accepted"])
        self.assertFalse(result["submitted"])
        self.assertEqual(result["status"], "REJECTED")
        self.assertEqual(result["ret_code"], -300)
        self.assertEqual(recorded, [result])

    def test_rejection_persistence_failure_or_contradictory_order_keeps_reconciliation(self) -> None:
        for order_no in ("", "12345"):
            def fail_record(_intent, _result):
                raise OSError("journal unavailable")
            adapter, session = _adapter(
                [_token_response(), _account_response(), _FakeResponse({
                    "return_code": 20, "return_msg": "rejected", "ord_no": order_no,
                })], live_orders_enabled=True,
                idempotency_guard=lambda _key, _record: True,
                order_result_recorder=fail_record,
            )
            result = adapter.submit_stock_order(
                account_no="1234567890", code="005930", side="buy", qty=1,
                price=70_000, rqname="reject-unresolved",
            )
            self.assertEqual(result["status"], "RECONCILIATION_REQUIRED")
            self.assertEqual(len(session.calls), 3)

    def test_http_408_after_order_post_requires_reconciliation(self) -> None:
        adapter, session = _adapter(
            [
                _token_response(),
                _account_response(),
                _FakeResponse(
                    {"return_code": -408, "return_msg": "request timeout"},
                    status_code=408,
                ),
            ],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            rqname="buy-http-408",
        )

        self.assertEqual(len([c for c in session.calls if c.get("headers", {}).get("api-id") == "kt10000"]), 1)
        self.assertFalse(result["accepted"])
        self.assertTrue(result["submitted"])
        self.assertEqual(result["status"], "RECONCILIATION_REQUIRED")

    def test_redirect_after_order_post_requires_reconciliation(self) -> None:
        adapter, _ = _adapter(
            [
                _token_response(),
                _account_response(),
                _FakeResponse({"return_code": 0, "ord_no": "0000123"}, status_code=302),
            ],
            live_orders_enabled=True,
            idempotency_guard=lambda _key, _record: True,
        )

        result = adapter.submit_stock_order(
            account_no="1234567890",
            code="005930",
            side="buy",
            qty=1,
            price=70_000,
            rqname="buy-http-302",
        )

        self.assertTrue(result["submitted"])
        self.assertEqual(result["status"], "RECONCILIATION_REQUIRED")


if __name__ == "__main__":
    unittest.main()
