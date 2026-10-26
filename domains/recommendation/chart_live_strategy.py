"""Completed-session chart decisions. No broker or execution authority."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.market_data_lifecycle import latest_completed_session_date

ROOT = Path(__file__).resolve().parents[2]
STRATEGY_ID = "chart-no-symmetric-v1"
KST = timezone(timedelta(hours=9))
POLICY_PATHS = (
    "scripts/build_chart_regime_tape.mjs", "scripts/chart_regime_policy.mjs",
    "public-web/src/features/chartPatterns/comparisonScoring.ts",
    "public-web/src/features/chartPatterns/classicPatterns.ts",
    "public-web/src/features/chartPatterns/evidenceRegistry.ts",
)


class ChartDecisionWorker:
    """Child of the existing private engine, using its read-only market mount.

    The existing Node worker owns calculation and heartbeat renewal. This owner
    only starts/reaps that process; it adds no service, schedule or live flags.
    Environment inheritance is restricted so broker keys and Node preload hooks
    cannot enter the decision process. The sealed loader still admits its output.
    """

    def __init__(self, root=ROOT):
        self.root = Path(root)
        self._process = None
        self._lock = threading.Lock()
        self._closed = False

    def ensure_running(self):
        with self._lock:
            if self._closed:
                return {"status": "closed"}
            if self._process is not None and self._process.poll() is None:
                return {"status": "running", "pid": self._process.pid}
            # A dead child may be replaced; a live child must never be duplicated.
            self._process = None
            node = shutil.which("node")
            if not node:
                return {"status": "unavailable", "reason": "node_not_found"}
            environment = {key: os.environ[key] for key in (
                "PATH", "SystemRoot", "SYSTEMROOT", "WINDIR", "TEMP", "TMP",
                "LANG", "LC_ALL", "TZ",
            ) if key in os.environ}
            try:
                self._process = subprocess.Popen(
                    [node, str(self.root / "scripts/run_chart_strategy_worker.mjs"),
                     "--market", str(self.root / "public-web/public/data"),
                     "--output", str(self.root / "cache/strategy-inputs" / STRATEGY_ID)],
                    cwd=self.root, env=environment,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError as exc:
                return {"status": "unavailable", "reason": str(exc)}
            return {"status": "running", "pid": self._process.pid}

    def close(self):
        # Close also fences an already-running cycle thread from restarting a
        # child after the API's async runtime task has been cancelled.
        with self._lock:
            self._closed = True
            process = self._process
            if process is None:
                return
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            self._process = None


def policy_digest(root=ROOT):
    return hashlib.sha256(b"".join((root / p).read_bytes() for p in POLICY_PATHS)).hexdigest()


def positive(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def quote_is_fresh(value, now: datetime) -> bool:
    """Use the existing live-entry quote age bound, without another setting."""
    from domains.execution.preclose_rerank_contract import DEFAULT_QUOTE_MAX_AGE_SECONDS
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return (stamp.utcoffset() is not None and now.utcoffset() is not None
                and 0 <= (now - stamp).total_seconds() <= DEFAULT_QUOTE_MAX_AGE_SECONDS)
    except (ValueError, TypeError):
        return False


def valid_signal(signal, session):
    if not isinstance(signal, dict):
        return False
    targets = signal.get("targets")
    if (signal.get("family") not in {"breakout", "reversal", "trend_pullback"}
        or not isinstance(signal.get("event_id"), str) or not signal["event_id"]
        or not isinstance(signal.get("kind"), str) or signal["kind"] == "symmetrical_triangle"
        or signal.get("signal_date") != session or not isinstance(targets, list) or not targets
        or any(not positive(v) for v in targets)
        or targets != sorted(set(targets))
        or any(not positive(signal.get(k)) for k in ("stop", "boundary", "reference_close"))
        or max(signal["stop"], signal["boundary"]) >= signal["reference_close"]
        or targets[0] <= signal["reference_close"]):
        return False
    for key in ("rank", "turnover"):
        value = signal.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return False
    known = signal.get("known_at")
    if known and (not isinstance(known, str) or not re.fullmatch(r"\d{8}", known) or known > session):
        return False
    projected = signal.get("projected_target")
    return projected is None or positive(projected)


def enabled(root=ROOT):
    path = root / "config/strategy_instances.json"
    if not path.exists():
        return False
    config = json.loads(path.read_text(encoding="utf-8"))
    return isinstance(config, dict) and config.get("enabled") is True and isinstance(config.get("instances"), list) and any(
        isinstance(row, dict) and
        row.get("id") == STRATEGY_ID and row.get("new_buys") is True
        for row in config.get("instances", [])
    )


def load_signals(now: datetime, *, root=ROOT, require_enabled=True, source_path=Path("/opt/kstock/source-commit")):
    try:
        if require_enabled and not enabled(root):
            return {"frames": {}, "names": {}}, "strategy_disabled"
        payload = json.loads((root / "cache/strategy-inputs" / STRATEGY_ID / "signals.json").read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("version") != 1 or now.tzinfo is None:
            raise ValueError("invalid decision envelope or timezone")
        now = now.astimezone(KST)
        stamp = datetime.fromisoformat(payload["heartbeat_at"].replace("Z", "+00:00"))
        if stamp.tzinfo is None or not 0 <= (now-stamp).total_seconds() <= 180:
            raise ValueError("worker heartbeat stale")
        source = source_path.read_text().strip()
        if not re.fullmatch(r"[0-9a-f]{40}", source) or payload.get("source_commit") != source:
            raise ValueError("worker source mismatch")
        if payload.get("policy_id") != policy_digest(root):
            raise ValueError("worker policy mismatch")
        if payload.get("strategy_id") != STRATEGY_ID or payload.get("authority") != "decision_only" or payload.get("orders_authorized") is not False:
            raise ValueError("worker authority mismatch")
        expected = latest_completed_session_date(now)
        if payload.get("as_of") != expected:
            raise ValueError("completed-session signal is stale")
        manifest = root / "public-web/public/data/manifest.json"
        if hashlib.sha256(manifest.read_bytes()).hexdigest() != payload.get("market_manifest_sha256"):
            raise ValueError("market generation mismatch")
        if not isinstance(payload.get("frames"), dict):
            raise ValueError("invalid signal frames")
        for code, frame in payload["frames"].items():
            if (not re.fullmatch(r"\d{6}", code) or not isinstance(frame, dict)
                or frame.get("date") != expected or not positive(frame.get("close"))
                or not isinstance(frame.get("signals"), list)
                or any(not valid_signal(s, expected) for s in frame["signals"])):
                raise ValueError("invalid signal geometry")
        if not isinstance(payload.get("names"), dict):
            raise ValueError("invalid names")
        return payload, None
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        return {"frames": {}, "names": {}}, str(exc)


def watch_candidates(payload):
    result=[]
    for code, frame in payload.get("frames", {}).items():
        if not isinstance(frame, dict) or not isinstance(frame.get("signals"), list):
            continue
        for signal in frame.get("signals", []):
            if not valid_signal(signal, frame.get("date")):
                continue
            result.append({"code": code, "name": payload.get("names", {}).get(code, code),
                           "engine_id": STRATEGY_ID, "chart_signal": signal, "atr": frame.get("atr"),
                           "group_key": "", "total_score": 0, "watch_rank": 0})
    return sorted(result,key=lambda r:(-float(r["chart_signal"].get("rank",0)),
                                       -float(r["chart_signal"].get("turnover",0)),r["code"]))


def entry_candidate(row, price, now: datetime, *, entry_start_minute=9*60+1, parameters=None):
    """First opening minutes use a real quote and a limit order, not a fake open fill.

    This is a separately versioned live adaptation. Existing account risk and
    order-size limits apply after these structural conditions.
    """
    parameters = parameters or {}
    gap_multiplier = 1 + parameters.get("max_gap_pct", 3) / 100
    current = now.astimezone(KST)
    minute = current.hour*60+current.minute
    if not entry_start_minute <= minute < entry_start_minute+4:
        return None, "chart_opening_window_closed"
    if current.strftime("%Y%m%d") != latest_completed_session_date(current.replace(hour=15,minute=30)):
        return None, "not_trading_session"
    s = row.get("chart_signal")
    if not valid_signal(s, latest_completed_session_date(current)):
        return None, "invalid_signal_geometry"
    if s.get("signal_date") != latest_completed_session_date(current) or s.get("kind") == "symmetrical_triangle":
        return None, "invalid_signal_session_or_kind"
    if s.get("known_at") and s["known_at"] > s["signal_date"]:
        return None, "future_signal_evidence"
    family = s.get("family")
    if family not in {"breakout", "reversal", "trend_pullback"}:
        return None, "invalid_family"
    values = [price, s.get("stop"), s.get("boundary"), s.get("reference_close"), *s.get("targets", [])]
    if len(values)<5 or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<=0 for v in values):
        return None, "invalid_geometry"
    stop, targets = s["stop"], s["targets"]
    if price<=max(stop,s["boundary"]):return None,"invalidated_quote"
    if price>s["reference_close"]*gap_multiplier:return None,"gap_chase"
    if price>=targets[0]:return None,"first_obstacle_consumed"
    risk=price*1.002-stop*.998001
    reward=targets[0]*.998001-price*1.002
    if risk<=0 or reward/risk<1.5:return None,"insufficient_net_rr"
    second=s.get("projected_target")
    if family!="breakout" or not second or second<=targets[0]:
        second=next((v for v in targets if v>targets[0]),None)
    first=None if family=="trend_pullback" else targets[0]
    # One objective means full liquidation; target2 is checked before target1.
    last=None if family=="trend_pullback" else second or first
    result={**row,"entry_min":max(stop,s["boundary"]),"entry_max":min(s["reference_close"]*gap_multiplier,targets[0]),
            "stop_loss":stop,"target_1":first,"target_2":last,"risk_reward_1":reward/risk,
            "trade_setup":"chart_"+family,"chart_rank":s.get("rank"),
            "scenario_id":s["event_id"],"suggested_position_pct":None,"vol_ratio":None,
            "actionable":True,"preflight_ready":True,"runtime_execution_status":"now",
            "pattern_name":s.get("kind"),"watch_rank":0}
    return result,None


def event_order_key(candidate, *, instance_id=STRATEGY_ID):
    from domains.execution.strategy_registry import valid_id
    if not valid_id(instance_id):
        raise ValueError("invalid strategy order identity")
    identity=f"{candidate.code}:{candidate.chart_signal['signal_date']}:{candidate.scenario_id}"
    return f"strategy/{instance_id}/buy-"+hashlib.sha256(identity.encode()).hexdigest()[:32]


def structural_stop(position, frame, *, partial_before_session):
    stop=float(position["stop_loss"])
    setup=str(position.get("trade_setup") or "")
    if partial_before_session:
        stop=max(stop,float(position["avg_price"]))
    if setup=="chart_trend_pullback" or (setup=="chart_breakout" and partial_before_session):
        pivot=(frame or {}).get("confirmedLow")
        if isinstance(pivot, dict) and pivot.get("knownAt", "99999999") <= frame.get("date", ""):
            value=pivot.get("price")
            if positive(value) and positive(frame.get("close")) and value < frame["close"]:
                stop=max(stop,value)
    return stop


def structural_exit_stop(position, frame, now: datetime) -> float | None:
    """Use only completed-session structure; missing input retains the stop."""
    stop = position.get("stop_loss")
    if not positive(stop):
        return None
    if now.utcoffset() is None:
        return float(stop)
    current = now.astimezone(KST)

    def session(value):
        if not isinstance(value, str) or not re.fullmatch(r"\d{8}", value):
            return None
        try:
            return datetime.strptime(value, "%Y%m%d").date()
        except ValueError:
            return None

    partial_day = session(position.get("chart_partial_session"))
    prior_partial = bool(position.get("partial_taken") and partial_day
                         and partial_day < current.date() and positive(position.get("avg_price")))
    accepted = {}
    if isinstance(frame, dict) and frame.get("date") == latest_completed_session_date(current):
        pivot = frame.get("confirmedLow")
        known = session(pivot.get("knownAt")) if isinstance(pivot, dict) else None
        if known and known <= session(frame["date"]):
            accepted = frame
    return structural_stop(position, accepted, partial_before_session=prior_partial)


def completed_holding_sessions(position, now: datetime) -> int | None:
    """Count completed exchange sessions from proven entry session or cached time."""
    from scripts.market_data_lifecycle import parse_closed_dates

    try:
        if now.utcoffset() is None:
            return None
        if position.get("chart_entry_session"):
            start = datetime.strptime(position["chart_entry_session"], "%Y%m%d").date()
        else:
            opened = datetime.fromisoformat(position["opened_at"])
            if opened.utcoffset() is None:
                return None
            start = opened.astimezone(KST).date()
        end = datetime.strptime(latest_completed_session_date(now.astimezone(KST)), "%Y%m%d").date()
    except (KeyError, TypeError, ValueError):
        return None
    if start > end:
        return 0
    closed = parse_closed_dates(years=range(start.year, end.year + 1))
    count = 0
    while start <= end:
        count += start.weekday() < 5 and start.strftime("%Y%m%d") not in closed
        start += timedelta(days=1)
    return count
