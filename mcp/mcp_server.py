"""
Minimal MCP-style wrapper concept.
실사용 시 사용하는 MCP SDK에 맞춰 tool 등록부만 교체하면 된다.
이 파일은 입력 JSON -> agpt_runner 호출 결과 JSON 반환의 기준 형태를 보여준다.
"""
from __future__ import annotations
import json
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
RUNNER = BASE / "agpt_runner.py"


def _run_cli(args: list[str]) -> dict:
    cmd = [sys.executable, str(RUNNER)] + args
    p = subprocess.run(cmd, capture_output=True, text=True)
    try:
        payload = json.loads((p.stdout or "{}").strip().splitlines()[-1])
    except Exception:
        payload = {"ok": False, "state": "CLI_PARSE_FAILED", "stdout": p.stdout, "stderr": p.stderr}
    payload["exit_code"] = p.returncode
    return payload


def agpt_run(target_folder: str, prompt_file: str, instruction: str, downloads_dir: str, recursive: bool = True, wait_seconds: int = 180, skip_reupload_if_same: bool = True):
    args = [
        "run",
        "--target-folder", target_folder,
        "--prompt-file", prompt_file,
        "--instruction", instruction,
        "--downloads-dir", downloads_dir,
        "--wait-seconds", str(wait_seconds),
    ]
    if recursive:
        args.append("--recursive")
    if skip_reupload_if_same:
        args.append("--skip-reupload-if-same")
    return _run_cli(args)


def agpt_send(target_folder: str, prompt_file: str, instruction: str, skip_reupload_if_same: bool = True):
    args = [
        "send",
        "--target-folder", target_folder,
        "--prompt-file", prompt_file,
        "--instruction", instruction,
    ]
    if skip_reupload_if_same:
        args.append("--skip-reupload-if-same")
    return _run_cli(args)


def agpt_apply(target_folder: str, downloads_dir: str, recursive: bool = True):
    args = [
        "apply",
        "--target-folder", target_folder,
        "--downloads-dir", downloads_dir,
    ]
    if recursive:
        args.append("--recursive")
    return _run_cli(args)
