"""Prepare a fenced handoff with the sealed target client; never submit orders."""
from __future__ import annotations

import json
import os
import sys
import contextlib
import socket
import time
import urllib.error
from urllib.parse import urlsplit
from dataclasses import replace
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.execution.kiwoom_rest_execution_adapter import KST, READ_API_TARGETS, KiwoomRestExecutionAdapter, KiwoomRestExecutionConfig
from domains.execution.kiwoom_rest_execution_factory import _NoRetryRateLimitedSession, _ProcessFileLock, build_kiwoom_rest_execution_client
from domains.execution.order_store_infra import OrderStore
from domains.market_data.provider_factory import load_key_value_env
from domains.market_data.kiwoom_rest_client import KiwoomRestNetworkError, RATE_LIMIT_RETURN_CODES


class HandoffReadSession(_NoRetryRateLimitedSession):
    """Retry only deployment account reads, never order or reconciliation actions."""

    def post(self, url, *, headers, json, timeout):
        path = urlsplit(url).path
        if (headers.get('api-id'), path) not in READ_API_TARGETS and path != '/oauth2/token':
            raise ValueError('handoff transport requires an allowlisted broker read')
        # Three 15s reads plus 2s/4s backoff and rate-limit pacing stay below
        # one minute. Bound each read rather than replaying account preparation,
        # which can update canonical reconciliation stores.
        deadline = time.monotonic() + 55
        for attempt in range(3):
            try:
                response = super().post(url, headers=headers, json=json,
                    timeout=min(float(timeout), 15, max(0.1, deadline - time.monotonic())))
            except (TimeoutError, ConnectionError, KiwoomRestNetworkError, urllib.error.URLError):
                if attempt == 2:
                    raise
            else:
                try:
                    payload = response.json()
                except (ValueError, TypeError):
                    payload = {}
                code = str(payload.get('return_code')) if isinstance(payload, dict) else ''
                transient = (response.status_code in {408, 429, 500, 502, 503, 504}
                             or (200 <= response.status_code < 300
                                 and code in {str(value) for value in RATE_LIMIT_RETURN_CODES}))
                if not transient or attempt == 2:
                    return response
                close = getattr(response, 'close', None)
                if close:
                    close()
            delay = (2, 4)[attempt]
            if time.monotonic() + delay >= deadline:
                raise TimeoutError('handoff broker read retry budget exhausted')
            time.sleep(delay)


def target_account_checks(target, service_factory) -> list[dict]:
    if target.config.live_orders_enabled:
        raise ValueError("handoff account helper requires disabled order submission")
    preflight = target.preflight_account()
    if (preflight.get("ok") is not True or preflight.get("reconciliation_required") is not False
        or preflight.get("account_match") is not True or preflight.get("server_mode") != "real"
        or preflight.get("financial_snapshot_ready") is not True):
        # Log only readiness fields, never credentials, account numbers or
        # arbitrary provider response text, so a failed handoff is diagnosable.
        readiness = {key: preflight.get(key) if isinstance(preflight.get(key), bool) else None for key in
                     ("ok", "reconciliation_required", "account_match", "financial_snapshot_ready")}
        readiness["real_server"] = preflight.get("server_mode") == "real"
        raise ValueError("target account reconciliation remains incomplete: " +
                         json.dumps(readiness, sort_keys=True))
    def account_matches(payload):
        resolved = str(payload.get("resolved_account_no") or "").strip()
        digits = "".join(c for c in resolved if c.isdigit())
        intended = target.intended_account_no
        return resolved == intended or ("*" in resolved and bool(digits) and intended.endswith(digits))
    with contextlib.redirect_stdout(sys.stderr):
        service = service_factory(client=target)
        if not account_matches(service.get_account_auth_status()):
            raise ValueError("target resolved account identity mismatch")
        prepare = service.prepare_account_session()
        auth = service.get_account_auth_status()
    if not account_matches(prepare) or not account_matches(auth):
        raise ValueError("target prepared account identity mismatch")
    return [{"name": "account_prepare", "ok": prepare.get("prepare_completed") is True, "data": prepare},
            {"name": "account_auth_status", "ok": auth.get("auth_status") == "ready", "data": auth}]


def _prepare_main() -> dict:
    expected_commit = sys.argv[1]
    read_only = sys.argv[2:] == ['--read-only-preflight']
    actual_commit = Path("/opt/kstock/source-commit").read_text(encoding="utf-8").strip()
    if len(expected_commit) != 40 or actual_commit != expected_commit:
        raise ValueError("sealed target image identity mismatch")
    # The old client cannot interpret this endpoint. Reconcile using target
    # code, then obtain actual target account readiness behind both fences.
    if not read_only and not all((ROOT / "tmp" / name).is_file() for name in
               ("live_new_buys.paused", "linux_autotrade.paused")):
        raise ValueError("handoff BUY fences are required")
    env = dict(os.environ)
    load_key_value_env(ROOT / "kiwoom.rest.execution.env", required=True, environ=env)
    if str(env.get("KIWOOM_REST_TRADING_USE_MARKET_DATA_CREDENTIALS", "")).lower() in {"1", "true", "yes", "on"}:
        load_key_value_env(ROOT / "kiwoom.rest.env", required=True, environ=env)
        for field in ("APP_KEY", "APP_SECRET"):
            if not env.get("KIWOOM_REST_TRADING_" + field):
                env["KIWOOM_REST_TRADING_" + field] = env.get("KIWOOM_REST_" + field) or env.get("KIWOM_REST_" + field, "")
    config = replace(KiwoomRestExecutionConfig.from_env(env), live_orders_enabled=False)
    journal_path = Path(env.get("KIWOOM_REST_TRADING_ORDER_JOURNAL_PATH") or "cache/rest_live_orders.sqlite3")
    if not journal_path.is_absolute():
        journal_path = ROOT / journal_path
    if (config.execution_mode != "general"
        or journal_path.resolve() != (ROOT / "cache/rest_live_orders.sqlite3").resolve()
        or journal_path.is_symlink() or not journal_path.is_file()
        or env.get("KIWOOM_REST_TRADING_COMMIT_HASH") != actual_commit
        or env.get("KIWOOM_REST_TRADING_HOST_ID") != socket.gethostname()):
        raise ValueError("target general runtime configuration identity mismatch")
    reader = KiwoomRestExecutionAdapter(config, session=HandoffReadSession(requests_per_second=1))
    account_no = str(env.get("KIWOOM_REST_TRADING_ACCOUNT_NO") or "").strip()
    if not account_no.isdigit() or reader.get_account_numbers() != [account_no]:
        raise ValueError("fresh broker credential account identity mismatch")
    if read_only:
        # A preliminary availability/identity check while the current API owns
        # the stores. No client factory, OrderStore write or runtime lock here.
        # Live state can still change; only the later frozen receipts authorize
        # the handoff and compare exact positions/pending orders.
        overview = reader.get_account_overview(account_no=account_no)
        if overview.get('orderable_cash') is None:
            raise ValueError('broker financial snapshot is incomplete')
        reader.get_account_holdings(account_no=account_no)
        reader.get_open_orders(account_no=account_no)
        reader.get_recent_order_history(account_no=account_no)
        reader.get_order_history_details(account_no=account_no,
            order_date=datetime.now(KST).strftime('%Y%m%d'))
        return {'ok': True, 'read_only': True, 'orders_submitted': 0}
    store = OrderStore(ROOT / "cache/orders.json")
    session_date = datetime.now(KST).strftime("%Y%m%d")
    if any(str(row.get("broker_mode")).lower() == "real" and row.get("account_no") == account_no
           and str(row.get("ts"))[:10].replace("-", "") == session_date for row in store.list_pending()):
        store.apply_order_history(reader.get_order_history_details(account_no=account_no, order_date=session_date))
    env["KIWOOM_REST_TRADING_LIVE_ORDERS"] = "0"
    target = build_kiwoom_rest_execution_client(environ=env, root=ROOT, runtime_commit_hash=actual_commit,
        host_id=socket.gethostname(),
        session=HandoffReadSession(requests_per_second=1))
    # This is the target client's real financial/account/journal preflight,
    # not a synthesized readiness flag derived from an absent open order.
    sys.path.insert(0, str(ROOT / "platform/api"))
    from web_shell_service import WebShellService
    target_checks = target_account_checks(target, WebShellService)
    report = json.load(sys.stdin)
    checks = [row for row in report.get("endpoint_checks", [])
              if row.get("name") not in {"account_prepare", "account_auth_status"}]
    checks += target_checks
    report["endpoint_checks"] = checks
    return report


def main() -> None:
    # No second API may share runtime ownership during canonical reconciliation.
    read_only = sys.argv[2:] == ['--read-only-preflight']
    lock = None if read_only else _ProcessFileLock(ROOT / "cache/rest_live_runtime.lock")
    try:
        # Optional Windows/OpenAPI imports can print warnings on Linux even
        # when the explicitly supplied REST client is valid. Keep them off the
        # machine-readable report channel, including import-time diagnostics.
        with contextlib.redirect_stdout(sys.stderr):
            report = _prepare_main()
    except Exception as exc:
        if read_only:
            # Provider messages can contain private account/credential values.
            raise SystemExit('Read-only broker preflight failed: ' + type(exc).__name__) from None
        raise
    finally:
        if lock is not None:
            lock.release()
    print(json.dumps(report, ensure_ascii=True))


if __name__ == "__main__":
    main()
