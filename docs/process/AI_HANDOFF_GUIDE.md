# KIWOM AI Handoff Guide

이 문서는 여러 작업자가 같은 저장소를 병렬로 다룰 때 역할과 수정 범위를 맞추기 위한 기준이다.

## 역할

- `chief`
  - 작업 범위 확정
  - 담당자 배치
  - 최종 교차 검토와 설명
- `module-owner`
  - 지정된 매크로 모듈 안에서 구현과 검증 수행
  - 계약 영향 보고
- `contract-reviewer`
  - `RESULT_CONTRACT.md`와 실제 코드/API/파일 구조 일치 여부 확인
- `qa-reviewer`
  - `output/runs/<run_id>/` 증거 검토

## 공통 규칙

1. 작업 시작 전 `DEVELOPMENT_WORKFLOW.md`, `RESULT_CONTRACT.md`, 관련 코드 진입점을 먼저 읽는다.
2. 작업 간 질의응답은 `AGENT_COMMUNICATION_PROTOCOL.md` 형식을 따른다.
3. 수정 범위는 기본적으로 맡은 매크로 모듈 안으로 제한한다.
4. 교차 모듈 영향은 숨기지 않고 먼저 공유한다.
5. I/O 동작이 바뀌면 테스트 결과와 근거를 함께 남긴다.

## 매크로 모듈별 권장 담당

- `desktop-runtime`
  - 읽기: `app.py`, `app/bootstrap/*`, `ui/*`
  - 수정: 앱 조립, 이벤트 오케스트레이션, 데스크톱 워크플로우
- `web-frontend`
  - 읽기: `KIWOMWEB/src/*`, 웹 라우팅, 상태바, API 클라이언트
  - 수정: 화면, 프런트 계약 소비, 사용자 피드백
- `broker-integration`
  - 읽기: `kiwoom_client.py`, 계좌/브로커 연동 서비스
  - 수정: 로그인, TR, 계좌 조회, 실계좌/모의 모드 경계
- `scan-analysis`
  - 읽기: `domains/scan/*`, `domains/rs/*`, `domains/chart/*`, `domains/universe/*`, `shared/analysis/*`
  - 수정: 수집, 분석, 필터, RS, 차트 payload
- `decisioning-trading`
  - 읽기: `domains/recommendation/*`, `domains/analysis_gateway/*`, `domains/execution/*`, `domains/position/*`, `domains/risk/*`
  - 수정: 추천 점수, 자동매매 판단, 주문/포지션 로직
- `platform-contracts`
  - 읽기: `platform/*`, `storage/*`, `domains/events/*`, `domains/watchlist/*`, `shared/models/*`
  - 수정: API 어댑터, JSON 스키마, 캐시/리포트 구조, 계약 문서

## chief 책임

1. 작업을 기능 범위로 나눈다.
2. 여러 작업자가 같은 파일을 동시에 수정하지 않게 조정한다.
3. 최종 단계에서 문서, 코드, 테스트, 산출물을 교차 검토한다.

## blocked 형식

- `status=blocked`
- `blocker_type=<reason>`
- `question_for_user=<single question>`
