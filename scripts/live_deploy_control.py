#!/usr/bin/env python3
"""Fail-closed controls used by the AWS live deploy harness."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.universe.tradable_core import TRADABLE_CORE_ID, load_tradable_core_codes


EXPECTED_SOURCE = "operator_approved_auto_3m"
EXPECTED_RISK_ACCEPTANCE = "operator_approved_current_core_no_costs_no_anomaly_history"
KST = ZoneInfo("Asia/Seoul")
SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")
POLICY_MAX_AGE = timedelta(hours=96)
POLICY_GENERATION_MAX_AGE = timedelta(hours=24)


def _unwrap(payload: Any) -> Any:
    if isinstance(payload, dict) and payload.get("ok") is False:
        raise RuntimeError(str(payload.get("message") or payload.get("error") or "API returned ok=false"))
    if isinstance(payload, dict) and "data" in payload:
        return payload["data"]
    return payload


def _request_json(
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    timeout: float = 30.0,
) -> Any:
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = Request(
        base_url.rstrip("/") + path,
        data=data,
        method=method,
        headers={"Accept": "application/json", "Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            return _unwrap(json.loads(response.read().decode("utf-8")))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} for {path}: {detail[:500]}") from exc
    except URLError as exc:
        raise RuntimeError(f"request failed for {path}: {exc.reason}") from exc


def _normalized_weights(payload: Any) -> dict[str, float]:
    if not isinstance(payload, dict):
        raise RuntimeError("candidate weights must be an object")
    weights = {
        field: float(payload.get(field))
        for field in ("rs", "pattern", "quality")
    }
    if not all(math.isfinite(value) and 0.0 <= value <= 100.0 for value in weights.values()):
        raise RuntimeError("candidate weights contain an invalid value")
    if abs(sum(weights.values()) - 100.0) > 0.001:
        raise RuntimeError("candidate weights must sum to 100")
    return weights


def set_new_buys_pause(*, base_url: str, enabled: bool, reason: str, timeout: float) -> dict[str, Any]:
    payload = _request_json(
        base_url,
        "/api/autotrade/new-buys-pause",
        method="POST",
        body={"enabled": enabled, "reason": reason, "source": "aws_deploy_harness"},
        timeout=timeout,
    )
    if not isinstance(payload, dict) or bool(payload.get("new_buys_paused")) is not enabled:
        raise RuntimeError("trading API did not confirm the requested new-buy pause state")
    return {
        "ok": True,
        "action": "new_buys_pause",
        "enabled": enabled,
        "reason": payload.get("new_buys_paused_reason"),
        "updated_at": payload.get("new_buys_paused_updated_at"),
    }


def _parse_session_date(value: str | date) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise RuntimeError("session date must use YYYY-MM-DD") from exc


def _previous_business_date(session_date: date) -> date:
    candidate = session_date - timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate -= timedelta(days=1)
    return candidate


def _policy_identity(payload: dict[str, Any]) -> dict[str, Any]:
    meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
    return {
        "window": "3m",
        "base_id": meta.get("base_id"),
        "membership_fingerprint": meta.get("membership_fingerprint"),
        "selected_weights": _normalized_weights(payload.get("selected_weights")),
    }


def _load_policy(path: Path, *, expected_sha256: str | None, expected_policy_id: str | None, session_date: date, now: datetime | None = None) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
        payload = json.loads(raw.decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"unable to read candidate weight policy: {path}") from exc
    actual_sha256 = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None:
        normalized_expected_sha = str(expected_sha256).strip().lower()
        if SHA256_PATTERN.fullmatch(normalized_expected_sha) is None or normalized_expected_sha != actual_sha256:
            raise RuntimeError("candidate weight policy artifact SHA-256 mismatch")
    if not isinstance(payload, dict) or payload.get("window") != "3m":
        raise RuntimeError("candidate weight policy must be a 3m object")
    if payload.get("automatic_daily_apply") is not True or payload.get("operator_override_required") is not True:
        raise RuntimeError("candidate weight policy is not approved for recurring live application")
    if payload.get("risk_acceptance") != EXPECTED_RISK_ACCEPTANCE:
        raise RuntimeError("candidate weight policy risk acceptance mismatch")
    observed_now = (now or datetime.now(KST)).astimezone(KST)
    if session_date != observed_now.date():
        raise RuntimeError("candidate weight policy session is not the current KST date")
    try:
        policy_session_date = date.fromisoformat(str(payload.get("session_date") or ""))
    except ValueError as exc:
        raise RuntimeError("candidate weight policy session date is invalid") from exc
    if policy_session_date != session_date:
        raise RuntimeError("candidate weight policy session date differs from the live session")
    try:
        generated_at = datetime.fromisoformat(str(payload.get("generated_at") or ""))
    except ValueError as exc:
        raise RuntimeError("candidate weight policy generated timestamp is invalid") from exc
    if generated_at.tzinfo is None or generated_at.utcoffset() is None:
        raise RuntimeError("candidate weight policy generated timestamp must include a timezone")
    if generated_at.utcoffset() != timedelta(0):
        raise RuntimeError("candidate weight policy generated timestamp must use UTC")
    generated_kst = generated_at.astimezone(KST)
    generated_age = observed_now.astimezone(timezone.utc) - generated_at.astimezone(timezone.utc)
    if generated_kst.date() != session_date:
        raise RuntimeError("candidate weight policy was not generated for the current KST session")
    if generated_age < -timedelta(minutes=5) or generated_age > POLICY_GENERATION_MAX_AGE:
        raise RuntimeError("candidate weight policy generation is stale for the current KST session")
    identity = _policy_identity(payload)
    calculated_policy_id = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    policy_id = str(payload.get("policy_id") or "").strip().lower()
    if policy_id != calculated_policy_id:
        raise RuntimeError("candidate weight policy id does not match its exact identity")
    if expected_policy_id is not None and policy_id != str(expected_policy_id).strip().lower():
        raise RuntimeError("candidate weight policy id differs from the private deployment artifact")
    meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
    for field in ("base_id", "membership_fingerprint"):
        if SHA256_PATTERN.fullmatch(str(meta.get(field) or "").strip().lower()) is None:
            raise RuntimeError(f"candidate weight policy {field} is invalid")
    if meta.get("universe_id") != TRADABLE_CORE_ID:
        raise RuntimeError("candidate weight policy universe id mismatch")
    universe_count = meta.get("universe_count")
    if isinstance(universe_count, bool) or not isinstance(universe_count, int) or universe_count <= 0:
        raise RuntimeError("candidate weight policy universe count is invalid")
    required_meta = {
        "membership_mode": "current_core_replayed",
        "selection_mode": "date_local_full_universe",
        "signal_price_cutoff": "close",
        "simulation_logic_version": "shortterm-pit-next-open-v1",
        "rs_scoring_version": "group-laggard-follow-pit-v1",
        "anomaly_history_mode": "unavailable_not_scored",
        "price_basis": "next_session_open",
        "fees_slippage_included": False,
    }
    if any(meta.get(field) != expected for field, expected in required_meta.items()):
        raise RuntimeError("candidate weight policy calculation contract mismatch")
    try:
        scanned_at = datetime.fromisoformat(str(meta.get("snapshot_scanned_at") or ""))
    except ValueError as exc:
        raise RuntimeError("candidate weight policy snapshot timestamp is invalid") from exc
    if scanned_at.tzinfo is None or scanned_at.utcoffset() is None:
        raise RuntimeError("candidate weight policy snapshot timestamp must include a timezone")
    scanned_kst = scanned_at.astimezone(KST)
    if scanned_kst > observed_now + timedelta(minutes=5) or observed_now - scanned_kst > POLICY_MAX_AGE:
        raise RuntimeError("candidate weight policy is stale for the live session")
    if scanned_kst.date() not in {session_date, _previous_business_date(session_date)}:
        raise RuntimeError("candidate weight policy snapshot does not belong to the live session")
    return {**payload, "selected_weights": identity["selected_weights"], "artifact_sha256": actual_sha256, "policy_id": policy_id}


def freeze_execution_authority(*, snapshot_path: Path, policy_path: Path, output_env_path: Path, commit: str, session_date: date) -> dict[str, Any]:
    policy = _load_policy(policy_path, expected_sha256=None, expected_policy_id=None, session_date=session_date)
    codes = tuple(sorted(load_tradable_core_codes(snapshot_path)))
    fingerprint = hashlib.sha256("\n".join(codes).encode("ascii")).hexdigest()
    meta = policy["meta"]
    if meta.get("universe_count") != len(codes) or meta.get("membership_fingerprint") != fingerprint:
        raise RuntimeError("private execution allowlist differs from the required 3m policy")
    commit_text = str(commit or "").strip()
    if not commit_text:
        raise RuntimeError("execution authority requires a deployed commit")
    lines = [
        f"KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST={','.join(codes)}",
        f"KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST_ID={TRADABLE_CORE_ID}",
        f"KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST_COUNT={len(codes)}",
        f"KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST_FINGERPRINT={fingerprint}",
        f"KIWOOM_REST_TRADING_ALLOWLIST_SOURCE_COMMIT={commit_text}",
        "KIWOM_CANDIDATE_WEIGHT_WINDOW=3m",
        "KIWOM_CANDIDATE_WEIGHT_TIMEOUT_SECONDS=1800",
        "KIWOM_OPERATOR_APPROVED_3M_WEIGHT_OVERRIDE=1",
        f"KSTOCK_CANDIDATE_WEIGHT_POLICY_ID={policy['policy_id']}",
        f"KSTOCK_CANDIDATE_WEIGHT_POLICY_SHA256={policy['artifact_sha256']}",
        f"KSTOCK_CANDIDATE_WEIGHT_POLICY_SESSION_DATE={session_date.isoformat()}",
    ]
    output_env_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_env_path.with_name(f".{output_env_path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
        if os.name != "nt":
            os.chmod(temporary, 0o600)
        os.replace(temporary, output_env_path)
    finally:
        if temporary.exists():
            temporary.unlink()
    return {
        "ok": True,
        "action": "freeze_execution_authority",
        "allowlist_id": TRADABLE_CORE_ID,
        "allowlist_count": len(codes),
        "allowlist_fingerprint": fingerprint,
        "policy_id": policy["policy_id"],
        "policy_sha256": policy["artifact_sha256"],
        "session_date": session_date.isoformat(),
        "output": str(output_env_path),
    }


def apply_3m_weights(
    *,
    base_url: str,
    request_timeout: float,
    wait_seconds: float,
    poll_seconds: float,
    policy_path: Path,
    expected_policy_sha256: str,
    expected_policy_id: str,
    session_date: date,
) -> dict[str, Any]:
    policy = _load_policy(
        policy_path,
        expected_sha256=expected_policy_sha256,
        expected_policy_id=expected_policy_id,
        session_date=session_date,
    )
    result = _request_json(
        base_url,
        "/api/autotrade/premarket/weights",
        method="POST",
        timeout=request_timeout,
    )
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise RuntimeError("3m weight optimization did not return ok=true")
    if result.get("window") != "3m" or result.get("candidate_score_source") != EXPECTED_SOURCE:
        raise RuntimeError("3m weight optimization did not use the operator-approved recurring source")
    if result.get("risk_acceptance") != EXPECTED_RISK_ACCEPTANCE:
        raise RuntimeError("3m weight optimization risk acceptance is missing")
    selected = _normalized_weights(result.get("selected_weights"))
    if policy["selected_weights"] != selected:
        raise RuntimeError("runtime selected weights differ from the static policy")
    policy_meta = policy["meta"]
    for field in ("base_id", "membership_fingerprint", "universe_count"):
        if result.get(field) != policy_meta.get(field):
            raise RuntimeError(f"runtime selected weight {field} differs from the static policy")

    deadline = time.monotonic() + max(0.0, wait_seconds)
    state: dict[str, Any] = {}
    while True:
        payload = _request_json(base_url, "/api/autotrade/state", timeout=30.0)
        state = payload if isinstance(payload, dict) else {}
        state_weights = state.get("candidate_score_weights")
        optimization_result = (
            state.get("last_candidate_weight_optimization_result")
            if isinstance(state.get("last_candidate_weight_optimization_result"), dict)
            else {}
        )
        applied_at = str(state.get("candidate_score_weights_applied_at") or "")
        try:
            applied_for_session = datetime.fromisoformat(applied_at).astimezone(KST).date() == session_date
        except (TypeError, ValueError):
            applied_for_session = False
        result_identity_matches = all(
            optimization_result.get(field) == policy_meta.get(field)
            for field in ("base_id", "membership_fingerprint", "universe_count")
        )
        if (
            state.get("candidate_score_source") == EXPECTED_SOURCE
            and str(state.get("last_candidate_weight_optimization_status") or "").lower() == "ok"
            and _normalized_weights(state_weights) == selected
            and optimization_result.get("risk_acceptance") == EXPECTED_RISK_ACCEPTANCE
            and result_identity_matches
            and applied_for_session
            and not isinstance(state.get("pending_candidate_score_weights"), dict)
        ):
            break
        if time.monotonic() >= deadline:
            raise RuntimeError("3m weights were not applied at the live cycle boundary before timeout")
        time.sleep(max(1.0, min(poll_seconds, 30.0)))

    return {
        "ok": True,
        "action": "apply_3m_weights",
        "window": "3m",
        "source": EXPECTED_SOURCE,
        "selected_weights": selected,
        "base_id": result.get("base_id"),
        "universe_count": result.get("universe_count"),
        "membership_fingerprint": result.get("membership_fingerprint"),
        "policy_id": policy["policy_id"],
        "policy_sha256": policy["artifact_sha256"],
        "applied_at": state.get("candidate_score_weights_applied_at"),
        "engine_state": state.get("engine_state"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8200")
    subparsers = parser.add_subparsers(dest="command", required=True)

    pause_parser = subparsers.add_parser("pause-new-buys")
    pause_parser.add_argument("--enabled", choices=("true", "false"), required=True)
    pause_parser.add_argument("--reason", default="aws_deploy_safety")
    pause_parser.add_argument("--timeout", type=float, default=30.0)

    weights_parser = subparsers.add_parser("apply-3m-weights")
    weights_parser.add_argument("--request-timeout", type=float, default=1900.0)
    weights_parser.add_argument("--wait-seconds", type=float, default=300.0)
    weights_parser.add_argument("--poll-seconds", type=float, default=10.0)
    weights_parser.add_argument("--policy-path", type=Path, required=True)
    weights_parser.add_argument("--policy-sha256", default=os.getenv("KSTOCK_CANDIDATE_WEIGHT_POLICY_SHA256"))
    weights_parser.add_argument("--policy-id", default=os.getenv("KSTOCK_CANDIDATE_WEIGHT_POLICY_ID"))
    weights_parser.add_argument("--session-date", default=os.getenv("KSTOCK_CANDIDATE_WEIGHT_POLICY_SESSION_DATE") or datetime.now(KST).date().isoformat())

    freeze_parser = subparsers.add_parser("freeze-execution-authority")
    freeze_parser.add_argument("--snapshot-path", type=Path, required=True)
    freeze_parser.add_argument("--policy-path", type=Path, required=True)
    freeze_parser.add_argument("--output-env-path", type=Path, required=True)
    freeze_parser.add_argument("--commit", required=True)
    freeze_parser.add_argument("--session-date", default=datetime.now(KST).date().isoformat())

    args = parser.parse_args()
    try:
        if args.command == "pause-new-buys":
            result = set_new_buys_pause(
                base_url=args.base_url,
                enabled=args.enabled == "true",
                reason=args.reason,
                timeout=args.timeout,
            )
        elif args.command == "freeze-execution-authority":
            result = freeze_execution_authority(
                snapshot_path=args.snapshot_path,
                policy_path=args.policy_path,
                output_env_path=args.output_env_path,
                commit=args.commit,
                session_date=_parse_session_date(args.session_date),
            )
        else:
            if not args.policy_sha256 or not args.policy_id:
                raise RuntimeError("private policy id and SHA-256 are required for live deployment")
            result = apply_3m_weights(
                base_url=args.base_url,
                request_timeout=args.request_timeout,
                wait_seconds=args.wait_seconds,
                poll_seconds=args.poll_seconds,
                policy_path=args.policy_path,
                expected_policy_sha256=args.policy_sha256,
                expected_policy_id=args.policy_id,
                session_date=_parse_session_date(args.session_date),
            )
    except (RuntimeError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
