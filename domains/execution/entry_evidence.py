"""Private immutable entry facts and links; existing order ledgers remain authoritative.

This database never authorizes an order and never supplies fill quantities. Candidate
samples are unique by owner/symbol/source session/signal; observations, decisions and
order attempts are append-only events, not additional performance samples.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from typing import Any, Mapping

VERSION = "EntryEvidenceV1"
LEGACY_QUANTITY_POLICY = "legacy-entry-quantity-2026-10-29-v1"
LEGACY_MULTIPLIERS = {"pullback": 0.40, "breakout": 0.45, "rebound": 0.45}
REFERENCE_FIELDS = ("candidate_id", "entry_evidence_id", "entry_decision_id", "entry_intent_id")
KST = timezone(timedelta(hours=9))
LOGGER = logging.getLogger(__name__)


def json_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(k): json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(v) for v in value]
    if hasattr(value, "item"):
        return json_value(value.item())
    return str(value)


def canonical(value: Any) -> str:
    return json.dumps(json_value(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def identity(prefix: str, value: Any) -> str:
    return prefix + "_" + hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def evidence_path(project_root: str | Path = ".", *, cache_root: str | Path | None = None) -> Path:
    root = Path(project_root)
    configured = os.environ.get("KIWOM_STRATEGY_RESEARCH_JOURNAL_ROOT", "").strip()
    if not configured:
        # The scheduler already owns this setting in linux_autotrade.env.
        # Read only this key; never import scheduler flags into broker authority.
        settings = root / "linux_autotrade.env"
        if settings.is_file():
            for line in settings.read_text(encoding="utf-8-sig").splitlines():
                key, separator, value = line.strip().partition("=")
                if separator and key == "KIWOM_STRATEGY_RESEARCH_JOURNAL_ROOT":
                    configured = value.strip().strip("\"'")
    if configured:
        directory = Path(configured)
        if not directory.is_absolute():
            directory = root / directory
    else:
        directory = (Path(cache_root) if cache_root is not None else root / "cache") / "strategy_parameter_research_journal"
    return directory / "entry_evidence.sqlite3"


@dataclass(frozen=True)
class EntryEvidenceV1:
    candidate_id: str
    entry_evidence_id: str
    facts: dict[str, Any]


# Explicit private fact fields. Never copy credentials, full accounts or order responses.
_FACT_FIELDS = (
    "name", "trade_setup", "trade_decision", "group_key", "sector", "industry",
    "industry_state", "stock_state", "industry_score", "industry_recovery_score",
    "stock_recovery_score", "liquidity_score", "longterm_score", "total_score",
    "supply_score", "technical_score", "fundamental_score", "sentiment_score",
    "foreign_score", "institution_score", "trend_score", "volume_score",
    "rs_score", "quality_score", "lead_lag_score", "chart_type_score", "trend_structure_score",
    "signal_state", "execution_status", "block_reason", "watch_reason", "gap20", "gap60",
    "box_upper", "box_lower", "box_status", "pullback20", "rebound20",
    "market_risk_off_score", "group_breadth_weakness_score", "context_weakening_score",
    "score_components", "scores", "component_scores", "score_breakdown",
    "candidate_score_weights", "score_weights", "weights", "score_model",
    "calculation_id", "chart_calculation_id", "source_scan_fingerprint",
    "score_model_version", "rs_scoring_version", "calculation_version", "signal_reasons",
    "deployment_score_identity", "runtime_parameter_profile_fingerprint",
    "runtime_parameter_consumer_profile_fingerprint", "runtime_parameter_profile",
    "profile_id", "policy_id", "price_basis", "price_basis_id",
    "basis_verified_from", "basis_verified_through", "price_basis_reason",
    "close", "source_close", "price_as_of_date", "feature_as_of_date", "snapshot_scanned_at",
    "source_session_date", "scanned_at", "entry_min", "entry_max",
    "stop_loss", "target_1", "target_2", "risk_reward_1", "suggested_position_pct",
    "atr", "vol_ratio", "actionable", "preflight_ready", "runtime_execution_status",
    "entry_reason", "entry_block_reason", "risk_flags", "review_bucket",
    "data_quality", "portfolio_score_action", "scenario_id", "chart_signal",
    "pattern_name", "chart_rank", "runup_guard", "wait_history",
    "preclose_decision_id", "preclose_rank", "quote_at",
)


def build_evidence(
    candidate: Mapping[str, Any] | Any, *, owner: str, observed_at: Any = None,
    decision: str = "candidate", reason: str = "", current_price: Any = None,
    entry_kind: str = "unknown", context: Mapping[str, Any] | None = None,
    conditions: Mapping[str, Any] | None = None, sizing: Mapping[str, Any] | None = None,
) -> EntryEvidenceV1:
    row = dict(candidate) if isinstance(candidate, Mapping) else vars(candidate)
    shared = dict(context or {})
    row = {**shared, **row}
    code = str(row.get("code") or "").strip()
    signal = row.get("chart_signal") if isinstance(row.get("chart_signal"), dict) else {}
    session = str(row.get("source_session_date") or row.get("price_as_of_date")
                  or signal.get("signal_date") or row.get("feature_as_of_date")
                  or row.get("snapshot_scanned_at") or row.get("scanned_at") or "")[:10]
    if len(session) == 8 and session.isdigit():
        session = f"{session[:4]}-{session[4:6]}-{session[6:]}"
    # Missing source identity must not be manufactured from a later quote.
    source_id = signal.get("event_id") or row.get("source_scan_fingerprint") or row.get("calculation_id") or session or "unknown"
    candidate_id = str(row.get("candidate_id") or identity("ec", {
        "owner": owner, "code": code, "session": session, "signal_id": signal.get("event_id"),
        "source_when_session_unknown": source_id if not session else None,
    }))
    selected = {key: row[key] for key in _FACT_FIELDS if key in row}
    chart = bool(signal) or owner.startswith("chart")
    if chart:
        # Legacy's compatibility placeholder total_score=0 is not a chart score.
        for key in ("total_score", "rs_score", "quality_score", "lead_lag_score", "chart_type_score",
                    "trend_structure_score", "supply_score", "technical_score", "fundamental_score",
                    "sentiment_score", "candidate_score_weights", "score_weights", "weights"):
            selected.pop(key, None)
    setup = (signal.get("kind") or row.get("trade_setup") or row.get("pattern_name")) if chart else row.get("trade_setup") or row.get("trade_decision")
    facts = json_value({
        "schema": VERSION, "candidate_id": candidate_id, "strategy_owner": owner,
        "code": code, "entry_kind": entry_kind, "entry_type": setup or "unknown",
        "source_session_date": session or None, "source_id": source_id,
        "provenance": row.get("evidence_provenance") or "observed",
        "score_applicability": "chart_pattern_only" if chart else "strategy_score",
        "policy_version": LEGACY_QUANTITY_POLICY if owner == "legacy" else row.get("policy_id"),
        "reference_price": current_price if current_price is not None else
            row.get("close") or row.get("snapshot_price") or row.get("current_price") or signal.get("reference_close"),
        "facts": selected, "conditions": dict(conditions or {}),
        "decision": decision, "reason": reason or None, "sizing": dict(sizing or {}),
    })
    return EntryEvidenceV1(candidate_id, identity("ee", facts), facts)


class EntryEvidenceStore:
    def __init__(self, path):
        self._path = path

    @property
    def path(self) -> Path:
        # Path/config errors, like database errors, belong to the BUY operation,
        # not engine construction or the independently running SELL path.
        return Path(self._path() if callable(self._path) else self._path)

    @contextmanager
    def connection(self):
        # Lazy initialization isolates a failed evidence disk from SELL startup.
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=5)
        try:
            self.path.chmod(0o600)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=FULL")
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS entry_evidence (
                    entry_evidence_id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL,
                    observed_at TEXT NOT NULL, payload TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS entry_evidence_candidate ON entry_evidence(candidate_id);
                CREATE TABLE IF NOT EXISTS entry_events (
                    event_id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL,
                    entry_evidence_id TEXT, kind TEXT NOT NULL,
                    observed_at TEXT NOT NULL, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS entry_intent_links (
                    intent_id TEXT PRIMARY KEY, entry_evidence_id TEXT NOT NULL,
                    candidate_id TEXT NOT NULL, decision_id TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    FOREIGN KEY(entry_evidence_id) REFERENCES entry_evidence(entry_evidence_id));
                CREATE TRIGGER IF NOT EXISTS entry_facts_no_update BEFORE UPDATE ON entry_evidence
                    BEGIN SELECT RAISE(ABORT, 'entry facts are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS entry_facts_no_delete BEFORE DELETE ON entry_evidence
                    BEGIN SELECT RAISE(ABORT, 'entry facts are immutable'); END;
                CREATE TRIGGER IF NOT EXISTS entry_events_no_update BEFORE UPDATE ON entry_events
                    BEGIN SELECT RAISE(ABORT, 'entry events are append only'); END;
                CREATE TRIGGER IF NOT EXISTS entry_events_no_delete BEFORE DELETE ON entry_events
                    BEGIN SELECT RAISE(ABORT, 'entry events are append only'); END;
                CREATE TRIGGER IF NOT EXISTS entry_links_no_update BEFORE UPDATE ON entry_intent_links
                    BEGIN SELECT RAISE(ABORT, 'intent evidence binding is immutable'); END;
                CREATE TRIGGER IF NOT EXISTS entry_links_no_delete BEFORE DELETE ON entry_intent_links
                    BEGIN SELECT RAISE(ABORT, 'intent evidence binding is immutable'); END;
            """)
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _stamp(value=None):
        return str(value.isoformat() if isinstance(value, datetime) else value or datetime.now(KST).isoformat())

    def record(self, evidence: EntryEvidenceV1, *, observed_at=None) -> dict[str, str]:
        if (evidence.entry_evidence_id != identity("ee", evidence.facts)
                or evidence.candidate_id != evidence.facts.get("candidate_id")):
            raise ValueError("entry facts changed after their identity was computed")
        stamp = self._stamp(observed_at)
        event_payload = {"decision": evidence.facts["decision"], "reason": evidence.facts["reason"]}
        decision_id = identity("ed", {"evidence": evidence.entry_evidence_id, **event_payload})
        with self.connection() as connection:
            connection.execute("INSERT OR IGNORE INTO entry_evidence VALUES (?,?,?,?)",
                (evidence.entry_evidence_id, evidence.candidate_id, stamp, canonical(evidence.facts)))
            connection.execute("INSERT OR IGNORE INTO entry_events VALUES (?,?,?,?,?,?)",
                (decision_id, evidence.candidate_id, evidence.entry_evidence_id, "decision", stamp, canonical(event_payload)))
        return {"candidate_id": evidence.candidate_id, "entry_evidence_id": evidence.entry_evidence_id,
                "entry_decision_id": decision_id}

    def event(self, refs: Mapping[str, Any], kind: str, payload: Mapping[str, Any], *, observed_at=None) -> str:
        event_id = identity("ev", {"candidate_id": refs.get("candidate_id"),
            "entry_evidence_id": refs.get("entry_evidence_id"), "kind": kind, "payload": payload})
        with self.connection() as connection:
            connection.execute("INSERT OR IGNORE INTO entry_events VALUES (?,?,?,?,?,?)",
                (event_id, str(refs.get("candidate_id") or ""), refs.get("entry_evidence_id"),
                 kind, self._stamp(observed_at), canonical(payload)))
        return event_id

    def bind_intent(self, refs: Mapping[str, Any], intent_id: str, *, observed_at=None) -> dict[str, str]:
        if not intent_id or not all(refs.get(k) for k in REFERENCE_FIELDS[:3]):
            raise ValueError("entry intent requires persisted candidate, evidence and decision")
        with self.connection() as connection:
            existing = connection.execute("SELECT * FROM entry_intent_links WHERE intent_id=?", (intent_id,)).fetchone()
            if existing and existing["entry_evidence_id"] != refs["entry_evidence_id"]:
                raise ValueError("entry intent is already bound to different immutable evidence")
            connection.execute("INSERT OR IGNORE INTO entry_intent_links VALUES (?,?,?,?,?)",
                (intent_id, refs["entry_evidence_id"], refs["candidate_id"], refs["entry_decision_id"],
                 self._stamp(observed_at)))
        return {**{k: str(refs[k]) for k in REFERENCE_FIELDS[:3]}, "entry_intent_id": intent_id}

    def verify_intent(self, refs: Mapping[str, Any], intent_id: str, *,
                      code: str | None = None, owner: str | None = None) -> bool:
        if not intent_id or refs.get("entry_intent_id") != intent_id:
            return False
        with self.connection() as connection:
            row = connection.execute("SELECT l.*, e.payload FROM entry_intent_links l JOIN entry_evidence e "
                "ON l.entry_evidence_id=e.entry_evidence_id WHERE intent_id=?", (intent_id,)).fetchone()
            facts = json.loads(row["payload"]) if row else {}
            return bool(row and (code is None or facts.get("code") == code)
                        and (owner is None or facts.get("strategy_owner") == owner)
                        and row["entry_evidence_id"] == refs.get("entry_evidence_id")
                        and row["candidate_id"] == refs.get("candidate_id")
                        and row["decision_id"] == refs.get("entry_decision_id"))

    def snapshots(self) -> list[dict[str, Any]]:
        with self.connection() as connection:
            return [{**json.loads(row["payload"]), "entry_evidence_id": row["entry_evidence_id"],
                     "observed_at": row["observed_at"]} for row in connection.execute(
                         # Equal observation clocks must preserve append order,
                         # not choose a later decision by its content hash.
                         "SELECT * FROM entry_evidence ORDER BY observed_at, rowid")]

    def lookup(self, entry_evidence_id: str) -> dict[str, Any] | None:
        with self.connection() as connection:
            row = connection.execute("SELECT payload FROM entry_evidence WHERE entry_evidence_id=?",
                                     (entry_evidence_id,)).fetchone()
            return json.loads(row["payload"]) if row else None

    def events_of_kind(self, kind: str) -> dict[str, Any]:
        """First payload per candidate for one append-only event kind."""
        if not self.path.is_file():
            return {}
        result: dict[str, Any] = {}
        with self.connection() as connection:
            for row in connection.execute(
                    "SELECT candidate_id, payload FROM entry_events WHERE kind=? ORDER BY observed_at, rowid", (kind,)):
                result.setdefault(row["candidate_id"], json.loads(row["payload"]))
        return result

    def backup(self, destination: str | Path) -> None:
        destination = Path(destination)
        if destination.resolve() == self.path.resolve():
            raise ValueError("backup must not overwrite the active evidence database")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as source, closing(sqlite3.connect(destination)) as target:
            destination.chmod(0o600)
            source.backup(target)
            if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("entry evidence backup integrity check failed")


def capture_buy_decision(function):
    """Record all evaluated rejects as well as buys, without interrupting SELL."""
    @wraps(function)
    def wrapped(self, *args, **kwargs):
        candidate = kwargs.get("candidate")
        # A repeated evaluation is a new decision; do not report the previous
        # attempt's intent on a newly rejected candidate.
        if candidate is not None:
            for field in REFERENCE_FIELDS[1:]:
                if hasattr(candidate, field):
                    delattr(candidate, field)
        result = function(self, *args, **kwargs)
        if candidate is None:
            return result
        try:
            row = vars(candidate)
            refs = self.entry_evidence_store.record(build_evidence(
                row, owner=self.strategy_instance_id or "legacy",
                current_price=kwargs.get("current_price"),
                decision="buy_result" if result.get("qty", 0) else "hold",
                reason=str(result.get("reason") or ""),
                conditions={"execution": {"state": "pass" if result.get("ok") else "fail",
                                          "reason": result.get("reason")},
                            "preflight": result.get("preflight")},
                sizing=result.get("order_plan")),
                observed_at=kwargs.get("now") or self._clock())
            for field in REFERENCE_FIELDS:
                if row.get(field):
                    result.setdefault(field, row[field])
            result.setdefault("candidate_id", refs["candidate_id"])
            result.setdefault("entry_evidence_id", refs["entry_evidence_id"])
            self.entry_evidence_store.event(refs, "execution_result",
                {k: result.get(k) for k in ("ok", "reason", "qty", "price", "status", "fill_pending",
                                           "entry_intent_id", "entry_evidence_id")})
        except Exception as exc:
            LOGGER.warning("entry decision recording failed for %s: %s", getattr(candidate, "code", ""), exc)
            result.setdefault("entry_evidence_error", type(exc).__name__)
        return result
    return wrapped


def record_candidates(store: EntryEvidenceStore, rows: list[dict[str, Any]], *, owner: str,
                      context: Mapping[str, Any] | None = None, observed_at=None) -> list[dict[str, Any]]:
    recorded = []
    storage_error = None
    for raw in rows:
        row = dict(raw)
        # Keep captured versions/weights on the candidate passed to execution,
        # so the final pre-submit fact retains the same source context.
        for key, value in (context or {}).items():
            if key in _FACT_FIELDS and row.get(key) is None:
                row[key] = value
        if storage_error:
            row["entry_evidence_error"] = storage_error
            recorded.append(row)
            continue
        try:
            refs = store.record(build_evidence(row, owner=owner, context=context,
                decision="rejected" if row.get("entry_block_reason") or row.get("block_reason") else "candidate",
                conditions={"candidate_gate": {"state": "fail" if row.get("entry_block_reason") or row.get("block_reason") else "unknown",
                    "reason": row.get("entry_block_reason") or row.get("block_reason") or "execution_not_yet_evaluated"}},
                reason=str(row.get("entry_block_reason") or row.get("block_reason") or row.get("runtime_execution_status") or "candidate_observed")),
                observed_at=observed_at)
            row.update(refs)
        except Exception as exc:
            row["entry_evidence_error"] = type(exc).__name__
            storage_error = type(exc).__name__
            LOGGER.warning("candidate evidence failed for %s: %s", row.get("code"), exc)
        recorded.append(row)
    return recorded
