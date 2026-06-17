from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE_URL = os.environ.get("KIWOM_API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
DEFAULT_TIMEOUT = 20.0

HttpRequest = Callable[[str, str, float], dict[str, Any]]


@dataclass
class EndpointCheck:
    name: str
    ok: bool
    summary: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class TradeReadinessReport:
    trade_available: bool
    endpoint_checks: list[EndpointCheck]
    blockers: list[str]
    warnings: list[str]
    position_summary: dict[str, int]
    order_summary: dict[str, int]
    candidate_summary: dict[str, Any]


def request_json(method: str, path: str, timeout: float) -> dict[str, Any]:
    url = f"{DEFAULT_BASE_URL}{path}"
    body = b"{}" if method.upper() == "POST" else None
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {error.code}: {raw[:300]}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(str(error.reason)) from error
    if not raw.strip():
        return {}
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise RuntimeError(f"JSON object response expected from {path}")
    return parsed


def _unwrap_data(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("data")
    if isinstance(data, dict):
        return data
    return payload


def _rows_from_cache(payload: Any, key: str) -> list[dict[str, Any]]:
    if isinstance(payload, dict) and key in payload:
        payload = payload[key]
    if isinstance(payload, dict):
        rows = list(payload.values())
    elif isinstance(payload, list):
        rows = payload
    else:
        rows = []
    return [row for row in rows if isinstance(row, dict)]


def _read_cache_rows(cache_dir: Path, file_name: str, key: str) -> tuple[list[dict[str, Any]], str | None]:
    path = cache_dir / file_name
    if not path.exists():
        return [], f"{path} 파일이 없습니다."
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as error:  # noqa: BLE001 - readiness scripts should report all local file failures.
        return [], f"{path} 파일을 읽지 못했습니다: {error}"
    return _rows_from_cache(payload, key), None


def _is_open_position(row: dict[str, Any]) -> bool:
    status = str(row.get("status") or "").upper()
    qty = _to_float(row.get("qty")) or 0.0
    return qty > 0 and status not in {"CLOSED", "SOLD", "EXITED"}


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _position_name(row: dict[str, Any]) -> str:
    code = str(row.get("code") or row.get("symbol") or "UNKNOWN")
    name = str(row.get("name") or "").strip()
    return f"{code}({name})" if name else code


def _is_auto_managed_position(row: dict[str, Any]) -> bool:
    group_key = str(row.get("group_key") or "").strip()
    if group_key:
        return True
    last_action = str(row.get("last_action") or "").upper()
    return last_action in {"BUY", "RULE_ENGINE_BUY", "TARGET_1", "TARGET_2", "STOP_LOSS"}


def inspect_positions(rows: list[dict[str, Any]]) -> tuple[dict[str, int], list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    open_positions = [row for row in rows if _is_open_position(row)]
    for row in open_positions:
        missing = [field for field in ("stop_loss", "target_1", "target_2") if _to_float(row.get(field)) is None]
        if missing:
            message = f"OPEN 포지션 {_position_name(row)}의 {('/'.join(missing))} 값이 없습니다."
            if _is_auto_managed_position(row):
                blockers.append(message)
            else:
                warnings.append(f"수동/기존 보유로 판단되어 자동매도 기준 없이 감시만 합니다: {message}")
    return {
        "total": len(rows),
        "open": len(open_positions),
        "missing_risk": len(blockers),
    }, blockers, warnings


def _is_real_order(row: dict[str, Any]) -> bool:
    mode = str(row.get("broker_mode") or row.get("mode") or "").lower()
    if mode == "real":
        return True
    metadata = row.get("metadata")
    return isinstance(metadata, dict) and bool(metadata.get("account_no"))


def inspect_orders(rows: list[dict[str, Any]]) -> tuple[dict[str, int], list[str], list[str]]:
    real_orders = [row for row in rows if _is_real_order(row)]
    summary = {
        "total": len(rows),
        "real_total": len(real_orders),
        "filled": 0,
        "pending": 0,
        "rejected_or_failed": 0,
    }
    blockers: list[str] = []
    warnings: list[str] = []
    for row in real_orders:
        status = str(row.get("status") or row.get("order_status_text") or "").lower()
        normalized_status = str(row.get("normalized_status") or "").lower()
        status_values = {value for value in (status, normalized_status) if value}
        if "expired" in status_values:
            status = "failed"
        terminal_statuses = {"filled", "cancelled", "canceled", "expired", "rejected", "failed", "error"}
        is_terminal = bool(status_values & terminal_statuses)
        remaining_qty = _to_float(row.get("remaining_qty")) or 0.0
        fill_pending = (bool(row.get("fill_pending")) or remaining_qty > 0) and not is_terminal
        if fill_pending or any(token in status for token in ("pending", "submitted", "accepted", "working", "접수", "확인")):
            summary["pending"] += 1
            blockers.append("Live working orders remain. Cancel or reconcile them before premarket readiness.")
            remaining_text = int(remaining_qty) if remaining_qty.is_integer() else remaining_qty
            blockers.append(
                "REAL working order remains: "
                f"{row.get('code') or 'UNKNOWN'} {row.get('action') or ''} "
                f"order_no={row.get('order_no') or '--'} remaining_qty={remaining_text}. "
                "Use explicit live cancel if this order should not stay open."
            )
            if bool(row.get("cancel_requested")):
                warnings.append(
                    f"Cancel was requested but not confirmed yet: {row.get('code') or 'UNKNOWN'} order_no={row.get('order_no') or '--'}"
                )
        elif any(token in status for token in ("reject", "rejected", "fail", "failed", "error", "cancel", "거부", "취소")):
            summary["rejected_or_failed"] += 1
            warnings.append(f"실주문 {row.get('code') or 'UNKNOWN'} {row.get('action') or ''} 상태 확인 필요: {row.get('status') or row.get('order_status_text')}")
        else:
            summary["filled"] += 1
    return summary, blockers, warnings


def _candidate_rows_from_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict) and "data" in payload:
        payload = payload.get("data")
    if isinstance(payload, dict) and "candidates" in payload:
        payload = payload.get("candidates")
    if isinstance(payload, dict):
        rows = list(payload.values())
    elif isinstance(payload, list):
        rows = payload
    else:
        rows = []
    return [row for row in rows if isinstance(row, dict)]


def summarize_candidates(rows: list[dict[str, Any]]) -> dict[str, Any]:
    preflight_blockers: Counter[str] = Counter()
    status_counts: Counter[str] = Counter()
    setup_counts: Counter[str] = Counter()
    total = len(rows)
    runtime_now = 0
    preflight_ready = 0
    actionable = 0
    watch_exit = 0
    watch_tight = 0
    slow = 0

    for row in rows:
        runtime_status = str(row.get("runtime_execution_status") or row.get("execution_status") or "").lower()
        trade_plan = row.get("trade_plan") if isinstance(row.get("trade_plan"), dict) else {}
        trade_setup = str(row.get("trade_setup") or trade_plan.get("trade_setup") or "none")
        watch_level = str(row.get("watch_level") or "").upper()
        ready = bool(row.get("preflight_ready"))
        explicit_actionable = row.get("actionable")
        actionable_now = bool(explicit_actionable) if isinstance(explicit_actionable, bool) else bool(ready and runtime_status == "now")

        status_counts[runtime_status or "unknown"] += 1
        setup_counts[trade_setup or "none"] += 1
        if runtime_status == "now":
            runtime_now += 1
        if ready:
            preflight_ready += 1
        if actionable_now:
            actionable += 1
        if watch_level == "WATCH_EXIT":
            watch_exit += 1
        elif watch_level == "WATCH_TIGHT":
            watch_tight += 1
        elif watch_level == "SLOW":
            slow += 1

        raw_blockers = row.get("preflight_blockers")
        if isinstance(raw_blockers, list):
            for blocker in _normalize_reasons([str(item) for item in raw_blockers]):
                preflight_blockers[blocker] += 1

    return {
        "total": total,
        "runtime_now": runtime_now,
        "preflight_ready": preflight_ready,
        "actionable": actionable,
        "watch_exit": watch_exit,
        "watch_tight": watch_tight,
        "slow": slow,
        "status_counts": dict(status_counts),
        "setup_counts": dict(setup_counts),
        "top_preflight_blockers": dict(preflight_blockers.most_common(8)),
    }


def _endpoint(method: str, path: str, label: str, http_request: HttpRequest, timeout: float) -> EndpointCheck:
    try:
        payload = http_request(method, path, timeout)
        data = _unwrap_data(payload)
        ok_value = payload.get("ok")
        ok = ok_value is not False
        summary = _endpoint_summary(label, data, ok)
        return EndpointCheck(label, ok, summary, data)
    except Exception as error:  # noqa: BLE001 - endpoint check should continue and summarize all failures.
        return EndpointCheck(label, False, str(error), {})


def _endpoint_summary(label: str, data: dict[str, Any], ok: bool) -> str:
    if not ok:
        return "응답 ok=false"
    if label == "health":
        return f"ok={data.get('ok', True)} snapshot_items={data.get('snapshot_items', '--')} stale={data.get('snapshot_is_stale', '--')}"
    if label == "account_prepare":
        connected = data.get("connected", data.get("prepare_completed", "--"))
        next_step = data.get("next_step") or data.get("last_error") or ""
        return f"connected/prepared={connected}" + (f" next={next_step}" if next_step else "")
    if label == "account_auth_status":
        return f"connected={data.get('connected', '--')} server={data.get('server_mode', '--')} auth={data.get('auth_status', '--')}"
    if label == "autotrade_state":
        return (
            f"mode={data.get('mode', '--')} engine={data.get('engine_state', '--')} "
            f"start={data.get('start_available', '--')} live={data.get('live_trading_available', '--')}"
        )
    return "응답 정상"


def _normalize_reasons(reasons: list[str]) -> list[str]:
    normalized: list[str] = []
    for reason in reasons:
        for part in str(reason).replace("\n", ";").split(";"):
            cleaned = part.strip()
            if cleaned:
                normalized.append(cleaned)
    return list(dict.fromkeys(normalized))


def build_report(
    *,
    base_url: str = DEFAULT_BASE_URL,
    cache_dir: Path | str = PROJECT_ROOT / "cache",
    timeout: float = DEFAULT_TIMEOUT,
    http_request: HttpRequest | None = None,
) -> TradeReadinessReport:
    cache_path = Path(cache_dir)
    base = base_url.rstrip("/")

    def default_http(method: str, path: str, request_timeout: float) -> dict[str, Any]:
        url = f"{base}{path}"
        body = b"{}" if method.upper() == "POST" else None
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=body, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(request, timeout=request_timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as error:
            raw = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {error.code}: {raw[:300]}") from error
        except urllib.error.URLError as error:
            raise RuntimeError(str(error.reason)) from error
        return json.loads(raw) if raw.strip() else {}

    fetch = http_request or default_http
    endpoint_checks = [
        _endpoint("GET", "/health", "health", fetch, timeout),
        _endpoint("POST", "/api/account/prepare", "account_prepare", fetch, timeout),
        _endpoint("GET", "/api/account/auth-status", "account_auth_status", fetch, timeout),
        _endpoint("GET", "/api/autotrade/state", "autotrade_state", fetch, timeout),
    ]
    checks_by_name = {check.name: check for check in endpoint_checks}

    blockers: list[str] = []
    warnings: list[str] = []
    for check in endpoint_checks:
        if not check.ok:
            blockers.append(f"{check.name} 실패: {check.summary}")

    health = checks_by_name["health"].data
    account = checks_by_name["account_auth_status"].data
    state = checks_by_name["autotrade_state"].data
    readiness = state.get("readiness") if isinstance(state.get("readiness"), dict) else {}

    if health and health.get("ok") is False:
        blockers.append("/health ok=false")
    if health and health.get("snapshot_is_stale") is True:
        blockers.append(f"스캔 스냅샷이 오래되었습니다: {health.get('snapshot_age_minutes', '--')}분")

    if account:
        if not account.get("connected"):
            blockers.append("키움/API 계좌 세션이 연결되어 있지 않습니다.")
        if account.get("server_mode") != "real":
            blockers.append(f"실서버 세션이 아닙니다: server_mode={account.get('server_mode') or '--'}")
        if account.get("auth_status") != "ready":
            blockers.append(f"계좌 인증 상태가 ready가 아닙니다: auth_status={account.get('auth_status') or '--'}")
        if not account.get("resolved_account_no"):
            blockers.append("확정된 실계좌 번호가 없습니다.")
        if not account.get("password_configured"):
            blockers.append("4자리 계좌 비밀번호가 적용되어 있지 않습니다.")

    if state:
        live_blockers = readiness.get("live_blockers") if isinstance(readiness.get("live_blockers"), list) else []
        for blocker in live_blockers:
            blockers.append(str(blocker))
        if state.get("real_scan_fresh") is False:
            blockers.append(state.get("real_scan_reason") or "실거래 후보 스캔 갱신이 필요합니다.")
        elif state.get("snapshot_refresh_due") is True:
            warnings.append("후보 캐시는 운영상 재구성 대상이지만, 실거래 freshness 기준은 통과했습니다.")
        if state.get("live_trading_available") is False:
            blockers.append(state.get("live_trading_reason") or "live_trading_available=false")
        if readiness and readiness.get("live_ready") is False and not live_blockers:
            blockers.append("readiness.live_ready=false")
        if int(state.get("working_live_orders_count") or state.get("live_open_orders_count") or 0) > 0:
            blockers.append("Live working orders remain. Cancel or reconcile them before premarket readiness.")
        engine_active = bool(state.get("is_engine_active")) or str(state.get("engine_state") or "").upper() == "RUNNING"
        if not engine_active and state.get("start_available") is False:
            blockers.append(state.get("start_reason") or "start_available=false")

    positions, position_error = _read_cache_rows(cache_path, "positions.json", "positions")
    if position_error:
        blockers.append(position_error)
    position_summary, position_blockers, position_warnings = inspect_positions(positions)
    blockers.extend(position_blockers)
    warnings.extend(position_warnings)

    orders, order_error = _read_cache_rows(cache_path, "orders.json", "orders")
    if order_error:
        warnings.append(order_error)
    order_summary, order_blockers, order_warnings = inspect_orders(orders)
    blockers.extend(order_blockers)
    warnings.extend(order_warnings)

    candidate_summary = summarize_candidates([])
    try:
        candidate_payload = fetch("GET", "/api/autotrade/candidates?limit=100", timeout)
        candidate_rows = _candidate_rows_from_payload(candidate_payload)
        candidate_summary = summarize_candidates(candidate_rows)
        if candidate_summary["total"] <= 0:
            warnings.append("No autotrade candidates were returned.")
        elif candidate_summary["runtime_now"] <= 0:
            warnings.append("No runtime-now autotrade candidates were returned.")
        elif candidate_summary["actionable"] <= 0:
            top_blockers = candidate_summary.get("top_preflight_blockers") or {}
            if top_blockers:
                top_text = ", ".join(f"{key}={value}" for key, value in list(top_blockers.items())[:3])
            else:
                top_text = "none"
            warnings.append(f"No actionable autotrade candidates right now. Top preflight blockers: {top_text}")
    except Exception as error:  # noqa: BLE001 - readiness scripts should report all endpoint failures.
        warnings.append(f"autotrade_candidates check failed: {error}")

    unique_blockers = _normalize_reasons(blockers)
    unique_warnings = _normalize_reasons(warnings)
    return TradeReadinessReport(
        trade_available=not unique_blockers,
        endpoint_checks=endpoint_checks,
        blockers=unique_blockers,
        warnings=unique_warnings,
        position_summary=position_summary,
        order_summary=order_summary,
        candidate_summary=candidate_summary,
    )


def render_report(report: TradeReadinessReport) -> str:
    lines = [
        f"오늘 실거래 가능: {'예' if report.trade_available else '아니오'}",
        "",
        "Endpoint checks:",
    ]
    for check in report.endpoint_checks:
        marker = "OK" if check.ok else "FAIL"
        lines.append(f"- {marker} {check.name}: {check.summary}")
    lines.extend(
        [
            "",
            "Cache checks:",
            f"- positions: total={report.position_summary['total']} open={report.position_summary['open']} missing_risk={report.position_summary['missing_risk']}",
            f"- real orders: total={report.order_summary['real_total']} filled={report.order_summary['filled']} pending={report.order_summary['pending']} rejected_or_failed={report.order_summary['rejected_or_failed']}",
            "",
            "Candidate checks:",
            (
                f"- candidates: total={report.candidate_summary.get('total', 0)} "
                f"runtime_now={report.candidate_summary.get('runtime_now', 0)} "
                f"preflight_ready={report.candidate_summary.get('preflight_ready', 0)} "
                f"actionable={report.candidate_summary.get('actionable', 0)} "
                f"watch_exit={report.candidate_summary.get('watch_exit', 0)} "
                f"watch_tight={report.candidate_summary.get('watch_tight', 0)}"
            ),
            "",
            "불가 이유:" if report.blockers else "불가 이유: 없음",
        ]
    )
    lines.extend([f"- {item}" for item in report.blockers])
    lines.append("")
    lines.append("주의:" if report.warnings else "주의: 없음")
    lines.extend([f"- {item}" for item in report.warnings])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="오늘 실거래 가능성 endpoint/cache 검증")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"API base URL (default: {DEFAULT_BASE_URL})")
    parser.add_argument("--cache-dir", default=str(PROJECT_ROOT / "cache"), help="cache directory path")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="HTTP timeout seconds")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parser.parse_args(argv)

    report = build_report(base_url=args.base_url, cache_dir=Path(args.cache_dir), timeout=args.timeout)
    if args.json:
        print(
            json.dumps(
                {
                    "trade_available": report.trade_available,
                    "endpoint_checks": [check.__dict__ for check in report.endpoint_checks],
                    "blockers": report.blockers,
                    "warnings": report.warnings,
                    "position_summary": report.position_summary,
                    "order_summary": report.order_summary,
                    "candidate_summary": report.candidate_summary,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(render_report(report))
    return 0 if report.trade_available else 2


if __name__ == "__main__":
    raise SystemExit(main())
