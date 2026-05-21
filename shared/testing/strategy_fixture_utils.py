from __future__ import annotations

import json
import pickle
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class StrategyFixtureSpec:
    code: str
    name: str
    group_key: str
    start_date: str
    end_date: str
    rs_score: float = 60.0


def load_fixture_config(path: str | Path) -> list[StrategyFixtureSpec]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    fixtures = payload.get("fixtures") or []
    return [
        StrategyFixtureSpec(
            code=str(item["code"]).strip(),
            name=str(item.get("name") or item["code"]).strip(),
            group_key=str(item.get("group_key") or "fixture").strip(),
            start_date=str(item["start_date"]).strip(),
            end_date=str(item["end_date"]).strip(),
            rs_score=float(item.get("rs_score", 60.0) or 60.0),
        )
        for item in fixtures
    ]


def normalize_daily_df(raw: Any) -> pd.DataFrame:
    if raw is None:
        return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])
    if not isinstance(raw, pd.DataFrame):
        raw = pd.DataFrame(raw)

    if len(raw) == 0:
        return pd.DataFrame(columns=["date", "open", "high", "low", "close", "volume"])

    df = raw.copy()
    rename_map = {}
    alias_groups = {
        "date": ["일자", "날짜", "date", "Date"],
        "open": ["시가", "open", "Open"],
        "high": ["고가", "high", "High"],
        "low": ["저가", "low", "Low"],
        "close": ["현재가", "종가", "close", "Close"],
        "volume": ["거래량", "volume", "Volume"],
    }
    for canonical, aliases in alias_groups.items():
        found = next((column for column in aliases if column in df.columns), None)
        if found and found != canonical:
            rename_map[found] = canonical
    if rename_map:
        df = df.rename(columns=rename_map)

    columns = ["date", "open", "high", "low", "close", "volume"]
    for column in columns:
        if column not in df.columns:
            df[column] = None

    df["date"] = df["date"].astype(str).str.strip()
    for column in ["open", "high", "low", "close", "volume"]:
        df[column] = pd.to_numeric(
            df[column]
            .astype(str)
            .str.replace(",", "", regex=False)
            .str.replace("+", "", regex=False)
            .str.replace(" ", "", regex=False),
            errors="coerce",
        ).abs()

    df = (
        df[columns]
        .dropna(subset=["date", "close"])
        .drop_duplicates(subset=["date"], keep="last")
        .sort_values("date")
        .reset_index(drop=True)
    )
    return df


def trim_daily_df(df: pd.DataFrame, *, start_date: str, end_date: str) -> pd.DataFrame:
    if len(df) == 0:
        return df.copy()
    mask = (df["date"] >= str(start_date)) & (df["date"] <= str(end_date))
    return df.loc[mask, ["date", "open", "high", "low", "close", "volume"]].reset_index(drop=True)


def load_fixture_df(path: str | Path) -> pd.DataFrame:
    with Path(path).open("rb") as fh:
        raw = pickle.load(fh)
    return normalize_daily_df(raw)


def build_fixture_set(
    *,
    config: list[StrategyFixtureSpec],
    source_dir: str | Path,
    output_dir: str | Path,
) -> dict[str, Any]:
    source_root = Path(source_dir)
    output_root = Path(output_dir)
    output_root.mkdir(parents=True, exist_ok=True)

    manifest_rows: list[dict[str, Any]] = []
    for spec in config:
        source_path = source_root / f"{spec.code}.pkl"
        if not source_path.exists():
            raise FileNotFoundError(f"Missing source cache: {source_path}")

        df = load_fixture_df(source_path)
        trimmed = trim_daily_df(df, start_date=spec.start_date, end_date=spec.end_date)
        if len(trimmed) == 0:
            raise ValueError(f"Trimmed fixture is empty for {spec.code}")

        filename = f"{spec.code}.pkl"
        fixture_path = output_root / filename
        with fixture_path.open("wb") as fh:
            pickle.dump(trimmed, fh)

        manifest_rows.append(
            {
                "code": spec.code,
                "name": spec.name,
                "group_key": spec.group_key,
                "start_date": spec.start_date,
                "end_date": spec.end_date,
                "rs_score": spec.rs_score,
                "row_count": int(len(trimmed)),
                "filename": filename,
            }
        )

    manifest = {"fixtures": manifest_rows}
    (output_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
