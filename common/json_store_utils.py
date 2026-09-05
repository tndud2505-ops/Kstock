from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from common.debug_utils import append_jsonl_debug
from common.json_safety import dumps_json_safe, make_json_safe


class JsonStoreUnavailableError(RuntimeError):
    """Raised when a safety-critical JSON store cannot be recovered."""


_PATH_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.RLock] = {}


def _path_lock_key(path: str | Path) -> str:
    key = str(Path(path).resolve(strict=False))
    return key.casefold() if os.name == "nt" else key


@contextmanager
def json_path_lock(path: str | Path) -> Iterator[None]:
    key = _path_lock_key(path)
    with _PATH_LOCKS_GUARD:
        lock = _PATH_LOCKS.setdefault(key, threading.RLock())
    with lock:
        yield


def _json_safe(value: Any) -> Any:
    return make_json_safe(value)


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


def load_json_dict(
    path: str | Path,
    *,
    default: dict[str, Any],
    module_name: str,
    fail_on_unrecoverable: bool = False,
) -> dict[str, Any]:
    target = Path(path)
    with json_path_lock(target):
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
                        dumps_json_safe(backup_payload, ensure_ascii=False, indent=2),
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
                    if fail_on_unrecoverable:
                        raise JsonStoreUnavailableError(f"unrecoverable JSON store: {target}") from backup_exc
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
            if fail_on_unrecoverable:
                raise JsonStoreUnavailableError(f"unrecoverable JSON store: {target}") from exc
            return dict(default)


def save_json_dict(path: str | Path, data: dict[str, Any], *, module_name: str) -> None:
    target = Path(path)
    normalized = _json_safe(data)
    payload = dumps_json_safe(normalized, ensure_ascii=False, indent=2)
    with json_path_lock(target):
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


def update_json_dict(
    path: str | Path,
    *,
    default: dict[str, Any],
    module_name: str,
    update: Callable[[dict[str, Any]], dict[str, Any] | None],
    fail_on_unrecoverable: bool = False,
) -> dict[str, Any]:
    target = Path(path)
    with json_path_lock(target):
        current = load_json_dict(
            target,
            default=default,
            module_name=module_name,
            fail_on_unrecoverable=fail_on_unrecoverable,
        )
        working = dict(current)
        updated = update(working)
        result = working if updated is None else updated
        if not isinstance(result, dict):
            raise TypeError("json_store_update_root_not_object")
        save_json_dict(target, result, module_name=module_name)
        return dict(result)
