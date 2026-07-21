from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from domains.execution.rest_live_pilot_policy import (
    KST,
    RestLivePilotArm,
    RestLivePilotDecision,
    RestLivePilotPolicy,
    RestLivePilotRequest,
    RestLivePilotState,
    evaluate_rest_live_pilot,
)


SCHEMA_VERSION = 1
MAX_ARM_LIFETIME = timedelta(minutes=15)
_TABLES = frozenset({"pilot_arms", "pilot_reservations", "pilot_authorities"})
_INDEXES = frozenset(
    {
        "idx_pilot_reservations_fingerprint",
        "idx_pilot_authorities_single_active",
        "idx_pilot_authorities_buy_order_no",
    }
)


class RestLivePilotArmStoreError(RuntimeError):
    """The durable pilot authority store cannot be trusted or read."""


class RestLivePilotArmConflict(RestLivePilotArmStoreError):
    """An arm nonce already exists and cannot be overwritten."""


class RestLivePilotAuthorityConflict(RestLivePilotArmStoreError):
    """Pilot authority metadata does not match the requested binding."""


class _SchemaError(RestLivePilotArmStoreError):
    pass


@dataclass(frozen=True, slots=True)
class RestLivePilotReservation:
    reservation_id: str
    nonce: str
    fingerprint: str
    action: str
    account_no: str
    host_id: str
    symbol: str
    qty: int
    order_type: str
    limit_price: Decimal
    venue: str
    product_type: str
    status: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class RestLivePilotAuthority:
    nonce: str
    reservation_id: str
    fingerprint: str
    account_no: str
    host_id: str
    symbol: str
    max_exit_qty: int
    buy_order_no: str
    active: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class RestLivePilotAuthorization:
    decision: RestLivePilotDecision
    reservation: RestLivePilotReservation | None

    @property
    def network_permitted(self) -> bool:
        """True only for the transaction that created the reservation."""

        return self.decision.accepted is True and self.reservation is not None


def _text(value: Any) -> str:
    return str(value or "").strip()


def _symbol(value: Any) -> str:
    normalized = _text(value).upper()
    if normalized.startswith("A") and len(normalized) == 7:
        return normalized[1:]
    return normalized


def _aware_kst(value: Any) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise RestLivePilotArmStoreError("timezone-aware datetime required")
    return value.astimezone(KST)


def _parse_datetime(value: Any) -> datetime:
    try:
        parsed = datetime.fromisoformat(_text(value))
    except (TypeError, ValueError) as exc:
        raise RestLivePilotArmStoreError("invalid persisted datetime") from exc
    return _aware_kst(parsed)


def _parse_date(value: Any) -> date:
    try:
        parsed = date.fromisoformat(_text(value))
    except (TypeError, ValueError) as exc:
        raise RestLivePilotArmStoreError("invalid persisted date") from exc
    return parsed


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _request_fingerprint(request: RestLivePilotRequest) -> str:
    limit_price = _decimal(request.limit_price)
    normalized_payload = {
        "account_no": _text(request.account_no),
        "action": _text(request.action).upper(),
        "authority_nonce": _text(request.arm_nonce),
        "cancel_side": _text(request.cancel_side).upper(),
        "host_id": _text(request.host_id),
        "limit_price": None if limit_price is None else str(limit_price),
        "order_no": _text(request.order_no),
        "order_type": _text(request.order_type).upper(),
        "product_type": _text(request.product_type).upper(),
        "qty": request.qty,
        "symbol": _symbol(request.symbol),
        "venue": _text(request.venue).upper(),
    }
    return hashlib.sha256(
        json.dumps(
            normalized_payload,
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()


def _with_blocker(
    decision: RestLivePilotDecision,
    blocker: str,
    *,
    current_arm: RestLivePilotArm | None,
) -> RestLivePilotDecision:
    blockers = list(decision.blockers)
    if blocker not in blockers:
        blockers.append(blocker)
    return replace(
        decision,
        accepted=False,
        status="BLOCKED",
        blockers=tuple(blockers),
        arm_consumed=False,
        next_arm=current_arm,
        sealed_intent=None,
    )


class RestLivePilotArmStore:
    """SQLite authority ledger for one atomic, single-use live BUY pilot.

    Each operation opens its own SQLite connection. ``BEGIN IMMEDIATE`` makes
    arm consumption and reservation creation one transaction across threads
    and processes. A reservation is returned only to the transaction that
    created it; replays never receive network authority.
    """

    def __init__(self, path: str | Path, *, timeout_seconds: float = 10.0) -> None:
        self.path = Path(path)
        self.timeout_seconds = max(float(timeout_seconds), 0.1)

    def _uri(self, mode: str) -> str:
        return f"{self.path.resolve().as_uri()}?mode={mode}"

    def _connect(self, *, mode: str) -> sqlite3.Connection:
        connection: sqlite3.Connection | None = None
        try:
            connection = sqlite3.connect(
                self._uri(mode),
                uri=True,
                timeout=self.timeout_seconds,
                isolation_level=None,
            )
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute(f"PRAGMA busy_timeout = {int(self.timeout_seconds * 1000)}")
            if mode == "ro":
                connection.execute("PRAGMA query_only = ON")
            else:
                connection.execute("PRAGMA synchronous = FULL")
            return connection
        except Exception:
            if connection is not None:
                connection.close()
            raise

    def initialize(self) -> None:
        """Explicitly create a new schema or verify an existing version."""

        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = self._connect(mode="rwc")
            try:
                connection.execute("PRAGMA journal_mode = WAL")
                connection.execute("BEGIN IMMEDIATE")
                version = int(connection.execute("PRAGMA user_version").fetchone()[0])
                existing_tables = self._object_names(connection, object_type="table")
                user_tables = {name for name in existing_tables if not name.startswith("sqlite_")}
                if version == 0 and not user_tables:
                    self._create_schema(connection)
                elif version == SCHEMA_VERSION:
                    self._validate_schema(connection)
                else:
                    raise _SchemaError(f"unsupported schema version: {version}")
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()
        except RestLivePilotArmStoreError:
            raise
        except (OSError, sqlite3.Error, ValueError) as exc:
            raise RestLivePilotArmStoreError("unable to initialize pilot arm store") from exc

    def _create_schema(self, connection: sqlite3.Connection) -> None:
        statements = (
            """
            CREATE TABLE pilot_arms (
                nonce TEXT PRIMARY KEY NOT NULL,
                armed INTEGER NOT NULL CHECK (armed IN (0, 1)),
                consumed INTEGER NOT NULL CHECK (consumed IN (0, 1)),
                arm_date TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                account_no TEXT NOT NULL,
                host_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                commit_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                consumed_at TEXT,
                consumed_fingerprint TEXT,
                CHECK (length(nonce) > 0)
            )
            """,
            """
            CREATE TABLE pilot_reservations (
                reservation_id TEXT PRIMARY KEY NOT NULL,
                nonce TEXT NOT NULL UNIQUE,
                fingerprint TEXT NOT NULL UNIQUE,
                action TEXT NOT NULL CHECK (action = 'BUY'),
                account_no TEXT NOT NULL,
                host_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                qty INTEGER NOT NULL CHECK (qty = 1),
                order_type TEXT NOT NULL CHECK (order_type = 'LIMIT'),
                limit_price TEXT NOT NULL,
                venue TEXT NOT NULL CHECK (venue = 'KRX'),
                product_type TEXT NOT NULL CHECK (product_type = 'CASH'),
                status TEXT NOT NULL CHECK (status = 'RESERVED'),
                created_at TEXT NOT NULL,
                FOREIGN KEY (nonce) REFERENCES pilot_arms(nonce) ON DELETE RESTRICT
            )
            """,
            """
            CREATE TABLE pilot_authorities (
                authority_nonce TEXT PRIMARY KEY NOT NULL,
                reservation_id TEXT NOT NULL UNIQUE,
                fingerprint TEXT NOT NULL UNIQUE,
                account_no TEXT NOT NULL,
                host_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                max_exit_qty INTEGER NOT NULL CHECK (max_exit_qty = 1),
                buy_order_no TEXT UNIQUE,
                active INTEGER NOT NULL CHECK (active IN (0, 1)),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (authority_nonce) REFERENCES pilot_arms(nonce) ON DELETE RESTRICT,
                FOREIGN KEY (reservation_id) REFERENCES pilot_reservations(reservation_id) ON DELETE RESTRICT
            )
            """,
            "CREATE UNIQUE INDEX idx_pilot_reservations_fingerprint ON pilot_reservations(fingerprint)",
            "CREATE UNIQUE INDEX idx_pilot_authorities_single_active ON pilot_authorities(active) WHERE active = 1",
            "CREATE UNIQUE INDEX idx_pilot_authorities_buy_order_no ON pilot_authorities(buy_order_no) WHERE buy_order_no IS NOT NULL",
            f"PRAGMA user_version = {SCHEMA_VERSION}",
        )
        for statement in statements:
            connection.execute(statement)
        self._validate_schema(connection)

    @staticmethod
    def _object_names(connection: sqlite3.Connection, *, object_type: str) -> set[str]:
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = ?",
            (object_type,),
        ).fetchall()
        return {_text(row[0]) for row in rows}

    def _validate_schema(self, connection: sqlite3.Connection) -> None:
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if version != SCHEMA_VERSION:
            raise _SchemaError(f"schema version mismatch: {version}")
        tables = self._object_names(connection, object_type="table")
        indexes = self._object_names(connection, object_type="index")
        if not _TABLES.issubset(tables) or not _INDEXES.issubset(indexes):
            raise _SchemaError("required pilot arm schema objects are missing")
        required_columns = {
            "pilot_arms": {
                "nonce",
                "armed",
                "consumed",
                "arm_date",
                "expires_at",
                "account_no",
                "host_id",
                "symbol",
                "commit_hash",
                "created_at",
                "updated_at",
                "consumed_at",
                "consumed_fingerprint",
            },
            "pilot_reservations": {
                "reservation_id",
                "nonce",
                "fingerprint",
                "action",
                "account_no",
                "host_id",
                "symbol",
                "qty",
                "order_type",
                "limit_price",
                "venue",
                "product_type",
                "status",
                "created_at",
            },
            "pilot_authorities": {
                "authority_nonce",
                "reservation_id",
                "fingerprint",
                "account_no",
                "host_id",
                "symbol",
                "max_exit_qty",
                "buy_order_no",
                "active",
                "created_at",
                "updated_at",
            },
        }
        for table, expected in required_columns.items():
            rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
            actual = {_text(row[1]) for row in rows}
            if not expected.issubset(actual):
                raise _SchemaError(f"required columns missing from {table}")

    def save_arm(
        self,
        arm: RestLivePilotArm,
        *,
        created_at: datetime | None = None,
    ) -> RestLivePilotArm:
        created = _aware_kst(created_at or datetime.now(KST))
        normalized = self._normalize_new_arm(arm)
        if normalized.arm_date != created.date():
            raise RestLivePilotArmStoreError("arm date must match its creation date")
        if normalized.expires_at <= created or normalized.expires_at - created > MAX_ARM_LIFETIME:
            raise RestLivePilotArmStoreError("arm lifetime must be positive and no longer than 15 minutes")
        timestamp = created.isoformat(timespec="microseconds")
        try:
            connection = self._connect(mode="rw")
            try:
                connection.execute("BEGIN IMMEDIATE")
                self._validate_schema(connection)
                connection.execute(
                    """
                    INSERT INTO pilot_arms (
                        nonce, armed, consumed, arm_date, expires_at,
                        account_no, host_id, symbol, commit_hash,
                        created_at, updated_at, consumed_at, consumed_fingerprint
                    ) VALUES (?, 1, 0, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL)
                    """,
                    (
                        normalized.nonce,
                        normalized.arm_date.isoformat(),
                        normalized.expires_at.isoformat(timespec="microseconds"),
                        normalized.account_no,
                        normalized.host_id,
                        normalized.symbol,
                        normalized.commit_hash,
                        timestamp,
                        timestamp,
                    ),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()
        except sqlite3.IntegrityError as exc:
            raise RestLivePilotArmConflict(f"arm nonce already exists: {normalized.nonce}") from exc
        except RestLivePilotArmStoreError:
            raise
        except (OSError, sqlite3.Error, ValueError) as exc:
            raise RestLivePilotArmStoreError("unable to save pilot arm") from exc
        return normalized

    @staticmethod
    def _normalize_new_arm(arm: RestLivePilotArm) -> RestLivePilotArm:
        if not isinstance(arm, RestLivePilotArm):
            raise RestLivePilotArmStoreError("RestLivePilotArm required")
        if arm.armed is not True or arm.consumed is not False:
            raise RestLivePilotArmStoreError("a new arm must be armed and unconsumed")
        if not isinstance(arm.arm_date, date) or isinstance(arm.arm_date, datetime):
            raise RestLivePilotArmStoreError("valid arm date required")
        expiry = _aware_kst(arm.expires_at)
        account_no = _text(arm.account_no)
        host_id = _text(arm.host_id)
        symbol = _symbol(arm.symbol)
        commit_hash = _text(arm.commit_hash)
        nonce = _text(arm.nonce)
        if not all((account_no, host_id, symbol, commit_hash, nonce)):
            raise RestLivePilotArmStoreError("arm identity fields cannot be empty")
        if len(symbol) != 6 or not symbol.isascii() or not symbol.isdigit():
            raise RestLivePilotArmStoreError("arm symbol must be a six-digit KRX code")
        if expiry.date() != arm.arm_date:
            raise RestLivePilotArmStoreError("arm expiry must be on the arm date")
        return RestLivePilotArm(
            armed=True,
            consumed=False,
            arm_date=arm.arm_date,
            expires_at=expiry,
            account_no=account_no,
            host_id=host_id,
            symbol=symbol,
            commit_hash=commit_hash,
            nonce=nonce,
        )

    def load_arm(self, nonce: str) -> RestLivePilotArm | None:
        row = self._read_one(
            "SELECT * FROM pilot_arms WHERE nonce = ?",
            (_text(nonce),),
        )
        return self._arm_from_row(row) if row is not None else None

    def load_reservation_by_nonce(self, nonce: str) -> RestLivePilotReservation | None:
        row = self._read_one(
            "SELECT * FROM pilot_reservations WHERE nonce = ?",
            (_text(nonce),),
        )
        return self._reservation_from_row(row) if row is not None else None

    def load_authority(self, nonce: str) -> RestLivePilotAuthority | None:
        row = self._read_one(
            "SELECT * FROM pilot_authorities WHERE authority_nonce = ?",
            (_text(nonce),),
        )
        return self._authority_from_row(row) if row is not None else None

    def load_authority_by_order(self, order_no: str) -> RestLivePilotAuthority | None:
        normalized_order_no = _text(order_no)
        if not normalized_order_no:
            return None
        row = self._read_one(
            "SELECT * FROM pilot_authorities WHERE buy_order_no = ?",
            (normalized_order_no,),
        )
        return self._authority_from_row(row) if row is not None else None

    def current_authority(
        self,
        *,
        account_no: str,
        host_id: str,
        symbol: str = "",
    ) -> RestLivePilotAuthority | None:
        query = (
            "SELECT * FROM pilot_authorities "
            "WHERE active = 1 AND account_no = ? AND host_id = ?"
        )
        parameters: list[str] = [_text(account_no), _text(host_id)]
        normalized_symbol = _symbol(symbol)
        if normalized_symbol:
            query += " AND symbol = ?"
            parameters.append(normalized_symbol)
        rows = self._read_all(query, tuple(parameters))
        if len(rows) > 1:
            raise RestLivePilotArmStoreError("multiple active pilot authorities found")
        return self._authority_from_row(rows[0]) if rows else None

    def _read_one(self, query: str, parameters: tuple[Any, ...]) -> sqlite3.Row | None:
        rows = self._read_all(query, parameters)
        if len(rows) > 1:
            raise RestLivePilotArmStoreError("pilot store uniqueness invariant violated")
        return rows[0] if rows else None

    def _read_all(self, query: str, parameters: tuple[Any, ...]) -> list[sqlite3.Row]:
        if not self.path.exists():
            raise RestLivePilotArmStoreError("pilot arm store does not exist")
        try:
            connection = self._connect(mode="ro")
            try:
                self._validate_schema(connection)
                return list(connection.execute(query, parameters).fetchall())
            finally:
                connection.close()
        except RestLivePilotArmStoreError:
            raise
        except (OSError, sqlite3.Error, ValueError) as exc:
            raise RestLivePilotArmStoreError("unable to read pilot arm store") from exc

    def authorize_and_reserve(
        self,
        *,
        policy: RestLivePilotPolicy,
        request: RestLivePilotRequest,
        state: RestLivePilotState,
        runtime_commit_hash: str,
        now: datetime,
    ) -> RestLivePilotAuthorization:
        """Atomically consume one BUY arm and reserve its sealed intent."""

        stored_arm: RestLivePilotArm | None = None
        connection: sqlite3.Connection | None = None
        if _text(request.action).upper() != "BUY":
            decision = evaluate_rest_live_pilot(
                policy=policy,
                request=request,
                state=state,
                arm=None,
                runtime_commit_hash=runtime_commit_hash,
                now=now,
            )
            return RestLivePilotAuthorization(
                decision=_with_blocker(decision, "arm_store_buy_only", current_arm=None),
                reservation=None,
            )
        try:
            if not self.path.exists():
                raise RestLivePilotArmStoreError("pilot arm store does not exist")
            connection = self._connect(mode="rw")
            connection.execute("BEGIN IMMEDIATE")
            self._validate_schema(connection)
            arm_row = connection.execute(
                "SELECT * FROM pilot_arms WHERE nonce = ?",
                (_text(request.arm_nonce),),
            ).fetchone()
            stored_arm = self._arm_from_row(arm_row) if arm_row is not None else None
            if stored_arm is None:
                decision = evaluate_rest_live_pilot(
                    policy=policy,
                    request=request,
                    state=state,
                    arm=None,
                    runtime_commit_hash=runtime_commit_hash,
                    now=now,
                )
                connection.commit()
                return RestLivePilotAuthorization(
                    decision=_with_blocker(decision, "arm_not_found", current_arm=None),
                    reservation=None,
                )

            created_at = _parse_datetime(arm_row["created_at"])
            if (
                stored_arm.arm_date != created_at.date()
                or stored_arm.expires_at <= created_at
                or stored_arm.expires_at - created_at > MAX_ARM_LIFETIME
            ):
                decision = evaluate_rest_live_pilot(
                    policy=policy,
                    request=request,
                    state=state,
                    arm=stored_arm,
                    runtime_commit_hash=runtime_commit_hash,
                    now=now,
                )
                connection.commit()
                return RestLivePilotAuthorization(
                    decision=_with_blocker(decision, "arm_lifetime_invalid", current_arm=stored_arm),
                    reservation=None,
                )

            existing_row = connection.execute(
                "SELECT * FROM pilot_reservations WHERE nonce = ?",
                (stored_arm.nonce,),
            ).fetchone()
            if existing_row is not None:
                existing = self._reservation_from_row(existing_row)
                decision = evaluate_rest_live_pilot(
                    policy=policy,
                    request=request,
                    state=state,
                    arm=stored_arm,
                    runtime_commit_hash=runtime_commit_hash,
                    now=now,
                )
                blocker = (
                    "nonce_already_reserved"
                    if existing.fingerprint == _request_fingerprint(request)
                    else "nonce_fingerprint_conflict"
                )
                connection.commit()
                return RestLivePilotAuthorization(
                    decision=_with_blocker(decision, blocker, current_arm=stored_arm),
                    reservation=None,
                )

            active_authority = connection.execute(
                "SELECT authority_nonce FROM pilot_authorities WHERE active = 1 LIMIT 1"
            ).fetchone()
            if active_authority is not None:
                decision = evaluate_rest_live_pilot(
                    policy=policy,
                    request=request,
                    state=state,
                    arm=stored_arm,
                    runtime_commit_hash=runtime_commit_hash,
                    now=now,
                )
                connection.commit()
                return RestLivePilotAuthorization(
                    decision=_with_blocker(
                        decision,
                        "pilot_authority_already_active",
                        current_arm=stored_arm,
                    ),
                    reservation=None,
                )

            decision = evaluate_rest_live_pilot(
                policy=policy,
                request=request,
                state=state,
                arm=stored_arm,
                runtime_commit_hash=runtime_commit_hash,
                now=now,
            )
            if not decision.accepted:
                connection.commit()
                return RestLivePilotAuthorization(decision=decision, reservation=None)
            sealed = decision.sealed_intent
            if sealed is None or decision.next_arm is None or decision.next_arm.consumed is not True:
                raise RestLivePilotArmStoreError("accepted policy decision was not sealed")

            timestamp = _aware_kst(now).isoformat(timespec="microseconds")
            reservation_id = uuid.uuid4().hex
            updated = connection.execute(
                """
                UPDATE pilot_arms
                SET consumed = 1,
                    updated_at = ?,
                    consumed_at = ?,
                    consumed_fingerprint = ?
                WHERE nonce = ? AND armed = 1 AND consumed = 0
                """,
                (timestamp, timestamp, sealed.fingerprint, stored_arm.nonce),
            )
            if updated.rowcount != 1:
                raise RestLivePilotArmStoreError("arm consumption compare-and-set failed")
            connection.execute(
                """
                INSERT INTO pilot_reservations (
                    reservation_id, nonce, fingerprint, action,
                    account_no, host_id, symbol, qty, order_type,
                    limit_price, venue, product_type, status, created_at
                ) VALUES (?, ?, ?, 'BUY', ?, ?, ?, ?, ?, ?, ?, ?, 'RESERVED', ?)
                """,
                (
                    reservation_id,
                    stored_arm.nonce,
                    sealed.fingerprint,
                    sealed.account_no,
                    sealed.host_id,
                    sealed.symbol,
                    sealed.qty,
                    sealed.order_type,
                    str(sealed.limit_price),
                    sealed.venue,
                    sealed.product_type,
                    timestamp,
                ),
            )
            connection.execute(
                """
                INSERT INTO pilot_authorities (
                    authority_nonce, reservation_id, fingerprint,
                    account_no, host_id, symbol, max_exit_qty,
                    buy_order_no, active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, NULL, 1, ?, ?)
                """,
                (
                    stored_arm.nonce,
                    reservation_id,
                    sealed.fingerprint,
                    sealed.account_no,
                    sealed.host_id,
                    sealed.symbol,
                    timestamp,
                    timestamp,
                ),
            )
            reservation_row = connection.execute(
                "SELECT * FROM pilot_reservations WHERE reservation_id = ?",
                (reservation_id,),
            ).fetchone()
            if reservation_row is None:
                raise RestLivePilotArmStoreError("reservation insert was not readable")
            reservation = self._reservation_from_row(reservation_row)
            connection.commit()
            return RestLivePilotAuthorization(decision=decision, reservation=reservation)
        except _SchemaError:
            if connection is not None:
                connection.rollback()
            decision = self._safe_policy_decision(
                policy=policy,
                request=request,
                state=state,
                arm=stored_arm,
                runtime_commit_hash=runtime_commit_hash,
                now=now,
            )
            return RestLivePilotAuthorization(
                decision=_with_blocker(
                    decision,
                    "arm_store_schema_invalid",
                    current_arm=stored_arm,
                ),
                reservation=None,
            )
        except (OSError, sqlite3.Error, RestLivePilotArmStoreError, ValueError):
            if connection is not None:
                connection.rollback()
            decision = self._safe_policy_decision(
                policy=policy,
                request=request,
                state=state,
                arm=stored_arm,
                runtime_commit_hash=runtime_commit_hash,
                now=now,
            )
            return RestLivePilotAuthorization(
                decision=_with_blocker(
                    decision,
                    "arm_store_unavailable",
                    current_arm=stored_arm,
                ),
                reservation=None,
            )
        finally:
            if connection is not None:
                connection.close()

    @staticmethod
    def _safe_policy_decision(
        *,
        policy: RestLivePilotPolicy,
        request: RestLivePilotRequest,
        state: RestLivePilotState,
        arm: RestLivePilotArm | None,
        runtime_commit_hash: str,
        now: datetime,
    ) -> RestLivePilotDecision:
        return evaluate_rest_live_pilot(
            policy=policy,
            request=request,
            state=state,
            arm=arm,
            runtime_commit_hash=runtime_commit_hash,
            now=now,
        )

    def bind_broker_order(
        self,
        *,
        nonce: str,
        fingerprint: str,
        order_no: str,
        now: datetime | None = None,
    ) -> RestLivePilotAuthority:
        """Bind the accepted broker order number once for CANCEL authority."""

        normalized_nonce = _text(nonce)
        normalized_fingerprint = _text(fingerprint)
        normalized_order_no = _text(order_no)
        if not all((normalized_nonce, normalized_fingerprint, normalized_order_no)):
            raise RestLivePilotAuthorityConflict("nonce, fingerprint, and order number are required")
        timestamp = _aware_kst(now or datetime.now(KST)).isoformat(timespec="microseconds")
        connection: sqlite3.Connection | None = None
        try:
            connection = self._connect(mode="rw")
            connection.execute("BEGIN IMMEDIATE")
            self._validate_schema(connection)
            row = connection.execute(
                "SELECT * FROM pilot_authorities WHERE authority_nonce = ?",
                (normalized_nonce,),
            ).fetchone()
            if row is None:
                raise RestLivePilotAuthorityConflict("pilot authority not found")
            authority = self._authority_from_row(row)
            if authority.fingerprint != normalized_fingerprint:
                raise RestLivePilotAuthorityConflict("pilot fingerprint mismatch")
            if authority.buy_order_no:
                if authority.buy_order_no != normalized_order_no:
                    raise RestLivePilotAuthorityConflict("pilot authority is already bound to another order")
                connection.commit()
                return authority
            connection.execute(
                """
                UPDATE pilot_authorities
                SET buy_order_no = ?, updated_at = ?
                WHERE authority_nonce = ? AND buy_order_no IS NULL
                """,
                (normalized_order_no, timestamp, normalized_nonce),
            )
            updated = connection.execute(
                "SELECT * FROM pilot_authorities WHERE authority_nonce = ?",
                (normalized_nonce,),
            ).fetchone()
            if updated is None:
                raise RestLivePilotAuthorityConflict("pilot authority disappeared during binding")
            result = self._authority_from_row(updated)
            connection.commit()
            return result
        except RestLivePilotAuthorityConflict:
            if connection is not None:
                connection.rollback()
            raise
        except RestLivePilotArmStoreError:
            if connection is not None:
                connection.rollback()
            raise
        except (OSError, sqlite3.Error, ValueError) as exc:
            if connection is not None:
                connection.rollback()
            raise RestLivePilotArmStoreError("unable to bind pilot broker order") from exc
        finally:
            if connection is not None:
                connection.close()

    @staticmethod
    def _arm_from_row(row: sqlite3.Row) -> RestLivePilotArm:
        return RestLivePilotArm(
            armed=bool(row["armed"]),
            consumed=bool(row["consumed"]),
            arm_date=_parse_date(row["arm_date"]),
            expires_at=_parse_datetime(row["expires_at"]),
            account_no=_text(row["account_no"]),
            host_id=_text(row["host_id"]),
            symbol=_symbol(row["symbol"]),
            commit_hash=_text(row["commit_hash"]),
            nonce=_text(row["nonce"]),
        )

    @staticmethod
    def _reservation_from_row(row: sqlite3.Row) -> RestLivePilotReservation:
        limit_price = _decimal(row["limit_price"])
        if limit_price is None or limit_price <= 0:
            raise RestLivePilotArmStoreError("invalid persisted reservation limit price")
        return RestLivePilotReservation(
            reservation_id=_text(row["reservation_id"]),
            nonce=_text(row["nonce"]),
            fingerprint=_text(row["fingerprint"]),
            action=_text(row["action"]),
            account_no=_text(row["account_no"]),
            host_id=_text(row["host_id"]),
            symbol=_symbol(row["symbol"]),
            qty=int(row["qty"]),
            order_type=_text(row["order_type"]),
            limit_price=limit_price,
            venue=_text(row["venue"]),
            product_type=_text(row["product_type"]),
            status=_text(row["status"]),
            created_at=_parse_datetime(row["created_at"]),
        )

    @staticmethod
    def _authority_from_row(row: sqlite3.Row) -> RestLivePilotAuthority:
        return RestLivePilotAuthority(
            nonce=_text(row["authority_nonce"]),
            reservation_id=_text(row["reservation_id"]),
            fingerprint=_text(row["fingerprint"]),
            account_no=_text(row["account_no"]),
            host_id=_text(row["host_id"]),
            symbol=_symbol(row["symbol"]),
            max_exit_qty=int(row["max_exit_qty"]),
            buy_order_no=_text(row["buy_order_no"]),
            active=bool(row["active"]),
            created_at=_parse_datetime(row["created_at"]),
            updated_at=_parse_datetime(row["updated_at"]),
        )


__all__ = [
    "SCHEMA_VERSION",
    "RestLivePilotArmConflict",
    "RestLivePilotArmStore",
    "RestLivePilotArmStoreError",
    "RestLivePilotAuthority",
    "RestLivePilotAuthorityConflict",
    "RestLivePilotAuthorization",
    "RestLivePilotReservation",
]
