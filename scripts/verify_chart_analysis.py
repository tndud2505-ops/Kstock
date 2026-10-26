"""Validate saved search observations against their immutable chart/detail inputs."""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

from scripts.precompute_public_chart_analysis import project_chart_facts, comparison_session_date
from scripts.public_search_artifact import read_search_histories


def validate_chart_analysis(data_root: Path) -> dict[str, Any]:
    def require(ok: bool, message: str) -> None:
        if not ok:
            raise ValueError(f"chart analysis: {message}")
    def read(path: Path) -> Any:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    def digest(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    index = read(data_root / "chart-analysis.json")
    scan = read(data_root / "scan-snapshot.json")
    require(index.get("scanner_sha256") == digest(data_root / "scan-snapshot.json"), "scanner input hash mismatch")
    require(index.get("scanner_as_of") == scan.get("snapshot", {}).get("scanned_at"), "scanner as-of mismatch")
    require(index.get("score_effect") in {"none", "public_comparison_only"}, "public analysis cannot gain score authority")
    if index.get("score_effect") == "public_comparison_only":
        require(index.get("comparison_as_of") == comparison_session_date(index["scanner_as_of"]), "completed session mismatch")
    codes = {row["code"] for row in scan["rows"]}
    histories = read_search_histories(data_root, index)
    if histories is not None:
        require(set(histories).issubset(codes), "history membership mismatch")
    require(set(index["rows"]) == codes, "scanner membership mismatch")
    manifest_path = data_root / "manifest.json"
    if manifest_path.is_file():
        manifest = read(manifest_path)
        if manifest.get("chart_analysis") is not None:
            if index.get("search_history_artifact"):
                history_descriptor = index["search_history_artifact"]
                require(manifest["chart_analysis"].get("search_history") == history_descriptor, "search history descriptors disagree")
                require(manifest.get("artifact_hashes", {}).get(history_descriptor["path"]) == history_descriptor, "search history missing from manifest inventory")
            expected_details = [item["detail"] for item in index["rows"].values() if item.get("detail")]
            require(manifest["chart_analysis"].get("details") == expected_details, "immutable detail inventory mismatch")
    if manifest_path.is_file() and manifest.get("chart_analysis", {}).get("period_patterns") is not None:
        from scripts.precompute_public_period_patterns import attach_period_patterns
        attach_period_patterns(data_root, manifest.get("chart_history", {}), verify=True)
    checked = unavailable = observations = 0
    comparison_cases: dict[str, dict[str, Any]] = {}
    comparison_geometry = 0
    for row in scan["rows"]:
        code = row["code"]
        saved = index["rows"][code]
        require(saved["code"] == code, f"{code}: code mismatch")
        source_chart_path = data_root / "stocks" / f"{code}-chart.json"
        candles_for_facts = read(source_chart_path).get("candles") if saved.get("detail") and source_chart_path.is_file() else None
        require(saved["facts"] == project_chart_facts(row, candles_for_facts), f"{code}: shared facts mismatch")
        require(set(saved["windows"]) == {"60", "120", "240"}, f"{code}: windows missing")
        periods = saved.get("period_patterns")
        if periods is not None:
            require(isinstance(periods, dict) and set(periods) == {"week", "month"}, f"{code}: period intervals invalid")
            history = manifest.get("chart_history", {}).get("stocks", {}).get(code) if manifest_path.is_file() else None
            source_hash = history["sha256"] if history else saved.get("chart_sha256")
            for interval, summary in periods.items():
                require(summary.get("status") in {"ok", "insufficient", "invalid"} and isinstance(summary.get("matches"), list), f"{code}: period status invalid")
                if summary["status"] == "invalid":
                    require(not summary["matches"] and summary.get("reason"), f"{code}: period unavailable without reason")
                    continue
                require(saved.get("period_source_sha256") == source_hash, f"{code}: period input mismatch")
                require(not any(key in summary for key in ("chartScore", "score", "scoreContribution")), f"{code}: period score authority")
                require(summary["status"] == "ok" or not summary["matches"], f"{code}: insufficient period has matches")
                seen = set()
                for match in summary["matches"]:
                    require(match.get("stage") in {"structure", "forming", "confirmed", "invalidated"} and match.get("direction") in {"up", "down", "neutral"}, f"{code}: period match invalid")
                    require(match["kind"] not in seen and 0 <= match["barsAgo"] < 20, f"{code}: period duplicate/age invalid")
                    require(match["knownAt"] <= match["eventDate"] <= match["asOf"] == summary["asOf"], f"{code}: period look-ahead")
                    seen.add(match["kind"])
        descriptor = saved.get("detail")
        if descriptor is None:
            require(all(item["status"] == "invalid" and not item["matches"] and item["reason"] for item in saved["windows"].values()), f"{code}: unavailable result is not explicit")
            unavailable += 1
            continue
        path = str(descriptor.get("path", ""))
        require(bool(re.fullmatch(rf"data/chart-analysis/{code}-[a-f0-9]{{64}}\.json", path)), f"{code}: unsafe detail path")
        detail_path = data_root / path.removeprefix("data/")
        require(detail_path.is_file(), f"{code}: detail missing")
        detail_hash = digest(detail_path)
        require(detail_hash == descriptor["sha256"] and detail_path.stat().st_size == descriptor["bytes"], f"{code}: detail seal mismatch")
        require(detail_path.name == f"{code}-{detail_hash}.json", f"{code}: immutable path mismatch")
        detail = read(detail_path)
        require(detail["code"] == code and detail["facts"] == saved["facts"], f"{code}: detail facts mismatch")
        if histories is not None:
            history = histories.get(code)
            require(history == detail.get("search_history"), f"{code}: search/detail history mismatch")
            require(isinstance(history, dict), f"{code}: missing explicit history")
            dates = history.get("dates", [])
            require(len(dates) <= 22 and dates == sorted(set(dates)), f"{code}: invalid history dates")
            require(all(len(values) == len(dates) and all(v is None or isinstance(v, (int, float)) and math.isfinite(v) for v in values) for values in history.get("columns", {}).values()), f"{code}: invalid history values")
        require(detail["score_effect"] == index["score_effect"], f"{code}: detail score authority")
        chart_path = data_root / "stocks" / f"{code}-chart.json"
        chart_hash = digest(chart_path)
        require(chart_hash == saved["chart_sha256"] == detail["chart_sha256"], f"{code}: chart input hash mismatch")
        identity_source = f"{index['logic_sha256']}:{chart_hash}"
        if index["score_effect"] == "public_comparison_only":
            identity_source += f":{index['scanner_as_of']}:{index['comparison_as_of']}"
            comparison = detail.get("comparison")
            summary = {**comparison, "evidence": [{k: v for k, v in e.items() if k != "geometry"} for e in comparison.get("evidence", [])]} if isinstance(comparison, dict) else None
            require(isinstance(comparison, dict) and summary == saved.get("comparison"), f"{code}: comparison/detail drift")
            require(comparison.get("score_effect") == "public_comparison_only" and comparison.get("window") == 120, f"{code}: comparison authority/window")
            require(comparison.get("status") in {"ok", "insufficient", "invalid"}, f"{code}: comparison availability")
            require(all(comparison.get(k) is None or isinstance(comparison[k], (int, float)) and math.isfinite(comparison[k]) and 0 <= comparison[k] <= 100 for k in ("chartScore", "trendScore")), f"{code}: comparison score range")
            if comparison["status"] != "ok":
                require(comparison.get("chartScore") is None and comparison.get("trendScore") is None, f"{code}: unavailable comparison has scores")
            else:
                require(str(comparison.get("asOf", "")).replace("-", "")[:8] == comparison_session_date(index["scanner_as_of"]), f"{code}: comparison as-of drift")
            for evidence in comparison.get("evidence", []):
                require(evidence["knownAt"] <= evidence["signalDate"] <= comparison["asOf"], f"{code}: comparison lookahead")
                require(evidence["phase"] not in {"failed", "reached", "expired"} or evidence["contribution"] == 0, f"{code}: terminal contribution")
        input_id = hashlib.sha256(identity_source.encode()).hexdigest()
        require(input_id == detail["input_id"] == saved["input_id"], f"{code}: calculation identity mismatch")
        chart = read(chart_path)
        candles = chart["candles"]
        by_date = {bar["date"]: bar for bar in candles}
        dates = list(by_date)
        comparison = detail.get("comparison", {})
        for evidence in comparison.get("evidence", []):
            shape = evidence.get("geometry")
            if shape is not None:
                for point in shape["points"] + shape["trace"] + ([shape["breakout"]] if shape.get("breakout") else []):
                    bar = by_date.get(point["date"])
                    require(bar is not None and any(isinstance(bar.get(key), (int, float)) and math.isclose(point["price"], bar[key], rel_tol=1e-10, abs_tol=1e-8) for key in ("high", "low", "close")), f"{code}: invented comparison coordinate")
                for guide in shape["guides"]:
                    require(all(point["date"] in by_date and math.isfinite(point["price"]) and point["price"] > 0 for point in (guide["from"], guide["to"])), f"{code}: invalid comparison boundary")
                comparison_geometry += 1
            if evidence["bucket"] == "pattern":
                key = f"{evidence['kind']}:{evidence['phase']}"
                case = comparison_cases.setdefault(key, {"count": 0, "code": code, "id": evidence["id"], "score": evidence["score"]})
                case["count"] += 1
                if evidence["contribution"] is not None:
                    expected = evidence["direction"] * evidence["freshness"] * evidence["quality"] * (evidence["stagePoints"] + evidence["volumeBonus"])
                    require(math.isclose(expected, evidence["contribution"], abs_tol=1e-8), f"{code}: pattern contribution arithmetic")
        for key, buckets in (("chartScore", ("pattern",)), ("trendScore", ("direction", "reaction"))):
            if comparison.get(key) is None:
                continue
            total = 50.0
            for bucket in buckets:
                values = [e["contribution"] for e in comparison.get("evidence", []) if e["bucket"] == bucket and e["contribution"] is not None]
                total += max([0, *values]) + min([0, *values])
            require(math.isclose(comparison[key], min(100, max(0, total)), abs_tol=1e-8), f"{code}: comparison max-only aggregation")
        for window, summary in saved["windows"].items():
            full = detail["windows"][window]
            require(all(summary[key] == full[key] for key in ("status", "reason", "bars", "asOf")), f"{code}/{window}: summary metadata drift")
            require(full["source_bars"] == min(len(candles), int(window)), f"{code}/{window}: source period drift")
            require(bool(re.fullmatch(r"[a-f0-9]{64}", full["ohlcv_sha256"])), f"{code}/{window}: input identity missing")
            if full["status"] != "invalid":
                require(full["asOf"] == (candles[-1]["date"] if candles else None), f"{code}/{window}: as-of drift")
            expected = [{key: item[key] for key in (
                "id", "eventId", "kind", "stage", "direction", "asOf", "startDate", "knownAt", "eventDate",
                "barsAgo", "breakoutDate", "volumeRatio",
            )} for item in full["matches"] if item["barsAgo"] < 20]
            require(summary["matches"] == expected, f"{code}/{window}: search/detail observation drift")
            for item in full["matches"]:
                require(item["knownAt"] in by_date and item["eventDate"] in by_date, f"{code}: event date outside input")
                require(dates.index(item["eventDate"]) >= dates.index(item["knownAt"]), f"{code}: look-ahead event")
                require(item["barsAgo"] == len(dates) - 1 - dates.index(item["eventDate"]), f"{code}: event age mismatch")
                for point in item["points"] + item["trace"]:
                    bar = by_date.get(point["date"])
                    require(bar is not None and any(isinstance(bar.get(key), (int, float)) and math.isclose(point["price"], bar[key], rel_tol=1e-10, abs_tol=1e-8) for key in ("high", "low", "close")), f"{code}: invented observation coordinate")
                for guide in item["guides"]:
                    require(all(point["date"] in by_date and math.isfinite(point["price"]) and point["price"] > 0 for point in (guide["from"], guide["to"])), f"{code}: invalid boundary coordinate")
            observations += len(summary["matches"])
        checked += 1
    return {"ok": True, "rows": len(codes), "details": checked, "unavailable": unavailable, "observations": observations,
            "comparison_geometry": comparison_geometry, "comparison_cases": comparison_cases}
