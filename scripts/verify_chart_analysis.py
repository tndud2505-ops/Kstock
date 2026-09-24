"""Validate saved search observations against their immutable chart/detail inputs."""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

from scripts.precompute_public_chart_analysis import project_chart_facts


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
    require(index.get("score_effect") == "none", "public analysis cannot gain score authority")
    codes = {row["code"] for row in scan["rows"]}
    histories = None
    if index.get("search_history_payload"):
        import gzip
        import base64
        histories = json.loads(gzip.decompress(base64.b64decode(index["search_history_payload"])))
        require(set(histories).issubset(codes), "history membership mismatch")
    require(set(index["rows"]) == codes, "scanner membership mismatch")
    manifest_path = data_root / "manifest.json"
    if manifest_path.is_file():
        manifest = read(manifest_path)
        if manifest.get("chart_analysis") is not None:
            expected_details = [item["detail"] for item in index["rows"].values() if item.get("detail")]
            require(manifest["chart_analysis"].get("details") == expected_details, "immutable detail inventory mismatch")
    checked = unavailable = observations = 0
    for row in scan["rows"]:
        code = row["code"]
        saved = index["rows"][code]
        require(saved["code"] == code, f"{code}: code mismatch")
        source_chart_path = data_root / "stocks" / f"{code}-chart.json"
        candles_for_facts = read(source_chart_path).get("candles") if saved.get("detail") and source_chart_path.is_file() else None
        require(saved["facts"] == project_chart_facts(row, candles_for_facts), f"{code}: shared facts mismatch")
        require(set(saved["windows"]) == {"60", "120", "240"}, f"{code}: windows missing")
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
        require(detail["score_effect"] == "none", f"{code}: detail score authority")
        chart_path = data_root / "stocks" / f"{code}-chart.json"
        chart_hash = digest(chart_path)
        require(chart_hash == saved["chart_sha256"] == detail["chart_sha256"], f"{code}: chart input hash mismatch")
        input_id = hashlib.sha256(f"{index['logic_sha256']}:{chart_hash}".encode()).hexdigest()
        require(input_id == detail["input_id"] == saved["input_id"], f"{code}: calculation identity mismatch")
        chart = read(chart_path)
        candles = chart["candles"]
        by_date = {bar["date"]: bar for bar in candles}
        dates = list(by_date)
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
    return {"ok": True, "rows": len(codes), "details": checked, "unavailable": unavailable, "observations": observations}
