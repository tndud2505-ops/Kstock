# KIWOM Screener — AI 협업 핸드오프 문서

> **최종 갱신**: 2026-03-28
> **목적**: 다른 AI 에이전트가 이 프로젝트를 즉시 이해하고, 코드를 수정하거나 지침을 줄 수 있도록 하는 단일 참조 문서

---

## 1. 프로젝트 개요

| 항목 | 내용 |
|------|------|
| **이름** | Kiwoom Screener (KIWOM) |
| **언어** | Python 3.11 (반드시 **32-bit**, 키움 OpenAPI+ 제약) |
| **UI** | PyQt5 (QMainWindow → QTabWidget → 4개 페이지) |
| **데이터** | 키움증권 OpenAPI+ (pykiwoom 래퍼) |
| **가상환경** | `.venv/` (32-bit Python, pandas/numpy/PyQt5/pykiwoom) |
| **진입점** | `app.py` → `MainWindow` |
| **총 코드량** | 약 4,500줄 (13개 파일) |

### 핵심 기능
1. **스캔** — 한국 주식 2,000+개를 순회하며 정배열/패턴/외국인 매매를 분석
2. **등급 판정** — 패턴·RS·수치 기준으로 1등급/2등급/미분류 분류
3. **RS** — 업종 그룹 내 leader-laggard 상대강도 점수 산출
4. **추천** — TotalScore(RS×패턴×퀄리티 가중합)로 종목 랭킹 + JSON 스냅샷 저장
5. **차트** — 캔들+이동평균+거래량+외국인 평단선 렌더링
6. **필터** — 패턴·RS·gap·ATR·pullback 등 다차원 필터링

---

## 2. 폴더 구조 & 파일 역할

```
KIWOM/
├── app.py                          # 진입점 (32-bit 검증, Qt 앱 생성)
├── kiwoom_client.py                # 키움 OpenAPI 래퍼 (TR 호출, 캐시, 로그인)
├── style.py                        # 전역 Qt 스타일시트
├── universe_kr_template.py         # 기본 종목 유니버스 (섹터별 그룹핑)
├── 아키텍처문서.md                   # 레이어 설계 문서
├── AI_HANDOFF.md                   # ← 이 문서
│
├── common/
│   └── debug_utils.py              # JSONL 디버그 로거
│
├── data/
│   └── collector.py                # 원천 데이터 수집·정규화·검증
│
├── logic/
│   └── rs_laggard.py               # RS leader-laggard 알고리즘 (순수 계산)
│
├── services/
│   ├── models.py                   # 모든 dataclass 정의
│   ├── stock_service.py            # 단건 종목 분석 (패턴, MA, feature)
│   ├── scan_service.py             # 다건 스캔 루프 + 등급 판정
│   ├── rs_service.py               # RS 서비스 인터페이스
│   ├── chart_service.py            # 차트 payload 생성
│   ├── recommendation_service.py   # TotalScore 계산, JSON 스냅샷, Slack/API 쿼리
│   └── SERVICE_CONTRACTS.md        # 서비스 입출력 계약 명세
│
├── renderers/
│   └── chart_renderer.py           # 캔들차트 렌더러
│
├── ui/
│   ├── main_window.py              # 서비스 조립 + 시그널 라우팅
│   └── pages/
│       ├── main_page.py            # 스캔/필터 페이지
│       ├── recommend_page.py       # 추천 랭킹 페이지
│       ├── rs_page.py              # RS 분석 페이지
│       └── chart_page.py           # 차트 페이지
│
└── cache/
    ├── daily/                      # 종목별 일봉 pickle 캐시
    ├── latest_scan.json            # 최신 추천 스냅샷 (JSON)
    └── debug/                      # JSONL 디버그 로그
        ├── collector.jsonl
        ├── kiwoom_client.jsonl
        ├── scan_service.jsonl
        ├── rs_laggard.jsonl
        ├── rs_service.jsonl
        └── main_window.jsonl
```

---

## 3. 아키텍처 레이어

```
┌─────────────────────────────────────────────┐
│  UI Layer                                   │
│  main_window.py → pages/{main,recommend,    │
│                         rs,chart}_page.py   │
├─────────────────────────────────────────────┤
│  Service Layer                              │
│  stock_service / scan_service /             │
│  rs_service / chart_service /               │
│  recommendation_service                     │
├─────────────────────────────────────────────┤
│  Logic Layer                                │
│  rs_laggard.py (순수 계산)                   │
├─────────────────────────────────────────────┤
│  Data Layer                                 │
│  collector.py (정규화/검증)                   │
├─────────────────────────────────────────────┤
│  Infrastructure                             │
│  kiwoom_client.py (OpenAPI, 캐시)            │
└─────────────────────────────────────────────┘
```

### 호출 규칙 (반드시 준수)
| 허용 | 금지 |
|------|------|
| UI → Service | UI → Collector 직접 ✗ |
| Service → Collector | UI → Logic 직접 ✗ |
| RSService → rs_laggard.py | Logic → UI ✗ |
| ChartService → ChartRenderer | Logic → KiwoomClient ✗ |
| Service → models.py | Renderer → Service ✗ |

---

## 4. 데이터 모델 (services/models.py)

### 핵심 dataclass 요약

#### 메타/수집
| 클래스 | 핵심 필드 | 용도 |
|--------|-----------|------|
| `SymbolMeta` | code, name, market, industry, group_key, is_etf | 종목 메타데이터 |
| `CollectedSymbolData` | code, meta, daily_df, ok, error, warnings | Collector 출력 |

#### 분석/스캔
| 클래스 | 핵심 필드 | 용도 |
|--------|-----------|------|
| `AnalysisResult` | ma_status, pattern_name, pattern_score, feature_dict, foreign_avg/gap | 단건 분석 결과 |
| `ScanItemResult` | collected, ma_status, pattern_name, pattern_score, display_group | 스캔 단위 결과 |
| `ScanDecision` | ok, reason | 통과 여부 |
| `MainRowData` | grade, pattern_score, rs_score, similarity, gap20, atr... | UI 테이블 행 |

#### RS
| 클래스 | 핵심 필드 | 용도 |
|--------|-----------|------|
| `RSItem` | rs_value, rs_gap, similarity, trend_score, total_score, is_laggard_candidate | 종목별 RS |
| `RSGroupResult` | group_key, leader_code, items | 그룹별 RS |
| `RSComputedData` | groups, by_code | RS 전체 결과 |

#### 추천/필터
| 클래스 | 핵심 필드 | 용도 |
|--------|-----------|------|
| `FilterCriteria` | patterns, min_pattern_score, min_rs_score, gap/atr/pullback ranges | 필터 조건 |
| `RecommendationWeights` | rs, pattern, quality + normalized() | 가중치 설정 |
| `RecommendationRowData` | rank, total_score, grade, quality_score, reason... | 추천 행 |
| `RecommendationSnapshot` | scanned_at, weights, items, schema_version | JSON 저장 단위 |

#### 차트
| 클래스 | 핵심 필드 | 용도 |
|--------|-----------|------|
| `ChartPayload` | daily_df, feature_dict, valid, last_close | 렌더러 입력 |

---

## 5. 주요 흐름 상세

### 5-A. 스캔 → 등급 → 추천 전체 흐름

```
사용자 [스캔 시작] 클릭
  │
  ▼
MainWindow.handle_scan()
  │ universe 확정 (코드 입력 또는 default_universe)
  ▼
ScanService.start(metas)
  │ QTimer 루프: 종목당 1 step
  │   ├─ collector.collect_daily(code) → CollectedSymbolData
  │   ├─ stock_service.analyze_collected(collected) → AnalysisResult
  │   │    ├─ get_ma_status(df) → "BULLISH"/"MIXED"/"INSUFFICIENT"
  │   │    ├─ _classify_pattern_v2() → pattern_name
  │   │    ├─ _score_pattern_v2() → pattern_score (0~100)
  │   │    └─ feature_dict 생성 (gap20, atr, vol_ratio 등)
  │   ├─ evaluate_scan_pass(analysis) → ScanDecision (통과/탈락)
  │   └─ callback: on_item_done(ScanItemResult)
  ▼
ScanService._finish() → on_finished 콜백
  │
  ▼
MainWindow._on_scan_finished()
  ├─ rs_service.compute_from_collected(collected_by_code)
  │    └─ logic/rs_laggard.compute_rs(price_map, meta_map)
  │         ├─ 그룹별 leader 선정 (최고 수익률)
  │         ├─ similarity = Pearson ρ (일간수익률 vs leader)
  │         ├─ trend_score = MA위치 + 기울기
  │         └─ total_score = 가중합 (0~100)
  │    → RSComputedData (groups + by_code 인덱스)
  │
  ├─ scan_service.build_main_rows(scan_items, rs_data)
  │    └─ _grade_scan_item() 등급 판정:
  │         1등급: MIXED + (EARLY_TURN|TIGHT_BASE|BREAKOUT_READY)
  │                + pattern_score≥55 + RS≥40 + similarity≥0.5
  │         2등급: 완화된 조건 (RS≥30, similarity≥0.3)
  │         미분류: 위 기준 미충족
  │
  ├─ MainPage.set_all_rows(all_main_rows)
  │
  └─ _refresh_recommendations()
       ├─ recommend_service.build_recommendations(rows, weights, grade_filter)
       │    ├─ compute_quality_score(atr, gap20, gap60, vol_ratio, similarity)
       │    │    → 5개 팩터 평균 (0~100)
       │    ├─ compute_total_score(rs, pattern, quality, weights)
       │    │    → 가중합 (자동 정규화)
       │    └─ 정렬 + rank 부여
       ├─ RecommendPage.set_results(recs)
       └─ _save_snapshot()
            └─ save_snapshot_json() → cache/latest_scan.json (원자적 저장)
```

### 5-B. 추천 JSON 스냅샷 구조

```json
{
  "schema_version": 1,
  "scanned_at": "2026-03-28T15:30:00+09:00",
  "weights": { "rs": 50.0, "pattern": 35.0, "quality": 15.0 },
  "items": [
    {
      "rank": 1,
      "total_score": 82.5,
      "grade": "1등급",
      "code": "005930",
      "name": "삼성전자",
      "group_key": "semiconductor",
      "pattern_name": "TIGHT_BASE",
      "pattern_score": 72.0,
      "rs_score": 65.3,
      "quality_score": 78.1,
      "reason": "TIGHT_BASE / RS 65.3 / gap20 1.2% / ATR 1.5% / rebound20 3.1%",
      "similarity": 0.82,
      "gap20": 1.2,
      "gap60": 2.5,
      "atr": 1.5,
      "pullback20": -5.2,
      "rebound20": 3.1,
      "vol_ratio": 1.3,
      "scanned_at": "2026-03-28T15:30:00+09:00"
    }
  ]
}
```

### 5-C. RS 알고리즘 (logic/rs_laggard.py)

```
입력: price_map (코드→DataFrame), meta_map (코드→SymbolMeta)

1) 그룹핑: group_key → industry → "UNGROUPED"
2) 그룹별 처리 (_score_group):
   a. 종가 정렬 (inner join, lookback 트림)
   b. rs_value = (close[-1] / close[-(window+1)]) - 1  (최근 N일 수익률)
   c. leader = rs_value 최대인 코드
   d. similarity = Pearson ρ (일간수익률 vs leader)
   e. trend_score = 0.5×(price>MA) + 0.5×(slope>0)
   f. rs_gap = leader_rs - code_rs
   g. total_score = (w_gap×gap_norm + w_sim×sim_norm + w_trend×trend) × 100
   h. is_laggard = (not leader) AND (gap>0) AND (score ≥ 30)

기본 설정 (LaggardConfig):
  corr_lookback=60, rs_window=20, ma_window=20
  w_gap=0.55, w_sim=0.25, w_trend=0.20
  laggard_min_score=30.0, score_max=100.0
```

### 5-D. 패턴 분류 체계 (stock_service.py)

| 패턴 | 의미 | 핵심 조건 | PatternScore 범위 |
|------|------|-----------|-------------------|
| `EARLY_TURN` | 초기 반전 | MA MIXED + slope_ma20 상승 + close>MA20 + MA20<MA60 | 55~85 + 보너스 |
| `TIGHT_BASE` | 눌림목 베이스 | ATR<2% + gap20∈[-2%,+3%] + pullback 적정 | 60~90 |
| `BREAKOUT_READY` | 돌파 대기 | gap20>-1% + close≈20일 고점(2% 이내) + 거래량↑ | 65~95 |
| `UP_CHANNEL` | 상승 채널 | BULLISH + slope20>0 + gap20>0 | 50~80 |
| `EXTENDED` | 과열/이격 | gap20>8% or gap60>15% | 20~40 (페널티) |
| `WEAK_MIXED` | 약세 혼합 | MIXED이나 위 패턴 해당 안됨 | 25~50 |
| `NONE` | 해당 없음 | 위 어느 것도 아님 | 10~30 |

### 5-E. 등급 판정 기준 (scan_service._grade_scan_item)

```
1등급 조건 (모두 충족):
  ✓ ma_status == "MIXED"
  ✓ pattern ∈ {EARLY_TURN, TIGHT_BASE, BREAKOUT_READY}
  ✓ pattern_score ≥ 55
  ✓ rs_score ≥ 40
  ✓ similarity ≥ 0.5
  ✓ gap20 ∈ [-3%, +6%]
  ✓ atr ≤ 3.5%
  ✓ gap60 ∈ [-5%, +12%]
  ✓ pullback20 ∈ [-15%, 0%]
  ✓ rebound20 ∈ [0%, +10%]
  ✓ vol_ratio ∈ [0.6, 3.0]

2등급 조건 (완화):
  ✓ ma_status == "MIXED"
  ✓ pattern ∈ {EARLY_TURN, TIGHT_BASE, BREAKOUT_READY, UP_CHANNEL}
  ✓ rs_score ≥ 30
  ✓ similarity ≥ 0.3
  ✓ (나머지 수치 조건 완화)

미분류: 위 기준 미충족
```

### 5-F. TotalScore 계산 (recommendation_service.py)

```
QualityScore = avg(유효팩터) 중:
  ATR:        max(0, 1 - atr/3) × 100      (타이트할수록 좋음)
  gap20:      이상적 1.5%, 윈도우 [-2%, +6%]
  gap60:      이상적 2.0%, 유효 [-3%, +10%]
  vol_ratio:  이상적 1.2, 유효 [0.5, 3.0]
  similarity: similarity × 100

TotalScore = w_rs × RS + w_pat × PatternScore + w_qual × QualityScore
  (가중치는 자동 정규화: 합=1)

프리셋:
  균형형:     RS=50, Pattern=35, Quality=15
  RS 우선형:  RS=65, Pattern=25, Quality=10
  패턴 우선형: RS=35, Pattern=50, Quality=15
  안정형:     RS=40, Pattern=30, Quality=30
```

---

## 6. 서비스별 API 레퍼런스

### 6-A. kiwoom_client.py (KiwoomClient)

```python
login() -> None                          # 로그인 (CommConnect + 폴링)
ensure_login() -> None                   # 미연결시 자동 로그인
is_connected() -> bool                   # 연결 상태 확인
get_codes_kospi_kosdaq() -> list[str]    # KOSPI+KOSDAQ 전체 코드
get_name(code: str) -> str               # 종목명
get_daily(code: str, end_yyyymmdd) -> DataFrame  # 일봉 (캐시 우선)
get_current_price(code: str) -> int|None # 현재가 (opt10001)
get_foreign_avg_prices(code, end, windows) -> dict  # 외국인 평단
get_meta_map(codes: list) -> dict        # {code: {name, industry, ...}}
```

### 6-B. data/collector.py (MarketDataCollector)

```python
collect_daily(code, end_yyyymmdd, *, meta) -> CollectedSymbolData
collect_many(metas, end_yyyymmdd) -> dict[str, CollectedSymbolData]
build_default_universe() -> list[SymbolMeta]
```

**정규화 규칙**: 컬럼명 통일(`date/open/high/low/close/volume`), 숫자변환, 날짜 오름차순, 음수가격 보정

### 6-C. services/stock_service.py

```python
# 모듈 함수
analyze_collected(collected) -> AnalysisResult    # 주 분석 진입점
evaluate_scan_pass(analysis) -> ScanDecision      # 통과 여부
get_ma_status(df) -> str                          # "BULLISH"/"MIXED"/"INSUFFICIENT"

# StockService 클래스
analyze_cached(collected) -> AnalysisResult       # 캐시 데이터 + 외국인
analyze_code(code) -> AnalysisResult              # 수집 + 분석 + 외국인
```

### 6-D. services/scan_service.py (ScanService)

```python
start(metas_or_codes) -> None    # QTimer 기반 비동기 스캔
stop() -> None                   # 스캔 중지

# 콜백 (MainWindow에서 할당)
on_log: Callable[[str], None]
on_progress: Callable[[int, int, int], None]
on_item_done: Callable[[ScanItemResult], None]
on_finished: Callable[[str], None]

# 결과 빌더
build_main_rows(scan_items, rs_data) -> (dict, list, list)   # 등급별 분리
build_all_main_rows(scan_items, rs_data) -> list[MainRowData] # 전체 (미분류 포함)
```

### 6-E. services/rs_service.py (RSService)

```python
compute_from_collected(collected_by_code: dict) -> RSComputedData
# 내부: price_map/meta_map 조립 → logic/rs_laggard.compute_rs() 위임
```

### 6-F. services/recommendation_service.py

```python
# 프리셋
WEIGHT_PRESETS: dict[str, RecommendationWeights]   # 균형형, RS우선형, 패턴우선형, 안정형
FILTER_PRESETS: dict[str, FilterCriteria]           # 초기반전형, 눌림베이스형, 돌파대기형 등

# 모듈 함수
compute_quality_score(atr, gap20, gap60, vol_ratio, similarity) -> float
compute_total_score(rs, pattern, quality, weights) -> float
apply_filter(rows: list[MainRowData], criteria: FilterCriteria) -> list[MainRowData]
save_snapshot_json(snapshot, path?) -> Path        # 원자적 저장
load_snapshot_json(path?) -> RecommendationSnapshot | None

# Slack/API 쿼리 (JSON 파일 기반)
get_top_recommendations(n=10, grade_filter, preset?, path?) -> list[RecommendationRowData]
search_recommendations(keyword?, group?, pattern?, min_total_score, grade_filter, path?) -> list
get_stock_detail(code, path?) -> RecommendationRowData | None
get_snapshot_meta(path?) -> dict | None   # schema_version, scanned_at, total_items, grade_counts

# RecommendationService 클래스
build_recommendations(all_rows, weights, grade_filter) -> list[RecommendationRowData]
build_snapshot(rows, weights, scanned_at?) -> RecommendationSnapshot
```

---

## 7. UI 구조

### 탭 구성
```
QMainWindow (MainWindow)
  └── QTabWidget
        ├── Tab 0: "Main"  → MainPage      (스캔 + 필터)
        ├── Tab 1: "추천"  → RecommendPage  (TotalScore 랭킹)
        ├── Tab 2: "RS"    → RSPage         (RS 분석)
        └── Tab 3: "Chart" → ChartPage      (캔들 차트)
```

### MainWindow 서비스 소유

```python
self.client           = KiwoomClient()
self.collector        = MarketDataCollector(client)
self.stock_service    = StockService(client, collector)
self.scan_service     = ScanService(client, collector)
self.rs_service       = RSService()
self.chart_service    = ChartService()
self.recommend_service = RecommendationService()
```

### 시그널/콜백 라우팅

```
MainPage.connect_clicked    → MainWindow.handle_connect()
MainPage.scan_clicked       → MainWindow.handle_scan()
MainPage.stop_clicked       → MainWindow.handle_stop()
MainPage.analyze_clicked    → MainWindow.handle_analyze()
MainPage.row_selected       → MainWindow.handle_select_code()
RecommendPage.row_selected  → MainWindow.handle_select_code()
RecommendPage.refresh_requested → MainWindow._refresh_recommendations()
RSPage.compute_clicked      → MainWindow.handle_compute_rs()
RSPage.row_selected         → MainWindow.handle_select_code()
ChartPage.request_refresh   → MainWindow.handle_analyze()
```

### 주요 인스턴스 변수 (MainWindow)

```python
scan_results: Dict[str, MainRowData]          # 등급 판정된 결과만
scan_items_by_code: Dict[str, ScanItemResult]  # 스캔 통과 전체
rs_results: RSComputedData | None
collected_by_code: Dict[str, object]
all_main_rows: list[MainRowData]               # 필터/추천용 (미분류 포함)
```

---

## 8. 데이터 규칙

### 일봉 DataFrame 표준 컬럼
| 컬럼 | 타입 | 정렬 |
|------|------|------|
| `date` | datetime64 | 오름차순 (과거→최신) |
| `open` | float64 | |
| `high` | float64 | |
| `low` | float64 | |
| `close` | float64 | |
| `volume` | float64 | |

- **최신 데이터 = 마지막 row**
- 서비스/로직은 역정렬 원본을 가정하지 않음
- 모든 원천 데이터 이슈는 collector에서 1차 방어

### 캐시 정책
- 일봉: `cache/daily/{code}.pkl` (pickle)
- 추천 스냅샷: `cache/latest_scan.json` (원자적 tmp + rename)
- 디버그: `cache/debug/*.jsonl` (append-only)

---

## 9. 환경 / 실행

### 실행 방법
```powershell
& c:\DeVelop\KIWOM\.venv\Scripts\python.exe c:\DeVelop\KIWOM\app.py
```

### 필수 조건
- **Python 32-bit** (64-bit 시 app.py에서 즉시 종료)
- 키움 OpenAPI+ 설치 (`C:\OpenAPI\`)
- OCX 등록: `regsvr32 C:\OpenAPI\khopenapi.ocx`
- 주요 패키지: `pykiwoom`, `pandas`, `numpy`, `PyQt5`, `matplotlib`

### 키움 환경 트러블슈팅
- OCX 삭제 에러 (code 183): 프로세스 종료 → `_khopenapi.ocx`에서 복원 → regsvr32
- `opcommapi.dll` / `opcomms.dll` 잠금: `_` 접두사 백업에서 복원
- `kiwoom_client.py._repair_openapi_core_files()`가 lazy-init 시 자동 복원 시도

---

## 10. JSON/Slack 연동 준비 상태

### 구현 완료
- [x] `RecommendationSnapshot` dataclass (schema_version=1)
- [x] 원자적 JSON 저장/로드 (save_snapshot_json / load_snapshot_json)
- [x] 스캔 완료 시 자동 저장 (MainWindow._save_snapshot)
- [x] Slack/API 쿼리 함수 4종:
  - `get_top_recommendations(n, grade_filter, preset)`
  - `search_recommendations(keyword, group, pattern, min_score, grade)`
  - `get_stock_detail(code)`
  - `get_snapshot_meta()`

### 미구현 / 향후 작업
- [ ] FastAPI 서버 엔드포인트 (쿼리 함수를 API로 노출)
- [ ] Slack Bot 연동 (slash command → 쿼리 함수 호출)
- [ ] 스냅샷 이력 관리 (현재는 latest 1개만 유지)
- [ ] WebSocket 실시간 알림

---

## 11. AI 에이전트 분업 가이드

### 파일 소유권 매트릭스

| 담당 영역 | 읽기 가능 | 수정 가능 | 절대 수정 금지 |
|-----------|-----------|-----------|---------------|
| **데이터/수집** | 전체 | kiwoom_client.py, collector.py | UI 파일 |
| **패턴/분석** | 전체 | stock_service.py, models.py | UI 파일, rs_laggard.py |
| **RS 알고리즘** | 전체 | rs_laggard.py, rs_service.py | UI 파일 |
| **스캔/등급** | 전체 | scan_service.py | Logic 파일 |
| **추천/랭킹** | 전체 | recommendation_service.py, models.py | UI 파일 |
| **UI - Main** | 전체 | main_page.py | Service 내부 로직 |
| **UI - 추천** | 전체 | recommend_page.py | Service 내부 로직 |
| **UI - RS** | 전체 | rs_page.py | Logic 내부 |
| **UI - Chart** | 전체 | chart_page.py, chart_renderer.py | Service 내부 로직 |
| **Slack/API** | 전체 | 새 파일 (api_server.py 등) | 기존 UI 파일 |

### 수정 시 반드시 확인할 것
1. **models.py 변경 시** → SERVICE_CONTRACTS.md 동기화
2. **서비스 반환 형식 변경 시** → 해당 UI 페이지 확인
3. **등급 기준 변경 시** → scan_service._grade_scan_item + 추천 로직 연쇄 확인
4. **패턴 추가/변경 시** → stock_service + scan_service + main_page._HELP_TEXTS + recommend_page._REC_HELP 모두 갱신
5. **가중치/프리셋 변경 시** → recommendation_service.WEIGHT_PRESETS + recommend_page UI 동기화

### 코드 컨벤션
- 반환: **dataclass 또는 고정 dict** (tuple 반환 금지)
- 예외: 환경 문제 → `RuntimeError`, 데이터 문제 → `error` 필드에 기록
- 로깅: `cache/debug/*.jsonl`에 append_jsonl_debug()
- 정렬: 코드 모듈 레벨 상수 → 함수 → 클래스 순서
- UI: 서비스는 Qt 위젯 직접 접근 금지, models의 dataclass만 사용

---

## 12. 빠른 참조: 파일별 줄 수 & 핵심 함수

| 파일 | ~줄수 | 핵심 진입점 |
|------|-------|------------|
| app.py | 58 | `main()` |
| kiwoom_client.py | 470 | `login()`, `get_daily()`, `get_codes_kospi_kosdaq()` |
| collector.py | 139 | `collect_daily()`, `collect_many()` |
| rs_laggard.py | 546 | `compute_rs(price_map, meta_map, config)` |
| models.py | 445 | 모든 dataclass 정의 |
| stock_service.py | 475 | `analyze_collected()`, `evaluate_scan_pass()` |
| scan_service.py | 287 | `start()`, `build_main_rows()`, `_grade_scan_item()` |
| recommendation_service.py | 638 | `build_recommendations()`, `save_snapshot_json()`, `get_top_recommendations()` |
| rs_service.py | ~100 | `compute_from_collected()` |
| chart_service.py | ~80 | `from_analysis()` |
| main_window.py | 169 | `handle_scan()`, `_on_scan_finished()`, `_refresh_recommendations()` |
| main_page.py | 736 | `set_all_rows()`, `_on_apply_filter()` |
| recommend_page.py | 483 | `set_results()`, `get_weights()`, `get_grade_filter()` |

---

## 13. 용어 사전

| 용어 | 의미 |
|------|------|
| **정배열 (BULLISH)** | MA5 > MA20 > MA60 > MA120 순서 |
| **혼합 (MIXED)** | 이동평균선 순서 뒤섞임 |
| **RS** | Relative Strength — 그룹 내 상대 강도 |
| **Leader** | 그룹 내 최고 수익률 종목 |
| **Laggard** | 리더 대비 수익률 열위이나 회복 가능성 있는 종목 |
| **Similarity** | 리더와의 일간수익률 Pearson 상관계수 |
| **PatternScore** | 차트 패턴 품질 (0~100) |
| **QualityScore** | 수치적 자리 품질 — ATR, gap, vol_ratio, similarity 평균 |
| **TotalScore** | 최종 추천 점수 — RS·Pattern·Quality 가중합 |
| **등급** | 1등급(최고품질), 2등급(양호), 미분류(기준미달) |
| **group_key** | 업종 그룹 키 (semiconductor, auto, battery 등) |
| **gap20** | (close / MA20 - 1) × 100 (%) |
| **atr** | Average True Range (%) |
| **스냅샷** | 특정 시점의 추천 결과 JSON 파일 |

---

## 14. 알려진 제약 / 주의사항

1. **32-bit 전용** — 키움 OpenAPI+가 32-bit COM이므로 64-bit Python 사용 불가
2. **메인 스레드** — 키움 COM은 메인 스레드에서만 동작, QTimer 기반 비동기 처리
3. **TR 제한** — 초당 약 3.3회, `kiwoom_client._throttle()`로 0.3초 간격 강제
4. **OCX 잠금** — 키움 업데이터가 간헐적으로 OCX 파일 잠금 → `_repair_openapi_core_files()` 자동 복구
5. **market close** — 장 마감 후에만 완전한 일봉 데이터 조회 가능
6. **그룹핑** — `universe_kr_template.py`의 group_key가 RS 그룹핑의 기본 키
