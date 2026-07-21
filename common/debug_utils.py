from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from common.json_safety import make_json_safe


def append_jsonl_debug(module_name: str, event: str, payload: Dict[str, Any] | None = None) -> None:
    try:
        root = Path(__file__).resolve().parent.parent / "cache" / "debug"
        root.mkdir(parents=True, exist_ok=True)
        rec: Dict[str, Any] = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "module": module_name,
            "event": event,
        }
        if payload:
            rec.update(make_json_safe(payload))
        with (root / f"{module_name}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(make_json_safe(rec), ensure_ascii=False) + "\n")
    except Exception:
        pass
