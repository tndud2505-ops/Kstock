import sys
import threading
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.execution.kiwoom_session_port import InProcessKiwoomSessionAdapter
from domains.execution.broker_client_infra import OrderResult

_WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service_gateway_contract", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
WebShellService = _WEB_SHELL_SERVICE_MODULE.WebShellService

_API_SERVER_PATH = ROOT / "platform" / "api" / "api_server.py"
_API_SERVER_SPEC = spec_from_file_location("kiwom_api_server_gateway_contract", _API_SERVER_PATH)
if _API_SERVER_SPEC is None or _API_SERVER_SPEC.loader is None:
    raise RuntimeError(f"Unable to load api_server from {_API_SERVER_PATH}")
_API_SERVER_MODULE = module_from_spec(_API_SERVER_SPEC)
_API_SERVER_SPEC.loader.exec_module(_API_SERVER_MODULE)


class _StateStore:
    def __init__(self, payload):
        self.payload = dict(payload)

    def load(self):
        return dict(self.payload)

    def save(self, payload):
        self.payload = dict(payload)


class _RiskService:
    def buy_window_status(self, now=None):
        return True, None


class _OrderStore:
    def has_working_order(self, *, code: str, action: str):
        return False


class _PendingOrderStore(_OrderStore):
    def list_pending(self, limit: int = 200):
        return [
            {
                "broker_mode": "real",
                "status": "SUBMITTED",
                "code": "005930",
                "remaining_qty": 1,
                "order_no": "1",
            }
        ]

    def realized_pnl_today(self):
        return 0.0


class _EmptyPositionService:
    def list_positions(self):
        return []


class _ExecutionConfig:
    max_new_buys_per_cycle = 2


class _ExecutionService:
    config = _ExecutionConfig()


class _ExpiredRestExecutionClient:
    kiwoom_rest_execution_adapter = True
    strict_account_query_errors = True
    account_password_required = False
    interactive_login_required = False

    def backend_status(self):
        return {
            "provider": "kiwoom_rest",
            "backend": "kiwoom_rest_execution",
            "connected": True,
            "server_mode": "real",
            "capabilities": {
                "account_numbers": True,
                "account_password_required": False,
                "strict_account_query_errors": True,
            },
        }

    def is_connected(self):
        return True

    def get_account_numbers(self):
        raise RuntimeError("Kiwoom REST execution error (8005): Token is invalid")


class _RestExecutionClient:
    kiwoom_rest_execution_adapter = True


class _RecordingBrokerClient:
    def __init__(self, result: OrderResult | None = None):
        self.calls = []
        self.result = result or OrderResult(
            ok=True,
            order_id="1234567",
            fill_price=0.0,
            filled_qty=0,
            reason="real_order_submitted",
            status="SUBMITTED",
            submitted_price=0.0,
            fill_pending=True,
            broker_response_code=0,
            metadata={
                "accepted": True,
                "submitted": True,
                "status": "SUBMITTED",
                "account_no": "0000009999",
                "order_qty": 27,
                "ord_no": "1234567",
            },
        )

    def place_sell(self, **payload):
        self.calls.append(dict(payload))
        return self.result

    def place_buy(self, **payload):
        self.calls.append(dict(payload))
        return self.result


class _OperatorLiquidationPositionService:
    def __init__(self, rows):
        self.rows = [dict(row) for row in rows]

    def list_positions(self):
        return [dict(row) for row in self.rows]


class _RecordingOperatorOrderStore(_OrderStore):
    def __init__(self, *, working=False):
        self.working = bool(working)
        self.added = []

    def has_working_order(self, *, code: str, action: str):
        return self.working

    def add(self, payload):
        self.added.append(dict(payload))


class _FailingCancelExecutionService(_ExecutionService):
    def cancel_working_live_orders(self, **payload):
        raise AssertionError("external Gateway cancel must not fall back to legacy execution service")


class _RecordingCancelExecutionService(_ExecutionService):
    def __init__(self):
        self.calls = []

    def cancel_working_live_orders(self, **payload):
        self.calls.append(dict(payload))
        return [{"action": "CANCEL_SUBMITTED", "code": "005930", "order_no": "1", "ok": True}]


class _TerminalReplayCancelExecutionService(_ExecutionService):
    def __init__(self):
        self.calls = []

    def cancel_working_live_orders(self, **payload):
        self.calls.append(dict(payload))
        return [
            {
                "action": "CANCEL_TERMINAL",
                "code": "005930",
                "order_no": "1",
                "status": "FILLED",
                "reconciliation_source": "chejan_events",
                "reason": "original order already filled before cancel completed",
                "ok": True,
            }
        ]


class _CancelledTerminalReplayCancelExecutionService(_ExecutionService):
    def __init__(self):
        self.calls = []

    def cancel_working_live_orders(self, **payload):
        self.calls.append(dict(payload))
        return [
            {
                "action": "CANCEL_TERMINAL",
                "code": "005930",
                "order_no": "1",
                "status": "CANCELLED",
                "reconciliation_source": "chejan_events",
                "reason": "original order already cancelled before cancel completed",
                "ok": True,
            }
        ]


class _AlreadyRequestedCancelExecutionService(_ExecutionService):
    def __init__(self):
        self.calls = []

    def cancel_working_live_orders(self, **payload):
        self.calls.append(dict(payload))
        return [
            {
                "action": "CANCEL_ALREADY_REQUESTED",
                "code": "005930",
                "order_no": "1",
                "reason": "cancel_already_requested",
                "ok": True,
            },
        ]


class _RejectedCancelExecutionService(_ExecutionService):
    def __init__(self):
        self.calls = []

    def cancel_working_live_orders(self, **payload):
        self.calls.append(dict(payload))
        return [
            {
                "action": "CANCEL_REJECTED",
                "code": "005930",
                "order_no": "1",
                "reason": "broker_cancel_rejected",
                "ok": False,
            },
        ]


class _FakeKiwoomClient:
    def is_connected(self):
        return True

    def backend_status(self):
        return {"backend": "real", "connected": True, "server_mode": "real"}

    def get_server_gubun(self):
        return "0"


def _complete_financial_snapshot(**overrides):
    payload = {
        "deposit": 1000,
        "orderable_cash": 900,
        "withdrawable_cash": 800,
        "d2_estimated_cash": 700,
        "total_eval_amount": 1200,
        "total_buy_amount": 1000,
        "total_pnl_amount": 200,
        "total_return_pct": 20.0,
    }
    payload.update(overrides)
    return payload


class _SimulationFallbackKiwoomClient(_FakeKiwoomClient):
    def backend_status(self):
        return {"backend": "real", "connected": True}

    def get_server_gubun(self):
        return "1"


class _ExternalGatewayClient:
    external_session_gateway = True
    kiwoom_session_port = True

    def __init__(self):
        self.actions = []
        self.last_request = None

    @property
    def raw_client(self):
        return None

    def backend_status(self):
        self.actions.append("status")
        return {
            "ok": True,
            "session_id": "gateway-session-1",
            "connected": True,
            "primary_connected": True,
            "backend": "external_gateway",
            "server_mode": "real",
            "accounts": ["0000009999"],
            "capabilities": {
                "quotes": True,
                "account_snapshot": True,
                "order_preview_basic": True,
                "order_preview_hard_blockers": False,
                "order_submit": False,
            },
        }

    def is_connected(self):
        return True

    def get_gateway_account_snapshot(self, **payload):
        self.actions.append("account_snapshot_refresh" if payload.get("refresh") else "account_snapshot")
        return {
            "ok": True,
            "generated_at": "2026-05-21T09:05:00+09:00",
            "resolved_account_no": "0000009999",
            "snapshot": {
                "account_no": "0000009999",
                "resolved_account_no": "0000009999",
                **_complete_financial_snapshot(),
                "financial_snapshot_ready": True,
                "password_configured": True,
            },
            "holdings": [{"code": "005930", "qty": 1}],
            "open_orders": [{"code": "005930", "order_no": "1"}],
            "errors": {},
        }

    def request(self, payload):
        self.last_request = dict(payload)
        self.actions.append(payload["action"])
        if payload["action"] == "quotes":
            return {
                "ok": True,
                "quotes": [{"code": "005930", "price": 71000, "source": "live", "at": "2026-05-21T09:05:00+09:00"}],
                "feed_status": "LIVE",
                "errors": [],
            }
        if payload["action"] == "order_preview":
            return {
                "ok": True,
                "accepted": False,
                "submitted": False,
                "status": "PREVIEW_BLOCKED",
                "account_no": "0000009999",
                "metadata": {"requested_account_no": "0000009999"},
                "blockers": ["working order already exists"],
                "capabilities": {"order_preview_hard_blockers": True, "order_submit": False},
            }
        return {"ok": False, "error": "unexpected action"}


class _LiveSubmitExternalGatewayClient(_ExternalGatewayClient):
    def backend_status(self):
        payload = super().backend_status()
        payload["capabilities"] = dict(payload["capabilities"])
        payload["capabilities"]["order_submit"] = True
        return payload

    def request(self, payload):
        if payload["action"] == "order_submit":
            self.last_request = dict(payload)
            self.actions.append(payload["action"])
            return {
                "ok": True,
                "accepted": True,
                "submitted": True,
                "status": "ACCEPTED",
                "account_no": "0000009999",
                "order_qty": payload["qty"],
                "order_no": "0000123",
                "request_id": "request-1",
                "idempotency_key": payload["idempotency_key"],
                "broker_response": {
                    "ret_code": 0,
                    "accepted": True,
                    "account_no": "0000009999",
                    "broker_reported_account_no": "0000009999",
                },
            }
        return super().request(payload)


class _BatchQuoteExternalGatewayClient(_ExternalGatewayClient):
    def request(self, payload):
        self.last_request = dict(payload)
        self.actions.append(payload["action"])
        if payload["action"] == "quotes":
            return {
                "ok": True,
                "quotes": [
                    {"code": str(code).strip().upper()[-6:], "price": 70000 + index, "source": "live", "at": "2026-05-21T09:05:00+09:00"}
                    for index, code in enumerate(list(payload.get("codes") or []), start=1)
                ],
                "feed_status": "LIVE",
                "errors": [],
            }
        return super().request(payload)


class _PartialBatchQuoteExternalGatewayClient(_ExternalGatewayClient):
    def request(self, payload):
        self.last_request = dict(payload)
        self.actions.append(payload["action"])
        if payload["action"] == "quotes":
            return {
                "ok": True,
                "quotes": [{"code": "005930", "price": 70001, "source": "live"}],
                "feed_status": "LIVE",
                "errors": [],
            }
        return super().request(payload)


class _SellableQuantityBlockedExternalGatewayClient(_ExternalGatewayClient):
    def request(self, payload):
        if payload["action"] == "order_preview":
            self.last_request = dict(payload)
            self.actions.append(payload["action"])
            return {
                "ok": True,
                "accepted": False,
                "submitted": False,
                "status": "PREVIEW_BLOCKED",
                "blockers": ["sell quantity exceeds broker sellable quantity"],
                "capabilities": {"order_preview_hard_blockers": True, "order_submit": False},
            }
        return super().request(payload)


class _DisconnectedExternalGatewayClient(_ExternalGatewayClient):
    def backend_status(self):
        self.actions.append("status")
        return {
            "ok": True,
            "session_id": "gateway-session-1",
            "connected": False,
            "primary_connected": False,
            "backend": "external_gateway",
            "server_mode": None,
            "accounts": [],
            "account_resolved": False,
            "financial_snapshot_ready": False,
            "capabilities": {
                "quotes": False,
                "account_snapshot": False,
                "order_preview_basic": True,
                "order_preview_hard_blockers": True,
                "order_submit": False,
            },
        }

    def request(self, payload):
        self.last_request = dict(payload)
        self.actions.append(payload["action"])
        if payload["action"] == "quotes":
            return {
                "ok": True,
                "quotes": [
                    {
                        "code": "005930",
                        "price": None,
                        "source": "none",
                        "at": "2026-05-26T13:40:00+09:00",
                        "error": "live_quote_required",
                    }
                ],
                "feed_status": "DISCONNECTED",
                "errors": [],
                "source": "external_session_gateway",
            }
        return {"ok": False, "error": "unexpected action"}


class _DisconnectedCachedSnapshotExternalGatewayClient(_DisconnectedExternalGatewayClient):
    def get_gateway_account_snapshot(self, **payload):
        self.actions.append("account_snapshot_refresh" if payload.get("refresh") else "account_snapshot")
        return {
            "ok": False,
            "connected": False,
            "stale": True,
            "generated_at": "2026-05-27T09:05:00+09:00",
            "snapshot": {
                "account_no": "0000009999",
                "resolved_account_no": "0000009999",
                **_complete_financial_snapshot(),
                "financial_snapshot_ready": True,
                "password_configured": True,
                "generated_at": "2026-05-27T09:04:30+09:00",
            },
            "holdings": [{"code": "005930", "qty": 1}],
            "open_orders": [{"code": "005930", "order_no": "1"}],
            "error": "gateway_disconnected",
            "errors": {},
        }


class _ConnectedExternalGatewayNoSnapshotClient(_ExternalGatewayClient):
    def get_gateway_account_snapshot(self, **payload):
        self.actions.append("account_snapshot_refresh" if payload.get("refresh") else "account_snapshot")
        return {
            "ok": False,
            "generated_at": "2026-05-21T09:05:00+09:00",
            "snapshot": None,
            "holdings": None,
            "open_orders": None,
            "error": "gateway_snapshot_unavailable",
        }


class _PartialFinancialExternalGatewayClient(_ExternalGatewayClient):
    def get_gateway_account_snapshot(self, **payload):
        self.actions.append("account_snapshot_refresh" if payload.get("refresh") else "account_snapshot")
        return {
            "ok": True,
            "generated_at": "2026-05-21T09:05:00+09:00",
            "resolved_account_no": "0000009999",
            "snapshot": {
                "account_no": "0000009999",
                "resolved_account_no": "0000009999",
                "deposit": 1000,
                "financial_snapshot_ready": True,
                "password_configured": True,
            },
            "holdings": [{"code": "005930", "qty": 1}],
            "open_orders": [{"code": "005930", "order_no": "1"}],
            "errors": {},
        }


class _PassiveSnapshotRecordingExternalGatewayClient(_ExternalGatewayClient):
    def __init__(self):
        super().__init__()
        self.snapshot_requests: list[dict] = []

    def get_gateway_account_snapshot(self, **payload):
        self.snapshot_requests.append(dict(payload))
        snapshot = super().get_gateway_account_snapshot(**payload)
        if payload.get("include_order_history", True):
            snapshot["errors"] = {"order_history": "stale order history should stay hidden"}
            snapshot["order_history"] = [{"order_no": "stale-order-1"}]
        return snapshot


class _OrderHistoryRecordingExternalGatewayClient(_ExternalGatewayClient):
    def __init__(self):
        super().__init__()
        self.snapshot_requests: list[dict] = []

    def get_gateway_account_snapshot(self, **payload):
        self.snapshot_requests.append(dict(payload))
        snapshot = super().get_gateway_account_snapshot(**payload)
        snapshot["order_history"] = [
            {
                "order_no": "history-1",
                "code": "005930",
                "order_date": payload.get("order_date") or "20260527",
                "account_no": "0000009999",
                "metadata": {"broker_reported_account_no": "0000009999"},
            }
        ]
        snapshot["errors"] = {}
        return snapshot


class _DisconnectedOrderHistoryExternalGatewayClient(_DisconnectedExternalGatewayClient):
    def __init__(self):
        super().__init__()
        self.snapshot_requests: list[dict] = []

    def get_gateway_account_snapshot(self, **payload):
        self.snapshot_requests.append(dict(payload))
        return {
            "ok": False,
            "connected": False,
            "stale": True,
            "generated_at": "2026-05-27T09:05:00+09:00",
            "resolved_account_no": "0000009999",
            "order_history": [
                {
                    "order_no": "history-1",
                    "code": "005930",
                    "order_date": payload.get("order_date") or "20260527",
                }
            ],
            "error": "gateway_disconnected",
            "errors": {},
        }


class _DisconnectedOrderHistoryUnavailableExternalGatewayClient(_DisconnectedExternalGatewayClient):
    def __init__(self):
        super().__init__()
        self.snapshot_requests: list[dict] = []

    def get_gateway_account_snapshot(self, **payload):
        self.snapshot_requests.append(dict(payload))
        return {
            "ok": False,
            "connected": False,
            "generated_at": "2026-05-27T09:05:00+09:00",
            "resolved_account_no": "0000009999",
            "order_history": None,
            "error": "gateway_snapshot_unavailable",
            "errors": {},
        }


class _ChejanEventsRecordingExternalGatewayClient(_ExternalGatewayClient):
    def __init__(self):
        super().__init__()
        self.chejan_limits: list[int] = []

    def drain_chejan_events(self, *, limit: int = 200):
        self.chejan_limits.append(int(limit))
        return [
            {
                "event_type": "order",
                "order_no": "chejan-1",
                "limit": int(limit),
                "account_no": "0000009999",
                "metadata": {"resolved_account_no": "0000009999"},
            }
        ]


class _ChejanEventsFailureExternalGatewayClient(_ExternalGatewayClient):
    def drain_chejan_events(self, *, limit: int = 200):
        raise RuntimeError("gateway_disconnected")


class _ConnectedMultiAccountNoSnapshotClient(_ConnectedExternalGatewayNoSnapshotClient):
    def __init__(self):
        super().__init__()
        self.connected = True
        self.soft_disconnect_active = False

    def backend_status(self):
        self.actions.append("status")
        payload = {
            "ok": True,
            "session_id": "gateway-session-1",
            "connected": self.connected,
            "primary_connected": self.connected,
            "backend": "external_gateway",
            "server_mode": "real" if self.connected else None,
            "accounts": ["0000001111", "0000002222"] if self.connected else [],
            "capabilities": {
                "quotes": self.connected,
                "account_snapshot": False,
                "order_preview_basic": True,
                "order_preview_hard_blockers": True,
                "order_submit": False,
            },
        }
        if self.soft_disconnect_active:
            payload["soft_disconnect_active"] = True
        return payload


class _ConfigurableExternalGatewayClient(_ConnectedMultiAccountNoSnapshotClient):
    def __init__(self):
        super().__init__()
        self.configured_account_no = ""
        self.password_configured = False

    def backend_status(self):
        payload = super().backend_status()
        payload["resolved_account_no"] = self.configured_account_no or None
        payload["password_configured"] = self.password_configured
        return payload

    def request(self, payload):
        self.last_request = dict(payload)
        self.actions.append(payload["action"])
        if payload["action"] == "configure_account":
            self.configured_account_no = str(payload.get("account_no") or "")
            self.password_configured = bool(payload.get("password"))
            return {"ok": True, "configured": True}
        if payload["action"] == "disconnect":
            self.connected = False
            self.soft_disconnect_active = True
            self.configured_account_no = ""
            self.password_configured = False
            return {"ok": True, "disconnected": True, "memory_cleared": True}
        return super().request(payload)


class _MixedOrderStatusExternalGatewayClient(_ExternalGatewayClient):
    def get_gateway_account_snapshot(self, **payload):
        snapshot = super().get_gateway_account_snapshot(**payload)
        snapshot["open_orders"] = [
            {
                "code": "005930",
                "order_no": "1",
                "order_status": "체결",
                "remaining_qty": 0,
            },
            {
                "code": "000660",
                "order_no": "2",
                "order_status": "접수",
                "remaining_qty": 3,
            },
        ]
        return snapshot

    def request(self, payload):
        self.last_request = dict(payload)
        self.actions.append(payload["action"])
        if payload["action"] == "configure_account":
            self.configured_account_no = str(payload.get("account_no") or "")
            self.password_configured = bool(payload.get("password"))
            return {"ok": True, "configured": True}
        return super().request(payload)


class _LoginCapableExternalGatewayClient(_ExternalGatewayClient):
    def __init__(self, *, connected: bool = False):
        super().__init__()
        self.connected = connected

    def backend_status(self):
        self.actions.append("status")
        return {
            "ok": True,
            "session_id": "gateway-session-login",
            "connected": self.connected,
            "primary_connected": self.connected,
            "backend": "external_gateway",
            "server_mode": "real" if self.connected else None,
            "accounts": ["0000009999"] if self.connected else [],
            "capabilities": {
                "quotes": self.connected,
                "account_snapshot": self.connected,
                "order_preview_basic": True,
                "order_preview_hard_blockers": True,
                "order_submit": False,
            },
        }

    def is_connected(self):
        self.actions.append("is_connected")
        return self.connected

    def login(self, timeout_sec: float = 60.0):
        self.actions.append(f"login:{timeout_sec:g}")
        self.connected = True

    def get_gateway_account_snapshot(self, **payload):
        self.actions.append("account_snapshot_refresh" if payload.get("refresh") else "account_snapshot")
        if not self.connected:
            return {
                "ok": False,
                "generated_at": "2026-05-21T09:05:00+09:00",
                "snapshot": None,
                "holdings": None,
                "open_orders": None,
                "error": "gateway_disconnected",
            }
        return {
            "ok": True,
            "generated_at": "2026-05-21T09:05:00+09:00",
            "resolved_account_no": "0000009999",
            "snapshot": {
                "account_no": "0000009999",
                "resolved_account_no": "0000009999",
                **_complete_financial_snapshot(),
                "financial_snapshot_ready": True,
                "password_configured": True,
            },
            "holdings": [{"code": "005930", "qty": 1}],
            "open_orders": [],
            "errors": {},
        }


class _BackendRealExternalGatewayMissingServerModeClient(_LoginCapableExternalGatewayClient):
    def backend_status(self):
        payload = super().backend_status()
        payload["backend"] = "real"
        payload["server_mode"] = None
        return payload

    def get_server_gubun(self):
        return ""


class _FakeService:
    def __init__(self):
        self.last_preview_payload = None
        self.api_calls: list[str] = []

    def get_gateway_status(self):
        self.api_calls.append("get_gateway_status")
        return {"connected": True}

    def get_strategy_health(self):
        self.api_calls.append("get_strategy_health")
        return {"engine_state": "STOPPED"}

    def get_strategy_config(self):
        self.api_calls.append("get_strategy_config")
        return {"context_brake": {"enabled": True}}

    def set_context_brake_enabled(self, **payload):
        self.api_calls.append("set_context_brake_enabled")
        return {"context_brake_enabled": payload["enabled"]}

    def get_gateway_account_snapshot(self):
        self.api_calls.append("get_gateway_account_snapshot")
        return {"snapshot": {"financial_snapshot_ready": True}}

    def get_gateway_order_history(self, **payload):
        self.api_calls.append("get_gateway_order_history")
        return {
            "resolved_account_no": "0000009999",
            "order_history": [
                {
                    "order_no": "history-1",
                    "order_date": payload.get("order_date") or "20260527",
                    "account_no": "0000009999",
                }
            ],
            "order_history_count": 1,
        }

    def get_gateway_chejan_events(self, **payload):
        self.api_calls.append("get_gateway_chejan_events")
        return {
            "events": [
                {
                    "event_type": "order",
                    "order_no": "chejan-1",
                    "limit": payload.get("limit") or 200,
                    "metadata": {"requested_account_no": "0000009999"},
                }
            ],
            "events_count": 1,
        }

    def refresh_gateway_account_snapshot(self):
        self.api_calls.append("refresh_gateway_account_snapshot")
        return {"refresh_result": {"auth_status": "ready"}}

    def get_gateway_quotes(self, **payload):
        self.api_calls.append("get_gateway_quotes")
        return {"quotes": [{"code": payload["codes"][0], "source": payload["mode"]}]}

    def preview_gateway_order(self, **payload):
        self.api_calls.append("preview_gateway_order")
        self.last_preview_payload = dict(payload)
        return {"accepted": True, "submitted": False, "code": payload["code"]}

    def submit_gateway_order(self, **payload):
        self.api_calls.append("submit_gateway_order")
        return {"accepted": False, "submitted": False, "reason": "blocked"}

    def connect_account_api(self):
        self.api_calls.append("connect_account_api")
        return {
            "source": "external_session_gateway",
            "login_requested": True,
            "login_completed": False,
            "next_step": "Gateway login was requested. Complete the Kiwoom login window, then refresh account status.",
        }

    def prepare_account_session(self):
        self.api_calls.append("prepare_account_session")
        return {
            "source": "external_session_gateway",
            "prepare_requested": True,
            "prepare_completed": False,
            "prepare_steps": ["connect", "refresh"],
            "next_step": "Gateway login was requested. Complete the Kiwoom login window, then refresh account status.",
        }

    def show_account_window(self):
        self.api_calls.append("show_account_window")
        return {
            "source": "external_session_gateway",
            "account_window_opened": False,
            "account_window_required": False,
            "next_step": (
                "External Gateway owns the Kiwoom session. Use Gateway login and account refresh; "
                "do not open a legacy helper account window from the API process."
            ),
        }


class GatewayStrategyContractTests(unittest.TestCase):
    def _service(self):
        state = {
            "engine_state": "STOPPED",
            "mode": "paper",
            "account_snapshot": {
                "resolved_account_no": "0000009999",
                "password_configured": True,
                "financial_snapshot_ready": True,
                "deposit": 1000,
                "holdings": [{"code": "005930", "qty": 1}],
                "open_orders": [{"code": "005930", "order_no": "1"}],
            },
            "last_account_sync_at": "2026-05-21T09:00:00+09:00",
            "last_live_sync_at": "2026-05-21T09:01:00+09:00",
            "candidate_snapshot": {"candidate_count": 3},
            "context_brake_enabled": True,
        }
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(state)
        service._last_account_overview = None
        service.client = InProcessKiwoomSessionAdapter(_FakeKiwoomClient())
        service.risk_service = _RiskService()
        service.order_store = _OrderStore()
        return service

    def test_gateway_status_is_session_only_and_does_not_require_autotrade_state(self):
        payload = WebShellService.get_gateway_status(self._service())

        self.assertTrue(payload["connected"])
        self.assertTrue(payload["primary_connected"])
        self.assertEqual(payload["server_mode"], "real")
        self.assertEqual(payload["source"], "in_process_session_port")
        self.assertTrue(payload["capabilities"]["quotes"])
        self.assertFalse(payload["capabilities"]["order_preview"])
        self.assertTrue(payload["capabilities"]["order_preview_basic"])
        self.assertFalse(payload["capabilities"]["order_preview_hard_blockers"])
        self.assertFalse(payload["capabilities"]["order_submit"])
        self.assertTrue(payload["account_resolved"])


    def test_gateway_status_exposes_execution_authority_and_durable_buy_brake(self):
        service = self._service()
        backend_status = service.client.backend_status()
        backend_status.update(
            {
                "symbol_allowlist_mode": "explicit_immutable",
                "symbol_allowlist_count": 937,
                "symbol_allowlist_id": "public_scan_common_equity_v1",
                "symbol_allowlist_fingerprint": "a" * 64,
                "symbol_allowlist_source_commit": "b" * 40,
                "durable_buy_brake_path": "/app/tmp/live_new_buys.paused",
                "durable_buy_brake_engaged": True,
            }
        )
        service.client.backend_status = lambda: backend_status

        payload = WebShellService.get_gateway_status(service)

        self.assertEqual(payload["symbol_allowlist_count"], 937)
        self.assertEqual(payload["symbol_allowlist_id"], "public_scan_common_equity_v1")
        self.assertTrue(payload["durable_buy_brake_engaged"])
    def test_gateway_status_handles_no_cached_account_snapshot(self):
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service._last_account_overview = None
        service.client = InProcessKiwoomSessionAdapter(_FakeKiwoomClient())

        payload = WebShellService.get_gateway_status(service)

        self.assertTrue(payload["connected"])
        self.assertFalse(payload["account_resolved"])
        self.assertFalse(payload["password_configured"])
        self.assertFalse(payload["financial_snapshot_ready"])

    def test_rest_account_auth_probe_returns_fail_closed_payload_on_8005(self):
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(
            {
                "account_snapshot": {
                    "backend": "kiwoom_rest_execution",
                    "connected": True,
                    "primary_connected": True,
                    "server_mode": "real",
                    "resolved_account_no": "1234567890",
                    "password_configured": True,
                    "auth_status": "ready",
                    "financial_snapshot_ready": True,
                    **_complete_financial_snapshot(),
                }
            }
        )
        service.client = _ExpiredRestExecutionClient()
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._runtime_account_hint = "1234567890"
        service._runtime_account_password = ""
        service._runtime_credentials_updated_at = None
        service._load_account_credentials = lambda: ("1234567890", "", "runtime")

        payload = WebShellService.get_account_auth_status(service)
        readiness = WebShellService._build_autotrade_readiness(
            service,
            target_mode="real",
            account_payload=payload,
            candidate_snapshot={"scanned_at": _WEB_SHELL_SERVICE_MODULE._now_iso()},
            buy_window_open=True,
        )

        self.assertEqual(payload["auth_status"], "error")
        self.assertFalse(payload["connected"])
        self.assertFalse(payload["primary_connected"])
        self.assertFalse(payload["financial_snapshot_ready"])
        self.assertEqual(payload["failure"]["stage"], "account_auth_probe")
        self.assertIn("8005", payload["last_error"])
        self.assertFalse(readiness["live_ready"])
        self.assertIn("Account overview/authentication is not ready yet.", readiness["live_blockers"])

    def test_external_gateway_prepare_syncs_live_positions_when_account_ready(self):
        service = object.__new__(WebShellService)
        sync_calls: list[dict] = []
        service._load_account_credentials = lambda: ("7602", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: None
        service._external_gateway_account_auth_payload = lambda refresh=False: {
            "connected": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
            "server_mode": "real",
        }
        service._maybe_sync_positions_from_live_account = lambda force=False: sync_calls.append({"force": force}) or {
            "ok": True,
            "count": 5,
            "open_orders": 0,
        }

        payload = WebShellService._prepare_external_gateway_account_session(service)

        self.assertTrue(payload["prepare_completed"])
        self.assertEqual(sync_calls, [{"force": True}])
        self.assertEqual(payload["live_sync_result"]["count"], 5)

    def test_engine_start_reuses_fresh_reconciled_account_without_broker_prepare(self):
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(
            {
                "last_live_sync_status": "OK",
                "last_live_sync_at": _WEB_SHELL_SERVICE_MODULE._now_iso(),
            }
        )
        service.get_account_auth_status = lambda: {
            "connected": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
        }
        service.prepare_account_session = lambda: self.fail(
            "fresh reconciled account must not perform duplicate broker prepare"
        )

        payload = WebShellService._account_session_for_engine_start(service)

        self.assertTrue(payload["prepare_completed"])
        self.assertTrue(payload["prepare_reused_recent_live_sync"])
        self.assertEqual(payload["live_sync_result"]["reason"], "sync_recent")

    def test_engine_start_prepares_account_when_live_sync_is_stale(self):
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(
            {
                "last_live_sync_status": "OK",
                "last_live_sync_at": "2026-05-27T08:00:00+09:00",
            }
        )
        service.get_account_auth_status = lambda: {
            "connected": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
        }
        prepare_calls: list[bool] = []
        service.prepare_account_session = lambda: prepare_calls.append(True) or {
            "connected": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
            "prepare_completed": True,
            "live_sync_result": {"ok": True, "count": 2},
        }

        payload = WebShellService._account_session_for_engine_start(service)

        self.assertEqual(prepare_calls, [True])
        self.assertTrue(payload["prepare_completed"])
        self.assertNotIn("prepare_reused_recent_live_sync", payload)

    def test_engine_start_performs_non_forced_sync_when_prepare_did_not_reconcile(self):
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.get_account_auth_status = lambda: {
            "connected": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
        }
        service.prepare_account_session = lambda: {
            "connected": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
            "prepare_completed": True,
        }
        sync_calls: list[bool] = []
        service._maybe_sync_positions_from_live_account = lambda force=False: sync_calls.append(force) or {
            "ok": True,
            "count": 2,
        }

        payload = WebShellService._account_session_for_engine_start(service)

        self.assertEqual(sync_calls, [False])
        self.assertTrue(payload["live_sync_result"]["ok"])

    def test_external_gateway_snapshot_refresh_syncs_trading_center_live_state(self):
        service = object.__new__(WebShellService)
        sync_calls: list[dict] = []
        service.client = type("ExternalClient", (), {"external_session_gateway": True})()
        service._external_gateway_account_auth_payload = lambda refresh=False: {
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }
        service.get_gateway_account_snapshot = lambda: {"snapshot": {"financial_snapshot_ready": True}}
        service._maybe_sync_positions_from_live_account = lambda force=False: sync_calls.append({"force": force}) or {
            "ok": True,
            "count": 5,
            "open_orders": 0,
        }

        payload = WebShellService.refresh_gateway_account_snapshot(service)

        self.assertEqual(sync_calls, [{"force": True}])
        self.assertEqual(payload["live_sync_result"]["open_orders"], 0)
        self.assertEqual(payload["refresh_result"]["auth_status"], "ready")

    def test_external_gateway_snapshot_refresh_preserves_failed_refresh_without_passive_snapshot_fallback(self):
        service = object.__new__(WebShellService)
        service.client = type("ExternalClient", (), {"external_session_gateway": True})()
        service._external_gateway_account_auth_payload = lambda refresh=False: {
            "generated_at": "2026-05-27T09:10:00+09:00",
            "session_id": "gateway-session-1",
            "auth_status": "connected",
            "financial_snapshot_ready": False,
            "last_error": "gateway_snapshot_unavailable",
            "resolved_account_no": "0000009999",
            "holdings": None,
            "open_orders": None,
        }
        service.get_gateway_account_snapshot = (
            lambda: (_ for _ in ()).throw(
                AssertionError("explicit refresh must not fall back to passive snapshot read")
            )
        )

        payload = WebShellService.refresh_gateway_account_snapshot(service)

        self.assertTrue(payload["stale"])
        self.assertEqual(payload["sync_errors"], ["gateway_snapshot_unavailable"])
        self.assertFalse(payload["holdings_available"])
        self.assertFalse(payload["open_orders_available"])
        self.assertEqual(payload["refresh_result"]["last_error"], "gateway_snapshot_unavailable")

    def test_external_gateway_snapshot_refresh_blocks_before_gateway_io_when_account_not_selected(self):
        client = _ConnectedMultiAccountNoSnapshotClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._load_account_credentials = lambda: ("", "", "none")
        service._maybe_sync_positions_from_live_account = (
            lambda force=False: (_ for _ in ()).throw(
                AssertionError("blocked external refresh must not trigger live sync")
            )
        )

        payload = WebShellService.refresh_gateway_account_snapshot(service)

        self.assertTrue(payload["stale"])
        self.assertEqual([action for action in client.actions if action == "account_snapshot_refresh"], [])
        self.assertIn("Choose the live account", payload["refresh_result"]["last_error"])
        self.assertEqual(payload["sync_errors"], [payload["refresh_result"]["last_error"]])
        self.assertFalse(payload["holdings_available"])
        self.assertFalse(payload["open_orders_available"])

    def test_external_gateway_snapshot_refresh_blocks_before_gateway_io_when_password_missing(self):
        client = _LoginCapableExternalGatewayClient(connected=True)
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._load_account_credentials = lambda: ("0000009999", "", "runtime")
        service._maybe_sync_positions_from_live_account = (
            lambda force=False: (_ for _ in ()).throw(
                AssertionError("blocked external refresh must not trigger live sync")
            )
        )

        payload = WebShellService.refresh_gateway_account_snapshot(service)

        self.assertTrue(payload["stale"])
        self.assertEqual([action for action in client.actions if action == "account_snapshot_refresh"], [])
        self.assertEqual(
            payload["refresh_result"]["last_error"],
            "Account password must be exactly 4 digits before refreshing account balances.",
        )
        self.assertEqual(payload["sync_errors"], [payload["refresh_result"]["last_error"]])
        self.assertFalse(payload["holdings_available"])
        self.assertFalse(payload["open_orders_available"])

    def test_gateway_status_maps_kiwoom_simulation_gubun_correctly(self):
        service = self._service()
        service.client = InProcessKiwoomSessionAdapter(_SimulationFallbackKiwoomClient())

        payload = WebShellService.get_gateway_status(service)

        self.assertEqual(payload["server_mode"], "simulation")

    def test_strategy_health_is_state_only_contract(self):
        service = self._service()
        state = service.state_store.load()
        state["new_buys_paused"] = True
        state["new_buys_paused_reason"] = "aws_deploy_stage_only"
        service.state_store.save(state)
        payload = WebShellService.get_strategy_health(service)

        self.assertEqual(payload["engine_state"], "STOPPED")
        self.assertEqual(payload["mode"], "real")
        self.assertTrue(payload["buy_window_open"])
        self.assertTrue(payload["context_brake_enabled"])
        self.assertTrue(payload["new_buys_paused"])
        self.assertEqual(payload["new_buys_paused_reason"], "aws_deploy_stage_only")
        self.assertEqual(payload["readiness"]["source"], "strategy_state_only")

    def test_strategy_health_prefers_current_live_watch_set_feed_status(self):
        service = self._service()
        state = service.state_store.load()
        state["live_watch_set"] = {"feed_status": "LIVE"}
        state["last_live_watch_set"] = {"feed_status": "STALE"}
        service.state_store.save(state)

        payload = WebShellService.get_strategy_health(service)

        self.assertEqual(payload["context_feed_status"], "LIVE")

    def test_strategy_health_exposes_stalled_active_cycle(self):
        service = self._service()
        state = service.state_store.load()
        state["engine_state"] = "PRICE_WARMUP"
        state["cycle_started_at"] = "2000-01-01T00:00:00+09:00"
        service.state_store.save(state)

        payload = WebShellService.get_strategy_health(service)

        self.assertTrue(payload["is_engine_active"])
        self.assertTrue(payload["cycle_stalled"])
        self.assertIn("PRICE_WARMUP", payload["cycle_stalled_reason"])
        self.assertGreater(payload["cycle_stalled_for_seconds"], 0)

    def test_strategy_config_reports_context_brake(self):
        payload = WebShellService.get_strategy_config(self._service())

        self.assertTrue(payload["context_brake"]["enabled"])
        self.assertTrue(payload["context_brake"]["supported"])
        self.assertFalse(payload["context_brake"]["disable_blocked"])

    def test_gateway_account_snapshot_quotes_and_order_preview_contracts(self):
        service = self._service()

        snapshot = WebShellService.get_gateway_account_snapshot(service)
        quotes = WebShellService.get_gateway_quotes(service, codes=["A005930"], mode="cache")
        preview = WebShellService.preview_gateway_order(
            service,
            side="BUY",
            code="A005930",
            qty=1,
            price_type="limit",
            limit_price=71000,
            idempotency_key="test-key",
        )
        submit = WebShellService.submit_gateway_order(service)

        self.assertTrue(snapshot["snapshot"]["financial_snapshot_ready"])
        self.assertTrue(snapshot["holdings_available"])
        self.assertTrue(snapshot["open_orders_available"])
        self.assertEqual(snapshot["holdings"][0]["code"], "005930")
        self.assertEqual(snapshot["open_orders"][0]["order_no"], "1")
        self.assertEqual(quotes["quotes"][0]["code"], "005930")
        self.assertFalse(quotes["quotes"][0]["price"])
        self.assertTrue(preview["accepted"])
        self.assertFalse(preview["submitted"])
        self.assertEqual(submit["status"], "NOT_IMPLEMENTED")

    def test_external_gateway_order_history_uses_explicit_history_only_snapshot_flags(self):
        client = _OrderHistoryRecordingExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.client = client

        payload = WebShellService.get_gateway_order_history(service, order_date="20260527")

        self.assertEqual(len(client.snapshot_requests), 1)
        self.assertFalse(client.snapshot_requests[0]["refresh"])
        self.assertFalse(client.snapshot_requests[0]["include_holdings"])
        self.assertFalse(client.snapshot_requests[0]["include_open_orders"])
        self.assertTrue(client.snapshot_requests[0]["include_order_history"])
        self.assertEqual(client.snapshot_requests[0]["order_date"], "20260527")
        self.assertTrue(payload["order_history_available"])
        self.assertEqual(payload["order_history_count"], 1)
        self.assertEqual(payload["order_history"][0]["order_no"], "history-1")
        self.assertEqual(payload["resolved_account_no"], "******9999")
        self.assertEqual(payload["order_history"][0]["account_no"], "******9999")
        self.assertEqual(
            payload["order_history"][0]["metadata"]["broker_reported_account_no"],
            "******9999",
        )
        self.assertEqual(payload["order_date"], "20260527")
        self.assertEqual(payload["sync_errors"], [])

    def test_external_gateway_order_history_preserves_disconnected_stale_payload(self):
        client = _DisconnectedOrderHistoryExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.client = client

        payload = WebShellService.get_gateway_order_history(service, order_date="20260527")

        self.assertEqual(len(client.snapshot_requests), 1)
        self.assertFalse(client.snapshot_requests[0]["refresh"])
        self.assertFalse(client.snapshot_requests[0]["include_holdings"])
        self.assertFalse(client.snapshot_requests[0]["include_open_orders"])
        self.assertTrue(client.snapshot_requests[0]["include_order_history"])
        self.assertTrue(payload["stale"])
        self.assertEqual(payload["sync_errors"], ["gateway_disconnected"])
        self.assertTrue(payload["order_history_available"])
        self.assertEqual(payload["order_history_count"], 1)
        self.assertEqual(payload["order_history"][0]["order_no"], "history-1")
        self.assertEqual(payload["source"], "external_session_gateway")

    def test_external_gateway_order_history_surfaces_snapshot_unavailable_when_disconnected_without_cache(self):
        client = _DisconnectedOrderHistoryUnavailableExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.client = client

        payload = WebShellService.get_gateway_order_history(service, order_date="20260527")

        self.assertEqual(len(client.snapshot_requests), 1)
        self.assertFalse(client.snapshot_requests[0]["refresh"])
        self.assertFalse(client.snapshot_requests[0]["include_holdings"])
        self.assertFalse(client.snapshot_requests[0]["include_open_orders"])
        self.assertTrue(client.snapshot_requests[0]["include_order_history"])
        self.assertTrue(payload["stale"])
        self.assertEqual(payload["sync_errors"], ["gateway_snapshot_unavailable"])
        self.assertFalse(payload["order_history_available"])
        self.assertEqual(payload["order_history_count"], 0)
        self.assertIsNone(payload["order_history"])
        self.assertEqual(payload["source"], "external_session_gateway")

    def test_external_gateway_order_history_preserves_mismatched_order_date_context(self):
        service = object.__new__(WebShellService)
        service.client = type("ExternalClient", (), {"external_session_gateway": True})()
        service._external_gateway_snapshot_response = lambda **_: {
            "ok": False,
            "generated_at": "2026-05-28T18:40:00+09:00",
            "connected": True,
            "error": "gateway_snapshot_unavailable",
            "reason": "Cached gateway snapshot order history belongs to a different order_date; refresh the requested order date first.",
            "requested_order_date": "20260528",
            "cached_order_history_date": "20260527",
            "order_history": None,
            "snapshot": None,
            "holdings": None,
            "open_orders": None,
        }

        payload = WebShellService.get_gateway_order_history(service, order_date="20260528")

        self.assertTrue(payload["stale"])
        self.assertEqual(payload["sync_errors"], ["gateway_snapshot_unavailable"])
        self.assertEqual(
            payload["reason"],
            "Cached gateway snapshot order history belongs to a different order_date; refresh the requested order date first.",
        )
        self.assertEqual(payload["requested_order_date"], "20260528")
        self.assertEqual(payload["cached_order_history_date"], "20260527")
        self.assertFalse(payload["order_history_available"])
        self.assertEqual(payload["order_history_count"], 0)
        self.assertIsNone(payload["order_history"])
        self.assertEqual(payload["source"], "external_session_gateway")

    def test_external_gateway_chejan_events_forwards_limit_and_returns_events(self):
        client = _ChejanEventsRecordingExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.client = client

        payload = WebShellService.get_gateway_chejan_events(service, limit=37)

        self.assertEqual(client.chejan_limits, [37])
        self.assertFalse(payload["stale"])
        self.assertTrue(payload["events_available"])
        self.assertEqual(payload["events_count"], 1)
        self.assertEqual(payload["events"][0]["order_no"], "chejan-1")
        self.assertEqual(payload["events"][0]["limit"], 37)
        self.assertEqual(payload["events"][0]["account_no"], "******9999")
        self.assertEqual(payload["events"][0]["metadata"]["resolved_account_no"], "******9999")
        self.assertEqual(payload["sync_errors"], [])
        self.assertEqual(payload["source"], "external_session_gateway")

    def test_external_gateway_chejan_events_surfaces_sync_errors_without_throwing(self):
        client = _ChejanEventsFailureExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.client = client

        payload = WebShellService.get_gateway_chejan_events(service, limit=37)

        self.assertTrue(payload["stale"])
        self.assertFalse(payload["events_available"])
        self.assertEqual(payload["events_count"], 0)
        self.assertIsNone(payload["events"])
        self.assertEqual(payload["sync_errors"], ["gateway_disconnected"])
        self.assertEqual(payload["source"], "external_session_gateway")

    def test_api_gateway_and_strategy_functions_wrap_service_payloads(self):
        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _FakeService()
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            self.assertTrue(_API_SERVER_MODULE.gateway_status()["data"]["connected"])
            self.assertTrue(_API_SERVER_MODULE.gateway_account_snapshot()["data"]["snapshot"]["financial_snapshot_ready"])
            history = _API_SERVER_MODULE.gateway_order_history(order_date="20260527")["data"]
            self.assertEqual(history["order_history"][0]["order_no"], "history-1")
            self.assertEqual(history["resolved_account_no"], "******9999")
            self.assertEqual(history["order_history"][0]["account_no"], "******9999")
            chejan = _API_SERVER_MODULE.gateway_chejan_events(
                _API_SERVER_MODULE._GatewayChejanEventsBody(limit=37)
            )["data"]
            self.assertEqual(chejan["events"][0]["order_no"], "chejan-1")
            self.assertEqual(
                chejan["events"][0]["metadata"]["requested_account_no"],
                "******9999",
            )
            self.assertEqual(
                _API_SERVER_MODULE.gateway_quotes(_API_SERVER_MODULE._GatewayQuotesBody(codes=["005930"]))["data"]["quotes"][0]["code"],
                "005930",
            )
            self.assertTrue(
                _API_SERVER_MODULE.gateway_order_preview(
                    _API_SERVER_MODULE._GatewayOrderBody(
                        side="BUY",
                        code="005930",
                        qty=1,
                        limit_price=71000,
                        idempotency_key="test-key",
                        account_no="0000009999",
                        gateway_session_id="gateway-session-1",
                    )
                )["data"]["accepted"]
            )
            self.assertEqual(fake_service.last_preview_payload["account_no"], "0000009999")
            self.assertEqual(fake_service.last_preview_payload["gateway_session_id"], "gateway-session-1")
            self.assertEqual(_API_SERVER_MODULE.strategy_health()["data"]["engine_state"], "STOPPED")
            self.assertTrue(_API_SERVER_MODULE.strategy_config()["data"]["context_brake"]["enabled"])
            body = _API_SERVER_MODULE._AutotradeContextBrakeBody(enabled=True, source="test")
            self.assertTrue(_API_SERVER_MODULE.strategy_context_brake(body)["data"]["context_brake_enabled"])
            with self.assertRaises(_API_SERVER_MODULE.ApiError):
                _API_SERVER_MODULE.gateway_order_submit(
                    _API_SERVER_MODULE._GatewayOrderBody(
                        side="BUY",
                        code="005930",
                        qty=1,
                        limit_price=71000,
                        idempotency_key="test-key",
                    )
                )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

    def test_api_gateway_order_history_preserves_snapshot_unavailable_disconnect_payload(self):
        class _DisconnectedOrderHistoryApiService(_FakeService):
            def get_gateway_order_history(self, **payload):
                self.api_calls.append("get_gateway_order_history")
                return {
                    "generated_at": "2026-05-28T15:49:00+09:00",
                    "order_date": payload.get("order_date") or "20260527",
                    "stale": True,
                    "sync_errors": ["gateway_snapshot_unavailable"],
                    "order_history_available": False,
                    "order_history_count": 0,
                    "order_history": None,
                    "source": "external_session_gateway",
                }

        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _DisconnectedOrderHistoryApiService()
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            payload = _API_SERVER_MODULE.gateway_order_history(order_date="20260527")["data"]
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertEqual(fake_service.api_calls, ["get_gateway_order_history"])
        self.assertEqual(payload["order_date"], "20260527")
        self.assertTrue(payload["stale"])
        self.assertEqual(payload["sync_errors"], ["gateway_snapshot_unavailable"])
        self.assertFalse(payload["order_history_available"])
        self.assertEqual(payload["order_history_count"], 0)
        self.assertIsNone(payload["order_history"])
        self.assertEqual(payload["source"], "external_session_gateway")

    def test_api_gateway_order_history_preserves_cached_disconnect_payload(self):
        class _DisconnectedCachedOrderHistoryApiService(_FakeService):
            def get_gateway_order_history(self, **payload):
                self.api_calls.append("get_gateway_order_history")
                return {
                    "generated_at": "2026-05-28T17:05:00+09:00",
                    "order_date": payload.get("order_date") or "20260527",
                    "stale": True,
                    "sync_errors": ["gateway_disconnected"],
                    "order_history_available": True,
                    "order_history_count": 1,
                    "order_history": [
                        {
                            "order_no": "history-1",
                            "code": "005930",
                            "order_date": payload.get("order_date") or "20260527",
                        }
                    ],
                    "source": "external_session_gateway",
                }

        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _DisconnectedCachedOrderHistoryApiService()
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            payload = _API_SERVER_MODULE.gateway_order_history(order_date="20260527")["data"]
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertEqual(fake_service.api_calls, ["get_gateway_order_history"])
        self.assertEqual(payload["order_date"], "20260527")
        self.assertTrue(payload["stale"])
        self.assertEqual(payload["sync_errors"], ["gateway_disconnected"])
        self.assertTrue(payload["order_history_available"])
        self.assertEqual(payload["order_history_count"], 1)
        self.assertEqual(payload["order_history"][0]["order_no"], "history-1")
        self.assertEqual(payload["source"], "external_session_gateway")

    def test_api_gateway_order_history_preserves_mismatched_order_date_context(self):
        class _MismatchedOrderHistoryApiService(_FakeService):
            def get_gateway_order_history(self, **payload):
                self.api_calls.append("get_gateway_order_history")
                return {
                    "generated_at": "2026-05-28T18:42:00+09:00",
                    "order_date": payload.get("order_date") or "20260528",
                    "stale": True,
                    "sync_errors": ["gateway_snapshot_unavailable"],
                    "reason": "Cached gateway snapshot order history belongs to a different order_date; refresh the requested order date first.",
                    "requested_order_date": payload.get("order_date") or "20260528",
                    "cached_order_history_date": "20260527",
                    "order_history_available": False,
                    "order_history_count": 0,
                    "order_history": None,
                    "source": "external_session_gateway",
                }

        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _MismatchedOrderHistoryApiService()
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            payload = _API_SERVER_MODULE.gateway_order_history(order_date="20260528")["data"]
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertEqual(fake_service.api_calls, ["get_gateway_order_history"])
        self.assertEqual(payload["order_date"], "20260528")
        self.assertTrue(payload["stale"])
        self.assertEqual(payload["sync_errors"], ["gateway_snapshot_unavailable"])
        self.assertEqual(
            payload["reason"],
            "Cached gateway snapshot order history belongs to a different order_date; refresh the requested order date first.",
        )
        self.assertEqual(payload["requested_order_date"], "20260528")
        self.assertEqual(payload["cached_order_history_date"], "20260527")
        self.assertFalse(payload["order_history_available"])
        self.assertEqual(payload["order_history_count"], 0)
        self.assertIsNone(payload["order_history"])
        self.assertEqual(payload["source"], "external_session_gateway")

    def test_api_external_gateway_account_control_functions_wrap_service_payloads(self):
        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _FakeService()
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            refresh = _API_SERVER_MODULE.gateway_account_snapshot_refresh()
            connect = _API_SERVER_MODULE.account_connect()
            prepare = _API_SERVER_MODULE.account_prepare()
            window = _API_SERVER_MODULE.account_show_account_window()
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertEqual(refresh["data"]["refresh_result"]["auth_status"], "ready")
        self.assertTrue(connect["data"]["login_requested"])
        self.assertTrue(prepare["data"]["prepare_requested"])
        self.assertEqual(prepare["data"]["prepare_steps"], ["connect", "refresh"])
        self.assertFalse(window["data"]["account_window_opened"])
        self.assertFalse(window["data"]["account_window_required"])
        self.assertIn("External Gateway owns the Kiwoom session", window["data"]["next_step"])
        self.assertEqual(
            fake_service.api_calls,
            [
                "refresh_gateway_account_snapshot",
                "connect_account_api",
                "prepare_account_session",
                "show_account_window",
            ],
        )

    def test_gateway_account_snapshot_does_not_invent_empty_holdings_when_unavailable(self):
        service = self._service()
        state = service.state_store.load()
        state["account_snapshot"].pop("holdings", None)
        state["account_snapshot"].pop("open_orders", None)
        service.state_store.save(state)

        snapshot = WebShellService.get_gateway_account_snapshot(service)

        self.assertFalse(snapshot["holdings_available"])
        self.assertFalse(snapshot["open_orders_available"])
        self.assertIsNone(snapshot["holdings"])
        self.assertIsNone(snapshot["open_orders"])

    def test_external_gateway_passive_snapshot_hides_order_history_contract(self):
        client = _PassiveSnapshotRecordingExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.client = client

        snapshot = WebShellService.get_gateway_account_snapshot(service)

        self.assertEqual(len(client.snapshot_requests), 1)
        self.assertFalse(client.snapshot_requests[0]["refresh"])
        self.assertFalse(client.snapshot_requests[0]["include_order_history"])
        self.assertEqual(snapshot["holdings"][0]["code"], "005930")
        self.assertEqual(snapshot["open_orders"][0]["order_no"], "1")
        self.assertEqual(snapshot["sync_errors"], [])

    def test_external_gateway_passive_snapshot_stays_stale_when_gateway_disconnects_after_cache(self):
        client = _DisconnectedCachedSnapshotExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.client = client

        snapshot = WebShellService.get_gateway_account_snapshot(service)

        self.assertTrue(snapshot["stale"])
        self.assertEqual(snapshot["sync_errors"], ["gateway_disconnected"])
        self.assertTrue(snapshot["holdings_available"])
        self.assertTrue(snapshot["open_orders_available"])
        self.assertEqual(snapshot["holdings"][0]["code"], "005930")
        self.assertEqual(snapshot["open_orders"][0]["order_no"], "1")

    def test_external_gateway_passive_snapshot_preserves_account_mismatch_context(self):
        service = object.__new__(WebShellService)
        service.client = type("ExternalClient", (), {"external_session_gateway": True})()
        service._external_gateway_snapshot_response = lambda **_: {
            "ok": False,
            "generated_at": "2026-05-28T10:00:00+09:00",
            "connected": True,
            "error": "gateway_snapshot_unavailable",
            "reason": "Cached gateway snapshot belongs to a different account; refresh the requested account first.",
            "requested_account_no": "0000002222",
            "cached_account_no": "0000001111",
            "snapshot": None,
            "holdings": None,
            "open_orders": None,
        }

        snapshot = WebShellService.get_gateway_account_snapshot(service)

        self.assertTrue(snapshot["stale"])
        self.assertEqual(snapshot["sync_errors"], ["gateway_snapshot_unavailable"])
        self.assertEqual(snapshot["reason"], "Cached gateway snapshot belongs to a different account; refresh the requested account first.")
        self.assertEqual(snapshot["requested_account_no"], "0000002222")
        self.assertEqual(snapshot["cached_account_no"], "0000001111")
        self.assertFalse(snapshot["holdings_available"])
        self.assertFalse(snapshot["open_orders_available"])

    def test_external_gateway_account_auth_status_preserves_account_mismatch_context(self):
        client = _LoginCapableExternalGatewayClient(connected=True)
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._load_account_credentials = lambda: ("0000002222", "1234", "runtime")
        service._external_gateway_snapshot_response = lambda **_: {
            "ok": False,
            "generated_at": "2026-05-28T10:00:00+09:00",
            "connected": True,
            "error": "gateway_snapshot_unavailable",
            "reason": "Cached gateway snapshot belongs to a different account; refresh the requested account first.",
            "requested_account_no": "0000002222",
            "cached_account_no": "0000001111",
            "snapshot": None,
            "holdings": None,
            "open_orders": None,
        }

        payload = WebShellService.get_account_auth_status(service)

        self.assertEqual(payload["last_error"], "gateway_snapshot_unavailable")
        self.assertEqual(payload["next_step"], "gateway_snapshot_unavailable")
        self.assertEqual(payload["reason"], "Cached gateway snapshot belongs to a different account; refresh the requested account first.")
        self.assertEqual(payload["requested_account_no"], "0000002222")
        self.assertEqual(payload["cached_account_no"], "0000001111")
        self.assertEqual(payload["source"], "external_session_gateway")

    def test_external_gateway_account_auth_status_uses_gateway_snapshot_without_login_side_effect(self):
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()

        payload = WebShellService.get_account_auth_status(service)

        self.assertEqual(payload["auth_status"], "ready")
        self.assertTrue(payload["financial_snapshot_ready"])
        self.assertEqual(payload["resolved_account_no"], "0000009999")
        self.assertEqual(client.actions, ["status", "account_snapshot"])
        self.assertEqual(payload["holdings_count"], 1)
        self.assertEqual(payload["open_orders_count"], 1)
        self.assertEqual(payload["account_pipeline"]["holdings_query"]["count"], 1)
        self.assertEqual(payload["account_pipeline"]["open_orders_query"]["count"], 1)

    def test_external_gateway_account_auth_status_sends_explicit_passive_snapshot_include_flags(self):
        client = _PassiveSnapshotRecordingExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()

        payload = WebShellService.get_account_auth_status(service)

        self.assertEqual(payload["auth_status"], "ready")
        self.assertEqual(len(client.snapshot_requests), 1)
        self.assertFalse(client.snapshot_requests[0]["refresh"])
        self.assertTrue(client.snapshot_requests[0]["include_holdings"])
        self.assertTrue(client.snapshot_requests[0]["include_open_orders"])
        self.assertFalse(client.snapshot_requests[0]["include_order_history"])

    def test_external_gateway_account_auth_status_uses_cached_snapshot_for_passive_probe(self):
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(
            {
                "account_snapshot": {
                    "generated_at": "2026-05-21T09:05:00+09:00",
                    "account_no": "0000009999",
                    "resolved_account_no": "0000009999",
                    **_complete_financial_snapshot(),
                    "financial_snapshot_ready": True,
                    "password_configured": True,
                    "holdings": [{"code": "005930", "qty": 1}],
                    "open_orders": [{"code": "005930", "order_no": "1"}],
                }
            }
        )
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()

        payload = WebShellService.get_account_auth_status(service)

        self.assertEqual(payload["auth_status"], "ready")
        self.assertTrue(payload["financial_snapshot_ready"])
        self.assertEqual(payload["resolved_account_no"], "0000009999")
        self.assertEqual(client.actions, ["status"])
        self.assertEqual(payload["holdings_count"], 1)
        self.assertEqual(payload["open_orders_count"], 1)
        self.assertEqual(payload["account_pipeline"]["holdings_query"]["count"], 1)
        self.assertEqual(payload["account_pipeline"]["open_orders_query"]["count"], 1)

    def test_external_gateway_partial_financial_snapshot_does_not_mark_ready(self):
        client = _PartialFinancialExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()

        payload = WebShellService.get_account_auth_status(service)

        self.assertEqual(payload["source"], "external_session_gateway")
        self.assertTrue(payload["connected"])
        self.assertEqual(payload["auth_status"], "connected")
        self.assertFalse(payload["financial_snapshot_ready"])
        self.assertIn("orderable_cash", payload["account_pipeline"]["cash_query"]["missing_fields"])
        self.assertEqual(payload["account_pipeline"]["cash_query"]["status"], "partial")
        self.assertEqual(payload["holdings_count"], 1)
        self.assertEqual(payload["open_orders_count"], 1)

    def test_external_gateway_account_auth_status_counts_only_working_open_orders(self):
        client = _MixedOrderStatusExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()

        payload = WebShellService.get_account_auth_status(service)

        self.assertEqual(payload["open_orders_count"], 1)
        self.assertEqual(payload["account_pipeline"]["open_orders_query"]["count"], 1)

    def test_external_gateway_account_auth_status_keeps_connected_when_snapshot_cache_missing(self):
        client = _ConnectedExternalGatewayNoSnapshotClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()

        payload = WebShellService.get_account_auth_status(service)

        self.assertTrue(payload["connected"])
        self.assertEqual(payload["auth_status"], "needs_password")
        self.assertEqual(payload["resolved_account_no"], "0000009999")
        self.assertFalse(payload["financial_snapshot_ready"])
        self.assertEqual(payload["last_error"], "gateway_snapshot_unavailable")
        self.assertEqual(payload["account_options"][0]["value"], "0000009999")

    def test_external_gateway_refresh_blocks_before_snapshot_when_account_not_selected(self):
        client = _ConnectedMultiAccountNoSnapshotClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._load_account_credentials = lambda: ("", "", "none")
        service._invalidate_account_auth_cache = lambda: setattr(service, "_account_auth_cache_payload", None)

        payload = WebShellService.refresh_account_overview(service)

        self.assertEqual(payload["source"], "external_session_gateway")
        self.assertTrue(payload["connected"])
        self.assertFalse(payload["financial_snapshot_ready"])
        self.assertIn("Choose the live account", payload["last_error"])
        self.assertEqual([action for action in client.actions if action == "account_snapshot_refresh"], [])
        self.assertEqual([option["value"] for option in payload["account_options"]], ["0000001111", "0000002222"])

    def test_external_gateway_runtime_credentials_configure_gateway_memory(self):
        client = _ConfigurableExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service.account_service = type("AccountServiceStub", (), {"account_no": "", "password": ""})()
        service._runtime_account_hint = ""
        service._runtime_account_password = ""
        service._runtime_credentials_updated_at = None
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()

        payload = WebShellService.set_runtime_account_credentials(
            service,
            account_hint="2222",
            password="1234",
        )

        self.assertTrue(payload["credentials_saved"])
        self.assertTrue(payload["gateway_credentials_configured"])
        self.assertEqual(client.last_request["action"], "configure_account")
        self.assertEqual(client.last_request["account_no"], "0000002222")
        self.assertEqual(payload["resolved_account_no"], "0000002222")
        self.assertTrue(payload["password_configured"])

    def test_external_gateway_runtime_credentials_skip_reconfigure_when_unchanged(self):
        client = _ConfigurableExternalGatewayClient()
        state = {
            "runtime_account_hint": "0000002222",
            "runtime_account_password": "1234",
            "account_snapshot": {
                "resolved_account_no": "0000002222",
                "account_no": "0000002222",
                "connected": False,
                "server_mode": "unknown",
                "auth_status": "disconnected",
                "password_configured": True,
            },
        }
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(state)
        service.client = client
        service.account_service = type("AccountServiceStub", (), {"account_no": "", "password": ""})()
        service._runtime_account_hint = "0000002222"
        service._runtime_account_password = "1234"
        service._runtime_credentials_updated_at = "2026-05-27T15:27:15+09:00"
        service._last_account_overview = None
        service._last_account_error = "gateway_disconnected"
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()

        payload = WebShellService.set_runtime_account_credentials(
            service,
            account_hint="2222",
            password="1234",
        )

        self.assertTrue(payload["credentials_saved"])
        self.assertTrue(payload["credentials_unchanged"])
        self.assertFalse(payload["gateway_credentials_configured"])
        self.assertEqual([action for action in client.actions if action == "configure_account"], [])

    def test_external_gateway_logout_clears_runtime_credentials_and_gateway_memory(self):
        client = _ConfigurableExternalGatewayClient()
        state = {
            "runtime_account_hint": "0000002222",
            "runtime_account_password": "1234",
            "runtime_credentials_updated_at": "2026-05-27T15:27:15+09:00",
            "account_snapshot": {
                "resolved_account_no": "0000002222",
                "account_no": "0000002222",
                "connected": True,
                "server_mode": "real",
                "auth_status": "ready",
                "password_configured": True,
                "financial_snapshot_ready": True,
            },
        }
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(state)
        service.client = client
        service.account_service = type("AccountServiceStub", (), {"account_no": "0000002222", "password": "1234"})()
        service._runtime_account_hint = "0000002222"
        service._runtime_account_password = "1234"
        service._runtime_credentials_updated_at = "2026-05-27T15:27:15+09:00"
        service._last_account_overview = {"connected": True, "resolved_account_no": "0000002222"}
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._stop_account_bundle_service = lambda: None

        payload = WebShellService.logout_account_session(service)

        self.assertTrue(payload["credentials_cleared"])
        self.assertEqual(client.last_request["action"], "disconnect")
        self.assertEqual(client.configured_account_no, "")
        self.assertFalse(client.password_configured)
        self.assertEqual(service._runtime_account_hint, "")
        self.assertEqual(service._runtime_account_password, "")
        self.assertIsNone(service.state_store.load()["runtime_account_hint"])
        self.assertIsNone(service.state_store.load()["runtime_account_password"])

    def test_external_gateway_account_auth_status_becomes_disconnected_after_logout(self):
        client = _ConfigurableExternalGatewayClient()
        state = {
            "runtime_account_hint": "0000002222",
            "runtime_account_password": "1234",
            "runtime_credentials_updated_at": "2026-05-27T15:27:15+09:00",
            "account_snapshot": {
                "resolved_account_no": "0000002222",
                "account_no": "0000002222",
                "connected": True,
                "server_mode": "real",
                "auth_status": "ready",
                "password_configured": True,
                "financial_snapshot_ready": True,
            },
        }
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(state)
        service.client = client
        service.account_service = type("AccountServiceStub", (), {"account_no": "0000002222", "password": "1234"})()
        service._runtime_account_hint = "0000002222"
        service._runtime_account_password = "1234"
        service._runtime_credentials_updated_at = "2026-05-27T15:27:15+09:00"
        service._last_account_overview = {"connected": True, "resolved_account_no": "0000002222"}
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._stop_account_bundle_service = lambda: None

        WebShellService.logout_account_session(service)
        payload = WebShellService.get_account_auth_status(service)

        self.assertEqual(payload["source"], "external_session_gateway")
        self.assertFalse(payload["connected"])
        self.assertEqual(payload["auth_status"], "disconnected")
        self.assertIsNone(payload["resolved_account_no"])
        self.assertFalse(payload["password_configured"])
        self.assertFalse(payload["financial_snapshot_ready"])

    def test_external_gateway_account_connect_uses_gateway_login_and_refresh(self):
        client = _LoginCapableExternalGatewayClient(connected=False)
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._load_account_credentials = lambda: ("0000009999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: setattr(service, "_account_auth_cache_payload", None)

        payload = WebShellService.connect_account_api(service)

        self.assertIn("login:90", client.actions)
        self.assertIn("account_snapshot_refresh", client.actions)
        self.assertEqual(payload["source"], "external_session_gateway")
        self.assertTrue(payload["login_requested"])
        self.assertTrue(payload["login_completed"])
        self.assertTrue(payload["primary_connected"])
        self.assertEqual(payload["auth_status"], "ready")
        self.assertEqual(payload["resolved_account_no"], "0000009999")

    def test_external_gateway_account_connect_status_probe_does_not_login_when_disabled(self):
        client = _LoginCapableExternalGatewayClient(connected=False)
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._load_account_credentials = lambda: ("0000009999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: setattr(service, "_account_auth_cache_payload", None)

        payload = WebShellService.connect_account_api(service, request_login_if_manual=False)

        self.assertNotIn("login:90", client.actions)
        self.assertNotIn("account_snapshot", client.actions)
        self.assertFalse(payload["login_requested"])
        self.assertFalse(payload["login_completed"])
        self.assertEqual(payload["auth_status"], "disconnected")

    def test_external_gateway_account_refresh_uses_gateway_snapshot_refresh(self):
        client = _LoginCapableExternalGatewayClient(connected=True)
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._load_account_credentials = lambda: ("0000009999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: setattr(service, "_account_auth_cache_payload", None)

        payload = WebShellService.refresh_account_overview(service)

        self.assertIn("account_snapshot_refresh", client.actions)
        self.assertEqual(payload["source"], "external_session_gateway")
        self.assertEqual(payload["auth_status"], "ready")
        self.assertTrue(payload["financial_snapshot_ready"])

    def test_external_gateway_real_backend_infers_live_server_when_mode_missing(self):
        client = _BackendRealExternalGatewayMissingServerModeClient(connected=True)
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"mode": "real"})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._load_account_credentials = lambda: ("0000009999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: setattr(service, "_account_auth_cache_payload", None)

        payload = WebShellService.get_account_auth_status(service)
        gateway_status = WebShellService.get_gateway_status(service)
        readiness = WebShellService._build_autotrade_readiness(
            service,
            target_mode="real",
            account_payload=payload,
            candidate_snapshot={"scanned_at": "2026-05-21T09:05:00+09:00"},
        )

        self.assertEqual(payload["server_mode"], "real")
        self.assertEqual(gateway_status["server_mode"], "real")
        self.assertNotIn("A live server session is required for real trading.", readiness["live_blockers"])

    def test_external_gateway_prepare_connects_and_marks_prepare_complete(self):
        client = _LoginCapableExternalGatewayClient(connected=False)
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._load_account_credentials = lambda: ("0000009999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: setattr(service, "_account_auth_cache_payload", None)
        service._maybe_sync_positions_from_live_account = lambda force=False: {
            "ok": True,
            "count": 1,
            "open_orders": 0,
        }

        payload = WebShellService.prepare_account_session(service)

        self.assertIn("login:90", client.actions)
        self.assertIn("account_snapshot_refresh", client.actions)
        self.assertTrue(payload["prepare_requested"])
        self.assertTrue(payload["prepare_completed"])
        self.assertEqual(payload["prepare_steps"], ["connect", "refresh"])
        self.assertEqual(payload["next_step"], "External Gateway account session is ready.")

    def test_external_gateway_account_window_does_not_use_legacy_helper(self):
        client = _LoginCapableExternalGatewayClient(connected=True)
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None
        service._last_account_error = None
        service._account_auth_cache_payload = None
        service._account_auth_cache_expires_at = 0
        service._account_refresh_worker = None
        service._account_refresh_result_payload = None
        service._account_refresh_started_at = None
        service._account_refresh_lock = threading.Lock()
        service._live_sync_lock = threading.Lock()
        service._load_account_credentials = lambda: ("0000009999", "1234", "runtime")
        service._invalidate_account_auth_cache = lambda: setattr(service, "_account_auth_cache_payload", None)
        service._request_account_bundle_action = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("external Gateway account window must not use legacy helper")
        )

        payload = WebShellService.show_account_window(service)

        self.assertFalse(payload["account_window_opened"])
        self.assertFalse(payload["account_window_required"])
        self.assertIn("External Gateway", payload["next_step"])
        self.assertNotIn("show_account_window", client.actions)

    def test_external_gateway_live_quote_request_preserves_source_per_symbol(self):
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None

        payload = WebShellService.get_gateway_quotes(service, codes=["A005930"], mode="live", require_live=True)

        self.assertEqual(payload["quotes"][0]["code"], "005930")
        self.assertEqual(payload["quotes"][0]["source"], "live")
        self.assertEqual(payload["quotes"][0]["price"], 71000)
        self.assertEqual(client.actions, ["quotes"])

    def test_external_gateway_disconnected_live_quote_request_preserves_non_live_payload(self):
        client = _DisconnectedExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None

        payload = WebShellService.get_gateway_quotes(service, codes=["A005930"], mode="live", require_live=True)

        self.assertEqual(payload["quotes"][0]["code"], "005930")
        self.assertEqual(payload["quotes"][0]["source"], "none")
        self.assertIsNone(payload["quotes"][0]["price"])
        self.assertEqual(payload["quotes"][0]["error"], "live_quote_required")
        self.assertEqual(payload["feed_status"], "DISCONNECTED")
        self.assertEqual(payload["source"], "external_session_gateway")
        self.assertEqual(client.actions, ["quotes"])

    def test_external_gateway_live_price_map_batches_codes_into_single_gateway_request(self):
        client = _BatchQuoteExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None

        payload, errors = WebShellService._get_live_price_map(service, ["A005930", "000660", "005930"])

        self.assertEqual(errors, [])
        self.assertEqual(payload["005930"], 70001.0)
        self.assertEqual(payload["000660"], 70002.0)
        self.assertEqual(client.actions, ["quotes"])
        self.assertEqual(client.last_request["codes"], ["005930", "000660"])

    def test_external_gateway_live_price_map_marks_missing_codes_from_batch_response(self):
        client = _PartialBatchQuoteExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service._last_account_overview = None

        payload, errors = WebShellService._get_live_price_map(service, ["005930", "000660"])

        self.assertEqual(payload["005930"], 70001.0)
        self.assertNotIn("000660", payload)
        self.assertIn({"code": "000660", "error": "missing_live_quote"}, errors)

    def test_external_gateway_order_preview_uses_gateway_hard_blocker_response(self):
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service.order_store = _OrderStore()

        payload = WebShellService.preview_gateway_order(
            service,
            side="BUY",
            code="005930",
            qty=1,
            price_type="limit",
            limit_price=71000,
            idempotency_key="key-1",
            account_no="0000009999",
            gateway_session_id="gateway-session-1",
        )

        self.assertFalse(payload["accepted"])
        self.assertIn("working order already exists", payload["blockers"])
        self.assertTrue(payload["capabilities"]["order_preview_hard_blockers"])
        self.assertEqual(client.actions, ["order_preview"])
        self.assertEqual(client.last_request["account_no"], "0000009999")
        self.assertEqual(client.last_request["gateway_session_id"], "gateway-session-1")
        self.assertEqual(payload["account_no"], "******9999")
        self.assertEqual(payload["metadata"]["requested_account_no"], "******9999")

    def test_external_gateway_order_preview_preserves_sellable_quantity_blocker(self):
        client = _SellableQuantityBlockedExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service.order_store = _OrderStore()

        payload = WebShellService.preview_gateway_order(
            service,
            side="SELL",
            code="005930",
            qty=2,
            price_type="limit",
            limit_price=71000,
            idempotency_key="key-sellable",
            account_no="0000009999",
            gateway_session_id="gateway-session-1",
        )

        self.assertFalse(payload["accepted"])
        self.assertFalse(payload["submitted"])
        self.assertEqual(payload["status"], "PREVIEW_BLOCKED")
        self.assertIn("sell quantity exceeds broker sellable quantity", payload["blockers"])
        self.assertEqual(payload["source"], "external_session_gateway")
        self.assertEqual(client.actions, ["order_preview"])
        self.assertEqual(client.last_request["side"], "SELL")
        self.assertEqual(client.last_request["qty"], 2)

    def test_external_gateway_live_order_submit_delegates_to_gateway(self):
        client = _LiveSubmitExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({})
        service.client = client
        service.order_store = _RecordingOperatorOrderStore()
        service.current_strategy_capital_policy = lambda **_: {
            "new_buys_allowed": True,
            "executable_cash_krw": 1_000_000.0,
        }

        payload = WebShellService.submit_gateway_order(
            service,
            side="BUY",
            code="005930",
            qty=1,
            price_type="limit",
            limit_price=71000,
            idempotency_key="key-1",
            account_no="0000009999",
            gateway_session_id="gateway-session-1",
            confirm_live=True,
        )

        self.assertTrue(payload["accepted"])
        self.assertTrue(payload["submitted"])
        self.assertEqual(payload["status"], "ACCEPTED")
        self.assertEqual(client.actions, ["order_submit"])
        self.assertTrue(client.last_request["confirm_live"])
        self.assertEqual(client.last_request["gateway_session_id"], "gateway-session-1")
        self.assertEqual(client.last_request["account_no"], "0000009999")
        self.assertEqual(payload["account_no"], "0000009999")
        self.assertEqual(payload["broker_response"]["account_no"], "0000009999")
        self.assertEqual(payload["broker_response"]["broker_reported_account_no"], "0000009999")

    def test_longterm_submit_keeps_exact_identity_in_store_without_exposing_it_in_result(self):
        from tempfile import TemporaryDirectory
        from domains.execution.entry_evidence import EntryEvidenceStore, build_evidence, evidence_path
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        order_store = _RecordingOperatorOrderStore()
        order_store.path = root / "cache/orders.json"
        evidence_store = EntryEvidenceStore(evidence_path(root))
        refs = evidence_store.bind_intent(evidence_store.record(build_evidence(
            {"code": "005930"}, owner="longterm", decision="buy")),
            "longterm-privacy-test")

        class _LongtermWebShell:
            def __init__(self):
                self.order_store = order_store
                self.client = type(
                    "_RestClientMarker",
                    (),
                    {"kiwoom_rest_execution_adapter": True},
                )()
                self.broker_client = _RecordingBrokerClient(
                    OrderResult(
                        ok=True,
                        order_id="0000123",
                        fill_price=0.0,
                        filled_qty=0,
                        reason="real_order_submitted",
                        status="SUBMITTED",
                        submitted_price=71_000.0,
                        fill_pending=True,
                        broker_response_code=0,
                        metadata={
                            "accepted": True,
                            "submitted": True,
                            "status": "SUBMITTED",
                            "account_no": "0000009999",
                            "order_qty": 2,
                            "ord_no": "0000123",
                        },
                    )
                )

            @staticmethod
            def _resolve_runtime_account_no():
                return "0000009999"

        longterm_web_shell = _LongtermWebShell()
        original = _API_SERVER_MODULE._get_web_shell_service
        _API_SERVER_MODULE._get_web_shell_service = lambda: longterm_web_shell
        try:
            result = _API_SERVER_MODULE._submit_longterm_engine_order(
                {
                    "action": "BUY",
                    "code": "005930",
                    "qty": 2,
                    "current_price": 71_000,
                    "scenario_id": "privacy-test",
                    "action_id": "longterm-privacy-test",
                    **refs,
                }
            )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertTrue(result["ok"])
        self.assertNotIn("account_no", result)
        self.assertEqual(order_store.added[0]["account_no"], "0000009999")
        self.assertEqual(order_store.added[0]["order_qty"], 2)
        self.assertEqual(order_store.added[0]["order_no"], "0000123")
        self.assertEqual(
            order_store.added[0]["metadata"]["gateway_payload"]["account_no"],
            "0000009999",
        )
        self.assertEqual(
            longterm_web_shell.broker_client.calls,
            [
                {
                    "code": "005930",
                    "qty": 2,
                    "price": 71_000.0,
                    "idempotency_key": "longterm-privacy-test",
                    "entry_context": refs,
                }
            ],
        )

    def test_longterm_non_rest_submit_preserves_gateway_reservation_path(self):
        from tempfile import TemporaryDirectory
        from domains.execution.entry_evidence import EntryEvidenceStore, build_evidence, evidence_path
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        order_store = _RecordingOperatorOrderStore()
        order_store.path = root / "cache/orders.json"
        evidence_store = EntryEvidenceStore(evidence_path(root))
        refs = evidence_store.bind_intent(evidence_store.record(build_evidence(
            {"code": "005930"}, owner="longterm", decision="buy")),
            "longterm-gateway-test")
        attached = []
        order_store.attach_entry_context = lambda key, context: attached.append((key, context))
        gateway_calls = []

        class _LongtermGatewayWebShell:
            def __init__(self):
                self.order_store = order_store
                self.client = type(
                    "_GatewayClientMarker",
                    (),
                    {"external_session_gateway": True},
                )()
                self.broker_client = _RecordingBrokerClient()

            @staticmethod
            def _resolve_runtime_account_no():
                return "0000009999"

            @staticmethod
            def submit_gateway_order(**payload):
                gateway_calls.append(dict(payload))
                return {
                    "accepted": True,
                    "submitted": True,
                    "status": "ACCEPTED",
                    "account_no": payload["account_no"],
                    "order_qty": payload["qty"],
                    "order_no": "0000456",
                    "local_reservation_persisted": True,
                    "source": "external_session_gateway",
                }

        longterm_web_shell = _LongtermGatewayWebShell()
        original = _API_SERVER_MODULE._get_web_shell_service
        _API_SERVER_MODULE._get_web_shell_service = lambda: longterm_web_shell
        try:
            result = _API_SERVER_MODULE._submit_longterm_engine_order(
                {
                    "action": "BUY",
                    "code": "005930",
                    "qty": 2,
                    "current_price": 71_000,
                    "scenario_id": "gateway-test",
                    "action_id": "longterm-gateway-test",
                    **refs,
                }
            )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertTrue(result["ok"])
        self.assertEqual(result["source"], "external_session_gateway")
        self.assertEqual(len(gateway_calls), 1)
        self.assertEqual(gateway_calls[0]["strategy_ref"], "longterm:gateway-test")
        self.assertEqual(gateway_calls[0]["idempotency_key"], "longterm-gateway-test")
        self.assertEqual(longterm_web_shell.broker_client.calls, [])
        self.assertEqual(order_store.added, [])
        self.assertEqual(attached, [("longterm-gateway-test", refs)])
        self.assertEqual(gateway_calls[0]["entry_context"], refs)

    def test_rest_operator_liquidation_submits_exact_full_position_market_sell(self):
        service = object.__new__(WebShellService)
        service.client = _RestExecutionClient()
        service.broker_client = _RecordingBrokerClient()
        service.position_service = _OperatorLiquidationPositionService(
            [{"code": "444490", "name": "WON 미국S&P500", "qty": 27, "sellable_qty": 27}]
        )
        service.order_store = _RecordingOperatorOrderStore()
        service._maybe_sync_positions_from_live_account = lambda force=False: {"ok": True}

        payload = WebShellService.submit_gateway_order(
            service,
            side="SELL",
            code="444490",
            qty=27,
            price_type="market",
            limit_price=None,
            idempotency_key="operator-20260811-original-sell-444490",
            strategy_ref="operator-liquidation",
            confirm_live=True,
        )

        self.assertTrue(payload["accepted"])
        self.assertTrue(payload["submitted"])
        self.assertEqual(payload["status"], "SUBMITTED")
        self.assertEqual(payload["code"], "444490")
        self.assertEqual(payload["qty"], 27)
        self.assertEqual(
            service.broker_client.calls,
            [
                {
                    "code": "444490",
                    "qty": 27,
                    "price": 0.0,
                    "hoga": "03",
                    "idempotency_key": "operator-20260811-original-sell-444490",
                }
            ],
        )
        self.assertEqual(len(service.order_store.added), 1)
        self.assertEqual(service.order_store.added[0]["action"], "SELL")
        self.assertEqual(service.order_store.added[0]["status"], "SUBMITTED")

    def test_rest_operator_liquidation_rejects_any_non_exact_sell_before_broker_call(self):
        cases = [
            {"side": "BUY", "qty": 27, "price_type": "market", "confirm_live": True},
            {"side": "SELL", "qty": 27, "price_type": "limit", "confirm_live": True},
            {"side": "SELL", "qty": 27, "price_type": "market", "confirm_live": False},
            {"side": "SELL", "qty": 26, "price_type": "market", "confirm_live": True},
        ]
        for case in cases:
            with self.subTest(case=case):
                service = object.__new__(WebShellService)
                service.client = _RestExecutionClient()
                service.broker_client = _RecordingBrokerClient()
                service.position_service = _OperatorLiquidationPositionService(
                    [{"code": "444490", "name": "WON 미국S&P500", "qty": 27, "sellable_qty": 27}]
                )
                service.order_store = _RecordingOperatorOrderStore()
                service._maybe_sync_positions_from_live_account = lambda force=False: {"ok": True}

                payload = WebShellService.submit_gateway_order(
                    service,
                    code="444490",
                    limit_price=None,
                    idempotency_key="operator-20260811-original-sell-444490",
                    strategy_ref="operator-liquidation",
                    **case,
                )

                self.assertFalse(payload["accepted"])
                self.assertFalse(payload["submitted"])
                self.assertEqual(payload["status"], "PREVIEW_BLOCKED")
                self.assertEqual(service.broker_client.calls, [])
                self.assertEqual(service.order_store.added, [])

    def test_rest_operator_liquidation_rejects_existing_working_sell(self):
        service = object.__new__(WebShellService)
        service.client = _RestExecutionClient()
        service.broker_client = _RecordingBrokerClient()
        service.position_service = _OperatorLiquidationPositionService(
            [{"code": "444490", "name": "WON 미국S&P500", "qty": 27, "sellable_qty": 27}]
        )
        service.order_store = _RecordingOperatorOrderStore(working=True)
        service._maybe_sync_positions_from_live_account = lambda force=False: {"ok": True}

        payload = WebShellService.submit_gateway_order(
            service,
            side="SELL",
            code="444490",
            qty=27,
            price_type="market",
            limit_price=None,
            idempotency_key="operator-20260811-original-sell-444490",
            strategy_ref="operator-liquidation",
            confirm_live=True,
        )

        self.assertFalse(payload["accepted"])
        self.assertTrue(
            any("working sell order already exists" in blocker for blocker in payload["blockers"])
        )
        self.assertEqual(service.broker_client.calls, [])

    def test_rest_operator_liquidation_broker_rejection_is_not_recorded_as_pending(self):
        service = object.__new__(WebShellService)
        service.client = _RestExecutionClient()
        service.broker_client = _RecordingBrokerClient(
            OrderResult(
                ok=False,
                order_id="",
                fill_price=0.0,
                filled_qty=0,
                reason="broker rejected the sell",
                status="REJECTED",
                fill_pending=False,
            )
        )
        service.position_service = _OperatorLiquidationPositionService(
            [{"code": "444490", "name": "WON 미국S&P500", "qty": 27, "sellable_qty": 27}]
        )
        service.order_store = _RecordingOperatorOrderStore()
        service._maybe_sync_positions_from_live_account = lambda force=False: {"ok": True}

        payload = WebShellService.submit_gateway_order(
            service,
            side="SELL",
            code="444490",
            qty=27,
            price_type="market",
            limit_price=None,
            idempotency_key="operator-20260811-original-sell-444490",
            strategy_ref="operator-liquidation",
            confirm_live=True,
        )

        self.assertFalse(payload["accepted"])
        self.assertFalse(payload["submitted"])
        self.assertEqual(payload["status"], "REJECTED")
        self.assertEqual(service.order_store.added, [])

    def test_rest_operator_liquidation_ambiguous_submit_is_recorded_once_as_pending(self):
        service = object.__new__(WebShellService)
        service.client = _RestExecutionClient()
        service.broker_client = _RecordingBrokerClient(
            OrderResult(
                ok=False,
                order_id="operator-20260811-original-sell-444490",
                fill_price=0.0,
                filled_qty=0,
                reason="broker reconciliation required",
                status="RECONCILIATION_REQUIRED",
                fill_pending=True,
                metadata={"idempotency_key": "operator-20260811-original-sell-444490"},
            )
        )
        service.position_service = _OperatorLiquidationPositionService(
            [{"code": "444490", "name": "WON 미국S&P500", "qty": 27, "sellable_qty": 27}]
        )
        service.order_store = _RecordingOperatorOrderStore()
        service._maybe_sync_positions_from_live_account = lambda force=False: {"ok": True}

        payload = WebShellService.submit_gateway_order(
            service,
            side="SELL",
            code="444490",
            qty=27,
            price_type="market",
            limit_price=None,
            idempotency_key="operator-20260811-original-sell-444490",
            strategy_ref="operator-liquidation",
            confirm_live=True,
        )

        self.assertFalse(payload["accepted"])
        self.assertTrue(payload["submitted"])
        self.assertEqual(payload["status"], "RECONCILIATION_REQUIRED")
        self.assertEqual(len(service.order_store.added), 1)
        self.assertTrue(service.order_store.added[0]["fill_pending"])

    def test_api_gateway_order_submit_wraps_accepted_gateway_payload(self):
        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _FakeService()
        fake_service.submit_gateway_order = lambda **payload: {
            "accepted": True,
            "submitted": True,
            "status": "ACCEPTED",
            "idempotency_key": payload["idempotency_key"],
        }
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            response = _API_SERVER_MODULE.gateway_order_submit(
                _API_SERVER_MODULE._GatewayOrderBody(
                    side="BUY",
                    code="005930",
                    qty=1,
                    limit_price=71000,
                    idempotency_key="key-1",
                    account_no="0000009999",
                    gateway_session_id="gateway-session-1",
                    confirm_live=True,
                )
            )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertTrue(response["ok"])
        self.assertEqual(response["data"]["status"], "ACCEPTED")

    def test_api_gateway_order_submit_error_preserves_gateway_blockers(self):
        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _FakeService()
        fake_service.submit_gateway_order = lambda **payload: {
            "accepted": False,
            "submitted": False,
            "status": "LIVE_SUBMIT_BLOCKED",
            "blockers": ["active gateway order intent already exists"],
        }
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            with self.assertRaises(_API_SERVER_MODULE.ApiError) as ctx:
                _API_SERVER_MODULE.gateway_order_submit(
                    _API_SERVER_MODULE._GatewayOrderBody(
                        side="BUY",
                        code="005930",
                        qty=1,
                        limit_price=71000,
                        idempotency_key="key-2",
                        account_no="0000009999",
                        gateway_session_id="gateway-session-1",
                        confirm_live=True,
                    )
                )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertEqual(ctx.exception.error, "LIVE_SUBMIT_BLOCKED")
        self.assertIn("active gateway order intent already exists", ctx.exception.message)

    def test_api_gateway_order_submit_rejects_terminal_rejected_even_if_submitted_flag_is_true(self):
        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _FakeService()
        fake_service.submit_gateway_order = lambda **payload: {
            "accepted": False,
            "submitted": True,
            "status": "REJECTED",
            "reason": "Kiwoom order rejected (ret_code=-308).",
        }
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            with self.assertRaises(_API_SERVER_MODULE.ApiError) as ctx:
                _API_SERVER_MODULE.gateway_order_submit(
                    _API_SERVER_MODULE._GatewayOrderBody(
                        side="BUY",
                        code="005930",
                        qty=1,
                        limit_price=71000,
                        idempotency_key="key-3",
                        account_no="0000009999",
                        gateway_session_id="gateway-session-1",
                        confirm_live=True,
                    )
                )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertEqual(ctx.exception.error, "REJECTED")
        self.assertIn("ret_code=-308", ctx.exception.message)

    def test_api_gateway_order_submit_accepts_reconciliation_required_payload(self):
        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _FakeService()
        fake_service.submit_gateway_order = lambda **payload: {
            "accepted": False,
            "submitted": True,
            "status": "RECONCILIATION_REQUIRED",
            "reason": "broker response timed out after submit",
            "idempotency_key": payload["idempotency_key"],
            "request_id": "request-timeout-1",
            "account_no": payload["account_no"],
            "metadata": {
                "broker_reported_account_no": payload["account_no"],
            },
        }
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            response = _API_SERVER_MODULE.gateway_order_submit(
                _API_SERVER_MODULE._GatewayOrderBody(
                    side="BUY",
                    code="005930",
                    qty=1,
                    limit_price=71000,
                    idempotency_key="key-timeout-1",
                    account_no="0000009999",
                    gateway_session_id="gateway-session-1",
                    confirm_live=True,
                )
            )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertTrue(response["ok"])
        self.assertEqual(response["data"]["status"], "RECONCILIATION_REQUIRED")
        self.assertTrue(response["data"]["submitted"])
        self.assertEqual(response["data"]["reason"], "broker response timed out after submit")
        self.assertEqual(response["data"]["idempotency_key"], "key-timeout-1")
        self.assertEqual(response["data"]["account_no"], "******9999")
        self.assertEqual(
            response["data"]["metadata"]["broker_reported_account_no"],
            "******9999",
        )

    def test_api_gateway_order_preview_preserves_sellable_quantity_blocker_payload(self):
        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _FakeService()
        fake_service.preview_gateway_order = lambda **payload: {
            "accepted": False,
            "submitted": False,
            "status": "PREVIEW_BLOCKED",
            "blockers": ["sell quantity exceeds broker sellable quantity"],
            "code": payload["code"],
            "account_no": payload["account_no"],
            "gateway_session_id": payload["gateway_session_id"],
        }
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            response = _API_SERVER_MODULE.gateway_order_preview(
                _API_SERVER_MODULE._GatewayOrderBody(
                    side="SELL",
                    code="005930",
                    qty=2,
                    limit_price=71000,
                    idempotency_key="key-sellable-api",
                    account_no="0000009999",
                    gateway_session_id="gateway-session-1",
                )
            )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertTrue(response["ok"])
        self.assertFalse(response["data"]["accepted"])
        self.assertEqual(response["data"]["status"], "PREVIEW_BLOCKED")
        self.assertIn("sell quantity exceeds broker sellable quantity", response["data"]["blockers"])
        self.assertEqual(response["data"]["account_no"], "******9999")
        self.assertEqual(response["data"]["gateway_session_id"], "gateway-session-1")

    def test_api_gateway_order_submit_accepts_terminal_cancel_reconciliation_payload(self):
        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _FakeService()
        fake_service.submit_gateway_order = lambda **payload: {
            "accepted": False,
            "submitted": False,
            "status": "FILLED",
            "reason": "original order already filled before cancel completed",
            "request_id": "cancel-request-4",
        }
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            response = _API_SERVER_MODULE.gateway_order_submit(
                _API_SERVER_MODULE._GatewayOrderBody(
                    side="SELL",
                    code="005930",
                    qty=1,
                    limit_price=71000,
                    idempotency_key="key-4",
                    account_no="0000009999",
                    gateway_session_id="gateway-session-1",
                    confirm_live=True,
                )
            )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertTrue(response["ok"])
        self.assertEqual(response["data"]["status"], "FILLED")
        self.assertFalse(response["data"]["submitted"])

    def test_api_gateway_order_submit_accepts_canceled_terminal_cancel_reconciliation_payload(self):
        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _FakeService()
        fake_service.submit_gateway_order = lambda **payload: {
            "accepted": False,
            "submitted": False,
            "status": "CANCELED",
            "reason": "original order already cancelled before duplicate cancel completed",
            "request_id": "cancel-request-5",
        }
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            response = _API_SERVER_MODULE.gateway_order_submit(
                _API_SERVER_MODULE._GatewayOrderBody(
                    side="SELL",
                    code="005930",
                    qty=1,
                    limit_price=71000,
                    idempotency_key="key-5",
                    account_no="0000009999",
                    gateway_session_id="gateway-session-1",
                    confirm_live=True,
                )
            )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertTrue(response["ok"])
        self.assertEqual(response["data"]["status"], "CANCELED")
        self.assertFalse(response["data"]["submitted"])

    def test_api_autotrade_cancel_live_orders_preserves_terminal_reconciliation_payload(self):
        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _FakeService()
        fake_service.cancel_live_working_orders = lambda **payload: {
            "ok": True,
            "requested_at": "2026-05-27T00:10:00+09:00",
            "reason": payload["reason"],
            "actions": [
                {
                    "action": "CANCEL_TERMINAL",
                    "code": "005930",
                    "order_no": "1",
                    "status": "FILLED",
                    "reconciliation_source": "chejan_events",
                    "reason": "original order already filled before cancel completed",
                    "ok": True,
                }
            ],
            "cancel_submitted_count": 0,
            "cancel_skipped_count": 0,
            "cancel_terminal_count": 1,
            "cancel_rejected_count": 0,
            "working_live_orders_count": 0,
        }
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            response = _API_SERVER_MODULE.autotrade_cancel_live_orders(
                _API_SERVER_MODULE._AutotradeCancelLiveOrdersBody(
                    confirm_live=True,
                    reason="operator_cancel",
                )
            )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertTrue(response["ok"])
        self.assertEqual(response["data"]["cancel_terminal_count"], 1)
        self.assertEqual(response["data"]["cancel_submitted_count"], 0)
        self.assertEqual(response["data"]["actions"][0]["action"], "CANCEL_TERMINAL")
        self.assertEqual(response["data"]["actions"][0]["status"], "FILLED")
        self.assertEqual(response["data"]["actions"][0]["reconciliation_source"], "chejan_events")

    def test_api_autotrade_new_buys_pause_forwards_operator_brake_payload(self):
        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _FakeService()
        calls = []

        def _set_new_buys_paused(**payload):
            calls.append(dict(payload))
            return {
                "new_buys_paused": bool(payload["enabled"]),
                "sell_only": bool(payload["enabled"]),
                "new_buys_paused_reason": payload["reason"],
                "new_buys_paused_updated_by": payload["source"],
            }

        fake_service.set_new_buys_paused = _set_new_buys_paused
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            response = _API_SERVER_MODULE.autotrade_new_buys_pause(
                _API_SERVER_MODULE._AutotradeNewBuysPauseBody(
                    enabled=True,
                    reason="operator_risk_exit",
                    source="discord_autotrade_ops",
                )
            )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertTrue(response["ok"])
        self.assertEqual(
            calls,
            [
                {
                    "enabled": True,
                    "reason": "operator_risk_exit",
                    "source": "discord_autotrade_ops",
                }
            ],
        )
        self.assertTrue(response["data"]["new_buys_paused"])
        self.assertTrue(response["data"]["sell_only"])
        self.assertEqual(response["data"]["new_buys_paused_reason"], "operator_risk_exit")

    def test_api_autotrade_cancel_live_orders_preserves_terminal_cancelled_reconciliation_payload(self):
        original = _API_SERVER_MODULE._get_web_shell_service
        fake_service = _FakeService()
        fake_service.cancel_live_working_orders = lambda **payload: {
            "ok": True,
            "requested_at": "2026-05-28T10:40:00+09:00",
            "reason": payload["reason"],
            "actions": [
                {
                    "action": "CANCEL_TERMINAL",
                    "code": "005930",
                    "order_no": "1",
                    "status": "CANCELLED",
                    "reconciliation_source": "chejan_events",
                    "reason": "original order already cancelled before cancel completed",
                    "ok": True,
                }
            ],
            "cancel_submitted_count": 0,
            "cancel_skipped_count": 0,
            "cancel_terminal_count": 1,
            "cancel_rejected_count": 0,
            "working_live_orders_count": 0,
        }
        _API_SERVER_MODULE._get_web_shell_service = lambda: fake_service
        try:
            response = _API_SERVER_MODULE.autotrade_cancel_live_orders(
                _API_SERVER_MODULE._AutotradeCancelLiveOrdersBody(
                    confirm_live=True,
                    reason="operator_cancel",
                )
            )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertTrue(response["ok"])
        self.assertEqual(response["data"]["cancel_terminal_count"], 1)
        self.assertEqual(response["data"]["cancel_submitted_count"], 0)
        self.assertEqual(response["data"]["actions"][0]["action"], "CANCEL_TERMINAL")
        self.assertEqual(response["data"]["actions"][0]["status"], "CANCELLED")
        self.assertEqual(response["data"]["actions"][0]["reconciliation_source"], "chejan_events")

    def test_api_autotrade_cancel_live_orders_preserves_duplicate_cancel_blocking_counts(self):
        original = _API_SERVER_MODULE._get_web_shell_service
        client = _ExternalGatewayClient()
        execution_service = _AlreadyRequestedCancelExecutionService()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"mode": "real"})
        service.client = client
        service.order_store = _PendingOrderStore()
        service.execution_service = execution_service
        service._save_state_patch = lambda **_: None
        _API_SERVER_MODULE._get_web_shell_service = lambda: service
        try:
            response = _API_SERVER_MODULE.autotrade_cancel_live_orders(
                _API_SERVER_MODULE._AutotradeCancelLiveOrdersBody(
                    confirm_live=True,
                    reason="operator_cancel",
                )
            )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertTrue(response["ok"])
        self.assertEqual(response["data"]["cancel_submitted_count"], 0)
        self.assertEqual(response["data"]["cancel_terminal_count"], 0)
        self.assertEqual(response["data"]["cancel_rejected_count"], 0)
        self.assertEqual(response["data"]["cancel_already_requested_count"], 1)
        self.assertEqual(response["data"]["actions"][0]["action"], "CANCEL_ALREADY_REQUESTED")
        self.assertEqual(execution_service.calls, [{"reason": "operator_cancel", "code": None, "side": None}])

    def test_api_autotrade_cancel_live_orders_preserves_rejected_cancel_counts(self):
        original = _API_SERVER_MODULE._get_web_shell_service
        client = _ExternalGatewayClient()
        execution_service = _RejectedCancelExecutionService()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"mode": "real"})
        service.client = client
        service.order_store = _PendingOrderStore()
        service.execution_service = execution_service
        service._save_state_patch = lambda **_: None
        _API_SERVER_MODULE._get_web_shell_service = lambda: service
        try:
            response = _API_SERVER_MODULE.autotrade_cancel_live_orders(
                _API_SERVER_MODULE._AutotradeCancelLiveOrdersBody(
                    confirm_live=True,
                    reason="operator_cancel",
                )
            )
        finally:
            _API_SERVER_MODULE._get_web_shell_service = original

        self.assertTrue(response["ok"])
        self.assertEqual(response["data"]["cancel_submitted_count"], 0)
        self.assertEqual(response["data"]["cancel_terminal_count"], 0)
        self.assertEqual(response["data"]["cancel_already_requested_count"], 0)
        self.assertEqual(response["data"]["cancel_rejected_count"], 1)
        self.assertEqual(response["data"]["actions"][0]["action"], "CANCEL_REJECTED")
        self.assertEqual(execution_service.calls, [{"reason": "operator_cancel", "code": None, "side": None}])

    def test_external_gateway_status_marks_owner_and_api_restart_safety(self):
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"engine_state": "STOPPED", "mode": "paper"})
        service.client = client
        service._last_account_overview = None

        payload = WebShellService.get_gateway_status(service)

        self.assertEqual(payload["gateway_owner"], "external")
        self.assertTrue(payload["api_strategy_restart_safe"])
        self.assertFalse(payload["gateway_restart_safe"])

    def test_external_gateway_status_preserves_gateway_snapshot_timestamp(self):
        client = _ExternalGatewayClient()

        def backend_status_with_snapshot_time():
            payload = client.__class__.backend_status(client)
            payload["last_account_snapshot_at"] = "2026-05-21T09:05:00+09:00"
            return payload

        client.backend_status = backend_status_with_snapshot_time
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"engine_state": "STOPPED", "mode": "paper"})
        service.client = client
        service._last_account_overview = None

        payload = WebShellService.get_gateway_status(service)

        self.assertEqual(payload["last_account_sync_at"], "2026-05-21T09:05:00+09:00")

    def test_external_gateway_status_preserves_read_only_gateway_capabilities(self):
        client = _ExternalGatewayClient()

        def backend_status_with_read_capabilities():
            payload = client.__class__.backend_status(client)
            payload["capabilities"] = dict(payload.get("capabilities") or {})
            payload["capabilities"]["daily_bars"] = True
            payload["capabilities"]["chejan_events"] = True
            return payload

        client.backend_status = backend_status_with_read_capabilities
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"engine_state": "STOPPED", "mode": "paper"})
        service.client = client
        service._last_account_overview = None

        payload = WebShellService.get_gateway_status(service)

        self.assertTrue(payload["capabilities"]["daily_bars"])
        self.assertTrue(payload["capabilities"]["chejan_events"])

    def test_real_readiness_blocks_external_gateway_without_live_order_submit(self):
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(
            {
                "engine_state": "STOPPED",
                "mode": "real",
                "last_live_sync_status": "OK",
                "last_live_sync_at": _WEB_SHELL_SERVICE_MODULE._now_iso(),
            }
        )
        service.client = client
        service._last_account_overview = None

        readiness = WebShellService._build_autotrade_readiness(
            service,
            target_mode="real",
            account_payload={
                "backend": "real",
                "connected": True,
                "primary_connected": True,
                "server_mode": "real",
                "resolved_account_no": "0000009999",
                "password_configured": True,
                "auth_status": "ready",
                "financial_snapshot_ready": True,
            },
            candidate_snapshot={"scanned_at": _WEB_SHELL_SERVICE_MODULE._now_iso()},
        )

        self.assertFalse(readiness["live_ready"])
        self.assertIn("External Kiwoom Gateway live order submission is not enabled.", readiness["live_blockers"])

    def test_real_start_external_gateway_does_not_fall_back_to_legacy_prepare(self):
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"engine_state": "STOPPED", "mode": "real"})
        service.client = client
        service.position_service = _EmptyPositionService()
        service.order_store = _PendingOrderStore()
        service._last_account_overview = None
        service._buy_window_status = lambda: (True, "")

        with self.assertRaisesRegex(RuntimeError, "External Kiwoom Gateway live order submission is not enabled"):
            WebShellService.start_autotrade(service, mode="real", confirm_live=True)

    def test_external_gateway_real_state_enables_live_cancel_visibility(self):
        now = _WEB_SHELL_SERVICE_MODULE._now_iso()
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(
            {
                "engine_state": "STOPPED",
                "mode": "real",
                "last_live_sync_status": "OK",
                "last_live_sync_at": now,
            }
        )
        service.client = client
        service.position_service = _EmptyPositionService()
        service.order_store = _PendingOrderStore()
        service.execution_service = _ExecutionService()
        service._last_account_overview = None
        service._start_scan_refresh_lock = threading.Lock()
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": now,
            "scanned_at": now,
            "candidate_count": 0,
            "candidates": [],
        }
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "primary_connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        payload = WebShellService.get_autotrade_state(service)

        self.assertEqual(payload["working_live_orders_count"], 1)
        self.assertTrue(payload["cancel_live_orders_available"])
        self.assertTrue(payload["controls"]["cancel_live_orders"]["enabled"])
        self.assertIsNone(payload["cancel_live_orders_reason"])

    def test_real_state_splits_manual_watch_positions_from_auto_managed_missing_risk(self):
        now = _WEB_SHELL_SERVICE_MODULE._now_iso()
        client = _ExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(
            {
                "engine_state": "STOPPED",
                "mode": "real",
                "last_live_sync_status": "OK",
                "last_live_sync_at": now,
            }
        )
        service.client = client
        service.position_service = type(
            "PositionServiceStub",
            (),
            {
                "list_positions": lambda _self: [
                    {
                        "code": "108320",
                        "name": "LX세미콘",
                        "qty": 1,
                        "status": "OPEN",
                        "group_key": "semiconductor",
                        "stop_loss": None,
                        "target_1": None,
                        "target_2": None,
                    },
                    {
                        "code": "217270",
                        "name": "넵튠",
                        "qty": 1,
                        "status": "OPEN",
                        "group_key": "",
                        "stop_loss": None,
                        "target_1": None,
                        "target_2": None,
                    },
                ]
            },
        )()
        service.order_store = type(
            "OrderStoreStub",
            (),
            {
                "list_pending": lambda _self, limit=200: [],
                "realized_pnl_today": lambda _self: 0.0,
            },
        )()
        service.execution_service = _ExecutionService()
        service._last_account_overview = None
        service._start_scan_refresh_lock = threading.Lock()
        service._buy_window_status = lambda: (True, "")
        service._load_candidate_snapshot = lambda limit=100, force=False: {
            "built_at": now,
            "scanned_at": now,
            "candidate_count": 0,
            "candidates": [],
        }
        service.get_account_auth_status = lambda: {
            "backend": "real",
            "connected": True,
            "primary_connected": True,
            "server_mode": "real",
            "resolved_account_no": "0000009999",
            "password_configured": True,
            "auth_status": "ready",
            "financial_snapshot_ready": True,
        }

        payload = WebShellService.get_autotrade_state(service)

        protective = payload["protective_order_status"]
        self.assertEqual(protective["positions_missing_risk_levels"], 2)
        self.assertEqual(protective["auto_managed_positions_missing_risk_levels"], 1)
        self.assertEqual(protective["manual_watch_positions_missing_risk_levels"], 1)
        self.assertEqual(protective["auto_managed_missing_risk_positions"], ["108320(LX세미콘)"])
        self.assertEqual(protective["manual_watch_missing_risk_positions"], ["217270(넵튠)"])

    def test_external_gateway_cancel_api_delegates_to_execution_service_gateway_client_path(self):
        client = _ExternalGatewayClient()
        execution_service = _RecordingCancelExecutionService()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"mode": "real"})
        service.client = client
        service.order_store = _PendingOrderStore()
        service.execution_service = execution_service

        payload = WebShellService.cancel_live_working_orders(service, confirm_live=True, reason="operator_cancel")

        self.assertEqual(payload["cancel_submitted_count"], 1)
        self.assertEqual(execution_service.calls, [{"reason": "operator_cancel", "code": None, "side": None}])

    def test_external_gateway_cancel_api_preserves_terminal_reconciliation_counts(self):
        client = _ExternalGatewayClient()
        execution_service = _TerminalReplayCancelExecutionService()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"mode": "real"})
        service.client = client
        service.order_store = _PendingOrderStore()
        service.execution_service = execution_service

        payload = WebShellService.cancel_live_working_orders(service, confirm_live=True, reason="operator_cancel")

        self.assertEqual(payload["cancel_submitted_count"], 0)
        self.assertEqual(payload["cancel_terminal_count"], 1)
        self.assertEqual(payload["cancel_rejected_count"], 0)
        self.assertEqual(payload["actions"][0]["action"], "CANCEL_TERMINAL")
        self.assertEqual(payload["actions"][0]["status"], "FILLED")
        self.assertEqual(payload["actions"][0]["reconciliation_source"], "chejan_events")
        self.assertEqual(execution_service.calls, [{"reason": "operator_cancel", "code": None, "side": None}])

    def test_external_gateway_cancel_api_preserves_terminal_cancelled_reconciliation_counts(self):
        client = _ExternalGatewayClient()
        execution_service = _CancelledTerminalReplayCancelExecutionService()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"mode": "real"})
        service.client = client
        service.order_store = _PendingOrderStore()
        service.execution_service = execution_service

        payload = WebShellService.cancel_live_working_orders(service, confirm_live=True, reason="operator_cancel")

        self.assertEqual(payload["cancel_submitted_count"], 0)
        self.assertEqual(payload["cancel_terminal_count"], 1)
        self.assertEqual(payload["cancel_rejected_count"], 0)
        self.assertEqual(payload["actions"][0]["action"], "CANCEL_TERMINAL")
        self.assertEqual(payload["actions"][0]["status"], "CANCELLED")
        self.assertEqual(payload["actions"][0]["reconciliation_source"], "chejan_events")
        self.assertEqual(execution_service.calls, [{"reason": "operator_cancel", "code": None, "side": None}])

    def test_external_gateway_cancel_api_preserves_duplicate_cancel_blocking_counts(self):
        client = _ExternalGatewayClient()
        execution_service = _AlreadyRequestedCancelExecutionService()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore({"mode": "real"})
        service.client = client
        service.order_store = _PendingOrderStore()
        service.execution_service = execution_service

        payload = WebShellService.cancel_live_working_orders(service, confirm_live=True, reason="operator_cancel")

        self.assertEqual(payload["cancel_submitted_count"], 0)
        self.assertEqual(payload["cancel_terminal_count"], 0)
        self.assertEqual(payload["cancel_rejected_count"], 0)
        self.assertEqual(payload["cancel_already_requested_count"], 1)
        self.assertEqual(payload["actions"][0]["action"], "CANCEL_ALREADY_REQUESTED")
        self.assertEqual(execution_service.calls, [{"reason": "operator_cancel", "code": None, "side": None}])

    def test_external_gateway_disconnected_status_does_not_borrow_cached_account_readiness(self):
        client = _DisconnectedExternalGatewayClient()
        service = object.__new__(WebShellService)
        service.state_store = _StateStore(
            {
                "engine_state": "STOPPED",
                "mode": "real",
                "account_snapshot": {
                    "resolved_account_no": "0000009999",
                    "password_configured": True,
                    "financial_snapshot_ready": True,
                },
            }
        )
        service.client = client
        service._last_account_overview = None

        payload = WebShellService.get_gateway_status(service)

        self.assertFalse(payload["connected"])
        self.assertFalse(payload["account_resolved"])
        self.assertIsNone(payload["resolved_account_no"])
        self.assertFalse(payload["password_configured"])
        self.assertFalse(payload["financial_snapshot_ready"])
        self.assertFalse(payload["capabilities"]["account_snapshot"])


if __name__ == "__main__":
    unittest.main()
