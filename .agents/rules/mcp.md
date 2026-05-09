---
trigger: always_on
---

# Antigravity용 ChatGPT Web 자동화 최종 구조 (CLI + MCP)

## 목적
Antigravity가 사람 대신 로컬 CLI 또는 MCP tool을 호출해서 아래를 자동 수행한다.

1. 대상 프로젝트 폴더에서 업로드 파일 수집
2. ChatGPT Web(CDP 연결)에 파일 첨부 + 프롬프트 전송
3. ChatGPT가 반환한 zip 또는 직접 다운로드된 소스 파일 수집
4. 프로젝트 폴더 전체를 대상으로 유사도 매칭
5. 기준 점수 이상이면 자동 덮어쓰기
6. 전 과정 상태머신과 로그 저장

## 버릴 것
- 전역 단축키
- 활성 탐색기 창 의존
- Playwright 자체 persistent profile 실행 방식
- 최신 파일 1개만 올리는 단순 모드

## 채택할 것
- CDP 연결 방식만 사용
- CLI가 전체 오케스트레이션 담당
- MCP는 CLI를 감싼 래퍼 역할
- 업로드 대상은 폴더 전체 또는 명시 파일 집합
- GPT에는 항상 zip 반환을 강제
- 최근 업로드 파일 세트에 변경이 없으면 재업로드 생략
- 생략 시 프롬프트에 "이전 업로드 파일 그대로 사용, 재업로드 요구 금지" 문구 삽입

## 상태머신
정상 상태:
- IDLE
- CDP_CONNECTED
- FILES_COLLECTED
- FILES_UPLOADED
- PROMPT_SENT
- WAITING_DOWNLOAD
- ZIP_FOUND
- EXTRACTED
- MATCHED
- APPLIED
- DONE

에러 상태:
- CDP_CONNECT_FAILED
- NO_CHATGPT_TAB
- FILE_COLLECTION_EMPTY
- UPLOAD_FAILED
- PROMPT_FAILED
- DOWNLOAD_TIMEOUT
- ZIP_INVALID
- MATCH_SKIPPED
- APPLY_PARTIAL
- APPLY_FAILED

## 권장 폴더 구성
```text
agpt_cli_mcp_final/
  agpt_runner.py
  browser_bridge.py
  prompt_builder.py
  download_collector.py
  similarity_matcher.py
  apply_replace.py
  job_logger.py
  mcp_server.py
  start_cdp_browser.bat
  run_agpt_loop.bat
  chatgpt_prompt_template.txt
```

## CLI 사용 예시
### 전체 실행
```powershell
py -3 agpt_runner.py ^
  run ^
  --cdp-url http://127.0.0.1:9222 ^
  --chat-url https://chatgpt.com/ ^
  --target-folder "D:\ASEC_Project\MiddleWare\MobaseMW\codegen\CAN_INPUT_OUTPUT\Import_c_h_file" ^
  --prompt-file ".\chatgpt_prompt_template.txt" ^
  --instruction "첨부된 C/H 파일에 주석 보강 및 일관성 정리" ^
  --downloads-dir "%USERPROFILE%\Downloads" ^
  --wait-seconds 180 ^
  --recursive
```

### 업로드만
```powershell
py -3 agpt_runner.py send --target-folder "D:\proj\target" --prompt-file .\chatgpt_prompt_template.txt --instruction "주석 보강"
```

### 적용만
```powershell
py -3 agpt_runner.py apply --target-folder "D:\proj\target" --downloads-dir "%USERPROFILE%\Downloads" --recursive
```

## MCP Tool 설계
Antigravity에서 MCP로 쓰려면 아래 3개 tool이면 충분하다.

### 1. `agpt_run`
입력:
```json
{
  "target_folder": "D:/proj/target",
  "prompt_file": "D:/prompts/chatgpt_prompt_template.txt",
  "instruction": "첨부된 파일들 수정",
  "downloads_dir": "C:/Users/local-user/Downloads",
  "recursive": true,
  "wait_seconds": 180,
  "skip_reupload_if_same": true
}
```
출력:
```json
{
  "ok": true,
  "job_id": "20260415_235959",
  "state": "DONE",
  "uploaded": false,
  "downloaded_zip": "C:/Users/local-user/Downloads/result_bundle.zip",
  "applied_count": 7,
  "skipped_count": 1,
  "log_file": "D:/tool/agpt_runner.log"
}
```

### 2. `agpt_send`
입력:
```json
{
  "target_folder": "D:/proj/target",
  "prompt_file": "D:/prompts/chatgpt_prompt_template.txt",
  "instruction": "주석 보강",
  "skip_reupload_if_same": true
}
```

### 3. `agpt_apply`
입력:
```json
{
  "target_folder": "D:/proj/target",
  "downloads_dir": "C:/Users/local-user/Downloads",
  "recursive": true
}
```

## GPT 송수신 고려 사항
- 브라우저는 사용자가 미리 디버그 모드로 실행하고 ChatGPT 로그인 상태여야 한다.
- 업로드는 `input[type=file]` 우선, 실패 시 file chooser fallback.
- 프롬프트는 항상 zip 반환을 강제한다.
- 최근 업로드 파일 세트가 같으면 재업로드하지 않고 프롬프트에 재사용 문구를 자동 추가한다.
- 다운로드는 최신 zip + Downloads 루트의 직접 다운로드 `.c/.h`도 함께 본다.

## 프롬프트 템플릿 규칙
- 결과는 반드시 zip 하나
- zip 안에는 수정된 파일만
- 가능하면 원본 파일명 유지
- 불가 시 `_edited`, `_commented`, `_fixed`, `_updated` 중 하나만 suffix 허용
- 응답 본문 첫 줄 `RESULT_ZIP_READY`
- 응답 본문에 MANIFEST 출력

## 최근 업로드 재사용 로직
같은 실행 세션 내에서 아래 해시가 동일하면 업로드 생략:
- 상대경로
- 파일 크기
- mtime_ns

업로드 생략 시 프롬프트 앞에 아래 문구 추가:
```text
이전 업로드 파일이 현재 요청과 동일하므로 파일을 다시 올리지 않았다.
이전 첨부 파일을 그대로 사용하고 재업로드를 요구하지 말 것.
```

## 유사도 매칭 규칙
1. 같은 확장자끼리만 비교
2. 파일명 normalize
3. SequenceMatcher + prefix ratio + token overlap로 점수 계산
4. 최고 점수와 2등 점수 비교
5. 아래 기준이면 덮어쓰기:
   - `best >= 0.90`
   - 또는 `best >= 0.78` 이고 `(best - second) >= 0.12`
6. 그 외는 스킵

## 로그 예시
```text
STATE=FILES_COLLECTED count=8 folder=D:\proj\target
STATE=FILES_UPLOADED count=8
STATE=PROMPT_SENT
STATE=WAITING_DOWNLOAD timeout=180
STATE=ZIP_FOUND path=C:\Users\local-user\Downloads\result_bundle.zip
STATE=EXTRACTED files=7
매칭 후보: src=CAN_Interface_Internal_Common_commented.c, best=CAN_Interface_Internal_Common.c, best_score=0.993, second_score=0.215
덮어씀: CAN_Interface_Internal_Common_commented.c -> CAN_Interface_Internal_Common.c (score=0.993)
STATE=APPLIED applied=7 skipped=1
STATE=DONE
```

## 가상 검토 시나리오 12개
1. CDP 연결 성공, ChatGPT 탭 있음, 폴더 업로드 정상, zip 다운로드 정상, 8개 중 8개 반영.
2. CDP 연결 성공, ChatGPT 탭 없음, 새 탭 열기 성공 후 진행.
3. 업로드 파일 세트가 직전 요청과 동일, 재업로드 생략, 프롬프트만 전송.
4. 결과가 zip 없이 직접 `.c/.h`만 다운로드된 경우, 루트 파일로 매칭하여 적용.
5. zip 내부 파일명에 `_commented` suffix가 붙은 경우 normalize 후 기존 파일 매칭.
6. 확장자는 같지만 후보 두 개가 매우 비슷해 차이가 작은 경우 MATCH_SKIPPED.
7. Downloads에 오래된 zip이 남아 있어도 힌트 이름 + 최신 mtime 기준으로 최신 결과 선택.
8. 결과 zip은 받았지만 내부 파일이 0개인 경우 ZIP_INVALID.
9. 동일 실행 세션에서 두 번째 요청 시 일부 파일만 수정되었고 재업로드 필요하면 업로드 재실행.
10. 대상 폴더 하위 폴더에 원본이 있는 경우 recursive 탐색으로 덮어쓰기.
11. ChatGPT 응답은 왔지만 다운로드가 180초 안에 생기지 않으면 DOWNLOAD_TIMEOUT.
12. 10개 중 7개는 기준 이상 매칭, 3개는 기준 미달이면 APPLY_PARTIAL.

## Antigravity 연동 추천
- Antigravity가 자연어 명령을 받으면 내부 룰로 `agpt_run` tool 호출
- 사용자가 경로/요청만 말하면 됨
- MCP 서버는 단일 job 실행 결과를 JSON으로 반환
- 상세 로그는 파일로 남기고 Antigravity엔 요약만 반환
