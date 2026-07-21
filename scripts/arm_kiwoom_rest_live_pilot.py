from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import uuid
from datetime import datetime, time, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from domains.execution.rest_live_pilot_arm_store import RestLivePilotArmStore
from domains.execution.rest_live_pilot_policy import RestLivePilotArm


KST = timezone(timedelta(hours=9))
CONFIRM_TEXT = "ARM ONE SHARE LIVE BUY"


def _truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _load_env_file(path: Path) -> None:
    if not path.is_file():
        raise RuntimeError(f"execution env file was not found: {path}")
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        os.environ[name.strip()] = value.strip()


def _git_output(*args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError("unable to verify the runtime git revision")
    return result.stdout.strip()


def _normalize_symbol(value: str) -> str:
    symbol = str(value or "").strip().upper()
    if symbol.startswith("A") and len(symbol) == 7:
        symbol = symbol[1:]
    if len(symbol) != 6 or not symbol.isdigit():
        raise RuntimeError("symbol must be a six-digit KRX code")
    return symbol


def _validate_runtime(*, symbol: str, confirm: str, now: datetime) -> tuple[str, str, str]:
    if confirm != CONFIRM_TEXT:
        raise RuntimeError(f"exact --confirm text is required: {CONFIRM_TEXT}")
    if not _truthy(os.getenv("KIWOOM_REST_TRADING_LIVE_ORDERS")):
        raise RuntimeError("KIWOOM_REST_TRADING_LIVE_ORDERS is not enabled")
    account_no = str(os.getenv("KIWOOM_REST_TRADING_ACCOUNT_NO") or "").strip().replace("-", "")
    expected_host = str(os.getenv("KIWOOM_REST_TRADING_HOST_ID") or "").strip()
    actual_host = socket.gethostname().strip()
    expected_commit = str(os.getenv("KIWOOM_REST_PILOT_COMMIT_HASH") or "").strip()
    allowlist = {
        _normalize_symbol(item)
        for item in str(os.getenv("KIWOOM_REST_PILOT_SYMBOL_ALLOWLIST") or "").split(",")
        if item.strip()
    }
    if not (8 <= len(account_no) <= 12 and account_no.isdigit()):
        raise RuntimeError("a valid intended trading account is required")
    if not expected_host or expected_host != actual_host:
        raise RuntimeError("configured host identity does not match this machine")
    if allowlist != {symbol}:
        raise RuntimeError("the live pilot symbol allowlist must contain exactly the requested symbol")
    runtime_commit = _git_output("rev-parse", "HEAD")
    if not expected_commit or expected_commit != runtime_commit:
        raise RuntimeError("configured pilot commit does not match the runtime commit")
    if _git_output("status", "--porcelain", "--untracked-files=normal"):
        raise RuntimeError("the worktree must be clean before creating a live pilot arm")
    if now.tzinfo is None or now.utcoffset() is None:
        raise RuntimeError("timezone-aware KST time is required")
    local_now = now.astimezone(KST)
    if local_now.weekday() >= 5 or not (time(9, 20) <= local_now.time() <= time(14, 20)):
        raise RuntimeError("pilot arming is allowed only on a trading weekday from 09:20 through 14:20 KST")
    return account_no, actual_host, runtime_commit


def main() -> int:
    parser = argparse.ArgumentParser(description="Create one dated, single-use Kiwoom REST live BUY arm.")
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--minutes", type=int, default=10)
    parser.add_argument("--confirm", required=True)
    parser.add_argument(
        "--env-file",
        type=Path,
        default=ROOT / "kiwoom.rest.execution.env",
    )
    args = parser.parse_args()
    if not 1 <= int(args.minutes) <= 15:
        raise RuntimeError("--minutes must be between 1 and 15")
    _load_env_file(args.env_file.resolve())
    symbol = _normalize_symbol(args.symbol)
    now = datetime.now(KST)
    account_no, host_id, runtime_commit = _validate_runtime(
        symbol=symbol,
        confirm=str(args.confirm),
        now=now,
    )
    expires_at = now + timedelta(minutes=int(args.minutes))
    market_close_gate = datetime.combine(now.date(), time(14, 30), tzinfo=KST)
    if expires_at > market_close_gate:
        expires_at = market_close_gate
    nonce = uuid.uuid4().hex
    store_path = Path(
        str(os.getenv("KIWOOM_REST_PILOT_ARM_STORE_PATH") or "cache/rest_live_pilot_arm.sqlite3")
    )
    if not store_path.is_absolute():
        store_path = ROOT / store_path
    store = RestLivePilotArmStore(store_path)
    store.initialize()
    store.save_arm(
        RestLivePilotArm(
            armed=True,
            consumed=False,
            arm_date=now.date(),
            expires_at=expires_at,
            account_no=account_no,
            host_id=host_id,
            symbol=symbol,
            commit_hash=runtime_commit,
            nonce=nonce,
        ),
        created_at=now,
    )
    print(
        json.dumps(
            {
                "armed": True,
                "nonce": nonce,
                "symbol": symbol,
                "expires_at": expires_at.isoformat(timespec="seconds"),
                "next_step": (
                    "Set KIWOOM_REST_PILOT_ARM_NONCE to this nonce, restart the REST API runtime, "
                    "then explicitly start real autotrade with confirm_live=true. The restarted runtime remains STOPPED."
                ),
            },
            ensure_ascii=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
