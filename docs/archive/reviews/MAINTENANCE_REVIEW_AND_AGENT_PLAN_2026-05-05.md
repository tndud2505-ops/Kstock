# KIWOM Maintenance Review And Agent Plan

작성일: 2026-05-05
기준 저장소: `C:\DeVelop\KIWOM`

## 결론

이 프로젝트는 검토 가능하다.

이유는 세 가지다.

1. 코드 기준의 큰 축이 이미 존재한다.
   - `app/`, `domains/`, `shared/`, `platform/`, `KIWOMWEB/`
2. 구조와 기능 범위를 설명하는 문서가 이미 있다.
   - `docs/README.md`
   - `docs/architecture/project_structure_and_dataflow.md`
   - `docs/product/KIWOM_기능정리.md`
3. 기능 간 공용 모델과 스냅샷 파일이 이미 운영되고 있다.
   - `shared/models/*`
   - `cache/latest_scan.json`
   - `cache/event_cache.json`
   - `cache/watchlist.json`

다만 바로 유지보수가 쉬운 상태는 아니다.

현재 핵심 리스크는 아래 네 가지다.

1. `app/bootstrap/main_window.py`에 데스크톱 오케스트레이션이 과밀하다.
2. `kiwoom_client.py`가 로그인, TR, 캐시, 계좌, 복구 로직을 함께 들고 있다.
3. `platform/api/api_server.py`가 HTTP 어댑터를 넘어 직렬화/집계/계약 책임까지 떠안고 있다.
4. `KIWOMWEB/`와 `frontend/`가 동시에 살아 있어 사용자 표면 기준점이 흔들린다.

## 유지보수용 큰 기능 단위

너무 작은 단위로 쪼개지 않고, 관리 편의성을 기준으로 아래 6개 매크로 모듈로 나누는 것을 권장한다.

### 1. `desktop-runtime`

범위:

- `app.py`
- `app/bootstrap/*`
- 데스크톱 UI 연동 코드

책임:

- 앱 시작
- 화면 조립
- 사용자 액션 라우팅
- 타이머와 데스크톱 워크플로우 오케스트레이션

핵심 리스크:

- UI 변경이 실행 흐름 회귀로 바로 이어짐

### 2. `web-frontend`

범위:

- `KIWOMWEB/src/*`
- `KIWOMWEB/public/*`
- `frontend/*`

책임:

- 사용자 웹 UI
- 라우팅
- 상태바
- 프런트 API 소비

핵심 리스크:

- 신규 PWA와 레거시 웹 셸이 공존
- 운영자가 어떤 프런트가 서빙되는지 헷갈릴 수 있음

권장 서브 에이전트:

- `frontend-shell`
- `frontend-scan-page`
- `frontend-stock-detail-page`
- `frontend-chart-panel`
- `frontend-autotrade-page`

### 3. `broker-integration`

범위:

- `kiwoom_client.py`
- 계좌/브로커 연동 관련 서비스

책임:

- Kiwoom 로그인
- TR/조회
- 브로커 상태 흡수
- mock/real 모드 구분

핵심 리스크:

- 32bit/COM 제약 집중
- mock 폴백이 조용히 일어나면 운영 오판 가능

### 4. `scan-analysis`

범위:

- `domains/scan/*`
- `domains/rs/*`
- `domains/chart/*`
- `domains/universe/*`
- `shared/analysis/*`

책임:

- 유니버스 구성
- 시장 데이터 수집
- 특징 계산
- 스캔/필터/RS/차트 payload 생성

핵심 리스크:

- 도메인 자체는 비교적 건강하지만, 입력 정규화와 출력 계약이 아직 느슨함

### 5. `decisioning-trading`

범위:

- `domains/recommendation/*`
- `domains/execution/*`
- `domains/position/*`
- `domains/risk/*`
- `domains/autotrade/*`

책임:

- 추천 점수
- 트레이드 플랜
- 자동매매 후보 판단
- 주문/포지션/리스크 상태 관리

핵심 리스크:

- 자동매매 판단과 상태 저장이 JSON 파일 기반이라 회귀 비용이 큼

### 6. `platform-contracts`

범위:

- `platform/*`
- `storage/*`
- `domains/events/*`
- `domains/watchlist/*`
- `shared/models/*`
- `shared/config/*`

책임:

- API 어댑터
- JSON 스냅샷/캐시/리포트 구조
- 이벤트/관심종목 persistence
- 공용 모델과 외부 계약

핵심 리스크:

- API 계층 과밀
- 래퍼 경로와 실제 구현 경로가 달라 신규 수정자가 헷갈리기 쉬움

## 서브 에이전트 배치안

총괄은 `chief` 1명으로 두고, 아래 6개 모듈 소유 에이전트를 둔다.

1. `agent-desktop-runtime`
   - 목적: `MainWindow` 오케스트레이션 분리, 데스크톱 워크플로우 안정화
2. `agent-web-frontend`
   - 목적: `KIWOMWEB`를 주 프런트로 고정, `frontend`를 레거시 셸로 격리
3. `agent-broker-integration`
   - 목적: `KiwoomClient`를 시장/계좌/주문 조회 어댑터로 분리
4. `agent-scan-analysis`
   - 목적: 수집-분석-시그널 파이프라인 테스트 가능성 강화
5. `agent-decisioning-trading`
   - 목적: 추천/자동매매/포지션/리스크 계약 정형화
6. `agent-platform-contracts`
   - 목적: API/JSON/리포트 계약 단일화

추가로 읽기 전용 `reviewer-contracts` 한 명을 둔다.

역할:

- `docs/process/RESULT_CONTRACT.md`와 실제 응답/파일 구조 일치 여부 확인
- enum, nullable, 시간 포맷, alias 사용 여부 검토

## 기능 간 테스트 결과 정의

기능 간 테스트는 최소 아래 5종류로 나눈다.

### 1. `unit`

대상:

- 순수 계산 로직
- 점수/리스크/포지션/시그널 판단

대표 예시:

- 점수 임계값
- stop-loss 계산
- 부분익절 후 잔량 처리

### 2. `contract`

대상:

- JSON 파일
- API 응답
- 이벤트/워치리스트/추천 스냅샷

대표 예시:

- `group_key`와 `pattern_name` 고정
- 시간 ISO 8601 여부
- enum 허용값 검증

### 3. `service`

대상:

- `collect -> analyze -> decide -> row`
- `recommend -> trade_plan -> candidate`
- `watchlist -> events -> enriched signals`

대표 예시:

- 실패 종목이 전체 스캔을 중단시키지 않는지
- watchlist enrich가 snapshot 부재 시도 안전하게 동작하는지

### 4. `desktop`

대상:

- PyQt 워크플로우

대표 예시:

- 로그인 후 유니버스 생성
- 스캔 후 추천 갱신
- 자동매매 시작/정지

### 5. `web-e2e`

대상:

- 주 웹 프런트와 API 연결

대표 예시:

- `/scan` 로드
- 필터 적용
- 종목 상세 이동
- watchlist 반영
- autotrade 요약 조회

## 필요한 데이터 양식

우선 표준화해야 하는 것은 아래 8개다.

1. `RecommendationSnapshot`
2. `ScanResultRow`
3. `EventPayload`
4. `WatchlistEntry`
5. `AutoTradeCandidate`
6. `PositionSnapshot`
7. `OrderEvent`
8. `RunReportBundle`

세부 필드 기준은 `docs/process/RESULT_CONTRACT.md`를 단일 기준으로 사용한다.

## 총괄 리뷰 우선순위

### 즉시

1. `MainWindow`에서 자동매매 워크플로우 분리
2. `KiwoomClient` 책임 분리 설계
3. `api_server.py`의 직렬화/집계 책임 분리
4. `KIWOMWEB`를 주 프런트엔드로 선언

### 다음

1. `output/runs/<run_id>/` 기반 테스트 산출물 표준화
2. `cache/`, `data/`, `output/` 의미 재정의
3. `shared/models`와 외부 JSON DTO 구분
4. `watchlist/event/universe/snapshot` 스키마 버전 명시

### 그 다음

1. 모듈별 `docs/process/modules/<macro-module>/` 문서 추가
2. 골든 데이터 기반 회귀 세트 구축
3. mock/real 운영 상태를 UI와 API에서 강하게 노출

## 추천 실행 순서

1. `platform-contracts`와 `web-frontend`가 먼저 API/파일 계약을 고정한다.
2. `broker-integration`과 `scan-analysis`가 입력/출력 계약을 맞춘다.
3. `decisioning-trading`이 추천/자동매매 계약을 정형화한다.
4. `desktop-runtime`이 오케스트레이션을 얇게 만든다.
5. 마지막에 `reviewer-contracts`가 전체 교차 검토를 수행한다.

## 최종 판단

이 프로젝트는 “검토 가능” 수준을 넘어서 “재구조화 가능한 상태”다.

좋은 점은 분석 파이프라인과 공용 모델 축이 이미 존재한다는 점이다.
어려운 점은 실행 오케스트레이션과 외부 계약이 몇 군데에 과밀하다는 점이다.

따라서 지금 필요한 것은 전면 재작성보다 아래 두 가지다.

1. 큰 기능 단위 기준의 소유권 고정
2. 테스트 결과와 데이터 계약의 표준화

이 두 가지를 먼저 잡으면, 이후 유지보수는 훨씬 안정적으로 진행할 수 있다.
