from __future__ import annotations

import json
import sys


def main(argv: list[str] | None = None) -> int:
    del argv
    print(
        json.dumps(
            {
                "ok": False,
                "status": "legacy_removed",
                "reason": "longterm daily backfill batch export was removed with the legacy expansion flow",
                "next_step": "use scripts/audit_longterm_universe.py for manual-universe integrity checks",
            },
            ensure_ascii=False,
        )
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
