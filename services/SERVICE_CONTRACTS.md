# SERVICE_CONTRACTS

## 목적
이 문서는 Kiwoom Screener 프로젝트의 서비스 계약을 정의한다.
각 레이어 간 경계를 명확히 하고, 여러 AI 에이전트가 동시에 작업해도 입출력 형식과 책임이 깨지지 않도록 하는 것이 목적이다.

이 문서는 다음 문서와 함께 본다.
- `Z_PROJECT_ARCHITECTURE.md`
- `services/models.py`

---

## 공통 규칙

### 1. 호출 방향
허용되는 호출 방향은 아래와 같다.

- `ui/*` → `services/*`
- `services/*` → `data/collector.py`
- `services/rs_service.py` → `logic/rs_laggard.py`
- `ui/pages/chart_page.py` → `services/chart_service.py` → `renderers/chart_renderer.py`

허용되지 않는 호출:
- `ui/*` → `data/collector.py` 직접 호출 금지
- `ui/*` → `logic/rs_laggard.py` 직접 호출 금지
- `renderers/*` → `services/*` 호출 금지
- `logic/*` → `ui/*` 또는 `kiwoom_client.py` 의존 금지

### 2. 반환 형식
- 서비스는 가능한 한 `services/models.py`의 dataclass 또는 고정 dict 구조를 반환한다.
- tuple 반환은 금지한다.
- 서비스마다 반환 형식이 바뀌면 `SERVICE_CONTRACTS.md`와 `services/models.py`를 같이 수정한다.

### 3. 예외 처리
- 환경 문제는 `RuntimeError` 또는 명확한 예외로 올린다.
- 개별 종목 데이터 문제는 결과 객체의 `error` 필드에 기록하고, 전체 스캔은 계속 진행할 수 있다.
- 예외를 무조건 삼키지 않는다.
- 디버그 로그는 `cache/debug/*.jsonl`에 남긴다.

### 4. 데이터 규칙
- 원천 키움 DataFrame은 `collector`가 정규화한다.
- 서비스는 가능한 한 정규화된 컬럼만 가정한다.
- 표준 가격 컬럼:
  - `date`
  - `open`
  - `high`
  - `low`
  - `close`
  - `volume`

### 5. 시간/정렬 규칙
- `date`는 오름차순 정렬을 기본으로 한다.
- 최신 데이터는 마지막 row에 위치해야 한다.
- 서비스와 logic은 역정렬 원본을 가정하지 않는다.

---

## 공통 모델 계약

실제 정의는 `services/models.py`가 기준이며, 아래는 필수 필드 계약이다.

### SymbolMeta
- `code: str`
- `name: str`
- `market: str | None`
- `industry: str | None`
- `sub_industry: str | None`
- `is_etf: bool`
- `group_key: str | None`

### CollectedSymbolData
- `code: str`
- `name: str`
- `meta: SymbolMeta`
- `daily_df: pandas.DataFrame`
- `ok: bool`
- `error: str | None`
- `warnings: list[str]`
- `debug_info: dict`

### AnalysisResult
- `code: str`
- `name: str`
- `meta: SymbolMeta`
- `daily_df: pandas.DataFrame`
- `ok: bool`
- `ma_status: str`               — "BULLISH" | "MIXED" | "INSUFFICIENT" | "ERROR"
- `is_bullish_alignment: bool`
- `pattern_name: str`             — "EARLY_TURN" | "TIGHT_BASE" | "UP_CHANNEL" | "BREAKOUT_READY" | "EXTENDED" | "WEAK_MIXED" | "NONE"
- `feature_dict: dict`
- `pattern_score: float`
- `current_price: int | None`
- `error: str | None`
- `warnings: list[str]`
- `foreign_avg_5/20/40: float | None`
- `foreign_gap_5/20/40: float | None`

### ScanDecision
- `ok: bool`
- `reason: str | None`

### ScanItemResult
- `code: str`
- `name: str`
- `meta: SymbolMeta`
- `collected: CollectedSymbolData`
- `ok: bool`
- `ma_status: str`
- `pattern_name: str`
- `display_group: str`
- `warnings_text: str`
- `error: str | None`
- `warnings: list[str]`
- `feature_dict: dict`
- `pattern_score: float`

### MainRowData
- `code: str`
- `name: str`
- `group_key: str`
- `grade: str`                    — "1등급" | "2등급"
- `ma_status: str`
- `pattern_name: str`
- `pattern_score: float`
- `warnings: str`
- `rs_score: float | None`
- `similarity: float | None`
- `rs_gap: float | None`
- `is_laggard_candidate: bool`

### RSItem
- `code: str`
- `name: str`
- `group_key: str`
- `leader_code: str | None`
- `leader_name: str | None`
- `rs_value: float | None`        — 최근 N일 수익률
- `rs_gap: float | None`          — leader_rs - rs_value (양수 = 뒤처짐)
- `similarity: float | None`      — 리더와의 일간 수익률 Pearson ρ
- `trend_score: float | None`     — MA 위치 + 기울기 0..1
- `total_score: float | None`     — 가중 합산 점수 0..100
- `is_leader: bool`
- `is_laggard_candidate: bool`
- `notes: list[str]`

### RSGroupResult
- `group_key: str`
- `leader_code: str | None`
- `leader_name: str | None`
- `items: list[RSItem]`
- `notes: list[str]`

### RSComputedData
- `groups: list[RSGroupResult]`
- `by_code: dict[str, RSItem]`    — 코드별 빠른 조회용 인덱스

### ChartPayload
- `code: str`
- `name: str`
- `title: str`
- `meta: SymbolMeta`
- `daily_df: pandas.DataFrame | None`
- `feature_dict: dict`
- `warnings: list[str]`
- `message: str`
- `valid: bool`
- `row_count: int`
- `last_date: str | None`
- `last_close: float | None`

---

## Infrastructure Contract

## `kiwoom_client.py`

### 역할
- 키움 OpenAPI와 직접 통신한다.
- 로그인, 연결 상태 확인, 종목명 조회, 일봉 원본 조회, 캐시 저장/조회, 환경 진단을 담당한다.

### 제공 함수
- `login() -> None`
- `ensure_login() -> None`
- `is_connected() -> bool`
- `get_daily(code: str, end_yyyymmdd: str) -> pandas.DataFrame`
- `get_name(code: str) -> str`
- `get_codes_kospi_kosdaq() -> list[str]`

### 입력 계약
- `code`는 6자리 문자열 기준
- `end_yyyymmdd`는 `YYYYMMDD` 문자열 기준

### 출력 계약
- `get_daily()`는 키움 원본 DataFrame을 반환할 수 있다.
- 컬럼명은 원본 그대로일 수 있으므로, UI와 서비스는 직접 신뢰하지 않는다.
- 반드시 `collector`를 거쳐야 한다.

### 실패 계약
- OpenAPI 환경 문제, 로그인 실패, OCX 문제는 `RuntimeError`로 올린다.
- 캐시 손상은 캐시 삭제 후 재시도 가능하다.
- 디버깅 로그는 `cache/debug/kiwoom_client.jsonl`에 남긴다.

### UI 사용 규칙
- UI는 `KiwoomClient`를 직접 호출하지 않는다.
- `MainWindow` 또는 서비스 조립부가 소유한다.

---

## Data Contract

## `data/collector.py` (`MarketDataCollector`)

### 역할
- 키움 원천 데이터를 수집하고 정규화한다.
- 서비스가 신뢰할 수 있는 표준 형식 DataFrame을 만든다.

### 대표 함수
- `collect_daily(code: str, end_yyyymmdd: str | None = None, *, meta: SymbolMeta | None = None) -> CollectedSymbolData`
- `collect_many(metas: list[SymbolMeta], end_yyyymmdd: str | None = None) -> dict[str, CollectedSymbolData]`
- `build_default_universe() -> list[SymbolMeta]` — `universe_kr_template`에 위임

### 입력 계약
- `KiwoomClient` 인스턴스를 생성자로 받는다.
- `code`는 6자리 문자열, `end_yyyymmdd`는 `YYYYMMDD` (생략 시 오늘).
- `meta`를 전달하면 이름/그룹 정보를 재조회하지 않는다.

### 출력 계약
- 반환 타입: `CollectedSymbolData` dataclass
  - `ok=True`이면 `daily_df`가 정규화된 DataFrame
  - `ok=False`이면 `error` 필드에 원인, `daily_df`는 빈 DataFrame
- `daily_df` 조건:
  - 필수 컬럼 존재: `date/open/high/low/close/volume`
  - `date` 오름차순 정렬
  - 숫자 컬럼은 numeric 변환 완료
  - 빈 DataFrame이더라도 컬럼 구조는 가능한 한 유지

### 검증/정규화 규칙
- 컬럼명 매핑: `일자`, `날짜`, `현재가`, `시가`, `고가`, `저가`, `거래량` 등을 표준 컬럼으로 변환
- 문자열 숫자에서 `,`, `+`, 공백 제거
- 음수 가격은 절댓값 또는 정책에 따라 보정
- 마지막 종가가 0 또는 NaN이면 이상 데이터로 판단

### 실패 계약
- 심각한 환경 문제는 예외 발생
- 개별 종목 이상 데이터는 빈 표준 DataFrame 또는 `error` 메타와 함께 반환 가능
- 디버그 로그는 `cache/debug/collector.jsonl`에 남긴다.

### 서비스 사용 규칙
- `services/scan_service.py`, `services/stock_service.py` (StockService)가 collector를 호출한다.
- `services/rs_service.py`는 collector를 직접 호출하지 않는다 (이미 수집된 데이터를 받는다).
- UI는 collector를 직접 호출하지 않는다.

---

## Service Contract

## `services/stock_service.py`

### 역할
- 단건 종목 분석을 수행한다.
- 정배열 판정, 패턴 분류/점수, feature 생성, 외국인 평단 계산을 담당한다.
- 스캔 통과 정책(`evaluate_scan_pass`)을 패턴 분석과 분리하여 제공한다.

### 모듈 수준 함수
- `analyze_collected(collected: CollectedSymbolData) -> AnalysisResult` — 주 분석 진입점
- `evaluate_scan_pass(analysis: AnalysisResult) -> ScanDecision` — 통과 여부만 판정
- `get_ma_status(df: pd.DataFrame) -> str` — "BULLISH"/"MIXED"/"INSUFFICIENT"/"ERROR"
- `is_bullish_alignment(df: pd.DataFrame) -> bool`
- `compute_foreign_avg_prices(foreign_df, daily_df, windows) -> tuple`

### `StockService` 클래스 메서드
- `analyze_cached(collected: CollectedSymbolData) -> AnalysisResult` — 캐싱된 데이터 기반
- `analyze_code(code: str) -> AnalysisResult` — 개별 종목 수집+분석

### 입력 계약
- `analyze_collected()`는 `CollectedSymbolData`를 받는다.
- 내부적으로 `daily_df`의 `date/close` 최소 요구.

### 출력 계약
- `analyze_collected()` → `AnalysisResult` (dataclass)
  - `ok`, `ma_status`, `is_bullish_alignment`, `pattern_name`, `pattern_score`, `feature_dict`
- `evaluate_scan_pass()` → `ScanDecision` (dataclass)
  - `ok`, `reason`
- `feature_dict`에 포함되는 항목:
  - MA: `ma5`, `ma20`, `ma60`, `ma120`, `ma_status`
  - Slope: `slope_ma20_pct`, `slope_ma60_pct`
  - Gap: `gap_ma20_pct`, `gap_ma60_pct`
  - Volatility: `atr_pct`
  - Pullback/Rebound: `pullback_from_20d_high_pct`, `rebound_from_20d_low_pct`
  - Volume: `vol_ratio_5_20`
  - Pattern: `pattern_name`, `pattern_score`
  - Foreign: `foreign_avg`, `foreign_gap_pct` (dict with 5/20/40 keys)

### 실패 계약
- DF 자체가 비정상이면 `error` 필드에 기록
- 계산 불가 종목은 전체 스캔을 중단하지 않는다.
- 상세 오류는 `scan_service` 또는 debug log에서 추적 가능해야 한다.

### UI 사용 규칙
- UI는 `analyze_df()` 내부 세부 공식을 알 필요가 없다.
- UI는 결과 모델만 사용한다.

---

## `services/scan_service.py`

### 역할
- 여러 종목을 순회하면서 collector와 stock_service를 조합해 스캔을 수행한다.
- 스캔 결과에 RS 점수를 합산하여 등급을 부여한다 (`build_main_rows`).

### 대표 함수/메서드
- `start(metas_or_codes: list[SymbolMeta | str]) -> None` — QTimer 기반 비동기 스캔 시작
- `stop() -> None`
- `build_main_rows(scan_items_by_code, rs_data) -> (dict, list[MainRowData], list[MainRowData])` — 등급 판정 + 정렬

### 입력 계약
- `metas_or_codes` — `SymbolMeta` 또는 문자열 코드 리스트
- `build_main_rows()` — `Dict[str, ScanItemResult]` + `RSComputedData | None`

### callback 계약
#### `on_progress`
시그니처: `on_progress(done: int, total: int, pass_count: int) -> None`

#### `on_item_done`
시그니처: `on_item_done(result: ScanItemResult) -> None`

#### `on_log`
시그니처: `on_log(message: str) -> None`

#### `on_finished`
시그니처: `on_finished(message: str) -> None`

### 출력 계약
- `start()`는 반환값 없음. 결과는 callback과 캐시를 통해 전달된다.
- `build_main_rows()` → `(scan_results: Dict[str, MainRowData], grade1: list[MainRowData], grade2: list[MainRowData])`
- 내부 캐시:
  - `daily_cache_all`, `daily_cache_pass` — DataFrame
  - `collected_cache_all`, `collected_cache_pass` — CollectedSymbolData

### 동작 계약
- 종목별로 `collector.collect_daily()` 호출
- 이어서 `stock_service.analyze_collected()` 호출
- `evaluate_scan_pass()`로 통과 여부 판정
- 개별 종목 오류가 발생해도 전체 스캔은 계속 진행 가능해야 한다.

### 등급 판정 (`_grade_scan_item`)
- 1등급: MIXED + EARLY_TURN/TIGHT_BASE/BREAKOUT_READY + pattern_score≥55 + RS≥40 + similarity≥0.5 + 각종 feature 범위 충족
- 2등급: MIXED + 주요 패턴 + RS≥30 + similarity≥0.3 + 완화된 feature 범위
- 그 외: None (표시하지 않음)

### 실패 계약
- 로그인 불가, 환경 문제 등 시스템 수준 오류는 전체 중단 가능
- 개별 종목 이상 데이터는 결과 `error`에 기록 후 continue
- 디버그 로그는 `cache/debug/scan_service.jsonl`에 남긴다.

### UI 사용 규칙
- `MainWindow`가 `ScanService`를 소유하고, 결과를 `MainPage`에 주입한다.
- 테이블 렌더링은 UI가 담당하고, 서비스는 Qt 위젯을 직접 만지지 않는다.

---

## `services/rs_service.py`

### 역할
- RS 계산을 위한 서비스 인터페이스를 제공한다.
- `CollectedSymbolData`에서 price_map/meta_map을 조립하여 `logic/rs_laggard.py`로 위임한다.
- 결과를 `RSComputedData` dataclass로 인덱싱하여 반환한다.
- 알고리즘 로직을 직접 포함하지 않는다.

### 대표 함수

```python
class RSService:
    def __init__(self, cfg: LaggardConfig | None = None) -> None: ...

    def compute_from_collected(
        self,
        collected_by_code: Dict[str, CollectedSymbolData],
    ) -> RSComputedData: ...
```

### 입력 계약
- `collected_by_code` — 코드→`CollectedSymbolData` dict.
- 내부 `_build_inputs()`가 `ok=True`이고 `daily_df`에 `date`/`close` 컬럼이 있으며 최소 행 수를 만족하는 항목만 선별한다.
- 사용 가능 데이터가 없으면 `RuntimeError`를 발생시킨다.

### 출력 계약
- 반환 타입: `RSComputedData`
  - `groups: list[RSGroupResult]` — 그룹별 결과
  - `by_code: dict[str, RSItem]` — 코드별 빠른 조회용 인덱스

### 내부 의존 계약
- 실제 leader-laggard 계산은 반드시 `logic/rs_laggard.py`의 `compute_rs()`가 담당한다.
- `rs_service.py`는 입력 조립(price_map/meta_map)과 결과 인덱싱만 담당한다.

### 실패 계약
- 사용 가능 데이터가 전혀 없으면 `RuntimeError` 발생.
- 개별 종목 데이터 부족/이상은 `RSItem.notes`에 기록되고, 전체 계산은 계속 진행된다.
- 그룹 단위 예외는 `RSGroupResult.notes`에 기록되고 다음 그룹으로 넘어간다.
- 디버그 로그는 `cache/debug/rs_service.jsonl`에 남긴다.

### UI 사용 규칙
- `MainWindow`가 `RSService`를 소유한다.
- `RSPage`는 `RSComputedData`를 직접 받아 렌더링한다.
- `RSPage`는 `logic/rs_laggard.py`를 직접 import하지 않는다.

---

## `services/chart_service.py`

### 역할
- 차트 페이지가 사용할 `ChartPayload`를 생성한다.
- collector가 정규화한 DataFrame을 최소 검증만 수행하고 payload로 변환한다.

### 대표 함수
- `from_collected(collected: CollectedSymbolData) -> ChartPayload` — 수집 데이터 기반
- `from_analysis(result: AnalysisResult) -> ChartPayload` — 분석 결과 기반 (feature_dict 포함)

### 내부 함수
- `_to_chart_df(df) -> pd.DataFrame | None` — 필수 컬럼 확인, datetime 변환, NaN 제거

### 입력 계약
- `CollectedSymbolData` 또는 `AnalysisResult`를 통째로 받는다.
- DataFrame은 collector가 이미 정규화한 상태를 가정한다 (중복 정규화 없음).
- 필수 컬럼: `date/open/high/low/close`

### 출력 계약
- `ChartPayload` dataclass 반환
- 데이터 부족 시 `valid=False`, `message`에 안내 텍스트가 포함된 payload 반환
- renderer가 죽지 않도록 빈 DataFrame/기본 텍스트를 제공하는 방향을 우선한다.

### 실패 계약
- 예외를 발생시키지 않고, `valid=False` payload를 반환한다.

### UI 사용 규칙
- `MainWindow`가 `ChartService`를 소유하고, payload를 `ChartPage`에 주입한다.
- `ChartPage`는 차트 계산식을 직접 구현하지 않는다.

---

## Logic Contract

## `logic/rs_laggard.py`

### 역할
- 순수 RS leader-laggard 알고리즘 전담. UI·Kiwoom·파일 I/O 없음.

### 공개 함수

```python
@dataclass
class LaggardConfig:
    corr_lookback: int = 60        # 수익률 상관 계산에 사용할 봉 수
    rs_window: int = 20            # RS 값(N일 수익률) 계산 봉 수
    ma_window: int = 20            # 가격 > MA 확인용 봉 수
    slope_window: int = 10         # 선형 기울기 부호 확인용 봉 수
    min_corr: float = 0.30         # 이 미만이면 similarity → 0
    min_group_size: int = 2        # 그룹 최소 종목 수
    laggard_min_score: float = 30.0
    w_gap: float = 0.55
    w_sim: float = 0.25
    w_trend: float = 0.20
    score_max: float = 100.0

def compute_rs(
    price_map: dict[str, pd.DataFrame],  # 'date'(asc) + 'close' 필수
    meta_map:  dict[str, SymbolMeta],    # group_key 기반 그룹핑
    config:    LaggardConfig | None = None,
) -> list[RSGroupResult]: ...
```

### 입력 계약
- `price_map` DataFrame은 collector가 정규화한 형식이어야 한다. 필수 컬럼: `date`(asc), `close`.
- `meta_map` 값은 `SymbolMeta` 인스턴스여야 한다.
- Qt 객체, KiwoomClient, collector를 인자로 받지 않는다.

### 출력 계약
- 반환 타입: `list[RSGroupResult]`
- 각 `RSGroupResult`에는 그룹 내 모든 종목의 `RSItem`이 포함된다.
- `RSItem`은 `rs_value`, `rs_gap`, `similarity`, `trend_score`, `total_score`, `is_leader`, `is_laggard_candidate`, `notes`를 포함한다.

### 점수 산식
```
rs_value    = close[-1] / close[-(rs_window+1)] - 1
rs_gap      = leader_rs_value - rs_value          (양수 = 뒤처짐)
similarity  = Pearson ρ(일간수익률, 리더의 일간수익률)  — corr_lookback 봉
trend_score = 0.5·(close[-1] > MA(ma_window)) + 0.5·(slope(slope_window) > 0)
gap_norm    = clamp(max(rs_gap, 0) / rs_span, 0, 1)
sim_norm    = 0                                    if ρ < min_corr or NaN
            = clamp((ρ-min_corr)/(1-min_corr), 0, 1)
total_score = (w_gap·gap_norm + w_sim·sim_norm + w_trend·trend_score) × score_max
```

### 그룹 키 fallback 정책
1. `meta.group_key` (최우선)
2. `meta.industry` (fallback)
3. `"UNGROUPED"` (최종 fallback)

### 실패/예외 처리 정책
| 상황 | 처리 |
|------|------|
| 그룹 크기 < min_group_size | notes = ["group_too_small(N)"], total_score = None |
| 정렬 후 봉 수 < rs_window+2 | notes = ["insufficient_rows"], total_score = None |
| 종목이 aligned DF에 없음 | notes = ["no_close_data"] |
| rs_value 계산 불가 | notes = ["rs_nan"] |
| similarity NaN | sim_norm = 0, notes += ["sim_nan"] |
| similarity < min_corr | sim_norm = 0, notes += ["sim_low"] |
| rs_gap ≤ 0 | notes += ["not_laggard"] |
| 종목 단위 예외 | notes = ["score_error:<msg>"] |
| 그룹 단위 예외 | 전체 코드에 notes = ["group_error:<msg>"] |

### 금지 사항
- Qt import 금지
- KiwoomClient import 금지
- collector 호출 금지
- 파일 저장 / 로그인 / 화면 처리 금지

---

## Renderer Contract

## `renderers/chart_renderer.py`

### 역할
- ChartPayload를 받아 실제 차트를 렌더링한다.

### 대표 함수
- `render(payload: ChartPayload) -> None`
- `set_view(offset: int = 0, lookback: int | None = None) -> None`

### 입력 계약
- 입력은 chart_service가 만든 payload를 사용한다.
- renderer는 원천 데이터 정규화 책임이 없다.

### 출력 계약
- 화면 렌더링 또는 figure 갱신
- 데이터 분석 결과를 재계산하지 않는다.

### 금지 사항
- collector 호출 금지
- stock_service/rs_service 호출 금지
- 원천 키움 데이터 직접 처리 금지

---

## UI Contract

## `ui/main_window.py`

### 역할
- 서비스와 페이지를 조립하는 thin orchestrator.

### 계약
- 공용 서비스 인스턴스를 보유한다: `client`, `collector`, `stock_service`, `scan_service`, `rs_service`, `chart_service`
- 상태 캐시: `scan_results`, `scan_items_by_code`, `rs_results(RSComputedData)`, `collected_by_code`
- 페이지 간 이벤트를 연결한다.
- 직접 알고리즘 계산을 하지 않는다 (등급 판정, RS 입력 조립, 표시 그룹 계산 등은 서비스에 위임).
- 스캔 완료 시 자동으로 RS 계산 → 등급 정렬 → 페이지 주입을 수행한다.

## `ui/pages/main_page.py`

### 역할
- 로그인/스캔/단건 분석/로그/등급별 통과 종목 표시

### 계약
- `MainWindow`에서 `MainRowData` 리스트를 받아 테이블을 렌더링한다.
- `set_grade_results(grade1_rows: list[MainRowData], grade2_rows: list[MainRowData])`로 결과 주입.
- 더블클릭 시 `row_selected` callback으로 코드 전달.
- collector나 logic을 직접 호출하지 않는다.

## `ui/pages/rs_page.py`

### 역할
- RS 결과를 트리 위젯으로 표시

### 계약
- `set_results(rs_data: RSComputedData | None)`로 `RSComputedData` 전체를 주입받는다.
- `RSGroupResult`/`RSItem` dataclass 필드를 직접 읽는다 (dict 해석 없음).
- `logic/rs_laggard.py`를 직접 import하지 않는다.

## `ui/pages/chart_page.py`

### 역할
- 차트 로딩 및 분석 화면

### 계약
- `MainWindow`에서 `ChartPayload`를 주입받고, `ChartRenderer`에 전달한다.
- 원천 데이터 정제 로직을 직접 구현하지 않는다.

---

## 상태/호환 규칙

### 루트 wrapper 파일
루트에는 서비스 전달용 wrapper가 없다.
삭제된 루트 파일:
- `rs_laggard.py` — 삭제됨 (`logic/rs_laggard.py`가 유일 구현)

루트에 존재하는 파일:
- `kiwoom_client.py` — 원본 구현
- `app.py` — 진입점
- `style.py` — Qt 스타일
- `universe_kr_template.py` — 스캔 종목 템플릿 (그룹별 종목 정의, 중복 제거)

계약:
- 실제 구현은 `services/*`, `data/*`, `logic/*`, `renderers/*`, `ui/*`에 있어야 한다.
- 새 코드에서는 서비스 경로 import를 사용한다.

---

## 디버그 로그 계약

### `cache/debug/kiwoom_client.jsonl`
기록 대상: OpenAPI 환경 문제, 로그인 실패, 캐시 손상, TR 호출 실패

### `cache/debug/collector.jsonl`
기록 대상: 원천 DF 빈 값, 컬럼 누락, 숫자 변환 실패, 날짜 정렬 실패

### `cache/debug/scan_service.jsonl`
기록 대상: 종목별 분석 실패, callback 예외, 스캔 중단 원인

### `cache/debug/rs_service.jsonl`
기록 대상: 입력 요약, skipped 종목, compute 파라미터

### `cache/debug/rs_laggard.jsonl`
기록 대상: 그룹 분류 이슈, insufficient rows, similarity/trend 계산 이슈

---

## AI 협업 규칙

### 수정 범위
- collector 담당 AI는 데이터 품질 방어와 정규화만 수정한다.
- RS 담당 AI는 `logic/rs_laggard.py`와 `services/rs_service.py`만 주로 수정한다.
- UI 담당 AI는 `ui/*`만 수정하고 collector/logic 내부 구현은 건드리지 않는다.

### 계약 변경 시 필수 동시 수정 파일
서비스 계약이 바뀌면 아래 파일을 함께 수정해야 한다.
- `services/models.py`
- `services/SERVICE_CONTRACTS.md`
- 필요 시 `Z_PROJECT_ARCHITECTURE.md`

---

## 최종 원칙

이 프로젝트의 서비스 계약은 아래 한 줄로 요약된다.

**UI는 서비스를 호출하고, 서비스는 collector와 logic을 조합하며, 원천 데이터 품질 방어는 collector가 담당하고, 순수 계산 공식은 logic이 담당한다.**

특히 Chart 작업자는 이 항목을 봐야 합니다.

종목 입력칸
Main에서 선택한 code 전달 받는 함수
daily_df 필수 컬럼 검증
MA5/20/60 계산
거래량 컬럼 처리
feature overlay
렌더 실패 시 메시지 표시

즉 Chart 담당자에게는 이렇게 말하면 됩니다.

Chart page 작업 시 chart_page.py만 보지 말고, chart_service.py와 chart_renderer.py를 같이 봐라.
Chart는 “UI + 데이터 가공 서비스 + 렌더러” 3개를 같이 봐야 한다.