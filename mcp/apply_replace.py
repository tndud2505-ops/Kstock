from __future__ import annotations
import shutil
from pathlib import Path
from similarity_matcher import best_match

ALLOWED_RESULT_EXTS = {".c", ".h", ".hpp", ".cpp", ".txt", ".md", ".json", ".xml", ".yaml", ".yml"}


def list_target_files(target_folder: Path, recursive: bool) -> list[Path]:
    it = target_folder.rglob("*") if recursive else target_folder.glob("*")
    return [p for p in it if p.is_file()]


def list_result_files(extract_dir: Path) -> list[Path]:
    return [p for p in extract_dir.rglob("*") if p.is_file() and p.suffix.lower() in ALLOWED_RESULT_EXTS]


def apply_results(extract_dir: Path, target_folder: Path, recursive: bool, logger):
    result_files = list_result_files(extract_dir)
    targets = list_target_files(target_folder, recursive)
    applied = []
    skipped = []
    by_ext = {}
    for t in targets:
        by_ext.setdefault(t.suffix.lower(), []).append(t)
    for src in result_files:
        candidates = by_ext.get(src.suffix.lower(), [])
        if not candidates:
            logger.info(f"건너뜀: {src.name} (같은 확장자 대상 없음)")
            skipped.append((src, None, 0.0, 0.0))
            continue
        match = best_match(src, candidates)
        best = match["best"]
        best_score = match["best_score"]
        second_score = match["second_score"]
        logger.info(f"매칭 후보: src={src.name}, best={best.name if best else None}, best_score={best_score:.3f}, second_score={second_score:.3f}")
        if not match["accept"] or best is None:
            logger.info(f"건너뜀: {src.name} (매칭 실패, 최고점수={best_score:.3f}, 2등점수={second_score:.3f})")
            skipped.append((src, best, best_score, second_score))
            continue
        shutil.copy2(src, best)
        logger.info(f"덮어씀: {src.name} -> {best.name} (score={best_score:.3f})")
        applied.append((src, best, best_score))
    return applied, skipped
