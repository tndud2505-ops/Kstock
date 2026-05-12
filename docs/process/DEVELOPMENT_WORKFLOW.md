# KIWOM Development Workflow

이 문서는 `C:\DeVelop\KIWOM` 저장소에서 작업을 시작할 때 먼저 확인해야 할 범위, 경계, 검증 위치를 정리한다.

## 목표

1. 구현 전에 현재 구조와 계약을 먼저 확인한다.
2. 변경 범위를 매크로 모듈 단위로 고정한다.
3. 계약 변경이 있으면 코드보다 먼저 문서에 반영한다.
4. 실행 결과와 검증 증거를 `output/` 아래에 남긴다.

## 먼저 읽을 문서

1. `docs/README.md`
2. `docs/architecture/project_structure_and_dataflow.md`
3. `docs/process/RESULT_CONTRACT.md`
4. `docs/process/AGENT_COMMUNICATION_PROTOCOL.md`
5. `docs/process/REVIEW_ORCHESTRATION_STANDARD.md`
6. `docs/process/DISCORD_REMOTE_AUTOTRADE_RUNBOOK.md`
7. `docs/process/AUTOTRADE_PREMARKET_READINESS_AND_AUTOSTART.md`

`docs/archive/*`는 참고용이다. 현재 문서와 충돌하면 `docs/process`, `docs/architecture`, `KIWOMWEB`, `platform/api` 기준을 우선한다.

## 매크로 모듈

1. `desktop-runtime`
   - 소유 범위: `app.py`, `app/bootstrap/*`, `ui/*`
2. `web-frontend`
   - 소유 범위: `KIWOMWEB/src/*`, `KIWOMWEB/public/*`
3. `broker-integration`
   - 소유 범위: `kiwoom_client.py`, `domains/execution/account_service_application.py`, `domains/execution/broker_client_infra.py`
4. `scan-analysis`
   - 소유 범위: `domains/scan/*`, `domains/rs/*`, `domains/chart/*`, `domains/universe/*`, `shared/analysis/*`
5. `decisioning-trading`
   - 소유 범위: `domains/recommendation/*`, `domains/analysis_gateway/*`, `domains/execution/*`, `domains/position/*`, `domains/risk/*`, `domains/autotrade/*`
6. `platform-contracts`
   - 소유 범위: `platform/*`, `storage/*`, `domains/events/*`, `domains/watchlist/*`, `shared/models/*`, `shared/config/*`

## 기본 원칙

1. 한 작업은 가능하면 하나의 매크로 모듈에 집중한다.
2. API, JSON, 파일 구조 계약이 바뀌면 `docs/process/RESULT_CONTRACT.md`를 먼저 갱신한다.
3. `storage/*`, `logic/*`, `services/*` 같은 호환 래퍼는 신규 기준 경로가 아니며 필요 최소한으로만 유지한다.
4. `cache/`는 런타임 상태, `data/`는 입력 데이터, `output/`은 검증 산출물로 구분한다.
5. `node_modules/`, `.venv/`, `dist/` 같은 생성물은 직접 수정하지 않는다.

## 작업 체크리스트

1. 현재 작업의 `task_id`와 목표를 정한다.
2. 영향 받는 매크로 모듈을 1차로 고정한다.
3. 관련 문서와 진입 파일을 확인한다.
4. 계약 변경 여부를 먼저 판단한다.
5. 검증 범위를 `unit / contract / service / e2e` 중 어디까지 할지 정한다.
6. 교차 모듈 조율이 필요하면 `docs/process/AGENT_COMMUNICATION_PROTOCOL.md`를 따른다.

## 권장 산출물

- `output/runs/<run_id>/run-summary.json`
- `output/runs/<run_id>/data-summary.json`
- `output/runs/<run_id>/contract-report.json`
- `output/runs/<run_id>/api-report.json`
- `output/runs/<run_id>/desktop-report.json`
- `output/runs/<run_id>/artifacts.json`
- `output/runs/<run_id>/report.md`

## 모듈 문서 위치

- `docs/process/modules/<macro-module>/ROLE.md`
- `docs/process/modules/<macro-module>/TASKS.md`
- `docs/process/modules/<macro-module>/IMPLEMENTATION.md`
- `docs/process/modules/<macro-module>/REALITY_CHECK.md`
