from __future__ import annotations
import shutil
import tempfile
import time
import zipfile
from pathlib import Path

ZIP_NAME_HINTS = ("commented", "bundle", "chatgpt", "edited", "review", "result", "modified", "final")
DIRECT_RESULT_EXTS = {".c", ".h", ".hpp", ".cpp", ".txt", ".md", ".json", ".xml", ".yaml", ".yml"}


def _score_zip(path: Path):
    name = path.name.lower()
    bonus = sum(1 for hint in ZIP_NAME_HINTS if hint in name)
    return (bonus, path.stat().st_mtime)


def latest_zip(downloads_dir: Path) -> Path | None:
    zips = [p for p in downloads_dir.iterdir() if p.is_file() and p.suffix.lower() == ".zip"]
    if not zips:
        return None
    zips.sort(key=_score_zip, reverse=True)
    return zips[0]


def wait_for_new_zip(downloads_dir: Path, after_ts: float, timeout_seconds: int) -> Path | None:
    end = time.time() + timeout_seconds
    seen = set()
    while time.time() < end:
        z = latest_zip(downloads_dir)
        if z and z.stat().st_mtime >= after_ts and z not in seen:
            return z
        time.sleep(1.0)
    return None


def extract_zip_to_temp(zip_path: Path) -> Path:
    out_dir = Path(tempfile.mkdtemp(prefix="agpt_extract_"))
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(out_dir)
    return out_dir


def stage_direct_results(downloads_dir: Path) -> Path:
    out_dir = Path(tempfile.mkdtemp(prefix="agpt_direct_"))
    copied = 0
    for p in downloads_dir.iterdir():
        if p.is_file() and p.suffix.lower() in DIRECT_RESULT_EXTS:
            shutil.copy2(p, out_dir / p.name)
            copied += 1
    return out_dir if copied else out_dir
