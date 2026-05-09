# KIWOM Development Workflow

이 문서는 `C:\DeVelop\KIWOM` 저장소에서 여러 작업자가 동시에 유지보수할 때
무엇을 먼저 읽고, 어떤 경계 안에서 수정하고, 어떤 산출물을 남겨야 하는지 정리한다.

## 목표

1. 저장소 전체를 매번 다시 훑지 않게 한다.
2. 큰 기능 단위 기준으로 담당 범위를 고정한다.
3. 기능 간 계약 변경을 코드보다 먼저 드러나게 한다.
4. 테스트 결과와 운영 증거를 한 위치에 누적한다.

## 현재 운영 기준

작업 전에 아래 순서로 판단한다.

1. 구현 사실 확인: 코드 우선
2. 구조/책임 경계 확인: `docs/README.md`, `docs/architecture/project_structure_and_dataflow.md`
3. 기능 범위 확인: `docs/product/KIWOM_기능정리.md`, `docs/reference/SERVICE_TERM_NUMERIC_GUIDE_2026-04-07.md`
4. 기능 간 데이터 계약 확인: `docs/process/RESULT_CONTRACT.md`
5. 에이전트 소통 규칙 확인: `docs/process/AGENT_COMMUNICATION_PROTOCOL.md`
6. 이번 작업의 큰 범위와 우선순위 확인: `docs/archive/reviews/MAINTENANCE_REVIEW_AND_AGENT_PLAN_2026-05-05.md`

## 큰 기능 모듈

작업 단위는 너무 작게 쪼개지 말고 아래 6개 매크로 모듈 기준으로 잡는다.

1. `desktop-runtime`
   - 소유 범위: `app.py`, `app/bootstrap/*`, `ui/*`
2. `web-frontend`
   - 소유 범위: `KIWOMWEB/src/*`, `KIWOMWEB/public/*`, `frontend/*`
3. `broker-integration`
   - 소유 범위: `kiwoom_client.py`, `domains/execution/account_service_application.py`, `domains/execution/broker_client_infra.py`, 브로커 연동 관련 코드
4. `scan-analysis`
   - 소유 범위: `domains/scan/*`, `domains/rs/*`, `domains/chart/*`, `domains/universe/*`, `shared/analysis/*`
5. `decisioning-trading`
   - 소유 범위: `domains/recommendation/*`, `domains/analysis_gateway/*`, `domains/execution/execution_service_application.py`, `domains/execution/order_logic_domain.py`, `domains/execution/order_store_infra.py`, `domains/execution/autotrade_state_store_infra.py`, `domains/position/*`, `domains/risk/*`, `domains/autotrade/*`
6. `platform-contracts`
   - 소유 범위: `platform/*`, `storage/*`, `domains/events/*`, `domains/watchlist/*`, `shared/models/*`, `shared/config/*`

## 기본 원칙

1. 한 작업은 가급적 하나의 매크로 모듈만 직접 수정한다.
2. 다른 모듈과 맞물리는 필드/JSON/API가 바뀌면 코드보다 먼저 `docs/process/RESULT_CONTRACT.md`를 갱신한다.
3. 레거시 호환 래퍼(`storage/*`, `logic/*`, `services/*` 등)는 새 기준 위치를 따라가도록만 유지한다.
4. `cache/`는 런타임 상태, `data/`는 입력/시드, `output/`은 검증 산출물로 구분한다.
5. `node_modules/`, `.venv/`, `dist/`, 캐시 산출물을 직접 수정하지 않는다.

## 작업 시작 체크리스트

1. 현재 작업의 `task_id`를 정한다.
2. 영향 받는 매크로 모듈을 1차 확정한다.
3. 관련 문서와 코드 진입점을 읽는다.
4. 계약 변경 여부를 먼저 판단한다.
5. 테스트 범위를 `unit / contract / service / e2e` 중 어디까지 할지 정한다.
6. 타 모듈 질의가 필요하면 `docs/process/AGENT_COMMUNICATION_PROTOCOL.md` 형식을 따른다.

## 작업 순서

1. `chief`가 작업 범위와 영향을 받는 매크로 모듈을 정리한다.
2. 기능 간 계약 변경이 있으면 `docs/process/RESULT_CONTRACT.md`를 먼저 갱신한다.
3. 각 모듈 담당자가 자기 범위만 수정한다.
4. 실행/검증 결과를 `output/runs/<run_id>/`에 저장한다.
5. 마지막에 `chief`가 교차 검토와 사용자 설명을 담당한다.

## 권장 산출물

각 실행 단위는 가능하면 아래 파일을 남긴다.

- `output/runs/<run_id>/run-summary.json`
- `output/runs/<run_id>/data-summary.json`
- `output/runs/<run_id>/contract-report.json`
- `output/runs/<run_id>/api-report.json`
- `output/runs/<run_id>/desktop-report.json`
- `output/runs/<run_id>/artifacts.json`
- `output/runs/<run_id>/report.md`

## 모듈 문서 위치

현재 매크로 모듈 운영 문서는 아래 위치를 기준으로 사용한다.

- `docs/process/modules/<macro-module>/ROLE.md`
- `docs/process/modules/<macro-module>/TASKS.md`
- `docs/process/modules/<macro-module>/IMPLEMENTATION.md`
- `docs/process/modules/<macro-module>/REALITY_CHECK.md`
