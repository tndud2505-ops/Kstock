"""Precompute the public chart read model from already-exported, real inputs.

Called inside the existing export transaction, before sealing/promotion. This is
not a scheduler and cannot change the scanner, scores, profile or trading state.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from itertools import chain
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
# One node run covers the whole universe. The 2-vCPU host is shared with the
# chart strategy worker and other services, so 180 seconds was exceeded on
# 2026-10-28 without any data error; the stage timeout remains the outer bound.
WHOLE_UNIVERSE_NODE_TIMEOUT_SECONDS = 900
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from shared.analysis.chart_setups import evaluate_chart_setups
from scripts.public_search_history import build_search_history
from scripts.market_data_lifecycle import latest_completed_session_date, public_market_calendar, KST
from shared.analysis.chart_factors import completed_candles, compute_chart_factor_batch, SOURCE_PATHS

FACT_NUMBERS = (
    "current_price", "ma5", "ma20", "ma60", "ma120", "slope20", "slope60",
    "ma20_slope", "ma60_slope", "gap20", "gap60", "atr", "pullback20",
    "rebound20", "vol_ratio", "box_upper", "box_lower", "box_width_pct",
    "breakout_proximity_pct",
)


def project_chart_facts(row: dict[str, Any], candles: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    def number(key: str) -> float | int | None:
        value = row.get(key)
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None
    source = {key: number(key) for key in FACT_NUMBERS}
    source.update(ma_status=row.get("ma_status"), atr_definition=row.get("atr_definition"),
                  primary_chart_state=row.get("primary_chart_state") or row.get("pattern_name") or "NONE")
    ma_status = str(source["ma_status"] or "")
    ma_status_source = "scanner" if ma_status else "unavailable"
    if not ma_status and candles:
        # The public scanner historically omitted this field. Use the SAME
        # 120-bar MA computation as the scanner, not an inferred legacy label.
        import pandas as pd
        from shared.analysis.price_features import compute_ma_status
        ma_status = compute_ma_status(pd.DataFrame(candles), current_price=source["current_price"])
        ma_status_source = "shared_compute_ma_status_from_published_candles"
    numeric = lambda key: source[key] if source[key] is not None else float("nan")
    matches = evaluate_chart_setups(
        ma_status=ma_status, cur=numeric("current_price"),
        ma5=source["ma5"], ma20=source["ma20"], ma60=source["ma60"],
        slope20=numeric("slope20"), slope60=numeric("slope60"),
        gap_ma20_pct=numeric("gap20"), gap_ma60_pct=numeric("gap60"), atr=numeric("atr"),
        pullback_from_20d_high_pct=numeric("pullback20"),
        rebound_from_20d_low_pct=numeric("rebound20"), vol_ratio_5_20=numeric("vol_ratio"),
    )
    complete = ma_status in {"BULLISH", "MIXED"} and all(source[key] is not None for key in
                   ("current_price", "slope20", "slope60", "gap20", "gap60", "atr", "pullback20", "rebound20"))
    return {
        "source": source, "status": "ok" if complete else "insufficient",
        "ma_status": ma_status or None, "ma_status_source": ma_status_source,
        "setups": list(matches), "legacy_primary": source["primary_chart_state"],
        "legacy_projection_matches": (matches[0] if matches else "NONE") == source["primary_chart_state"],
        "cautions": [name for name, yes in (
            ("EXTENDED", (source["gap20"] or 0) > 10 or (source["gap60"] or 0) > 18),
            ("VOLUME_EXPANSION", (source["vol_ratio"] or 0) >= 1.5),
            ("VOLATILITY_EXPANSION", (source["atr"] or 0) >= 3.5),
        ) if yes],
    }


def comparison_session_date(scanned_at: str | None) -> str | None:
    if not scanned_at:
        return None
    try:
        instant = datetime.fromisoformat(scanned_at.replace("Z", "+00:00"))
        if instant.tzinfo is None:
            instant = instant.replace(tzinfo=KST)
        return latest_completed_session_date(instant)
    except (ValueError, TypeError):
        return None


def precompute_chart_analysis(data_root: Path, *, previous_root: Path | None = None,
                              accepted_codes: list[str] | None = None, daily_cache_root: Path | None = None) -> dict[str, Any]:
    data_root = data_root.resolve()
    scan = json.loads((data_root / "scan-snapshot.json").read_text(encoding="utf-8-sig"))
    rows = scan.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Chart analysis requires a non-empty scanner snapshot")
    if accepted_codes is None:
        manifest_path = data_root / "manifest.json"
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
            accepted_codes = [item["code"] for item in manifest.get("stock_exports", [])]
        else:
            accepted_codes = [row["code"] for row in rows if (data_root / "stocks" / f"{row['code']}-chart.json").is_file()]
    sources = [ROOT / "public-web/src/features/chartPatterns/classicPatterns.ts",
               ROOT / "scripts/precompute_public_chart_analysis.mjs",
               ROOT / "public-web/src/features/chartPatterns/comparisonScoring.ts",
               ROOT / "public-web/src/features/chartPatterns/comparisonPresentation.ts",
               ROOT / "public-web/src/features/chartPatterns/evidenceRegistry.ts",
               ROOT / "ui-shared/types/chartComparison.ts",
               ROOT / "scripts/market_data_lifecycle.py",
               ROOT / "shared/analysis/chart_setups.py", ROOT / "shared/analysis/price_features.py", ROOT / "scripts/public_search_history.py", Path(__file__)]
    identity = hashlib.sha256()
    sources.extend(ROOT / name for name in SOURCE_PATHS)
    sources.extend(ROOT / name for name in ("ui-shared/components/rsiSearchHistory.ts", "ui-shared/components/chartIndicators.ts"))
    for path in sources:
        identity.update(path.read_bytes())
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Node is required by the existing public data factory")
    facts = {}
    histories = {}
    factor_sources = {}
    completed = comparison_session_date(scan.get("snapshot", {}).get("scanned_at"))
    accepted = set(accepted_codes)
    for row in rows:
        candles = None
        chart = None
        if row["code"] in accepted:
            try:
                chart = json.loads((data_root / "stocks" / f"{row['code']}-chart.json").read_text(encoding="utf-8-sig"))
                candles = chart.get("candles") if chart.get("code") == row["code"] else None
            except (OSError, ValueError, AttributeError):
                pass  # Node records the individual stock's unavailable state.
        facts[row["code"]] = project_chart_facts(row, candles)
        if chart and chart.get("code") == row["code"]:
            # Retain the scorer's canonical input, not every stock's full warmup
            # object graph. Search history below still uses the original chart
            # and full daily-cache ATR seed. The normalized score input/cache ID
            # is identical to normalization inside compute_chart_factor_batch.
            if completed:
                try:
                    factor_sources[row["code"]] = completed_candles(
                        chain(chart.get("indicator_history") or [], candles or []), completed)
                except (ValueError, TypeError, AttributeError):
                    factor_sources[row["code"]] = []
            try:
                scanner_date = str(scan.get("snapshot", {}).get("scanned_at") or "")[:10].replace("-", "")
                histories[row["code"]] = build_search_history(chart, facts[row["code"]]["source"], daily_cache=(daily_cache_root or ROOT / "cache/daily") / f"{row['code']}.pkl", scanner_date=scanner_date or None)
            except (ValueError, KeyError, TypeError, OSError):
                histories[row["code"]] = {"dates": [], "columns": {}}
    comparisons = compute_chart_factor_batch(factor_sources, as_of=completed) if completed else {}
    factor_sources.clear()
    payload = {"data_root": str(data_root), "previous_root": str(previous_root.resolve()) if previous_root else None,
               "accepted_codes": accepted_codes, "logic_sha256": identity.hexdigest(),
               "facts": facts, "histories": histories, "comparisons": comparisons,
               "comparison_as_of": completed, "market_calendar": public_market_calendar(datetime.now(KST))}
    # Avoid keeping the Python graph, a complete JSON string, encoded pipe input
    # and Node's parsed copy alive together under the shared service memory cap.
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as handoff:
        json.dump(payload, handoff, allow_nan=False)
        handoff.seek(0)
        del payload, facts, histories, comparisons
        result = subprocess.run(
            [node, "--experimental-strip-types", str(ROOT / "scripts/precompute_public_chart_analysis.mjs")],
            stdin=handoff, text=True, encoding="utf-8",
            capture_output=True, timeout=WHOLE_UNIVERSE_NODE_TIMEOUT_SECONDS, cwd=ROOT, check=False,
        )
    if result.returncode:
        raise RuntimeError(f"Chart analysis failed (exit {result.returncode}): {result.stderr[-3000:]}")
    return json.loads(result.stdout)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--previous-root", type=Path)
    parser.add_argument("--daily-cache-root", type=Path, help="Canonical daily-cache copy from the same public export source")
    parser.add_argument("--attach-manifest", action="store_true", help="Attach artifacts to an existing staged bundle; preserve original source dates and scores")
    args = parser.parse_args()
    result = precompute_chart_analysis(args.data_root, previous_root=args.previous_root, daily_cache_root=args.daily_cache_root)
    if args.attach_manifest:
        path = args.data_root / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8-sig"))
        manifest["chart_analysis"] = result
        manifest["artifact_hashes"]["data/chart-analysis.json"] = result["descriptor"]
        if result.get("search_history"):
            manifest["artifact_hashes"][result["search_history"]["path"]] = result["search_history"]
        temporary = path.with_suffix(".chart-analysis.tmp")
        temporary.write_text(json.dumps(manifest, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        temporary.replace(path)
    print(json.dumps({"descriptor": result["descriptor"], "receipt": result["receipt"], "detail_count": len(result["details"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
