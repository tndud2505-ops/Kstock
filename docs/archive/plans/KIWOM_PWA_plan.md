# KIWOM Chrome PWA 전환 계획서

작성일: 2026-04-28  
목표: 기존 Python 데스크탑 KIWOM 앱을 Chrome에서 앱처럼 설치해 사용할 수 있는 웹앱(PWA)으로 전환한다.

---

## 1. 전환 방향 요약

기존 KIWOM 프로젝트는 키움 OpenAPI 기반의 데스크탑 종목 스크리너이며, 다음 기능을 가진다.

- 키움 로그인 및 일봉/계좌 데이터 조회
- 다종목 스캔과 시그널 분류
- 고급 필터 검색
- RS 그룹 계산
- 추천 랭킹과 매매 계획 생성
- 관심종목 저장 및 뉴스/이슈 요약
- 차트 분석과 보조지표 표시
- 자동매매 후보 선정, 매수/매도 엔진, 리스크 제한
- 스냅샷/캐시 저장
- FastAPI 기반 조회 API

웹 전환의 핵심은 기존 Python 계산 로직과 키움 연동 로직을 버리지 않고, 기존 KIWOM을 백엔드 엔진으로 유지한 상태에서 Chrome PWA 화면을 새로 붙이는 것이다.

최종 구조는 다음과 같다.

```text
Chrome 설치형 웹앱 / PWA
    ↓
React / TypeScript 프론트엔드
    ↓
Local FastAPI 백엔드
    ↓
기존 KIWOM 서비스
    ↓
Kiwoom OpenAPI / cache / snapshot / watchlist / autotrade
```

---

## 2. 왜 Chrome PWA 구조가 적합한가

키움 OpenAPI는 일반 브라우저 안에서 직접 실행하기 어렵다.  
따라서 브라우저는 화면과 사용자 조작만 담당하고, 실제 키움 로그인, 데이터 조회, 스캔, 자동매매, 캐시 저장은 기존 Python 백엔드가 담당해야 한다.

즉, 웹앱은 서버 없이 독립 실행되는 순수 웹이 아니라 다음과 같은 로컬 앱 구조로 보는 것이 맞다.

```text
사용자
  → Chrome PWA 실행
  → localhost FastAPI 호출
  → 기존 KIWOM 내부 서비스 실행
  → 키움 OpenAPI / 캐시 / 자동매매 엔진 연동
```

이 방식의 장점은 다음과 같다.

- 기존 KIWOM 로직을 최대한 재사용할 수 있다.
- 데스크탑 UI를 웹 UI로 점진적으로 교체할 수 있다.
- 키움 OpenAPI 제약을 우회하지 않고 정상 구조로 유지할 수 있다.
- PWA를 통해 Chrome에서 앱처럼 실행할 수 있다.
- 향후 Electron 또는 Tauri 앱으로 확장하기 쉽다.

---

## 3. 모든 화면이 필요한가에 대한 비판적 검토

처음에는 다음과 같은 화면 구성을 생각할 수 있다.

```text
Dashboard
Scanner
Recommendation
RS
Chart
Watchlist / Issues
AutoTrade
Settings / Logs
```

하지만 비판적으로 보면 모든 화면을 독립 화면으로 만들 필요는 없다.  
기존 데스크탑 탭 구조를 그대로 웹에 복사하면 화면은 많아지지만 실제 사용 흐름은 복잡해질 수 있다.

웹앱에서는 다음 기준으로 화면을 줄이는 것이 좋다.

```text
1. 사용자가 매일 독립적으로 들어가야 하는가?
2. 다른 화면의 패널이나 탭으로 흡수 가능한가?
3. 기능 중요도와 사용 빈도가 모두 높은가?
4. 위험 기능인가?
```

이 기준으로 보면 최종 MVP 화면은 다음 3개면 충분하다.

```text
1. 종목 스캔
2. 종목 상세
3. 자동매매
```

그리고 관심종목, 추천, RS, 차트, 로그 등은 독립 화면이 아니라 각 화면 내부의 탭, 패널, 모달, 접힘 영역으로 넣는 것이 좋다.

---

## 4. 최종 MVP 화면 구성

### 4.1 공통 상단 상태바

Dashboard를 독립 화면으로 만들지 않고, 모든 화면 상단에 공통 상태바를 둔다.

상태바 표시 항목:

```text
- 키움 연결 상태
- 스캔 상태
- 자동매매 상태
- 최근 로그 요약
- 마지막 데이터 갱신 시각
- paper / real 모드 표시
```

Dashboard 화면을 따로 만들면 Scanner, AutoTrade, Chart와 정보가 중복된다.  
따라서 초기 버전에서는 Dashboard를 제거하고 상단 상태바로 대체한다.

---

### 4.2 종목 스캔 화면

기존 Main 탭과 추천 탭 일부를 통합한 핵심 화면이다.

포함 기능:

```text
- Connect
- Start Scan
- Stop Scan
- Cache Clear
- Codes 입력
- 단일 Code 입력
- 스캔 진행률 표시
- 스캔 결과 테이블
- 기본 필터
- 수치 필터
- 고급 규칙 필터
- 프리셋 필터
- 추천 순위 보기
- 관심종목 추가
```

내부 탭 구성:

```text
[전체 결과] [추천 순위] [상승 후보] [하락 주의] [지지 이탈] [관심 포함]
```

결과 테이블 주요 컬럼:

```text
코드
종목명
시그널
MA 상태
패턴
패턴 점수
RS 점수
20일선 이격
변동성
손절 위험
매매 대응
매매 타입
실행 상태
```

화면 구성 예시:

```text
상단: 실행 제어 영역
좌측: 필터 패널
우측: 결과 테이블
하단: 로그 패널
```

추천 화면은 독립 화면으로 분리하지 않고 이 화면 안의 `[추천 순위]` 탭으로 넣는다.  
추천은 스캔 결과를 다시 점수화한 결과이기 때문에 Scanner와 분리하면 사용 흐름이 끊어진다.

---

### 4.3 종목 상세 화면

기존 Chart 탭을 확장한 화면이다.  
이름은 Chart보다 `종목 상세`가 적합하다.

이유는 차트만 보는 것이 아니라 다음 정보를 함께 봐야 하기 때문이다.

```text
- 캔들 차트
- 이동평균선
- 거래량
- 박스권 상단/하단
- MA 상태
- 패턴
- 패턴 점수
- RS 점수
- 이격도
- 변동성
- 매매 계획
- 진입 구간
- 손절가
- 목표가
- 이슈 요약
- 관심종목 여부
```

화면 구성:

```text
상단: 종목명 / 코드 / 현재 시그널 / 주요 점수
중앙: 차트
우측: 분석 요약 패널
하단 탭:
  [매매 계획] [RS 비교] [이슈] [데이터]
```

RS 화면은 초기에는 독립 화면으로 만들지 않는다.  
RS 정보는 `종목 상세 > RS 비교` 패널에 넣고, 필요할 경우 나중에 독립 화면으로 승격한다.

관심종목/이슈도 초기에는 독립 화면으로 만들지 않는다.  
종목 상세 하단의 `[이슈]` 탭과 스캔 화면의 관심 추가 버튼으로 충분하다.

---

### 4.4 자동매매 화면

자동매매는 반드시 독립 화면으로 둔다.

이유는 자동매매가 위험도가 높은 기능이며, Scanner나 종목 상세 화면에 섞이면 실수 가능성이 높아지기 때문이다.

포함 기능:

```text
- paper / real 모드 선택
- 비밀번호 입력
- 자동매매 시작
- 자동매매 중지
- 엔진 상태 표시
- 계좌 정보 표시
- 오늘의 유니버스 구성
- 자동매매 후보 목록
- 후보 차단 사유
- 보유 포지션
- 주문 이력
- 리스크 제한
```

내부 탭 구성:

```text
[후보] [포지션] [주문 이력] [리스크] [설정]
```

초기 구현 원칙:

```text
- MVP에서는 paper 모드만 구현
- real 모드는 마지막 단계에서 구현
- real 모드 기본값은 OFF
- real 시작 전 확인 모달 필수
- 자동매매 중지 버튼은 항상 화면에 노출
- 일일 손실 한도와 그룹 편중 제한을 명확히 표시
```

---

## 5. 제거하거나 뒤로 미룰 화면

| 화면 | 판단 | 이유 |
|---|---|---|
| Dashboard | 제거 | 상태바로 충분하며 Scanner/AutoTrade와 중복됨 |
| Recommendation | 통합 | Scanner 결과의 추천 순위 탭으로 충분함 |
| RS | 통합 | 종목 상세의 RS 비교 패널로 충분함 |
| Chart | 이름 변경 | Chart보다 종목 상세가 실제 기능에 맞음 |
| Watchlist / Issues | 보류 | 초기에는 종목 상세의 이슈 탭과 관심 버튼으로 충분함 |
| Settings | 보류 | 설정 항목이 많아지기 전까지 독립 화면 불필요 |
| Logs | 보류 | 공통 하단 로그 패널 또는 상태바로 충분함 |

---

## 6. 최종 화면 구조

최종 MVP 메뉴는 다음과 같다.

```text
좌측 메뉴
 ├─ 종목 스캔
 ├─ 종목 상세
 └─ 자동매매
```

전체 구조:

```text
공통 상단 상태바
 ├─ 키움 연결 상태
 ├─ 스캔 상태
 ├─ 자동매매 상태
 └─ 최근 로그

좌측 사이드바
 ├─ 종목 스캔
 ├─ 종목 상세
 └─ 자동매매

본문
 └─ 선택한 화면 렌더링
```

---

## 7. 백엔드 구성 방향

백엔드는 기존 Python KIWOM을 최대한 유지한다.  
웹 전환은 백엔드를 새로 만드는 작업이 아니라, 기존 내부 서비스에 웹 API를 붙이는 작업이다.

기존 핵심 서비스:

```text
ScanService
StockService
RSService
RecommendationService
ChartService
UniverseService
RiskService
ExecutionService
AccountService
AnalysisGatewayService
```

백엔드 역할:

```text
- 키움 로그인 처리
- 키움 연결 상태 확인
- 종목 일봉 데이터 조회
- 현재가 조회
- 계좌 정보 조회
- 스캔 실행
- 스캔 중지
- 스캔 결과 저장
- 추천 랭킹 생성
- RS 계산
- 차트 payload 생성
- 관심종목 저장/삭제
- 뉴스/이슈 요약
- 자동매매 후보 생성
- paper 자동매매 실행
- real 자동매매 실행
- 리스크 제한 검사
- 로그와 상태 이벤트 제공
```

---

## 8. 현재 존재하는 API

기존 KIWOM에는 FastAPI 조회 API가 존재한다.

현재 API:

```text
GET /api/signals/bullish
GET /api/signals/bearish
GET /api/signals/breakdown
GET /api/signals/search
GET /api/stocks/{code}
GET /api/stocks/{code}/chart
GET /api/stocks/{code}/events
GET /api/watchlist/{user_id}
POST /api/watchlist/{user_id}
DELETE /api/watchlist/{user_id}/{code}
GET /api/watchlist/{user_id}/signals
GET /api/watchlist/{user_id}/issues
GET /api/meta/snapshot
GET /api/meta/filters
GET /health
```

이 API들은 웹앱 MVP의 조회 기능에 바로 활용할 수 있다.

---

## 9. 웹앱 전환을 위해 추가할 API

### 9.1 키움 연결 API

```text
POST /api/kiwoom/connect
GET  /api/kiwoom/status
```

용도:

```text
- 키움 로그인 요청
- 연결 상태 확인
- 32비트 환경 문제 확인
- mock 모드 여부 확인
```

---

### 9.2 스캔 제어 API

```text
POST /api/scan/start
POST /api/scan/stop
GET  /api/scan/status
GET  /api/scan/results
POST /api/scan/cache/clear
```

용도:

```text
- 스캔 시작
- 스캔 중지
- 스캔 진행률 조회
- 최신 스캔 결과 조회
- 일봉 캐시 삭제
```

---

### 9.3 추천 API

```text
GET  /api/recommendations
POST /api/recommendations/weights
```

용도:

```text
- 추천 랭킹 조회
- 추천 가중치 조정
- 프리셋 적용
```

---

### 9.4 RS API

```text
GET /api/rs/groups
GET /api/rs/stocks/{code}
```

용도:

```text
- 그룹별 리더/후발 구조 조회
- 특정 종목의 그룹 내 위치 조회
```

초기에는 독립 화면이 아니라 종목 상세 화면에서 사용한다.

---

### 9.5 계좌 API

```text
GET /api/account/snapshot
```

용도:

```text
- 계좌번호
- 주문가능금액
- 예수금
- 평가금액
- 손익금액
- 수익률
```

---

### 9.6 자동매매 API

```text
GET  /api/autotrade/status
POST /api/autotrade/start
POST /api/autotrade/stop
GET  /api/autotrade/candidates
GET  /api/autotrade/positions
GET  /api/autotrade/orders
POST /api/autotrade/universe/build
```

용도:

```text
- 자동매매 엔진 상태 확인
- paper / real 자동매매 시작
- 자동매매 중지
- 후보 목록 조회
- 보유 포지션 조회
- 주문 이력 조회
- 오늘의 유니버스 구성
```

---

### 9.7 로그 / 이벤트 API

```text
GET /api/logs/recent
GET /api/events/stream
```

`/api/events/stream`은 SSE 또는 WebSocket으로 구현한다.

실시간 이벤트 예시:

```text
- 키움 연결 상태 변경
- 스캔 시작
- 현재 스캔 종목
- 스캔 진행률
- 스캔 완료
- 자동매매 시작
- 후보 갱신
- 주문 발생
- 리스크 차단
- 오류 로그
```

---

## 10. 백엔드 설계 원칙

### 10.1 기존 서비스 재사용

웹 전환을 위해 계산 로직을 프론트엔드로 옮기지 않는다.

잘못된 방향:

```text
React에서 시그널 계산
React에서 추천 점수 계산
React에서 RS 계산
React에서 리스크 판단
```

올바른 방향:

```text
Python 백엔드에서 계산
React는 결과 표시와 사용자 입력만 담당
```

---

### 10.2 UI와 도메인 로직 분리

기존 데스크탑 UI에 묶여 있는 로직이 있다면 서비스 계층으로 분리한다.

목표:

```text
Desktop UI
    ↓
Service Layer
    ↑
FastAPI
    ↓
Web UI
```

즉, 데스크탑 앱과 웹앱이 같은 서비스를 사용할 수 있어야 한다.

---

### 10.3 상태 저장 기준

기존 cache 폴더를 유지하되, 웹에서 필요한 상태를 명확히 나눈다.

주요 저장 파일:

```text
cache/daily/
cache/latest_scan.json
cache/watchlist.json
cache/event_cache.json
cache/positions.json
cache/orders.json
cache/autotrade_state.json
cache/universe_today.json
cache/debug/
```

웹에서 우선 사용하는 파일:

```text
latest_scan.json
watchlist.json
event_cache.json
positions.json
orders.json
autotrade_state.json
universe_today.json
```

---

### 10.4 실시간 처리는 이벤트 스트림으로 분리

스캔 진행률이나 자동매매 로그를 매번 polling으로 처리하면 비효율적이다.

권장 방식:

```text
단순 조회: REST API
실시간 상태: SSE 또는 WebSocket
```

초기에는 구현이 쉬운 SSE를 추천한다.

---

### 10.5 자동매매 안전 원칙

자동매매 API는 반드시 안전장치를 포함해야 한다.

필수 원칙:

```text
- paper 모드 우선 구현
- real 모드는 명시적으로 켜야 함
- real 시작 시 비밀번호 또는 확인 입력 필요
- 일일 손실 한도 검사
- 동일 그룹 편중 제한 검사
- 주문 가능 수량 검사
- 목표가 근접 추격 금지
- 차단 사유를 UI에 명확히 표시
- 자동매매 중지 API는 항상 동작해야 함
```

---

## 11. 프론트엔드 기술 구성

추천 스택:

```text
Vite
React
TypeScript
Tailwind CSS
shadcn/ui
TanStack Query
Zustand
lightweight-charts
vite-plugin-pwa
```

역할:

```text
React: 화면 구성
TypeScript: 데이터 타입 안정성
Tailwind CSS: 빠른 UI 스타일링
shadcn/ui: 버튼, 카드, 테이블, 모달 등 기본 컴포넌트
TanStack Query: API 요청/캐싱
Zustand: 전역 UI 상태
lightweight-charts: 캔들 차트
vite-plugin-pwa: Chrome 설치형 앱 구성
```

---

## 12. 프론트엔드 폴더 구조

```text
KIWOMWEB/
 ├─ src/
 │   ├─ app/
 │   │   ├─ routes/
 │   │   ├─ layout/
 │   │   └─ providers/
 │   ├─ pages/
 │   │   ├─ ScanPage.tsx
 │   │   ├─ StockDetailPage.tsx
 │   │   └─ AutoTradePage.tsx
 │   ├─ components/
 │   │   ├─ layout/
 │   │   ├─ table/
 │   │   ├─ chart/
 │   │   ├─ filters/
 │   │   ├─ cards/
 │   │   ├─ autotrade/
 │   │   └─ common/
 │   ├─ api/
 │   │   ├─ client.ts
 │   │   ├─ kiwoomApi.ts
 │   │   ├─ scanApi.ts
 │   │   ├─ stockApi.ts
 │   │   ├─ recommendApi.ts
 │   │   ├─ rsApi.ts
 │   │   ├─ watchlistApi.ts
 │   │   ├─ autotradeApi.ts
 │   │   └─ eventApi.ts
 │   ├─ stores/
 │   │   ├─ appStatusStore.ts
 │   │   └─ selectedStockStore.ts
 │   ├─ types/
 │   │   ├─ stock.ts
 │   │   ├─ scan.ts
 │   │   ├─ recommendation.ts
 │   │   ├─ rs.ts
 │   │   ├─ chart.ts
 │   │   ├─ autotrade.ts
 │   │   └─ api.ts
 │   ├─ utils/
 │   └─ main.tsx
 ├─ public/
 │   ├─ manifest.webmanifest
 │   └─ icons/
 ├─ vite.config.ts
 └─ package.json
```

---

## 13. PWA 구성

Chrome에서 앱처럼 보이게 하려면 다음 구성이 필요하다.

```text
manifest.webmanifest
service worker
앱 아이콘
theme_color
background_color
display: standalone
start_url
오프라인 fallback
```

예시:

```json
{
  "name": "KIWOM Stock Screener",
  "short_name": "KIWOM",
  "start_url": "/",
  "display": "standalone",
  "background_color": "#0f172a",
  "theme_color": "#0f172a",
  "icons": [
    {
      "src": "/icons/icon-192.png",
      "sizes": "192x192",
      "type": "image/png"
    },
    {
      "src": "/icons/icon-512.png",
      "sizes": "512x512",
      "type": "image/png"
    }
  ]
}
```

설치 후에는 Chrome 주소창이 없는 독립 앱처럼 실행된다.

---

## 14. 개발 단계

### 1단계: Read-only MVP

목표:

```text
- PWA 기본 구조 생성
- 공통 레이아웃 생성
- 종목 스캔 결과 조회
- 종목 상세 조회
- 차트 조회
- 추천 순위 조회
- 관심종목/이슈 조회
```

이 단계에서는 자동매매 시작/중지 기능은 넣지 않는다.

---

### 2단계: 스캔 제어 추가

목표:

```text
- 키움 연결 API 추가
- 스캔 시작 API 추가
- 스캔 중지 API 추가
- 캐시 삭제 API 추가
- 스캔 진행률 표시
- 최근 로그 표시
```

---

### 3단계: 필터/추천/관심종목 고도화

목표:

```text
- 기본 필터
- 수치 필터
- 고급 규칙 필터
- 프리셋 필터
- 추천 가중치 조절
- 관심종목 추가/삭제
- 이슈 상세 팝업
```

---

### 4단계: 차트 고도화

목표:

```text
- 캔들 차트
- MA5 / MA20 / MA60 / MA120
- 거래량
- 박스권 상단/하단
- 분석 요약 패널
- 매매 계획 패널
- RS 비교 패널
- 이슈 패널
```

---

### 5단계: paper 자동매매

목표:

```text
- paper 자동매매 시작
- paper 자동매매 중지
- 자동매매 후보 조회
- 후보 차단 사유 표시
- 가상 포지션 표시
- 가상 주문 이력 표시
- 리스크 제한 표시
```

---

### 6단계: real 자동매매

목표:

```text
- real 모드 추가
- 비밀번호/확인 입력
- 계좌 스냅샷 표시
- 주문 가능 금액 표시
- 실주문 전송
- 주문 이력 저장
- 손실 한도 검사
- 긴급 정지 기능
```

real 자동매매는 가장 마지막에 붙인다.

---

## 15. 개발 우선순위

우선순위:

```text
1. 백엔드 기존 API 실행 확인
2. React PWA 프로젝트 생성
3. 공통 레이아웃/상태바/사이드바 구현
4. 종목 스캔 결과 조회 화면 구현
5. 종목 상세/차트 화면 구현
6. 추천 순위 탭 구현
7. 관심종목/이슈 탭 구현
8. 스캔 시작/중지 API 연결
9. 실시간 로그/SSE 연결
10. paper 자동매매 화면 구현
11. real 자동매매 안전장치 구현
```

---

## 16. 실제 작업용 프롬프트

```text
너는 기존 Python KIWOM 데스크탑 앱을 Chrome 설치형 PWA 웹앱으로 전환하는 프론트엔드/백엔드 설계 에이전트야.

목표:
- 기존 KIWOM의 FastAPI와 내부 서비스를 유지한다.
- React + TypeScript + Vite 기반 PWA를 만든다.
- Chrome에서 설치 가능한 앱처럼 보이게 만든다.
- 기존 데스크탑 탭(Main, 추천, RS, Chart, 자동매매)을 그대로 복사하지 않는다.
- 화면은 종목 스캔, 종목 상세, 자동매매 3개로 줄인다.

화면 구성:
1. 종목 스캔
   - 기존 Main 기능
   - 추천 순위 탭 포함
   - 필터 포함
   - 관심종목 추가 버튼 포함

2. 종목 상세
   - 차트
   - 분석 요약
   - 매매 계획
   - RS 비교
   - 이슈 탭 포함

3. 자동매매
   - paper / real 모드
   - 후보
   - 포지션
   - 주문 이력
   - 리스크 탭 포함

백엔드 방향:
- 기존 Python 서비스 재사용
- React에서 계산하지 않음
- FastAPI API 확장
- REST API와 SSE를 분리
- 자동매매는 paper 우선, real은 마지막

우선 구현 범위:
- PWA 기본 구조
- 공통 레이아웃
- 종목 스캔 결과 조회
- 종목 상세/차트 조회
- 추천 순위 조회
- 관심종목/이슈 조회

아직 구현하지 않을 것:
- real 자동매매 실행
- 실제 주문 전송
- 계좌 비밀번호 저장

먼저 전체 폴더 구조와 라우팅 구조를 설계하고,
그 다음 ScanPage, StockDetailPage, AutoTradePage의 초안 코드를 작성해줘.
```

---

## 17. 최종 결론

처음부터 많은 화면을 만드는 것보다 다음 3개 화면으로 줄이는 것이 좋다.

```text
종목 스캔
종목 상세
자동매매
```

이 구조의 장점:

```text
- 사용 흐름이 단순하다.
- 기존 기능을 대부분 흡수할 수 있다.
- 추천/RS/차트/관심종목 기능이 흩어지지 않는다.
- 자동매매는 위험 기능이므로 독립적으로 관리할 수 있다.
- MVP 개발 범위가 줄어든다.
- 이후 필요할 때 Dashboard, RS, Watchlist 화면을 확장할 수 있다.
```

결론적으로 이 프로젝트는 기존 KIWOM을 새로 만드는 것이 아니라, 기존 KIWOM을 로컬 분석/거래 엔진으로 유지하고 Chrome PWA를 새 UI로 붙이는 방식으로 진행하는 것이 가장 현실적이다.
