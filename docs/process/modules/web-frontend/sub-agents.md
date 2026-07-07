# Web Frontend Sub-Agent Roles

이 문서는 `web-frontend` 모듈 안에서 local operator web을 나눠 맡길 때의
서브 에이전트 구조를 정의한다.

## 원칙

1. split 경계부터 지킨다.
2. public-safe 읽기 화면과 operator 전용 화면을 섞지 않는다.
3. 공용 레이어는 별도 소유자로 둔다.
4. 차트와 상세 페이지 로직은 별도 서브 에이전트로 분리한다.

## 서브 에이전트 목록

### 1. `frontend-shell`

소유 범위:

- `KIWOMWEB/src/app/*`
- `KIWOMWEB/src/components/layout/*`
- `KIWOMWEB/src/components/common/*`
- `KIWOMWEB/src/api/client.ts`
- `KIWOMWEB/src/types/api.ts`
- 공용 providers/stores
- route band, 경로, 에러, 공통 정의
- split validator에 걸리는 import 경계

책임:

- 라우팅
- 앱 레이아웃
- 상태바
- 사이드 네비게이션
- 공용 API 요청 규칙
- 공용 에러 처리

직접 수정하지 않는 범위:

- 개별 페이지 내부 로직
- 차트 렌더링 세부 구현

### 2. `frontend-scan-page`

소유 범위:

- `/scanner`
- `KIWOMWEB/src/pages/public-safe/ScanPage.tsx`
- scanner 관련 `ui-shared` 연결부

책임:

- 스캔 결과 표
- 필터 흐름
- 정렬
- 검색
- 읽기 전용 탐색 동선

의존:

- `frontend-shell`
- `platform-contracts`

### 3. `frontend-stock-detail-page`

소유 범위:

- `/stocks/:code`
- `KIWOMWEB/src/pages/public-safe/StockDetailPage.tsx`
- 종목 상세의 요약/이슈/읽기 전용 차트 연결부

책임:

- 종목 기본 정보
- 요약 카드
- 이유 목록
- 차트 주변 읽기 흐름

직접 수정하지 않는 범위:

- 차트 데이터 계약
- 차트 렌더링 로직

### 4. `frontend-chart-panel`

소유 범위:

- 종목 상세 내 차트 관련 컴포넌트
- 차트의 데이터/뷰모델/상태
- `/api/stocks/{code}/chart` 소비 로직
- `ui-shared/components/StockPriceChart.tsx`

책임:

- 차트 설명 렌더링
- 차트 empty/loading/error 상태
- 차트 데이터 변환
- 차트 상호작용

별도 소유자인 이유:

- 차트는 별도 API 계약이 있다.
- 데이터 없음, stale, unsupported 같은 상태 처리가 독립적이다.
- 상세 페이지 안에 보여도 계약 복잡도가 커서 별도 리뷰가 필요하다.

### 5. `frontend-autotrade-page`

소유 범위:

- `/autotrade`
- `KIWOMWEB/src/pages/operator/AutoTradePage.tsx`

책임:

- 상태 요약
- 후보/포지션/주문 표시
- 운영자 경고 배너
- 위험/차단 사유 표현

## 작업 규칙

1. `frontend-shell`은 공용 레이어를 먼저 묶는다.
2. 각 페이지 담당자는 공용 파일 수정이 필요하면 `need:` 형식으로 요청한다.
3. 차트 관련 질문은 `frontend-chart-panel`이 1차 소유권을 가진다.
4. API 필드/에러코드/nullable 변경은 `platform-contracts`에 먼저 맞춘다.
5. split 구조 변경 시 local/public/workbench docs까지 같이 확인한다.

## 질문 예시

```text
need: endpoint /api/stocks/{code}/chart error_code 목록 확인
need: field chart.points nullable 여부 확인
need: SideNav local/public tone token 변경 가능 여부 확인
```

## 응답 예시

```text
answer: [NOT_FOUND, STALE_SNAPSHOT, NO_CHART_DATA]
answer: nullable
answer: allowed
```
