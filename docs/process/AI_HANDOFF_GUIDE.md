# KIWOM AI Handoff Guide

이 문서는 KIWOM 저장소를 여러 에이전트가 분업할 때 읽기 범위, 수정 범위, 검토 책임을 통일하기 위한 기준이다.

## 역할

- `chief`
  - 사용자와 대화
  - 작업 범위 확정
  - 서브 에이전트 배치
  - 최종 검토와 설명
- `module-owner`
  - 지정된 매크로 모듈 내부 수정
  - 자기 모듈 테스트 수행
  - 계약 영향 보고
- `contract-reviewer`
  - `RESULT_CONTRACT.md`와 실제 코드/응답/파일 구조 일치 여부 확인
- `qa-reviewer`
  - `output/runs/<run_id>/` 산출물 점검
  - 회귀 위험과 미검증 지점 표시

## 공통 규칙

1. 작업 시작 전 `DEVELOPMENT_WORKFLOW.md`, `RESULT_CONTRACT.md`, 관련 코드 진입점을 먼저 읽는다.
2. 에이전트 간 질의응답은 `AGENT_COMMUNICATION_PROTOCOL.md` 형식을 따른다.
3. 수정 범위는 기본적으로 지정된 매크로 모듈 안으로 제한한다.
4. 교차 모듈 필드 변경은 합의 없이 묵시적으로 진행하지 않는다.
5. 외부 I/O 동작이 바뀌면 테스트 결과와 함께 근거를 남긴다.
6. 불확실한 상태를 성공으로 서술하지 않는다.

## 매크로 모듈별 권장 담당

- `desktop-runtime`
  - 읽기: `app.py`, `app/bootstrap/*`, 관련 UI
  - 수정: 앱 조립, 이벤트 오케스트레이션, 데스크톱 워크플로우
- `web-frontend`
  - 읽기: `KIWOMWEB/src/*`, `frontend/*`, 웹 라우팅/상태바/API 클라이언트
  - 수정: 화면, 프런트 계약 소비, 사용자 피드백
- `broker-integration`
  - 읽기: `kiwoom_client.py`, 계좌/브로커 관련 서비스
  - 수정: OpenAPI 어댑터, 로그인/TR/계좌 조회, `domains/execution/broker_client_infra.py`, `domains/execution/account_service_application.py`, mock/real 모드 구분
- `scan-analysis`
  - 읽기: `domains/scan/*`, `domains/rs/*`, `domains/chart/*`, `domains/universe/*`, `shared/analysis/*`
  - 수정: 수집, 분석, 필터, RS, 차트 payload
- `decisioning-trading`
  - 읽기: `domains/recommendation/*`, `domains/analysis_gateway/*`, `domains/execution/execution_service_application.py`, `domains/execution/order_logic_domain.py`, `domains/execution/order_store_infra.py`, `domains/execution/autotrade_state_store_infra.py`, `domains/position/*`, `domains/risk/*`
  - 수정: 추천 점수, 자동매매 판단, 조회 게이트웨이, 주문/포지션/리스크
- `platform-contracts`
  - 읽기: `platform/*`, `storage/*`, `domains/events/*`, `domains/watchlist/*`, `shared/models/*`
  - 수정: API 어댑터, JSON 스키마, 캐시/리포트 구조, 계약 문서

## chief 책임

1. 작업을 가장 큰 기능 단위로 나눈다.
2. 서브 에이전트가 같은 파일을 동시에 건드리지 않게 조정한다.
3. 최종 단계에서 문서/코드/테스트 산출물을 함께 교차 검토한다.

## blocked 규칙

작업을 멈춰야 하면 아래 형식으로만 남긴다.

- `status=blocked`
- `blocker_type=<reason>`
- `question_for_user=<single question>`
