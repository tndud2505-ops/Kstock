from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from common.json_store_utils import save_json_dict


KST = timezone(timedelta(hours=9))


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _date_text(value: Any) -> str:
    text = str(value or "").strip().replace("-", "")
    return text[:8] if len(text) >= 8 and text[:8].isdigit() else ""


def _pct(value: float | None, base: float | None) -> float | None:
    if value is None or base is None or base <= 0.0:
        return None
    return round((value / base - 1.0) * 100.0, 4)


def _matching_order(
    *,
    orders: list[dict[str, Any]],
    decision_id: str,
    code: str,
) -> dict[str, Any] | None:
    matches = [
        row
        for row in orders
        if isinstance(row, dict)
        and str(row.get("action") or "").strip().upper() == "BUY"
        and str(row.get("code") or "").strip().upper() == code
        and str(row.get("preclose_decision_id") or "").strip() == decision_id
    ]
    return matches[-1] if matches else None


def build_preclose_outcome(
    *,
    decision: dict[str, Any],
    daily_rows_by_code: dict[str, list[dict[str, Any]]],
    orders: list[dict[str, Any]],
) -> dict[str, Any]:
    decision_id = str(decision.get("decision_id") or "").strip()
    session_date = str(decision.get("session_date") or "").strip()
    session_key = _date_text(session_date)
    outcomes: list[dict[str, Any]] = []
    observed_count = 0
    for candidate in list(decision.get("candidates") or []):
        if not isinstance(candidate, dict):
            continue
        code = str(candidate.get("code") or "").strip().upper()
        decision_price = _number(candidate.get("preclose_price"))
        next_rows = sorted(
            [
                dict(row)
                for row in list(daily_rows_by_code.get(code) or [])
                if isinstance(row, dict) and _date_text(row.get("date")) > session_key
            ],
            key=lambda row: _date_text(row.get("date")),
        )
        next_row = next_rows[0] if next_rows else None
        order = _matching_order(orders=orders, decision_id=decision_id, code=code)
        filled_qty = _number((order or {}).get("filled_qty"))
        fill_price = _number((order or {}).get("fill_price")) if filled_qty is not None and filled_qty > 0 else None
        outcome = {
            "code": code,
            "selected": bool(candidate.get("preclose_selected")),
            "blocked_reasons": list(candidate.get("preclose_gate_reasons") or []),
            "decision_price": decision_price,
            "actual_fill_price": fill_price,
            "slippage_pct": _pct(fill_price, decision_price),
            "fees": _number((order or {}).get("fees")),
            "actual_fill_confirmed": fill_price is not None and fill_price > 0,
            "next_session_date": None,
            "next_open_gap_pct": None,
            "next_close_return_pct": None,
            "next_high_mfe_pct": None,
            "next_low_mae_pct": None,
            "kospi_excess_return_pct": None,
            "status": "pending",
        }
        if next_row is not None and decision_price is not None and decision_price > 0.0:
            observed_count += 1
            outcome.update(
                {
                    "next_session_date": _date_text(next_row.get("date")),
                    "next_open_gap_pct": _pct(_number(next_row.get("open")), decision_price),
                    "next_close_return_pct": _pct(_number(next_row.get("close")), decision_price),
                    "next_high_mfe_pct": _pct(_number(next_row.get("high")), decision_price),
                    "next_low_mae_pct": _pct(_number(next_row.get("low")), decision_price),
                    "status": "observed",
                }
            )
        outcomes.append(outcome)
    status = "complete" if outcomes and observed_count == len(outcomes) else "pending"
    return {
        "strategy_id": "shortterm_preclose_current_price_rerank",
        "decision_id": decision_id,
        "session_date": session_date,
        "status": status,
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "candidate_count": len(outcomes),
        "observed_count": observed_count,
        "selected_count": sum(1 for row in outcomes if row["selected"]),
        "outcomes": outcomes,
    }


def save_preclose_outcome(
    outcome: dict[str, Any],
    *,
    root: str | Path = "cache/preclose_rerank",
) -> Path:
    session_date = str(outcome.get("session_date") or "").strip()
    if not session_date:
        raise ValueError("preclose outcome session_date is required")
    target = Path(root) / f"{session_date}.outcome.json"
    save_json_dict(target, outcome, module_name="preclose_current_price_outcome")
    return target


def collect_pending_preclose_outcomes(
    *,
    project_root: str | Path,
    max_decision_age_days: int = 10,
    completed_session: date | None = None,
) -> dict[str, Any]:
    root = Path(project_root)
    artifact_root = root / "cache" / "preclose_rerank"
    order_path = root / "cache" / "orders.json"
    try:
        order_payload = json.loads(order_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        order_payload = {}
    orders = list(order_payload.get("orders") or []) if isinstance(order_payload, dict) else []
    decision_cutoff = completed_session or datetime.now(KST).date()
    last_bar = completed_session.strftime("%Y%m%d") if completed_session else None
    completed = 0
    pending = 0
    errors: list[str] = []
    artifacts: list[str] = []
    for decision_path in sorted(artifact_root.glob("*.decision.json")):
        try:
            decision = json.loads(decision_path.read_text(encoding="utf-8"))
            if not isinstance(decision, dict):
                continue
            session_date = datetime.fromisoformat(str(decision.get("session_date") or "")[:10]).date()
            if session_date >= decision_cutoff or (decision_cutoff - session_date).days > int(max_decision_age_days):
                continue
            daily_rows_by_code: dict[str, list[dict[str, Any]]] = {}
            for candidate in list(decision.get("candidates") or []):
                if not isinstance(candidate, dict):
                    continue
                code = str(candidate.get("code") or "").strip().upper()
                cache_path = root / "cache" / "daily" / f"{code}.pkl"
                if not cache_path.is_file():
                    daily_rows_by_code[code] = []
                    continue
                try:
                    import pandas as pd

                    frame = pd.read_pickle(cache_path)
                    daily_rows_by_code[code] = (
                        frame.to_dict(orient="records")
                        if hasattr(frame, "to_dict")
                        else []
                    )
                    if last_bar:
                        daily_rows_by_code[code] = [
                            row for row in daily_rows_by_code[code] if _date_text(row.get("date")) <= last_bar
                        ]
                except Exception as exc:
                    daily_rows_by_code[code] = []
                    errors.append(f"{code}: {exc}")
            outcome = build_preclose_outcome(
                decision=decision,
                daily_rows_by_code=daily_rows_by_code,
                orders=[row for row in orders if isinstance(row, dict)],
            )
            target = save_preclose_outcome(outcome, root=artifact_root)
            artifacts.append(str(target))
            if outcome["status"] == "complete":
                completed += 1
            else:
                pending += 1
        except Exception as exc:
            errors.append(f"{decision_path.name}: {exc}")
    return {
        "ok": not errors,
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "completed_count": completed,
        "pending_count": pending,
        "artifacts": artifacts,
        "errors": errors[:20],
    }
