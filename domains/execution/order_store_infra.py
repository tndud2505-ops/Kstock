from __future__ import annotations

from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from typing import Any

from common.json_store_utils import json_path_lock, load_json_dict, save_json_dict

_KST = timezone(timedelta(hours=9))
_WORKING_STATUSES = {"SUBMITTED", "PARTIAL", "ACCEPTED"}
_TERMINAL_STATUSES = {"FILLED", "REJECTED", "FAILED", "ERROR", "CANCELLED", "CANCELED", "EXPIRED"}
_PRE_SUBMISSION_STATUSES = {
    "PREVIEW_BLOCKED",
    "LIVE_SUBMIT_BLOCKED",
    "ORDER_NOT_AUTHORIZED",
    "RISK_BLOCKED",
    "BLOCKED",
}


def _serialized_mutation(method):
    @wraps(method)
    def wrapped(self, *args: Any, **kwargs: Any):
        with json_path_lock(self._path):
            return method(self, *args, **kwargs)

    return wrapped


def _broker_order_numbers_equal(left: Any, right: Any) -> bool:
    left_text = str(left or "").strip()
    right_text = str(right or "").strip()
    if not left_text or not right_text:
        return False
    if left_text == right_text:
        return not left_text.isdigit() or int(left_text) > 0
    if not left_text.isdigit() or not right_text.isdigit():
        return False
    return int(left_text) > 0 and int(left_text) == int(right_text)


def _preserve_broker_order_no(existing: Any, incoming: Any) -> str:
    existing_text = str(existing or "").strip()
    incoming_text = str(incoming or "").strip()
    if _broker_order_numbers_equal(existing_text, incoming_text):
        return max((existing_text, incoming_text), key=len)
    return incoming_text or existing_text


def is_broker_order_record(row: dict[str, Any]) -> bool:
    """Return true only for a broker-facing order, not a blocked intent row."""
    status = str(row.get("normalized_status") or row.get("status") or "").strip().upper()
    if status in _PRE_SUBMISSION_STATUSES or status.endswith("_BLOCKED"):
        return False
    order_no = str(row.get("order_no") or "").strip()
    if order_no and order_no != "0000000":
        return True
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    if metadata.get("submitted") is True or metadata.get("accepted") is True:
        return True
    broker_mode = str(row.get("broker_mode") or row.get("mode") or "").strip().lower()
    return broker_mode == "real" and status in {
        "SUBMITTED",
        "PARTIAL",
        "ACCEPTED",
        "FILLED",
        "REJECTED",
        "CANCELLED",
        "CANCELED",
        "EXPIRED",
    }


def summarize_operational_orders(
    rows: list[dict[str, Any]],
    *,
    broker_mode: str | None = None,
) -> dict[str, int]:
    target_mode = str(broker_mode or "").strip().lower()
    scoped_rows = [
        row
        for row in rows
        if not target_mode
        or str(row.get("broker_mode") or row.get("mode") or "").strip().lower() == target_mode
    ]
    broker_rows = [row for row in scoped_rows if is_broker_order_record(row)]
    blocked_attempts = 0
    for row in scoped_rows:
        if is_broker_order_record(row):
            continue
        try:
            attempt_count = int(row.get("attempt_count") or 1)
        except (TypeError, ValueError):
            attempt_count = 1
        blocked_attempts += max(1, attempt_count)
    summary = {
        "record_total": len(scoped_rows),
        "broker_order_total": len(broker_rows),
        "filled": 0,
        "pending": 0,
        "rejected_or_failed": 0,
        "blocked_attempts": blocked_attempts,
    }
    terminal_failures = {"REJECTED", "FAILED", "ERROR", "CANCELLED", "CANCELED", "EXPIRED"}
    for row in broker_rows:
        status = str(row.get("normalized_status") or row.get("status") or "").strip().upper()
        remaining_qty = _to_float(row.get("remaining_qty")) or 0.0
        if status in terminal_failures:
            summary["rejected_or_failed"] += 1
        elif bool(row.get("fill_pending")) or remaining_qty > 0 or status in _WORKING_STATUSES:
            summary["pending"] += 1
        elif status == "FILLED" or (_to_float(row.get("filled_qty")) or 0.0) > 0:
            summary["filled"] += 1
    return summary


def _now_iso() -> str:
    return datetime.now(_KST).isoformat(timespec="seconds")


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _strict_broker_quantity(
    value: Any,
    *,
    missing_value: int | None,
) -> tuple[bool, int | None]:
    if value is None or (isinstance(value, str) and not value.strip()):
        return True, missing_value
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False, None
    if number < 0 or not number.is_integer():
        return False, None
    return True, int(number)


def _canonical_status_hint(value: Any) -> str:
    raw = str(value or "").strip().upper()
    compact = raw.replace(" ", "").replace("_", "").replace("-", "")
    aliases = {
        "접수": "SUBMITTED",
        "주문접수": "SUBMITTED",
        "SUBMITTED": "SUBMITTED",
        "ACCEPTED": "ACCEPTED",
        "부분체결": "PARTIAL",
        "PARTIAL": "PARTIAL",
        "체결": "FILLED",
        "완전체결": "FILLED",
        "FILLED": "FILLED",
        "취소": "CANCELLED",
        "취소완료": "CANCELLED",
        "취소확인": "CANCELLED",
        "CANCELLED": "CANCELLED",
        "CANCELED": "CANCELED",
        "거부": "REJECTED",
        "주문거부": "REJECTED",
        "REJECTED": "REJECTED",
        "만료": "EXPIRED",
        "기간만료": "EXPIRED",
        "EXPIRED": "EXPIRED",
        "실패": "FAILED",
        "FAILED": "FAILED",
        "ERROR": "ERROR",
    }
    return aliases.get(compact, raw)


def _record_positive_broker_fill(row: dict, payload: dict, quantity: int) -> None:
    # Called only after strict account/order/date/quantity matching. Observation
    # is not exchange execution time. Dated KRX day fills establish session only.
    row["broker_fill_observed_at"] = row.get("broker_fill_observed_at") or _now_iso()
    row["broker_confirmed_filled_qty"] = max(int(row.get("broker_confirmed_filled_qty") or 0), quantity)
    if payload.get("source") == "kt00007" and payload.get("exchange") == "KRX":
        raw = str(payload.get("order_date") or "")
        try:
            day = datetime.strptime(raw, "%Y%m%d").strftime("%Y%m%d")
        except (ValueError, TypeError):
            return
        if day == raw:
            row["broker_fill_session"] = day


class OrderStore:
    _PRE_SUBMISSION_COMPACT_STATUSES = frozenset(_PRE_SUBMISSION_STATUSES)

    def __init__(self, path: str | Path = "cache/orders.json") -> None:
        self._path = Path(path)
        self._cached_data: dict[str, Any] | None = None
        self._cached_signature: tuple[int, int] | None = None

    def _signature(self) -> tuple[int, int] | None:
        try:
            stat = self._path.stat()
        except FileNotFoundError:
            return None
        return stat.st_mtime_ns, stat.st_size

    @property
    def path(self) -> Path:
        return self._path

    def _load(self) -> dict[str, Any]:
        signature = self._signature()
        if self._cached_data is not None and signature == self._cached_signature:
            return self._cached_data
        loaded = load_json_dict(
            self._path,
            default={"orders": []},
            module_name="order_store",
        )
        self._cached_data = loaded
        self._cached_signature = self._signature()
        return loaded

    def _save(self, data: dict[str, Any]) -> None:
        save_json_dict(self._path, data, module_name="order_store")
        self._cached_data = data
        self._cached_signature = self._signature()

    def _normalize_code(self, value: Any) -> str:
        text = str(value or "").strip().upper()
        if text.startswith("A") and len(text) >= 7:
            text = text[1:]
        return text[-6:] if len(text) >= 6 else text

    def _normalize_action(self, value: Any) -> str:
        text = str(value or "").strip().upper()
        if not text:
            return ""
        if "BUY" in text or "매수" in text:
            return "BUY"
        if "SELL" in text or "매도" in text:
            return "SELL"
        return text

    def _working(self, row: dict[str, Any]) -> bool:
        status = str(row.get("status", "")).upper()
        if bool(row.get("fill_pending")):
            return True
        return status in _WORKING_STATUSES

    def _pre_submission_key(self, row: dict[str, Any]) -> tuple[str, str, str, str, str]:
        status = str(row.get("normalized_status") or row.get("status") or "").strip().upper()
        reason = str(row.get("reason") or "").strip()
        return (
            str(row.get("ts") or "")[:10],
            self._normalize_code(row.get("code")),
            self._normalize_action(row.get("action")),
            status,
            reason,
        )

    def _status_from_quantities(
        self,
        *,
        requested_qty: int,
        filled_qty_total: int,
        remaining_qty: int | None,
        status_hint: str | None = None,
        existing_status: str | None = None,
        original_order_no: str | None = None,
        rejected: bool = False,
    ) -> str:
        if rejected:
            return "REJECTED"
        hint = _canonical_status_hint(status_hint)
        existing = _canonical_status_hint(existing_status)
        original = str(original_order_no or "").strip()
        if original and original != "0000000" and hint in {"확인", "CONFIRMED", "CANCEL_CONFIRMED"}:
            return "CANCELLED"
        if hint in {"REJECTED", "FAILED", "ERROR", "CANCELLED", "CANCELED", "EXPIRED"}:
            return hint
        if hint == "FILLED":
            if remaining_qty is not None and remaining_qty > 0:
                return "PARTIAL" if filled_qty_total > 0 else "SUBMITTED"
            return "FILLED"
        if remaining_qty is not None:
            if remaining_qty <= 0 and filled_qty_total > 0:
                return "FILLED"
            if remaining_qty > 0 and filled_qty_total > 0:
                return "PARTIAL"
            if remaining_qty > 0:
                return "SUBMITTED"
        if requested_qty > 0 and filled_qty_total >= requested_qty:
            return "FILLED"
        if filled_qty_total > 0:
            return "PARTIAL"
        if hint in _WORKING_STATUSES:
            return hint
        if existing in _WORKING_STATUSES:
            return existing
        if hint:
            return hint
        return "SUBMITTED"

    def _find_matching_index(
        self,
        rows: list[dict[str, Any]],
        *,
        order_no: str = "",
        code: str = "",
        action: str = "",
    ) -> int | None:
        normalized_order_no = str(order_no or "").strip()
        normalized_code = self._normalize_code(code)
        normalized_action = self._normalize_action(action)

        if normalized_order_no:
            for index in range(len(rows) - 1, -1, -1):
                if str(rows[index].get("order_no") or "").strip() == normalized_order_no:
                    return index

        for index in range(len(rows) - 1, -1, -1):
            row = rows[index]
            if normalized_code and self._normalize_code(row.get("code")) != normalized_code:
                continue
            if normalized_action and self._normalize_action(row.get("action")) != normalized_action:
                continue
            if self._working(row):
                return index
        return None

    def _session_date(self, row: dict[str, Any]) -> str:
        value = str(
            row.get("order_date")
            or row.get("ts")
            or ""
        ).strip()
        compact = value.replace("-", "")
        if len(compact) >= 8 and compact[:8].isdigit():
            return f"{compact[:4]}-{compact[4:6]}-{compact[6:8]}"
        return ""

    def _find_live_upsert_index(
        self,
        rows: list[dict[str, Any]],
        payload: dict[str, Any],
    ) -> int | None:
        def sealed_identity(row: dict[str, Any]) -> tuple[str, str, str, str, int] | None:
            account_no = str(row.get("account_no") or "").strip()
            session_date = self._session_date(row)
            code = self._normalize_code(row.get("code"))
            action = self._normalize_action(row.get("action"))
            quantity_valid, order_qty = _strict_broker_quantity(
                row.get("order_qty") if row.get("order_qty") is not None else row.get("qty"),
                missing_value=None,
            )
            if (
                not account_no
                or not session_date
                or not code
                or action not in {"BUY", "SELL"}
                or not quantity_valid
                or order_qty is None
                or order_qty <= 0
            ):
                return None
            return account_no, session_date, code, action, order_qty

        def is_real_working_unbound(row: dict[str, Any]) -> bool:
            status = _canonical_status_hint(row.get("normalized_status") or row.get("status"))
            return bool(
                str(row.get("broker_mode") or "").strip().lower() == "real"
                and status in _WORKING_STATUSES
                and not str(row.get("order_no") or "").strip()
            )

        incoming_identity = sealed_identity(payload)
        if incoming_identity is None:
            return None

        order_no = str(payload.get("order_no") or "").strip()
        original_order_no = str(payload.get("original_order_no") or "").strip()
        status_hint = _canonical_status_hint(
            payload.get("order_status")
            or payload.get("normalized_status")
            or payload.get("status")
        )
        is_cancel_confirmation = bool(
            original_order_no
            and original_order_no != "0000000"
            and status_hint
            in {"확인", "CONFIRMED", "CANCEL_CONFIRMED", "CANCELLED", "CANCELED"}
        )
        if is_cancel_confirmation:
            cancellation_matches = [
                index
                for index, row in enumerate(rows)
                if _broker_order_numbers_equal(row.get("order_no"), original_order_no)
                and sealed_identity(row) == incoming_identity
                and self._working(row)
            ]
            return cancellation_matches[0] if len(cancellation_matches) == 1 else None

        if order_no:
            incoming_account, incoming_session, _, _, _ = incoming_identity
            canonical_matches = [
                index
                for index, row in enumerate(rows)
                if _broker_order_numbers_equal(row.get("order_no"), order_no)
                and sealed_identity(row) == incoming_identity
            ]
            if canonical_matches:
                if len(canonical_matches) != 1:
                    return None
                return canonical_matches[0]

            canonical_same_session_claims = [
                row
                for row in rows
                if _broker_order_numbers_equal(row.get("order_no"), order_no)
                and str(row.get("account_no") or "").strip() == incoming_account
                and self._session_date(row) == incoming_session
            ]
            if canonical_same_session_claims:
                return None

            order_id_claims = [
                index
                for index, row in enumerate(rows)
                if _broker_order_numbers_equal(row.get("order_id"), order_no)
                and order_no.isdigit()
                and int(order_no) > 0
                and is_real_working_unbound(row)
                and sealed_identity(row) == incoming_identity
            ]
            if order_id_claims:
                if len(order_id_claims) != 1:
                    return None
                return order_id_claims[0]

            order_id_same_session_claims = [
                row
                for row in rows
                if _broker_order_numbers_equal(row.get("order_id"), order_no)
                and str(row.get("account_no") or "").strip() == incoming_account
                and self._session_date(row) == incoming_session
            ]
            if order_id_same_session_claims:
                return None

        matches: list[int] = []
        for index, row in enumerate(rows):
            if not is_real_working_unbound(row):
                continue
            if str(row.get("order_id") or "").strip():
                continue
            if sealed_identity(row) == incoming_identity:
                matches.append(index)
        return matches[0] if len(matches) == 1 else None

    @_serialized_mutation
    def _backfill_legacy_terminal_fill_identity(
        self,
        payload: dict[str, Any],
    ) -> bool:
        """Seal one legacy pending row from exact current-session fill evidence.

        Older REST submission rows stored the broker order number in ``order_id``
        but omitted ``account_no`` and ``order_qty``.  Those omissions prevent the
        normal strict reconciliation path from matching the row.  Recover only
        those two fields, and only when one current-session broker-history row
        proves a complete fill and exactly one local order-number claim exists.
        The existing strict ``upsert_live_order`` path still owns the terminal
        transition after this compatibility repair.
        """

        status = _canonical_status_hint(
            payload.get("order_status")
            or payload.get("normalized_status")
            or payload.get("status")
        )
        if status != "FILLED":
            return False

        order_qty_valid, order_qty = _strict_broker_quantity(
            payload.get("order_qty"),
            missing_value=None,
        )
        filled_qty_valid, filled_qty = _strict_broker_quantity(
            payload.get("filled_qty_total"),
            missing_value=None,
        )
        remaining_qty_valid, remaining_qty = _strict_broker_quantity(
            payload.get("remaining_qty"),
            missing_value=None,
        )
        if not (
            order_qty_valid
            and filled_qty_valid
            and remaining_qty_valid
            and order_qty is not None
            and order_qty > 0
            and filled_qty == order_qty
            and remaining_qty == 0
        ):
            return False

        account_no = str(payload.get("account_no") or "").strip()
        session_date = self._session_date(payload)
        code = self._normalize_code(payload.get("code"))
        action = self._normalize_action(payload.get("action"))
        order_no_text = str(payload.get("order_no") or "").strip()
        if not (
            account_no
            and session_date == datetime.now(_KST).date().isoformat()
            and code
            and action in {"BUY", "SELL"}
            and order_no_text.isdigit()
            and int(order_no_text) > 0
        ):
            return False
        order_no = int(order_no_text)

        db = self._load()
        rows = db.setdefault("orders", [])

        def numeric_identifier_claims(row: dict[str, Any]) -> tuple[int, ...]:
            values = [
                str(row.get(key) or "").strip()
                for key in ("order_no", "order_id")
                if str(row.get(key) or "").strip()
            ]
            return tuple(
                int(value)
                for value in values
                if value.isdigit() and int(value) > 0
            )

        def sealed_numeric_identifier(row: dict[str, Any]) -> int | None:
            values = [
                str(row.get(key) or "").strip()
                for key in ("order_no", "order_id")
                if str(row.get(key) or "").strip()
            ]
            claims = numeric_identifier_claims(row)
            if not values or len(claims) != len(values) or len(set(claims)) != 1:
                return None
            return claims[0]

        identifier_claims = [
            index
            for index, row in enumerate(rows)
            if isinstance(row, dict)
            and self._session_date(row) == session_date
            and order_no in numeric_identifier_claims(row)
        ]
        if len(identifier_claims) != 1:
            return False

        index = identifier_claims[0]
        row = rows[index]
        local_status = _canonical_status_hint(
            row.get("normalized_status") or row.get("status")
        )
        local_account_no = str(row.get("account_no") or "").strip()
        if not (
            str(row.get("broker_mode") or "").strip().lower() == "real"
            and local_status == "SUBMITTED"
            and bool(row.get("fill_pending"))
            and sealed_numeric_identifier(row) == order_no
            and self._normalize_code(row.get("code")) == code
            and self._normalize_action(row.get("action")) == action
            and (not local_account_no or local_account_no == account_no)
        ):
            return False

        local_quantities: list[int] = []
        for key in ("qty", "order_qty"):
            raw_value = row.get(key)
            if raw_value is None or (isinstance(raw_value, str) and not raw_value.strip()):
                continue
            valid, value = _strict_broker_quantity(raw_value, missing_value=None)
            if not valid or value is None or value <= 0:
                return False
            local_quantities.append(value)
        if not local_quantities or any(value != order_qty for value in local_quantities):
            return False

        existing_filled_valid, existing_filled = _strict_broker_quantity(
            row.get("filled_qty"),
            missing_value=0,
        )
        existing_remaining_valid, existing_remaining = _strict_broker_quantity(
            row.get("remaining_qty"),
            missing_value=None,
        )
        if not (
            existing_filled_valid
            and existing_remaining_valid
            and existing_filled is not None
            and existing_filled <= order_qty
            and (
                existing_remaining is None
                or (
                    existing_remaining <= order_qty
                    and existing_filled + existing_remaining <= order_qty
                )
            )
        ):
            return False

        account_missing = not local_account_no
        order_qty_missing = row.get("order_qty") is None or (
            isinstance(row.get("order_qty"), str)
            and not str(row.get("order_qty") or "").strip()
        )
        if not account_missing and not order_qty_missing:
            return False

        patched = dict(row)
        if account_missing:
            patched["account_no"] = account_no
        if order_qty_missing:
            patched["order_qty"] = order_qty

        simulated_rows = list(rows)
        simulated_rows[index] = patched
        if self._find_live_upsert_index(simulated_rows, payload) != index:
            return False

        rows[index] = patched
        self._save(db)
        return True

    @_serialized_mutation
    def add(self, payload: dict[str, Any]) -> None:
        db = self._load()
        item = dict(payload)
        item.setdefault("ts", _now_iso())
        item["code"] = self._normalize_code(item.get("code"))
        if item.get("action") is not None:
            item["action"] = self._normalize_action(item.get("action"))
        rows = db.setdefault("orders", [])
        status = str(item.get("normalized_status") or item.get("status") or "").strip().upper()
        if status == "FILLED":
            item.setdefault("filled_at", item["ts"])
        if status in self._PRE_SUBMISSION_COMPACT_STATUSES:
            key = self._pre_submission_key(item)
            for index in range(len(rows) - 1, -1, -1):
                existing = rows[index]
                if not isinstance(existing, dict) or self._pre_submission_key(existing) != key:
                    continue
                merged = dict(existing)
                merged["attempt_count"] = max(1, int(existing.get("attempt_count") or 1)) + 1
                merged["last_attempt_at"] = item["ts"]
                rows[index] = merged
                self._save(db)
                return
        rows.append(item)
        self._save(db)

    def list_recent(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = self._load().get("orders", [])
        return [dict(row) for row in rows[-max(1, int(limit)):] if isinstance(row, dict)]

    def list_recent_sessions(self, session_count: int = 20) -> list[dict[str, Any]]:
        """Return rows touching the latest distinct submit or fill sessions."""
        target = max(1, int(session_count))
        rows = self._load().get("orders", [])
        dated_rows: list[tuple[dict[str, Any], set[str]]] = []
        all_dates: set[str] = set()
        for raw in rows:
            if not isinstance(raw, dict):
                continue
            dates = {
                str(raw.get(key) or "")[:10]
                for key in ("ts", "filled_at")
                if str(raw.get(key) or "").strip()
            }
            dated_rows.append((dict(raw), dates))
            all_dates.update(dates)
        recent_dates = set(sorted(all_dates, reverse=True)[:target])
        return [row for row, dates in dated_rows if dates & recent_dates]

    @_serialized_mutation
    def compact_pre_submission_attempts(self) -> dict[str, int]:
        """Collapse repeated pre-submit blocks without touching broker records."""
        db = self._load()
        rows = db.setdefault("orders", [])
        compacted: list[dict[str, Any]] = []
        positions: dict[tuple[str, str, str, str, str], int] = {}
        merged_rows = 0
        for raw in rows:
            if not isinstance(raw, dict):
                continue
            row = dict(raw)
            status = str(row.get("normalized_status") or row.get("status") or "").strip().upper()
            if status not in self._PRE_SUBMISSION_COMPACT_STATUSES:
                compacted.append(row)
                continue
            key = self._pre_submission_key(row)
            position = positions.get(key)
            if position is None:
                row["attempt_count"] = max(1, int(row.get("attempt_count") or 1))
                positions[key] = len(compacted)
                compacted.append(row)
                continue
            current = compacted[position]
            current["attempt_count"] = max(1, int(current.get("attempt_count") or 1)) + max(
                1, int(row.get("attempt_count") or 1)
            )
            current["last_attempt_at"] = row.get("last_attempt_at") or row.get("ts")
            compacted[position] = current
            merged_rows += 1
        if merged_rows:
            db["orders"] = compacted
            self._save(db)
        return {"rows": len(compacted), "merged_rows": merged_rows}

    def list_for_date(self, date_prefix: str) -> list[dict[str, Any]]:
        target = str(date_prefix or "").strip()
        if not target:
            return []
        return [
            dict(row)
            for row in self._load().get("orders", [])
            if isinstance(row, dict) and str(row.get("ts") or "").startswith(target)
        ]

    @_serialized_mutation
    def attach_entry_context(self, intent_id: str, refs: dict[str, Any]) -> None:
        """Add a verified reference to an existing exact intent, never a symbol match."""
        from domains.execution.entry_evidence import REFERENCE_FIELDS
        data = self._load()
        matched = False
        for row in data.get("orders", []):
            key = str(row.get("entry_intent_id") or row.get("intent_idempotency_key")
                      or row.get("idempotency_key") or (row.get("metadata") or {}).get("idempotency_key") or "")
            if key != intent_id:
                continue
            for field in REFERENCE_FIELDS:
                if row.get(field) and refs.get(field) and row[field] != refs[field]:
                    raise ValueError("existing order entry evidence conflicts")
                if refs.get(field):
                    row[field] = refs[field]
            matched = True
        if not matched:
            raise ValueError("existing intent reservation not found")
        self._save(data)

    def list_all(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self._load().get("orders", []) if isinstance(row, dict)]

    def find_by_intent_idempotency_key(self, idempotency_key: str) -> dict[str, Any] | None:
        target = str(idempotency_key or "").strip()
        if not target:
            return None
        rows = self._load().get("orders", [])
        for row in reversed(rows):
            for metadata_key in ("metadata", "sync_metadata", "cancel_metadata"):
                metadata = row.get(metadata_key) if isinstance(row.get(metadata_key), dict) else {}
                if str(metadata.get("idempotency_key") or "").strip() == target:
                    return dict(row)
        return None

    def list_pending(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = self.list_recent(limit)
        return [row for row in rows if self._working(row)]

    @_serialized_mutation
    def mark_cancel_requested(
        self,
        *,
        order_no: str = "",
        code: str = "",
        action: str = "",
        cancel_order_id: str = "",
        reason: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        db = self._load()
        rows = db.setdefault("orders", [])
        index = self._find_matching_index(rows, order_no=order_no, code=code, action=action)
        if index is None:
            return False
        row = dict(rows[index])
        row.update(
            {
                "updated_at": _now_iso(),
                "cancel_requested": True,
                "cancel_requested_at": _now_iso(),
                "cancel_order_id": str(cancel_order_id or ""),
                "cancel_reason": str(reason or ""),
            }
        )
        if metadata is not None:
            row["cancel_metadata"] = metadata
        rows[index] = row
        self._save(db)
        return True

    def has_working_order(self, *, code: str, action: str, limit: int = 1000) -> bool:
        normalized_code = self._normalize_code(code)
        normalized_action = self._normalize_action(action)
        for row in reversed(self.list_recent(limit)):
            if normalized_code and self._normalize_code(row.get("code")) != normalized_code:
                continue
            if normalized_action and self._normalize_action(row.get("action")) != normalized_action:
                continue
            if self._working(row):
                return True
        return False

    def realized_pnl_today(self) -> float:
        today = datetime.now(_KST).date().isoformat()
        total = 0.0
        for row in self._load().get("orders", []):
            ts = str(row.get("ts", ""))
            if ts.startswith(today):
                total += float(row.get("realized_pnl", 0.0) or 0.0)
        return total

    @_serialized_mutation
    def upsert_live_order(
        self,
        payload: dict[str, Any],
        *,
        strict_broker_identity: bool = False,
        terminal_transition_authorized: bool = True,
        terminal_evidence_source: str = "",
    ) -> dict[str, Any]:
        db = self._load()
        rows = db.setdefault("orders", [])
        code = self._normalize_code(payload.get("code"))
        action = self._normalize_action(payload.get("action"))
        order_no = str(payload.get("order_no") or "").strip()
        original_order_no = str(payload.get("original_order_no") or "").strip()
        incoming_status_hint = _canonical_status_hint(
            payload.get("order_status")
            or payload.get("normalized_status")
            or payload.get("status")
        )
        is_cancel_confirmation = bool(
            original_order_no
            and original_order_no != "0000000"
            and incoming_status_hint
            in {"확인", "CONFIRMED", "CANCEL_CONFIRMED", "CANCELLED", "CANCELED"}
        )
        index = (
            self._find_live_upsert_index(rows, payload)
            if strict_broker_identity
            else self._find_matching_index(rows, order_no=order_no, code=code, action=action)
        )
        if strict_broker_identity and index is None:
            return {
                "reconciliation_ignored": True,
                "reconciliation_reason": "missing_or_ambiguous_broker_order_identity",
                "source": str(payload.get("source") or ""),
            }
        if strict_broker_identity:
            order_qty_valid, strict_order_qty = _strict_broker_quantity(
                payload.get("order_qty"),
                missing_value=None,
            )
            filled_qty_valid, strict_filled_qty = _strict_broker_quantity(
                payload.get("filled_qty_total"),
                missing_value=0,
            )
            remaining_qty_valid, strict_remaining_qty = _strict_broker_quantity(
                payload.get("remaining_qty"),
                missing_value=None,
            )
            existing_filled_qty_valid, strict_existing_filled_qty = (
                _strict_broker_quantity(
                    rows[index].get("filled_qty"),
                    missing_value=0,
                )
            )
            effective_filled_qty = (
                strict_existing_filled_qty or 0
                if is_cancel_confirmation
                else max(strict_existing_filled_qty or 0, strict_filled_qty or 0)
            )
            quantities_valid = bool(
                order_qty_valid
                and filled_qty_valid
                and remaining_qty_valid
                and existing_filled_qty_valid
                and strict_order_qty is not None
                and strict_order_qty > 0
                and strict_filled_qty is not None
                and effective_filled_qty <= strict_order_qty
                and (
                    strict_remaining_qty is None
                    or (
                        strict_remaining_qty <= strict_order_qty
                        and effective_filled_qty + strict_remaining_qty
                        <= strict_order_qty
                    )
                )
            )
            if not quantities_valid:
                return {
                    "reconciliation_ignored": True,
                    "reconciliation_reason": "impossible_broker_order_quantities",
                    "source": str(payload.get("source") or ""),
                }
        row = dict(rows[index]) if index is not None else {}

        requested_qty_value = (
            (row.get("qty") or row.get("order_qty") or payload.get("order_qty") or 0)
            if is_cancel_confirmation
            else (payload.get("order_qty") or row.get("qty") or row.get("order_qty") or 0)
        )
        requested_qty = int(abs(float(requested_qty_value)))
        existing_filled_qty = int(abs(float(row.get("filled_qty") or 0)))
        incoming_filled_qty = (
            existing_filled_qty
            if is_cancel_confirmation
            else int(abs(float(payload.get("filled_qty_total") or 0)))
        )
        filled_qty_total = max(existing_filled_qty, incoming_filled_qty)
        remaining_qty_raw = payload.get("remaining_qty")
        remaining_qty = (
            0
            if is_cancel_confirmation
            else None if remaining_qty_raw in (None, "") else int(abs(float(remaining_qty_raw or 0)))
        )
        status = self._status_from_quantities(
            requested_qty=requested_qty,
            filled_qty_total=filled_qty_total,
            remaining_qty=remaining_qty,
            status_hint=str(payload.get("order_status") or ""),
            existing_status=str(row.get("normalized_status") or row.get("status") or ""),
            original_order_no=str(payload.get("original_order_no") or row.get("original_order_no") or ""),
        )
        existing_status = _canonical_status_hint(row.get("normalized_status") or row.get("status"))
        if existing_status in _TERMINAL_STATUSES:
            if strict_broker_identity and not is_cancel_confirmation and incoming_filled_qty > 0:
                # Enrich evidence without reopening or rewriting a terminal order.
                _record_positive_broker_fill(row, payload, incoming_filled_qty)
                row["filled_qty"] = filled_qty_total
                rows[index] = row
                self._save(db)
            return dict(row)
        if status in _TERMINAL_STATUSES and not terminal_transition_authorized:
            if row:
                return dict(row)
            return {
                "reconciliation_ignored": True,
                "reconciliation_reason": "terminal_status_from_nonterminal_source",
                "source": str(payload.get("source") or ""),
            }
        raw_order_status = payload.get("order_status", row.get("order_status_text"))

        incoming_fill_price = payload.get("fill_price")
        fill_price = (
            row.get("fill_price")
            if incoming_fill_price is None
            or (
                isinstance(incoming_fill_price, str)
                and not incoming_fill_price.strip()
            )
            else incoming_fill_price
        )
        incoming_last_fill_qty = payload.get("last_fill_qty")
        last_fill_qty = (
            row.get("last_fill_qty")
            if incoming_last_fill_qty is None
            or (
                isinstance(incoming_last_fill_qty, str)
                and not incoming_last_fill_qty.strip()
            )
            else incoming_last_fill_qty
        )

        row.update(
            {
                "ts": row.get("ts") or _now_iso(),
                "updated_at": _now_iso(),
                "broker_mode": str(payload.get("broker_mode") or row.get("broker_mode") or "real"),
                "code": code or row.get("code"),
                "name": payload.get("name") or row.get("name"),
                "action": action or row.get("action"),
                "status": status,
                "fill_pending": status in _WORKING_STATUSES,
                "qty": requested_qty or int(abs(float(row.get("qty") or 0))),
                "order_qty": requested_qty or int(abs(float(row.get("order_qty") or 0))),
                "filled_qty": filled_qty_total,
                "remaining_qty": remaining_qty,
                "submitted_price": payload.get("submitted_price", row.get("submitted_price")),
                "fill_price": fill_price,
                "last_fill_qty": last_fill_qty,
                "order_no": (
                    str(row.get("order_no") or order_no)
                    if is_cancel_confirmation and row
                    else _preserve_broker_order_no(row.get("order_no"), order_no)
                    if strict_broker_identity
                    else order_no or row.get("order_no")
                ),
                "original_order_no": payload.get("original_order_no", row.get("original_order_no")),
                "account_no": payload.get("account_no", row.get("account_no")),
                "order_status_text": raw_order_status,
                "raw_order_status": raw_order_status,
                "normalized_status": status,
                "order_time": payload.get("order_time", row.get("order_time")),
                "order_date": payload.get("order_date", row.get("order_date")),
                "sync_source": payload.get("source", row.get("sync_source")),
                "last_sync_at": _now_iso(),
            }
        )
        if status in {"CANCELLED", "CANCELED"} and row.get("original_order_no"):
            row["cancel_original_order_no"] = row.get("original_order_no")
            row["cancel_confirmation_order_no"] = order_no

        if payload.get("metadata") is not None:
            row["sync_metadata"] = payload.get("metadata")
        if strict_broker_identity and not is_cancel_confirmation and incoming_filled_qty > 0:
            _record_positive_broker_fill(row, payload, incoming_filled_qty)
        if row["status"] == "FILLED":
            row["filled_at"] = row.get("filled_at") or _now_iso()
        normalized_terminal_evidence_source = str(terminal_evidence_source or "").strip()
        if status in _TERMINAL_STATUSES and normalized_terminal_evidence_source:
            row["terminal_reconciled_at"] = row.get("terminal_reconciled_at") or _now_iso()
            row["terminal_reconciled_reason"] = row.get("terminal_reconciled_reason") or (
                f"{normalized_terminal_evidence_source}_terminal_evidence"
            )
        if self._normalize_action(row.get("action")) == "SELL":
            cost_basis = _to_float(row.get("cost_basis_price"))
            if cost_basis is None:
                cost_basis = _to_float(row.get("position_avg_price"))
            fill_price = _to_float(row.get("fill_price"))
            filled_qty = int(abs(float(row.get("filled_qty") or 0)))
            if cost_basis is not None and fill_price is not None and filled_qty > 0:
                row["realized_pnl"] = round((fill_price - cost_basis) * filled_qty, 4)

        if index is None:
            rows.append(row)
        else:
            rows[index] = row
        self._save(db)
        return row

    def apply_chejan_events(self, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        updated: list[dict[str, Any]] = []
        for event in events:
            if str(event.get("event_type") or "") != "order":
                continue
            updated.append(
                self.upsert_live_order(
                    {
                        "source": "chejan",
                        "account_no": event.get("account_no"),
                        "order_no": event.get("order_no"),
                        "original_order_no": event.get("original_order_no"),
                        "code": event.get("code"),
                        "name": event.get("name"),
                        "action": event.get("action"),
                        "order_status": event.get("order_status"),
                        "order_qty": event.get("order_qty"),
                        "remaining_qty": event.get("unfilled_qty"),
                        "filled_qty_total": event.get("filled_qty_total"),
                        "submitted_price": event.get("order_price"),
                        "fill_price": event.get("fill_price"),
                        "last_fill_qty": event.get("unit_fill_qty") or event.get("fill_qty"),
                        "order_time": event.get("order_time"),
                        "metadata": {"event_at": event.get("event_at"), "raw_fids": event.get("raw_fids", {})},
                        "order_date": event.get("event_at"),
                    },
                    strict_broker_identity=True,
                    terminal_transition_authorized=True,
                    terminal_evidence_source="chejan",
                )
            )
        return updated

    def apply_open_orders(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        updated: list[dict[str, Any]] = []
        for raw in rows:
            payload = dict(raw)
            payload.setdefault("order_date", _now_iso())
            updated.append(
                self.upsert_live_order(
                    payload,
                    strict_broker_identity=True,
                    terminal_transition_authorized=False,
                )
            )
        return updated

    def apply_order_history(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        updated: list[dict[str, Any]] = []
        for raw in rows:
            payload = dict(raw)
            evidence_source = str(payload.get("source") or "order_history").strip()
            payload.setdefault("source", evidence_source)
            self._backfill_legacy_terminal_fill_identity(payload)
            updated.append(
                self.upsert_live_order(
                    payload,
                    strict_broker_identity=True,
                    terminal_transition_authorized=True,
                    terminal_evidence_source=evidence_source,
                )
            )
        return updated

    @_serialized_mutation
    def mark_submitted_filled(
        self,
        *,
        code: str,
        action: str,
        fill_price: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        rows = self._load().setdefault("orders", [])
        index = self._find_matching_index(rows, code=code, action=action)
        if index is None:
            return False
        row = dict(rows[index])
        requested_qty = int(abs(float(row.get("qty") or row.get("order_qty") or 0)))
        self.upsert_live_order(
            {
                "source": "legacy_mark_filled",
                "order_no": row.get("order_no"),
                "code": row.get("code"),
                "action": row.get("action"),
                "order_qty": requested_qty,
                "filled_qty_total": requested_qty,
                "remaining_qty": 0,
                "fill_price": fill_price if fill_price is not None else row.get("submitted_price"),
                "metadata": metadata,
            }
        )
        return True

    @_serialized_mutation
    def expire_missing_live_open_orders(
        self,
        *,
        live_order_nos: set[str] | list[str] | tuple[str, ...],
        as_of: str | None = None,
    ) -> list[dict[str, Any]]:
        active_order_nos = {str(value or "").strip() for value in live_order_nos if str(value or "").strip()}
        today_prefix = str(as_of or _now_iso())[:10]
        db = self._load()
        rows = db.setdefault("orders", [])
        updated: list[dict[str, Any]] = []
        updated_at = _now_iso()

        for index, raw in enumerate(rows):
            row = dict(raw)
            if str(row.get("broker_mode") or "").lower() != "real":
                continue
            if not self._working(row):
                continue
            ts = str(row.get("ts") or "")
            if not ts or ts[:10] >= today_prefix:
                continue
            order_no = str(row.get("order_no") or "").strip()
            if order_no and order_no in active_order_nos:
                continue

            row.update(
                {
                    "status": "EXPIRED",
                    "normalized_status": "EXPIRED",
                    "fill_pending": False,
                    "updated_at": updated_at,
                    "terminal_reconciled_at": updated_at,
                    "terminal_reconciled_reason": "missing_from_live_open_orders",
                }
            )
            rows[index] = row
            updated.append(dict(row))

        if updated:
            self._save(db)
        return updated
