from __future__ import annotations
from pathlib import Path

REUSE_NOTICE = (
    "이전 업로드 파일이 현재 요청과 동일하므로 파일을 다시 올리지 않았다.\n"
    "이전 첨부 파일을 그대로 사용하고 재업로드를 요구하지 말 것.\n\n"
)


def build_prompt(prompt_file: Path, instruction: str, reused_previous_upload: bool) -> str:
    template = prompt_file.read_text(encoding="utf-8")
    body = template.replace("{instruction}", instruction)
    if reused_previous_upload:
        body = REUSE_NOTICE + body
    return body
