"""Backfill a staged public bundle from trusted local daily cache, without changing displayed bars.

Only use on a staging copy. Existing scanner dates, scores and visible candles
remain intact. Nonmatching cache histories are reported and left unmodified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.public_chart_history import INDICATOR_HISTORY_BARS
from scripts.precompute_public_chart_analysis import precompute_chart_analysis

OHLCV = ("open", "high", "low", "close", "volume")


def aligned_history(candles: list[dict], cached: list[dict]) -> list[dict]:
    published = {bar["date"]: bar for bar in candles}
    # Latest sessions may have been captured intraday in either snapshot. They
    # are never copied into history; compare the settled overlap before them.
    latest = min(candles[-1]["date"], cached[-1]["date"])
    overlap = [bar for bar in cached if bar["date"] in published and bar["date"] < latest]
    if not overlap:
        raise ValueError("no overlapping source dates")
    for bar in overlap:
        if any(float(bar[key]) != float(published[bar["date"]][key]) for key in OHLCV):
            raise ValueError(f"OHLCV mismatch at {bar['date']}")
    # The first visible bar must be present: no unverified gap at the join.
    if candles[0]["date"] not in {bar["date"] for bar in overlap}:
        raise ValueError("cache does not cover the history/visible boundary")
    return [bar for bar in cached if bar["date"] < candles[0]["date"]][-INDICATOR_HISTORY_BARS:]


def backfill(data_root: Path, cache_root: Path) -> dict:
    import pandas as pd
    from scripts.verify_public_data_quality import _validate_chart, _parse_timestamp
    manifest_path = data_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    scan = json.loads((data_root / "scan-snapshot.json").read_text(encoding="utf-8-sig"))
    scanner_date = _parse_timestamp(scan["snapshot"]["scanned_at"], "scanner").date()
    report = {"updated": [], "warnings": []}
    for entry in manifest["stock_exports"]:
        code = entry["code"]
        path = data_root / "stocks" / f"{code}-chart.json"
        cache = cache_root / f"{code}.pkl"
        try:
            chart = json.loads(path.read_text(encoding="utf-8-sig"))
            # Local pickle sources must be operator-owned; never unpickle downloaded content.
            frame = pd.read_pickle(cache)
            records = [{"date": str(row["date"]), **{key: float(row[key]) for key in OHLCV}}
                       for row in frame.to_dict("records")]
            history = aligned_history(chart["candles"], records)
            if not history:
                raise ValueError("no earlier daily candles available")
            updated = {**chart, "indicator_history": history}
            temporary = path.with_suffix(".history.tmp")
            temporary.write_text(json.dumps(updated, ensure_ascii=False, allow_nan=False), encoding="utf-8")
            try:
                _validate_chart(temporary, code, scanner_date, int(chart["period"]))
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
            content = path.read_bytes()
            entry["chart_bytes"] = len(content)
            entry["chart_sha256"] = hashlib.sha256(content).hexdigest()
            report["updated"].append({"code": code, "history_bars": len(history), "first": history[0]["date"], "last": history[-1]["date"]})
        except (OSError, ValueError, KeyError, TypeError) as exc:
            report["warnings"].append({"code": code, "reason": str(exc)})
    analysis = precompute_chart_analysis(data_root)
    from scripts.precompute_public_period_patterns import attach_period_patterns
    period = attach_period_patterns(data_root, manifest.get("chart_history", {}))
    analysis["descriptor"] = period["descriptor"]
    analysis["period_patterns"] = period["receipt"]
    manifest["chart_analysis"] = analysis
    manifest["artifact_hashes"]["data/chart-analysis.json"] = analysis["descriptor"]
    manifest["indicator_history"] = {"available_count": len(report["updated"]),
                                     "unavailable_codes": [item["code"] for item in report["warnings"]]}
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--cache-root", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    result = backfill(args.data_root, args.cache_root)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"updated": len(result["updated"]), "warnings": len(result["warnings"]), "report": str(args.report)}))
