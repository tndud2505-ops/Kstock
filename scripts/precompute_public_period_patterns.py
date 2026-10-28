"""Attach public period search summaries without changing daily scores or source dates."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
# One node run covers the whole universe. The 2-vCPU host is shared with the
# chart strategy worker and other services, so 180 seconds was exceeded on
# 2026-10-28 without any data error; the stage timeout remains the outer bound.
WHOLE_UNIVERSE_NODE_TIMEOUT_SECONDS = 900


def attach_period_patterns(data_root: Path, chart_history: dict, *, verify: bool = False) -> dict:
    result = subprocess.run([shutil.which("node") or "node", "--experimental-strip-types",
        str(ROOT / "scripts/precompute_public_period_patterns.mjs")],
        input=json.dumps({"data_root": str(data_root.resolve()), "chart_history": chart_history, "verify": verify}),
        capture_output=True, text=True, encoding="utf-8", cwd=ROOT, timeout=WHOLE_UNIVERSE_NODE_TIMEOUT_SECONDS, check=False)
    if result.returncode:
        raise RuntimeError(f"Period pattern export failed: {result.stderr[-2000:]}")
    return json.loads(result.stdout)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    args = parser.parse_args()
    path = args.data_root / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8-sig"))
    result = attach_period_patterns(args.data_root, manifest.get("chart_history", {}))
    manifest["chart_analysis"]["descriptor"] = result["descriptor"]
    manifest["chart_analysis"]["period_patterns"] = result["receipt"]
    manifest["artifact_hashes"]["data/chart-analysis.json"] = result["descriptor"]
    temp = path.with_suffix(".period.tmp")
    temp.write_text(json.dumps(manifest, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    temp.replace(path)
    print(json.dumps(result, ensure_ascii=False))
