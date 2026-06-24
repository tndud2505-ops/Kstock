from __future__ import annotations

import json
import math
import os
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from common.debug_utils import append_jsonl_debug


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, tuple):
        return [_json_safe(item) for item in value]
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    return value


def _backup_path(path: Path) -> Path:
    return path.with_name(f"{path.stem}.bak{path.suffix}")


def _corrupt_copy_path(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return path.with_name(f"{path.stem}.corrupt.{stamp}{path.suffix}")


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.stem}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        last_error: PermissionError | None = None
        for attempt in range(6):
            try:
                os.replace(temp_path, path)
                break
            except PermissionError as exc:
                last_error = exc
                if attempt >= 5:
                    raise
                time.sleep(0.05 * (attempt + 1))
        if last_error is not None and not path.exists():
            raise last_error
    except BaseException:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise


def load_json_dict(path: str | Path, *, default: dict[str, Any], module_name: str) -> dict[str, Any]:
    target = Path(path)
    if not target.exists():
        return dict(default)
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("json_store_root_not_object")
        return payload
    except Exception as exc:
        corrupt_copy = None
        try:
            corrupt_copy = _corrupt_copy_path(target)
            shutil.copyfile(target, corrupt_copy)
        except Exception:
            corrupt_copy = None

        backup_path = _backup_path(target)
        if backup_path.exists():
            try:
                backup_payload = json.loads(backup_path.read_text(encoding="utf-8"))
                if not isinstance(backup_payload, dict):
                    raise ValueError("json_store_backup_root_not_object")
                _atomic_write_text(
                    target,
                    json.dumps(_json_safe(backup_payload), ensure_ascii=False, indent=2),
                )
                append_jsonl_debug(
                    module_name,
                    "json_store_load_recovered_from_backup",
                    {
                        "path": str(target),
                        "backup_path": str(backup_path),
                        "corrupt_copy_path": str(corrupt_copy) if corrupt_copy else None,
                        "error": str(exc),
                    },
                )
                return backup_payload
            except Exception as backup_exc:
                append_jsonl_debug(
                    module_name,
                    "json_store_load_failed",
                    {
                        "path": str(target),
                        "backup_path": str(backup_path),
                        "corrupt_copy_path": str(corrupt_copy) if corrupt_copy else None,
                        "error": str(exc),
                        "backup_error": str(backup_exc),
                    },
                )
                return dict(default)

        append_jsonl_debug(
            module_name,
            "json_store_load_failed",
            {
                "path": str(target),
                "backup_path": str(backup_path),
                "corrupt_copy_path": str(corrupt_copy) if corrupt_copy else None,
                "error": str(exc),
            },
        )
        return dict(default)


def save_json_dict(path: str | Path, data: dict[str, Any], *, module_name: str) -> None:
    target = Path(path)
    normalized = _json_safe(data)
    payload = json.dumps(normalized, ensure_ascii=False, indent=2)
    try:
        _atomic_write_text(target, payload)
    except Exception as exc:
        append_jsonl_debug(
            module_name,
            "json_store_save_failed",
            {
                "path": str(target),
                "error": str(exc),
            },
        )
        raise

    backup_path = _backup_path(target)
    try:
        shutil.copyfile(target, backup_path)
    except Exception as exc:
        append_jsonl_debug(
            module_name,
            "json_store_backup_failed",
            {
                "path": str(target),
                "backup_path": str(backup_path),
                "error": str(exc),
            },
        )
