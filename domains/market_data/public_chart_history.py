"""Isolated public chart history. Never read by a trading/scoring consumer."""
from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
import re
import uuid
import zlib
from datetime import date, datetime
from pathlib import Path

FIELDS = ("open", "high", "low", "close", "volume")
WARMUP = 300
SCHEMA = 1


def date_key(value: object) -> str:
    text = str(value).replace("-", "")[:8]
    datetime.strptime(text, "%Y%m%d")
    return text


def five_year_start(end: str) -> str:
    day = datetime.strptime(date_key(end), "%Y%m%d").date()
    try:
        return day.replace(year=day.year - 5).strftime("%Y%m%d")
    except ValueError:
        return date(day.year - 5, 2, 28).strftime("%Y%m%d")


def normalize(rows: list[dict]) -> list[dict]:
    result = {}
    for raw in rows:
        day = date_key(raw["date"])
        row = {"date": day}
        for field in FIELDS:
            value = float(raw[field])
            if not math.isfinite(value) or value < 0 or (field != "volume" and value <= 0):
                raise ValueError("invalid OHLCV")
            row[field] = value
        if row["high"] < max(row["open"], row["close"], row["low"]) or row["low"] > min(row["open"], row["close"]):
            raise ValueError("invalid high/low")
        if day in result and result[day] != row:
            raise ValueError("conflicting duplicate session")
        result[day] = row
    return [result[day] for day in sorted(result)]


def merge_history(old: list[dict], recent: list[dict]) -> list[dict]:
    old, recent = normalize(old), normalize(recent)
    if not old:
        return recent
    by_date = {r["date"]: r for r in old}
    overlap = [r for r in recent if r["date"] in by_date]
    if not overlap:
        raise ValueError("history has no verified overlap")
    # Ignore only the most recent old session, which may have been provisional.
    for row in overlap:
        if row["date"] < old[-1]["date"] and row != by_date[row["date"]]:
            raise ValueError("adjusted-price history needs repair")
    by_date.update({r["date"]: r for r in recent})
    return [by_date[day] for day in sorted(by_date)]


def retain(rows: list[dict], end: str) -> list[dict]:
    rows = [r for r in normalize(rows) if r["date"] <= date_key(end)]
    start = five_year_start(end)
    before = [r for r in rows if r["date"] < start][-WARMUP:]
    return before + [r for r in rows if r["date"] >= start]


def history_path(root: Path, code: str) -> Path:
    if not re.fullmatch(r"\d{6}", code):
        raise ValueError("invalid stock identity")
    return root / f"{code}.json.gz"


def read_history(root: Path, code: str) -> dict:
    path = history_path(root, code)
    if path.is_symlink():
        raise ValueError("history must be a regular owned file")
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            payload = json.load(stream)
    except zlib.error:
        raise ValueError("damaged compressed history") from None
    if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA or payload.get("code") != code or payload.get("complete") is not True:
        raise ValueError("invalid history identity")
    payload["rows"] = normalize(payload["rows"])
    if not payload["rows"] or payload["rows"][-1]["date"] != payload.get("as_of"):
        raise ValueError("invalid history date")
    if not payload.get("provider_exhausted") and len([r for r in payload["rows"] if r["date"] < five_year_start(payload["as_of"])]) < WARMUP:
        raise ValueError("history prefix coverage is incomplete")
    return payload


def write_history(root: Path, code: str, rows: list[dict], *, exhausted: bool) -> dict:
    rows = normalize(rows)
    if not rows:
        raise ValueError("empty history")
    rows = retain(rows, rows[-1]["date"])
    payload = {"schema_version": SCHEMA, "code": code, "complete": True,
               "provider_exhausted": exhausted, "as_of": rows[-1]["date"], "rows": rows}
    content = gzip.compress(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode(), mtime=0)
    path = history_path(root, code)
    root.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError("history must not be a link")
    if path.exists() and path.read_bytes() == content:
        return payload
    temp = path.with_name(f".{code}.{uuid.uuid4().hex}.tmp")
    try:
        with temp.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return payload


def chart_payload(code: str, archived: dict, recent: dict) -> dict:
    recent_rows = normalize([*recent.get("indicator_history", []), *recent.get("candles", [])])
    if not recent_rows:
        raise ValueError("recent chart missing")
    end = recent_rows[-1]["date"]
    old = [r for r in archived["rows"] if r["date"] <= end]
    rows = retain(merge_history(old, recent_rows), end)
    start = five_year_start(end)
    # MAs use the real prefix; scoring/ATR and saved pattern windows are untouched.
    enriched = []
    for index, row in enumerate(rows):
        bar = dict(row)
        for n in (5, 20, 60, 120):
            bar[f"ma{n}"] = round(sum(r["close"] for r in rows[index-n+1:index+1]) / n, 2) if index + 1 >= n else None
        enriched.append(bar)
    visible = [r for r in enriched if r["date"] >= start]
    warmup = [r for r in enriched if r["date"] < start][-WARMUP:]
    if len(visible) <= len(recent.get("candles", [])):
        raise ValueError("no additional history available")
    return {"code": code, "schema_version": SCHEMA, "period": 1827, "static_fallback": True,
            "history_years": 5, "history_start": visible[0]["date"], "history_end": end,
            "candles": visible, "indicator_history": warmup}


def export_histories(data_root: Path, archive_root: Path, codes: list[str]) -> dict:
    """Quarantine optional history independently; leave every recent stock intact."""
    entries, warnings = {}, []
    output = data_root / "chart-history"
    output.mkdir(exist_ok=True)
    for code in codes:
        temp = output / f".{code}.tmp"
        try:
            archived = read_history(archive_root, code)
            recent = json.loads((data_root / "stocks" / f"{code}-chart.json").read_text(encoding="utf-8-sig"))
            payload = chart_payload(code, archived, recent)
            content = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
            digest = hashlib.sha256(content).hexdigest()
            name = f"{code}-{digest}.json"
            temp.write_bytes(content)
            temp.replace(output / name)
            entries[code] = {"path": f"data/chart-history/{name}", "sha256": digest, "bytes": len(content),
                             "start": payload["history_start"], "end": payload["history_end"],
                             "bars": len(payload["candles"])}
        except FileNotFoundError:
            warnings.append({"code": code, "reason": "history_pending"})
        except (ValueError, TypeError, KeyError, OSError, EOFError):
            warnings.append({"code": code, "reason": "history_quarantined"})
        finally:
            temp.unlink(missing_ok=True)
    return {"schema_version": SCHEMA, "years": 5, "stocks": entries, "warnings": warnings}


def validate_exported_histories(root: Path, manifest: dict) -> set[str]:
    history = manifest.get("chart_history")
    if history is None:
        return set()
    if history.get("schema_version") != SCHEMA or history.get("years") != 5:
        raise ValueError("invalid chart history manifest")
    accepted = {entry["code"] for entry in manifest["stock_exports"]}
    paths = set()
    for code, descriptor in history["stocks"].items():
        digest = descriptor.get("sha256", "")
        relative = f"chart-history/{code}-{digest}.json"
        if code not in accepted or not re.fullmatch(r"[a-f0-9]{64}", digest) or descriptor.get("path") != f"data/{relative}":
            raise ValueError("invalid chart history path or membership")
        path = root / relative
        if path.is_symlink() or path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError("invalid chart history file")
        content = path.read_bytes()
        if len(content) != descriptor["bytes"] or hashlib.sha256(content).hexdigest() != digest:
            raise ValueError("chart history integrity mismatch")
        payload = json.loads(content)
        rows = normalize(payload["candles"])
        if payload.get("code") != code or len(rows) != descriptor["bars"] or rows[0]["date"] != descriptor["start"] or rows[-1]["date"] != descriptor["end"]:
            raise ValueError("chart history coverage mismatch")
        recent = json.loads((root / "stocks" / f"{code}-chart.json").read_text(encoding="utf-8-sig"))
        if rows[-1]["date"] != date_key(recent["candles"][-1]["date"]):
            raise ValueError("chart history belongs to a different close")
        # Includes latest-session equality at publication, unlike provisional collection merges.
        by_date = {r["date"]: r for r in rows}
        if any(by_date.get(r["date"]) != r for r in normalize(recent["candles"])):
            raise ValueError("chart history differs from current chart")
        paths.add(relative)
    return paths
