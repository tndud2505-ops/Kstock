from __future__ import annotations

from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
import hashlib
import json
import os
import sqlite3
import subprocess

import pytest

import domains.execution.kiwoom_rest_execution_factory as execution_factory

from domains.execution.kiwoom_rest_execution_adapter import (
    KiwoomRestOrderIntent,
    KiwoomRestPilotOrderContext,
)
from domains.execution.kiwoom_rest_execution_factory import (
    KiwoomRestLiveGeneralClient,
    KiwoomRestLivePilotClient,
    RestLivePilotOrderJournal,
    build_kiwoom_rest_execution_client,
)
from domains.execution.rest_live_pilot_policy import KST, RestLivePilotArm, RestLivePilotState


ACCOUNT = "12345678"
HOST = "pilot-host"
SYMBOL = "005930"
OTHER_SYMBOL = "000660"
COMMIT = "abc123"
NOW = datetime(2026, 7, 16, 10, 0, tzinfo=KST)


def _fixture_entry_refs(root: Path, key: str, code: str = SYMBOL):
    from domains.execution.entry_evidence import EntryEvidenceStore, build_evidence, evidence_path
    owner = "longterm" if key.startswith("lta_") or key == "close-plan" else key.split("/")[1] if key.startswith("strategy/") else "legacy"
    store = EntryEvidenceStore(evidence_path(root))
    refs = store.record(build_evidence({"code": code, "source_session_date": "2026-07-15",
        "trade_setup": "pullback"}, owner=owner, decision="buy", reason="synthetic transport fixture"))
    return store.bind_intent(refs, key) if key != "close-plan" else refs


def _fixture_intent(root: Path, **kwargs):
    if kwargs.get("side") == "buy":
        kwargs.setdefault("entry_context", _fixture_entry_refs(root, kwargs["idempotency_key"], kwargs["code"]))
    return KiwoomRestOrderIntent(**kwargs)


@pytest.mark.parametrize("mismatch", ["missing", "symbol", "owner"])
def test_general_buy_evidence_failure_cannot_reserve_or_reach_transport(tmp_path, mismatch):
    from types import SimpleNamespace
    from unittest.mock import Mock
    import threading
    from domains.execution.entry_evidence import EntryEvidenceStore, build_evidence, evidence_path
    key = "test-evidence-intent"
    store = EntryEvidenceStore(evidence_path(tmp_path))
    refs = {} if mismatch == "missing" else store.bind_intent(store.record(build_evidence(
        {"code": OTHER_SYMBOL if mismatch == "symbol" else SYMBOL},
        owner="chart-no-symmetric-v1" if mismatch == "owner" else "legacy")), key)
    intent = KiwoomRestOrderIntent(account_no=ACCOUNT,code=SYMBOL,side="buy",
        qty=1,price=50_000,hoga="00",order_no="",idempotency_key=key,entry_context=refs)
    client = object.__new__(KiwoomRestLiveGeneralClient)
    client.project_root = tmp_path
    client._general_lock = threading.RLock()
    client._pending_authorizations = {"auth": SimpleNamespace(intent=intent)}
    client.order_journal = Mock()
    with pytest.raises(ValueError, match="durable entry evidence"):
        client._reserve_order(key, {"authorization_id":"auth","entry_context":refs,
            **{field:getattr(intent,field) for field in
               ("account_no","code","side","qty","price","idempotency_key")}})
    client.order_journal.reserve.assert_not_called()


def _submit_with_evidence(client, **kwargs):
    # Transport/admission fixtures explicitly provide the upstream persisted
    # contract. A separate test exercises the missing-evidence rejection.
    if isinstance(client, KiwoomRestLiveGeneralClient) and kwargs.get("side") == "buy":
        kwargs.setdefault("entry_context", _fixture_entry_refs(client.project_root,
            str(kwargs.get("rqname") or ""), str(kwargs.get("code") or "")))
    return client.submit_stock_order(**kwargs)


def test_execution_transport_sends_kiwoom_compatible_identity_headers() -> None:
    captured: dict[str, Any] = {}
    sentinel = object()

    class Delegate:
        def post(self, url: str, **kwargs: Any) -> object:
            captured["url"] = url
            captured.update(kwargs)
            return sentinel

    session = execution_factory._NoRetryRateLimitedSession(
        delegate=Delegate(),
        sleeper=lambda _seconds: None,
        monotonic=lambda: 1.0,
    )

    response = session.post(
        "https://api.kiwoom.com/oauth2/token",
        headers={"Content-Type": "application/json;charset=UTF-8"},
        json={"grant_type": "client_credentials"},
        timeout=15.0,
    )

    assert response is sentinel
    assert captured["headers"] == {
        "Accept": "application/json",
        "User-Agent": "KSTOCK-KiwoomREST/1.0",
        "Content-Type": "application/json;charset=UTF-8",
    }


def test_general_execution_example_restores_quantity_headroom_without_raising_notional_cap() -> None:
    example_path = Path(__file__).resolve().parents[1] / "kiwoom.rest.execution.env.example"
    example = dict(
        line.split("=", 1)
        for line in example_path.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#") and "=" in line
    )

    assert example["KIWOOM_REST_TRADING_MODE"] == "general"
    assert example["KIWOOM_REST_TRADING_MAX_ORDER_QTY"] == "10000"
    assert example["KIWOOM_REST_TRADING_MAX_BUY_NOTIONAL"] == "1000000"


def test_worktree_clean_check_uses_content_and_explicit_untracked_files(
    tmp_path: Path,
) -> None:
    root = tmp_path / "runtime"
    root.mkdir()
    tracked_path = root / "runtime.py"
    tracked_path.write_text("value = 1\n", encoding="utf-8")
    test_path = root / "tests" / "test_runtime.py"
    test_path.parent.mkdir()
    test_path.write_text("def test_runtime():\n    assert True\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(
        ["git", "add", "runtime.py", "tests/test_runtime.py"],
        cwd=root,
        check=True,
    )
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=KSTOCK Test",
            "-c",
            "user.email=kstock-test@example.invalid",
            "commit",
            "-qm",
            "fixture",
        ],
        cwd=root,
        check=True,
    )

    # Simulate rollback metadata captured in a separate checkout: the index is
    # read-only and its cached file stat no longer matches otherwise identical
    # image content.
    original_stat = tracked_path.stat()
    os.utime(
        tracked_path,
        (original_stat.st_atime + 120, original_stat.st_mtime + 120),
    )
    index_path = root / ".git" / "index"
    original_index_mode = index_path.stat().st_mode
    os.chmod(index_path, original_index_mode & ~0o222)
    try:
        assert execution_factory._worktree_is_clean(root) is True
    finally:
        os.chmod(index_path, original_index_mode)

    docs_path = root / "docs" / "note.md"
    docs_path.parent.mkdir()
    docs_path.write_text("non-runtime\n", encoding="utf-8")
    assert execution_factory._worktree_is_clean(root) is True

    # Regression: tests are intentionally omitted from AWS runtime images.
    test_path.unlink()
    assert execution_factory._worktree_is_clean(root) is True

    untracked_path = root / "runtime.local.py"
    untracked_path.write_text("value = 2\n", encoding="utf-8")
    assert execution_factory._worktree_is_clean(root) is False
    untracked_path.unlink()

    tracked_path.write_text("value = 2\n", encoding="utf-8")
    assert execution_factory._worktree_is_clean(root) is False
    subprocess.run(["git", "add", "runtime.py"], cwd=root, check=True)
    assert execution_factory._worktree_is_clean(root) is False
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=KSTOCK Test",
            "-c",
            "user.email=kstock-test@example.invalid",
            "commit",
            "-qm",
            "update fixture",
        ],
        cwd=root,
        check=True,
    )
    tracked_path.unlink()
    assert execution_factory._worktree_is_clean(root) is False


class _Response:
    def __init__(self, payload: dict[str, Any], *, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code
        self.headers: dict[str, str] = {}

    def json(self) -> dict[str, Any]:
        return dict(self._payload)


class _QueueSession:
    def __init__(self, *responses: Any) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def post(self, url: str, **kwargs: Any) -> Any:
        self.calls.append({"url": url, **kwargs})
        if not self.responses:
            raise AssertionError("unexpected network call")
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        if callable(response):
            response = response()
        return response


def _env(tmp_path: Path, *, live: bool) -> dict[str, str]:
    return {
        "KIWOOM_REST_TRADING_APP_KEY": "fake-key",
        "KIWOOM_REST_TRADING_APP_SECRET": "fake-secret",
        "KIWOOM_REST_TRADING_BASE_URL": "https://api.kiwoom.com",
        "KIWOOM_REST_TRADING_ACCOUNT_NO": ACCOUNT,
        "KIWOOM_REST_TRADING_HOST_ID": HOST,
        "KIWOOM_REST_TRADING_LIVE_ORDERS": "1" if live else "0",
        "KIWOOM_REST_TRADING_MAX_BUY_NOTIONAL": "100000",
        "KIWOOM_REST_PILOT_SYMBOL_ALLOWLIST": SYMBOL if live else "",
        "KIWOOM_REST_PILOT_COMMIT_HASH": COMMIT if live else "",
        "KIWOOM_REST_PILOT_ARM_STORE_PATH": str(tmp_path / "cache" / "rest_live_pilot_arm.sqlite3"),
        "KIWOOM_REST_PILOT_ORDER_JOURNAL_PATH": str(tmp_path / "cache" / "rest_live_pilot_orders.sqlite3"),
        "KIWOOM_REST_TRADING_BUY_BRAKE_FILE": str(tmp_path / "tmp" / "live_new_buys.paused"),
    }


def _general_env(tmp_path: Path, *, live: bool) -> dict[str, str]:
    env = _env(tmp_path, live=live)
    allowlist_fingerprint = hashlib.sha256(SYMBOL.encode("ascii")).hexdigest()
    env.update(
        {
            "KIWOOM_REST_TRADING_MODE": "general",
            "KIWOOM_REST_TRADING_MAX_BUY_NOTIONAL": "1000000",
            "KIWOOM_REST_TRADING_MAX_ORDER_QTY": "10000",
            "KIWOOM_REST_TRADING_MAX_NEW_BUYS_PER_CYCLE": "4",
            "KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST": SYMBOL,
            "KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST_ID": "test_immutable_core",
            "KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST_COUNT": "1",
            "KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST_FINGERPRINT": allowlist_fingerprint,
            "KIWOOM_REST_TRADING_ALLOWLIST_SOURCE_COMMIT": COMMIT,
            "KIWOOM_REST_TRADING_ALLOW_ALL_SYMBOLS": "0",
            "KIWOOM_REST_TRADING_COMMIT_HASH": COMMIT if live else "",
            "KIWOOM_REST_TRADING_ORDER_JOURNAL_PATH": str(tmp_path / "cache" / "rest_live_orders.sqlite3"),
        }
    )
    return env


def _empty_state() -> RestLivePilotState:
    return RestLivePilotState(
        current_exposure=0,
        working_buy_exposure=0,
        working_order_count=0,
        position_count=0,
        new_buy_count_today=0,
        working_order_symbols=frozenset(),
        position_symbols=frozenset(),
        bought_symbols_today=frozenset(),
        orderable_cash=200_000,
        observed_at=NOW,
        pilot_authority_nonce="",
        pilot_position_symbol="",
        pilot_sellable_qty=0,
        pilot_working_orders=(),
        account_no=ACCOUNT,
        query_complete=True,
        reconciliation_required=False,
    )


def test_live_builder_measures_runtime_commit_instead_of_trusting_expected_value(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(execution_factory, "_runtime_commit", lambda root: "different")

    with pytest.raises(RuntimeError, match="commit does not match the runtime commit"):
        build_kiwoom_rest_execution_client(
            environ=_general_env(tmp_path, live=True),
            session=_QueueSession(),
            market_data_client=None,
            root=tmp_path,
            host_id=HOST,
            worktree_clean=True,
            now=lambda: NOW,
        )


def test_live_builder_loads_atomic_allowlist_file_over_stale_process_values(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env = _general_env(tmp_path, live=True)
    env["KIWOOM_REST_TRADING_ALLOWLIST_SOURCE_COMMIT"] = "stale"
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    (tmp_path / "kiwoom.rest.execution.allowlist.env").write_text(
        f"KIWOOM_REST_TRADING_ALLOWLIST_SOURCE_COMMIT={COMMIT}\n",
        encoding="utf-8",
    )

    client = build_kiwoom_rest_execution_client(
        session=_QueueSession(),
        market_data_client=None,
        root=tmp_path,
        runtime_commit_hash=COMMIT,
        host_id=HOST,
        worktree_clean=True,
        now=lambda: NOW,
    )
    try:
        assert client.symbol_allowlist_source_commit == COMMIT
    finally:
        client._runtime_lock.release()


def _live_client(
    tmp_path: Path,
    session: _QueueSession,
    *,
    now: Any = None,
    expires_at: datetime | None = None,
):
    now_fn = now or (lambda: NOW)
    client = build_kiwoom_rest_execution_client(
        environ=_env(tmp_path, live=True),
        session=session,
        market_data_client=None,
        root=tmp_path,
        runtime_commit_hash=COMMIT,
        host_id=HOST,
        worktree_clean=True,
        now=now_fn,
    )
    nonce = "nonce-123"
    client.pilot_arm_store.save_arm(
        RestLivePilotArm(
            armed=True,
            consumed=False,
            arm_date=NOW.date(),
            expires_at=expires_at or NOW + timedelta(minutes=10),
            account_no=ACCOUNT,
            host_id=HOST,
            symbol=SYMBOL,
            commit_hash=COMMIT,
            nonce=nonce,
        ),
        created_at=NOW,
    )
    client._load_policy_state = _empty_state  # type: ignore[method-assign]
    return client, nonce


def _pilot_context(nonce: str) -> KiwoomRestPilotOrderContext:
    return KiwoomRestPilotOrderContext(
        arm_nonce=nonce,
        strategy="pullback",
        stop_loss=69_000,
        planned_loss=1_000,
        is_preclose=False,
        is_topup=False,
        is_reentry=False,
        ctx_enabled=True,
        ctx_entry_allowed=True,
    )


def _submitted_buy_client(tmp_path: Path):
    session = _QueueSession(
        _Response({"return_code": 0, "token": "token", "expires_dt": "20260716150000"}),
        _Response({"return_code": 0, "acctNo": [ACCOUNT]}),
        _Response({"return_code": 0, "return_msg": "ok", "ord_no": "700001"}),
    )
    client, nonce = _live_client(tmp_path, session)
    result = _submit_with_evidence(client,
        account_no=ACCOUNT,
        code=SYMBOL,
        side="buy",
        qty=1,
        price=70_000,
        hoga="00",
        rqname=f"rest-pilot-buy-{nonce}",
        pilot_context=_pilot_context(nonce),
    )
    assert result["status"] == "SUBMITTED"
    return client


def test_builder_is_network_neutral_and_live_orders_default_off(tmp_path: Path) -> None:
    session = _QueueSession()
    client = build_kiwoom_rest_execution_client(
        environ=_env(tmp_path, live=False),
        session=session,
        market_data_client=None,
        root=tmp_path,
        runtime_commit_hash=COMMIT,
        host_id=HOST,
        now=lambda: NOW,
    )

    status = client.backend_status()

    assert session.calls == []
    assert status["live_orders_enabled"] is False
    assert status["capabilities"]["buy_submit"] is False
    assert status["max_buy_qty"] == 1
    assert status["max_buy_notional"] == 100_000


def test_read_only_builder_does_not_require_a_git_checkout(tmp_path: Path) -> None:
    client = build_kiwoom_rest_execution_client(
        environ=_env(tmp_path, live=False),
        session=_QueueSession(),
        market_data_client=None,
        root=tmp_path,
        host_id=HOST,
        now=lambda: NOW,
    )

    assert client.config.live_orders_enabled is False


def test_general_builder_keeps_live_orders_off_but_exposes_multi_symbol_limits(tmp_path: Path) -> None:
    client = build_kiwoom_rest_execution_client(
        environ=_general_env(tmp_path, live=False),
        session=_QueueSession(),
        market_data_client=None,
        root=tmp_path,
        runtime_commit_hash=COMMIT,
        host_id=HOST,
        now=lambda: NOW,
    )

    assert isinstance(client, KiwoomRestLiveGeneralClient)
    status = client.backend_status()
    assert status["execution_mode"] == "general"
    assert status["max_buy_qty"] == 10_000
    assert status["max_buy_notional"] == 1_000_000
    assert status["max_new_buys_per_cycle"] == 4
    assert status["live_orders_enabled"] is False
    assert status["capabilities"]["buy_submit"] is False


def test_general_historical_pending_query_does_not_repeat_dated_evidence(tmp_path: Path) -> None:
    session = _QueueSession(
        _Response({"return_code": 0, "token": "token", "expires_dt": "20260716150000"}),
        _Response({"return_code": 0, "acnt_ord_cntr_prps_dtl": []}),
    )
    client = build_kiwoom_rest_execution_client(
        environ=_general_env(tmp_path, live=False), session=session,
        market_data_client=None, root=tmp_path, runtime_commit_hash=COMMIT,
        host_id=HOST, now=lambda: NOW,
    )
    client._broker_order_store.list_pending = lambda: [{
        "broker_mode": "real", "account_no": ACCOUNT,
        "ts": "2026-07-15T10:00:00+09:00", "order_no": "0000037",
    }]
    for part in ("accounts", "overview", "holdings", "open_orders"):
        client._record_readiness(part)
    assert client.get_recent_order_history(account_no=ACCOUNT, order_date="20260715") == []
    assert client._financial_snapshot_ready is False
    assert "history" not in client._readiness_parts
    assert len(session.calls) == 2
    assert session.calls[1]["headers"]["api-id"] == "kt00007"
    assert session.calls[1]["json"]["ord_dt"] == "20260715"


def test_general_history_rejects_rollover_after_adapter_returns(tmp_path: Path, monkeypatch) -> None:
    client = build_kiwoom_rest_execution_client(
        environ=_general_env(tmp_path, live=False), session=_QueueSession(),
        market_data_client=None, root=tmp_path, runtime_commit_hash=COMMIT,
        host_id=HOST, now=lambda: NOW,
    )
    def completed_before_midnight(self, **kwargs):
        assert kwargs["order_date"] == "20260716"
        client._general_now = lambda: NOW + timedelta(days=1)
        return [{"source": "ka10076", "order_date": "20260716"}]
    monkeypatch.setattr(execution_factory.KiwoomRestExecutionAdapter,
                        "get_recent_order_history", completed_before_midnight)
    with pytest.raises(RuntimeError, match="session boundary"):
        client.get_recent_order_history(account_no=ACCOUNT)
    assert client._financial_snapshot_ready is False


def test_general_history_success_clears_its_own_transient_broker_error(tmp_path: Path, monkeypatch) -> None:
    # 2026-10-31: one ka10076/kt00007 [1631] stayed in gateway status all weekend
    # although every later minute-level history read succeeded.
    client = build_kiwoom_rest_execution_client(
        environ=_general_env(tmp_path, live=False), session=_QueueSession(),
        market_data_client=None, root=tmp_path, runtime_commit_hash=COMMIT,
        host_id=HOST, now=lambda: NOW,
    )
    client._broker_order_store.list_pending = lambda: []
    broker_error = RuntimeError("Kiwoom REST execution error (7): service error[1631]")
    outcomes: list[object] = [broker_error, []]

    def history(self, **kwargs):
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(execution_factory.KiwoomRestExecutionAdapter, "get_recent_order_history", history)
    for part in ("accounts", "overview", "holdings", "open_orders", "history"):
        client._record_readiness(part)
    with pytest.raises(RuntimeError, match="1631"):
        client.get_recent_order_history(account_no=ACCOUNT)
    # An outer preflight wrapper re-records the same exception without a part.
    client._record_read_failure(broker_error)
    client._record_readiness("holdings")
    assert "1631" in client.backend_status()["last_error"]

    assert client.get_recent_order_history(account_no=ACCOUNT) == []
    status = client.backend_status()
    assert status["last_error"] is None
    # Clearing the stale message does not restore readiness without a full cycle.
    assert status["financial_snapshot_ready"] is False


def test_pilot_part_success_clears_only_the_error_it_recorded(tmp_path: Path) -> None:
    client = build_kiwoom_rest_execution_client(
        environ=_env(tmp_path, live=False), session=_QueueSession(),
        market_data_client=None, root=tmp_path, host_id=HOST, now=lambda: NOW,
    )
    client._record_read_failure(RuntimeError("history failed [1631]"), "history")
    client._record_readiness("holdings")
    assert "1631" in client._last_preflight_error
    client._record_readiness("history")
    assert client._last_preflight_error == ""
    assert client._financial_snapshot_ready is False


def test_general_builder_exposes_exact_private_allowlist_identity(tmp_path: Path) -> None:
    env = _general_env(tmp_path, live=True)
    client = build_kiwoom_rest_execution_client(
        environ=env,
        session=_QueueSession(),
        market_data_client=None,
        root=tmp_path,
        runtime_commit_hash=COMMIT,
        host_id=HOST,
        worktree_clean=True,
        now=lambda: NOW,
    )
    status = client.backend_status()

    assert client.symbol_allowlist == frozenset({SYMBOL})
    assert status["symbol_allowlist_count"] == 1
    assert status["symbol_allowlist_mode"] == "explicit_immutable"
    assert status["symbol_allowlist_id"] == "test_immutable_core"
    assert status["symbol_allowlist_fingerprint"] == hashlib.sha256(SYMBOL.encode("ascii")).hexdigest()
    assert status["symbol_allowlist_source_commit"] == COMMIT
    assert status["durable_buy_brake_engaged"] is False
    client._runtime_lock.release()


@pytest.mark.parametrize("source,status,filled,order_date,resolved", [
    ("ka10076", "FILLED", 1, "20260715", True),
    ("kt00007", "CANCELLED", 0, "20260715", True),
    ("kt00007", "CANCELLED", 0, "20260716", False),
])
def test_general_journal_accepts_prior_session_broker_synced_terminal_order(
    tmp_path: Path,
    source: str, status: str, filled: int, order_date: str, resolved: bool,
) -> None:
    client = build_kiwoom_rest_execution_client(
        environ=_general_env(tmp_path, live=False),
        session=_QueueSession(),
        market_data_client=None,
        root=tmp_path,
        host_id=HOST,
        now=lambda: NOW,
    )
    broker_order_no = "0507753"
    authority_nonce = f"general:{HOST}:{ACCOUNT}"
    connection = sqlite3.connect(client.order_journal.path)
    try:
        connection.execute(
            """
            INSERT INTO rest_pilot_order_intents (
                idempotency_key, payload_hash, authorization_id,
                authority_nonce, side, code, original_order_no,
                status, broker_order_no, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'SUBMITTED', ?, ?, ?)
            """,
            (
                "prior-session-buy",
                "payload-hash",
                "authorization-id",
                authority_nonce,
                "buy",
                SYMBOL,
                "prior-session-buy",
                broker_order_no,
                "2026-07-15T14:17:07+09:00",
                "2026-07-15T14:17:08+09:00",
            ),
        )
        connection.commit()
    finally:
        connection.close()
    (tmp_path / "cache" / "orders.json").write_text(
        json.dumps(
            {
                "orders": [
                    {
                        "account_no": ACCOUNT,
                        "action": "BUY",
                        "broker_mode": "real",
                        "code": SYMBOL,
                        "fill_pending": False,
                        "filled_qty": filled,
                        "qty": 1,
                        "order_qty": 1,
                        "order_date": order_date,
                        "metadata": {"idempotency_key": "prior-session-buy"},
                        "order_no": broker_order_no,
                        "remaining_qty": 0,
                        "status": status,
                        "sync_source": source,
                        "ts": "2026-07-15T14:17:08+09:00",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    client.get_open_orders = lambda **_kwargs: (_ for _ in ()).throw(  # type: ignore[method-assign]
        AssertionError("a broker-synced terminal order must not require a current-session lookup")
    )
    client.get_recent_order_history = lambda **_kwargs: (_ for _ in ()).throw(  # type: ignore[method-assign]
        AssertionError("a broker-synced terminal order must not require a current-session lookup")
    )

    if source == "kt00007" and resolved:
        from domains.execution.order_store_infra import OrderStore
        store_path = tmp_path / "cache" / "orders.json"
        store = OrderStore(store_path)
        payload = json.loads(store_path.read_text(encoding="utf-8"))
        payload["orders"][0].update(status="SUBMITTED", fill_pending=True, remaining_qty=1)
        payload["orders"][0].pop("order_date")
        store_path.write_text(json.dumps(payload), encoding="utf-8")
        store.apply_order_history([{"source": "kt00007", "account_no": ACCOUNT,
            "order_no": "0507754", "original_order_no": broker_order_no, "code": SYMBOL,
            "action": "BUY", "status": "CANCEL_CONFIRMED", "order_status": "CANCEL_CONFIRMED", "order_qty": 1,
            "filled_qty_total": 0, "remaining_qty": 0, "order_date": order_date}])
        terminal = store.list_all()[0]
        assert terminal["order_no"] == broker_order_no
        assert terminal["order_date"] == order_date
        assert terminal["filled_qty"] == 0

    assert client._journal_unresolved() is (not resolved)
    # Reconciliation retains the reservation, so the same key cannot replay.
    with sqlite3.connect(client.order_journal.path) as connection:
        assert connection.execute("SELECT status FROM rest_pilot_order_intents WHERE idempotency_key = ?",
                                  ("prior-session-buy",)).fetchone()[0] == "SUBMITTED"


def test_general_journal_rejects_untrusted_local_terminal_claim(tmp_path: Path) -> None:
    client = build_kiwoom_rest_execution_client(
        environ=_general_env(tmp_path, live=False),
        session=_QueueSession(),
        market_data_client=None,
        root=tmp_path,
        host_id=HOST,
        now=lambda: NOW,
    )
    broker_order_no = "0507753"
    authority_nonce = f"general:{HOST}:{ACCOUNT}"
    connection = sqlite3.connect(client.order_journal.path)
    try:
        connection.execute(
            """
            INSERT INTO rest_pilot_order_intents (
                idempotency_key, payload_hash, authorization_id,
                authority_nonce, side, code, original_order_no,
                status, broker_order_no, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'SUBMITTED', ?, ?, ?)
            """,
            (
                "prior-session-buy",
                "payload-hash",
                "authorization-id",
                authority_nonce,
                "buy",
                SYMBOL,
                "prior-session-buy",
                broker_order_no,
                "2026-07-15T14:17:07+09:00",
                "2026-07-15T14:17:08+09:00",
            ),
        )
        connection.commit()
    finally:
        connection.close()
    (tmp_path / "cache" / "orders.json").write_text(
        json.dumps(
            {
                "orders": [
                    {
                        "account_no": ACCOUNT,
                        "action": "BUY",
                        "broker_mode": "real",
                        "code": SYMBOL,
                        "fill_pending": False,
                        "filled_qty": 1,
                        "order_no": broker_order_no,
                        "remaining_qty": 0,
                        "status": "FILLED",
                        "sync_source": "local_fixture",
                        "ts": "2026-07-15T14:17:08+09:00",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    client.get_open_orders = lambda **_kwargs: []  # type: ignore[method-assign]
    client.get_recent_order_history = lambda **_kwargs: []  # type: ignore[method-assign]

    assert client._journal_unresolved() is True


def _general_prior_session_unfilled_terminal_fixture(
    tmp_path: Path,
    *,
    journal_created_at: str = "2026-07-15T14:17:07+09:00",
    broker_overrides: dict[str, Any] | None = None,
) -> KiwoomRestLiveGeneralClient:
    client = build_kiwoom_rest_execution_client(
        environ=_general_env(tmp_path, live=False),
        session=_QueueSession(),
        market_data_client=None,
        root=tmp_path,
        host_id=HOST,
        now=lambda: NOW,
    )
    broker_order_no = "0162599"
    idempotency_key = "prior-session-buy-025530"
    connection = sqlite3.connect(client.order_journal.path)
    try:
        connection.execute(
            """
            INSERT INTO rest_pilot_order_intents (
                idempotency_key, payload_hash, authorization_id,
                authority_nonce, side, code, original_order_no,
                status, broker_order_no, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'buy', '025530', ?, 'SUBMITTED', ?, ?, ?)
            """,
            (
                idempotency_key,
                "payload-hash",
                "authorization-id",
                f"general:{HOST}:{ACCOUNT}",
                idempotency_key,
                broker_order_no,
                journal_created_at,
                journal_created_at,
            ),
        )
        connection.commit()
    finally:
        connection.close()
    broker_row: dict[str, Any] = {
        "account_no": ACCOUNT,
        "action": "BUY",
        "broker_mode": "real",
        "code": "025530",
        "fill_pending": False,
        "filled_qty": 0,
        "metadata": {"idempotency_key": idempotency_key},
        "normalized_status": "EXPIRED",
        "order_id": broker_order_no,
        "order_qty": 10,
        "qty": 10,
        "remaining_qty": 10,
        "status": "EXPIRED",
        "sync_source": "ka10075",
        "ts": "2026-07-15T14:17:08+09:00",
    }
    broker_row.update(broker_overrides or {})
    (tmp_path / "cache" / "orders.json").write_text(
        json.dumps({"orders": [broker_row]}),
        encoding="utf-8",
    )
    client.get_open_orders = lambda **_kwargs: []  # type: ignore[method-assign]
    client.get_recent_order_history = lambda **_kwargs: []  # type: ignore[method-assign]
    return client


def test_general_journal_accepts_prior_session_ka10075_unfilled_terminal_order(
    tmp_path: Path,
) -> None:
    client = _general_prior_session_unfilled_terminal_fixture(tmp_path)

    assert client._journal_unresolved() is False


@pytest.mark.parametrize(
    ("journal_created_at", "broker_overrides"),
    [
        ("2026-07-16T09:17:07+09:00", {"ts": "2026-07-16T09:17:08+09:00"}),
        (None, {"metadata": {"idempotency_key": "different-intent"}}),
        (None, {"order_id": "different-order"}),
        (None, {"order_no": "different-order"}),
        (None, {"qty": 9}),
        (None, {"order_qty": 9}),
        (None, {"account_no": "87654321"}),
        (None, {"code": OTHER_SYMBOL}),
        (None, {"action": "SELL"}),
        (None, {"normalized_status": "SUBMITTED", "status": "SUBMITTED"}),
        (None, {"filled_qty": 1, "remaining_qty": 9}),
    ],
    ids=(
        "current-day",
        "idempotency-key",
        "order-id",
        "broker-order-number",
        "quantity",
        "order-quantity",
        "account",
        "code",
        "action",
        "nonterminal",
        "filled",
    ),
)
def test_general_journal_rejects_unsealed_ka10075_terminal_claims(
    tmp_path: Path,
    journal_created_at: str | None,
    broker_overrides: dict[str, Any],
) -> None:
    kwargs = {"broker_overrides": broker_overrides}
    if journal_created_at is not None:
        kwargs["journal_created_at"] = journal_created_at
    client = _general_prior_session_unfilled_terminal_fixture(tmp_path, **kwargs)

    assert client._journal_unresolved() is True


def test_submitted_trade_orders_include_reconciliation_identity_fields(tmp_path: Path) -> None:
    client = _general_prior_session_unfilled_terminal_fixture(tmp_path)

    assert client.order_journal.submitted_trade_orders(
        authority_nonce=f"general:{HOST}:{ACCOUNT}"
    ) == (
        {
            "idempotency_key": "prior-session-buy-025530",
            "side": "buy",
            "code": "025530",
            "original_order_no": "prior-session-buy-025530",
            "broker_order_no": "0162599",
            "created_at": "2026-07-15T14:17:07+09:00",
        },
    )


def test_general_live_builder_rejects_allowlist_fingerprint_mismatch(tmp_path: Path) -> None:
    env = _general_env(tmp_path, live=True)
    env["KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST_FINGERPRINT"] = "0" * 64

    with pytest.raises(RuntimeError, match="fingerprint"):
        build_kiwoom_rest_execution_client(
            environ=env,
            session=_QueueSession(),
            market_data_client=None,
            root=tmp_path,
            runtime_commit_hash=COMMIT,
            host_id=HOST,
            worktree_clean=True,
            now=lambda: NOW,
        )


def test_general_builder_rejects_public_snapshot_authority_flag(tmp_path: Path) -> None:
    env = _general_env(tmp_path, live=False)
    env["KIWOOM_REST_TRADING_USE_COMMON_CORE_ALLOWLIST"] = "1"

    with pytest.raises(RuntimeError, match="public snapshot cannot grant live execution authority"):
        build_kiwoom_rest_execution_client(
            environ=env,
            session=_QueueSession(),
            market_data_client=None,
            root=tmp_path,
            runtime_commit_hash=COMMIT,
            host_id=HOST,
            now=lambda: NOW,
        )


@pytest.mark.parametrize("enabled", [False, True])
def test_factory_composes_strategy_policy_without_granting_live_authority(tmp_path: Path, enabled: bool) -> None:
    registry = json.loads((Path(execution_factory.ROOT) / "config/strategy_instances.json").read_text(encoding="utf-8"))
    registry["enabled"] = enabled
    for instance in registry["instances"]:
        instance["new_buys"] = True  # Test fixture only; checked-in policy stays disabled.
    (tmp_path / "config").mkdir()
    (tmp_path / "config/strategy_instances.json").write_text(json.dumps(registry), encoding="utf-8")
    env = _general_env(tmp_path, live=False)
    env["KIWOM_STRATEGY_PLANNING_CAPITAL_KRW"] = "100000"
    session = _QueueSession()
    client = build_kiwoom_rest_execution_client(environ=env, root=tmp_path, session=session,
        runtime_commit_hash=COMMIT, host_id=HOST, now=lambda: NOW)
    assert client.config.live_orders_enabled is False
    assert client.order_journal.path == tmp_path / "cache/rest_live_orders.sqlite3"
    if not enabled:
        assert client._strategy_registry is None
        assert session.calls == []
        return
    assert client._strategy_registry == registry
    assert client._strategy_planning_capital == 100_000
    client._capture_account_state = lambda include_history: {
        "accounts": [ACCOUNT], "overview": {"orderable_cash": 200_000},
        "holdings": [], "open_orders": [], "history": [],
    }
    intents = [_fixture_intent(tmp_path, account_no=ACCOUNT, code=SYMBOL, side="buy",
        qty=1, price=70_000, hoga="00", order_no="", idempotency_key=f"strategy/{owner}/entry")
        for owner in ("chart-no-symmetric-v1", "legacy")]
    authorized = [client._authorize_order(intent) for intent in intents]
    for index, intent in enumerate(intents):
        payload = {name: getattr(intent, name) for name in (
            "account_no", "code", "side", "qty", "price", "idempotency_key", "entry_context")}
        assert authorized[index] is not None
        payload["authorization_id"] = authorized[index].authorization_id
        if index == 0:
            assert client._reserve_order(intent.idempotency_key, payload)
        else:
            with pytest.raises(ValueError, match="strategy_owner_conflict"):
                client._reserve_order(intent.idempotency_key, payload)
    with sqlite3.connect(client.order_journal.path) as connection:
        assert connection.execute("SELECT count(*) FROM rest_pilot_order_intents").fetchone()[0] == 1
    assert session.calls == []


@pytest.mark.parametrize("override", [
    {"enabled": "false"}, {"account_authority": "other_account"},
    {"allocation_split": [0.5, 0.5]}, {"planning_capital_default_krw": 0},
    {"instances": [{"id": "unknown", "new_buys": True}]},
])
def test_factory_rejects_invalid_enabled_strategy_authority(tmp_path: Path, override: dict) -> None:
    registry = json.loads((Path(execution_factory.ROOT) / "config/strategy_instances.json").read_text(encoding="utf-8"))
    registry.update(enabled=True)
    registry.update(override)
    (tmp_path / "config").mkdir()
    (tmp_path / "config/strategy_instances.json").write_text(json.dumps(registry), encoding="utf-8")
    session = _QueueSession()
    with pytest.raises(ValueError):
        build_kiwoom_rest_execution_client(environ=_general_env(tmp_path, live=False),
            root=tmp_path, session=session, host_id=HOST, now=lambda: NOW)
    assert not (tmp_path / "cache/rest_live_orders.sqlite3").exists()
    assert session.calls == []


def test_general_live_path_accepts_engine_sized_buy_after_final_account_recheck(tmp_path: Path) -> None:
    session = _QueueSession(
        _Response({"return_code": 0, "token": "token", "expires_dt": "20260716150000"}),
        _Response({"return_code": 0, "acctNo": [ACCOUNT]}),
        _Response({"return_code": 0, "return_msg": "ok", "ord_no": "700002"}),
    )
    client = build_kiwoom_rest_execution_client(
        environ={**_general_env(tmp_path, live=True), "KIWOOM_REST_TRADING_LIVE_ORDERS": "1"},
        session=session,
        market_data_client=None,
        root=tmp_path,
        runtime_commit_hash=COMMIT,
        host_id=HOST,
        worktree_clean=True,
        now=lambda: NOW,
    )
    state = {
        "accounts": [ACCOUNT],
        "overview": {"orderable_cash": 1_000_000},
        "holdings": [],
        "open_orders": [],
        "history": [],
    }
    client._capture_account_state = lambda include_history: state  # type: ignore[method-assign]
    client._journal_unresolved = lambda: False  # type: ignore[method-assign]

    result = _submit_with_evidence(client,
        account_no=ACCOUNT,
        code=SYMBOL,
        side="buy",
        qty=2,
        price=50_000,
        hoga="00",
        rqname="rest-general-buy-test",
    )

    assert result["status"] == "SUBMITTED"
    assert result["ord_no"] == "700002"
    assert client.config.execution_mode == "general"
    assert client._runtime_lock is not None
    client._runtime_lock.release()


def test_general_live_path_rechecks_durable_buy_brake_immediately_before_submit(
    tmp_path: Path,
) -> None:
    session = _QueueSession(
        _Response({"return_code": 0, "token": "token", "expires_dt": "20260716150000"}),
        _Response({"return_code": 0, "acctNo": [ACCOUNT]}),
    )
    client = build_kiwoom_rest_execution_client(
        environ={**_general_env(tmp_path, live=True), "KIWOOM_REST_TRADING_LIVE_ORDERS": "1"},
        session=session,
        market_data_client=None,
        root=tmp_path,
        runtime_commit_hash=COMMIT,
        host_id=HOST,
        worktree_clean=True,
        now=lambda: NOW,
    )
    state = {
        "accounts": [ACCOUNT],
        "overview": {"orderable_cash": 1_000_000},
        "holdings": [],
        "open_orders": [],
        "history": [],
    }
    brake_path = tmp_path / "tmp" / "live_new_buys.paused"

    def capture_state(*, include_history: bool) -> dict[str, Any]:
        if not include_history:
            brake_path.parent.mkdir(parents=True, exist_ok=True)
            brake_path.touch()
        return state

    client._capture_account_state = capture_state  # type: ignore[method-assign]
    client._journal_unresolved = lambda: False  # type: ignore[method-assign]

    result = _submit_with_evidence(client,
        account_no=ACCOUNT,
        code=SYMBOL,
        side="buy",
        qty=2,
        price=50_000,
        hoga="00",
        rqname="rest-general-buy-durable-brake",
    )

    assert result["status"] == "PRE_SUBMIT_REVALIDATION_REQUIRED"
    assert not any(call["url"].endswith("/api/dostkordr") for call in session.calls)
    assert client.backend_status()["durable_buy_brake_engaged"] is True
    client._runtime_lock.release()


def test_general_live_path_allows_risk_reducing_sell_outside_entry_allowlist(tmp_path: Path) -> None:
    session = _QueueSession(
        _Response({"return_code": 0, "token": "token", "expires_dt": "20260716150000"}),
        _Response({"return_code": 0, "acctNo": [ACCOUNT]}),
        _Response({"return_code": 0, "return_msg": "ok", "ord_no": "700003"}),
    )
    client = build_kiwoom_rest_execution_client(
        environ={**_general_env(tmp_path, live=True), "KIWOOM_REST_TRADING_LIVE_ORDERS": "1"},
        session=session,
        market_data_client=None,
        root=tmp_path,
        runtime_commit_hash=COMMIT,
        host_id=HOST,
        worktree_clean=True,
        now=lambda: NOW,
    )
    state = {
        "accounts": [ACCOUNT],
        "overview": {"orderable_cash": 1_000_000},
        "holdings": [{"code": OTHER_SYMBOL, "sellable_qty": 2}],
        "open_orders": [],
        "history": [],
    }
    client._capture_account_state = lambda include_history: state  # type: ignore[method-assign]
    client._journal_unresolved = lambda: False  # type: ignore[method-assign]

    result = _submit_with_evidence(client,
        account_no=ACCOUNT,
        code=OTHER_SYMBOL,
        side="sell",
        qty=2,
        price=0,
        hoga="03",
        rqname="rest-general-risk-reducing-sell",
    )

    assert result["status"] == "SUBMITTED"
    assert result["ord_no"] == "700003"
    client._runtime_lock.release()


def test_general_live_path_blocks_non_allowlisted_regular_buy(tmp_path: Path) -> None:
    client = build_kiwoom_rest_execution_client(
        environ={**_general_env(tmp_path, live=True), "KIWOOM_REST_TRADING_LIVE_ORDERS": "1"},
        session=_QueueSession(),
        market_data_client=None,
        root=tmp_path,
        runtime_commit_hash=COMMIT,
        host_id=HOST,
        worktree_clean=True,
        now=lambda: NOW,
    )
    state = {
        "accounts": [ACCOUNT],
        "overview": {"orderable_cash": 1_000_000},
        "holdings": [],
        "open_orders": [],
        "history": [],
    }
    client._capture_account_state = lambda include_history: state  # type: ignore[method-assign]
    client._journal_unresolved = lambda: False  # type: ignore[method-assign]

    result = _submit_with_evidence(client,
        account_no=ACCOUNT,
        code=OTHER_SYMBOL,
        side="buy",
        qty=1,
        price=50_000,
        hoga="00",
        rqname="rest-general-buy-blocked",
    )

    assert result["status"] == "ORDER_NOT_AUTHORIZED"
    assert client._runtime_lock is not None
    client._runtime_lock.release()


def _write_submitting_longterm_plan(
    tmp_path: Path,
    *,
    code: str = OTHER_SYMBOL,
    qty: int = 2,
    submitted_qty: int | None = None,
    daily_buy_budget_capped: bool = False,
    reference_price: int = 50_000,
    runtime_commit: str = COMMIT,
    profile_id: str = "current-long-profile",
) -> tuple[str, Path]:
    from domains.execution.longterm_plan_identity import longterm_plan_identity
    from domains.longterm.entry_risk_policy import ENTRY_RISK_POLICY
    refs = _fixture_entry_refs(tmp_path, "close-plan", code)
    action = {"action": "BUY", "code": code, "qty": qty, "reference_price": reference_price,
        "target_weight_pct": 10.0, "strategy_scope": "longterm", "trade_decision": "buy_or_add",
        "portfolio_score_action": "add", "price_as_of_date": "2026-07-15", "feature_as_of_date": "2026-07-15",
        "runup_guard": {"buy_allowed": True, "state": "pass", "policy_version": ENTRY_RISK_POLICY}, **refs}
    plan = {"runtime_commit": runtime_commit, "source_session_date": "2026-07-15",
        "scenario_id": "quality_core_monthly", "identity_version": 4, "rebalance_due": True,
        "entry_risk_policy_version": ENTRY_RISK_POLICY, "sell_policy_version": "industry-state-price-weakness-v1",
        "runtime_parameter_profile": {"profile_id": profile_id}, "strategy_scope": "longterm", "actions": [action]}
    plan_id = KiwoomRestLiveGeneralClient._stable_longterm_id(longterm_plan_identity(plan), prefix="ltp")
    action_id = KiwoomRestLiveGeneralClient._stable_longterm_id(
        {"plan_id": plan_id, "action": "BUY", "code": code, "qty": qty}, prefix="lta")
    action.update(plan_id=plan_id, source_session_date="2026-07-15", action_id=action_id)
    plan["plan_id"] = plan_id
    bound = _fixture_entry_refs(tmp_path, action_id, code)
    state_path = tmp_path / "cache/longterm_engine_state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps({"strategy_scope": "longterm", "engine_state": "SUBMITTING_REBALANCE",
        "paper_only": False, "order_enabled": True, "autotrade_eligible": True, "live_trading_approved": True,
        "last_rebalance_plan": plan, "action_execution_ledger": {action_id: {
            "status": "SUBMITTING", "code": code, "action": "BUY", "qty": submitted_qty if submitted_qty is not None else qty,
            "planned_qty": qty, "daily_buy_budget_capped": daily_buy_budget_capped,
            **bound, "plan_entry_evidence_id": refs["entry_evidence_id"]}}}), encoding="utf-8")
    return action_id, state_path


def test_longterm_scan_readiness_requires_current_profile_account_and_submitting_ledger(tmp_path: Path) -> None:
    from dataclasses import replace
    action_id, state_path = _write_submitting_longterm_plan(tmp_path)
    client = build_kiwoom_rest_execution_client(environ=_general_env(tmp_path, live=False),
        session=_QueueSession(), root=tmp_path, runtime_commit_hash=COMMIT, host_id=HOST,
        now=lambda: datetime(2026, 7, 16, 9, 5, tzinfo=KST))
    intent = _fixture_intent(tmp_path, account_no=ACCOUNT, code=OTHER_SYMBOL, side="buy", qty=2,
        price=51_500, hoga="00", order_no="", idempotency_key=action_id)
    assert client.longterm_buy_readiness_matches(intent, profile_id="current-long-profile") is True
    assert client.longterm_buy_readiness_matches(intent, profile_id="old-profile") is False
    assert client.longterm_buy_readiness_matches(replace(intent, account_no="9999999999"), profile_id="current-long-profile") is False
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["action_execution_ledger"][action_id]["status"] = "SUBMITTED"
    state_path.write_text(json.dumps(state), encoding="utf-8")
    assert client.longterm_buy_readiness_matches(intent, profile_id="current-long-profile") is False


def test_daily_exit_plan_cannot_authorize_buy_but_v4_rebalance_plan_can(tmp_path: Path) -> None:
    from domains.execution.longterm_plan_identity import longterm_plan_identity
    old_id, state_path = _write_submitting_longterm_plan(tmp_path)
    state = json.loads(state_path.read_text(encoding="utf-8"))
    plan = state["last_rebalance_plan"]
    plan.update(identity_version=4, rebalance_due=True, sell_policy_version="industry-state-price-weakness-v1")
    plan_id = KiwoomRestLiveGeneralClient._stable_longterm_id(longterm_plan_identity(plan), prefix="ltp")
    action = plan["actions"][0]
    action_id = KiwoomRestLiveGeneralClient._stable_longterm_id(
        {"plan_id": plan_id, "action": "BUY", "code": action["code"], "qty": action["qty"]}, prefix="lta")
    action.update(plan_id=plan_id, action_id=action_id)
    plan["plan_id"] = plan_id
    state["action_execution_ledger"][action_id] = state["action_execution_ledger"].pop(old_id)
    state_path.write_text(json.dumps(state), encoding="utf-8")
    client = build_kiwoom_rest_execution_client(environ=_general_env(tmp_path, live=False),
        session=_QueueSession(), root=tmp_path, runtime_commit_hash=COMMIT, host_id=HOST,
        now=lambda: datetime(2026, 7, 16, 9, 5, tzinfo=KST))
    intent = _fixture_intent(tmp_path, account_no=ACCOUNT, code=OTHER_SYMBOL, side="buy", qty=2,
        price=51_500, hoga="00", order_no="", idempotency_key=action_id)
    assert client.longterm_buy_readiness_matches(intent, profile_id="current-long-profile") is True
    plan["rebalance_due"] = False
    state_path.write_text(json.dumps(state), encoding="utf-8")
    assert client.longterm_buy_readiness_matches(intent, profile_id="current-long-profile") is False


def _write_deferred_longterm_plan(tmp_path: Path, *, exposure=0.6, share=0.4, version=4, released_wait=False):
    from domains.longterm.engine_service_application import LongTermEngineService
    from domains.execution.longterm_plan_identity import longterm_plan_identity
    _, path = _write_submitting_longterm_plan(tmp_path)
    state = json.loads(path.read_text())
    plan = state["last_rebalance_plan"]
    original = plan["actions"][0]
    original.update(action="HOLD", qty=0, trade_decision="buy_or_add", portfolio_score_action="add")
    original.update(waitlist_released=released_wait,
                    wait_history={"selected_session":"2026-06-30"} if released_wait else None)
    plan.update(identity_version=version, rebalance_due=not released_wait, allocation_profile={"orders_ready": released_wait})
    identity = longterm_plan_identity(plan)
    plan_id = KiwoomRestLiveGeneralClient._stable_longterm_id(identity, prefix="ltp")
    original.update(plan_id=plan_id, action_id=KiwoomRestLiveGeneralClient._stable_longterm_id(
        {"plan_id": plan_id, "action": "HOLD", "code": original["code"], "qty": 0}, prefix="lta"))
    plan.update(plan_id=plan_id, allocation_profile={"orders_ready": released_wait})
    engine = LongTermEngineService.__new__(LongTermEngineService)
    engine._allocation_policy_provider = lambda: {"orders_ready": True, "live_applied": True,
        "policy_id": "fresh-policy", "longterm_profile_id": "current-long-profile",
        "active_allocation_parameters": {"orders_ready": True, "target_exposure_ratio": exposure, "longterm_share_ratio": share}}
    recovered, _ = engine._recover_deferred_buy_quantities(plan=plan, current_positions={},
        current_account_context={"total_equity_krw": 10_000_000},
        allocation_profile=engine._longterm_allocation(total_equity_krw=10_000_000))
    action = recovered["actions"][0]
    qty = action["qty"]
    state["action_execution_ledger"] = {action["action_id"]: {"status": "SUBMITTING", "action": "BUY", "code": action["code"], "qty": qty,
        "planned_qty": qty, "daily_buy_budget_capped": False, "deferred_allocation_proof": action["deferred_allocation_proof"],
        **_fixture_entry_refs(tmp_path, action["action_id"], action["code"]), "plan_entry_evidence_id": original["entry_evidence_id"]}}
    path.write_text(json.dumps(state))
    fingerprint = "a" * 64
    policy = {"policy_id": "fresh-policy", "session_date": "2026-07-16", "orders_ready": True, "live_applied": True, "account_equity_krw": 10_000_000,
        "effective": {"longterm_profile": {"profile_id": "current-long-profile"}},
        "active_allocation_parameters": {"orders_ready": True, "target_exposure_ratio": exposure, "longterm_share_ratio": share}}
    (tmp_path / "cache/autotrade_state.json").write_text(json.dumps({"premarket_parameter_policy": policy,
        "premarket_parameter_policy_status": "ready", "runtime_parameter_profile_fingerprint": fingerprint,
        "runtime_parameter_consumer_profile_fingerprint": fingerprint}))
    (tmp_path / "cache/active_trading_parameter_profile.json").write_text(json.dumps({"session_date": "2026-07-16", "profile_fingerprint": fingerprint,
        "lanes": {"longterm": {"profile_id": "current-long-profile"}}}))
    intent = _fixture_intent(tmp_path, account_no=ACCOUNT, code=action["code"], side="buy", qty=qty,
        price=51_500, hoga="00", order_no="", idempotency_key=action["action_id"])
    return intent, path


@pytest.mark.parametrize("released_wait", [False, True])
def test_exact_deferred_close_buy_has_final_authority_without_mutating_close_plan(tmp_path: Path, released_wait: bool) -> None:
    from dataclasses import replace
    intent, path = _write_deferred_longterm_plan(tmp_path, released_wait=released_wait)
    client = build_kiwoom_rest_execution_client(environ=_general_env(tmp_path, live=False), session=_QueueSession(), root=tmp_path,
        runtime_commit_hash=COMMIT, host_id=HOST, now=lambda: datetime(2026, 7, 16, 9, 5, tzinfo=KST))
    client.get_account_holdings = lambda **kwargs: []
    assert client._longterm_plan_allows_buy(intent) is True
    broker_state = {"holdings": [], "overview": {"orderable_cash": 1_000_000}}
    assert client._validate_intent_against_state(intent, broker_state) is True
    client.allow_all_symbols = True
    assert client._validate_intent_against_state(intent, {**broker_state, "holdings": [{"code": intent.code, "qty": 1, "account_no": ACCOUNT}]}) is False
    assert client.longterm_buy_readiness_matches(intent, profile_id="current-long-profile") is True
    assert json.loads(path.read_text())["last_rebalance_plan"]["actions"][0]["action"] == "HOLD"
    assert client._longterm_plan_allows_buy(replace(intent, price=51_501)) is False
    state = json.loads(path.read_text()); row = state["action_execution_ledger"][intent.idempotency_key]
    row.update(qty=1, daily_buy_budget_capped=True)
    path.write_text(json.dumps(state))
    assert client._longterm_plan_allows_buy(replace(intent, qty=1)) is True
    row["daily_buy_budget_capped"] = False; path.write_text(json.dumps(state))
    assert client._longterm_plan_allows_buy(replace(intent, qty=1)) is False


def test_deferred_authority_uses_the_engine_six_decimal_allocation_ratio(tmp_path: Path) -> None:
    intent, _ = _write_deferred_longterm_plan(tmp_path, exposure=0.612345, share=0.414321)
    client = build_kiwoom_rest_execution_client(environ=_general_env(tmp_path, live=False), session=_QueueSession(), root=tmp_path,
        runtime_commit_hash=COMMIT, host_id=HOST, now=lambda: datetime(2026, 7, 16, 9, 5, tzinfo=KST))
    client.get_account_holdings = lambda **kwargs: []
    assert client._longterm_plan_allows_buy(intent) is True


@pytest.mark.parametrize("source_field", ["decision", "allocation_ready", "score_action", "legacy"])
def test_deferred_authority_cannot_escalate_a_sealed_ineligible_source(tmp_path: Path, source_field: str) -> None:
    from dataclasses import replace
    from domains.execution.longterm_plan_identity import longterm_plan_identity
    intent, path = _write_deferred_longterm_plan(tmp_path)
    state = json.loads(path.read_text()); plan = state["last_rebalance_plan"]; action = plan["actions"][0]
    if source_field == "decision": action["trade_decision"] = "watch_only"
    elif source_field == "allocation_ready": plan["allocation_profile"]["orders_ready"] = True
    elif source_field == "score_action": action["portfolio_score_action"] = "hold"
    else: plan.pop("identity_version")
    plan_id = KiwoomRestLiveGeneralClient._stable_longterm_id(longterm_plan_identity(plan), prefix="ltp")
    source_id = KiwoomRestLiveGeneralClient._stable_longterm_id({"plan_id": plan_id, "action": "HOLD", "code": action["code"], "qty": 0}, prefix="lta")
    recovery_id = KiwoomRestLiveGeneralClient._stable_longterm_id({"plan_id": plan_id, "action": "BUY", "code": action["code"], "deferred_allocation_recovery": True}, prefix="lta")
    plan["plan_id"] = action["plan_id"] = plan_id; action["action_id"] = source_id
    row = state["action_execution_ledger"].pop(intent.idempotency_key); row["deferred_allocation_proof"]["source_action_id"] = source_id
    state["action_execution_ledger"][recovery_id] = row
    # Escalating these predicates must invalidate the already sealed identity.
    action["trade_decision"] = "buy_or_add"; action["portfolio_score_action"] = "add"
    plan["allocation_profile"]["orders_ready"] = False
    path.write_text(json.dumps(state))
    client = build_kiwoom_rest_execution_client(environ=_general_env(tmp_path, live=False), session=_QueueSession(), root=tmp_path,
        runtime_commit_hash=COMMIT, host_id=HOST, now=lambda: datetime(2026, 7, 16, 9, 5, tzinfo=KST))
    client.get_account_holdings = lambda **kwargs: []
    assert client._longterm_plan_allows_buy(replace(intent, idempotency_key=recovery_id)) is False


@pytest.mark.parametrize("tamper", ["source_action", "decision", "weight", "budget", "equity", "held", "live_held", "profile", "consumer", "policy", "submitted"])
def test_deferred_close_buy_fails_closed_on_identity_quantity_or_readiness_tampering(tmp_path: Path, tamper: str) -> None:
    intent, path = _write_deferred_longterm_plan(tmp_path)
    client = build_kiwoom_rest_execution_client(environ=_general_env(tmp_path, live=False), session=_QueueSession(), root=tmp_path,
        runtime_commit_hash=COMMIT, host_id=HOST, now=lambda: datetime(2026, 7, 16, 9, 5, tzinfo=KST))
    client.get_account_holdings = lambda **kwargs: []
    state = json.loads(path.read_text()); action = state["last_rebalance_plan"]["actions"][0]
    row = state["action_execution_ledger"][intent.idempotency_key]; proof = row["deferred_allocation_proof"]
    if tamper == "source_action": proof["source_action_id"] = "other"
    elif tamper == "decision": action["trade_decision"] = "watch_only"
    elif tamper == "weight": action["target_weight_pct"] = 20
    elif tamper == "budget": proof["budget_krw"] *= 2
    elif tamper == "equity":
        proof["total_equity_krw"] *= 2; proof["budget_krw"] *= 2
        row["planned_qty"] *= 2; row["qty"] *= 2
    elif tamper == "held": proof["current_qty"] = 1
    elif tamper == "live_held": client.get_account_holdings = lambda **kwargs: [{"code": intent.code, "qty": 1, "account_no": ACCOUNT}]
    elif tamper == "profile": proof["profile_id"] = "old-profile"
    elif tamper == "submitted": row["status"] = "SUBMITTED"
    else:
        runtime_path = tmp_path / "cache/autotrade_state.json"; runtime = json.loads(runtime_path.read_text())
        if tamper == "consumer": runtime["runtime_parameter_consumer_profile_fingerprint"] = None
        if tamper == "policy": runtime["premarket_parameter_policy"]["orders_ready"] = False
        runtime_path.write_text(json.dumps(runtime))
    path.write_text(json.dumps(state))
    assert client._longterm_plan_allows_buy(intent) is False


def test_general_live_path_accepts_exact_longterm_plan_buy_outside_static_allowlist(
    tmp_path: Path,
) -> None:
    longterm_now = datetime(2026, 7, 16, 9, 5, tzinfo=KST)
    action_id, _ = _write_submitting_longterm_plan(tmp_path)
    session = _QueueSession(
        _Response({"return_code": 0, "token": "token", "expires_dt": "20260716180000"}),
        _Response({"return_code": 0, "acctNo": [ACCOUNT]}),
        _Response({"return_code": 0, "return_msg": "ok", "ord_no": "700005"}),
    )
    client = build_kiwoom_rest_execution_client(
        environ={**_general_env(tmp_path, live=True), "KIWOOM_REST_TRADING_LIVE_ORDERS": "1"},
        session=session,
        market_data_client=None,
        root=tmp_path,
        runtime_commit_hash=COMMIT,
        host_id=HOST,
        worktree_clean=True,
        now=lambda: longterm_now,
    )
    state = {
        "accounts": [ACCOUNT],
        "overview": {"orderable_cash": 1_000_000},
        "holdings": [],
        "open_orders": [],
        "history": [],
    }
    client._capture_account_state = lambda include_history: state  # type: ignore[method-assign]
    client._journal_unresolved = lambda: False  # type: ignore[method-assign]

    result = _submit_with_evidence(client,
        account_no=ACCOUNT,
        code=OTHER_SYMBOL,
        side="buy",
        qty=2,
        price=51_500,
        hoga="00",
        rqname=action_id,
    )

    assert result["status"] == "SUBMITTED"
    assert result["ord_no"] == "700005"
    client._runtime_lock.release()


def test_longterm_budget_capped_qty_requires_explicit_down_only_ledger_seal(
    tmp_path: Path,
) -> None:
    longterm_now = datetime(2026, 7, 16, 9, 5, tzinfo=KST)
    action_id, state_path = _write_submitting_longterm_plan(
        tmp_path,
        qty=5,
        submitted_qty=2,
        daily_buy_budget_capped=True,
    )
    client = build_kiwoom_rest_execution_client(
        environ=_general_env(tmp_path, live=False),
        session=_QueueSession(),
        market_data_client=None,
        root=tmp_path,
        runtime_commit_hash=COMMIT,
        host_id=HOST,
        now=lambda: longterm_now,
    )
    capped_intent = _fixture_intent(tmp_path,
        account_no=ACCOUNT,
        code=OTHER_SYMBOL,
        side="buy",
        qty=2,
        price=50_000,
        hoga="00",
        order_no="",
        idempotency_key=action_id,
    )

    assert client._longterm_plan_allows_buy(capped_intent) is True

    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["action_execution_ledger"][action_id]["daily_buy_budget_capped"] = False
    state_path.write_text(json.dumps(state), encoding="utf-8")
    assert client._longterm_plan_allows_buy(capped_intent) is False

    state["action_execution_ledger"][action_id]["daily_buy_budget_capped"] = True
    state["action_execution_ledger"][action_id]["planned_qty"] = 4
    state_path.write_text(json.dumps(state), encoding="utf-8")
    assert client._longterm_plan_allows_buy(capped_intent) is False


def test_longterm_dynamic_symbol_authority_fails_closed_on_tampering_and_deadline(
    tmp_path: Path,
) -> None:
    clock = [datetime(2026, 7, 16, 9, 5, tzinfo=KST)]
    action_id, state_path = _write_submitting_longterm_plan(tmp_path)
    client = build_kiwoom_rest_execution_client(
        environ=_general_env(tmp_path, live=False),
        session=_QueueSession(),
        market_data_client=None,
        root=tmp_path,
        runtime_commit_hash=COMMIT,
        host_id=HOST,
        now=lambda: clock[0],
    )
    intent = _fixture_intent(tmp_path,
        account_no=ACCOUNT,
        code=OTHER_SYMBOL,
        side="buy",
        qty=2,
        price=51_500,
        hoga="00",
        order_no="",
        idempotency_key=action_id,
    )

    assert client._longterm_plan_allows_buy(intent) is True

    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["last_rebalance_plan"]["actions"][0]["qty"] = 3
    state_path.write_text(json.dumps(state), encoding="utf-8")
    assert client._longterm_plan_allows_buy(intent) is False

    _write_submitting_longterm_plan(tmp_path)
    clock[0] = datetime(2026, 7, 16, 9, 10, tzinfo=KST)
    assert client._longterm_plan_allows_buy(intent) is False


def test_general_live_path_accepts_selected_preclose_buy_outside_static_allowlist(
    tmp_path: Path,
) -> None:
    preclose_now = datetime(2026, 7, 16, 14, 50, tzinfo=KST)
    decision_id = "pcr_selected"
    decision_path = tmp_path / "cache" / "preclose_rerank" / "2026-07-16.decision.json"
    decision_path.parent.mkdir(parents=True)
    decision_path.write_text(
        json.dumps(
            {
                "strategy_id": "shortterm_preclose_current_price_rerank",
                "decision_id": decision_id,
                "session_date": "2026-07-16",
                "status": "ready",
                "orders_allowed": True,
                "runtime_commit": COMMIT,
                "candidates": [
                    {
                        "code": OTHER_SYMBOL,
                        "preclose_selected": True,
                        "preclose_setup_eligible": True,
                        "preclose_gate_status": "selected",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    session = _QueueSession(
        _Response({"return_code": 0, "token": "token", "expires_dt": "20260716180000"}),
        _Response({"return_code": 0, "acctNo": [ACCOUNT]}),
        _Response({"return_code": 0, "return_msg": "ok", "ord_no": "700004"}),
    )
    client = build_kiwoom_rest_execution_client(
        environ={**_general_env(tmp_path, live=True), "KIWOOM_REST_TRADING_LIVE_ORDERS": "1"},
        session=session,
        market_data_client=None,
        root=tmp_path,
        runtime_commit_hash=COMMIT,
        host_id=HOST,
        worktree_clean=True,
        now=lambda: preclose_now,
    )
    state = {
        "accounts": [ACCOUNT],
        "overview": {"orderable_cash": 1_000_000},
        "holdings": [],
        "open_orders": [],
        "history": [],
    }
    client._capture_account_state = lambda include_history: state  # type: ignore[method-assign]
    client._journal_unresolved = lambda: False  # type: ignore[method-assign]

    result = _submit_with_evidence(client,
        account_no=ACCOUNT,
        code=OTHER_SYMBOL,
        side="buy",
        qty=1,
        price=50_000,
        hoga="00",
        rqname=f"preclose-buy-{decision_id}-{OTHER_SYMBOL}",
    )

    assert result["status"] == "SUBMITTED"
    assert result["ord_no"] == "700004"
    client._runtime_lock.release()


def test_preclose_dynamic_symbol_authority_fails_closed_on_tampering_and_deadline(
    tmp_path: Path,
) -> None:
    clock = [datetime(2026, 7, 16, 14, 50, tzinfo=KST)]
    decision_id = "pcr_selected"
    decision_path = tmp_path / "cache" / "preclose_rerank" / "2026-07-16.decision.json"
    decision_path.parent.mkdir(parents=True)
    decision = {
        "strategy_id": "shortterm_preclose_current_price_rerank",
        "decision_id": decision_id,
        "session_date": "2026-07-16",
        "status": "ready",
        "orders_allowed": True,
        "runtime_commit": COMMIT,
        "candidates": [
            {
                "code": OTHER_SYMBOL,
                "preclose_selected": True,
                "preclose_setup_eligible": True,
                "preclose_gate_status": "selected",
            }
        ],
    }
    decision_path.write_text(json.dumps(decision), encoding="utf-8")
    client = build_kiwoom_rest_execution_client(
        environ=_general_env(tmp_path, live=False),
        session=_QueueSession(),
        market_data_client=None,
        root=tmp_path,
        runtime_commit_hash=COMMIT,
        host_id=HOST,
        now=lambda: clock[0],
    )
    intent = _fixture_intent(tmp_path,
        account_no=ACCOUNT,
        code=OTHER_SYMBOL,
        side="buy",
        qty=1,
        price=50_000,
        hoga="00",
        order_no="",
        idempotency_key=f"preclose-buy-{decision_id}-{OTHER_SYMBOL}",
    )

    assert client._preclose_decision_allows_buy(intent) is True

    decision["runtime_commit"] = "tampered"
    decision_path.write_text(json.dumps(decision), encoding="utf-8")
    assert client._preclose_decision_allows_buy(intent) is False

    decision["runtime_commit"] = COMMIT
    decision_path.write_text(json.dumps(decision), encoding="utf-8")
    clock[0] = datetime(2026, 7, 16, 15, 15, tzinfo=KST)
    assert client._preclose_decision_allows_buy(intent) is False


def test_readiness_cannot_reuse_successful_parts_from_an_older_cycle(tmp_path: Path) -> None:
    client = build_kiwoom_rest_execution_client(
        environ=_env(tmp_path, live=False),
        session=_QueueSession(),
        market_data_client=None,
        root=tmp_path,
        host_id=HOST,
        now=lambda: NOW,
    )
    for part in ("accounts", "overview", "holdings", "open_orders", "history"):
        client._record_readiness(part)
    assert client._financial_snapshot_ready is True

    client._record_read_failure(RuntimeError("holdings failed"))
    client._record_readiness("accounts")

    assert client._financial_snapshot_ready is False
    assert "holdings failed" in client._last_preflight_error


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"KIWOOM_REST_PILOT_SYMBOL_ALLOWLIST": ""}, "exactly one allowlisted symbol"),
        ({"KIWOOM_REST_PILOT_COMMIT_HASH": "wrong"}, "commit does not match"),
        ({"KIWOOM_REST_TRADING_HOST_ID": "other-host"}, "host identity"),
    ],
)
def test_live_builder_rejects_identity_mismatch(
    tmp_path: Path,
    override: dict[str, str],
    message: str,
) -> None:
    env = _env(tmp_path, live=True)
    env.update(override)
    with pytest.raises(RuntimeError, match=message):
        build_kiwoom_rest_execution_client(
            environ=env,
            session=_QueueSession(),
            market_data_client=None,
            root=tmp_path,
            runtime_commit_hash=COMMIT,
            host_id=HOST,
            worktree_clean=True,
            now=lambda: NOW,
        )


def test_exact_armed_buy_submits_once_and_binds_broker_order(tmp_path: Path) -> None:
    session = _QueueSession(
        _Response({"return_code": 0, "token": "token", "expires_dt": "20260716150000"}),
        _Response({"return_code": 0, "acctNo": [ACCOUNT]}),
        _Response({"return_code": 0, "return_msg": "ok", "ord_no": "700001"}),
    )
    client, nonce = _live_client(tmp_path, session)

    result = _submit_with_evidence(client,
        account_no=ACCOUNT,
        code=SYMBOL,
        side="buy",
        qty=1,
        price=70_000,
        hoga="00",
        rqname=f"rest-pilot-buy-{nonce}",
        pilot_context=_pilot_context(nonce),
    )

    assert result["status"] == "SUBMITTED"
    assert result["ord_no"] == "700001"
    assert len(session.calls) == 3
    assert client.pilot_journal.has_unresolved() is False
    authority = client.pilot_arm_store.load_authority(nonce)
    assert authority is not None
    assert authority.buy_order_no == "700001"

    replay = _submit_with_evidence(client,
        account_no=ACCOUNT,
        code=SYMBOL,
        side="buy",
        qty=1,
        price=70_000,
        hoga="00",
        rqname=f"rest-pilot-buy-{nonce}",
        pilot_context=_pilot_context(nonce),
    )
    assert replay["accepted"] is False
    assert replay["status"] == "ORDER_NOT_AUTHORIZED"
    assert len(session.calls) == 3


def test_ambiguous_buy_is_never_retried_and_requires_reconciliation(tmp_path: Path) -> None:
    session = _QueueSession(
        _Response({"return_code": 0, "token": "token", "expires_dt": "20260716150000"}),
        _Response({"return_code": 0, "acctNo": [ACCOUNT]}),
        TimeoutError("lost response"),
    )
    client, nonce = _live_client(tmp_path, session)

    first = _submit_with_evidence(client,
        account_no=ACCOUNT,
        code=SYMBOL,
        side="buy",
        qty=1,
        price=70_000,
        hoga="00",
        rqname=f"rest-pilot-buy-{nonce}",
        pilot_context=_pilot_context(nonce),
    )
    second = _submit_with_evidence(client,
        account_no=ACCOUNT,
        code=SYMBOL,
        side="buy",
        qty=1,
        price=70_000,
        hoga="00",
        rqname=f"rest-pilot-buy-{nonce}",
        pilot_context=_pilot_context(nonce),
    )

    assert first["status"] == "RECONCILIATION_REQUIRED"
    assert first["submitted"] is True
    assert second["status"] == "ORDER_NOT_AUTHORIZED"
    assert client.pilot_journal.has_unresolved() is True
    assert client.backend_status()["reconciliation_required"] is True
    assert len(session.calls) == 3


def test_final_guard_blocks_when_snapshot_becomes_stale_before_order_post(tmp_path: Path) -> None:
    clock = [NOW]

    def account_response() -> _Response:
        clock[0] = NOW + timedelta(seconds=31)
        return _Response({"return_code": 0, "acctNo": [ACCOUNT]})

    session = _QueueSession(
        _Response({"return_code": 0, "token": "token", "expires_dt": "20260716150000"}),
        account_response,
    )
    client, nonce = _live_client(tmp_path, session, now=lambda: clock[0])

    result = _submit_with_evidence(client,
        account_no=ACCOUNT,
        code=SYMBOL,
        side="buy",
        qty=1,
        price=70_000,
        hoga="00",
        rqname=f"rest-pilot-buy-{nonce}",
        pilot_context=_pilot_context(nonce),
    )

    assert result["status"] == "PRE_SUBMIT_REVALIDATION_REQUIRED"
    assert result["submitted"] is False
    assert len(session.calls) == 2
    assert client.pilot_journal.has_unresolved() is False


def test_final_guard_blocks_when_arm_expires_during_account_scope_check(tmp_path: Path) -> None:
    clock = [NOW]

    def account_response() -> _Response:
        clock[0] = NOW + timedelta(seconds=2)
        return _Response({"return_code": 0, "acctNo": [ACCOUNT]})

    session = _QueueSession(
        _Response({"return_code": 0, "token": "token", "expires_dt": "20260716150000"}),
        account_response,
    )
    client, nonce = _live_client(
        tmp_path,
        session,
        now=lambda: clock[0],
        expires_at=NOW + timedelta(seconds=1),
    )

    result = _submit_with_evidence(client,
        account_no=ACCOUNT,
        code=SYMBOL,
        side="buy",
        qty=1,
        price=70_000,
        hoga="00",
        rqname=f"rest-pilot-buy-{nonce}",
        pilot_context=_pilot_context(nonce),
    )

    assert result["status"] == "PRE_SUBMIT_REVALIDATION_REQUIRED"
    assert len(session.calls) == 2


def test_account_scope_mismatch_blocks_before_order_endpoint(tmp_path: Path) -> None:
    session = _QueueSession(
        _Response({"return_code": 0, "token": "token", "expires_dt": "20260716150000"}),
        _Response({"return_code": 0, "acctNo": ["87654321"]}),
    )
    client, nonce = _live_client(tmp_path, session)

    result = _submit_with_evidence(client,
        account_no=ACCOUNT,
        code=SYMBOL,
        side="buy",
        qty=1,
        price=70_000,
        hoga="00",
        rqname=f"rest-pilot-buy-{nonce}",
        pilot_context=_pilot_context(nonce),
    )

    assert result["status"] == "ACCOUNT_SCOPE_MISMATCH"
    assert result["submitted"] is False
    assert len(session.calls) == 2
    assert client.pilot_journal.has_unresolved() is False


def test_pilot_exit_ownership_requires_exact_journal_fill_and_holding(tmp_path: Path) -> None:
    client = _submitted_buy_client(tmp_path)
    client.get_account_numbers = lambda: [ACCOUNT]  # type: ignore[method-assign]
    client.get_account_overview = lambda **_kwargs: {"orderable_cash": 100_000}  # type: ignore[method-assign]
    client.get_account_holdings = lambda **_kwargs: [  # type: ignore[method-assign]
        {
            "account_no": ACCOUNT,
            "code": SYMBOL,
            "qty": 1,
            "sellable_qty": 1,
            "current_price": 70_000,
        }
    ]
    client.get_open_orders = lambda **_kwargs: []  # type: ignore[method-assign]
    client.get_recent_order_history = lambda **_kwargs: [  # type: ignore[method-assign]
        {
            "account_no": ACCOUNT,
            "order_no": "700001",
            "code": SYMBOL,
            "action": "buy",
            "order_qty": 1,
            "remaining_qty": 0,
            "filled_qty_total": 1,
        }
    ]
    client._financial_snapshot_ready = True

    state = KiwoomRestLivePilotClient._load_policy_state(client)

    assert state.reconciliation_required is False
    assert state.pilot_position_symbol == SYMBOL
    assert state.pilot_sellable_qty == 1


def test_unowned_same_symbol_open_order_blocks_pilot_exit_authority(tmp_path: Path) -> None:
    client = _submitted_buy_client(tmp_path)
    client.get_account_numbers = lambda: [ACCOUNT]  # type: ignore[method-assign]
    client.get_account_overview = lambda **_kwargs: {"orderable_cash": 100_000}  # type: ignore[method-assign]
    client.get_account_holdings = lambda **_kwargs: [  # type: ignore[method-assign]
        {
            "account_no": ACCOUNT,
            "code": SYMBOL,
            "qty": 1,
            "sellable_qty": 1,
            "current_price": 70_000,
        }
    ]
    client.get_open_orders = lambda **_kwargs: [  # type: ignore[method-assign]
        {
            "account_no": ACCOUNT,
            "order_no": "manual-900",
            "code": SYMBOL,
            "action": "sell",
            "remaining_qty": 1,
            "submitted_price": 70_000,
        }
    ]
    client.get_recent_order_history = lambda **_kwargs: [  # type: ignore[method-assign]
        {
            "account_no": ACCOUNT,
            "order_no": "700001",
            "code": SYMBOL,
            "action": "buy",
            "order_qty": 1,
            "remaining_qty": 0,
            "filled_qty_total": 1,
        }
    ]
    client._financial_snapshot_ready = True

    state = KiwoomRestLivePilotClient._load_policy_state(client)

    assert state.reconciliation_required is True
    assert state.pilot_sellable_qty == 0


def test_history_side_mismatch_blocks_pilot_exit_authority(tmp_path: Path) -> None:
    client = _submitted_buy_client(tmp_path)
    client.get_account_numbers = lambda: [ACCOUNT]  # type: ignore[method-assign]
    client.get_account_overview = lambda **_kwargs: {"orderable_cash": 100_000}  # type: ignore[method-assign]
    client.get_account_holdings = lambda **_kwargs: [  # type: ignore[method-assign]
        {
            "account_no": ACCOUNT,
            "code": SYMBOL,
            "qty": 1,
            "sellable_qty": 1,
            "current_price": 70_000,
        }
    ]
    client.get_open_orders = lambda **_kwargs: []  # type: ignore[method-assign]
    client.get_recent_order_history = lambda **_kwargs: [  # type: ignore[method-assign]
        {
            "account_no": ACCOUNT,
            "order_no": "700001",
            "code": SYMBOL,
            "action": "sell",
            "order_qty": 1,
            "remaining_qty": 0,
            "filled_qty_total": 1,
        }
    ]
    client._financial_snapshot_ready = True

    state = KiwoomRestLivePilotClient._load_policy_state(client)

    assert state.reconciliation_required is True
    assert state.pilot_position_symbol == ""
    assert state.pilot_sellable_qty == 0


@pytest.mark.parametrize("surface", ["open_orders", "history"])
def test_oversized_owned_broker_row_blocks_pilot_exit_authority(
    tmp_path: Path,
    surface: str,
) -> None:
    client = _submitted_buy_client(tmp_path)
    client.get_account_numbers = lambda: [ACCOUNT]  # type: ignore[method-assign]
    client.get_account_overview = lambda **_kwargs: {"orderable_cash": 100_000}  # type: ignore[method-assign]
    holdings = []
    open_orders = []
    history = []
    oversized_row = {
        "account_no": ACCOUNT,
        "order_no": "700001",
        "code": SYMBOL,
        "action": "buy",
        "order_qty": 100,
        "remaining_qty": 99,
        "filled_qty_total": 1,
        "submitted_price": 70_000,
    }
    if surface == "open_orders":
        open_orders = [oversized_row]
    else:
        holdings = [
            {
                "account_no": ACCOUNT,
                "code": SYMBOL,
                "qty": 1,
                "sellable_qty": 1,
                "current_price": 70_000,
            }
        ]
        history = [oversized_row]
    client.get_account_holdings = lambda **_kwargs: holdings  # type: ignore[method-assign]
    client.get_open_orders = lambda **_kwargs: open_orders  # type: ignore[method-assign]
    client.get_recent_order_history = lambda **_kwargs: history  # type: ignore[method-assign]
    client._financial_snapshot_ready = True

    state = KiwoomRestLivePilotClient._load_policy_state(client)

    assert state.reconciliation_required is True
    assert state.pilot_position_symbol == ""
    assert state.pilot_sellable_qty == 0


def test_order_journal_rejects_a_second_sell_authority(tmp_path: Path) -> None:
    journal = RestLivePilotOrderJournal(tmp_path / "journal.sqlite3")
    journal.initialize()
    from domains.execution.kiwoom_rest_execution_factory import _PendingAuthorization

    first = _PendingAuthorization("a1", "nonce", "f1", "sell", SYMBOL, "", NOW)
    second = _PendingAuthorization("a2", "nonce", "f2", "sell", SYMBOL, "", NOW)

    assert journal.reserve(
        key="sell-1",
        payload={"authorization_id": "a1"},
        authorization=first,
        now=NOW,
    )
    assert not journal.reserve(
        key="sell-2",
        payload={"authorization_id": "a2"},
        authorization=second,
        now=NOW,
    )


def test_order_journal_rejects_an_existing_unverified_schema(tmp_path: Path) -> None:
    path = tmp_path / "bad.sqlite3"
    connection = sqlite3.connect(path)
    try:
        connection.execute("CREATE TABLE rest_pilot_order_intents (idempotency_key TEXT PRIMARY KEY)")
        connection.execute("PRAGMA user_version = 1")
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(RuntimeError, match="schema objects are missing"):
        RestLivePilotOrderJournal(path).initialize()


@pytest.mark.parametrize("mode", ["pilot", "general"])
def test_broker_rejection_finishes_reservation_without_releasing_replay_key(tmp_path: Path, mode: str) -> None:
    session = _QueueSession(
        _Response({"return_code": 0, "token": "token", "expires_dt": "20260716150000"}),
        _Response({"return_code": 0, "acctNo": [ACCOUNT]}),
        _Response({"return_code": 20, "return_msg": "market closed"}),
    )
    extra = {}
    if mode == "pilot":
        client, nonce = _live_client(tmp_path, session)
        extra["pilot_context"] = _pilot_context(nonce)
        journal = client.pilot_journal
    else:
        client = build_kiwoom_rest_execution_client(
            environ=_general_env(tmp_path, live=True), session=session, root=tmp_path,
            runtime_commit_hash=COMMIT, host_id=HOST, worktree_clean=True, now=lambda: NOW,
        )
        client._capture_account_state = lambda include_history: {
            "accounts": [ACCOUNT], "overview": {"orderable_cash": 1_000_000},
            "holdings": [], "open_orders": [], "history": [],
        }
        journal = client.order_journal
    kwargs = dict(account_no=ACCOUNT, code=SYMBOL, side="buy", qty=1,
                  price=70_000, rqname="reject-once", **extra)
    result = _submit_with_evidence(client, **kwargs)
    assert result["status"] == "REJECTED"
    assert journal.has_unresolved() is False
    with sqlite3.connect(journal.path) as connection:
        row = connection.execute("SELECT status, broker_order_no, rejection_json FROM rest_pilot_order_intents").fetchone()
    assert row[:2] == ("REJECTED", "")
    assert json.loads(row[2])["ret_code"] == 20
    assert _submit_with_evidence(client, **kwargs)["accepted"] is False
    assert len(session.calls) == 3
    if mode == "general":
        client._runtime_lock.release()


@pytest.mark.parametrize("mode", ["pilot", "general"])
@pytest.mark.parametrize("failure", ["scope_error", "scope_mismatch", "guard_error", "guard_false", "post_timeout", "record_error"])
def test_not_sent_is_durable_only_before_order_transport(tmp_path: Path, mode: str, failure: str) -> None:
    scope = _Response({"return_code": 0, "acctNo": [ACCOUNT]})
    if failure == "scope_error":
        scope = RuntimeError("account read unavailable")
    elif failure == "scope_mismatch":
        scope = _Response({"return_code": 0, "acctNo": ["87654321"]})
    session = _QueueSession(
        _Response({"return_code": 0, "token": "token", "expires_dt": "20260716150000"}),
        scope, TimeoutError("order response unavailable"),
    )
    extra = {}
    if mode == "pilot":
        client, nonce = _live_client(tmp_path, session)
        extra["pilot_context"] = _pilot_context(nonce)
        journal = client.pilot_journal
    else:
        client = build_kiwoom_rest_execution_client(
            environ=_general_env(tmp_path, live=True), session=session, root=tmp_path,
            runtime_commit_hash=COMMIT, host_id=HOST, worktree_clean=True, now=lambda: NOW,
        )
        client._capture_account_state = lambda include_history: {
            "accounts": [ACCOUNT], "overview": {"orderable_cash": 1_000_000},
            "holdings": [], "open_orders": [], "history": [],
        }
        journal = client.order_journal
    def guard(_authorized):
        if failure == "guard_error":
            raise RuntimeError("guard read failed")
        return failure not in {"guard_false", "record_error"}
    client._pre_submit_guard = guard
    if failure == "record_error":
        client._order_result_recorder = lambda *_args: (_ for _ in ()).throw(OSError("disk failed"))
    kwargs = dict(account_no=ACCOUNT, code=SYMBOL, side="buy", qty=1,
                  price=70_000, rqname="pre-transport-once", **extra)
    result = _submit_with_evidence(client, **kwargs)
    unresolved = failure in {"post_timeout", "record_error"}
    assert journal.has_unresolved() is unresolved
    assert result["submitted"] is (failure == "post_timeout")
    assert len(session.calls) == (3 if failure == "post_timeout" else 2)
    with sqlite3.connect(journal.path) as connection:
        status, proof = connection.execute("SELECT status, rejection_json FROM rest_pilot_order_intents").fetchone()
    assert status == ("RESERVED" if unresolved else "NOT_SENT")
    if not unresolved:
        assert json.loads(proof)["order_transport_started"] is False
        if mode == "pilot":
            # No automatic rearm: the pilot's single-use authority stays consumed.
            assert client._journal_unresolved() is True
    journal.initialize()  # Restart must preserve the outcome and no-replay key.
    prior_calls = len(session.calls)
    assert _submit_with_evidence(client, **kwargs)["accepted"] is False
    assert len(session.calls) == prior_calls
    if mode == "general":
        client._runtime_lock.release()


def test_not_sent_upgrade_preserves_existing_rejection_evidence(tmp_path: Path) -> None:
    journal = RestLivePilotOrderJournal(tmp_path / "existing.sqlite3")
    journal.initialize()
    pending = execution_factory._PendingAuthorization("auth", "nonce", "hash", "buy", SYMBOL, "key", NOW)
    payload = {"authorization_id": "auth"}
    assert journal.reserve(key="key", payload=payload, authorization=pending, now=NOW)
    journal.mark_rejected(key="key", authorization_id="auth", now=NOW, result={
        "status": "REJECTED", "accepted": False, "submitted": False,
        "ret_code": 20, "idempotency_key": "key", "authorization_id": "auth",
    })
    with sqlite3.connect(journal.path) as connection:
        before = connection.execute("SELECT * FROM rest_pilot_order_intents").fetchall()
        # Recreate the actual preceding v1 CHECK, retaining all rejection evidence.
        schema = connection.execute("SELECT sql FROM sqlite_master WHERE name='rest_pilot_order_intents'").fetchone()[0]
        indexes = connection.execute("SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name='rest_pilot_order_intents' AND sql IS NOT NULL").fetchall()
        connection.execute("ALTER TABLE rest_pilot_order_intents RENAME TO previous_rows")
        connection.execute(schema.replace(", 'NOT_SENT'", ""))
        connection.execute("INSERT INTO rest_pilot_order_intents SELECT * FROM previous_rows")
        connection.execute("DROP TABLE previous_rows")
        for (sql,) in indexes:
            connection.execute(sql)
    journal.initialize()
    with sqlite3.connect(journal.path) as connection:
        assert connection.execute("SELECT * FROM rest_pilot_order_intents").fetchall() == before
        RestLivePilotOrderJournal._validate_schema(connection)
    assert not journal.reserve(key="key", payload=payload, authorization=pending, now=NOW)


@pytest.mark.parametrize("change", [
    {"order_transport_started": True}, {"submitted": True},
    {"idempotency_key": "other"}, {"order_no": "42"}, {"http_status": 408},
])
def test_not_sent_refuses_ambiguous_or_unbound_evidence(tmp_path: Path, change) -> None:
    journal = RestLivePilotOrderJournal(tmp_path / "proof.sqlite3")
    journal.initialize()
    pending = execution_factory._PendingAuthorization("auth", "nonce", "hash", "buy", SYMBOL, "key", NOW)
    assert journal.reserve(key="key", payload={"authorization_id": "auth"}, authorization=pending, now=NOW)
    result = {"status": "NOT_SENT", "accepted": False, "submitted": False,
              "order_transport_started": False, "blocked_status": "PRE_SUBMIT_REVALIDATION_REQUIRED",
              "idempotency_key": "key", "authorization_id": "auth", **change}
    with pytest.raises(RuntimeError, match="pre-transport"):
        journal.mark_not_sent(key="key", authorization_id="auth", result=result, now=NOW)
    assert journal.has_unresolved()


def _strategy_adapter(tmp_path: Path, session, *, cap=100_000):
    journal = RestLivePilotOrderJournal(tmp_path / "strategies.sqlite3")
    journal.initialize()
    client = KiwoomRestLiveGeneralClient(
        execution_factory.KiwoomRestExecutionConfig.from_env(_general_env(tmp_path, live=True)),
        session=session, account_no=ACCOUNT, host_id=HOST,
        symbol_allowlist=frozenset({SYMBOL, OTHER_SYMBOL}), allow_all_symbols=False,
        runtime_commit_hash=COMMIT, order_journal=journal, authority_nonce="test-strategies",
        symbol_allowlist_id="test", symbol_allowlist_fingerprint="test",
        symbol_allowlist_source_commit=COMMIT, durable_buy_brake_path=tmp_path / "brake",
        project_root=tmp_path, now=lambda: NOW, strategy_planning_capital=cap,
        strategy_registry={"enabled": True, "instances": [
            {"id": owner, "new_buys": True} for owner in ("legacy", "chart-no-symmetric-v1")
        ]},
    )
    client._capture_account_state = lambda include_history: {
        "accounts": [ACCOUNT], "overview": {"orderable_cash": 100_000},
        "holdings": [], "open_orders": [], "history": [],
    }
    return client


def test_adapter_strategy_admission_is_atomic_with_canonical_journal(tmp_path: Path) -> None:
    session = _QueueSession()
    client = _strategy_adapter(tmp_path, session)
    intents = [_fixture_intent(tmp_path,
        account_no=ACCOUNT, code=code, side="buy", qty=1, price=70_000, hoga="00",
        order_no="", idempotency_key=f"strategy/{owner}/entry",
    ) for owner, code in (("legacy", SYMBOL), ("chart-no-symmetric-v1", OTHER_SYMBOL))]
    # Both decisions can precede the first reservation; cash must still be atomic.
    authorized = [client._authorize_order(intent) for intent in intents]
    def reserve(index):
        intent = intents[index]
        payload = {name: getattr(intent, name) for name in (
            "account_no", "code", "side", "qty", "price", "idempotency_key", "entry_context")}
        payload["authorization_id"] = authorized[index].authorization_id
        return client._reserve_order(intent.idempotency_key, payload)
    assert reserve(0)
    with pytest.raises(ValueError, match="shared_account"):
        reserve(1)
    with sqlite3.connect(client.order_journal.path) as connection:
        assert connection.execute("SELECT idempotency_key FROM rest_pilot_order_intents").fetchall() == [(intents[0].idempotency_key,)]
        assert connection.execute("SELECT code, owner FROM strategy_symbol_owners").fetchall() == [(SYMBOL, "legacy")]
        assert connection.execute("SELECT count(*) FROM strategy_cash_reservations").fetchone()[0] == 1
    assert session.calls == []


@pytest.mark.parametrize("side", ["buy", "sell", "cancel_buy", "cancel_sell"])
@pytest.mark.parametrize("missing_policy", ["chart_key", "foreign_owner"])
def test_absent_strategy_registry_cannot_bypass_owner_admission(tmp_path: Path, side: str, missing_policy: str) -> None:
    session = _QueueSession()
    client = _strategy_adapter(tmp_path, session)
    client._strategy_registry = None
    state = {
        "overview": {"orderable_cash": 100_000},
        "holdings": [{"code": SYMBOL, "qty": 1, "sellable_qty": 1}],
        "open_orders": [{"order_no": "42", "code": SYMBOL, "remaining_qty": 1}],
    }
    client._capture_account_state = lambda include_history: state
    key = "legacy-action"
    if missing_policy == "chart_key":
        key = "strategy/chart-no-symmetric-v1/action"
    else:
        with sqlite3.connect(client.order_journal.path) as connection:
            execution_factory.strategy_instance_ledger.initialize(connection)
            connection.execute("INSERT INTO strategy_account VALUES (1, ?)", (ACCOUNT,))
            connection.execute("INSERT INTO strategy_symbol_owners (code, owner) VALUES (?, ?)", (SYMBOL, "chart-no-symmetric-v1"))
    intent = _fixture_intent(tmp_path, account_no=ACCOUNT, code=SYMBOL, side=side,
        qty=1, price=70_000, hoga="00", order_no="42", idempotency_key=key)
    assert not client._validate_intent_against_state(intent, state)
    assert client._authorize_order(intent) is None
    assert not client.order_journal.has_unresolved()
    assert session.calls == []


@pytest.mark.parametrize("claim_timing", ["before_reservation", "before_transport"])
def test_absent_registry_rechecks_owner_after_authorization(tmp_path: Path, claim_timing: str) -> None:
    session = _QueueSession()
    client = _strategy_adapter(tmp_path, session)
    client._strategy_registry = None
    intent = _fixture_intent(tmp_path, account_no=ACCOUNT, code=SYMBOL, side="buy",
        qty=1, price=70_000, hoga="00", order_no="", idempotency_key="legacy-entry")
    authorized = client._authorize_order(intent)
    assert authorized is not None  # No-ledger legacy authorization is unchanged.
    payload = {name: getattr(intent, name) for name in (
        "account_no", "code", "side", "qty", "price", "idempotency_key", "entry_context")}
    payload["authorization_id"] = authorized.authorization_id
    if claim_timing == "before_transport":
        assert client._reserve_order(intent.idempotency_key, payload)
    with sqlite3.connect(client.order_journal.path) as connection:
        execution_factory.strategy_instance_ledger.initialize(connection)
        connection.execute("INSERT INTO strategy_account VALUES (1, ?)", (ACCOUNT,))
        connection.execute("INSERT INTO strategy_symbol_owners (code, owner) VALUES (?, ?)", (SYMBOL, "chart-no-symmetric-v1"))
    if claim_timing == "before_reservation":
        with pytest.raises(ValueError, match="strategy identity"):
            client._reserve_order(intent.idempotency_key, payload)
        assert not client.order_journal.has_unresolved()  # Journal insert rolls back.
    else:
        assert not client._pre_submit_order(authorized)
    assert session.calls == []


@pytest.mark.parametrize("registry_state", ["enabled", "disabled", "absent"])
def test_adapter_recovers_holding_owner_from_reopened_journal(tmp_path: Path, monkeypatch, registry_state: str) -> None:
    from domains.execution.account_service_application import AccountService
    from domains.position.position_service_application import PositionService
    from domains.position.position_store_infra import PositionStore

    session = _QueueSession()
    client = _strategy_adapter(tmp_path, session)
    chart = execution_factory.strategy_instance_ledger.CHART
    intent = _fixture_intent(tmp_path, account_no=ACCOUNT, code=SYMBOL, side="buy", qty=1,
        price=70_000, hoga="00", order_no="", idempotency_key=f"strategy/{chart}/entry")
    auth = client._authorize_order(intent)
    assert client._reserve_order(intent.idempotency_key, {
        "account_no": ACCOUNT, "code": SYMBOL, "side": "buy", "qty": 1, "price": 70_000,
        "idempotency_key": intent.idempotency_key, "authorization_id": auth.authorization_id,
        "entry_context": intent.entry_context,
    })
    client.order_journal = RestLivePilotOrderJournal(client.order_journal.path)
    if registry_state == "disabled":
        client._strategy_registry["enabled"] = False
    elif registry_state == "absent":
        client._strategy_registry = None
    broker_rows = [{"account_no": ACCOUNT, "code": code, "qty": 1, "sellable_qty": 1,
                    "avg_price": 70_000} for code in (SYMBOL, OTHER_SYMBOL)]
    monkeypatch.setattr(execution_factory.KiwoomRestExecutionAdapter, "get_account_holdings",
                        lambda *args, **kwargs: broker_rows)
    monkeypatch.setattr(client, "get_account_numbers", lambda: [ACCOUNT])
    holdings = AccountService(client, account_no=ACCOUNT).get_holdings()
    assert [row["engine_id"] for row in holdings] == [chart, "legacy"]
    assert all("engine_id" not in row for row in broker_rows)
    positions = PositionService(PositionStore(tmp_path / "recovered-positions.json"))
    positions.replace_positions_from_account(holdings)
    assert positions.get_position(SYMBOL)["engine_id"] == chart
    assert not positions.get_position(SYMBOL).get("opened_at")
    assert not positions.get_position(SYMBOL).get("partial_taken")
    before = positions.list_positions()
    with pytest.raises(ValueError, match="owner conflict"):
        positions.replace_positions_from_account([{**holdings[0], "engine_id": "legacy"}])
    assert positions.list_positions() == before
    with sqlite3.connect(client.order_journal.path) as connection:
        connection.execute("UPDATE strategy_account SET account='0000000000'")
    with pytest.raises(ValueError, match="account mismatch"):
        client.get_account_holdings(account_no=ACCOUNT)
    assert session.calls == []


@pytest.mark.parametrize("registry_present", [True, False])
def test_owner_projection_without_strategy_history_defaults_to_legacy(tmp_path: Path, monkeypatch, registry_present: bool) -> None:
    from domains.position.position_service_application import PositionService
    from domains.position.position_store_infra import PositionStore
    from domains.longterm.execution_policy_domain import is_longterm_owned, is_shortterm_owned
    client = _strategy_adapter(tmp_path, _QueueSession())
    if not registry_present:
        client._strategy_registry = None
    monkeypatch.setattr(execution_factory.KiwoomRestExecutionAdapter, "get_account_holdings",
        lambda *args, **kwargs: [{"account_no": ACCOUNT, "code": SYMBOL, "qty": 1}])
    projected = client.get_account_holdings(account_no=ACCOUNT)
    assert projected[0].get("engine_id", "legacy") == "legacy"
    positions = PositionService(PositionStore(tmp_path / "historical-longterm.json"))
    positions.replace_positions_from_account([{"code": SYMBOL, "qty": 1, "engine_id": "longterm",
                                             "strategy_scope": "longterm", "stop_loss": 60000}])
    positions.replace_positions_from_account(projected)
    preserved = positions.get_position(SYMBOL)
    assert preserved["engine_id"] == "longterm"
    assert preserved["stop_loss"] == 60000
    assert is_longterm_owned(preserved) and not is_shortterm_owned(preserved)
    for conflicting in ("chart-no-symmetric-v1", "unregistered"):
        with pytest.raises(ValueError, match="owner conflict"):
            positions.replace_positions_from_account([{**projected[0], "engine_id": conflicting}])
        assert positions.get_position(SYMBOL) == preserved
    with sqlite3.connect(client.order_journal.path) as connection:
        connection.execute("CREATE TABLE strategy_symbol_owners (code TEXT, owner TEXT)")
    with pytest.raises(ValueError, match="incomplete"):
        client.get_account_holdings(account_no=ACCOUNT)


@pytest.mark.parametrize("prior", [{"engine_id": "unregistered"}, {"engine_id": "longterm"}])
def test_owner_projection_rejects_unproven_cached_lane(tmp_path: Path, prior: dict) -> None:
    from domains.position.position_service_application import PositionService
    from domains.position.position_store_infra import PositionStore
    store = PositionStore(tmp_path / "unknown-owner.json")
    cached = {"code": SYMBOL, "qty": 1, **prior}
    store.save({"positions": {SYMBOL: cached}})
    positions = PositionService(store)
    with pytest.raises(ValueError, match="owner conflict"):
        positions.replace_positions_from_account([{"code": SYMBOL, "qty": 1, "engine_id": "legacy"}])
    assert positions.get_position(SYMBOL) == cached


def test_cancel_retry_only_after_proven_not_sent_and_remains_atomic(tmp_path: Path) -> None:
    journal = RestLivePilotOrderJournal(tmp_path / "cancel.sqlite3")
    journal.initialize()
    def reserve(key):
        pending = execution_factory._PendingAuthorization(key, "authority", "hash", "cancel_sell", SYMBOL, "42", NOW)
        return journal.reserve(key=key, payload={"authorization_id": key}, authorization=pending, now=NOW)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(reserve, ["attempt-a", "attempt-b"]))
    assert sum(results) == 1  # Different keys cannot race through the original-order index.
    winner = ["attempt-a", "attempt-b"][results.index(True)]
    assert not reserve("attempt-c")
    journal.mark_not_sent(key=winner, authorization_id=winner, now=NOW, result={
        "status": "NOT_SENT", "accepted": False, "submitted": False,
        "order_transport_started": False, "blocked_status": "PRE_SUBMIT_REVALIDATION_REQUIRED",
        "idempotency_key": winner, "authorization_id": winner,
    })
    journal.initialize()  # Existing rows survive restart/migration, including replay evidence.
    assert not reserve(winner)
    assert reserve("attempt-c")
    journal.mark_submitted(key="attempt-c", authorization_id="attempt-c", broker_order_no="43", now=NOW)
    assert not reserve("attempt-d")
    with sqlite3.connect(journal.path) as connection:
        assert connection.execute("SELECT idempotency_key, status FROM rest_pilot_order_intents ORDER BY created_at, idempotency_key").fetchall() == [
            (winner, "NOT_SENT"), ("attempt-c", "SUBMITTED")]


def test_adapter_rechecks_strategy_cap_and_releases_only_not_sent_reservation(tmp_path: Path) -> None:
    session = _QueueSession(
        _Response({"return_code": 0, "token": "token", "expires_dt": "20260716150000"}),
        _Response({"return_code": 0, "acctNo": [ACCOUNT]}),
        _Response({"return_code": 0, "acctNo": [ACCOUNT]}),
        _Response({"return_code": 0, "ord_no": "42"}),
    )
    client = _strategy_adapter(tmp_path, session)
    captures = [0]
    def state(include_history):
        captures[0] += 1
        # A fresh holding appears after reservation; cash alone still passes.
        holdings = ([{"code": OTHER_SYMBOL, "qty": 1, "avg_price": 40_000, "sellable_qty": 1}]
                    if captures[0] == 3 else [])
        return {"accounts": [ACCOUNT], "overview": {"orderable_cash": 100_000},
                "holdings": holdings, "open_orders": [], "history": []}
    client._capture_account_state = state
    args = dict(account_no=ACCOUNT, code=SYMBOL, side="buy", qty=1, price=70_000)
    first_key = "strategy/chart-no-symmetric-v1/entry"
    first = _submit_with_evidence(client, **args, rqname=first_key)
    assert first["status"] == "PRE_SUBMIT_REVALIDATION_REQUIRED"
    assert len(session.calls) == 2
    assert not client.order_journal.has_unresolved()
    second = _submit_with_evidence(client, **args, rqname="strategy/legacy/entry")
    assert second["status"] == "SUBMITTED"
    with sqlite3.connect(client.order_journal.path) as connection:
        assert connection.execute("SELECT status FROM rest_pilot_order_intents WHERE idempotency_key=?", (first_key,)).fetchone()[0] == "NOT_SENT"
        assert connection.execute("SELECT closed FROM strategy_cash_reservations WHERE intent_key=?", (first_key,)).fetchone()[0] == 1
        assert connection.execute("SELECT owner FROM strategy_symbol_owners WHERE code=?", (SYMBOL,)).fetchone()[0] == "legacy"
    assert len(session.calls) == 4  # Exactly one fake order transport call.


def test_journal_terminal_extension_preserves_old_rows_and_rollback_queries(tmp_path: Path, monkeypatch) -> None:
    journal = RestLivePilotOrderJournal(tmp_path / "old.sqlite3")
    with monkeypatch.context() as patch:
        patch.setattr(RestLivePilotOrderJournal, "_enable_terminal_rejections", staticmethod(lambda connection: None))
        journal.initialize()
    pending = execution_factory._PendingAuthorization("auth", "nonce", "hash", "buy", SYMBOL, "key", NOW)
    payload = {"authorization_id": "auth"}
    assert journal.reserve(key="key", payload=payload, authorization=pending, now=NOW)
    journal.initialize()
    journal.mark_rejected(key="key", authorization_id="auth", now=NOW, result={
        "status": "REJECTED", "accepted": False, "submitted": False,
        "ret_code": 20, "idempotency_key": "key", "authorization_id": "auth",
    })
    journal.initialize()
    with sqlite3.connect(journal.path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        row = connection.execute("SELECT payload_hash, status FROM rest_pilot_order_intents").fetchone()
        assert row == (journal._payload_hash(payload), "REJECTED")
        # These are the old runtime and deployment reconciliation queries.
        assert connection.execute("SELECT 1 FROM rest_pilot_order_intents WHERE status='RESERVED'").fetchone() is None
        RestLivePilotOrderJournal._validate_schema(connection)
    assert not journal.reserve(key="key", payload=payload, authorization=pending, now=NOW)


@pytest.mark.parametrize("override", [
    {"ret_code": 0}, {"ret_code": None}, {"ret_code": True},
    {"submitted": True}, {"ord_no": "123"}, {"authorization_id": "other"},
    {"idempotency_key": "other"}, {"status": "RECONCILIATION_REQUIRED"},
    {"http_status": 408}, {"http_status": 500}, {"http_status": "200"},
])
def test_rejection_cannot_clear_ambiguous_or_mismatched_reservation(tmp_path: Path, override: dict) -> None:
    journal = RestLivePilotOrderJournal(tmp_path / "journal.sqlite3")
    journal.initialize()
    pending = execution_factory._PendingAuthorization("auth", "nonce", "hash", "buy", SYMBOL, "key", NOW)
    assert journal.reserve(key="key", payload={"authorization_id": "auth"}, authorization=pending, now=NOW)
    with pytest.raises(RuntimeError):
        journal.mark_rejected(key="key", authorization_id="auth", now=NOW, result={
            "status": "REJECTED", "accepted": False, "submitted": False,
            "ret_code": 20, "idempotency_key": "key", "authorization_id": "auth", **override,
        })
    assert journal.has_unresolved()


def test_live_builder_rejects_noncanonical_journal_paths(tmp_path: Path) -> None:
    env = _env(tmp_path, live=True)
    env["KIWOOM_REST_PILOT_ORDER_JOURNAL_PATH"] = str(tmp_path / "other.sqlite3")

    with pytest.raises(RuntimeError, match="canonical host-local SQLite paths"):
        build_kiwoom_rest_execution_client(
            environ=env,
            session=_QueueSession(),
            market_data_client=None,
            root=tmp_path,
            runtime_commit_hash=COMMIT,
            host_id=HOST,
            worktree_clean=True,
            now=lambda: NOW,
        )


def test_live_builder_allows_only_one_runtime_lock_owner(tmp_path: Path) -> None:
    first = build_kiwoom_rest_execution_client(
        environ=_env(tmp_path, live=True),
        session=_QueueSession(),
        market_data_client=None,
        root=tmp_path,
        runtime_commit_hash=COMMIT,
        host_id=HOST,
        worktree_clean=True,
        now=lambda: NOW,
    )
    try:
        with pytest.raises(RuntimeError, match="already owns this host lock"):
            build_kiwoom_rest_execution_client(
                environ=_env(tmp_path, live=True),
                session=_QueueSession(),
                market_data_client=None,
                root=tmp_path,
                runtime_commit_hash=COMMIT,
                host_id=HOST,
                worktree_clean=True,
                now=lambda: NOW,
            )
    finally:
        first._runtime_lock.release()
