# web-frontend SUB AGENTS

이 문서는 `web-frontend` 모듈 안에서 페이지 단위로 일을 나눌 때의 서브 에이전트 구조를 정의한다.

## 원칙

1. 페이지별로 나누되 공용 레이어는 별도 소유자로 둔다.
2. 숫자 페이지 구분이 아니라 라우트와 책임 기준으로 나눈다.
3. 차트는 상세 페이지 내부에 있더라도 별도 서브 에이전트로 분리한다.

## 서브 에이전트 목록

### 1. `frontend-shell`

소유 범위:

- `KIWOMWEB/src/app/*`
- `KIWOMWEB/src/components/layout/*`
- `KIWOMWEB/src/components/common/*`
- `KIWOMWEB/src/api/client.ts`
- `KIWOMWEB/src/types/api.ts`
- 공용 providers/stores
- 레거시 웹 셸 기준 정리

책임:

- 라우팅
- 앱 레이아웃
- 상태바
- 사이드 네비게이션
- 공용 API 요청 규칙
- 공용 에러 처리

직접 수정하지 않는 범위:

- 각 페이지의 화면 로직
- 차트 세부 렌더링

### 2. `frontend-scan-page`

소유 범위:

- `/scan`
- `ScanPage`와 그 하위 화면 로직

책임:

- 스캔 결과 표
- 필터 드로어
- 정렬
- 검색
- watchlist 진입 액션

의존:

- `frontend-shell`
- `platform-contracts`

### 3. `frontend-stock-detail-page`

소유 범위:

- `/stocks/:code`
- 종목 상세의 요약/이슈/추천/매매계획 영역

책임:

- 종목 기본 정보
- 요약 카드
- 이벤트/이슈 표시
- trade plan 텍스트

직접 수정하지 않는 범위:

- 차트 데이터 계약
- 차트 렌더링 로직

### 4. `frontend-chart-panel`

소유 범위:

- 종목 상세 내 차트 관련 컴포넌트
- 차트용 타입/뷰모델 일부
- `/api/stocks/{code}/chart` 소비 로직

책임:

- 차트 패널 렌더링
- 차트 empty/loading/error 상태
- 차트 데이터 변환
- 차트 상호작용

이 에이전트를 따로 두는 이유:

- 차트는 별도 API 계약이 있다.
- 데이터 없음, stale, unsupported 같은 상태 처리가 독립적이다.
- 화면상으로는 상세 페이지 일부지만 구현 복잡도는 별도 모듈에 가깝다.

### 5. `frontend-autotrade-page`

소유 범위:

- `/autotrade`
- 자동매매 모니터링 화면

책임:

- 상태 요약
- 후보/포지션/주문 표시
- 읽기 전용 가드 배너
- 위험/차단 사유 표현

## 협업 규칙

1. `frontend-shell`이 공용 레이어를 먼저 잡는다.
2. 각 페이지 담당자는 공용 파일 수정이 필요하면 `need:` 형식으로 요청한다.
3. 차트 관련 질문은 `frontend-chart-panel`이 1차 소유권을 가진다.
4. API 필드/에러코드/nullable 변경은 `platform-contracts`와 먼저 맞춘다.

## 질문 예시

```text
need: endpoint /api/stocks/{code}/chart error_code 목록 확인
need: field chart.points nullable 여부 확인
need: TopStatusBar stale badge 문구 변경 가능 여부 확인
```

## 답변 예시

```text
answer: [NOT_FOUND, STALE_SNAPSHOT, NO_CHART_DATA]
answer: nullable
answer: allowed
```
