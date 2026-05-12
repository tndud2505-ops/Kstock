# KIWOM Review Orchestration Standard

이 문서는 KIWOM 저장소에서 작업 품질을 끌어올리기 위해 `chief`가 언제 에이전트를 쪼개고, 어떤 단위로 리뷰를 분리하고, 어떤 조건을 만족할 때까지 반복해야 하는지 정리한 실행 기준이다.

## 목적

1. 큰 작업을 한 번에 뭉개지 않고 `책임 단위`로 분해한다.
2. UI, API, 실행 로직, 브로커 연동을 각각 다른 관점으로 검토한다.
3. 리뷰가 사라질 때까지 반복하되, 같은 관점을 중복해서 허비하지 않는다.
4. 실제 사용자가 편한 결과를 기준으로 승인한다.

## 핵심 원칙

1. 에이전트 분해는 `무조건`이 아니다.
2. 하지만 화면, 계약, 엔진, 브로커, 캐시, 성능처럼 책임이 다른 일이 섞이면 분해를 기본값으로 본다.
3. UI는 `페이지별`만으로 끝내지 않고 `관심사별`로 한 번 더 쪼갠다.
4. 리뷰는 `코드가 맞는가`보다 `실제로 쓰기 편한가`와 `runtime truth`를 더 우선한다.
5. `approved`가 나오기 전까지는 `rework`를 반복할 수 있다.
6. `blocked`는 숨기지 말고 바로 드러낸다.

## 에이전트를 쪼개야 하는 기준

다음 중 하나라도 만족하면 `chief`는 분해를 먼저 검토한다.

1. 한 화면 안에 추천, 계좌, 주문, 엔진, 차트처럼 서로 다른 책임이 섞여 있다.
2. UI 수정이 API 계약, 캐시, 브로커 호출량, 엔진 상태기계와 동시에 연결된다.
3. `한 사람이 한 번에 보기엔 다른 실패 기준`이 공존한다.
4. 사용자 불만이 `가독성`, `진실성`, `동작 여부`, `차트 신뢰성`, `실거래 안정성`처럼 여러 축으로 나온다.
5. 한 파일을 고치면 다른 화면이나 공통 셸까지 흔들릴 가능성이 있다.

## 에이전트를 굳이 쪼개지 않아도 되는 기준

다음 조건이 모두 맞으면 `chief`가 직접 처리해도 된다.

1. 변경 범위가 단일 파일 또는 단일 책임이다.
2. runtime 검증 포인트가 하나다.
3. 계약 변경이 없다.
4. UI와 로직, 데이터가 강하게 얽혀 있지 않다.

## 기본 역할 구조

- `chief`
  - 전체 맥락 보유
  - 작업 분해
  - 리뷰 결과 통합
  - 최종 승인 또는 추가 수정 결정
- `module owner`
  - 자신의 모듈 문서와 코드 기준으로 구현
  - 범위를 넘는 변경은 `need:` 형식으로 요청
- `reviewer`
  - 구현자가 놓친 관점으로 검토
  - 결과는 `approved`, `rework`, `blocked` 중 하나로 반환

## 리뷰 분해 기본 규칙

### 1. 공통 레이어는 항상 별도 차선으로 본다

- app shell
- layout
- top bar
- side nav
- global typography
- shared API client
- shared state/store

공통 레이어 리뷰 없이 각 페이지만 고치면 같은 문제가 다시 퍼진다.

### 2. UI는 페이지별로 나누고, 필요하면 관심사별로 한 번 더 나눈다

기본 페이지 분해 예시:

- `/scan`
- `/stocks/:code`
- `/autotrade`
- 공통 shell

관심사 분해 예시:

- 정보 구조
- 타이포그래피와 가독성
- 상호작용과 행동 흐름
- empty/error/blocked 상태
- 차트 시각화
- runtime truth

### 3. 차트는 상세 페이지와 분리한다

차트는 보통 아래가 따로 움직인다.

- 별도 API
- nullable/empty/stale/error 상태
- 렌더링 라이브러리
- 축, 범례, 지표 계산

따라서 종목 상세의 일반 텍스트와 요약 리뷰, 차트 리뷰를 한 에이전트가 같이 닫지 않는다.

### 4. 자동매매 페이지는 무조건 한 번 더 쪼갠다

`/autotrade`는 다음 관심사로 나눠서 본다.

1. 엔진 상태기계와 UI 진실성
2. 시간 창과 신규매수 차단 이유
3. 추천 풀과 실제 감시 큐 구분
4. 위험, 사전조건, 차단 이유
5. 보유, 주문, 체결 구분
6. 계좌 연결, 비밀번호, 라이브 동기화 진실성
7. 운영 경고, empty/error/blocked 상태, 대량 리스트 가독성

## 리뷰어가 반드시 반환해야 하는 형식

각 리뷰 결과는 아래 구조를 따라야 한다.

```text
status: approved | rework | blocked
target: <page or concern>
files_checked: [..]
runtime_checked: [..]
findings:
- severity: critical | high | medium | low
  file: <repo path>
  line: <line or range>
  recommendation: <concrete change>
verified:
- ...
unmet:
- ...
next_action:
- ...
```

최소한 다음은 빠지면 안 된다.

1. 무엇을 봤는지
2. 어떤 파일 또는 runtime 경로를 확인했는지
3. 무엇이 통과했는지
4. 정확히 무엇이 아직 부족한지
5. 고쳐야 할 항목은 `severity / file / line / recommendation`으로 남겼는지

문서/구조 리뷰어는 예외적으로 read-only `rg`, `Test-Path`, 파일 목록 검증을 사용할 수 있다.
단, 코드 수정은 하지 않고 실제 경로와 문서 경로의 불일치만 보고한다.

## UI 리뷰 승인 기준

다음 조건을 모두 만족할 때만 `approved`로 본다.

1. 첫 화면에서 사용자가 해야 할 일이 5초 안에 읽힌다.
2. 비슷한 정보가 큰 박스로 중복 반복되지 않는다.
3. 긴 문장은 번호형 목차, 요약 라인, 접기/펼치기 중 하나로 압축된다.
4. empty 상태가 정상 데이터처럼 보이지 않는다.
5. blocked 상태가 진행 가능 상태처럼 보이지 않는다.
6. 작은 보조 문구 때문에 전체 레이아웃이 깨지지 않는다.
7. 좌우 패널 폭과 높이가 desktop 기준에서 균형을 잃지 않는다.
8. 차트는 범례, 선, 날짜, 축 표기가 서로 모순되지 않는다.
9. 한국어 문장은 자간, 줄간격, 폰트 크기, 대비가 읽기 편해야 한다.
10. 실제 사용자가 반복해서 보는 화면 기준으로 피로도가 낮아야 한다.

## Runtime truth 리뷰 승인 기준

다음은 화면이 예뻐도 통과할 수 없다.

1. UI가 `대기`를 `매수 가능`처럼 보이게 한다.
2. 추천 풀과 실제 감시 종목이 섞여 보인다.
3. 제출 주문과 체결 주문이 구분되지 않는다.
4. 보유 수량과 매도 가능 수량이 혼동된다.
5. 실거래 차단 이유가 vague 문구로만 나온다.
6. 엔진 중지와 주문 취소가 같은 의미처럼 보인다.
7. stale 데이터가 최신 데이터처럼 보인다.

## 분야별 기본 분해 예시

### 웹 프론트엔드

- `frontend-shell`
- `frontend-scan-page`
- `frontend-stock-detail-page`
- `frontend-chart-panel`
- `frontend-autotrade-page`

`frontend-autotrade-page`는 필요 시 다시 다음으로 분해한다.

- recommendation-list reviewer
- right-rail/account reviewer
- engine-state reviewer
- runtime-truth reviewer
- typography reviewer

### 백엔드와 API

- contracts reviewer
- endpoint behavior reviewer
- cache/freshness reviewer
- error-code reviewer
- performance/rate-limit reviewer

### 브로커와 실거래

- login/session reviewer
- account overview reviewer
- holdings/orders reviewer
- order submission reviewer
- reconciliation reviewer
- guardrail/rate-limit reviewer

### 스캔과 분석과 데이터

- universe freshness reviewer
- scan snapshot reviewer
- ranking/recommendation reviewer
- chart cache reviewer
- stale policy reviewer

## 리뷰 반복 규칙

1. 첫 라운드에서는 넓게 나눈다.
2. `rework`가 많은 영역은 두 번째 라운드에서 더 잘게 나눈다.
3. 같은 관점에서 세 번 연속 같은 피드백이 나오면 문서나 계약을 먼저 고친다.
4. 수정 후에는 같은 리뷰어만 다시 부르지 말고, 최소 한 명의 다른 리뷰어가 확인한다.
5. `approved`가 없는 상태에서 작업을 닫지 않는다.

## 에이전트 수 운영 기준

1. 작은 작업은 0~2개
2. 중간 작업은 3~5개
3. 큰 화면 개편, 실거래 안정화, 차트와 계약과 브로커가 같이 얽힌 작업은 6개 이상도 허용
4. 단, 동시에 너무 많이 열어 limit에 걸리면 `wave`로 나눈다.
5. 한 wave가 끝나면 불필요한 에이전트는 닫고 다음 wave를 연다.

## Chief 실행 절차

1. 사용자 요청을 `페이지`, `관심사`, `계약`, `runtime`으로 분해한다.
2. 기존 문서에서 분해 기준이 이미 있는지 먼저 확인한다.
3. 분해 기준이 있으면 그대로 재사용하고, 없으면 이번 문서에 맞춰 새로 쪼갠다.
4. 각 에이전트에게 겹치지 않는 책임 범위를 준다.
5. 결과를 합칠 때는 `공통 레이어 -> 페이지 구조 -> 세부 UI -> runtime truth` 순서로 반영한다.
6. 수정 후에는 다시 reviewer를 태워 `approved`, `rework`, `blocked`를 받는다.
7. 모든 핵심 concern이 `approved`가 될 때까지 닫지 않는다.

## 문서 우선순위

이 문서는 아래 문서와 같이 읽는다.

1. `docs/process/DEVELOPMENT_WORKFLOW.md`
2. `docs/process/AGENT_COMMUNICATION_PROTOCOL.md`
3. `docs/process/modules/web-frontend/SUB_AGENTS.md`
4. `docs/archive/reviews/REVIEWER_AGENT_CHECKLIST.md`

충돌 시:

1. 계약은 `RESULT_CONTRACT.md`
2. 모듈 책임은 `modules/<module>/ROLE.md`
3. 리뷰 분해와 반복 운영은 이 문서

## 작업 시작 전 짧은 체크리스트

`chief`는 시작 전에 아래를 먼저 답한다.

1. 이번 일은 쪼개야 하나
2. 쪼갠다면 페이지 기준인가, 관심사 기준인가, 둘 다인가
3. 공통 레이어 reviewer가 필요한가
4. chart와 runtime과 contracts를 UI와 분리해야 하나
5. 승인 조건은 무엇인가
6. 몇 개 wave로 나눌 것인가

## 종료 조건

아래를 모두 만족할 때만 작업 종료를 검토한다.

1. 핵심 concern별 reviewer가 최소 한 번 이상 `approved`
2. 남은 `rework`가 cosmetic 수준으로만 축소
3. runtime truth 관련 `blocked` 없음
4. 사용자가 처음 문제라고 지적한 항목이 재현되지 않음
5. 빌드와 기본 검증 완료

## Chart-First Guardrails

1. On chart-driven pages, the chart must be the primary workspace, not a sidebar card.
2. Avoid large low-information panels before the chart. Compress helper information into inline summaries first.
3. Trade-plan information should live below or above the chart as a compact strip before it becomes a standalone panel.
4. Controls must stay small and dense: range, zoom, and essential indicators only. Extra indicators belong behind disclosure.
5. If a reviewer says "the boxes are larger than the information", treat that as `rework`, not subjective taste.
