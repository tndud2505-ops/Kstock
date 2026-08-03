"""Search compact runtime event evidence without loading raw logs into memory."""

from __future__ import annotations

import argparse
import json
from collections import Counter, deque
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Sequence


def _iter_event_files(event_dir: Path) -> Iterable[Path]:
    if not event_dir.exists():
        return ()
    return tuple(sorted(event_dir.glob("*.jsonl")))


def _matches(
    record: dict[str, Any],
    *,
    since: str | None,
    module: str | None,
    event: str | None,
    severity: str | None,
    code: str | None,
    text: str | None,
) -> bool:
    if since and str(record.get("ts") or "") < since:
        return False
    if module and str(record.get("module") or "").lower() != module.lower():
        return False
    if event and event.lower() not in str(record.get("event") or "").lower():
        return False
    if severity and str(record.get("severity") or "").upper() != severity.upper():
        return False
    payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
    if code and str(payload.get("code") or "") != code:
        return False
    if text:
        haystack = json.dumps(record, ensure_ascii=False, separators=(",", ":")).lower()
        if text.lower() not in haystack:
            return False
    return True


def search_runtime_events(
    *,
    project_root: Path,
    since: str | None = None,
    module: str | None = None,
    event: str | None = None,
    severity: str | None = None,
    code: str | None = None,
    text: str | None = None,
    limit: int = 20,
    include_payload: bool = False,
) -> dict[str, Any]:
    event_dir = project_root.resolve() / "cache" / "runtime-events"
    bounded_limit = max(1, min(int(limit), 50))
    recent: deque[dict[str, Any]] = deque(maxlen=bounded_limit)
    counts_by_event: Counter[str] = Counter()
    counts_by_severity: Counter[str] = Counter()
    invalid_line_count = 0
    matched_count = 0
    source_files = list(_iter_event_files(event_dir))

    for path in source_files:
        try:
            with path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    try:
                        record = json.loads(line)
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        invalid_line_count += 1
                        continue
                    if not isinstance(record, dict) or not _matches(
                        record,
                        since=since,
                        module=module,
                        event=event,
                        severity=severity,
                        code=code,
                        text=text,
                    ):
                        continue
                    matched_count += 1
                    counts_by_event[str(record.get("event") or "unknown")] += 1
                    counts_by_severity[str(record.get("severity") or "UNKNOWN")] += 1
                    if include_payload:
                        recent.append(record)
                    else:
                        payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
                        recent.append(
                            {
                                "ts": record.get("ts"),
                                "module": record.get("module"),
                                "event": record.get("event"),
                                "severity": record.get("severity"),
                                **{
                                    key: payload.get(key)
                                    for key in ("code", "status", "reason", "error")
                                    if key in payload
                                },
                            }
                        )
        except OSError:
            continue

    return {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "event_dir": str(event_dir),
        "source_file_count": len(source_files),
        "matched_count": matched_count,
        "invalid_line_count": invalid_line_count,
        "counts_by_severity": dict(sorted(counts_by_severity.items())),
        "counts_by_event": dict(sorted(counts_by_event.items())),
        "events": list(recent),
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--since")
    parser.add_argument("--module")
    parser.add_argument("--event")
    parser.add_argument("--severity", choices=("INFO", "WARN", "ERROR"))
    parser.add_argument("--code")
    parser.add_argument("--text")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--include-payload", action="store_true")
    parser.add_argument("--summary-only", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    result = search_runtime_events(
        project_root=args.project_root,
        since=args.since,
        module=args.module,
        event=args.event,
        severity=args.severity,
        code=args.code,
        text=args.text,
        limit=args.limit,
        include_payload=args.include_payload,
    )
    if args.summary_only:
        result["events"] = []
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
