"""Order-disconnected daily-factor capacity probe; use a resource-limited container.

Reads a sealed active universe and trusted daily cache. Writes only disposable
factor entries under --cache-dir; never collects, publishes or runs an engine.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
from domains.rs.daily_lead_lag_score import point_in_time_daily_scores
from domains.rs.grouping import resolve_rs_group_key
from domains.universe.active_universe import load_active_universe
from shared.models import SymbolMeta


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--active-universe", type=Path, required=True)
    parser.add_argument("--daily-root", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--sessions", type=int, choices=(1, 2, 3), default=2)
    args = parser.parse_args()
    if args.cache_dir.exists() and any(args.cache_dir.iterdir()):
        raise ValueError("capacity probe requires an empty disposable cache directory")
    active = load_active_universe(args.active_universe)
    frames, metadata, revisions = {}, {}, {}
    for row in active["rows"]:
        code = row["code"]
        path = args.daily_root / f"{code}.pkl"
        stat = path.stat()
        revisions[code] = (stat.st_size, stat.st_mtime_ns)
        frame = pd.read_pickle(path)
        frame = frame.copy()
        frame["date"] = pd.to_datetime(frame["date"].astype(str), errors="coerce")
        frame = frame.loc[frame["date"] <= pd.Timestamp(args.as_of)].sort_values("date").tail(409)
        if frame.empty:
            raise ValueError(f"no dated source: {code}")
        frames[code] = frame
        metadata[code] = SymbolMeta(code=code, name=row["name"],
                                   group_key=row.get("group_key"), industry=row.get("industry"))
    dates = sorted({date for frame in frames.values() for date in frame["date"].dt.strftime("%Y%m%d")})[-args.sessions:]
    groups = {}
    for code, meta in metadata.items():
        groups.setdefault(resolve_rs_group_key(meta), []).append(code)
    print(json.dumps({"stage": "loaded", "symbols": len(frames), "groups": len(groups),
                      "largest_group": max(map(len, groups.values())), "sessions": dates,
                      "orders_authorized": False}), flush=True)
    prior = None
    for phase in ("cold", "warm"):
        stats, results = {}, {}
        start = time.perf_counter()
        for index, codes in enumerate(groups.values(), 1):
            local_stats = {}
            results.update(point_in_time_daily_scores(
                {code: frames[code] for code in codes}, {code: metadata[code] for code in codes},
                target_sessions=set(dates), cache_dir=args.cache_dir, cache_stats=local_stats))
            for key, value in local_stats.items():
                stats[key] = stats.get(key, 0) + value
            if index % 20 == 0:
                print(json.dumps({"stage": phase, "groups_done": index, "seconds": round(time.perf_counter()-start, 3)}), flush=True)
        digest = hashlib.sha256(json.dumps(results, sort_keys=True, allow_nan=False).encode()).hexdigest()
        import resource
        receipt = {"stage": phase, "seconds": round(time.perf_counter()-start, 3),
                   "peak_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2),
                   "stats": stats, "result_sha256": digest,
                   "matches_cold": prior is None or prior == digest, "orders_authorized": False}
        print(json.dumps(receipt), flush=True)
        if prior is not None and prior != digest:
            raise ValueError("warm result differs from cold")
        prior = digest
    for code, revision in revisions.items():
        stat = (args.daily_root / f"{code}.pkl").stat()
        if (stat.st_size, stat.st_mtime_ns) != revision:
            raise ValueError("source changed during benchmark")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
