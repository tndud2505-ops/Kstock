from __future__ import annotations

import hashlib
import json
import math
import os
import re
import socket
import sqlite3
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Mapping

from domains.execution.kiwoom_rest_execution_adapter import (
    KST,
    KiwoomRestAuthorizedOrderIntent,
    KiwoomRestExecutionAdapter,
    KiwoomRestExecutionConfig,
    KiwoomRestOrderIntent,
)
from domains.execution.order_store_infra import OrderStore
from domains.execution import strategy_instance_ledger
from domains.execution.strategy_registry import resolve_instances
from domains.execution.longterm_plan_identity import longterm_plan_identity
from scripts.market_data_lifecycle import latest_completed_session_date
from domains.execution.preclose_rerank_contract import (
    STRATEGY_ID as PRECLOSE_STRATEGY_ID,
    SUBMIT_WINDOW_END as PRECLOSE_SUBMIT_WINDOW_END,
    SUBMIT_WINDOW_START as PRECLOSE_SUBMIT_WINDOW_START,
)
from domains.execution.rest_live_pilot_arm_store import RestLivePilotArmStore
from domains.execution.rest_live_pilot_policy import (
    BUY_WINDOW_END,
    BUY_WINDOW_START,
    MAX_STATE_AGE_SECONDS,
    RestLivePilotPolicy,
    RestLivePilotRequest,
    RestLivePilotState,
    RestLivePilotWorkingOrder,
    evaluate_rest_live_pilot,
)
from domains.market_data.kiwoom_rest_client import _UrllibSession
from domains.market_data.provider_factory import load_key_value_env
from domains.universe.symbol_exclusion_policy import (
    DEFAULT_SYMBOL_EXCLUSION_PATH,
    autotrade_blocked_codes,
    is_autotrade_entry_blocked,
)


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EXECUTION_ENV_PATH = ROOT / "kiwoom.rest.execution.env"
DEFAULT_EXECUTION_ALLOWLIST_ENV_PATH = ROOT / "kiwoom.rest.execution.allowlist.env"
DEFAULT_MARKET_ENV_PATH = ROOT / "kiwoom.rest.env"
ORDER_JOURNAL_SCHEMA_VERSION = 1
ORDER_JOURNAL_TABLE = "rest_pilot_order_intents"
ORDER_JOURNAL_INDEXES = frozenset(
    {
        "idx_rest_pilot_authority_side",
        "idx_rest_pilot_cancel_original",
    }
)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _truthy(value: Any) -> bool:
    return _text(value).lower() in {"1", "true", "yes", "on"}


def _normalize_account(value: Any) -> str:
    normalized = _text(value).replace("-", "").replace(" ", "")
    if not (8 <= len(normalized) <= 12 and normalized.isdigit()):
        raise ValueError("a valid intended Kiwoom REST trading account is required")
    return normalized


def _normalize_symbol(value: Any) -> str:
    normalized = _text(value).upper()
    if normalized.startswith("A") and len(normalized) == 7:
        normalized = normalized[1:]
    if not (len(normalized) == 6 and normalized.isdigit()):
        raise ValueError("pilot symbols must be six-digit KRX codes")
    return normalized


def _allowlist_fingerprint(codes: tuple[str, ...]) -> str:
    return hashlib.sha256("\n".join(sorted(codes)).encode("ascii")).hexdigest()


def _durable_buy_brake_engaged(path: Path) -> bool:
    try:
        return path.exists()
    except OSError:
        return True


def _is_exact_one_share_broker_trade(
    row: Mapping[str, Any],
    trade: Mapping[str, str],
) -> bool:
    order_qty = row.get("order_qty")
    remaining_qty = row.get("remaining_qty")
    filled_qty = row.get("filled_qty_total")
    if any(type(value) is not int for value in (order_qty, remaining_qty, filled_qty)):
        return False
    assert isinstance(order_qty, int)
    assert isinstance(remaining_qty, int)
    assert isinstance(filled_qty, int)
    if (
        order_qty != 1
        or not 0 <= remaining_qty <= 1
        or not 0 <= filled_qty <= 1
        or remaining_qty + filled_qty > order_qty
    ):
        return False
    return (
        _text(row.get("order_no")) == _text(trade.get("broker_order_no"))
        and _text(row.get("code")) == _text(trade.get("code"))
        and _text(row.get("action")).lower() == _text(trade.get("side")).lower()
    )


def _resolve_path(root: Path, value: Any, default: str) -> Path:
    path = Path(_text(value) or default)
    return path if path.is_absolute() else root / path


def _runtime_commit(root: Path) -> str:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        check=False,
    )
    if result.returncode != 0 or not result.stdout.strip():
        raise RuntimeError("unable to verify the REST pilot runtime commit")
    return result.stdout.strip()


def _worktree_is_clean(root: Path) -> bool:
    scope = [
        ".",
        ":(exclude)docs",
        ":(exclude).workbench",
        ":(exclude)tests",
        ":(exclude)public-web/public/data",
    ]

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )

    # A rollback mounts Git metadata captured in a separate checkout. Its index
    # stat cache therefore has different mtimes from the identical files baked
    # into the image, and the read-only mount cannot refresh that cache. Compare
    # content instead of trusting porcelain's stat-only M records.
    tracked = run("diff", "--quiet", "--", *scope)
    staged = run("diff", "--cached", "--quiet", "HEAD", "--", *scope)
    untracked = run("ls-files", "--others", "--exclude-standard", "--", *scope)
    if tracked.returncode not in {0, 1} or staged.returncode not in {0, 1}:
        raise RuntimeError("unable to verify the REST pilot tracked worktree")
    if untracked.returncode != 0:
        raise RuntimeError("unable to verify the REST pilot untracked worktree")
    # Documentation, rendered-review assets, and generated public data are
    # not runtime source. Excluding those paths keeps the commit/worktree gate
    # portable across Windows case-insensitive checkouts and Linux containers
    # while still requiring all code, config, and deployment paths to be clean.
    return bool(
        tracked.returncode == 0
        and staged.returncode == 0
        and not untracked.stdout.strip()
    )


class _NoRetryRateLimitedSession:
    """POST-only HTTPS session with a global 5-request-per-second ceiling."""

    def __init__(
        self,
        *,
        delegate: Any | None = None,
        requests_per_second: float = 5.0,
        sleeper: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if requests_per_second <= 0 or requests_per_second > 5:
            raise ValueError("requests_per_second must be between 0 and 5")
        self._delegate = delegate or _UrllibSession()
        self._interval = 1.0 / float(requests_per_second)
        self._sleeper = sleeper
        self._monotonic = monotonic
        self._lock = threading.Lock()
        self._last_request_at = 0.0

    def post(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        json: Mapping[str, Any],
        timeout: float,
    ) -> Any:
        if not _text(url).startswith("https://api.kiwoom.com/"):
            raise RuntimeError("Kiwoom REST execution transport refused a non-live origin")
        transport_headers = {
            "Accept": "application/json",
            "User-Agent": "KSTOCK-KiwoomREST/1.0",
            **dict(headers),
        }
        with self._lock:
            now = self._monotonic()
            wait_seconds = max(0.0, self._last_request_at + self._interval - now)
            if wait_seconds > 0:
                self._sleeper(wait_seconds)
                now += wait_seconds
            self._last_request_at = now
        if callable(getattr(self._delegate, "post", None)):
            return self._delegate.post(
                url,
                headers=transport_headers,
                json=dict(json),
                timeout=timeout,
            )
        return self._delegate.request(
            method="POST",
            url=url,
            headers=transport_headers,
            json=dict(json),
            timeout=timeout,
        )


class _ProcessFileLock:
    """One host-local runtime lock; the OS releases it when the process exits."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self.path.open("a+b")
        self._locked = False
        try:
            self._handle.seek(0, os.SEEK_END)
            if self._handle.tell() == 0:
                self._handle.write(b"\0")
                self._handle.flush()
            self._handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self._handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._locked = True
        except Exception as exc:
            self._handle.close()
            raise RuntimeError("another Kiwoom REST live-pilot runtime already owns this host lock") from exc

    def release(self) -> None:
        if not self._locked:
            return
        try:
            self._handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
        finally:
            self._locked = False
            self._handle.close()

    def __del__(self) -> None:
        try:
            self.release()
        except Exception:
            pass


@dataclass(frozen=True, slots=True)
class _PendingAuthorization:
    authorization_id: str
    authority_nonce: str
    fingerprint: str
    side: str
    code: str
    original_order_no: str
    observed_at: datetime
    arm_date: date | None = None
    arm_expires_at: datetime | None = None
    intent: KiwoomRestOrderIntent | None = None


class RestLivePilotOrderJournal:
    """Durable no-replay ledger for BUY, SELL, and CANCEL submissions."""

    def __init__(self, path: str | Path, *, timeout_seconds: float = 10.0) -> None:
        self.path = Path(path)
        self.timeout_seconds = max(float(timeout_seconds), 0.1)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.path,
            timeout=self.timeout_seconds,
            isolation_level=None,
        )
        connection.row_factory = sqlite3.Row
        connection.execute(f"PRAGMA busy_timeout = {int(self.timeout_seconds * 1000)}")
        connection.execute("PRAGMA synchronous = FULL")
        return connection

    def strategy_holding_owners(self, *, account: str, registry=None) -> dict[str, str]:
        connection = self._connect()
        try:
            connection.execute("BEGIN")
            strategy_instance_ledger.validate_owner_kinds(connection, registry)
            return strategy_instance_ledger.holding_owners(connection, account=account)
        finally:
            connection.close()

    def strategy_holding_entry_keys(self, *, account: str) -> dict[str, str]:
        connection = self._connect()
        try:
            connection.execute("BEGIN")
            return strategy_instance_ledger.holding_entry_keys(connection, account=account)
        finally:
            connection.close()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = self._connect()
        try:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA synchronous = FULL")
            connection.execute("BEGIN IMMEDIATE")
            version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            table_exists = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                (ORDER_JOURNAL_TABLE,),
            ).fetchone() is not None
            if version == 0 and not table_exists:
                connection.execute(
                    """
                    CREATE TABLE rest_pilot_order_intents (
                    idempotency_key TEXT PRIMARY KEY NOT NULL,
                    payload_hash TEXT NOT NULL,
                    authorization_id TEXT NOT NULL,
                    authority_nonce TEXT NOT NULL,
                    side TEXT NOT NULL,
                    code TEXT NOT NULL,
                    original_order_no TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('RESERVED', 'SUBMITTED')),
                    broker_order_no TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                    """
                )
                connection.execute(
                    """
                    CREATE UNIQUE INDEX idx_rest_pilot_authority_side
                    ON rest_pilot_order_intents(authority_nonce, side, original_order_no)
                    """
                )
                connection.execute(
                    """
                    CREATE UNIQUE INDEX idx_rest_pilot_cancel_original
                    ON rest_pilot_order_intents(authority_nonce, original_order_no)
                    WHERE side IN ('cancel_buy', 'cancel_sell')
                    """
                )
                connection.execute(f"PRAGMA user_version = {ORDER_JOURNAL_SCHEMA_VERSION}")
            elif version != ORDER_JOURNAL_SCHEMA_VERSION or not table_exists:
                raise RuntimeError("unsupported or incomplete REST pilot order journal schema")
            self._validate_schema(connection)
            self._enable_terminal_rejections(connection)
            self._enable_unsent_cancel_retries(connection)
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _enable_unsent_cancel_retries(connection: sqlite3.Connection) -> None:
        # Keep one active cancellation per original order. Only proof that no
        # transport began permits a different attempt; replay keys stay unique.
        indexes = dict(connection.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='index' AND name IN "
            "('idx_rest_pilot_authority_side', 'idx_rest_pilot_cancel_original')"
        ))
        if len(indexes) == 2 and all("NOT_SENT" in sql for sql in indexes.values()):
            return
        connection.execute("DROP INDEX idx_rest_pilot_authority_side")
        connection.execute("DROP INDEX idx_rest_pilot_cancel_original")
        connection.execute("""CREATE UNIQUE INDEX idx_rest_pilot_authority_side
            ON rest_pilot_order_intents(authority_nonce, side, original_order_no)
            WHERE NOT (side IN ('cancel_buy', 'cancel_sell') AND status = 'NOT_SENT')""")
        connection.execute("""CREATE UNIQUE INDEX idx_rest_pilot_cancel_original
            ON rest_pilot_order_intents(authority_nonce, original_order_no)
            WHERE side IN ('cancel_buy', 'cancel_sell') AND status <> 'NOT_SENT'""")

    @staticmethod
    def _enable_terminal_rejections(connection: sqlite3.Connection) -> None:
        # Additive v1 extension: old readers ignore terminal rows and old writers
        # use explicit column lists. Keep rollback readers usable, and preserve
        # every no-replay key/index in the same atomic transaction.
        columns = {row[1] for row in connection.execute("PRAGMA table_info(rest_pilot_order_intents)")}
        if "rejection_json" in columns:
            sql = connection.execute("SELECT sql FROM sqlite_master WHERE name='rest_pilot_order_intents'").fetchone()[0]
            if "'REJECTED'" not in sql:
                raise RuntimeError("incomplete terminal rejection journal extension")
            if "'NOT_SENT'" in sql:
                return
        expected_columns = {
            "idempotency_key", "payload_hash", "authorization_id", "authority_nonce",
            "side", "code", "original_order_no", "status", "broker_order_no",
            "created_at", "updated_at",
        }
        if columns not in (expected_columns, expected_columns | {"rejection_json"}):
            raise RuntimeError("refusing to discard unknown order journal columns")
        connection.execute("""
            CREATE TABLE rest_pilot_order_intents_terminal (
                idempotency_key TEXT PRIMARY KEY NOT NULL,
                payload_hash TEXT NOT NULL,
                authorization_id TEXT NOT NULL,
                authority_nonce TEXT NOT NULL,
                side TEXT NOT NULL,
                code TEXT NOT NULL,
                original_order_no TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('RESERVED', 'SUBMITTED', 'REJECTED', 'NOT_SENT')),
                broker_order_no TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                rejection_json TEXT NOT NULL DEFAULT ''
            )
        """)
        rejection_column = "rejection_json" if "rejection_json" in columns else "''"
        connection.execute(f"""
            INSERT INTO rest_pilot_order_intents_terminal
            SELECT idempotency_key, payload_hash, authorization_id, authority_nonce,
                   side, code, original_order_no, status, broker_order_no,
                   created_at, updated_at, {rejection_column} FROM rest_pilot_order_intents
        """)
        connection.execute("DROP TABLE rest_pilot_order_intents")
        connection.execute("ALTER TABLE rest_pilot_order_intents_terminal RENAME TO rest_pilot_order_intents")
        connection.execute("""
            CREATE UNIQUE INDEX idx_rest_pilot_authority_side
            ON rest_pilot_order_intents(authority_nonce, side, original_order_no)
        """)
        connection.execute("""
            CREATE UNIQUE INDEX idx_rest_pilot_cancel_original
            ON rest_pilot_order_intents(authority_nonce, original_order_no)
            WHERE side IN ('cancel_buy', 'cancel_sell')
        """)

    def mark_not_sent(
        self, *, key: str, authorization_id: str, result: Mapping[str, Any], now: datetime
    ) -> None:
        """Retain the replay key when this invocation never entered order transport."""
        if (
            result.get("status") != "NOT_SENT"
            or result.get("accepted") is not False
            or result.get("submitted") is not False
            or result.get("order_transport_started") is not False
            or result.get("blocked_status") not in {
                "ACCOUNT_SCOPE_CHECK_FAILED", "ACCOUNT_SCOPE_MISMATCH",
                "PRE_SUBMIT_GUARD_FAILED", "PRE_SUBMIT_REVALIDATION_REQUIRED",
            }
            or _text(result.get("ord_no")) or _text(result.get("order_no"))
            or result.get("http_status") is not None
            or _text(result.get("idempotency_key")) != _text(key)
            or _text(result.get("authorization_id")) != _text(authorization_id)
        ):
            raise RuntimeError("matching pre-transport failure evidence is required")
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            updated = connection.execute("""
                UPDATE rest_pilot_order_intents
                SET status = 'NOT_SENT', rejection_json = ?, updated_at = ?
                WHERE idempotency_key = ? AND authorization_id = ?
                  AND status = 'RESERVED' AND broker_order_no = ''
            """, (json.dumps(dict(result), ensure_ascii=True, sort_keys=True),
                  now.astimezone(KST).isoformat(timespec="microseconds"),
                  _text(key), _text(authorization_id)))
            if updated.rowcount != 1:
                raise RuntimeError("reserved pre-transport failure could not be bound")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def mark_rejected(
        self, *, key: str, authorization_id: str, result: Mapping[str, Any], now: datetime
    ) -> None:
        code = result.get("ret_code")
        http_status = result.get("http_status")
        # Legacy adapter records did not retain HTTP status. Those records are
        # accepted only through the operator's separately verified recovery;
        # present transport evidence must always agree with rejection semantics.
        if http_status is not None and (
            isinstance(http_status, bool) or not isinstance(http_status, int)
            or not (200 <= http_status < 300 or 400 <= http_status < 500 and http_status != 408)
        ):
            raise RuntimeError("ambiguous HTTP response cannot close a reservation")
        if (
            result.get("status") != "REJECTED"
            or result.get("accepted") is not False
            or result.get("submitted") is not False
            or isinstance(code, bool) or not isinstance(code, int) or code == 0
            or _text(result.get("ord_no")) or _text(result.get("order_no"))
            or _text(result.get("idempotency_key")) != _text(key)
            or _text(result.get("authorization_id")) != _text(authorization_id)
        ):
            raise RuntimeError("definitive matching broker rejection is required")
        evidence = json.dumps(dict(result), ensure_ascii=True, sort_keys=True)
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            updated = connection.execute("""
                UPDATE rest_pilot_order_intents
                SET status = 'REJECTED', rejection_json = ?, updated_at = ?
                WHERE idempotency_key = ? AND authorization_id = ?
                  AND status = 'RESERVED' AND broker_order_no = ''
            """, (evidence, now.astimezone(KST).isoformat(timespec="microseconds"),
                  _text(key), _text(authorization_id)))
            if updated.rowcount != 1:
                raise RuntimeError("reserved order rejection could not be bound")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _validate_schema(connection: sqlite3.Connection) -> None:
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if version != ORDER_JOURNAL_SCHEMA_VERSION:
            raise RuntimeError("REST pilot order journal schema version mismatch")
        columns = {
            _text(row[1])
            for row in connection.execute(f"PRAGMA table_info({ORDER_JOURNAL_TABLE})").fetchall()
        }
        required = {
            "idempotency_key",
            "payload_hash",
            "authorization_id",
            "authority_nonce",
            "side",
            "code",
            "original_order_no",
            "status",
            "broker_order_no",
            "created_at",
            "updated_at",
        }
        indexes = {
            _text(row[0])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            ).fetchall()
        }
        if not required.issubset(columns) or not ORDER_JOURNAL_INDEXES.issubset(indexes):
            raise RuntimeError("REST pilot order journal schema objects are missing")

    @staticmethod
    def _payload_hash(payload: Mapping[str, Any]) -> str:
        encoded = json.dumps(
            dict(payload),
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
            default=str,
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def reserve(
        self,
        *,
        key: str,
        payload: Mapping[str, Any],
        authorization: _PendingAuthorization,
        now: datetime,
        on_reserved: Callable[[sqlite3.Connection], None] | None = None,
    ) -> bool:
        normalized_key = _text(key)
        if not normalized_key or _text(payload.get("authorization_id")) != authorization.authorization_id:
            return False
        timestamp = now.astimezone(KST).isoformat(timespec="microseconds")
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT INTO rest_pilot_order_intents (
                    idempotency_key, payload_hash, authorization_id,
                    authority_nonce, side, code, original_order_no,
                    status, broker_order_no, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'RESERVED', '', ?, ?)
                """,
                (
                    normalized_key,
                    self._payload_hash(payload),
                    authorization.authorization_id,
                    authorization.authority_nonce,
                    authorization.side,
                    authorization.code,
                    authorization.original_order_no,
                    timestamp,
                    timestamp,
                ),
            )
            if on_reserved is not None:
                on_reserved(connection)
            # Additive reference-only extension of the existing reservation.
            # It neither owns fill state nor grants an additional order right.
            connection.execute("""CREATE TABLE IF NOT EXISTS rest_entry_evidence_refs (
                idempotency_key TEXT PRIMARY KEY, entry_context TEXT NOT NULL,
                FOREIGN KEY(idempotency_key) REFERENCES rest_pilot_order_intents(idempotency_key))""")
            if payload.get("entry_context"):
                connection.execute("INSERT INTO rest_entry_evidence_refs VALUES (?,?)",
                    (normalized_key, json.dumps(payload["entry_context"], sort_keys=True)))
            connection.commit()
            return True
        except sqlite3.IntegrityError:
            connection.rollback()
            return False
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def mark_submitted(
        self,
        *,
        key: str,
        authorization_id: str,
        broker_order_no: str,
        now: datetime,
    ) -> None:
        order_no = _text(broker_order_no)
        if not order_no:
            raise RuntimeError("broker order number is required")
        timestamp = now.astimezone(KST).isoformat(timespec="microseconds")
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            updated = connection.execute(
                """
                UPDATE rest_pilot_order_intents
                SET status = 'SUBMITTED', broker_order_no = ?, updated_at = ?
                WHERE idempotency_key = ? AND authorization_id = ? AND status = 'RESERVED'
                """,
                (order_no, timestamp, _text(key), _text(authorization_id)),
            )
            if updated.rowcount != 1:
                raise RuntimeError("reserved pilot order result could not be bound")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def has_unresolved(self) -> bool:
        connection = self._connect()
        try:
            row = connection.execute(
                "SELECT 1 FROM rest_pilot_order_intents WHERE status = 'RESERVED' LIMIT 1"
            ).fetchone()
            return row is not None
        finally:
            connection.close()

    def submitted_order_numbers(self, *, authority_nonce: str) -> frozenset[str]:
        return frozenset(
            row["broker_order_no"]
            for row in self.submitted_trade_orders(authority_nonce=authority_nonce)
        )

    def submitted_trade_orders(self, *, authority_nonce: str) -> tuple[dict[str, str], ...]:
        connection = self._connect()
        try:
            rows = connection.execute(
                """
                SELECT idempotency_key, side, code, original_order_no,
                       broker_order_no, created_at
                FROM rest_pilot_order_intents
                WHERE authority_nonce = ?
                  AND status = 'SUBMITTED'
                  AND side IN ('buy', 'sell')
                  AND broker_order_no <> ''
                """,
                (_text(authority_nonce),),
            ).fetchall()
            return tuple(
                {
                    "idempotency_key": _text(row["idempotency_key"]),
                    "side": _text(row["side"]),
                    "code": _text(row["code"]),
                    "original_order_no": _text(row["original_order_no"]),
                    "broker_order_no": _text(row["broker_order_no"]),
                    "created_at": _text(row["created_at"]),
                }
                for row in rows
            )
        finally:
            connection.close()


class KiwoomRestLivePilotClient(KiwoomRestExecutionAdapter):
    """Production composition of REST account reads and bounded pilot orders."""

    def __init__(
        self,
        config: KiwoomRestExecutionConfig,
        *,
        session: Any,
        account_no: str,
        host_id: str,
        policy: RestLivePilotPolicy,
        runtime_commit_hash: str,
        arm_store: RestLivePilotArmStore,
        order_journal: RestLivePilotOrderJournal,
        durable_buy_brake_path: Path,
        market_data_client: Any | None = None,
        now: Callable[[], datetime] | None = None,
        runtime_lock: _ProcessFileLock | None = None,
    ) -> None:
        self.intended_account_no = _normalize_account(account_no)
        self.host_id = _text(host_id)
        self.pilot_policy = policy
        self.runtime_commit_hash = _text(runtime_commit_hash)
        self.pilot_arm_store = arm_store
        self.pilot_journal = order_journal
        self.durable_buy_brake_path = Path(durable_buy_brake_path)
        self._pilot_now = now or (lambda: datetime.now(KST))
        self._pilot_lock = threading.Lock()
        self._pending_authorizations: dict[str, _PendingAuthorization] = {}
        self._readiness_parts: set[str] = set()
        self._last_preflight_error = ""
        self._last_preflight_error_part: str | None = None
        self._financial_snapshot_ready = False
        self._runtime_lock = runtime_lock
        super().__init__(
            config,
            session=session,
            idempotency_guard=self._reserve_order,
            order_authorizer=self._authorize_order,
            order_result_recorder=self._record_order_result,
            pre_submit_guard=self._pre_submit_order,
            market_data_client=market_data_client,
            now=self._pilot_now,
        )

    def backend_status(self) -> dict[str, Any]:
        payload = super().backend_status()
        payload.update(
            {
                "accounts": [self.intended_account_no] if "accounts" in self._readiness_parts else [],
                "resolved_account_no": self.intended_account_no if "accounts" in self._readiness_parts else "",
                "account_resolved": "accounts" in self._readiness_parts,
                "financial_snapshot_ready": bool(self._financial_snapshot_ready),
                "last_error": self._last_preflight_error or None,
                "reconciliation_required": self._journal_unresolved(),
                "durable_buy_brake_path": str(self.durable_buy_brake_path),
                "durable_buy_brake_engaged": _durable_buy_brake_engaged(self.durable_buy_brake_path),
                "autotrade_blocked_symbols": sorted(autotrade_blocked_codes()),
                "autotrade_blocklist_path": str(DEFAULT_SYMBOL_EXCLUSION_PATH),
            }
        )
        return payload

    def _record_readiness(self, part: str, *, ready: bool = True) -> None:
        with self._pilot_lock:
            self._readiness_parts.add(part)
            required = {"accounts", "overview", "holdings", "open_orders", "history"}
            self._financial_snapshot_ready = ready and required.issubset(self._readiness_parts)
            # A later success of the same query supersedes its transient broker
            # error. Readiness itself still needs the complete five-part cycle.
            if self._financial_snapshot_ready or (
                self._last_preflight_error and getattr(self, "_last_preflight_error_part", None) == part
            ):
                self._last_preflight_error = ""
                self._last_preflight_error_part = None

    def _begin_readiness_cycle(self) -> None:
        with self._pilot_lock:
            self._readiness_parts.clear()
            self._financial_snapshot_ready = False

    def _record_read_failure(self, exc: BaseException, part: str | None = None) -> None:
        message = str(exc)[:500]
        with self._pilot_lock:
            self._readiness_parts.clear()
            self._financial_snapshot_ready = False
            if part is not None or message != getattr(self, "_last_preflight_error", ""):
                # Outer wrappers re-record the same exception without a part;
                # keep the query that actually failed.
                self._last_preflight_error_part = part
            self._last_preflight_error = message

    def _require_intended_account(self, account_no: str) -> str:
        normalized = _normalize_account(account_no)
        if normalized != self.intended_account_no:
            raise RuntimeError("requested account does not match the intended REST trading account")
        return normalized

    def get_account_numbers(self) -> list[str]:
        self._begin_readiness_cycle()
        try:
            accounts = super().get_account_numbers()
            if accounts != [self.intended_account_no]:
                raise RuntimeError("the REST token must resolve to exactly the intended trading account")
            self._record_readiness("accounts")
            return accounts
        except Exception as exc:
            self._record_read_failure(exc, "accounts")
            raise

    def get_account_overview(self, *, account_no: str, password: str = "") -> dict[str, Any]:
        self._require_intended_account(account_no)
        try:
            payload = super().get_account_overview(account_no=account_no, password=password)
            if payload.get("orderable_cash") is None:
                raise RuntimeError("REST account overview is missing orderable cash")
            self._record_readiness("overview")
            return payload
        except Exception as exc:
            self._record_read_failure(exc, "overview")
            raise

    def get_account_holdings(self, *, account_no: str, password: str = "") -> list[dict[str, Any]]:
        self._require_intended_account(account_no)
        try:
            rows = super().get_account_holdings(account_no=account_no, password=password)
            self._record_readiness("holdings")
            return rows
        except Exception as exc:
            self._record_read_failure(exc, "holdings")
            raise

    def get_open_orders(self, *, account_no: str) -> list[dict[str, Any]]:
        self._require_intended_account(account_no)
        try:
            rows = super().get_open_orders(account_no=account_no)
            self._record_readiness("open_orders")
            return rows
        except Exception as exc:
            self._record_read_failure(exc, "open_orders")
            raise

    def get_recent_order_history(
        self,
        *,
        account_no: str,
        password: str = "",
        order_date: str | None = None,
    ) -> list[dict[str, Any]]:
        self._require_intended_account(account_no)
        try:
            rows = super().get_recent_order_history(
                account_no=account_no,
                password=password,
                order_date=order_date,
            )
            self._record_readiness("history")
            return rows
        except Exception as exc:
            self._record_read_failure(exc, "history")
            raise

    def preflight_account(self) -> dict[str, Any]:
        try:
            accounts = self.get_account_numbers()
            overview = self.get_account_overview(account_no=self.intended_account_no)
            holdings = self.get_account_holdings(account_no=self.intended_account_no)
            open_orders = self.get_open_orders(account_no=self.intended_account_no)
            history = self.get_recent_order_history(account_no=self.intended_account_no)
            reconciliation_required = self._journal_unresolved()
            if not reconciliation_required:
                authority = self.pilot_arm_store.current_authority(
                    account_no=self.intended_account_no,
                    host_id=self.host_id,
                )
                if authority is not None:
                    reconciliation_required = self._load_policy_state().reconciliation_required
            ready = bool(self._financial_snapshot_ready and not reconciliation_required)
            return {
                "ok": ready,
                "provider": "kiwoom_rest",
                "server_mode": "real",
                "account_match": accounts == [self.intended_account_no],
                "financial_snapshot_ready": bool(self._financial_snapshot_ready),
                "orderable_cash_ready": overview.get("orderable_cash") is not None,
                "holdings_count": len(holdings),
                "open_orders_count": len(open_orders),
                "history_count": len(history),
                "reconciliation_required": reconciliation_required,
                "live_orders_enabled": bool(self.config.live_orders_enabled),
            }
        except Exception as exc:
            self._record_read_failure(exc)
            return {
                "ok": False,
                "provider": "kiwoom_rest",
                "server_mode": "real",
                "account_match": False,
                "financial_snapshot_ready": False,
                "reconciliation_required": self._journal_unresolved(),
                "live_orders_enabled": bool(self.config.live_orders_enabled),
                "error": str(exc)[:500],
            }

    def _journal_unresolved(self) -> bool:
        try:
            authority = self.pilot_arm_store.current_authority(
                account_no=self.intended_account_no,
                host_id=self.host_id,
            )
        except Exception:
            return True
        if authority is not None and not authority.buy_order_no:
            return True
        try:
            return self.pilot_journal.has_unresolved()
        except Exception:
            return True

    def _load_policy_state(self) -> RestLivePilotState:
        observed_at = self._pilot_now()
        accounts = self.get_account_numbers()
        if accounts != [self.intended_account_no]:
            raise RuntimeError("REST token account scope mismatch")
        overview = self.get_account_overview(account_no=self.intended_account_no)
        holdings = self.get_account_holdings(account_no=self.intended_account_no)
        open_orders = self.get_open_orders(account_no=self.intended_account_no)
        history = self.get_recent_order_history(account_no=self.intended_account_no)
        for row in (*holdings, *open_orders, *history):
            row_account = _normalize_account(row.get("account_no"))
            if row_account != self.intended_account_no:
                raise RuntimeError("REST account data contains a different account number")
        authority = self.pilot_arm_store.current_authority(
            account_no=self.intended_account_no,
            host_id=self.host_id,
        )
        authority_nonce = authority.nonce if authority is not None else ""
        authority_symbol = authority.symbol if authority is not None else ""
        submitted_trades = (
            self.pilot_journal.submitted_trade_orders(authority_nonce=authority_nonce)
            if authority_nonce
            else ()
        )
        trade_by_order_no = {
            row["broker_order_no"]: row
            for row in submitted_trades
            if row["broker_order_no"]
        }
        lifecycle_reconciliation = len(trade_by_order_no) != len(submitted_trades)

        current_exposure = 0.0
        position_symbols: set[str] = set()
        position_count = 0
        authority_holding_qty = 0
        authority_sellable_qty = 0
        for row in holdings:
            code = _text(row.get("code"))
            qty = int(row.get("qty") or 0)
            price = row.get("current_price")
            if qty > 0:
                position_count += 1
                position_symbols.add(code)
                if price is not None:
                    current_exposure += qty * float(price)
            if code == authority_symbol:
                authority_holding_qty += qty
                authority_sellable_qty += int(row.get("sellable_qty") or 0)

        working_order_symbols: set[str] = set()
        working_order_count = 0
        working_buy_exposure = 0.0
        pilot_orders: list[RestLivePilotWorkingOrder] = []
        exact_open_order_numbers: set[str] = set()
        for row in open_orders:
            remaining = int(row.get("remaining_qty") or 0)
            if remaining <= 0:
                continue
            working_order_count += 1
            code = _text(row.get("code"))
            side = _text(row.get("action")).upper()
            working_order_symbols.add(code)
            if side == "BUY":
                submitted_price = row.get("submitted_price")
                if submitted_price is not None:
                    working_buy_exposure += remaining * float(submitted_price)
            order_no = _text(row.get("order_no"))
            trade = trade_by_order_no.get(order_no)
            if authority is not None and code == authority_symbol and trade is None:
                lifecycle_reconciliation = True
            if authority is not None and trade is not None:
                if (
                    code != authority_symbol
                    or not _is_exact_one_share_broker_trade(row, trade)
                ):
                    lifecycle_reconciliation = True
                else:
                    exact_open_order_numbers.add(order_no)
                    pilot_orders.append(
                        RestLivePilotWorkingOrder(
                            order_no=order_no,
                            symbol=code,
                            side=side,
                            remaining_qty=remaining,
                        )
                    )

        bought_order_numbers = {
            _text(row.get("order_no"))
            for row in history
            if _text(row.get("action")).lower() == "buy" and _text(row.get("order_no"))
        }
        bought_symbols = {
            _text(row.get("code"))
            for row in history
            if _text(row.get("action")).lower() == "buy" and _text(row.get("code"))
        }
        pilot_sellable_qty = 0
        pilot_position_symbol = ""
        if authority is not None:
            if authority.created_at.astimezone(KST).date() != observed_at.astimezone(KST).date():
                lifecycle_reconciliation = True
            for trade in submitted_trades:
                if trade["code"] != authority_symbol or trade["side"] not in {"buy", "sell"}:
                    lifecycle_reconciliation = True
            buy_trade = trade_by_order_no.get(authority.buy_order_no)
            if (
                not authority.buy_order_no
                or buy_trade is None
                or buy_trade["side"] != "buy"
                or buy_trade["code"] != authority_symbol
            ):
                lifecycle_reconciliation = True

            relevant_history = [
                row
                for row in history
                if _text(row.get("code")) == authority_symbol
                and _text(row.get("action")).lower() in {"buy", "sell"}
            ]
            exact_history: list[dict[str, Any]] = []
            for row in relevant_history:
                trade = trade_by_order_no.get(_text(row.get("order_no")))
                if trade is None or not _is_exact_one_share_broker_trade(row, trade):
                    lifecycle_reconciliation = True
                else:
                    exact_history.append(row)
            filled_by_order: dict[str, int] = {}
            for row in exact_history:
                order_no = _text(row.get("order_no"))
                filled = int(row.get("filled_qty_total") or 0)
                filled_by_order[order_no] = max(filled_by_order.get(order_no, 0), filled)
            buy_filled = filled_by_order.get(authority.buy_order_no, 0)
            sell_filled = sum(
                filled_by_order.get(order_no, 0)
                for order_no, trade in trade_by_order_no.items()
                if trade["side"] == "sell"
            )
            pilot_net_qty = buy_filled - sell_filled
            if buy_filled not in {0, 1} or sell_filled not in {0, 1} or pilot_net_qty not in {0, 1}:
                lifecycle_reconciliation = True
            if authority_holding_qty != pilot_net_qty:
                lifecycle_reconciliation = True
            for order_no in trade_by_order_no:
                if order_no not in exact_open_order_numbers and order_no not in filled_by_order:
                    lifecycle_reconciliation = True
            if not lifecycle_reconciliation and pilot_net_qty == 1:
                pilot_position_symbol = authority_symbol
                pilot_sellable_qty = min(authority_sellable_qty, 1)

        reconciliation_required = self._journal_unresolved() or lifecycle_reconciliation
        return RestLivePilotState(
            current_exposure=current_exposure,
            working_buy_exposure=working_buy_exposure,
            working_order_count=working_order_count,
            position_count=position_count,
            new_buy_count_today=len(bought_order_numbers),
            working_order_symbols=frozenset(working_order_symbols),
            position_symbols=frozenset(position_symbols),
            bought_symbols_today=frozenset(bought_symbols),
            orderable_cash=overview.get("orderable_cash"),
            observed_at=observed_at,
            pilot_authority_nonce=authority_nonce,
            pilot_position_symbol=pilot_position_symbol,
            pilot_sellable_qty=pilot_sellable_qty,
            pilot_working_orders=tuple(pilot_orders),
            account_no=self.intended_account_no,
            query_complete=bool(self._financial_snapshot_ready),
            reconciliation_required=reconciliation_required,
        )

    def _authorize_order(self, intent: KiwoomRestOrderIntent) -> KiwoomRestAuthorizedOrderIntent | None:
        state = self._load_policy_state()
        side = intent.side.lower()
        if side == "buy" and _durable_buy_brake_engaged(self.durable_buy_brake_path):
            return None
        if side == "buy" and is_autotrade_entry_blocked(intent.code):
            return None
        context = intent.pilot_context
        if side == "buy":
            if context is None:
                return None
            request = RestLivePilotRequest(
                action="BUY",
                account_no=intent.account_no,
                host_id=self.host_id,
                symbol=intent.code,
                qty=intent.qty,
                order_type="LIMIT" if intent.hoga == "00" else "",
                limit_price=intent.price,
                venue="KRX",
                product_type="CASH",
                strategy=context.strategy,
                stop_loss=context.stop_loss,
                planned_loss=context.planned_loss,
                ctx_enabled=context.ctx_enabled,
                ctx_entry_allowed=context.ctx_entry_allowed,
                is_preclose=context.is_preclose,
                is_topup=context.is_topup,
                is_reentry=context.is_reentry,
                arm_nonce=context.arm_nonce,
            )
            authorization = self.pilot_arm_store.authorize_and_reserve(
                policy=self.pilot_policy,
                request=request,
                state=state,
                runtime_commit_hash=self.runtime_commit_hash,
                now=self._pilot_now(),
            )
            if not authorization.network_permitted or authorization.reservation is None:
                return None
            pending = _PendingAuthorization(
                authorization_id=authorization.reservation.reservation_id,
                authority_nonce=authorization.reservation.nonce,
                fingerprint=authorization.reservation.fingerprint,
                side=side,
                code=intent.code,
                original_order_no="",
                observed_at=state.observed_at,
                arm_date=authorization.decision.next_arm.arm_date if authorization.decision.next_arm else None,
                arm_expires_at=(
                    authorization.decision.next_arm.expires_at if authorization.decision.next_arm else None
                ),
            )
        else:
            action = "SELL" if side == "sell" else "CANCEL"
            order_type = "MARKET" if side == "sell" and intent.hoga == "03" else (
                "LIMIT" if side == "sell" else "CANCEL"
            )
            request = RestLivePilotRequest(
                action=action,
                account_no=intent.account_no,
                host_id=self.host_id,
                symbol=intent.code,
                qty=intent.qty,
                order_type=order_type,
                limit_price=intent.price if order_type == "LIMIT" else None,
                venue="KRX",
                product_type="CASH",
                order_no=intent.order_no,
                cancel_side="BUY" if side == "cancel_buy" else "SELL" if side == "cancel_sell" else "",
            )
            decision = evaluate_rest_live_pilot(
                policy=self.pilot_policy,
                request=request,
                state=state,
                arm=None,
                runtime_commit_hash=self.runtime_commit_hash,
                now=self._pilot_now(),
            )
            if not decision.accepted or decision.sealed_intent is None:
                return None
            pending = _PendingAuthorization(
                authorization_id=decision.sealed_intent.fingerprint,
                authority_nonce=decision.sealed_intent.authority_nonce,
                fingerprint=decision.sealed_intent.fingerprint,
                side=side,
                code=intent.code,
                original_order_no=intent.order_no,
                observed_at=state.observed_at,
            )
        with self._pilot_lock:
            self._pending_authorizations[pending.authorization_id] = pending
        return KiwoomRestAuthorizedOrderIntent(intent=intent, authorization_id=pending.authorization_id)

    def _reserve_order(self, key: str, payload: dict[str, Any]) -> bool:
        authorization_id = _text(payload.get("authorization_id"))
        with self._pilot_lock:
            pending = self._pending_authorizations.get(authorization_id)
        if pending is None:
            return False
        return self.pilot_journal.reserve(
            key=key,
            payload=payload,
            authorization=pending,
            now=self._pilot_now(),
        )

    def _pre_submit_order(self, authorized: KiwoomRestAuthorizedOrderIntent) -> bool:
        with self._pilot_lock:
            pending = self._pending_authorizations.get(authorized.authorization_id)
        if pending is None or authorized.intent.idempotency_key == "":
            return False
        current = self._pilot_now()
        if current.tzinfo is None or current.utcoffset() is None:
            return False
        observed = pending.observed_at
        if observed.tzinfo is None or observed.utcoffset() is None:
            return False
        current_kst = current.astimezone(KST)
        age_seconds = (current_kst - observed.astimezone(KST)).total_seconds()
        freshness_limit = max(0.0, float(MAX_STATE_AGE_SECONDS) - 1.0)
        if age_seconds < -5.0 or age_seconds > freshness_limit:
            return False
        if pending.side == "buy":
            expiry = pending.arm_expires_at
            if pending.arm_date is None or expiry is None or expiry.tzinfo is None or expiry.utcoffset() is None:
                return False
            local_time = current_kst.timetz().replace(tzinfo=None)
            if (
                current_kst.date() != pending.arm_date
                or current_kst.weekday() >= 5
                or not (BUY_WINDOW_START <= local_time <= BUY_WINDOW_END)
                or current_kst >= expiry.astimezone(KST)
            ):
                return False
            if _durable_buy_brake_engaged(self.durable_buy_brake_path):
                return False
        return True

    def _record_order_result(
        self,
        authorized: KiwoomRestAuthorizedOrderIntent,
        result: dict[str, Any],
    ) -> None:
        authorization_id = authorized.authorization_id
        with self._pilot_lock:
            pending = self._pending_authorizations.get(authorization_id)
        if pending is None:
            raise RuntimeError("pilot authorization metadata is unavailable")
        if result.get("status") == "NOT_SENT":
            self.pilot_journal.mark_not_sent(
                key=authorized.intent.idempotency_key, authorization_id=authorization_id,
                result=result, now=self._pilot_now(),
            )
            with self._pilot_lock:
                self._pending_authorizations.pop(authorization_id, None)
            return
        if result.get("status") == "REJECTED":
            self.pilot_journal.mark_rejected(
                key=authorized.intent.idempotency_key, authorization_id=authorization_id,
                result=result, now=self._pilot_now(),
            )
            with self._pilot_lock:
                self._pending_authorizations.pop(authorization_id, None)
            return
        order_no = _text(result.get("ord_no") or result.get("order_no"))
        self.pilot_journal.mark_submitted(
            key=authorized.intent.idempotency_key,
            authorization_id=authorization_id,
            broker_order_no=order_no,
            now=self._pilot_now(),
        )
        if pending.side == "buy":
            self.pilot_arm_store.bind_broker_order(
                nonce=pending.authority_nonce,
                fingerprint=pending.fingerprint,
                order_no=order_no,
                now=self._pilot_now(),
            )
        with self._pilot_lock:
            self._pending_authorizations.pop(authorization_id, None)


class KiwoomRestLiveGeneralClient(KiwoomRestExecutionAdapter):
    """REST execution composition for the existing multi-symbol engine.

    This path deliberately keeps the same account, host, commit, durable
    journal, and final pre-submit gates as the pilot. It removes only the
    pilot's one-symbol/one-share/arm-nonce restriction. Live orders remain
    disabled unless the dedicated execution env explicitly enables them.
    """

    kiwoom_rest_pilot = False

    def __init__(
        self,
        config: KiwoomRestExecutionConfig,
        *,
        session: Any,
        account_no: str,
        host_id: str,
        symbol_allowlist: frozenset[str],
        allow_all_symbols: bool,
        runtime_commit_hash: str,
        order_journal: RestLivePilotOrderJournal,
        authority_nonce: str,
        symbol_allowlist_id: str,
        symbol_allowlist_fingerprint: str,
        symbol_allowlist_source_commit: str,
        durable_buy_brake_path: Path,
        project_root: Path,
        strategy_registry: Mapping[str, Any] | None = None,
        strategy_planning_capital: float = 50_000_000,
        market_data_client: Any | None = None,
        now: Callable[[], datetime] | None = None,
        runtime_lock: _ProcessFileLock | None = None,
    ) -> None:
        self.intended_account_no = _normalize_account(account_no)
        self.host_id = _text(host_id)
        self.symbol_allowlist = frozenset(symbol_allowlist)
        self.allow_all_symbols = bool(allow_all_symbols)
        self.runtime_commit_hash = _text(runtime_commit_hash)
        self.order_journal = order_journal
        self.authority_nonce = _text(authority_nonce)
        self.symbol_allowlist_id = _text(symbol_allowlist_id)
        self.symbol_allowlist_fingerprint = _text(symbol_allowlist_fingerprint)
        self.symbol_allowlist_source_commit = _text(symbol_allowlist_source_commit)
        self.durable_buy_brake_path = Path(durable_buy_brake_path)
        self.project_root = Path(project_root).resolve()
        # Admission policy is distinct from live-order authority and persisted ownership.
        self._strategy_registry = (
            json.loads(json.dumps(strategy_registry)) if strategy_registry is not None else None
        )
        self._strategy_planning_capital = strategy_instance_ledger.number(strategy_planning_capital)
        self._broker_order_store = OrderStore(self.project_root / "cache" / "orders.json")
        self._general_now = now or (lambda: datetime.now(KST))
        self._general_lock = threading.Lock()
        self._pending_authorizations: dict[str, _PendingAuthorization] = {}
        self._readiness_parts: set[str] = set()
        self._financial_snapshot_ready = False
        self._last_preflight_error = ""
        self._last_preflight_error_part: str | None = None
        self._runtime_lock = runtime_lock
        super().__init__(
            config,
            session=session,
            idempotency_guard=self._reserve_order,
            order_authorizer=self._authorize_order,
            order_result_recorder=self._record_order_result,
            pre_submit_guard=self._pre_submit_order,
            market_data_client=market_data_client,
            now=self._general_now,
        )

    def backend_status(self) -> dict[str, Any]:
        payload = super().backend_status()
        payload.update(
            {
                "execution_mode": "general",
                "accounts": [self.intended_account_no] if "accounts" in self._readiness_parts else [],
                "resolved_account_no": self.intended_account_no if "accounts" in self._readiness_parts else "",
                "account_resolved": "accounts" in self._readiness_parts,
                "financial_snapshot_ready": bool(self._financial_snapshot_ready),
                "last_error": self._last_preflight_error or None,
                "reconciliation_required": self._journal_unresolved(),
                "symbol_allowlist_mode": "all_six_digit_krx" if self.allow_all_symbols else "explicit_immutable",
                "symbol_allowlist_count": len(self.symbol_allowlist),
                "symbol_allowlist_id": self.symbol_allowlist_id or None,
                "symbol_allowlist_fingerprint": self.symbol_allowlist_fingerprint or None,
                "symbol_allowlist_source_commit": self.symbol_allowlist_source_commit or None,
                "durable_buy_brake_path": str(self.durable_buy_brake_path),
                "durable_buy_brake_engaged": _durable_buy_brake_engaged(self.durable_buy_brake_path),
                "preclose_decision_authorization_enabled": True,
                "longterm_plan_authorization_enabled": True,
                "risk_reducing_exit_allowlist_bypass": True,
                "autotrade_blocked_symbols": sorted(autotrade_blocked_codes()),
                "autotrade_blocklist_path": str(DEFAULT_SYMBOL_EXCLUSION_PATH),
            }
        )
        return payload

    def _record_readiness(self, part: str, *, ready: bool = True) -> None:
        with self._general_lock:
            self._readiness_parts.add(part)
            required = {"accounts", "overview", "holdings", "open_orders", "history"}
            self._financial_snapshot_ready = ready and required.issubset(self._readiness_parts)
            # A later success of the same query supersedes its transient broker
            # error. Readiness itself still needs the complete five-part cycle.
            if self._financial_snapshot_ready or (
                self._last_preflight_error and getattr(self, "_last_preflight_error_part", None) == part
            ):
                self._last_preflight_error = ""
                self._last_preflight_error_part = None

    def _begin_readiness_cycle(self) -> None:
        with self._general_lock:
            self._readiness_parts.clear()
            self._financial_snapshot_ready = False

    def _record_read_failure(self, exc: BaseException, part: str | None = None) -> None:
        message = str(exc)[:500]
        with self._general_lock:
            self._readiness_parts.clear()
            self._financial_snapshot_ready = False
            if part is not None or message != getattr(self, "_last_preflight_error", ""):
                # Outer wrappers re-record the same exception without a part;
                # keep the query that actually failed.
                self._last_preflight_error_part = part
            self._last_preflight_error = message

    def _require_intended_account(self, account_no: str) -> str:
        normalized = _normalize_account(account_no)
        if normalized != self.intended_account_no:
            raise RuntimeError("requested account does not match the intended REST trading account")
        return normalized

    def get_account_numbers(self) -> list[str]:
        self._begin_readiness_cycle()
        try:
            accounts = super().get_account_numbers()
            if accounts != [self.intended_account_no]:
                raise RuntimeError("the REST token must resolve to exactly the intended trading account")
            self._record_readiness("accounts")
            return accounts
        except Exception as exc:
            self._record_read_failure(exc, "accounts")
            raise

    def get_account_overview(self, *, account_no: str, password: str = "") -> dict[str, Any]:
        self._require_intended_account(account_no)
        try:
            payload = super().get_account_overview(account_no=account_no, password=password)
            if payload.get("orderable_cash") is None:
                raise RuntimeError("REST account overview is missing orderable cash")
            self._record_readiness("overview")
            return payload
        except Exception as exc:
            self._record_read_failure(exc, "overview")
            raise

    def get_account_holdings(self, *, account_no: str, password: str = "") -> list[dict[str, Any]]:
        self._require_intended_account(account_no)
        try:
            rows = super().get_account_holdings(account_no=account_no, password=password)
            # Persisted ownership survives a disabled/missing admission registry.
            # Otherwise a lost position cache can relabel chart holdings as legacy.
            owners = self.order_journal.strategy_holding_owners(account=self.intended_account_no, registry=self._strategy_registry)
            entry_keys = self.order_journal.strategy_holding_entry_keys(account=self.intended_account_no)
            if self._strategy_registry is not None or owners:
                known = {item.id for item in resolve_instances(self._strategy_registry)} if self._strategy_registry else strategy_instance_ledger.STRATEGIES
                if set(owners.values()) - known:
                    raise RuntimeError("held strategy owner is missing from registry; retain its sell monitor")
                projected = []
                for row in rows:
                    if _normalize_account(row.get("account_no")) != self.intended_account_no:
                        raise RuntimeError("REST holdings contain a different account number")
                    code = _normalize_symbol(row.get("code"))
                    projected.append({**row, "engine_id": owners.get(code, strategy_instance_ledger.LEGACY),
                                      **({"position_entry_key": entry_keys.get(code, "")}
                                         if owners.get(code) not in {None, strategy_instance_ledger.LEGACY} else {})})
                rows = projected
            self._record_readiness("holdings")
            return rows
        except Exception as exc:
            self._record_read_failure(exc, "holdings")
            raise

    def get_open_orders(self, *, account_no: str) -> list[dict[str, Any]]:
        self._require_intended_account(account_no)
        try:
            rows = super().get_open_orders(account_no=account_no)
            self._record_readiness("open_orders")
            return rows
        except Exception as exc:
            self._record_read_failure(exc, "open_orders")
            raise

    def get_recent_order_history(
        self,
        *,
        account_no: str,
        password: str = "",
        order_date: str | None = None,
    ) -> list[dict[str, Any]]:
        self._require_intended_account(account_no)
        try:
            query_session = self._general_now().astimezone(KST).strftime("%Y%m%d")
            requested_date = _text(order_date) or query_session
            rows = super().get_recent_order_history(
                account_no=account_no,
                password=password,
                order_date=requested_date,
            )
            if requested_date != query_session:
                # The base adapter already used the date-bound details API;
                # historical evidence cannot satisfy current-account readiness.
                return rows
            if self._general_now().astimezone(KST).strftime("%Y%m%d") != query_session:
                raise RuntimeError("Order history crossed a KST session boundary; retry the dated query")
            # A partial-fill row does not prove the pending remainder is still
            # working: dated details may contain a later cancellation.
            observed = {_text(row.get("order_no")) for row in rows
                        if row.get("remaining_qty") == 0 and row.get("order_qty", 0) > 0
                        and row.get("filled_qty_total") == row.get("order_qty")}
            pending = self._broker_order_store.list_pending()
            needs_chart_session = any(
                row.get("engine_id") == strategy_instance_ledger.CHART
                and row.get("account_no") == self.intended_account_no
                and _text(row.get("order_date") or _text(row.get("ts"))[:10]).replace("-", "") == requested_date
                and not row.get("broker_fill_session")
                for row in self._broker_order_store.list_all()
            )
            if needs_chart_session or any(
                _text(row.get("broker_mode")).lower() == "real"
                and _text(row.get("account_no")) == self.intended_account_no
                and _text(row.get("ts"))[:10].replace("-", "") == requested_date
                and _text(row.get("order_no")) not in observed
                for row in pending
            ):
                rows += super().get_order_history_details(account_no=account_no, order_date=requested_date)
            if self._general_now().astimezone(KST).strftime("%Y%m%d") != query_session:
                raise RuntimeError("Order history crossed a KST session boundary; retry the dated query")
            self._record_readiness("history")
            return rows
        except Exception as exc:
            self._record_read_failure(exc, "history")
            raise

    def _capture_account_state(self, *, include_history: bool) -> dict[str, Any]:
        accounts = self.get_account_numbers()
        overview = self.get_account_overview(account_no=self.intended_account_no)
        holdings = self.get_account_holdings(account_no=self.intended_account_no)
        open_orders = self.get_open_orders(account_no=self.intended_account_no)
        history = (
            self.get_recent_order_history(account_no=self.intended_account_no)
            if include_history
            else []
        )
        for row in (*holdings, *open_orders, *history):
            if _normalize_account(row.get("account_no")) != self.intended_account_no:
                raise RuntimeError("REST account data contains a different account number")
        return {
            "accounts": accounts,
            "overview": overview,
            "holdings": holdings,
            "open_orders": open_orders,
            "history": history,
        }

    def _journal_unresolved(self) -> bool:
        try:
            if self.order_journal.has_unresolved():
                return True
            submitted = self.order_journal.submitted_trade_orders(authority_nonce=self.authority_nonce)
            if not submitted:
                return False
            reconciled = self._broker_synced_terminal_order_numbers(submitted)
            pending_reconciliation = tuple(
                row
                for row in submitted
                if _text(row.get("broker_order_no")) not in reconciled
            )
            if not pending_reconciliation:
                return False
            observed = {
                _text(row.get("order_no"))
                for row in (
                    self.get_open_orders(account_no=self.intended_account_no)
                    + self.get_recent_order_history(account_no=self.intended_account_no)
                )
                if _text(row.get("order_no"))
            }
            return any(
                _text(row.get("broker_order_no")) not in observed
                for row in pending_reconciliation
            )
        except Exception:
            return True

    def _broker_synced_terminal_order_numbers(
        self,
        submitted: tuple[dict[str, str], ...],
    ) -> frozenset[str]:
        """Resolve old submitted intents only from exact broker-synced terminal rows."""

        submitted_by_order_no = {
            _text(row.get("broker_order_no")): row
            for row in submitted
            if _text(row.get("broker_order_no"))
        }
        if not submitted_by_order_no:
            return frozenset()
        reconciled: set[str] = set()
        for row in self._broker_order_store.list_all():
            sync_source = _text(row.get("sync_source")).lower()
            if sync_source not in {"ka10075", "ka10076", "kt00007"}:
                continue
            order_no = _text(
                row.get("order_id") if sync_source == "ka10075" else row.get("order_no")
            )
            journal_row = submitted_by_order_no.get(order_no)
            if journal_row is None:
                continue
            if _text(row.get("broker_mode")).lower() != "real":
                continue
            try:
                if _normalize_account(row.get("account_no")) != self.intended_account_no:
                    continue
            except ValueError:
                continue
            try:
                if _normalize_symbol(row.get("code")) != _normalize_symbol(journal_row.get("code")):
                    continue
            except ValueError:
                continue
            expected_action = "BUY" if _text(journal_row.get("side")).lower() == "buy" else "SELL"
            if _text(row.get("action")).upper() != expected_action:
                continue
            status = _text(row.get("normalized_status") or row.get("status")).upper()
            if status not in {"FILLED", "CANCELLED", "CANCELED", "EXPIRED", "REJECTED"}:
                continue
            if row.get("fill_pending") is not False:
                continue
            try:
                remaining_raw = row.get("remaining_qty")
                filled_raw = row.get("filled_qty")
                if remaining_raw is None or remaining_raw == "":
                    continue
                remaining_qty = int(float(str(remaining_raw).strip().replace(",", "")))
                filled_qty = int(float(str(filled_raw or 0).strip().replace(",", "")))
            except (TypeError, ValueError):
                continue
            if sync_source in {"ka10076", "kt00007"}:
                if remaining_qty != 0 or (status == "FILLED" and filled_qty <= 0):
                    continue
                if sync_source == "kt00007":
                    metadata = row.get("metadata")
                    journal_date = self._kst_session_date(journal_row.get("created_at"))
                    evidence_date = _text(row.get("order_date")).replace("-", "")
                    try:
                        qty = int(row.get("qty") or 0)
                        order_qty = int(row.get("order_qty") or 0)
                    except (TypeError, ValueError):
                        continue
                    if (not isinstance(metadata, Mapping)
                        or _text(metadata.get("idempotency_key")) != _text(journal_row.get("idempotency_key"))
                        or not journal_date or evidence_date != journal_date.strftime("%Y%m%d")
                        or self._kst_session_date(row.get("ts")) != journal_date
                        or qty <= 0 or order_qty != qty or filled_qty > qty):
                        continue
            else:
                synced_order_no = _text(row.get("order_no"))
                if synced_order_no and synced_order_no != order_no:
                    continue
                metadata = row.get("metadata")
                if not isinstance(metadata, Mapping):
                    continue
                if _text(metadata.get("idempotency_key")) != _text(
                    journal_row.get("idempotency_key")
                ):
                    continue
                if _text(row.get("order_id")) != order_no:
                    continue
                try:
                    qty = int(float(str(row.get("qty") or "").strip().replace(",", "")))
                    order_qty = int(
                        float(str(row.get("order_qty") or "").strip().replace(",", ""))
                    )
                except (TypeError, ValueError):
                    continue
                if (
                    status not in {"CANCELLED", "CANCELED", "EXPIRED", "REJECTED"}
                    or filled_raw is None
                    or filled_raw == ""
                    or filled_qty != 0
                    or remaining_qty <= 0
                    or remaining_qty != qty
                    or remaining_qty != order_qty
                ):
                    continue
                journal_date = self._kst_session_date(journal_row.get("created_at"))
                broker_date = self._kst_session_date(row.get("ts"))
                current = self._general_now()
                if current.tzinfo is None:
                    continue
                if (
                    journal_date is None
                    or broker_date != journal_date
                    or journal_date >= current.astimezone(KST).date()
                ):
                    continue
            reconciled.add(order_no)
        return frozenset(reconciled)

    @staticmethod
    def _kst_session_date(value: Any) -> date | None:
        text = _text(value)
        if not text:
            return None
        if len(text) == 8 and text.isdigit():
            try:
                return date(int(text[:4]), int(text[4:6]), int(text[6:8]))
            except ValueError:
                return None
        try:
            observed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        if observed.tzinfo is None:
            return None
        return observed.astimezone(KST).date()

    def preflight_account(self) -> dict[str, Any]:
        try:
            state = self._capture_account_state(include_history=True)
            reconciliation_required = self._journal_unresolved()
            ready = bool(self._financial_snapshot_ready and not reconciliation_required)
            return {
                "ok": ready,
                "provider": "kiwoom_rest",
                "execution_mode": "general",
                "server_mode": "real",
                "account_match": state["accounts"] == [self.intended_account_no],
                "financial_snapshot_ready": bool(self._financial_snapshot_ready),
                "orderable_cash_ready": state["overview"].get("orderable_cash") is not None,
                "holdings_count": len(state["holdings"]),
                "open_orders_count": len(state["open_orders"]),
                "history_count": len(state["history"]),
                "reconciliation_required": reconciliation_required,
                "live_orders_enabled": bool(self.config.live_orders_enabled),
            }
        except Exception as exc:
            self._record_read_failure(exc)
            return {
                "ok": False,
                "provider": "kiwoom_rest",
                "execution_mode": "general",
                "server_mode": "real",
                "account_match": False,
                "financial_snapshot_ready": False,
                "reconciliation_required": True,
                "live_orders_enabled": bool(self.config.live_orders_enabled),
                "error": str(exc)[:500],
            }

    def _symbol_allowed(self, code: str) -> bool:
        return self.allow_all_symbols or code in self.symbol_allowlist

    def _preclose_decision_allows_buy(self, intent: KiwoomRestOrderIntent) -> bool:
        current = self._general_now()
        if current.tzinfo is None:
            return False
        current = current.astimezone(KST)
        current_time = current.timetz().replace(tzinfo=None)
        if not (PRECLOSE_SUBMIT_WINDOW_START <= current_time < PRECLOSE_SUBMIT_WINDOW_END):
            return False
        decision_path = (
            self.project_root
            / "cache"
            / "preclose_rerank"
            / f"{current.date().isoformat()}.decision.json"
        )
        try:
            decision = json.loads(decision_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return False
        if not isinstance(decision, dict):
            return False
        decision_id = _text(decision.get("decision_id"))
        expected_idempotency_key = f"preclose-buy-{decision_id}-{intent.code}"
        if (
            _text(decision.get("strategy_id")) != PRECLOSE_STRATEGY_ID
            or _text(decision.get("session_date")) != current.date().isoformat()
            or _text(decision.get("status")).lower() != "ready"
            or not bool(decision.get("orders_allowed"))
            or not decision_id
            or _text(decision.get("runtime_commit")) != self.runtime_commit_hash
            or intent.idempotency_key != expected_idempotency_key
        ):
            return False
        return any(
            isinstance(row, dict)
            and _text(row.get("code")) == intent.code
            and bool(row.get("preclose_selected"))
            and bool(row.get("preclose_setup_eligible"))
            and _text(row.get("preclose_gate_status")).lower() == "selected"
            for row in list(decision.get("candidates") or [])
        )

    @staticmethod
    def _stable_longterm_id(payload: Mapping[str, Any], *, prefix: str) -> str:
        canonical = json.dumps(
            dict(payload),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]
        return f"{prefix}_{digest}"

    def longterm_buy_readiness_matches(
        self, intent: KiwoomRestOrderIntent, *, profile_id: str
    ) -> bool:
        """Read-only plan proof; no reservation, order authority or submission."""
        if (
            not isinstance(intent, KiwoomRestOrderIntent)
            or intent.side != "buy"
            or not _text(profile_id)
        ):
            return False
        try:
            if _normalize_account(intent.account_no) != self.intended_account_no:
                return False
            if not self._longterm_plan_allows_buy(intent):
                return False
            state = json.loads((self.project_root / "cache" / "longterm_engine_state.json").read_text(encoding="utf-8"))
            plan = state.get("last_rebalance_plan") or {}
            planned_profile = plan.get("runtime_parameter_profile") or {}
            return _text(planned_profile.get("profile_id")) == _text(profile_id)
        except (OSError, ValueError, TypeError, AttributeError):
            return False

    def _longterm_plan_allows_buy(
        self, intent: KiwoomRestOrderIntent, account_state: Mapping[str, Any] | None = None,
    ) -> bool:
        if intent.side != "buy" or _normalize_account(intent.account_no) != self.intended_account_no:
            return False
        current = self._general_now()
        if current.tzinfo is None:
            return False
        current = current.astimezone(KST)
        current_minute = current.hour * 60 + current.minute
        if current.weekday() >= 5 or not (9 * 60 + 1 <= current_minute < 9 * 60 + 10):
            return False
        try:
            state = json.loads(
                (self.project_root / "cache" / "longterm_engine_state.json").read_text(
                    encoding="utf-8"
                )
            )
        except (OSError, ValueError, TypeError):
            return False
        if not isinstance(state, dict):
            return False
        if (
            _text(state.get("strategy_scope")).lower() != "longterm"
            or _text(state.get("engine_state")).upper() != "SUBMITTING_REBALANCE"
            or bool(state.get("paper_only"))
            or not bool(state.get("order_enabled"))
            or not bool(state.get("autotrade_eligible"))
            or not bool(state.get("live_trading_approved"))
        ):
            return False
        plan = state.get("last_rebalance_plan")
        if not isinstance(plan, dict):
            return False
        source_session_date = _text(plan.get("source_session_date"))
        try:
            if not source_session_date or date.fromisoformat(source_session_date[:10]) >= current.date():
                return False
            if (date.fromisoformat(source_session_date[:10]).strftime("%Y%m%d") != latest_completed_session_date(current)
                or current.strftime("%Y%m%d") != latest_completed_session_date(current.replace(hour=15, minute=30))):
                return False
        except ValueError:
            return False
        if (
            _text(plan.get("strategy_scope")).lower() != "longterm"
            or _text(plan.get("runtime_commit")) != self.runtime_commit_hash
        ):
            return False
        raw_actions = list(plan.get("actions") or [])
        if plan.get("identity_version") != 4:
            return False
        identity_payload = longterm_plan_identity(plan)
        expected_plan_id = self._stable_longterm_id(identity_payload, prefix="ltp")
        if _text(plan.get("plan_id")) != expected_plan_id:
            return False
        ledger = state.get("action_execution_ledger")
        if not isinstance(ledger, dict):
            return False
        for raw_action in raw_actions:
            if not isinstance(raw_action, dict):
                continue
            action = dict(raw_action)
            from domains.longterm.entry_risk_policy import ENTRY_RISK_POLICY
            if (plan.get("entry_risk_policy_version") != ENTRY_RISK_POLICY
                    or (action.get("runup_guard") or {}).get("buy_allowed") is not True
                    or (plan.get("rebalance_due") is False and action.get("waitlist_released") is not True)):
                continue
            action_id = _text(action.get("action_id"))
            expected_action_id = self._stable_longterm_id(
                {
                    "plan_id": expected_plan_id,
                    "action": action.get("action"),
                    "code": action.get("code"),
                    "qty": action.get("qty"),
                },
                prefix="lta",
            )
            if _text(action.get("action")).upper() == "HOLD":
                recovered_id = self._stable_longterm_id(
                    {"plan_id": expected_plan_id, "action": "BUY",
                     "code": action.get("code"), "deferred_allocation_recovery": True},
                    prefix="lta",
                )
                if intent.idempotency_key != recovered_id:
                    continue
                recovered_qty = self._deferred_longterm_buy_qty(
                    plan, action, ledger.get(recovered_id), expected_action_id, current, account_state
                )
                if recovered_qty <= 0:
                    continue
                action.update(action="BUY", qty=recovered_qty, action_id=recovered_id)
                action_id = expected_action_id = recovered_id
            reference_price = float(action.get("reference_price") or 0.0)
            ledger_row = ledger.get(action_id)
            planned_qty = int(action.get("qty") or 0)
            submitted_qty = int(intent.qty)
            ledger_qty = (
                int(ledger_row.get("qty") or 0)
                if isinstance(ledger_row, dict)
                else 0
            )
            exact_or_budget_capped_qty = submitted_qty == planned_qty or (
                0 < submitted_qty < planned_qty
                and isinstance(ledger_row, dict)
                and (ledger_row.get("daily_buy_budget_capped") is True
                     or ledger_row.get("holding_quantity_capped") is True)
                and int(ledger_row.get("planned_qty") or 0) == planned_qty
            )
            if (
                _text(action.get("action")).upper() == "BUY"
                and _text(action.get("strategy_scope")).lower() == "longterm"
                and _text(action.get("plan_id")) == expected_plan_id
                and _text(action.get("source_session_date")) == source_session_date
                and action_id == expected_action_id
                and intent.idempotency_key == action_id
                and _text(action.get("code")) == intent.code
                and exact_or_budget_capped_qty
                and reference_price > 0.0
                and 0 < int(intent.price) <= round(reference_price * 1.03)
                and isinstance(ledger_row, dict)
                and _text(ledger_row.get("status")).upper() == "SUBMITTING"
                and _text(ledger_row.get("code")) == intent.code
                and _text(ledger_row.get("action")).upper() == "BUY"
                and ledger_qty == submitted_qty
                and ledger_row.get("plan_entry_evidence_id") == raw_action.get("entry_evidence_id")
                and ledger_row.get("entry_evidence_id") == (intent.entry_context or {}).get("entry_evidence_id")
            ):
                return True
        return False

    def _deferred_longterm_buy_qty(
        self, plan: Mapping[str, Any], action: Mapping[str, Any],
        ledger_row: Any, source_action_id: str, current: datetime,
        account_state: Mapping[str, Any] | None,
    ) -> int:
        """Bind a canonical next-session sizing proof to the unchanged close plan."""
        from domains.longterm.state_cycle_domain import trade_decision_allows_new_buy

        if (plan.get("identity_version") != 4
            or (plan.get("rebalance_due") is False and action.get("waitlist_released") is not True)
            or int(action.get("qty") or 0) != 0
            or _text(action.get("action_id")) != source_action_id
            or not trade_decision_allows_new_buy(action.get("trade_decision"))
            or _text(action.get("portfolio_score_action")).lower() not in {"", "add"}
            or not isinstance(plan.get("allocation_profile"), dict)
            or (plan["allocation_profile"].get("orders_ready") is not False and action.get("waitlist_released") is not True)
            or not isinstance(ledger_row, dict)):
            return 0
        proof = ledger_row.get("deferred_allocation_proof")
        if not isinstance(proof, dict):
            return 0
        try:
            runtime = json.loads((self.project_root / "cache/autotrade_state.json").read_text(encoding="utf-8"))
            sealed = json.loads((self.project_root / "cache/active_trading_parameter_profile.json").read_text(encoding="utf-8"))
            policy = runtime.get("premarket_parameter_policy") or {}
            active = policy.get("active_allocation_parameters") or {}
            fingerprint = _text(runtime.get("runtime_parameter_consumer_profile_fingerprint"))
            profile_id = _text((plan.get("runtime_parameter_profile") or {}).get("profile_id"))
            effective_longterm = (policy.get("effective") or {}).get("longterm_profile") or {}
            budget = float(proof.get("budget_krw") or 0)
            equity = float(proof.get("total_equity_krw") or 0)
            exposure = max(0.0, min(1.0, float(active.get("target_exposure_ratio") or 0)))
            share = max(0.0, min(1.0, float(active.get("longterm_share_ratio") or 0)))
            if share <= 0:
                share = 1.0 - max(0.0, min(1.0, float(active.get("shortterm_share_ratio") or 0.35)))
            held = int(proof.get("current_qty", -1))
            weight = float(action.get("target_weight_pct") or 0)
            reference = float(action.get("reference_price") or 0)
            holdings = (account_state.get("holdings") if account_state is not None
                        else self.get_account_holdings(account_no=self.intended_account_no))
            live_held = 0
            for row in holdings or []:
                if _text(row.get("code")) == _text(action.get("code")):
                    if _normalize_account(row.get("account_no")) != self.intended_account_no:
                        return 0
                    live_held += int(row.get("qty") or 0)
            if (proof.get("source_action_id") != source_action_id
                or not profile_id or proof.get("profile_id") != profile_id
                or effective_longterm.get("profile_id") != profile_id
                or ((sealed.get("lanes") or {}).get("longterm") or {}).get("profile_id") != profile_id
                or not proof.get("policy_id") or proof.get("policy_id") != policy.get("policy_id")
                or policy.get("orders_ready") is not True or policy.get("live_applied") is not True
                or active.get("orders_ready") is not True or active.get("display_reference_only") is True
                or runtime.get("premarket_parameter_policy_status") not in {"ready", "fallback_ready"}
                or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)
                or fingerprint != runtime.get("runtime_parameter_profile_fingerprint")
                or fingerprint != sealed.get("profile_fingerprint")
                or sealed.get("session_date") != current.date().isoformat()
                or policy.get("session_date") != current.date().isoformat()
                or not all(math.isfinite(v) for v in (budget, equity, weight, reference))
                or equity <= 0 or not math.isclose(budget, equity * round(exposure * share, 6), rel_tol=1e-9, abs_tol=0.0001)
                or not math.isclose(equity, float(policy.get("account_equity_krw") or 0), rel_tol=1e-9, abs_tol=0.0001)
                or budget <= 0 or not 0 < weight <= 100 or reference <= 0
                or held < 0 or held != proof.get("current_qty") or held != live_held):
                return 0
            recovered_qty = max(0, int((budget * weight / 100.0) // reference) - held)
            return recovered_qty if recovered_qty == int(ledger_row.get("planned_qty") or 0) else 0
        except (OSError, ValueError, TypeError, AttributeError, OverflowError):
            return 0

    def _strategy_identity_allowed(
        self, intent: KiwoomRestOrderIntent, connection: sqlite3.Connection | None = None,
    ) -> bool:
        if self._strategy_registry is not None:
            return True  # Full admission runs atomically in the existing journal.
        if strategy_instance_ledger.strategy_from_key(intent.idempotency_key) != strategy_instance_ledger.LEGACY:
            return False
        owners = (
            strategy_instance_ledger.holding_owners(connection, account=self.intended_account_no)
            if connection is not None else
            self.order_journal.strategy_holding_owners(account=self.intended_account_no, registry=self._strategy_registry)
        )
        return owners.get(intent.code, strategy_instance_ledger.LEGACY) == strategy_instance_ledger.LEGACY

    def _validate_intent_against_state(
        self,
        intent: KiwoomRestOrderIntent,
        state: Mapping[str, Any],
    ) -> bool:
        if _normalize_account(intent.account_no) != self.intended_account_no:
            return False
        if not self._strategy_identity_allowed(intent):
            return False
        side = intent.side.lower()
        if side == "buy":
            if is_autotrade_entry_blocked(intent.code):
                return False
            if intent.idempotency_key.startswith("lta_"):
                if not self._longterm_plan_allows_buy(intent, state):
                    return False
            elif not (
                self._symbol_allowed(intent.code)
                or self._preclose_decision_allows_buy(intent)
                or self._longterm_plan_allows_buy(intent, state)
            ):
                return False
            notional = int(intent.qty) * int(intent.price)
            cash = state["overview"].get("orderable_cash")
            return cash is not None and notional <= float(cash)
        if side == "sell":
            return any(
                _text(row.get("code")) == intent.code
                and int(row.get("sellable_qty") or 0) >= int(intent.qty)
                for row in state["holdings"]
            )
        if side in {"cancel_buy", "cancel_sell"}:
            return any(
                _text(row.get("order_no")) == intent.order_no
                and _text(row.get("code")) == intent.code
                and int(row.get("remaining_qty") or 0) >= int(intent.qty)
                for row in state["open_orders"]
            )
        return False

    def _authorize_order(self, intent: KiwoomRestOrderIntent) -> KiwoomRestAuthorizedOrderIntent | None:
        try:
            if intent.side.lower() == "buy" and _durable_buy_brake_engaged(self.durable_buy_brake_path):
                return None
            state = self._capture_account_state(include_history=True)
            if self._journal_unresolved() or not self._validate_intent_against_state(intent, state):
                return None
            fingerprint = hashlib.sha256(
                json.dumps(
                    {
                        "account_no": intent.account_no,
                        "code": intent.code,
                        "side": intent.side,
                        "qty": intent.qty,
                        "price": intent.price,
                        "hoga": intent.hoga,
                        "order_no": intent.order_no,
                        "idempotency_key": intent.idempotency_key,
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()
            authorization_id = f"general-{fingerprint}"
            pending = _PendingAuthorization(
                authorization_id=authorization_id,
                authority_nonce=self.authority_nonce,
                fingerprint=fingerprint,
                side=intent.side.lower(),
                code=intent.code,
                original_order_no=intent.order_no or intent.idempotency_key,
                observed_at=self._general_now(),
                intent=intent,
            )
            with self._general_lock:
                self._pending_authorizations[authorization_id] = pending
            return KiwoomRestAuthorizedOrderIntent(intent=intent, authorization_id=authorization_id)
        except Exception as exc:
            self._record_read_failure(exc)
            return None

    def _reserve_order(self, key: str, payload: dict[str, Any]) -> bool:
        authorization_id = _text(payload.get("authorization_id"))
        with self._general_lock:
            pending = self._pending_authorizations.get(authorization_id)
        if pending is None:
            return False
        intent = pending.intent
        if intent is None or key != intent.idempotency_key or any(
            payload.get(field) != getattr(intent, field)
            for field in ("account_no", "code", "side", "qty", "price", "idempotency_key")
        ):
            return False
        if intent.side.lower() == "buy":
            from domains.execution.entry_evidence import EntryEvidenceStore, evidence_path
            if (payload.get("entry_context") != intent.entry_context
                    or not EntryEvidenceStore(evidence_path(self.project_root)).verify_intent(
                        intent.entry_context or {}, key, code=intent.code,
                        owner="longterm" if key.startswith("lta_") else strategy_instance_ledger.strategy_from_key(key))):
                raise ValueError("BUY requires matching durable entry evidence before reservation")
        if self._strategy_registry is None:
            def on_reserved(connection):
                if not self._strategy_identity_allowed(intent, connection):
                    raise ValueError("strategy identity requires its admission registry")
        else:
            state = self._capture_account_state(include_history=False)
            orders = self._broker_order_store.list_all()
            def on_reserved(connection):
                strategy_instance_ledger.admit(
                    connection, intent=intent, account=self.intended_account_no,
                    state=state, orders=orders,
                    planning_capital=self._strategy_planning_capital,
                    registry=self._strategy_registry,
                )
        return self.order_journal.reserve(
            key=key,
            payload=payload,
            authorization=pending,
            now=self._general_now(),
            on_reserved=on_reserved,
        )

    def _pre_submit_order(self, authorized: KiwoomRestAuthorizedOrderIntent) -> bool:
        with self._general_lock:
            pending = self._pending_authorizations.get(authorized.authorization_id)
        if pending is None:
            return False
        current = self._general_now()
        observed = pending.observed_at
        if current.tzinfo is None or observed.tzinfo is None:
            return False
        if (current.astimezone(KST) - observed.astimezone(KST)).total_seconds() > max(30.0, float(MAX_STATE_AGE_SECONDS)):
            return False
        try:
            state = self._capture_account_state(include_history=False)
            allowed = self._validate_intent_against_state(authorized.intent, state)
            if allowed and self._strategy_registry is not None:
                connection = self.order_journal._connect()
                try:
                    connection.execute("BEGIN IMMEDIATE")
                    strategy_instance_ledger.admit(
                        connection, intent=authorized.intent, account=self.intended_account_no,
                        state=state, orders=self._broker_order_store.list_all(),
                        planning_capital=self._strategy_planning_capital,
                        registry=self._strategy_registry, existing_reservation=True,
                    )
                    connection.commit()
                except Exception:
                    connection.rollback()
                    raise
                finally:
                    connection.close()
            if authorized.intent.side.lower() == "buy":
                return bool(allowed and not _durable_buy_brake_engaged(self.durable_buy_brake_path))
            return allowed
        except Exception as exc:
            self._record_read_failure(exc)
            return False

    def _record_order_result(
        self,
        authorized: KiwoomRestAuthorizedOrderIntent,
        result: dict[str, Any],
    ) -> None:
        authorization_id = authorized.authorization_id
        with self._general_lock:
            pending = self._pending_authorizations.get(authorization_id)
        if pending is None:
            raise RuntimeError("general REST authorization metadata is unavailable")
        if result.get("status") == "NOT_SENT":
            self.order_journal.mark_not_sent(
                key=authorized.intent.idempotency_key, authorization_id=authorization_id,
                result=result, now=self._general_now(),
            )
            with self._general_lock:
                self._pending_authorizations.pop(authorization_id, None)
            return
        if result.get("status") == "REJECTED":
            self.order_journal.mark_rejected(
                key=authorized.intent.idempotency_key, authorization_id=authorization_id,
                result=result, now=self._general_now(),
            )
            with self._general_lock:
                self._pending_authorizations.pop(authorization_id, None)
            return
        order_no = _text(result.get("ord_no") or result.get("order_no"))
        self.order_journal.mark_submitted(
            key=authorized.intent.idempotency_key,
            authorization_id=authorization_id,
            broker_order_no=order_no,
            now=self._general_now(),
        )
        with self._general_lock:
            self._pending_authorizations.pop(authorization_id, None)


def _load_strategy_composition(project_root: Path, env: Mapping[str, str]) -> tuple[dict[str, Any] | None, float]:
    path = project_root / "config/strategy_instances.json"
    try:
        registry = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, 50_000_000
    if not isinstance(registry, dict) or type(registry.get("enabled")) is not bool:
        raise ValueError("strategy registry requires an explicit boolean enabled flag")
    if not registry["enabled"]:
        return None, 50_000_000
    if (registry.get("account_authority") != "existing_single_trading_api"
        or registry.get("allocation_split") is not None):
        raise ValueError("strategy registry must use the existing shared account without allocation split")
    capital_source = "KIWOM_STRATEGY_PLANNING_CAPITAL_KRW"
    if registry.get("planning_capital_source", capital_source) != capital_source:
        raise ValueError("strategy registry must use the existing planning capital source")
    instances = registry.get("instances")
    if not isinstance(instances, list) or not instances:
        raise ValueError("strategy registry requires instances")
    resolved = resolve_instances(registry)
    if strategy_instance_ledger.LEGACY not in {item.id for item in resolved}:
        raise ValueError("legacy ownership monitor is required")
    capital = strategy_instance_ledger.number(
        env.get(capital_source) or registry.get("planning_capital_default_krw", 50_000_000)
    )
    if capital <= 0:
        raise ValueError("strategy planning capital must be positive")
    return registry, capital


def build_kiwoom_rest_execution_client(
    *,
    environ: Mapping[str, str] | None = None,
    session: Any | None = None,
    market_data_client: Any | None = None,
    root: Path | None = None,
    runtime_commit_hash: str | None = None,
    host_id: str | None = None,
    worktree_clean: bool | None = None,
    now: Callable[[], datetime] | None = None,
) -> KiwoomRestLivePilotClient | KiwoomRestLiveGeneralClient:
    """Build the production REST execution client without making a network call."""

    project_root = Path(root or ROOT).resolve()
    if environ is None:
        execution_env_path = project_root / DEFAULT_EXECUTION_ENV_PATH.name
        allowlist_env_path = project_root / DEFAULT_EXECUTION_ALLOWLIST_ENV_PATH.name
        if execution_env_path.is_file():
            load_key_value_env(execution_env_path, required=True)
        if allowlist_env_path.is_file():
            # The deploy harness atomically replaces this immutable authority
            # file for each commit. It must win over stale process values.
            load_key_value_env(allowlist_env_path, required=True, override=True)
        env: dict[str, str] = dict(os.environ)
    else:
        env = dict(environ)
    if _truthy(env.get("KIWOOM_REST_TRADING_USE_MARKET_DATA_CREDENTIALS")):
        if (not env.get("KIWOOM_REST_APP_KEY") or not env.get("KIWOOM_REST_APP_SECRET")) and DEFAULT_MARKET_ENV_PATH.is_file():
            load_key_value_env(DEFAULT_MARKET_ENV_PATH, required=True, environ=env)
        if not _text(env.get("KIWOOM_REST_TRADING_APP_KEY")):
            env["KIWOOM_REST_TRADING_APP_KEY"] = _text(env.get("KIWOOM_REST_APP_KEY"))
        if not _text(env.get("KIWOOM_REST_TRADING_APP_SECRET")):
            env["KIWOOM_REST_TRADING_APP_SECRET"] = _text(env.get("KIWOOM_REST_APP_SECRET"))

    config = KiwoomRestExecutionConfig.from_env(env)
    execution_mode = config.execution_mode
    strategy_registry, strategy_capital = (
        _load_strategy_composition(project_root, env) if execution_mode == "general"
        else (None, 50_000_000)
    )
    account_no = _normalize_account(env.get("KIWOOM_REST_TRADING_ACCOUNT_NO"))
    configured_host = _text(env.get("KIWOOM_REST_TRADING_HOST_ID"))
    actual_host = _text(host_id or socket.gethostname())
    if config.live_orders_enabled and (not configured_host or configured_host != actual_host):
        raise RuntimeError("configured REST execution host identity does not match this machine")
    if not configured_host:
        configured_host = actual_host

    pilot_symbols = frozenset(
        _normalize_symbol(item)
        for item in _text(env.get("KIWOOM_REST_PILOT_SYMBOL_ALLOWLIST")).split(",")
        if _text(item)
    )
    general_symbol_sequence = tuple(
        _normalize_symbol(item)
        for item in _text(env.get("KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST")).split(",")
        if _text(item)
    )
    if len(general_symbol_sequence) != len(set(general_symbol_sequence)):
        raise RuntimeError("live REST general allowlist contains duplicate symbols")
    general_symbols = frozenset(general_symbol_sequence)
    if _truthy(env.get("KIWOOM_REST_TRADING_USE_COMMON_CORE_ALLOWLIST")):
        raise RuntimeError("public snapshot cannot grant live execution authority")
    allow_all_symbols = _truthy(env.get("KIWOOM_REST_TRADING_ALLOW_ALL_SYMBOLS"))
    allowlist_id = _text(env.get("KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST_ID"))
    allowlist_fingerprint = _text(env.get("KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST_FINGERPRINT")).lower()
    allowlist_source_commit = _text(env.get("KIWOOM_REST_TRADING_ALLOWLIST_SOURCE_COMMIT"))
    allowlist_count_text = _text(env.get("KIWOOM_REST_TRADING_SYMBOL_ALLOWLIST_COUNT"))
    computed_allowlist_fingerprint = _allowlist_fingerprint(general_symbol_sequence)
    durable_buy_brake_path = _resolve_path(
        project_root,
        env.get("KIWOOM_REST_TRADING_BUY_BRAKE_FILE"),
        "tmp/live_new_buys.paused",
    ).resolve()
    expected_commit = _text(
        env.get(
            "KIWOOM_REST_PILOT_COMMIT_HASH"
            if execution_mode == "pilot"
            else "KIWOOM_REST_TRADING_COMMIT_HASH"
        )
    )
    # Production must measure the mounted repository HEAD. The optional value
    # is an explicit verified-runtime injection used by isolated tests/tools;
    # the configured expected commit is never accepted as proof of itself.
    commit = _text(runtime_commit_hash)
    if config.live_orders_enabled and not commit:
        commit = _runtime_commit(project_root)
    elif not commit:
        commit = expected_commit
    if config.live_orders_enabled:
        if not commit:
            commit = _runtime_commit(project_root)
        if execution_mode == "pilot" and len(pilot_symbols) != 1:
            raise RuntimeError("live REST pilot requires exactly one allowlisted symbol")
        if execution_mode == "general":
            if allow_all_symbols:
                raise RuntimeError("live REST general mode forbids allow-all symbol authority")
            if not general_symbols:
                raise RuntimeError("live REST general mode requires an explicit immutable symbol allowlist")
            if not allowlist_id:
                raise RuntimeError("live REST general allowlist id is required")
            try:
                allowlist_count = int(allowlist_count_text)
            except (TypeError, ValueError) as exc:
                raise RuntimeError("live REST general allowlist count is invalid") from exc
            if allowlist_count != len(general_symbol_sequence):
                raise RuntimeError("live REST general allowlist count does not match its exact codes")
            if len(allowlist_fingerprint) != 64 or any(char not in "0123456789abcdef" for char in allowlist_fingerprint):
                raise RuntimeError("live REST general allowlist fingerprint is invalid")
            if allowlist_fingerprint != computed_allowlist_fingerprint:
                raise RuntimeError("live REST general allowlist fingerprint does not match its exact codes")
            if not allowlist_source_commit or allowlist_source_commit != expected_commit:
                raise RuntimeError("live REST general allowlist source commit does not match execution commit")
        if not expected_commit or expected_commit != commit:
            raise RuntimeError(f"live REST {execution_mode} commit does not match the runtime commit")
        clean = _worktree_is_clean(project_root) if worktree_clean is None else bool(worktree_clean)
        if not clean:
            raise RuntimeError(f"live REST {execution_mode} requires a clean worktree")

    symbols = pilot_symbols
    policy = RestLivePilotPolicy(
        account_allowlist=frozenset({account_no}),
        host_allowlist=frozenset({actual_host}),
        symbol_allowlist=symbols,
        expected_commit_hash=expected_commit,
    )
    arm_store_path = _resolve_path(
        project_root,
        env.get("KIWOOM_REST_PILOT_ARM_STORE_PATH"),
        "cache/rest_live_pilot_arm.sqlite3",
    ).resolve()
    order_journal_path = _resolve_path(
        project_root,
        env.get(
            "KIWOOM_REST_PILOT_ORDER_JOURNAL_PATH"
            if execution_mode == "pilot"
            else "KIWOOM_REST_TRADING_ORDER_JOURNAL_PATH"
        ),
        "cache/rest_live_pilot_orders.sqlite3"
        if execution_mode == "pilot"
        else "cache/rest_live_orders.sqlite3",
    ).resolve()
    runtime_lock: _ProcessFileLock | None = None
    if config.live_orders_enabled:
        if execution_mode == "pilot":
            canonical_arm = (project_root / "cache/rest_live_pilot_arm.sqlite3").resolve()
            canonical_journal = (project_root / "cache/rest_live_pilot_orders.sqlite3").resolve()
            if arm_store_path != canonical_arm or order_journal_path != canonical_journal:
                raise RuntimeError("live REST pilot requires canonical host-local SQLite paths")
            runtime_lock = _ProcessFileLock(project_root / "cache/rest_live_pilot_runtime.lock")
        else:
            canonical_journal = (project_root / "cache/rest_live_orders.sqlite3").resolve()
            if order_journal_path != canonical_journal:
                raise RuntimeError("live REST general mode requires the canonical host-local SQLite path")
            runtime_lock = _ProcessFileLock(project_root / "cache/rest_live_runtime.lock")
    try:
        order_journal = RestLivePilotOrderJournal(order_journal_path)
        order_journal.initialize()
        http_session = session or _NoRetryRateLimitedSession()
        if execution_mode == "pilot":
            arm_store = RestLivePilotArmStore(arm_store_path)
            arm_store.initialize()
            return KiwoomRestLivePilotClient(
                config,
                session=http_session,
                account_no=account_no,
                host_id=actual_host,
                policy=policy,
                runtime_commit_hash=commit,
                arm_store=arm_store,
                order_journal=order_journal,
                durable_buy_brake_path=durable_buy_brake_path,
                market_data_client=market_data_client,
                now=now,
                runtime_lock=runtime_lock,
            )
        return KiwoomRestLiveGeneralClient(
            config,
            session=http_session,
            account_no=account_no,
            host_id=actual_host,
            symbol_allowlist=general_symbols,
            allow_all_symbols=allow_all_symbols,
            runtime_commit_hash=commit,
            order_journal=order_journal,
            authority_nonce=f"general:{actual_host}:{account_no}",
            symbol_allowlist_id=allowlist_id,
            symbol_allowlist_fingerprint=allowlist_fingerprint,
            symbol_allowlist_source_commit=allowlist_source_commit,
            durable_buy_brake_path=durable_buy_brake_path,
            project_root=project_root,
            strategy_registry=strategy_registry,
            strategy_planning_capital=strategy_capital,
            market_data_client=market_data_client,
            now=now,
            runtime_lock=runtime_lock,
        )
    except Exception:
        if runtime_lock is not None:
            runtime_lock.release()
        raise


__all__ = [
    "KiwoomRestLivePilotClient",
    "KiwoomRestLiveGeneralClient",
    "RestLivePilotOrderJournal",
    "build_kiwoom_rest_execution_client",
]
