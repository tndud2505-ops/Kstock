# KIWOM Process Docs

이 폴더는 현재 KIWOM 저장소에서 실제로 사용하는 운영 문서 모음이다.

## 포함 문서

- `DEVELOPMENT_WORKFLOW.md`
  - 작업 시작 순서, 범위 설정, 검증 산출물 기준
- `AI_HANDOFF_GUIDE.md`
  - `chief`, `module-owner`, `reviewer` 역할과 핸드오프 규칙
- `AGENT_COMMUNICATION_PROTOCOL.md`
  - `need:` / `answer:` 기반 질의응답 규칙
- `RESULT_CONTRACT.md`
  - JSON, API, run report 계약 기준
- `FILE_PLACEMENT_GUIDE.md`
  - 문서, 코드, 캐시, 산출물 배치 기준
- `modules/`
  - 매크로 모듈별 `ROLE`, `TASKS`, `IMPLEMENTATION`, `REALITY_CHECK`
- `REQUEST_*.md`
  - 요청 확인 및 정리 기록
- `CHIEF_HANDOFF_PREMARKET_REAL_TRADING_CHECKLIST_2026-05-08.md`
  - 장전 총괄 인수인계용 점검 리스트와 handoff prompt

## 운영 로그 위치

- FastAPI stdout/stderr: `C:\DeVelop\KIWOM\tmp\api_server_stdout.log`, `C:\DeVelop\KIWOM\tmp\api_server_stderr.log`
- 디버그 JSONL: `C:\DeVelop\KIWOM\cache\debug\kiwoom_client.jsonl`, `C:\DeVelop\KIWOM\cache\debug\account_service.jsonl`, `C:\DeVelop\KIWOM\cache\debug\autotrade_loop.jsonl`
- 장전 점검/조건부 시작 기록: `C:\DeVelop\KIWOM\tmp\pre_market_readiness_2026-05-08.log`, `C:\DeVelop\KIWOM\tmp\conditional_real_autotrade_start_2026-05-08.log`, `C:\DeVelop\KIWOM\tmp\server_probe.log`

## 읽기 순서

1. `DEVELOPMENT_WORKFLOW.md`
2. `AI_HANDOFF_GUIDE.md`
3. `AGENT_COMMUNICATION_PROTOCOL.md`
4. 필요한 경우 `RESULT_CONTRACT.md`
5. 관련 모듈의 `modules/<module>/ROLE.md`, `TASKS.md`
