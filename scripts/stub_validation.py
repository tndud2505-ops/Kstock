from __future__ import annotations

import argparse
import json
import os
import pickle
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

KST = timezone(timedelta(hours=9))
CACHE_DIR = ROOT / "cache"
DAILY_CACHE_DIR = CACHE_DIR / "stub" / "daily"
TARGETS = [
    CACHE_DIR / "latest_scan.json",
    CACHE_DIR / "watchlist.json",
    CACHE_DIR / "event_cache.json",
    CACHE_DIR / "orders.json",
    CACHE_DIR / "positions.json",
    CACHE_DIR / "autotrade_state.json",
    CACHE_DIR / "stub",
]

from domains.events.event_store_infra import EventStore
from domains.events.event_summary_domain import build_stock_event_payload
from domains.scan.market_data_collector_infra import MarketDataCollector
from domains.scan.scan_service_application import ScanService
from domains.rs.rs_service_application import RSService
from domains.recommendation.recommendation_service_application import RecommendationService
from domains.watchlist.watchlist_store_infra import WatchlistStore
from platform.persistence.snapshot_store import DEFAULT_SNAPSHOT_PATH, save_snapshot_json
from shared.config.presets import WEIGHT_PRESETS
from shared.models import RecommendationSnapshot, RecommendationWeights, SymbolMeta
from universe_kr_template import build_default_universe


def now_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def build_unique_universe() -> list[SymbolMeta]:
    seen: set[str] = set()
    out: list[SymbolMeta] = []
    for meta in build_default_universe():
        if meta.code in seen:
            continue
        seen.add(meta.code)
        out.append(meta)
    return out


def business_dates(count: int) -> list[pd.Timestamp]:
    end = pd.Timestamp(datetime.now(KST).date())
    return list(pd.bdate_range(end=end, periods=count))


def generate_daily_df(meta: SymbolMeta, index: int, periods: int = 180) -> pd.DataFrame:
    dates = business_dates(periods)
    base = 9000.0 + index * 73.0
    regime = index % 5
    closes: list[float] = []
    for i, _ in enumerate(dates):
        t = i / max(periods - 1, 1)
        wave = (index % 7 - 3) * 0.35
        if regime == 0:
            price = base * (0.88 + 0.32 * t) + (i % 9 - 4) * 18 + wave * i
        elif regime == 1:
            price = base * (1.18 - 0.24 * t) + (i % 7 - 3) * 14 + wave * i * 0.3
        elif regime == 2:
            breakout = 1.0 if i < int(periods * 0.72) else 1.08 + (i - int(periods * 0.72)) * 0.003
            price = base * breakout + (i % 5 - 2) * 10
        elif regime == 3:
            breakdown = 1.0 if i < int(periods * 0.74) else 0.92 - (i - int(periods * 0.74)) * 0.0025
            price = base * breakdown + (i % 6 - 3) * 12
        else:
            price = base * (0.98 + 0.08 * (0.5 - abs(t - 0.5))) + (i % 11 - 5) * 9
        closes.append(max(1200.0, round(price, 2)))

    rows: list[dict[str, Any]] = []
    prev_close = closes[0]
    for i, date in enumerate(dates):
        close = closes[i]
        open_px = round((prev_close * 0.997) + ((i % 5) - 2) * 8, 2)
        high = round(max(open_px, close) * 1.018, 2)
        low = round(min(open_px, close) * 0.982, 2)
        volume = int(150000 + index * 120 + (i % 13) * 7000 + abs(close - open_px) * 40)
        rows.append(
            {
                "date": date.strftime("%Y%m%d"),
                "open": max(1000.0, open_px),
                "high": max(high, close, open_px),
                "low": min(low, close, open_px),
                "close": close,
                "volume": max(1000, volume),
            }
        )
        prev_close = close
    return pd.DataFrame(rows)


class StubKiwoomClient:
    def __init__(self, universe: list[SymbolMeta], daily_by_code: dict[str, pd.DataFrame]) -> None:
        self._universe = universe
        self._daily_by_code = daily_by_code
        self._connected = 0
        self._account = "1234567890"
        self._account_password = "1234"
        self._meta_map = {
            meta.code: {
                "name": meta.name,
                "market": meta.market or "KOSPI",
                "industry": meta.industry or meta.group_key,
                "sub_industry": meta.sub_industry or meta.group_key,
                "is_etf": meta.is_etf,
                "group_key": meta.group_key,
            }
            for meta in universe
        }

    def ensure_login(self) -> None:
        self._connected = 1

    def login(self, timeout_sec: float = 60.0) -> None:
        self._connected = 1

    def is_connected(self) -> bool:
        return self._connected == 1

    def backend_status(self) -> dict[str, Any]:
        return {"backend": "stub", "connected": self.is_connected(), "kiwoom_available": False}

    def get_account_numbers(self) -> list[str]:
        return [self._account]

    def get_account_overview(self, account_no: str, password: str) -> dict[str, Any]:
        if str(password).strip() != self._account_password:
            raise ValueError("invalid account password")
        return {
            "account_no": account_no,
            "deposit": 50_000_000.0,
            "orderable_cash": 35_000_000.0,
            "withdrawable_cash": 34_500_000.0,
            "d2_estimated_cash": 34_200_000.0,
            "total_eval_amount": 61_250_000.0,
            "total_buy_amount": 57_000_000.0,
            "total_pnl_amount": 4_250_000.0,
            "total_return_pct": 7.46,
        }

    def get_name(self, code: str) -> str:
        return self._meta_map.get(code, {}).get("name", code)

    def get_market(self, code: str) -> str:
        return self._meta_map.get(code, {}).get("market", "KOSPI")

    def get_meta_map(self, codes: list[str]) -> dict[str, dict[str, Any]]:
        return {code: dict(self._meta_map.get(code, {})) for code in codes}

    def get_daily(self, code: str, end_yyyymmdd: str | None = None) -> pd.DataFrame:
        df = self._daily_by_code.get(code)
        if df is None:
            raise KeyError(code)
        return df.copy()

    def get_foreign_avg_prices(
        self,
        code: str,
        end_yyyymmdd: str | None = None,
        windows: tuple[int, ...] = (5, 20, 40),
    ) -> dict[str, float]:
        df = self.get_daily(code, end_yyyymmdd=end_yyyymmdd)
        close = float(df["close"].iloc[-1])
        return {
            "5": round(close * 0.991, 2),
            "20": round(close * 0.978, 2),
            "40": round(close * 0.965, 2),
        }

    def get_current_price(self, code: str) -> int:
        df = self.get_daily(code)
        return int(float(df["close"].iloc[-1]))

    def clear_daily_cache(self) -> int:
        if not DAILY_CACHE_DIR.exists():
            return 0
        count = 0
        for file in DAILY_CACHE_DIR.glob("*.pkl"):
            file.unlink(missing_ok=True)
            count += 1
        return count


def write_daily_cache(daily_by_code: dict[str, pd.DataFrame]) -> None:
    DAILY_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    for code, df in daily_by_code.items():
        with (DAILY_CACHE_DIR / f"{code}.pkl").open("wb") as handle:
            pickle.dump(df, handle)


def build_snapshot_from_stub(universe: list[SymbolMeta], stub_client: StubKiwoomClient) -> RecommendationSnapshot:
    collector = MarketDataCollector(stub_client)
    scan_service = ScanService(stub_client, collector=collector, interval_ms=50)
    scan_service._timer = None
    scan_items: dict[str, Any] = {}

    def on_item_done(item):
        scan_items[item.code] = item

    scan_service.on_item_done = on_item_done
    scan_service.start(universe)

    rs_service = RSService()
    rs_data = rs_service.compute_from_collected(scan_service.collected_cache_all)
    recommendation_service = RecommendationService()
    main_rows = scan_service.build_all_main_rows(scan_items, rs_data)
    weights_name, weights = next(iter(WEIGHT_PRESETS.items()))
    recs = recommendation_service.build_recommendations(main_rows, weights=weights)
    snapshot = recommendation_service.build_snapshot(recs, weights=weights)
    snapshot.scanned_at = now_iso()
    snapshot.weights = RecommendationWeights(rs=weights.rs, pattern=weights.pattern, quality=weights.quality)
    snapshot.weights_name = weights_name if hasattr(snapshot, "weights_name") else None
    return snapshot


def seed_watchlist(universe: list[SymbolMeta]) -> list[dict[str, str]]:
    picks = [meta for meta in universe if meta.code in {"005930", "000660", "035420", "012450"}]
    if len(picks) < 4:
        picks = universe[:4]
    return [{"code": meta.code, "name": meta.name} for meta in picks]


def seed_watchlist_store(items: list[dict[str, str]]) -> None:
    store = WatchlistStore(CACHE_DIR / "watchlist.json")
    for item in items:
        store.add_item("default", item["code"], item["name"])


def seed_event_cache(items: list[dict[str, str]]) -> None:
    store = EventStore(CACHE_DIR / "event_cache.json")
    for index, item in enumerate(items):
        positive = index % 2 == 0
        news_items = [
            {
                "title": f"{item['name']} {'수주' if positive else '리콜'} 이슈",
                "description": "실적 개선 기대" if positive else "비용 증가 우려",
                "published_at": now_iso(),
            },
            {
                "title": f"{item['name']} {'실적 개선' if positive else '공급 차질'}",
                "description": "매출 성장" if positive else "생산 차질 우려",
                "published_at": now_iso(),
            },
        ]
        disclosure_items = [
            {
                "report_nm": "자기주식취득결정" if positive else "단일판매ㆍ공급계약체결",
                "summary": "주주가치 제고" if positive else "대형 계약 체결",
                "rcept_dt": datetime.now(KST).strftime("%Y%m%d"),
            }
        ]
        payload = build_stock_event_payload(
            code=item["code"],
            name=item["name"],
            group_key=None,
            disclosure_items=disclosure_items,
            news_items=news_items,
        )
        store.set(item["code"], payload)


def seed_positions_orders(snapshot: RecommendationSnapshot) -> None:
    position_candidates = [row for row in snapshot.items if row.trade_plan and row.trade_plan.entry_min is not None][:3]
    positions: dict[str, Any] = {}
    orders: list[dict[str, Any]] = []
    for idx, row in enumerate(position_candidates, start=1):
        entry = float(row.trade_plan.entry_min or 0.0)
        qty = 5 + idx * 2
        positions[row.code] = {
            "code": row.code,
            "name": row.name,
            "group_key": row.group_key,
            "qty": qty,
            "avg_price": round(entry, 2),
            "current_price": round(entry * (1.01 + idx * 0.005), 2),
            "unrealized_pct": round(1.1 + idx * 0.7, 2),
            "stop_loss": row.trade_plan.stop_loss,
            "target_1": row.trade_plan.target_1,
            "target_2": row.trade_plan.target_2,
            "partial_taken": False,
            "status": "OPEN",
            "last_action": "BUY",
            "updated_at": now_iso(),
        }
        orders.append(
            {
                "ts": now_iso(),
                "action": "BUY",
                "code": row.code,
                "name": row.name,
                "price": round(entry, 2),
                "qty": qty,
                "reason": "stub_seed",
                "realized_pnl": 0.0,
            }
        )

    (CACHE_DIR / "positions.json").write_text(json.dumps({"positions": positions}, ensure_ascii=False, indent=2), encoding="utf-8")
    (CACHE_DIR / "orders.json").write_text(json.dumps({"orders": orders}, ensure_ascii=False, indent=2), encoding="utf-8")
    (CACHE_DIR / "autotrade_state.json").write_text(
        json.dumps(
            {
                "engine_state": "RUNNING",
                "mode": "real",
                "last_updated_at": now_iso(),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


@contextmanager
def backup_cache_targets(enabled: bool = True):
    if not enabled:
        yield None
        return
    backup_root = Path(tempfile.mkdtemp(prefix="kiwoom_stub_backup_"))
    manifests: list[tuple[Path, Path, bool]] = []
    try:
        for target in TARGETS:
            backup_target = backup_root / target.relative_to(ROOT)
            if target.is_dir():
                if target.exists():
                    backup_target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copytree(target, backup_target)
                    manifests.append((target, backup_target, True))
            else:
                if target.exists():
                    backup_target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target, backup_target)
                    manifests.append((target, backup_target, False))
        yield backup_root
    finally:
        for target in reversed(TARGETS):
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
            elif target.exists():
                target.unlink(missing_ok=True)
        for original, backup_target, is_dir in manifests:
            if is_dir:
                shutil.copytree(backup_target, original)
            else:
                original.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(backup_target, original)
        shutil.rmtree(backup_root, ignore_errors=True)


def write_stub_environment() -> dict[str, Any]:
    universe = build_unique_universe()
    daily_by_code = {meta.code: generate_daily_df(meta, idx) for idx, meta in enumerate(universe)}
    stub_client = StubKiwoomClient(universe, daily_by_code)
    snapshot = build_snapshot_from_stub(universe, stub_client)

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    write_daily_cache(daily_by_code)
    save_snapshot_json(snapshot, DEFAULT_SNAPSHOT_PATH)

    watchlist_items = seed_watchlist(universe)
    seed_watchlist_store(watchlist_items)
    seed_event_cache(watchlist_items)
    seed_positions_orders(snapshot)

    return {
        "universe": universe,
        "daily_by_code": daily_by_code,
        "stub_client": stub_client,
        "snapshot": snapshot,
        "watchlist_items": watchlist_items,
    }


def fetch_json(url: str, *, method: str = "GET", body: dict[str, Any] | None = None) -> dict[str, Any]:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = Request(url, data=data, method=method, headers=headers)
    with urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_text(url: str) -> str:
    with urlopen(url, timeout=30) as response:
        return response.read().decode("utf-8", errors="replace")


def _frontend_asset_paths(root_html: str) -> list[str]:
    matches = re.findall(r'(?:src|href)="([^"]+)"', root_html)
    return sorted(
        {
            path
            for path in matches
            if path.startswith("/assets/") or path in {"/manifest.webmanifest", "/sw.js"}
        }
    )


def run_api_validation(port: int = 8013) -> dict[str, Any]:
    proc = subprocess.Popen(
        [str(ROOT / ".venv" / "Scripts" / "python.exe"), "-m", "uvicorn", "api_server:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        time.sleep(3)
        results: dict[str, Any] = {}
        root_html = fetch_text(f"{base_url}/")
        results["root_html"] = "<html" in root_html.lower()
        results["health"] = fetch_json(f"{base_url}/health").get("ok") is True
        results["dashboard"] = fetch_json(f"{base_url}/api/dashboard?user_id=default&preview=3").get("ok") is True
        results["meta_snapshot"] = fetch_json(f"{base_url}/api/meta/snapshot").get("ok") is True
        results["signals_bullish"] = fetch_json(f"{base_url}/api/signals/bullish?n=5").get("total", 0) > 0
        results["signals_search"] = fetch_json(f"{base_url}/api/signals/search?keyword=005930&min_score=0").get("ok") is True
        results["stock_detail"] = fetch_json(f"{base_url}/api/stocks/005930").get("ok") is True
        results["stock_chart"] = fetch_json(f"{base_url}/api/stocks/005930/chart?period=60").get("ok") is True
        results["watchlist_get"] = fetch_json(f"{base_url}/api/watchlist/default").get("ok") is True
        results["watchlist_signals"] = fetch_json(f"{base_url}/api/watchlist/default/signals").get("ok") is True
        results["watchlist_issues"] = fetch_json(f"{base_url}/api/watchlist/default/issues").get("ok") is True
        results["autotrade_summary"] = fetch_json(f"{base_url}/api/autotrade/summary?limit=3").get("ok") is True
        add_resp = fetch_json(
            f"{base_url}/api/watchlist/default",
            method="POST",
            body={"code": "999999", "name": "STUB-NEW"},
        )
        remove_resp = fetch_json(f"{base_url}/api/watchlist/default/999999", method="DELETE")
        results["watchlist_add_remove"] = add_resp.get("ok") is True and remove_resp.get("ok") is True
        asset_paths = _frontend_asset_paths(root_html)
        results["frontend_assets"] = bool(asset_paths) and all(fetch_text(f"{base_url}{path}") is not None for path in asset_paths)
        return results
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def summarize_bool_map(name: str, data: dict[str, Any]) -> dict[str, Any]:
    failed = {key: value for key, value in data.items() if value is not True and not (isinstance(value, int) and value > 0)}
    return {
        "name": name,
        "passed": len(failed) == 0,
        "details": data,
        "failed_keys": list(failed.keys()),
    }


def _api_endpoints_from_validation(details: dict[str, Any]) -> list[dict[str, Any]]:
    path_map = {
        "root_html": "/",
        "health": "/health",
        "dashboard": "/api/dashboard",
        "meta_snapshot": "/api/meta/snapshot",
        "signals_bullish": "/api/signals/bullish",
        "signals_search": "/api/signals/search",
        "stock_detail": "/api/stocks/{code}",
        "stock_chart": "/api/stocks/{code}/chart",
        "watchlist_get": "/api/watchlist/{user_id}",
        "watchlist_signals": "/api/watchlist/{user_id}/signals",
        "watchlist_issues": "/api/watchlist/{user_id}/issues",
        "autotrade_summary": "/api/autotrade/summary",
        "watchlist_add_remove": "/api/watchlist/{user_id}",
        "frontend_assets": "/assets/*",
    }
    endpoints: list[dict[str, Any]] = []
    for name, ok in details.items():
        endpoints.append(
            {
                "name": name,
                "path": path_map.get(name, name),
                "ok": bool(ok),
                "response_shape_valid": bool(ok),
            }
        )
    return endpoints


def _write_standard_run_files(run_dir: Path, report: dict[str, Any]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)

    api_details = dict(report.get("api", {}).get("details", {}))
    generated_at = str(report.get("generated_at") or now_iso())

    run_summary = {
        "run_id": run_dir.name,
        "task_id": "stub-validation",
        "started_at": generated_at,
        "finished_at": generated_at,
        "duration_sec": 0,
        "modules": ["platform-contracts", "web-frontend", "scan-analysis", "decisioning-trading"],
        "status": "success" if report.get("overall_passed") else "failed",
        "overall_passed": bool(report.get("overall_passed")),
        "summary": "Stub validation for API and frontend asset serving.",
    }
    (run_dir / "run-summary.json").write_text(json.dumps(run_summary, ensure_ascii=False, indent=2), encoding="utf-8")

    api_report = {
        "generated_at": generated_at,
        "passed": bool(report.get("api", {}).get("passed")),
        "endpoints": _api_endpoints_from_validation(api_details),
        "failed_checks": list(report.get("api", {}).get("failed_keys", [])),
    }
    (run_dir / "api-report.json").write_text(json.dumps(api_report, ensure_ascii=False, indent=2), encoding="utf-8")

    artifacts = {
        "generated_at": generated_at,
        "screenshots": [],
        "logs": [str(run_dir / "stub_validation_report.json")],
        "samples": [],
    }
    (run_dir / "artifacts.json").write_text(json.dumps(artifacts, ensure_ascii=False, indent=2), encoding="utf-8")

    report_md = "\n".join(
        [
            "task_id: stub-validation",
            "module: cross-module",
            f"status: {'success' if report.get('overall_passed') else 'failed'}",
            "changed_contracts: []",
            "open_questions: []",
            "next_consumer: chief",
            f"summary: api_passed={report.get('api', {}).get('passed')}",
            "",
            f"- generated_at: {generated_at}",
            f"- stub_universe_count: {report.get('stub_universe_count')}",
            f"- watchlist_seed_count: {report.get('watchlist_seed_count')}",
            f"- api_failed_keys: {report.get('api', {}).get('failed_keys', [])}",
        ]
    )
    (run_dir / "report.md").write_text(report_md, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate stub data and validate KIWOM API flows against it.")
    parser.add_argument("--keep-stubs", action="store_true", help="Do not restore original cache files after validation.")
    parser.add_argument("--report", default="cache/stub_validation_report.json", help="Path to write the JSON report.")
    parser.add_argument(
        "--emit-run-files",
        action="store_true",
        help="Write run-summary/api-report/artifacts/report.md next to the report file.",
    )
    args = parser.parse_args()

    report_path = ROOT / args.report
    report_path.parent.mkdir(parents=True, exist_ok=True)

    backup_enabled = not args.keep_stubs
    with backup_cache_targets(enabled=backup_enabled):
        stub_env = write_stub_environment()
        api_results = run_api_validation()

        report = {
            "generated_at": now_iso(),
            "stub_universe_count": len(stub_env["universe"]),
            "watchlist_seed_count": len(stub_env["watchlist_items"]),
            "api": summarize_bool_map("api", api_results),
        }
        report["overall_passed"] = report["api"]["passed"]
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.emit_run_files:
            _write_standard_run_files(report_path.parent, report)
        print(json.dumps(report, ensure_ascii=False, indent=2))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
