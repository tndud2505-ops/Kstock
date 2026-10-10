"""Resume a recent failed public publication before a guarded full deployment audit."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.run_linux_autotrade_scheduler import (
    _can_resume_publication, _json_load, _production_preflight_error, _run_pipeline,
)

SEALED_SOURCE_PATH = Path("/opt/kstock/source-commit")


def _validate_fresh_handoff(project_root: Path, token: str, source_commit: str) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", source_commit) or not re.fullmatch(
        rf"kstock-deploy-pause-v1:{source_commit}:[0-9]{{8}}T[0-9]{{6}}Z", token
    ):
        raise RuntimeError("fresh collection requires the current full handoff identity")
    pause_bytes = None
    for name in ("linux_autotrade.paused", "linux_autotrade.paused.deploy-owned"):
        path = project_root / "tmp" / name
        if path.is_symlink() or not path.is_file():
            raise RuntimeError("fresh collection requires matching owned full handoff fences")
        observed = path.read_bytes()
        # Starting guarded monitoring releases/reclaims the scheduler fence
        # with its own nonce. Keep exact pair ownership and source identity,
        # not equality with the parent's different source-transition nonce.
        if not re.fullmatch(
            rf"kstock-deploy-pause-v1:{source_commit}:[0-9]{{8}}T[0-9]{{6}}Z\n?".encode(), observed
        ) or (pause_bytes is not None and observed != pause_bytes):
            raise RuntimeError("fresh collection requires matching owned full handoff fences")
        pause_bytes = observed
    if not SEALED_SOURCE_PATH.is_file() or SEALED_SOURCE_PATH.read_text().strip() != source_commit:
        raise RuntimeError("fresh collection sealed source differs from the full handoff")


def recover(project_root: Path, *, fresh_collection: bool = False,
            handoff_token: str = "", source_commit: str = "") -> bool:
    if fresh_collection:
        _validate_fresh_handoff(project_root, handoff_token, source_commit)
        # Reuse the scheduler's event identity, not its old data. Restarting the
        # same scheduler after success lets its existing constructor consume
        # this real newer receipt without fabricating scheduler status.
        scheduler = _json_load(project_root / "tmp/linux_orchestrator.last.json") or {}
        previous = scheduler.get("last_pipeline")
        event = str(previous.get("event") or "") if isinstance(previous, dict) else ""
        if event not in {"morning", "post_close", "startup"}:
            raise RuntimeError("fresh deploy recovery requires an existing canonical scheduler event")
        if not all((project_root / "tmp" / name).is_file() for name in
                   ("linux_autotrade.paused", "live_new_buys.paused")):
            raise RuntimeError("fresh collection requires deployment BUY and scheduler fences")
        error = _production_preflight_error(project_root, project_root / "public_pipeline.env", project_root / "kiwoom.rest.env")
        if error:
            raise RuntimeError(error)
        success, status = _run_pipeline(
            project_root=project_root, rest_env_file=project_root / "kiwoom.rest.env",
            pipeline_env_file=project_root / "public_pipeline.env",
            status_path=project_root / "tmp" / f"linux_pipeline_{event}.last.json",
            deployment_mode="production", skip_deploy=False, event=event,
            force_fresh_collection=True,
        )
        print(json.dumps({"publication_recovery": "fresh_ok" if success else "fresh_failed",
                          "event": event, "failed_stage": status.get("failed_stage")}))
        return success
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
    parser.add_argument("--fresh-collection", action="store_true", help="Explicit guarded full-deploy recovery; collect new evidence, never reuse a failed receipt")
    parser.add_argument("--handoff-token", default="")
    parser.add_argument("--source-commit", default="")
    args = parser.parse_args()
    raise SystemExit(0 if recover(args.project_root.resolve(), fresh_collection=args.fresh_collection,
                                handoff_token=args.handoff_token, source_commit=args.source_commit) else 1)
