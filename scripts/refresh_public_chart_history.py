"""Bounded, resumable public-only history; no shared daily-cache writes."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.market_data.public_chart_history import five_year_start, read_history, write_history, merge_history, normalize


def available_mib() -> float | None:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 1024
    except OSError:
        return None


def rss_mib(pid: int) -> float:
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    except OSError:
        pass
    return 0.0


def atomic_report(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def published_recent_window(public_root: Path, code: str, recent: list[dict], expected_hash: str) -> list[dict]:
    """An older trading-cache prefix is not authoritative public chart history.

    Narrow only to the sealed published chart (including indicator preparation),
    with identical identity, close and OHLCV in the canonical daily input. If any
    proof is missing, retain the original strict full-cache comparison.
    """
    if not expected_hash:
        return recent
    try:
        content = (public_root / 'stocks' / f'{code}-chart.json').read_bytes()
        if hashlib.sha256(content).hexdigest() != expected_hash:
            return recent
        chart = json.loads(content)
        if not isinstance(chart, dict) or not chart.get('candles'):
            return recent
        raw_rows = [*chart.get('indicator_history', []), *chart['candles']]
        rows = normalize(raw_rows)
        if chart.get('code') != code or not rows or rows[-1]['date'] != recent[-1]['date']:
            return recent
        suffix = [row for row in recent if row['date'] >= rows[0]['date']]
        if rows != suffix or len(rows) != len(raw_rows):
            return recent
        return suffix
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        return recent


def run_worker(args) -> dict:
    import pandas as pd
    from domains.market_data.provider_factory import create_market_data_client
    from scripts.run_linux_morning_pipeline import _exclusive_process_lock

    root = args.project_root.resolve()
    archive = root / "cache" / "public-chart-history"
    archive.mkdir(parents=True, exist_ok=True)
    scan = json.loads((root / "cache" / "latest_scan.json").read_text(encoding="utf-8-sig"))
    rows = scan.get("items") or scan.get("rows", [])
    # Runtime scan may use results rather than the public rows projection.
    if not rows:
        rows = scan.get("results", [])
    codes = sorted({str(row.get("code", "")) for row in rows if isinstance(row, dict) and str(row.get("code", "")).isdigit() and len(str(row.get("code", ""))) == 6})
    if args.codes:
        requested = {code.strip() for code in args.codes.split(",")}
        if not requested.issubset(codes):
            raise ValueError("pilot codes are outside the current scanner")
        codes = sorted(requested)
    if not codes:
        raise ValueError("current scanner membership is empty")
    client = None
    result = {"status": "complete", "updated": 0, "reused": 0, "api_pages": 0, "network_symbols": 0,
              "warnings": [], "deferred": [], "codes": [], "orders_authorized": False,
              "started_at": datetime.now(timezone.utc).isoformat()}
    deadline = time.monotonic() + args.max_seconds
    stopped = False
    def stop(*_):
        nonlocal stopped
        stopped = True
    signal.signal(signal.SIGTERM, stop)
    # Existing histories get cheap local merges; pending bootstrap follows, in code order.
    codes.sort(key=lambda code: (not (archive / f"{code}.json.gz").exists(), code))
    last_network_code = ""
    last_processed_code = ""
    try:
        prior = json.loads((root / "tmp" / "public_chart_history.last.json").read_text())
        last_network_code = prior.get("last_network_code", "")
        last_processed_code = prior.get("last_processed_code", "")
    except (OSError, ValueError):
        pass
    result["last_network_code"] = last_network_code
    codes.sort(key=lambda code: (not (archive / f"{code}.json.gz").exists(), code <= (last_processed_code if (archive / f"{code}.json.gz").exists() else last_network_code), code))
    public_root = root / "public-web" / "public" / "data"
    try:
        manifest = json.loads((public_root / 'manifest.json').read_text(encoding='utf-8-sig'))
        chart_hashes = {item['code']: item.get('chart_sha256', '') for item in manifest['stock_exports']}
    except (OSError, ValueError, TypeError, KeyError):
        chart_hashes = {}
    public_bytes = sum(p.stat().st_size for p in public_root.rglob("*.json") if p.is_file()) if public_root.exists() else 0
    for code in codes:
        if stopped or time.monotonic() >= deadline:
            result["status"] = "partial"
            break
        available = available_mib()
        if available is not None and available < 2048:
            result["status"] = "memory_deferred"
            break
        # Enough room for the current file, atomic replacement and a bounded recovery margin.
        free = shutil.disk_usage(archive).free
        # Reserve room for a replacement public tree and its recovery copy too.
        if free < max(256 * 1024 * 1024, 2 * public_bytes + 64 * 1024 * 1024):
            result["status"] = "disk_deferred"
            break
        try:
            with _exclusive_process_lock(root / "tmp" / "linux_morning_pipeline.lock", busy_error="regular pipeline active"), \
                 _exclusive_process_lock(root / "tmp" / "partitioned_heavy_work.lock", busy_error="heavy work active"):
                result["last_processed_code"] = code
                daily = pd.read_pickle(root / "cache" / "daily" / f"{code}.pkl")
                recent = normalize(daily.to_dict("records"))
                recent = published_recent_window(public_root, code, recent, chart_hashes.get(code, ''))
                end = recent[-1]["date"]
                previous = None
                try:
                    previous = read_history(archive, code)
                except (FileNotFoundError, ValueError, OSError, EOFError):
                    pass
                merged = None
                if previous:
                    try:
                        common = {r["date"] for r in previous["rows"]} & {r["date"] for r in recent}
                        if len(common) < min(5, len(previous["rows"])):
                            raise ValueError("insufficient overlap; refill missing history")
                        merged = merge_history(previous["rows"], recent)
                    except ValueError:
                        pass  # Repair this symbol from the provider, never mix adjustments.
                if merged is None:
                    if result["network_symbols"] >= args.max_network_symbols:
                        result["deferred"].append(code)
                        continue
                    if client is None:
                        client = create_market_data_client("rest", env_file=args.env_file, cache_dir=archive / "provider")
                        client.ensure_login()
                    result["network_symbols"] += 1
                    result["last_network_code"] = code
                    fetched, exhausted, pages = client.get_public_chart_history(code, end, five_year_start(end))
                    result["api_pages"] += pages
                    # Both sources must agree on completed overlapping sessions.
                    merged = merge_history(fetched, recent)
                else:
                    exhausted = previous.get("provider_exhausted", False)
                payload = write_history(archive, code, merged, exhausted=exhausted)
                result["reused" if payload == previous else "updated"] += 1
                result["codes"].append({"code": code, "bars": len(payload["rows"]),
                                        "start": payload["rows"][0]["date"], "end": payload["as_of"]})
        except RuntimeError as exc:
            if str(exc) in {"regular pipeline active", "heavy work active"}:
                result["status"] = "busy_deferred"
                break
            result["warnings"].append({"code": code, "reason": type(exc).__name__})
        except Exception as exc:
            # Provider exceptions can contain credentials; report only their class.
            result["warnings"].append({"code": code, "reason": type(exc).__name__})
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    result["disk_free_gib"] = round(shutil.disk_usage(archive).free / 1024**3, 2)
    result["disk_target_warning"] = result["disk_free_gib"] < 10
    if result["deferred"] or result["warnings"]:
        result["status"] = "partial" if result["status"] == "complete" else result["status"]
    atomic_report(root / "tmp" / "public_chart_history.last.json", result)
    return result


def run_bounded(root: Path, env_file: Path, *, max_seconds: int = 300, max_network_symbols: int = 100, codes: str = "") -> dict:
    """Optional child: its failure never downgrades completed collection/publication."""
    available = available_mib()
    if available is not None and available < 2048:
        return {"status": "memory_deferred", "available_mib": available}
    root = root.resolve()
    log = root / "tmp" / "public_chart_history.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, str(root / "scripts" / "refresh_public_chart_history.py"), "--worker",
               "--project-root", str(root), "--env-file", str(env_file), "--max-seconds", str(max_seconds),
               "--max-network-symbols", str(max_network_symbols)]
    if codes:
        command += ["--codes", codes]
    allowed = {k: v for k, v in os.environ.items() if k in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "HOME", "LANG", "TZ", "PYTHONPATH", "KIWOM_ALLOW_DOCKER_SECRET_FILE_MODE"}}
    allowed["KIWOOM_REST_LIVE_ORDERS"] = "0"
    peak = 0.0
    reason = None
    started = time.monotonic()
    receipt = root / "tmp" / "public_chart_history.last.json"
    prior_receipt = receipt.read_bytes() if receipt.exists() else None
    with log.open("w", encoding="utf-8") as output:
        child = subprocess.Popen(command, cwd=root, env=allowed, stdout=output, stderr=output)
        while child.poll() is None:
            peak = max(peak, rss_mib(child.pid))
            available = available_mib()
            if peak > 700 or available is not None and available < 2048 or time.monotonic() - started > max_seconds + 15:
                reason = "resource_deferred"
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                break
            time.sleep(0.5)
    work = {}
    try:
        if receipt.exists() and receipt.read_bytes() != prior_receipt:
            work = json.loads(receipt.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    result = {"status": reason or (work.get("status", "finished") if child.returncode == 0 else "failed"),
              "work": work,
              "peak_rss_mib": round(peak, 2), "elapsed_seconds": round(time.monotonic() - started, 2),
              "exit_code": child.returncode, "orders_authorized": False}
    atomic_report(root / "tmp" / "public_chart_history.resources.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--max-seconds", type=int, default=300)
    parser.add_argument("--max-network-symbols", type=int, default=100)
    parser.add_argument("--codes", default="")
    parser.add_argument("--worker", action="store_true")
    args = parser.parse_args()
    args.env_file = args.env_file or args.project_root / "kiwoom.rest.env"
    if args.max_seconds < 1 or args.max_network_symbols < 0:
        parser.error("invalid work bound")
    result = run_worker(args) if args.worker else run_bounded(args.project_root, args.env_file, max_seconds=args.max_seconds, max_network_symbols=args.max_network_symbols, codes=args.codes)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
