# KIWOM Process Docs

현재 저장소에서 실제로 운영 기준으로 사용하는 프로세스 문서 모음이다.

## 포함 문서

- `DEVELOPMENT_WORKFLOW.md`
  - 작업 시작 순서, 범위 설정, 검증 산출물 기준
- `AI_HANDOFF_GUIDE.md`
  - `chief`, `module-owner`, `reviewer` 역할과 핸드오프 규칙
- `AGENT_COMMUNICATION_PROTOCOL.md`
  - `need:` / `answer:` 기반 질의응답 규칙
- `REVIEW_ORCHESTRATION_STANDARD.md`
  - 에이전트 분해 기준, 분야별 리뷰 분리, 승인 전 반복 규칙
- `AUTOTRADE_PREMARKET_READINESS_AND_AUTOSTART.md`
  - 실매매 출근 전 체크리스트, readiness 기준, 조건부 자동 시작 절차
- `CHIEF_HANDOFF_PREMARKET_REAL_TRADING_CHECKLIST_2026-05-08.md`
  - 날짜 기준 handoff 기록. 현재도 참고 가능한 go/no-go와 hang 점검 기준이 있지만 상태값은 역사적 스냅샷으로 읽는다.
- `INITIAL_SESSION_GUIDE_AND_ROOT_CAUSE_2026-05-15.md`
  - 반복 로그인, stuck scan refresh, 세션 중복 진입 원인 기록. 현재 코드는 일부 완화가 반영되어 있어 역사적 원인 분석과 복구 참고용으로 읽는다.
- `RESULT_CONTRACT.md`
  - JSON, API, run report 계약 기준
- `FILE_PLACEMENT_GUIDE.md`
  - 문서, 코드, 캐시, 산출물 배치 기준
- `modules/`
  - 매크로 모듈별 `ROLE`, `TASKS`, `IMPLEMENTATION`, `REALITY_CHECK`

## 운영 로그 위치

- FastAPI stdout/stderr
  - `C:\DeVelop\KIWOM\tmp\api_server_stdout.log`
  - `C:\DeVelop\KIWOM\tmp\api_server_stderr.log`
- 디버그 JSONL
  - `C:\DeVelop\KIWOM\cache\debug\kiwoom_client.jsonl`
  - `C:\DeVelop\KIWOM\cache\debug\account_service.jsonl`
  - `C:\DeVelop\KIWOM\cache\debug\autotrade_loop.jsonl`
- 사전 점검/조건부 시작 로그
  - `C:\DeVelop\KIWOM\tmp\pre_market_readiness_YYYY-MM-DD.log`
  - `C:\DeVelop\KIWOM\tmp\conditional_real_autotrade_start_YYYY-MM-DD.log`

## 읽기 순서

1. `DEVELOPMENT_WORKFLOW.md`
2. `AI_HANDOFF_GUIDE.md`
3. `AGENT_COMMUNICATION_PROTOCOL.md`
4. `REVIEW_ORCHESTRATION_STANDARD.md`
5. 실매매 운영을 다룰 때는 `AUTOTRADE_PREMARKET_READINESS_AND_AUTOSTART.md`
6. 필요 시 `RESULT_CONTRACT.md`
