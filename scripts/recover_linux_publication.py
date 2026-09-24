"""Resume a recent failed public publication before a guarded full deployment audit."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.run_linux_autotrade_scheduler import (
    _can_resume_publication, _json_load, _production_preflight_error, _run_pipeline,
)


def recover(project_root: Path) -> bool:
    candidates = [(path, _json_load(path) or {}) for path in
                  (project_root / "tmp").glob("linux_pipeline_*.last.json")]
    candidates.sort(key=lambda entry: str(entry[1].get("started_at") or ""), reverse=True)
    if not candidates:
        return True  # The existing final audit decides whether initial data is ready.
    path, previous = candidates[0]
    if previous.get("ok") is True or previous.get("status") == "running":
        return True
    event = str(previous.get("event") or "")
    if event not in {"morning", "post_close", "startup"} or not _can_resume_publication(previous, event):
        return True  # Never convert a collection failure into a long deployment job.
    if not all((project_root / "tmp" / name).is_file() for name in
               ("linux_autotrade.paused", "live_new_buys.paused")):
        raise RuntimeError("publication recovery requires deployment BUY and scheduler fences")
    error = _production_preflight_error(project_root, project_root / "public_pipeline.env", project_root / "kiwoom.rest.env")
    if error:
        raise RuntimeError(error)
    success, status = _run_pipeline(
        project_root=project_root, rest_env_file=project_root / "kiwoom.rest.env",
        pipeline_env_file=project_root / "public_pipeline.env", status_path=path,
        deployment_mode="production", skip_deploy=False, event=event,
    )
    print(json.dumps({"publication_recovery": "ok" if success else "failed",
                      "event": event, "failed_stage": status.get("failed_stage")}))
    return success


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    args = parser.parse_args()
    raise SystemExit(0 if recover(args.project_root.resolve()) else 1)
