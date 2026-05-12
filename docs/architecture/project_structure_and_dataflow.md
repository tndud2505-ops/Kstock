# KIWOM 프로젝트 구조 및 데이터 흐름 문서

작성일: 2026-04-07 (최초: 2026-04-02)
기준: vertical-slice + Clean Architecture 혼합 구조

주의:
- 아래의 `application/domain/infra/ui` 구분은 현재 저장소의 "개념적 레이어"를 설명한다.
- 실제 파일 배치는 중첩 폴더 대신 `*_application.py`, `*_domain.py`, `*_infra.py`, `*_ui.py` 같은 flat suffix naming을 주로 사용한다.
- 예: `domains/scan/scan_service_application.py`, `domains/scan/analysis_logic_domain.py`, `domains/watchlist/watchlist_store_infra.py`
- 현재 사용자-facing 앱은 `KIWOMWEB/` React 프론트엔드와 `platform/api/` FastAPI API를 중심으로 본다. PyQt 문서는 legacy desktop 흐름을 설명할 때만 참고한다.

---

## 0) 폴더를 나누는 기준 (설계 원칙)

### 기준 1 — 기능 단위 분리 (Vertical Slice)

"화면-서비스-로직-저장"이 하나의 기능 단위 안에 다 있어야 한다는 원칙.
예: scan 기능에 관한 것은 domains/scan/ 하나에만 있어야 하고,
다른 폴더가 scan 내부 구현을 직접 import하면 안 된다.

```
domain/scan/
  ├── application/   ← 외부에서 호출하는 서비스(진입점)
  ├── domain/        ← 순수 비즈니스 로직(계산, 분류, 판단)
  ├── infra/         ← 외부 의존(키움 API, 파일 I/O)
  └── ui/            ← PyQt 화면
```

각 하위 폴더의 의미:
- application: "무엇을 할 수 있는가" → 서비스 클래스, 진입 함수
- domain:      "어떻게 판단하는가" → 점수계산, 패턴분류, 필터 로직 (외부 I/O 없음)
- infra:        "어떻게 데이터를 가져오는가" → 키움 TR 요청, 파일 read/write
- ui:           "어떻게 보여주는가" → PyQt 위젯, 이벤트 콜백

### 기준 2 — 의존 방향 고정 (Dependency Rule)

```
[ui] → [application] → [domain]   (단방향)
[application] → [infra]            (application이 infra를 씀)
[domain]은 infra/ui를 몰라야 함
```

이 규칙 덕분에 domain 로직이 키움 API 없이도 단독 테스트 가능하고,
UI를 바꿔도 domain/application에 영향이 없다.

### 기준 3 — 공유 vs 도메인 분리

두 개 이상의 도메인이 쓰는 것은 → shared/ 에 둔다.
특정 도메인에서만 쓰는 것은 → 해당 domains/xxx/ 안에 둔다.

- shared/models/: 모든 도메인이 주고받는 dataclass (SymbolMeta, MainRowData 등)
- shared/analysis/: 계산 유틸 (MA, ATR, 박스권 등) → scan/rs/chart 모두 사용
- shared/config/: 가중치/필터 프리셋 → recommendation/ui 등에서 공유

### 기준 4 — 실행 조립은 app/ 하나에

app/bootstrap/container.py 에서만 의존성 주입(객체 생성/연결)을 한다.
app/bootstrap/main_window.py 에서만 이벤트 흐름을 바인딩한다.
각 domain은 "어떻게 연결되는지" 를 몰라야 한다.

### 기준 5 — 시스템 경계는 platform/

외부 시스템(HTTP API, 외부 저장소)과 맞닿는 코드는 platform/ 에 격리한다.
- platform/api/: FastAPI 어댑터 (HTTP 요청/응답 직렬화)
- platform/persistence/: JSON snapshot 원자적 저장

### 기준 6 — legacy wrapper 유지

기존에 services/, logic/, storage/, ui/ 경로로 import 하던 코드가
깨지지 않도록 각 폴더에 "wrapper 파일" 을 두어 새 위치로 재위임한다.

```python
# storage/watchlist_store.py (wrapper 예시)
from domains.watchlist.infra.watchlist_store import *  # 새 위치로 위임
```

---

## 1) 전체 구조 개요

이 프로젝트는 아래 5개 축으로 구성된다.

- KIWOMWEB: React 기반 웹 UI. 사용자가 주로 보는 `/scan`, `/stocks/:code`, `/autotrade` 화면을 담당한다.
- app: 애플리케이션 조립(bootstrap)
- domains: 기능(도메인)별 실제 구현(application/domain/infra/ui)
- shared: 도메인 공통 모델/분석/설정
- platform: 시스템 경계(API, 영속화)

기본 원칙:

- 한 기능 = 한 진입점
- KIWOMWEB은 `platform/api/api_server.py`의 API와 `KIWOMWEB/dist` 정적 서빙을 통해 동작한다.
- main(app.py)은 실행 조립만 담당
- UI/Service/Domain/Storage/API 책임 분리
- 기존 import 경로는 wrapper 파일로 호환 유지

### 현재 웹 앱 데이터 흐름

```text
KIWOMWEB/src
  -> npm build
  -> KIWOMWEB/dist
  -> platform/api/api_server.py static files / SPA fallback
  -> platform/api/web_shell_service.py
  -> domains/* + cache/*.json + Kiwoom OpenAPI helper
```

운영 검증은 PyQt 탭이 아니라 웹 화면과 API 응답을 기준으로 한다.

---

## 2) 폴더별 역할

### 2.1 app/

- app.py
  - 역할: 실행 엔트리. Python 32-bit 환경 체크 후 Qt 앱 실행
  - 입력: OS/파이썬 실행 환경
  - 출력: PyQt 메인 루프 시작
- app/bootstrap/
  - 역할: 화면, 서비스, 인프라 객체를 조립하는 composition root

### 2.2 domains/

- domains/scan/
  - 역할: 종목 수집/분석/스캔/메인 시그널 생성
- domains/rs/
  - 역할: 상대강도(RS) 그룹 계산
- domains/chart/
  - 역할: 차트 payload 생성 + 렌더링 UI
- domains/recommendation/
  - 역할: 추천 점수 계산, 추천 리스트/스냅샷 조회
- domains/watchlist/
  - 역할: 관심종목 영속화
- domains/events/
  - 역할: 이벤트 분류/요약/캐시

### 2.3 shared/

- shared/models/
  - 역할: 전 도메인 공용 dataclass
- shared/analysis/
  - 역할: MA/기울기/ATR/박스권/보조 계산 유틸
- shared/config/
  - 역할: 필터/가중치 프리셋

### 2.4 platform/

- platform/api/
  - 역할: FastAPI 어댑터(외부 HTTP 경계)
- platform/persistence/
  - 역할: 스냅샷 JSON 저장/로드

### 2.5 legacy 호환 레이어

아래 폴더는 대부분 wrapper 역할이다.

- services/, logic/, data/, storage/, ui/

목적:

- 기존 import 경로를 깨지 않게 유지
- 새 코드 위치(domains/shared/platform)로 점진 이관

---

## 3) 데이터 모델(핵심 입출력 타입)

### 3.1 시장/수집 모델

- shared/models/market.py
  - SymbolMeta
    - 입력: code/name/market/industry/sub_industry/is_etf/group_key
    - 출력: 종목 메타 1건
  - CollectedSymbolData
    - 입력: SymbolMeta + daily_df + 수집 상태/에러
    - 출력: 수집 결과 1건(분석 입력)

### 3.2 스캔/시그널 모델

- shared/models/scan.py
  - AnalysisResult
    - 입력: CollectedSymbolData 분석 결과
    - 출력: ma_status/pattern/feature_dict/pattern_score/foreign metrics
  - ScanItemResult
    - 입력: AnalysisResult + 수집 원본
    - 출력: scan pass 여부 포함한 아이템 결과
  - MainRowData
    - 입력: ScanItemResult + RS 결과
    - 출력: UI 메인표/추천 계산용 정규 행
  - FilterCriteria, ComparisonRule
    - 입력: UI 필터 조건
    - 출력: apply_main_filter 평가 기준

### 3.3 RS/추천/차트 모델

- shared/models/rs.py
  - RSItem, RSGroupResult, RSComputedData
- shared/models/recommendation.py
  - RecommendationWeights, RecommendationRowData, RecommendationSnapshot
- shared/models/chart.py
  - ChartPayload

---

## 4) 파일별 기능 및 데이터 입출력

아래는 핵심 파일 중심 설명이다.

## 4.1 app/bootstrap

- app/bootstrap/container.py
  - 기능: AppContainer 생성(build_container)
  - 입력:
    - KiwoomClient
  - 출력:
    - collector/scan_service/stock_service/rs_service/chart_service/recommendation_service
    - main_page/rs_page/chart_page/recommend_page

- app/bootstrap/main_window.py
  - 기능: 탭 UI 조립 + 이벤트 바인딩 + 스캔/RS/차트/추천 오케스트레이션
  - 입력:
    - 사용자 버튼 이벤트(Connect/Scan/Stop/Analyze/RS/Watchlist)
    - ScanService 콜백(on_log/on_progress/on_item_done/on_finished)
  - 출력:
    - main_page/rs_page/chart_page/recommend_page 화면 데이터 갱신
    - 추천 스냅샷 저장 요청

- app/bootstrap/app.py
  - 기능: QApplication 생성, 스타일 적용, MainWindow 실행
  - 입력: sys.argv
  - 출력: app.exec_() 반환 코드

## 4.2 domains/scan

- domains/scan/infra/market_data_collector.py
  - 기능:
    - Kiwoom 일봉 raw 수집
    - 컬럼 정규화(date/open/high/low/close/volume)
    - 데이터 유효성 검증
  - 입력:
    - client.get_daily(code, end_yyyymmdd)
    - optional meta
  - 출력:
    - CollectedSymbolData
      - ok=True/False
      - error/warnings/debug_info
      - daily_df(DataFrame)

- domains/scan/domain/analysis_logic.py
  - 기능:
    - compute_feature_bundle 기반 패턴 분류/점수 계산
    - analyze_collected
  - 입력:
    - CollectedSymbolData
    - optional current_price
  - 출력:
    - AnalysisResult
      - ma_status
      - pattern_name/pattern_score
      - feature_dict

- domains/scan/domain/signal_logic.py
  - 기능:
    - bullish/bearish/breakdown 점수
    - signal state 결정
    - scan pass 판정
  - 입력:
    - feature_dict, ma_status, pattern_score, daily_df
  - 출력:
    - numeric score(float)
    - signal_state(str)
    - ScanDecision(ok/reason)

- domains/scan/domain/filter_logic.py
  - 기능: MainRowData 리스트에 고급 필터 적용
  - 입력:
    - rows: list[MainRowData]
    - criteria: FilterCriteria
  - 출력:
    - 조건 통과 rows

- domains/scan/application/stock_service.py
  - 기능:
    - 단건 종목 분석
    - 외인 평단(5/20/40) 계산/주입
  - 입력:
    - code 또는 CollectedSymbolData
    - client foreign API(optional)
  - 출력:
    - AnalysisResult(외인 metric 포함)

- domains/scan/application/scan_service.py
  - 기능:
    - 다종목 스캔 루프(QTimer 기반)
    - item 결과 축적/진행 콜백
    - MainRowData 생성(build_main_rows/build_all_main_rows)
  - 입력:
    - metas_or_codes
  - 출력:
    - on_item_done(ScanItemResult)
    - on_progress(idx,total,pass_count)
    - on_finished(msg)
    - 내부 캐시(daily_cache_all/pass, collected_cache_all/pass)

- domains/scan/ui/main_page.py
  - 기능:
    - 메인 필터 UI/결과 테이블/log/progress
    - 조건식(최대 6개) 포함 복합 필터 작성
  - 입력:
    - MainRowData 리스트
    - 사용자 필터 입력
  - 출력:
    - 필터 적용 결과 테이블
    - row_selected(code)

## 4.3 domains/rs

- domains/rs/domain/rs_logic.py
  - 기능:
    - 그룹 단위 리더/후발주 계산
    - 상관/추세/갭 기반 총점 산출
  - 입력:
    - price_map: dict[code, DataFrame]
    - meta_map: dict[code, SymbolMeta]
    - LaggardConfig
  - 출력:
    - list[RSGroupResult]

- domains/rs/application/rs_service.py
  - 기능:
    - collected_by_code를 RS 계산 입력으로 변환
    - 디버그 로그 출력
  - 입력:
    - dict[str, CollectedSymbolData]
  - 출력:
    - RSComputedData(groups, by_code)

- domains/rs/ui/rs_page.py
  - 기능: RS 결과를 트리(리더/하위)로 표시
  - 입력: RSComputedData
  - 출력: 화면 렌더 + row_selected(code)

## 4.4 domains/chart

- domains/chart/application/chart_service.py
  - 기능:
    - AnalysisResult -> ChartPayload 변환
    - 차트용 DF 유효성 보정
  - 입력: analysis result
  - 출력: ChartPayload(valid, row_count, last_date/close, feature_dict)

- domains/chart/infra/chart_renderer.py
  - 기능:
    - matplotlib 캔들/이평/거래량/외인평단/박스권 렌더
  - 입력:
    - Figure, df, title, feature
  - 출력:
    - Figure canvas 갱신

- domains/chart/ui/chart_page.py
  - 기능:
    - 차트 조회 UI + zoom/pan/reset
    - feature panel 표시
    - 상세 페이지에서 전달된 단건 분석 컨텍스트 표시
  - 입력: ChartPayload
  - 출력: 차트/요약 패널 갱신

## 4.5 domains/recommendation

- domains/recommendation/domain/scoring_logic.py
  - 기능:
    - quality_score 계산
    - total_score 계산
    - 이유 문자열 생성
  - 입력:
    - atr/gap/vol_ratio/similarity
    - weights
  - 출력:
    - quality_score(float)
    - total_score(float)
    - reason(str)

- domains/recommendation/application/recommendation_service.py
  - 기능:
    - MainRowData -> RecommendationRowData 목록 생성
    - signal_filter 적용
    - watchlist 연계
    - 서비스 대기/추격금지 상태(wait_state/wait_reason/reentry_hint) 표시 데이터 결합
    - snapshot 생성/저장
  - 입력:
    - all_rows
    - weights, signal_filter, watchlist_codes
  - 출력:
    - list[RecommendationRowData]
    - RecommendationSnapshot
    - save_snapshot_json 결과 Path

- domains/recommendation/application/query_service.py
  - 기능: snapshot 기반 API 조회 함수
  - 입력:
    - n, signal_filter, preset, keyword/group/pattern/min_total_score, code
  - 출력:
    - top/search/detail/meta 결과
    - 상세 페이지용 단건 모델(신호근거/리스크/대기상태/이벤트 요약)

- domains/recommendation/ui/recommend_page.py
  - 기능:
    - 추천표/가중치 프리셋/관심종목 다이얼로그
  - 입력:
    - recommendation rows
    - watchlist items
  - 출력:
    - row_selected(code), watchlist add/remove event

## 4.6 domains/watchlist

- domains/watchlist/infra/watchlist_store.py
  - 기능: user별 관심종목 JSON 저장/조회/삭제
  - 입력:
    - user_id, code, name
  - 출력:
    - list[WatchlistItem], add/remove bool
  - 저장 파일:
    - cache/watchlist.json

## 4.7 domains/events

- domains/events/domain/event_rules.py
  - 기능: 이벤트 분류 규칙/키워드/요약 템플릿
  - 입력: 텍스트
  - 출력: rule match 기준

- domains/events/domain/event_classifier.py
  - 기능:
    - 텍스트 정제
    - 이벤트 타입/심각도/범위 분류
    - 숫자 추출
  - 입력:
    - source text, code/name/group_key
  - 출력:
    - event dict(event_type, direction, severity, scope...)

- domains/events/domain/event_summary.py
  - 기능:
    - disclosure/news 목록 -> 이벤트 요약 payload
    - watchlist entry에 요약 필드 주입
  - 입력:
    - disclosure_items/news_items
  - 출력:
    - stock event payload

- domains/events/application/watchlist_event_service.py
  - 기능:
    - provider 인터페이스로 외부 뉴스/공시 수집
    - cache_store 연계
  - 입력:
    - StockEventRequest, provider
  - 출력:
    - payload 또는 watchlist enriched entries

- domains/events/infra/event_store.py
  - 기능: 이벤트 payload 캐시 저장/만료 조회
  - 입력: code, payload, max_age_minutes
  - 출력: cached payload or None
  - 저장 파일: cache/event_cache.json

## 4.8 platform

- platform/persistence/snapshot_store.py
  - 기능:
    - RecommendationSnapshot <-> JSON 직렬화
    - atomic save/load
  - 입력:
    - RecommendationSnapshot 또는 JSON dict
  - 출력:
    - cache/latest_scan.json
    - RecommendationSnapshot 객체

- platform/api/api_server.py
  - 기능: FastAPI 엔드포인트 제공
  - 주요 입력:
    - Query/path params/user body
  - 주요 출력:
    - JSON response(_ok/_err)
  - 대표 엔드포인트:
    - GET /api/signals/bullish
    - GET /api/signals/bearish
    - GET /api/signals/breakdown
    - GET /api/signals/search
    - GET /api/stocks/{code}
    - GET /api/stocks/{code}/chart
    - GET /api/stocks/{code}/events
    - GET/POST/DELETE /api/watchlist/{user_id}
    - GET /api/watchlist/{user_id}/signals
    - GET /api/meta/snapshot
    - GET /api/meta/filters

---

## 5) 전체 작동 플로우 (사용자 시나리오 기준)

---

### 플로우 A — 앱 시작

```
[app.py]
  ↓ Python 32-bit 환경 체크
  ↓ QApplication 생성
  ↓ build_container()
       ↓ KiwoomClient 생성
       ↓ MarketDataCollector(client) 생성
       ↓ ScanService / RSService / StockService / ChartService / RecommendationService 생성
       ↓ MainPage / RSPage / ChartPage / RecommendPage 위젯 생성
  ↓ MainWindow(container) 생성
       ↓ 탭에 각 Page 등록
       ↓ _bind_events() : 버튼 → 핸들러 콜백 연결
       ↓ _setup_watchlist_event_timer() : 5분마다 관심종목 이슈 자동 갱신
       ↓ _refresh_watchlist_with_events(startup) : 첫 화면 관심종목 표시
  ↓ MainWindow.show()
  ↓ app.exec_() 이벤트 루프 시작
```

핵심: 이 시점에서는 아무 데이터도 없음. 화면만 뜬다.

---

### 플로우 B — 로그인

```
사용자: Connect 버튼 클릭
  ↓ handle_connect()
  ↓ KiwoomClient.ensure_login()
       ↓ is_connected() 확인
       ↓ login() : CommConnect(block=True) → 키움 로그인 팝업
       ↓ 연결 상태 폴링(0.2초 간격)
  ↓ main_page.set_status("Connected")
```

---

### 플로우 C — 캐시 삭제 (선택)

```
사용자: 캐시 삭제 버튼 클릭
  ↓ handle_clear_cache()
  ↓ KiwoomClient.clear_daily_cache()
       ↓ cache/daily/*.pkl 전체 unlink
       ↓ 삭제 건수 반환
  ↓ main_page.append_log("캐시 삭제 완료: N개")
```

언제 쓰는가:
- 당일 장중 데이터를 강제로 다시 받고 싶을 때
- pkl 파일이 깨졌다고 의심될 때

---

### 플로우 D — 스캔 (핵심 플로우)

```
사용자: Start Scan 버튼 클릭
  ↓ handle_scan()
       ↓ _resolve_scan_metas()  : codes_edit에 입력된 코드 → SymbolMeta 목록
                                  (없으면 universe_kr_template 전체 약 250종목)
       ↓ 이전 결과 clear (scan_results, all_main_rows, rs_results 초기화)
  ↓ ScanService.start(metas)
       ↓ QTimer(200ms) 기반 루프 시작

  [종목 i 처리 - _step()]
    ↓ MarketDataCollector.collect_daily(code)
         ↓ KiwoomClient.get_daily(code, today)
              ↓ cache/daily/{code}.pkl 확인
                   오늘 생성? → pickle.load → 즉시 반환 (TR 생략)
                   만료/없음? → block_request(opt10081) → 새 pkl 저장
         ↓ _normalize_daily_df() : 컬럼명 정규화(date/open/high/low/close/volume)
         ↓ _validate_daily_df()  : 행수/컬럼/종가 유효성 체크
         → CollectedSymbolData(ok, daily_df, warnings)
    ↓ analyze_collected(collected)
         ↓ compute_feature_bundle(df)
              : MA5/20/60/120, 기울기, ATR, gap, pullback/rebound, 박스권, 거래량비율
              → feature_dict{}
         ↓ compute_ma_status(df)  → "BULLISH" / "MIXED" / "INSUFFICIENT"
         ↓ classify_pattern(...)  → "EARLY_TURN" / "TIGHT_BASE" / "BREAKOUT_READY" /
                                    "UP_CHANNEL" / "EXTENDED" / "WEAK_MIXED" / "NONE"
         ↓ score_pattern(...)     → pattern_score (0~100)
         → AnalysisResult
    ↓ decide_scan_pass(feature, ma_status, pattern_name)
         → ScanDecision(ok=True/False, reason)
    ↓ ScanItemResult 생성(ok, feature_dict, pattern_score, ma_status 등)
    ↓ on_item_done(item) → MainWindow._on_scan_item_done()
         : collected_by_code[code] = collected
         : scan_items_by_code[code] = item
    ↓ on_progress(idx, total, pass_count) → main_page.update_progress()
    ↓ 다음 종목으로 (i++, QTimer 재시작)

  [스캔 완료 - _finish()]
    ↓ on_finished(msg) → MainWindow._on_scan_finished()
         ↓ RSService.compute_from_collected(collected_by_code)
              ↓ _build_inputs()  : 유효 DataFrame만 price_map 구성
              ↓ compute_rs_groups(price_map, meta_map)
                   ↓ group_key 단위로 종목 묶기
                   ↓ _align_closes() : 공통 날짜 기준으로 DataFrame 병합
                   ↓ 그룹 내 리더 선정(max total_score)
                   ↓ 각 종목 = corr(리더와 상관도) + rs_ma(RS 이동평균) + rs_slope(추세) 기반 점수
                   → list[RSGroupResult]
              → RSComputedData(groups, by_code{code: RSItem})
         ↓ ScanService.build_all_main_rows(scan_items_by_code, rs_results)
              ↓ 각 ScanItemResult에 대해 _build_row() 호출
                   ↓ compute_bullish_score(feature, ma_status, pattern_score) → 0~100
                   ↓ compute_bearish_score(feature, ma_status)                → 0~100
                   ↓ compute_breakdown_score(feature, daily_df)               → 0~100
                   ↓ decide_signal_state(bull, bear, bd)
                        bull≥45 & bear<40 → BULLISH_CANDIDATE
                        bear≥40 & bull<45 → BEARISH_WATCH
                        bd≥35             → BREAKDOWN (우선)
                        → NEUTRAL
                   ↓ build_signal_reasons(...) → list[str]
                   ↓ _build_risk_reasons(...)  → list[str]
                   ↓ compute_box_levels(df)    → (upper, lower)
                   → MainRowData (모든 수치 포함)
              → list[MainRowData]
         ↓ main_page.set_all_rows(all_main_rows)
         ↓ rs_page.set_results(rs_results)
         ↓ _refresh_recommendations()
```

---

### 플로우 E — 추천 계산 (스캔 완료 직후 자동 실행 또는 새로고침 버튼)

```
_refresh_recommendations()
  ↓ all_main_rows가 없으면 clear_results() 반환
  ↓ recommend_page.get_weights()       → RecommendationWeights(rs, pattern, quality)
  ↓ recommend_page.get_signal_filter() → "all" / "bullish" / "bearish" / "breakdown"
  ↓ RecommendationService.build_recommendations(all_main_rows, weights, signal_filter)
       ↓ 각 MainRowData에 대해
            ↓ compute_quality_score(atr, gap20, gap60, vol_ratio, similarity) → 0~100
            ↓ compute_total_score(rs, pattern, quality, weights)              → 0~100
            ↓ build_reason(row)                                               → str
            → RecommendationRowData
       ↓ signal_filter 적용 후 total_score 내림차순 정렬
       ↓ rank 번호 부여 (1, 2, 3...)
       → list[RecommendationRowData]
  ↓ recommend_page.set_results(recs)
  ↓ _refresh_watchlist_with_events(source="recommendations")
  ↓ _save_snapshot(recs, weights)
       ↓ RecommendationService.build_snapshot(rows, weights)
            → RecommendationSnapshot(scanned_at, weights, items, schema_version=2)
       ↓ save_snapshot_json(snapshot, "cache/latest_scan.json")
            : JSON 직렬화 → tempfile → os.replace (원자적 저장)
```

---

### 플로우 F — 차트 조회

```
사용자: 종목 더블클릭 또는 Show Chart 버튼
  ↓ handle_analyze(code)
       ↓ collected_by_code에 이미 있는가?
            있음: StockService.analyze_cached(collected)  (TR 없음, 빠름)
            없음: StockService.analyze_code(code)          (TR 재요청)
                   ↓ collector.collect_daily(code)
                   ↓ analyze_collected(collected)
       ↓ _attach_foreign_metrics()  : 외인 평단 5/20/40일 계산
       → AnalysisResult
  ↓ ChartService.from_analysis(result)
       ↓ _to_chart_df(df)  : date/open/high/low/close 컬럼 정규화
       → ChartPayload(code, name, daily_df, feature_dict, valid, last_date, last_close)
  ↓ ChartPage.set_payload(payload)
       ↓ ChartRenderer.render(fig, df, title, feature)
            : 캔들+이평(5/20/60/120)+거래량+외인평단+박스권 그리기
  ↓ tabs.setCurrentWidget(chart_page)
```

---

### 플로우 G — 관심종목 이슈 갱신 (5분 타이머 또는 이벤트 기반)

```
[QTimer 5분 마다]
  ↓ _on_watchlist_event_timer()
  ↓ _refresh_watchlist_with_events(source="timer", max_age_minutes=5)
       ↓ RecommendationService.list_watchlist_items()
            ↓ WatchlistStore._load()  : cache/watchlist.json 읽기
            → list[WatchlistItem]
       ↓ _build_watchlist_items_for_events()  : code/name/group_key 정리
       ↓ build_watchlist_signal_entries_with_events(
              event_items, provider=GoogleNewsRssProvider, cache_store=EventStore)
            ↓ 각 종목에 대해
                 ↓ EventStore.get(code, max_age_minutes)  : 캐시 확인
                      캐시 유효 → 기존 payload 반환 (외부 API 스킵)
                      캐시 만료/없음 → GoogleNewsRssProvider.search_news(queries)
                           : Google News RSS 요청 (urllib)
                           → list[dict{title, description, published_at}]
                 ↓ build_stock_event_payload(disclosure_items, news_items)
                      ↓ classify_raw_item(text)  : 이벤트 규칙 매칭
                           → event_type / direction / severity / scope / tag
                      ↓ 심각도 내림차순 정렬 / 직접 이슈 우선
                      → payload{direct_events, sector_events, risk_tags, catalyst_tags}
                 ↓ EventStore.set(code, payload)  : cache/event_cache.json 저장
                 ↓ attach_event_summary_to_watchlist_entry() : direction/severity/summary 주입
       → list[enriched_entry]
  ↓ recommend_page.set_watchlist_items(enriched)
```

---

### 플로우 H — FastAPI 외부 조회 (별도 서버 모드)

```
[uvicorn api_server:app 실행]
  ↓ GET /api/signals/bullish?n=50
  ↓ platform/api/api_server.py 엔드포인트
  ↓ query_service.get_top_recommendations(n=50, signal_filter="bullish")
       ↓ load_snapshot_json("cache/latest_scan.json")
            : dict_to_snapshot() → RecommendationSnapshot
       ↓ signal_filter 적용 + total_score 정렬
       → list[RecommendationRowData][:50]
  ↓ JSON 직렬화 응답
```

---

## 6) 주요 데이터 흐름 요약 (End-to-End)

### 6.1 스캔 -> RS -> 추천 -> 스냅샷

1. MainWindow.handle_scan
2. ScanService.start(metas)
3. collector.collect_daily -> CollectedSymbolData
4. analyze_collected -> AnalysisResult
5. decide_scan_pass -> ScanItemResult
6. scan finished 후 RSService.compute_from_collected
7. ScanService.build_main_rows/build_all_main_rows -> MainRowData
8. RecommendationService.build_recommendations -> RecommendationRowData[]
9. RecommendationService.build_snapshot + save_snapshot_json
10. 결과 파일: cache/latest_scan.json

입출력 핵심:

- 입력: 종목코드 목록, 키움 일봉/외인 데이터
- 중간: DataFrame -> feature_dict -> score/state
- 출력: 추천 목록 + 스냅샷 JSON

### 6.2 추천/검색 API

1. platform/api/api_server.py endpoint 진입
2. domains/recommendation/application/query_service 함수 호출
3. storage.snapshot_store(load_snapshot_json wrapper) 통해 snapshot 로드
4. 필터링/정렬 후 JSON 직렬화 응답

입력/출력 예:

- 입력: n=50, signal_filter=bullish
- 출력: RecommendationRowData 기반 dict 배열

### 6.3 차트 화면

1. MainWindow.handle_analyze(code)
2. StockService.analyze_code 또는 analyze_cached
3. ChartService.from_analysis -> ChartPayload
4. ChartPage.set_payload -> ChartRenderer.render

입출력 핵심:

- 입력: code 또는 collected cache
- 출력: 캔들/이평/거래량/박스권 시각화

---

## 7) legacy wrapper 파일 설명

역할: 기존 경로를 유지하면서 새 구현으로 위임.

대표 wrapper:

- services/models.py -> shared.models
- services/screener_service.py -> domains.* services + query/presets
- logic/core_logic.py -> shared.analysis + domains.scan/recommendation/rs logic
- data/collector.py -> domains.scan.infra.market_data_collector
- storage/snapshot_store.py -> platform/persistence/snapshot_store.py 동적 로딩
- storage/watchlist_store.py -> domains.watchlist.infra.watchlist_store
- storage/event_store.py -> domains.events.infra.event_store
- ui/main_window.py -> app/bootstrap/main_window.py 동적 로딩
- api_server.py -> platform/api/api_server.py 동적 로딩

주의:

- platform 이름은 파이썬 표준 라이브러리와 충돌 가능성이 있어 wrapper에서 동적 로딩으로 우회함.

---

## 8) 캐시/파일 I/O 스키마

- cache/latest_scan.json
  - schema_version
  - scanned_at
  - weights(rs/pattern/quality)
  - items[]
    - code/name/group/pattern/pattern_score/rs_score/quality_score/total_score/signal_state
    - bullish_score/bearish_score/breakdown_score
    - similarity/gap20/gap60/atr/pullback20/rebound20/vol_ratio
    - reason

- cache/watchlist.json
  - schema_version
  - users
    - user_id -> [{code,name,added_at}, ...]

- cache/event_cache.json
  - items
    - CODE -> {cached_at, payload}

- cache/daily/{code}.pkl
  - DataFrame(raw 또는 정규화 가능 구조)
  - TTL: 당일(KST) 생성된 파일만 유효. 날짜 변경 시 자동 삭제 후 키움 TR 재요청
  - 수동 삭제: MainPage "캐시 삭제" 버튼 → KiwoomClient.clear_daily_cache()

---

## 9) 검증 방법

### 8.1 실행 검증

- 명령: python app.py
- 기대:
  - MainWindow 실행
  - Connect/Scan/RS/Chart/추천 탭 동작

### 8.2 API 검증

- 명령: uvicorn api_server:app --host 0.0.0.0 --port 8000 --reload
- 점검:
  - /docs 응답
  - /api/meta/snapshot
  - /api/signals/bullish

### 8.3 데이터 검증

- 스캔 완료 후 cache/latest_scan.json 생성/갱신 확인
- watchlist 추가/삭제 후 cache/watchlist.json 반영 확인

---

## 10) 남은 리스크 및 권장 후속

- platform 패키지명 충돌 리스크
  - 현재 wrapper 동적 로딩으로 해결했지만 장기적으로 platform -> adapters 또는 infra_platform 같은 이름 변경 권장
- app.py 파일명과 app/ 폴더 공존
  - import 맥락 혼동 가능. 장기적으로 실행 엔트리 이름 분리 권장
- events API는 placeholder 성격 일부 존재
  - 외부 뉴스/공시 provider 연결 및 품질 검증 필요
- 런타임 통합 테스트 자동화 부재
  - smoke/e2e 시나리오 자동화 권장
