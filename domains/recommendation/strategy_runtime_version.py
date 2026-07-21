from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_KST = timezone(timedelta(hours=9))
_RUNTIME_STARTED_AT = datetime.now(_KST).isoformat(timespec="seconds")
_RUNTIME_GENERATION = 1


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def strategy_code_version(root: Path | None = None) -> str:
    base = root or _project_root()
    paths = [
        base / "domains" / "recommendation",
        base / "domains" / "analysis_gateway",
        base / "domains" / "execution",
        base / "domains" / "risk",
        base / "platform" / "api" / "web_shell_service.py",
    ]
    digest = hashlib.sha256()
    for path in paths:
        if path.is_file():
            stat = path.stat()
            digest.update(str(path.relative_to(base)).encode("utf-8"))
            digest.update(str(int(stat.st_mtime)).encode("ascii"))
            digest.update(str(stat.st_size).encode("ascii"))
            continue
        if path.is_dir():
            for child in sorted(path.rglob("*.py")):
                if "__pycache__" in child.parts:
                    continue
                stat = child.stat()
                digest.update(str(child.relative_to(base)).encode("utf-8"))
                digest.update(str(int(stat.st_mtime)).encode("ascii"))
                digest.update(str(stat.st_size).encode("ascii"))
    return digest.hexdigest()[:12]


def runtime_metadata(state: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = dict(state or {})
    return {
        "strategy_code_version": strategy_code_version(),
        "runtime_generation": int(payload.get("runtime_generation") or _RUNTIME_GENERATION),
        "runtime_started_at": payload.get("runtime_started_at") or _RUNTIME_STARTED_AT,
        "last_reload_at": payload.get("last_strategy_reload_at"),
    }


def next_runtime_generation(current: int | None = None) -> int:
    global _RUNTIME_GENERATION
    base = int(current or _RUNTIME_GENERATION or 1)
    _RUNTIME_GENERATION = max(_RUNTIME_GENERATION + 1, base + 1)
    return _RUNTIME_GENERATION
