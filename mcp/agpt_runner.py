from __future__ import annotations
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

from apply_replace import apply_results
from browser_bridge import BrowserBridge, CHATGPT_URL_DEFAULT
from download_collector import extract_zip_to_temp, latest_zip, stage_direct_results, wait_for_new_zip
from job_logger import job_id_now, log_state, setup_logger
from prompt_builder import build_prompt

ALLOWED_UPLOAD_EXTS = {".pdf", ".xlsx", ".csv", ".docx", ".txt", ".png", ".jpg", ".jpeg", ".zip", ".c", ".h", ".hpp", ".cpp", ".md", ".json", ".xml", ".yml", ".yaml"}
STATE_FILE = Path(__file__).resolve().parent / ".agpt_last_upload_state.json"


def collect_files(folder: Path) -> list[Path]:
    return sorted([p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in ALLOWED_UPLOAD_EXTS], key=lambda x: x.name.lower())


def files_signature(folder: Path, files: list[Path]) -> str:
    h = hashlib.sha256()
    for f in files:
        st = f.stat()
        rel = f.relative_to(folder)
        h.update(str(rel).encode("utf-8", "ignore"))
        h.update(str(st.st_size).encode())
        h.update(str(st.st_mtime_ns).encode())
    return h.hexdigest()


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_state(data: dict):
    STATE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def run_send(args, logger):
    folder = Path(args.target_folder)
    files = collect_files(folder)
    if not files:
        log_state(logger, "FILE_COLLECTION_EMPTY", folder=str(folder))
        return {"ok": False, "state": "FILE_COLLECTION_EMPTY"}
    log_state(logger, "FILES_COLLECTED", count=len(files), folder=str(folder))
    current_sig = files_signature(folder, files)
    prev = load_state()
    reused = bool(args.skip_reupload_if_same and prev.get("target_folder") == str(folder) and prev.get("signature") == current_sig)
    prompt = build_prompt(Path(args.prompt_file), args.instruction, reused_previous_upload=reused)
    with BrowserBridge(args.cdp_url, args.chat_url, logger) as bridge:
        log_state(logger, "CDP_CONNECTED", cdp_url=args.cdp_url)
        if not reused:
            if not bridge.upload_files(files):
                log_state(logger, "UPLOAD_FAILED", count=len(files))
                return {"ok": False, "state": "UPLOAD_FAILED"}
            log_state(logger, "FILES_UPLOADED", count=len(files))
            save_state({"target_folder": str(folder), "signature": current_sig, "ts": time.time()})
        else:
            logger.info("최근 업로드 파일 세트와 동일하여 재업로드를 생략합니다.")
        if not bridge.send_prompt(prompt):
            log_state(logger, "PROMPT_FAILED")
            return {"ok": False, "state": "PROMPT_FAILED"}
        log_state(logger, "PROMPT_SENT", reused_previous_upload=reused)
    return {"ok": True, "state": "PROMPT_SENT", "uploaded": not reused, "file_count": len(files)}


def run_apply(args, logger):
    downloads_dir = Path(args.downloads_dir)
    target_folder = Path(args.target_folder)
    zip_path = latest_zip(downloads_dir)
    if zip_path:
        log_state(logger, "ZIP_FOUND", path=str(zip_path))
        extract_dir = extract_zip_to_temp(zip_path)
        log_state(logger, "EXTRACTED", path=str(extract_dir))
    else:
        extract_dir = stage_direct_results(downloads_dir)
        log_state(logger, "EXTRACTED", path=str(extract_dir), mode="direct_results")
    applied, skipped = apply_results(extract_dir, target_folder, args.recursive, logger)
    state = "DONE" if applied and not skipped else ("APPLY_PARTIAL" if applied else "MATCH_SKIPPED")
    log_state(logger, "APPLIED", applied=len(applied), skipped=len(skipped))
    log_state(logger, state)
    return {"ok": bool(applied), "state": state, "applied_count": len(applied), "skipped_count": len(skipped)}


def run_full(args, logger):
    after_ts = time.time()
    send_result = run_send(args, logger)
    if not send_result.get("ok"):
        return send_result
    log_state(logger, "WAITING_DOWNLOAD", timeout=args.wait_seconds)
    zip_path = wait_for_new_zip(Path(args.downloads_dir), after_ts, args.wait_seconds)
    if not zip_path:
        log_state(logger, "DOWNLOAD_TIMEOUT", timeout=args.wait_seconds)
        return {"ok": False, "state": "DOWNLOAD_TIMEOUT"}
    log_state(logger, "ZIP_FOUND", path=str(zip_path))
    extract_dir = extract_zip_to_temp(zip_path)
    log_state(logger, "EXTRACTED", path=str(extract_dir))
    applied, skipped = apply_results(extract_dir, Path(args.target_folder), args.recursive, logger)
    state = "DONE" if applied and not skipped else ("APPLY_PARTIAL" if applied else "MATCH_SKIPPED")
    log_state(logger, "APPLIED", applied=len(applied), skipped=len(skipped))
    log_state(logger, state)
    return {
        "ok": bool(applied),
        "state": state,
        "uploaded": send_result.get("uploaded"),
        "downloaded_zip": str(zip_path),
        "applied_count": len(applied),
        "skipped_count": len(skipped),
    }


def make_parser():
    p = argparse.ArgumentParser(description="Antigravity-friendly ChatGPT CDP automation runner")
    sub = p.add_subparsers(dest="command", required=True)

    def add_common(sp):
        sp.add_argument("--cdp-url", default="http://127.0.0.1:9222")
        sp.add_argument("--chat-url", default=CHATGPT_URL_DEFAULT)
        sp.add_argument("--target-folder", required=True)
        sp.add_argument("--prompt-file", default=str(Path(__file__).resolve().parent / "chatgpt_prompt_template.txt"))
        sp.add_argument("--instruction", default="첨부 파일 기준으로 요청 작업 수행")
        sp.add_argument("--downloads-dir", default=str(Path.home() / "Downloads"))
        sp.add_argument("--wait-seconds", type=int, default=180)
        sp.add_argument("--skip-reupload-if-same", action="store_true")
        sp.add_argument("--recursive", action="store_true")
        sp.add_argument("--log-file", default=str(Path(__file__).resolve().parent / "agpt_runner.log"))

    add_common(sub.add_parser("run"))
    add_common(sub.add_parser("send"))
    add_common(sub.add_parser("apply"))
    return p


def main():
    args = make_parser().parse_args()
    logger = setup_logger(Path(args.log_file))
    log_state(logger, "IDLE", command=args.command)
    if args.command == "send":
        result = run_send(args, logger)
    elif args.command == "apply":
        result = run_apply(args, logger)
    else:
        result = run_full(args, logger)
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(0 if result.get("ok") else 1)


if __name__ == "__main__":
    main()
