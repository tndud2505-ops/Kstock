# web-frontend IMPLEMENTATION

## TOP

### 현재 구조

- 실제 서빙 앱: `KIWOMWEB/src/*` → build output `KIWOMWEB/dist/*`
- 레거시 참고 구현: `frontend/*`
- 서버 웹 루트 해석: `platform/api/api_server.py`

### 설계 원칙

1. 사용자 작업 기준으로 모듈을 묶는다.
2. 공용 타입과 화면 전용 view model을 구분한다.
3. API 오류는 화면별 ad-hoc 처리 대신 공통 규칙을 따른다.

### 권장 내부 구분

- `frontend-shell`
- `frontend-scan-page`
- `frontend-stock-detail-page`
- `frontend-chart-panel`
- `frontend-autotrade-page`
- `watchlist-issues`
- `api-contracts`

### 페이지 분할 원칙

1. 페이지 담당자는 자기 라우트와 그 하위 컴포넌트를 책임진다.
2. 공용 레이아웃, 공용 API 클라이언트, 공용 타입은 `frontend-shell`만 수정한다.
3. 차트는 상세 페이지 안에 보이더라도 데이터 계약과 렌더링 복잡도가 커서 별도 소유자로 둔다.

## MID-WF-001

주요 합의 대상:

- 응답 envelope
- 상태 badge 의미
- stale/unavailable/error 구분

## BOTTOM

주의:

- 현재 서버는 `KIWOMWEB/dist`만 서빙한다. `frontend/*`는 호환 참고용 정적 자산이며 FastAPI의 주 웹 루트가 아니다.
- `dist`가 없으면 FastAPI는 `FRONTEND_BUILD_REQUIRED` 오류를 반환하므로, 운영 검증은 `KIWOMWEB` build 상태를 기준으로 한다.
- 페이지 담당자가 공용 타입과 API 클라이언트를 직접 수정하지 않게 경계를 유지한다.
