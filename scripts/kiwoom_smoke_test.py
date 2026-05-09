from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from kiwoom_client import KiwoomClient  # noqa: E402


def mask_account(account_no: str) -> str:
    text = str(account_no or "").strip()
    if len(text) <= 4:
        return text
    return f"{text[:2]}{'*' * max(0, len(text) - 6)}{text[-4:]}"


def normalize_password(password: str) -> str | None:
    text = str(password or "").strip()
    if len(text) == 4 and text.isdigit():
        return text
    return None


def to_pretty_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Kiwoom OpenAPI connection/account smoke test",
    )
    parser.add_argument("--account", default=os.getenv("KIWOM_ACCOUNT_HINT", ""))
    parser.add_argument("--password", default=os.getenv("KIWOM_ACCOUNT_PW", ""))
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--skip-overview", action="store_true")
    parser.add_argument("--skip-account-window", action="store_true")
    args = parser.parse_args()

    client = KiwoomClient()

    print("[1] Backend status")
    print(to_pretty_json(client.backend_status()))

    print("\n[2] Login")
    client.login(timeout_sec=float(args.timeout))
    print(to_pretty_json(client.backend_status()))

    print("\n[2.5] Server kind")
    server_gubun = client.get_server_gubun() if hasattr(client, "get_server_gubun") else ""
    is_simulation = bool(hasattr(client, "is_simulation_server") and client.is_simulation_server())
    print(
        to_pretty_json(
            {
                "server_gubun": server_gubun,
                "simulation_server": is_simulation,
                "real_server": not is_simulation,
            }
        )
    )

    if (not args.skip_account_window) and (not is_simulation) and hasattr(client, "show_account_window"):
        print("\n[2.6] Account password window")
        print("Real server detected. Complete registration in the KHOpenAPI account window, then close it.")
        client.show_account_window()
        print("Account password window closed.")

    print("\n[3] Account list")
    accounts = client.get_account_numbers()
    masked_accounts = [mask_account(x) for x in accounts]
    print(to_pretty_json({"count": len(accounts), "accounts": masked_accounts}))

    if not accounts:
        print("\n[FAIL] Connected, but no accounts were returned.")
        return 2

    password = normalize_password(args.password)
    if args.skip_overview or password is None:
        reason = "skip flag" if args.skip_overview else "password missing or invalid"
        print(f"\n[4] Account overview skipped: {reason}")
        return 0

    target_account = str(args.account or "").strip()
    if target_account:
        matched = next((acc for acc in accounts if acc == target_account or acc.startswith(target_account)), None)
        if matched:
            target_account = matched
        else:
            print("\n[WARN] Requested account hint was not found. Falling back to the first account.")
            target_account = accounts[0]
    else:
        target_account = accounts[0]

    print("\n[4] Account overview")
    overview = client.get_account_overview(account_no=target_account, password=password)
    payload = {
        "account_no": mask_account(target_account),
        **overview,
    }
    print(to_pretty_json(payload))

    has_any_balance_field = any(
        payload.get(key) is not None
        for key in (
            "deposit",
            "orderable_cash",
            "withdrawable_cash",
            "d2_estimated_cash",
            "total_eval_amount",
        )
    )
    if not has_any_balance_field:
        print("\n[WARN] Login/account lookup worked, but account overview fields came back empty.")
        return 3

    print("\n[PASS] Login, account list, and account overview all responded.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
