from __future__ import annotations

import argparse
import json
import os
import stat
import tempfile
from pathlib import Path


def _first_line(path: Path) -> str:
    try:
        mode = path.stat(follow_symlinks=False).st_mode
        if not stat.S_ISREG(mode):
            return ""
        return path.read_text(encoding="utf-8").splitlines()[0]
    except (IndexError, OSError, UnicodeError):
        return ""


def pause_is_owned(*, pause_path: Path, marker_path: Path, prefix: str) -> bool:
    pause_token = _first_line(pause_path)
    marker_token = _first_line(marker_path)
    return bool(
        pause_token
        and pause_token.startswith(prefix)
        and pause_token == marker_token
    )


def release_owned_pause(
    *, pause_path: Path, marker_path: Path, prefix: str
) -> str:
    if not pause_is_owned(
        pause_path=pause_path,
        marker_path=marker_path,
        prefix=prefix,
    ):
        return "manual-retained"
    # Re-read immediately before unlink so an operator edit/replacement after
    # the first ownership check converts this into a retained manual pause.
    if not pause_is_owned(
        pause_path=pause_path,
        marker_path=marker_path,
        prefix=prefix,
    ):
        return "manual-retained"
    pause_path.unlink()
    marker_path.unlink(missing_ok=True)
    return "released"


def activation_receipt_matches(
    *,
    receipt_path: Path,
    commit: str,
    trading_container_id: str,
    scheduler_container_id: str,
) -> bool:
    try:
        payload = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    return bool(
        isinstance(payload, dict)
        and payload.get("version") == "kstock-staged-activation-v1"
        and payload.get("commit") == commit
        and payload.get("trading_api_container_id") == trading_container_id
        and payload.get("trading_scheduler_container_id") == scheduler_container_id
    )


def write_activation_receipt_atomic(
    *,
    receipt_path: Path,
    commit: str,
    trading_container_id: str,
    scheduler_container_id: str,
) -> None:
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": "kstock-staged-activation-v1",
        "commit": commit,
        "trading_api_container_id": trading_container_id,
        "trading_scheduler_container_id": scheduler_container_id,
    }
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{receipt_path.name}.",
        dir=receipt_path.parent,
        text=True,
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=True, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        temporary_path.chmod(0o600)
        os.replace(temporary_path, receipt_path)
    finally:
        temporary_path.unlink(missing_ok=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=("matches", "release", "receipt-matches", "write-receipt"),
    )
    parser.add_argument("--pause-path", type=Path)
    parser.add_argument("--marker-path", type=Path)
    parser.add_argument("--prefix")
    parser.add_argument("--receipt-path", type=Path)
    parser.add_argument("--commit")
    parser.add_argument("--trading-container-id")
    parser.add_argument("--scheduler-container-id")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.action in {"receipt-matches", "write-receipt"}:
        if not all(
            (
                args.receipt_path,
                args.commit,
                args.trading_container_id,
                args.scheduler_container_id,
            )
        ):
            raise SystemExit("receipt action requires receipt path, commit, and container IDs")
        if args.action == "receipt-matches":
            return 0 if activation_receipt_matches(
                receipt_path=args.receipt_path,
                commit=args.commit,
                trading_container_id=args.trading_container_id,
                scheduler_container_id=args.scheduler_container_id,
            ) else 1
        write_activation_receipt_atomic(
            receipt_path=args.receipt_path,
            commit=args.commit,
            trading_container_id=args.trading_container_id,
            scheduler_container_id=args.scheduler_container_id,
        )
        return 0
    if not all((args.pause_path, args.marker_path, args.prefix)):
        raise SystemExit("pause action requires pause path, marker path, and prefix")
    if args.action == "matches":
        return 0 if pause_is_owned(
            pause_path=args.pause_path,
            marker_path=args.marker_path,
            prefix=args.prefix,
        ) else 1
    result = release_owned_pause(
        pause_path=args.pause_path,
        marker_path=args.marker_path,
        prefix=args.prefix,
    )
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
