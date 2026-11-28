"""Private bounded worker for the scheduler's existing evening evaluations."""
from __future__ import annotations

import argparse
import json
import os
import threading
from datetime import datetime
from pathlib import Path

from scripts import run_linux_autotrade_scheduler as base


def evaluate(*, root: Path, journal_root: Path, event: str, session: str) -> dict:
    if event == "preclose_outcome":
        from domains.execution.preclose_outcome_service import collect_pending_preclose_outcomes
        from domains.execution.entry_evidence import EntryEvidenceStore
        from domains.execution.entry_performance import update_entry_outcomes

        payload = collect_pending_preclose_outcomes(project_root=root,
            completed_session=datetime.strptime(session, "%Y%m%d").date())
        try:
            report = update_entry_outcomes(project_root=root, as_of=session,
                store=EntryEvidenceStore(journal_root / "entry_evidence.sqlite3"))
            payload["entry_evidence_outcomes"] = {
                "ok": True, "candidate_samples": report["candidate_sample_count"],
                "fill_count": report["fill_count"],
                "reconciliation_status": report["reconciliation"]["status"]}
        except Exception as exc:
            payload["entry_evidence_outcomes"] = {"ok": False, "error": type(exc).__name__}
            payload["ok"] = False
        result = {"ok": bool(payload.get("ok")),
            "status": "complete" if payload.get("ok") and not payload.get("pending_count") else "pending",
            "response": payload}
    elif event == "paper_50m":
        from domains.execution.paper_50m_evaluation import run_evaluation, summary

        report = run_evaluation(root, as_of=session,
            journal_db=journal_root / "entry_evidence.sqlite3",
            output_path=root / "cache/paper_50m/report.json")
        result = {"ok": True, "status": "complete", "summary": summary(report)}
    else:
        raise ValueError("unsupported evening evaluation")
    if result["ok"] and result["status"] == "complete":
        session_time = datetime.strptime(session, "%Y%m%d").replace(tzinfo=base.KST)
        marker = base._marker_path(root, event, session_time)
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(datetime.now(base.KST).isoformat(timespec="seconds") + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--journal-root", type=Path, required=True)
    parser.add_argument("--event", choices=("preclose_outcome", "paper_50m"), required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--timeout-seconds", type=float, required=True)
    args = parser.parse_args()
    # The child retains the inherited Linux flock even if the scheduler is
    # killed. Bound that orphan's lifetime as well as the parent's wait.
    watchdog = threading.Timer(max(0.1, args.timeout_seconds), lambda: os._exit(124))
    watchdog.daemon = True
    watchdog.start()
    try:
        result = evaluate(root=args.project_root, journal_root=args.journal_root,
            event=args.event, session=args.session)
        print(json.dumps(result, ensure_ascii=False), flush=True)
        return 0 if result["ok"] else 1
    finally:
        watchdog.cancel()


if __name__ == "__main__":
    raise SystemExit(main())
