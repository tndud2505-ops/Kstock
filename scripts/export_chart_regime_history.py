"""Read saved scan membership and daily prices; emit gzip JSON to stdout.

Run locally beside trusted cache files. No provider, broker, order or state writes.
"""
import argparse
import gzip
import json
from pathlib import Path
import sys


def main():
    import pandas as pd
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily-dir", type=Path, required=True)
    parser.add_argument("--scan", type=Path, required=True)
    parser.add_argument("--cutoff", required=True)
    parser.add_argument("--bars", type=int, default=200)
    parser.add_argument("--output", type=Path, help="optional binary output file; otherwise stdout")
    args = parser.parse_args()
    scan = json.loads(args.scan.read_text(encoding="utf-8-sig"))
    names = {str(r["code"]): str(r.get("name", r["code"])) for r in scan["items"]}
    warnings = []
    with gzip.GzipFile(filename=str(args.output) if args.output else None,
                      fileobj=None if args.output else sys.stdout.buffer,
                      mode="wb", mtime=0, compresslevel=1) as out:
        out.write(json.dumps({"authority":"research_only", "cutoff":args.cutoff,
            "membership":"current_scan_not_historical_constituents",
            "scan_at":scan.get("scanned_at"), "requested_codes":len(names),
            "names":names}, ensure_ascii=False).encode("utf-8")[:-1])
        out.write(b',"histories":{')
        count = 0
        for code in sorted(names):
            try:
                frame = pd.read_pickle(args.daily_dir / f"{code}.pkl")
                frame = frame.copy()
                frame["date"] = frame["date"].astype(str).str.replace("-", "", regex=False).str[:8]
                frame = frame[frame["date"] <= args.cutoff].sort_values("date").tail(args.bars)
                records = json.loads(frame[["date","open","high","low","close","volume"]].to_json(orient="records"))
                if count:
                    out.write(b",")
                out.write(json.dumps(code).encode()+b":"+json.dumps(records,separators=(",",":"),allow_nan=False).encode())
                count += 1
                if count % 100 == 0:
                    print(f"exported {count}/{len(names)}", file=sys.stderr, flush=True)
            except Exception as exc:
                warnings.append({"code":code,"reason":type(exc).__name__})
        out.write(b'},"warnings":'+json.dumps(warnings).encode()+b'}')
    print(f"complete {count}, warnings {len(warnings)}", file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
