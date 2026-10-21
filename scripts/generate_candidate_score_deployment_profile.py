"""Local-only GPT selection; no account, broker, or publication capability."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from shared.analysis.chart_factors import SCORE_MODEL_VERSION, has_chart_factors, compute_chart_factor_batch, factor_metadata, scoring_identity

from domains.strategy_parameters.deployment_profile import (
    KST, WEIGHT_BOUNDS, _fingerprint, _validated_weights,
    _validate_deployment_score_profile,
    seal_deployment_score_profile, validate_deployment_score_profile,
)
from scripts.market_data_lifecycle import latest_completed_session_date


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def rebuild_decision_snapshot(snapshot_bytes: bytes, bars: dict[str, list], *, now: datetime | None = None) -> bytes:
    """Bootstrap a target-model proposal offline from trusted server daily bars.

    This is proposal evidence only. It does not overwrite the runtime scan.
    """
    current = (now or datetime.now(KST)).astimezone(KST)
    as_of = latest_completed_session_date(current)
    snapshot = json.loads(snapshot_bytes)
    meta = snapshot.get("snapshot") or snapshot
    scanned_at = datetime.fromisoformat(str(meta.get("scanned_at") or ""))
    if scanned_at.tzinfo is None:
        raise ValueError("decision scan time must include a timezone")
    scanned_at = scanned_at.astimezone(KST)
    session = datetime.strptime(as_of, "%Y%m%d").date()
    explicit_session = meta.get("data_as_of_date") or meta.get("as_of_date")
    if (scanned_at > current or latest_completed_session_date(scanned_at) != as_of
            or (explicit_session and str(explicit_session).replace("-", "")[:8] != as_of)):
        raise ValueError("decision scan is not from the latest completed session")
    rows = snapshot.get("rows", snapshot.get("items"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("missing deployment decision rows")
    codes = [str(row.get("code") or "") for row in rows]
    if len(set(codes)) != len(codes) or set(bars) != set(codes):
        raise ValueError("deployment daily input membership mismatch")
    factors = compute_chart_factor_batch(bars, as_of=as_of)
    for row in rows:
        result = factors[str(row["code"])]
        # Lead/lag is reused only with its existing daily-model provenance.
        if row.get("rs_scoring_version") != "industry-lead-lag-daily-role-max-v1":
            raise ValueError("deployment decision scan has incompatible lead/lag model")
        row.update(chart_type_score=result["chartScore"], trend_structure_score=result["trendScore"],
                   chart_factor_evidence=factor_metadata(result), score_model_version=SCORE_MODEL_VERSION)
    # The batch above uses only the completed session's candles. Record that
    # proven session in this proposal copy, independently of morning scan time.
    # Never rewrite the live scan or infer freshness from today's wall clock alone.
    meta["data_as_of_date"] = session.isoformat()
    snapshot["deployment_input_snapshot_sha256"] = hashlib.sha256(snapshot_bytes).hexdigest()
    return json.dumps(snapshot, allow_nan=False, separators=(",", ":")).encode()


def build_decision_context(snapshot_bytes: bytes, *, now: datetime | None = None) -> dict[str, Any]:
    """Project a scan into numeric market evidence; never send the raw file."""
    current = (now or datetime.now(KST)).astimezone(KST)
    latest = datetime.strptime(latest_completed_session_date(current), "%Y%m%d").date()
    snapshot = json.loads(snapshot_bytes)
    meta = snapshot.get("snapshot") or snapshot
    rows = snapshot.get("rows", snapshot.get("items"))
    if not isinstance(meta, dict) or not isinstance(rows, list) or not rows:
        raise ValueError("decision data requires a non-empty scan snapshot")
    scanned_at = datetime.fromisoformat(str(meta.get("scanned_at") or ""))
    if scanned_at.tzinfo is None:
        raise ValueError("decision scan time must include a timezone")
    scanned_at = scanned_at.astimezone(KST)
    explicit_session = meta.get("data_as_of_date") or meta.get("as_of_date")
    if explicit_session:
        session_text = str(explicit_session).replace("-", "")[:8]
        reference = datetime.strptime(session_text, "%Y%m%d").date()
    elif scanned_at.hour >= 16:
        reference = scanned_at.date()
    else:
        # A scan timestamp is not proof of which close its prices describe.
        raise ValueError("pre-close scan requires an explicit completed data session")
    if (reference != latest or scanned_at > current
            or latest_completed_session_date(scanned_at) != latest.strftime("%Y%m%d")):
        raise ValueError("decision data is not the latest completed session")
    codes = [str(row.get("code") or "") for row in rows if isinstance(row, dict)]
    if len(codes) != len(rows) or len(set(codes)) != len(codes) or not all(codes):
        raise ValueError("decision scan has missing or duplicate symbol identities")
    if any(row.get("score_model_version") != SCORE_MODEL_VERSION for row in rows):
        raise ValueError("decision data requires the current score model; rebuild from completed bars")
    available = [row for row in rows if has_chart_factors(row)
                 and str(row["chart_factor_evidence"]["asOf"]).replace("-", "") == reference.strftime("%Y%m%d")]
    if not available:
        raise ValueError("decision data has no usable current-model chart factors")
    # Keep missing observations explicit in distributions, never project legacy scores.
    rows = [{**row, "chart_type_score": None, "trend_structure_score": None}
            if row not in available else row for row in rows]

    def describe(key: str, *, legacy: str | None = None) -> dict[str, Any]:
        values = sorted(value for row in rows if (value := _number(row.get(key, row.get(legacy)))) is not None)
        return {
            "observed": len(values),
            "mean": round(sum(values) / len(values), 3) if values else None,
            "median": values[len(values) // 2] if values else None,
            "p90": values[min(len(values) - 1, int(len(values) * .9))] if values else None,
        }

    groups: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        group = str(row.get("rs_group_key") or row.get("group_key") or row.get("group") or "")
        gap = _number(row.get("gap20"))
        if group and not group.startswith("unclassified") and gap is not None:
            groups[group].append(gap)
    positive = sum(sum(values) / len(values) > 0 for values in groups.values())
    risk = describe("market_risk_off_score")["mean"]
    return {
        "schema_version": 1,
        "reference_trading_date": reference.isoformat(),
        "source_snapshot_fingerprint": hashlib.sha256(snapshot_bytes).hexdigest(),
        "market_strength": None if risk is None else round(max(0.0, min(100.0, 100.0 - risk)), 3),
        "industry_breadth": {
            "observed_groups": len(groups),
            "groups_above_ma20": positive,
            "fraction_above_ma20": round(positive / len(groups), 4) if groups else None,
        },
        "candidate_distribution": {
            "row_count": len(rows),
            "bullish_count": sum(row.get("signal_state") == "BULLISH_CANDIDATE" for row in rows),
            "chart_type_counts": dict(sorted(Counter(
                row.get("pattern_name") if row.get("pattern_name") in {
                    "TIGHT_BASE", "BREAKOUT_READY", "UP_CHANNEL", "EARLY_TURN", "WEAK_MIXED", "EXTENDED", "NONE"
                } else "NONE" for row in rows
            ).items())),
            "scores": {
                "lead_lag": describe("lead_lag_score", legacy="rs_score"),
                "chart_type": describe("chart_type_score"),
                "trend_structure": describe("trend_structure_score"),
                "quality": describe("quality_score"),
            },
        },
        "data_status": {"scanned_at": scanned_at.isoformat(), "completed_session": True,
                        "score_model_version": SCORE_MODEL_VERSION, "calculation_id": scoring_identity(),
                        "chart_observed": len(available), "chart_unavailable": len(rows) - len(available)},
    }


def request_local_gpt_proposal(context: dict[str, Any], *, model: str | None = None) -> dict[str, Any]:
    """Invoke the installed, authenticated local Codex without agent tools."""
    executable = shutil.which("codex")
    if not executable:
        raise RuntimeError("local GPT executable is unavailable")
    model = model or os.environ.get("KSTOCK_GPT_PROFILE_MODEL", "gpt-6-astra")
    if not model.startswith("gpt-"):
        raise ValueError("candidate profile generation requires a GPT model")
    schema = {
        "type": "object", "additionalProperties": False,
        "required": ["weights", "rationale"],
        "properties": {
            "weights": {
                "type": "object", "additionalProperties": False,
                "required": list(WEIGHT_BOUNDS),
                "properties": {key: {"type": "integer", "enum": list(range(int(low), int(high) + 1, 5))}
                               for key, (low, high) in WEIGHT_BOUNDS.items()},
            },
            "rationale": {"type": "array", "items": {"type": "string"}},
        },
    }
    prompt = (
        "Select temporary candidate-ranking weights only from the numeric completed-session evidence below. "
        "This is not profitability research. Do not claim backtest returns or proven edge. "
        "Do not use account cash, holdings, orders, or outside information. Do not use tools. "
        "Use exactly lead_lag 30..55, chart_type 5..25, trend_structure 20..45, quality 10..25, "
        "each in 5-point steps, total exactly 100. Default 45/10/30/15 unless evidence justifies a modest change. "
        "Chart evaluates pattern structure/direction/progress, trend evaluates confirmed highs/lows and support/resistance reactions. "
        "Both are 0..100 with 50 neutral, not probabilities; overlapping evidence is not summed. Quality is ATR/volume only. "
        "Short-sale/lending is separate and live deduction stays zero. Explain 2-4 concise reasons in Korean.\n"
        + json.dumps(context, ensure_ascii=False, sort_keys=True)
    )
    with tempfile.TemporaryDirectory(prefix="kstock-gpt-profile-") as directory:
        root = Path(directory)
        schema_path, output_path = root / "response-schema.json", root / "proposal.json"
        schema_path.write_text(json.dumps(schema), encoding="utf-8")
        command = [executable, "exec", "--ignore-user-config", "--ignore-rules", "--ephemeral",
                   "--skip-git-repo-check", "--sandbox", "read-only", "--model", model,
                   "--output-schema", str(schema_path), "--output-last-message", str(output_path),
                   "-c", 'web_search="disabled"', "--enable", "skip_host_skill_discovery"]
        command.extend(["-c", 'model_reasoning_effort="xhigh"'])
        for feature in ("shell_tool", "apps", "plugins", "hooks", "multi_agent", "browser_use",
                        "computer_use", "image_generation", "skill_search", "code_mode", "goals"):
            command.extend(["--disable", feature])
        command.append("-")
        result = subprocess.run(command, input=prompt, cwd=root, text=True, encoding="utf-8",
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180, check=False)
        if result.returncode or not output_path.is_file():
            # CLI stderr can contain credential/config diagnostics: never publish it.
            raise RuntimeError(f"local GPT proposal failed (exit {result.returncode})")
        if output_path.stat().st_size > 32_768:
            raise ValueError("local GPT proposal is oversized")
        response = json.loads(output_path.read_text(encoding="utf-8"))
    _validated_weights(response.get("weights"))
    rationale = response.get("rationale")
    if not isinstance(rationale, list) or not 1 <= len(rationale) <= 8 or any(
        not isinstance(item, str) or not item.strip() or len(item) > 1000 for item in rationale
    ):
        raise ValueError("local GPT rationale is invalid")
    return {"schema_version": 1, "score_model_version": SCORE_MODEL_VERSION,
            "weights": response["weights"], "rationale": rationale,
            "uses_account_state": False, "orders_authorized": False, "generator_model": model}


def _validate_previous_selection(previous: dict[str, Any]) -> dict[str, Any]:
    """Authenticate historical evidence against its source, never the new scorer.

    Only preparation uses this path. Published/runtime profiles must still match
    the running calculation identity through the validator's strict default.
    """
    calculation_id = previous.get("decision_context", {}).get("data_status", {}).get("calculation_id")
    if calculation_id == scoring_identity():
        return validate_deployment_score_profile(previous, require_decision_context=True)
    source = str(previous.get("source_commit") or "")
    if not re.fullmatch(r"[0-9a-f]{40}", source):
        raise ValueError("previous deployment source is invalid")
    from shared.analysis.chart_factors import ROOT, SOURCE_PATHS
    digest = hashlib.sha256()
    for name in SOURCE_PATHS:
        result = subprocess.run(["git", "show", f"{source}:{name}"], cwd=ROOT,
                                capture_output=True, timeout=30, check=False)
        if result.returncode:
            raise ValueError("previous deployment calculation source is unavailable")
        digest.update(name.encode())
        digest.update(result.stdout.replace(b"\r\n", b"\n"))
    return _validate_deployment_score_profile(previous, require_decision_context=True,
                                              expected_calculation_id=digest.hexdigest())


def _retain_deployment_selection(previous: dict[str, Any], *, source_commit: str,
                                 status: str, now: datetime | None,
                                 review: dict[str, Any] | None = None,
                                 current_profile: dict[str, Any] | None = None) -> dict[str, Any]:
    retained = _validate_previous_selection(previous)
    origin = retained.get("selection_origin") or {
        "source_commit": retained["source_commit"],
        "profile_fingerprint": retained["profile_fingerprint"],
        "generated_at": retained["generated_at"],
    }
    if current_profile is not None and (
        retained["decision_context"]["data_status"]["calculation_id"] != scoring_identity()
    ):
        retained_from = {key: retained[key] for key in (
            "source_commit", "profile_fingerprint", "decision_data_fingerprint", "decision_context",
        )}
        # Retain only the approved weights. Old observations must not be relabelled
        # as current-model evidence. The fresh GPT review remains separately visible.
        proposal = {"schema_version": 1, "score_model_version": SCORE_MODEL_VERSION,
                    "weights": retained["weights"], "rationale": retained["rationale"],
                    "uses_account_state": False, "orders_authorized": False}
        context = current_profile["decision_context"]
        decision_bytes = json.dumps(context, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":")).encode("utf-8")
        retained = seal_deployment_score_profile(proposal, source_commit=source_commit,
            reference_trading_date=context["reference_trading_date"],
            decision_data=decision_bytes, generated_at=now)
        retained.update(decision_context=context, generator_model=current_profile["generator_model"],
                        retained_from=retained_from)
    retained.update(source_commit=source_commit, selection_status=status,
                    selection_origin=origin, bound_at=(now or datetime.now(KST)).isoformat())
    retained.pop("deployment_review", None)
    if review is not None:
        retained["deployment_review"] = review
    retained.pop("profile_fingerprint")
    retained["profile_fingerprint"] = _fingerprint(retained)
    return validate_deployment_score_profile(retained, expected_source_commit=source_commit)


def generate_deployment_profile(snapshot_bytes: bytes, *, source_commit: str,
                                previous: dict[str, Any] | None = None,
                                now: datetime | None = None,
                                retain_previous_weights: bool = False) -> dict[str, Any]:
    if retain_previous_weights:
        if previous is None:
            raise ValueError("retaining weights requires a valid previous deployment profile")
        _validate_previous_selection(previous)
    context = build_decision_context(snapshot_bytes, now=now)
    decision_bytes = json.dumps(context, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    try:
        proposal = request_local_gpt_proposal(context)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        # A failed review is not an AI decision to retain weights. Abort before
        # source handoff; the currently running source/profile remains untouched.
        raise RuntimeError("source release requires successful AI weight selection; existing runtime profile unchanged") from exc
    sealed = seal_deployment_score_profile(proposal, source_commit=source_commit,
        reference_trading_date=context["reference_trading_date"], decision_data=decision_bytes, generated_at=now)
    sealed.update(decision_context=context, generator_model=proposal["generator_model"], selection_status="gpt_selected")
    sealed.pop("profile_fingerprint")
    sealed["profile_fingerprint"] = _fingerprint(sealed)
    if retain_previous_weights:
        assert previous is not None
        validate_deployment_score_profile(sealed, expected_source_commit=source_commit, require_decision_context=True)
        return _retain_deployment_selection(previous, source_commit=source_commit,
            status="operator_retained_after_gpt_review", now=now, current_profile=sealed,
            review={key: sealed[key] for key in (
                "weights", "rationale", "generator_model", "reference_trading_date",
                "decision_data_fingerprint", "decision_context", "profile_fingerprint",
            )})
    return validate_deployment_score_profile(sealed, expected_source_commit=source_commit)
