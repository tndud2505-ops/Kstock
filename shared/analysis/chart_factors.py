"""Canonical completed-session chart factors, shared by scan, replay and export.

The TypeScript engine owns the mathematics. This adapter owns normalization and
an immutable content cache. Public projection never grants trading authority.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SCORE_MODEL_VERSION = "candidate-four-factor-v2"
SOURCE_PATHS = (
    "public-web/src/features/chartPatterns/comparisonScoring.ts",
    "public-web/src/features/chartPatterns/classicPatterns.ts",
    "public-web/src/features/chartPatterns/evidenceRegistry.ts",
    "ui-shared/types/chartComparison.ts",
    "scripts/compute_chart_factors.mjs",
    "shared/analysis/chart_factors.py",
    "scripts/market_data_lifecycle.py",
)


def scoring_identity() -> str:
    digest = hashlib.sha256()
    for name in SOURCE_PATHS:
        digest.update(name.encode())
        # Git may check out CRLF on Windows and LF in Linux. The sealed policy
        # identity represents source text, not checkout-specific line endings.
        digest.update((ROOT / name).read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def _json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def completed_candles(source: Any, as_of: str) -> list[dict[str, Any]]:
    """Only completed OHLCV; conflicting duplicate dates are invalid inputs."""
    from datetime import datetime

    cutoff = datetime.strptime(as_of.replace("-", ""), "%Y%m%d").strftime("%Y%m%d")
    records = source.to_dict("records") if hasattr(source, "to_dict") else source
    if records is None:
        return []
    by_date: dict[str, dict[str, Any]] = {}
    for record in records:
        date = str(record.get("date", ""))[:10].replace("-", "")
        datetime.strptime(date, "%Y%m%d")
        if date > cutoff:
            continue
        item: dict[str, Any] = {"date": date}
        for key in ("open", "high", "low", "close", "volume"):
            value = record.get(key)
            try:
                value = float(value) if value is not None and not isinstance(value, bool) else None
            except (ValueError, TypeError):
                value = None
            item[key] = value if value is not None and math.isfinite(value) else None
        if date in by_date and by_date[date] != item:
            raise ValueError("conflicting daily bars")
        by_date[date] = item
    return [by_date[date] for date in sorted(by_date)][-120:]


def compute_chart_factor_batch(
    sources: dict[str, Any], *, as_of: str | dict[str, str], cache_root: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """One Node invocation for cache misses; infrastructure failure is not neutral."""
    policy_id = scoring_identity()
    cache = cache_root if cache_root is not None else ROOT / "cache/chart-factors"
    pending, results, identities = {}, {}, {}
    for code, source in sources.items():
        session = as_of[code] if isinstance(as_of, dict) else as_of
        try:
            candles = completed_candles(source, session)
        except (ValueError, TypeError, AttributeError):
            candles = []
        item = {"asOf": session.replace("-", ""), "candles": candles}
        input_id = hashlib.sha256(_json(item).encode()).hexdigest()
        identity = hashlib.sha256(f"{policy_id}:{input_id}".encode()).hexdigest()
        identities[code] = (identity, input_id)
        try:
            envelope = json.loads((cache / f"{identity}.json").read_text(encoding="utf-8"))
            saved = envelope["result"]
            if hashlib.sha256(_json(saved).encode()).hexdigest() != envelope.get("sha256"):
                raise ValueError("cache integrity mismatch")
            if saved.get("input_id") != input_id or saved.get("calculation_id") != policy_id:
                raise ValueError("cache identity mismatch")
            results[code] = saved
        except (OSError, ValueError, TypeError, KeyError):
            pending[code] = item
    if pending:
        node = shutil.which("node")
        if not node:
            raise RuntimeError("shared chart scorer requires Node")
        response = subprocess.run(
            [node, "--experimental-strip-types", str(ROOT / "scripts/compute_chart_factors.mjs")],
            input=_json(pending), text=True, encoding="utf-8", capture_output=True,
            cwd=ROOT, timeout=180, check=False,
        )
        if response.returncode:
            raise RuntimeError(f"shared chart batch failed (exit {response.returncode})")
        computed = json.loads(response.stdout)
        if set(computed) != set(pending):
            raise RuntimeError("shared chart batch membership mismatch")
        cache.mkdir(parents=True, exist_ok=True)
        for code, result in computed.items():
            identity, input_id = identities[code]
            saved = {**result, "input_id": input_id, "calculation_id": policy_id,
                     "score_model_version": SCORE_MODEL_VERSION}
            if saved.get("status") not in {"ok", "invalid", "insufficient"}:
                raise RuntimeError("invalid shared chart batch result")
            temporary = cache / f"{identity}.{os.getpid()}.tmp"
            temporary.write_text(_json({"result": saved, "sha256": hashlib.sha256(_json(saved).encode()).hexdigest()}), encoding="utf-8")
            temporary.replace(cache / f"{identity}.json")
            results[code] = saved
    return results


def has_chart_factors(row: Any, *, as_of: str | None = None) -> bool:
    get = row.get if isinstance(row, dict) else lambda key: getattr(row, key, None)
    evidence = get("chart_factor_evidence")
    return bool(
        get("score_model_version") == SCORE_MODEL_VERSION
        and isinstance(evidence, dict) and evidence.get("status") == "ok"
        and evidence.get("calculation_id") == scoring_identity()
        and evidence.get("input_id") and evidence.get("asOf")
        and (as_of is None or str(evidence.get("asOf")).replace("-", "") == as_of.replace("-", ""))
        and all(not isinstance(get(key), bool) and isinstance(get(key), (float, int)) and math.isfinite(get(key))
                and 0 <= get(key) <= 100 for key in ("chart_type_score", "trend_structure_score"))
        and all(isinstance(evidence.get(source), (float, int))
                and abs(get(key) - evidence[source]) <= 0.0001
                for key, source in (("chart_type_score", "chartScore"), ("trend_structure_score", "trendScore")))
    )


def factor_metadata(result: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in result.items() if key != "evidence"}
