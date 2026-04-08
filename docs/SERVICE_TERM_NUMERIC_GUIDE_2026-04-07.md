# KIWOM 서비스/용어/수치 정의 가이드

작성일: 2026-04-07
대상: 운영/기능추가/튜닝을 위한 기준 문서
기준 코드: 현재 KIWOM main (PyQt + FastAPI)

---

## 1) 문서 목적

이 문서는 아래를 한 번에 정리한다.

- 우리가 제공하는 서비스(화면 서비스 + API 서비스) 목록
- 추천 로직/RS 로직의 계산 방식과 임계값
- 5일선/20일선/박스권/눌림목 등 용어의 정확한 정의
- 각 지표를 어떤 데이터로 어떻게 계산했는지(공식/조건)
- 실제 사용 방법(필터 튜닝/매매 아이디어 연결)

---

## 2) 우리가 제공하는 서비스

## 2.1 데스크탑 내부 서비스 (AppContainer 기준)

### KiwoomClient
- 역할: 키움 OpenAPI 접속/로그인/TR 호출/일봉 캐시 관리
- 핵심 입력:
  - code: str
  - end_yyyymmdd: str (YYYYMMDD)
- 핵심 출력:
  - get_daily() -> pandas.DataFrame
  - clear_daily_cache() -> int (삭제 파일 수)
- 중요한 정책:
  - cache/daily/{code}.pkl은 KST 기준 당일 파일만 유효
  - 날짜가 바뀌면 자동 만료 삭제 후 TR 재요청

### MarketDataCollector
- 역할: raw 일봉 수집 -> 정규화(date/open/high/low/close/volume) -> 유효성 검증
- 입력: code, optional SymbolMeta
- 출력: CollectedSymbolData

### StockService
- 역할: 단건 분석(analyze_code/analyze_cached), 외인 평단(5/20/40) 계산 결합
- 입력: code 또는 CollectedSymbolData
- 출력: AnalysisResult

### ScanService
- 역할: 다종목 스캔 루프(QTimer), 시그널 생성용 MainRowData 생성
- 입력: list[SymbolMeta | str]
- 출력:
  - on_item_done(ScanItemResult)
  - on_progress(idx, total, pass_count)
  - on_finished(msg)
  - build_all_main_rows(...) -> list[MainRowData]

### RSService
- 역할: 그룹 내 리더/후발주 상대강도 계산
- 입력: dict[str, CollectedSymbolData]
- 출력: RSComputedData(groups, by_code)

### RecommendationService
- 역할: MainRowData -> RecommendationRowData, 가중치 기반 추천점수/정렬/스냅샷 저장
- 입력:
  - all_rows: list[MainRowData]
  - weights: RecommendationWeights
  - signal_filter: all|bullish|bearish|breakdown
- 출력:
  - list[RecommendationRowData]
  - RecommendationSnapshot

### ChartService / ChartRenderer
- 역할: 분석결과를 차트 payload로 변환하고 캔들/이평/거래량/박스권 렌더링
- 입력: AnalysisResult or ChartPayload
- 출력: 화면 Figure

### Event/Watchlist 서비스
- WatchlistStore: 사용자별 관심종목 CRUD
- EventStore: 관심종목 이벤트 캐시 (TTL)
- watchlist_event_service: 뉴스/공시 수집 -> 이벤트 분류 -> 요약 결합

---

## 2.2 외부 API 서비스 (FastAPI)

주요 엔드포인트:

- GET /api/signals/bullish
- GET /api/signals/bearish
- GET /api/signals/breakdown
- GET /api/signals/search
- GET /api/stocks/{code}
- GET /api/stocks/{code}/chart
- GET /api/stocks/{code}/events
- GET /api/watchlist/{user_id}
- POST /api/watchlist/{user_id}
- DELETE /api/watchlist/{user_id}/{code}
- GET /api/watchlist/{user_id}/signals
- GET /api/watchlist/{user_id}/issues
- GET /api/meta/snapshot
- GET /api/meta/filters

## 2.3 핵심 함수 시그니처 (입출력 타입)

대표 함수만 추려 타입 기준으로 정리:

- KiwoomClient.get_daily(code: str, end_yyyymmdd: str) -> pandas.DataFrame
- KiwoomClient.clear_daily_cache() -> int
- MarketDataCollector.collect_daily(code: str, end_yyyymmdd: str | None, meta: SymbolMeta | None) -> CollectedSymbolData
- analyze_collected(collected: CollectedSymbolData, current_price: int | None) -> AnalysisResult
- ScanService.start(metas_or_codes: list[SymbolMeta | str]) -> None
- RSService.compute_from_collected(collected_by_code: dict[str, CollectedSymbolData]) -> RSComputedData
- RecommendationService.build_recommendations(all_rows: list[MainRowData], weights: RecommendationWeights | None, signal_filter: str, watchlist_codes: set[str] | None) -> list[RecommendationRowData]
- RecommendationService.build_snapshot(rows: list[RecommendationRowData], weights: RecommendationWeights | None, scanned_at: str | None) -> RecommendationSnapshot
- ChartService.from_analysis(result: Any) -> ChartPayload
- apply_main_filter(rows: list[MainRowData], criteria: FilterCriteria) -> list[MainRowData]

---

## 3) 추천 로직 상세 (Recommendation)

## 3.1 추천 점수 구성

최종 추천점수 total_score는 아래 가중합:

$$
\text{total} = w_{rs} \cdot RS + w_{pattern} \cdot Pattern + w_{quality} \cdot Quality
$$

- 가중치 정규화: $(w_{rs}, w_{pattern}, w_{quality})$ 합이 100이 아니어도 내부에서 합으로 나눠 정규화
- 기본 프리셋(균형형): RS 50, Pattern 35, Quality 15

## 3.2 Quality 점수 계산

입력: atr, gap20, gap60, vol_ratio, similarity

- ATR: $0 < ATR < 3$ 일수록 고득점
- gap20: 1.5% 근처를 선호, 거리 커질수록 감점
- gap60: -3% ~ 10% 범위 선호, 중심 2%
- vol_ratio(5/20): 1.2 근처 선호
- similarity: 0~1을 0~100으로 환산

최종 Quality는 사용 가능한 항목 평균(0~100).

## 3.3 시그널 필터

- bullish: signal_state == BULLISH_CANDIDATE
- bearish: signal_state in (BEARISH_WATCH, BREAKDOWN)
- breakdown: signal_state == BREAKDOWN
- all: 전체

## 3.4 추천 프리셋

- 균형형: RS 50 / Pattern 35 / Quality 15
- RS 우선형: RS 65 / Pattern 25 / Quality 10
- 패턴 우선형: RS 35 / Pattern 50 / Quality 15
- 안정형: RS 40 / Pattern 30 / Quality 30

---

## 4) RS 로직 상세 (리더-후발주)

## 4.1 핵심 개념

- 같은 그룹(group_key) 안에서 리더 1개를 고름
- 나머지 종목이 "리더 대비 얼마나 뒤쳐졌는데, 함께 움직일 가능성이 높은지"를 점수화

## 4.2 입력 조건

기본 설정(LaggardConfig):

- corr_lookback = 60
- rs_window = 20
- ma_window = 20
- slope_window = 10
- min_corr = 0.30
- min_group_size = 2
- laggard_min_score = 30
- 가중치: w_gap=0.55, w_sim=0.25, w_trend=0.20

## 4.3 계산 절차

1. 그룹별 종가 시계열 정렬/교집합 정렬
2. 20일 RS 계산:

$$
RS = \frac{P_t}{P_{t-20}} - 1
$$

3. 그룹 내 최대 RS 종목을 leader_code로 선정
4. 각 종목에 대해:
- rs_gap = leader_rs - my_rs
- similarity = 리더 수익률과의 상관계수(corr)
- trend_score =
  - 현재가 > 20MA 이면 +0.5
  - 10일 기울기 > 0 이면 +0.5

5. 최종 RS 후보 점수:

$$
raw = 0.55 \cdot gap\_norm + 0.25 \cdot sim\_norm + 0.20 \cdot trend
$$

$$
total = clamp(raw \cdot 100, 0, 100)
$$

6. 후발강세 후보 조건:
- rs_gap > 0
- total >= 30

---

## 5) 시그널 로직 상세 (Bull/Bear/Breakdown)

## 5.1 점수 정의

### bullish_score
- 기본값: pattern_score
- 보너스:
  - ma_status == BULLISH: +10
  - slope_ma20_pct > 0.05: +5
  - slope_ma60_pct > 0.03: +3

### bearish_score
약세 요인을 누적 합산(0~100 clamp):

- slope20 < 0: 최대 20점
- slope60 < 0: 최대 12점
- gap20 < 0: 최대 15점
- gap60 < 0: 최대 10점
- pullback20 > 10: 최대 12점
- rebound20 < 3: 최대 8점
- ATR > 3: 최대 10점
- vol_ratio < 0.6: 최대 8점
- vol_ratio > 2.5 and gap20 < -2: +5
- ma_status == BULLISH면 -10

### breakdown_score
40봉 이상에서 구조 훼손 점수:

- 현재가 < box_lower: 최대 30
- 전일은 MA20 위, 당일 MA20 하향이탈: +25
- 전일은 MA60 위, 당일 MA60 하향이탈: +20
- vol_ratio>1.5 and gap20<-1: +15
- pullback20>15 and rebound20<2: +10

## 5.2 상태 결정 임계값

- BREAKDOWN: breakdown_score >= 35 (최우선)
- BULLISH_CANDIDATE: bullish >= 45 and bearish < 40
- BEARISH_WATCH: bearish >= 40 and bullish < 45
- 그 외: NEUTRAL

---

## 6) 패턴 분류 로직 (차트 모양의 정량화)

코드상 패턴:
- EARLY_TURN
- TIGHT_BASE
- UP_CHANNEL
- BREAKOUT_READY
- EXTENDED
- WEAK_MIXED
- NONE

## 6.1 패턴 정의/조건

### EXTENDED (과열)
- gap_ma20_pct > 12
- 의미: 20일선 대비 과도한 이격, 단기 과열

### EARLY_TURN (초기 반전)
- ma_status == MIXED
- slope20 > 0.03
- slope60 >= 0
- -2.5 <= gap20 <= 4
- gap60 >= -3
- rebound20 >= 5
- ATR < 3
- 의미: 완전 정배열은 아니지만 반전 시작 가능성

### TIGHT_BASE (눌림 베이스)
- slope20 > 0.02
- slope60 >= 0
- -2 <= gap20 <= 3
- 3 <= pullback20 <= 12
- ATR < 1.8
- 의미: 상승 추세 내 조정(눌림) 후 재돌파 대기

### UP_CHANNEL (상승 채널)
- slope20 > 0.03
- slope60 > 0.01
- -1.5 <= gap20 <= 8
- ATR < 3.8
- 의미: 우상향 추세가 유지되는 채널형

### BREAKOUT_READY (돌파 직전)
- slope20 >= 0
- slope60 >= 0
- 0 <= pullback20 <= 4
- gap20 >= -1
- vol_ratio_5_20 >= 0.9
- 의미: 박스 상단/전고점 재돌파 직전 구간

### WEAK_MIXED
- ma_status == MIXED인데 위 패턴에 해당하지 않음
- 의미: 방향성 애매

### NONE
- 데이터 부족/조건 불충분

## 6.2 패턴 점수(score_pattern)

가산 구성:

- slope20 기여 최대 22
- slope60 기여 최대 13
- gap20 적정범위 기여 최대 12
- gap60 조건 충족 시 +8
- pullback 조건 충족 시 +10
- rebound>=5 기여 최대 +10
- ATR<3 기여 최대 +15
- vol_ratio 구간 가산 최대 +10
- 패턴별 보정:
  - EARLY_TURN +8
  - TIGHT_BASE +10
  - UP_CHANNEL +6
  - BREAKOUT_READY +8
  - WEAK_MIXED -10
  - EXTENDED -20
  - NONE -15
- ma_status == MIXED면 추가 -3

최종 0~100 클램프.

---

## 7) 핵심 용어 사전 (계산식 포함)

## 7.1 이동평균선

- MA5: 최근 5일 종가 평균
- MA20: 최근 20일 종가 평균
- MA60: 최근 60일 종가 평균
- MA120: 최근 120일 종가 평균

정배열(BULLISH):

$$
MA5 > MA20 > MA60 > MA120
$$

## 7.2 이격도(gap)

gap_ma20_pct 예시:

$$
gap20 = \left(\frac{Close}{MA20}-1\right)\times100
$$

해석:
- +값: 이평선 위
- -값: 이평선 아래
- 너무 큰 +값: 과열 가능성

## 7.3 기울기(slope_maN_pct)

최근 window 구간 선형회귀 기울기를 평균값 대비 %로 환산.

- slope20 > 0: 20일 흐름 상승
- slope20 < 0: 20일 흐름 하락

## 7.4 ATR 퍼센트(atr_pct)

최근 14구간의 평균 절대변동폭을 평균 종가로 나눈 값(%).

- 낮을수록: 변동성 안정
- 높을수록: 변동성 확대

## 7.5 pullback / rebound

- pullback_from_20d_high_pct:
  - 최근 20일 고점 대비 현재가 하락률
- rebound_from_20d_low_pct:
  - 최근 20일 저점 대비 현재가 반등률

## 7.6 거래량 비율(vol_ratio_5_20)

$$
vol\_ratio = \frac{최근5일평균거래량}{최근20일평균거래량}
$$

- 1.0 근처: 평시 수준
- 매우 낮음(<0.6): 관심 저하
- 급증(>2.5): 이벤트성 수급 가능

## 7.7 박스권(box_upper, box_lower)

40봉 기준:
- high의 82% 분위수 -> box_upper
- low의 18% 분위수 -> box_lower

유효 박스 조건:
- 폭(%)이 4~35%
- 종가가 박스 내부에 머문 봉 수가 충분(최소 6봉 또는 30%)

파생 지표:
- box_width_pct = (upper-lower)/lower*100
- breakout_proximity_pct = (upper-close)/upper*100

## 7.8 최근 이벤트성 교차일수

예:
- days_since_ma5_cross_ma20
- days_since_price_cross_above_ma20

의미:
- 0: 오늘 교차
- 3: 3일 전 교차
- None: 최근 lookback 내 교차 없음

---

## 8) 눌림목(TIGHT_BASE) 정의와 실무 해석

## 8.1 눌림목이란?

상승 추세 진행 중 가격이 잠시 쉬면서(조정) 이평선 근처로 눌렸다가,
추세를 다시 이어갈 확률이 생기는 구간.

코드에서는 주로 TIGHT_BASE 조건으로 포착한다.

## 8.2 이 시스템에서 좋은 눌림목 조건

- 중기 추세 훼손 없음: slope20>0.02, slope60>=0
- 과도한 이탈 아님: -2<=gap20<=3
- 눌림 깊이 적당: 3<=pullback20<=12
- 변동성 과열 아님: ATR<1.8
- 추가로 좋음:
  - vol_ratio가 0.9~1.8 근처
  - RS 점수/유사도 양호

## 8.3 피해야 할 눌림목 (가짜 눌림)

- slope20<0 로 꺾인 상태
- pullback이 너무 깊음(>15)
- rebound가 거의 없음(<2~3)
- breakdown_score가 높음(>=35)

---

## 9) 차트에서 보이는 모양과 의미

ChartRenderer가 실제 그리는 요소:

- 캔들(open/high/low/close)
- MA5/20/60/120 선
- ForeignAvg 선(점선) + 5/20/40 수평 기준선
- 박스권 음영(axhspan) + 박스 상단/하단 점선
- 거래량 막대 + Vol20MA

해석 가이드:

- MA5가 MA20 위에 안정적으로 유지: 단기 모멘텀 우호
- MA20/MA60 동시 하향 이탈: 구조 약화 가능
- 박스 상단 근접 + 거래량 정상 이상: 돌파 후보
- 박스 하단 이탈 + 거래량 급증: breakdown 경계

---

## 10) 필터 프리셋 정의와 사용법

기본 프리셋:

- 초기반전형: EARLY_TURN, pattern>=45, rebound20>=5
- 눌림베이스형: TIGHT_BASE, pullback20 3~12, ATR<=1.8
- 돌파대기형: BREAKOUT_READY, pattern>=50, vol_ratio>=0.9, 박스상단근접
- 막정배열형: ma_state=BULLISH, 정배열 최근 10일
- 큰하락후회복형: 최근 큰하락 후 반등, rebound20>=5
- 후발강세형: RS>=40, similarity>=0.5
- 저변동성형: ATR<=1.5, gap20 -2~4

실무 사용 순서:

1. 먼저 시그널 필터로 상태 분리 (bullish / bearish / breakdown)
2. 패턴 프리셋으로 1차 후보 좁힘
3. 비교규칙(조건식 1~6개)로 미세 튜닝
4. 추천 탭에서 가중치 프리셋 변경해 순위 안정성 확인
5. 차트 탭에서 박스/거래량/이평 정합성 최종 확인

---

## 11) UI에서 사용자가 접하는 전체 기능 목록

이 섹션은 PyQt 화면에서 실제로 클릭/입력 가능한 기능을 탭별로 전수 정리한다.

## 11.1 공통 화면 구조

- 탭 구성: Main, 추천, RS, Chart
- 탭 간 연동:
  - Main/추천/RS 표에서 종목 더블클릭 -> Chart 탭 분석/표시
  - 추천/관심종목에서 선택한 코드도 동일하게 차트 분석 연결

## 11.2 Main 탭 기능

상단 실행 바:

- Codes 입력창
  - 형식: 쉼표 구분 코드 목록 (예: 005930,000660)
  - 비워두면 기본 유니버스 전체 스캔
- Code 입력창
  - 단건 차트/분석 코드 입력
- Connect 버튼
  - 키움 로그인 수행
- Start Scan 버튼
  - 다종목 스캔 시작 (QTimer 루프)
- Stop 버튼
  - 스캔 중지
- Show Chart 버튼
  - Code 입력창 기준으로 차트 조회
- 캐시 삭제 버튼
  - cache/daily/*.pkl 전체 삭제
  - 다음 스캔에서 키움 TR 재수집 유도
- 상태 배지
  - Disconnected / Connected / Scan 진행 상태 표시

필터 패널 - 기본 조건:

- 시그널 콤보: 전체/상승 후보/하락 주의/지지 이탈
- MA 상태 콤보: 전체/정배열(BULLISH)/혼합(MIXED)
- 최근 추세 변화 콤보:
  - 정배열 최근 5일
  - 정배열 최근 10일
  - 5일선 상향돌파 최근 5일
  - 5일선 상향돌파 최근 10일
- 최근 급락·회복 콤보:
  - 최근 큰하락 후 반등
  - 최근 큰하락 후 정배열
  - 박스 상단 근접
- 패턴 점수 최소값
- RS 점수 최소값
- 유사도 최소값
- 패턴 체크박스:
  - 초기 반전(EARLY_TURN)
  - 눌림 베이스(TIGHT_BASE)
  - 돌파 직전(BREAKOUT_READY)
  - 상승 채널(UP_CHANNEL)

필터 패널 - 수치 필터:

- 20일선 이격 최소/최대
- 60일선 이격 최소/최대
- 눌림폭(pullback20) 최소/최대
- 반등폭(rebound20) 최소/최대
- 거래량 비율(vol_ratio) 최소/최대
- 변동성(ATR) 최대

필터 패널 - 차트 모양 규칙(고급):

- 최대 6개 규칙 AND 결합
- 규칙 요소:
  - 좌측 항목: 현재가/MA5/MA20/MA60/MA120/gap/slope/vol_ratio/similarity/박스폭/상단거리/최근하락폭
  - 연산자: >, >=, <, <=, 상향돌파(cross_up), 하향이탈(cross_down)
  - 우측 비교: 다른 항목 또는 숫자
  - 기간 제한: 현재/최근3일/5일/10일/20일

필터 동작 버튼:

- 필터 적용
- 필터 초기화
- 프리셋 선택
  - 초기반전형/눌림베이스형/돌파대기형/막정배열형/큰하락후회복형/후발강세형/저변동성형

결과 테이블:

- 컬럼: 코드, 종목명, 시그널, MA 상태, 패턴, 패턴점수, RS 점수, 20일선 이격, 변동성, 리스크, 대응
- 기능:
  - 행 더블클릭 -> 해당 코드 차트 조회
  - 시그널 컬러 하이라이트(상승/하락/이탈)

로그 패널:

- 스캔 진행/완료, 저장 성공/실패, 로그인, 캐시 삭제 결과, 관심종목 이벤트 갱신 로그 표시

## 11.3 추천 탭 기능

상단 설정:

- 추천 모드(가중치 프리셋):
  - 균형형, RS 우선형, 패턴 우선형, 안정형
- 가중치 직접 조정:
  - RS 점수 가중치
  - 패턴 점수 가중치
  - 수치 품질 가중치
- 시그널 필터:
  - 전체, 상승 후보만, 하락 주의만, 지지 이탈만
- 새로고침 버튼:
  - 현재 가중치/필터 기준으로 추천 재계산

추천 결과 테이블:

- 컬럼: 관심, 순위, 추천점수, 시그널, 코드, 종목명, 그룹, 패턴, 패턴 점수, RS 점수, 수치 품질, 근거
- 기능:
  - 행 더블클릭 -> 차트 조회
  - 관심 여부(별표) 표시
  - 시그널 색상 표시

관심종목 기능:

- 선택 종목 담기 버튼
  - 추천 테이블 선택 종목을 watchlist에 저장
- Watch List 버튼
  - 관심종목 다이얼로그 오픈
- 관심종목 다이얼로그 기능:
  - 표 컬럼: 코드, 종목명, 추가시각, 최근 이슈, 방향, 강도, 업데이트
  - 선택 삭제 버튼
  - 이슈 컬럼 더블클릭 시 상세 팝업(요약/방향/강도/리스크/촉매)
  - 코드 더블클릭 시 차트 조회

## 11.4 RS 탭 기능

- Compute RS 버튼
  - 현재 스캔/수집 데이터로 RS 그룹 계산 실행
- 상태 라벨
  - RS 그룹 수/종목 수 표시
- 트리 테이블
  - 컬럼: Code, Name, FinalScore, Leader, Similarity, Group
  - 그룹 구조: 리더(top-level) + 하위 종목(children)
  - 행 더블클릭 -> 차트 조회

## 11.5 Chart 탭 기능

상단 바:

- Code 입력 + Enter
- 차트 조회 버튼
- Name 표시

요약 정보:

- Group
- Rows
- LastDate
- LastClose
- 메시지 라벨(분석 결과/오류/경고)

차트 인터랙션:

- 확대(+): lookback 축소
- 축소(-): lookback 확대
- Reset: 기본 뷰 복원
- 하단 수평 스크롤:
  - 과거/최근 구간 좌우 이동(pan)

우측 분석 요약 패널:

- 표시 항목:
  - MA 상태, 패턴, 패턴점수
  - gap(5/20/60), slope(5/20/60), ATR
  - 박스폭/상단거리
  - 정배열 전환후, MA5>MA20 전환후 경과일
  - 외인 평단(5/20/40), 외인 괴리(5/20/40)

렌더링 요소:

- 캔들
- MA5/20/60/120
- 거래량 + Vol20MA
- 외인평단/외인 기준선
- 박스권 음영 + 상단/하단 라인

## 11.6 자동 동작(사용자 눈에 보이는 백그라운드 기능)

- 관심종목 이벤트 자동 갱신 타이머: 5분 간격
- 스캔 중 진행 상태 자동 갱신: 상태 라벨 Scan idx/total/pass
- 추천 새로고침 시 스냅샷 자동 저장: cache/latest_scan.json
- 차트 조회 시 분석 요약 패널 동기 업데이트

## 11.7 UI 문자/숫자 리터럴 전수표 (정적 노출 기준)

주의:
- 이 목록은 코드에 하드코딩된 "정적" UI 문자열/숫자를 전수 정리한 것이다.
- 실시간 데이터 값(종목코드, 점수, 날짜, 로그 문장, API 응답으로 바뀌는 텍스트)은 제외된다.

### Main 탭 정적 문자열

- 상단 라벨/버튼/placeholder:
  - Codes, Code
  - Connect, Start Scan, Stop, Show Chart, 캐시 삭제
  - 상태 기본값: Disconnected
  - placeholder: 예: 005930,000660,035420
  - placeholder: 단건 차트/분석 코드
- 필터 섹션/라벨:
  - 기본 조건, 수치 필터, 차트 모양으로 찾기, 프리셋
  - 시그널, MA 상태, 최근 추세 변화, 최근 급락·회복
  - 패턴 점수 ≥, RS 점수 ≥, 유사도 ≥
  - 20일선 이격, 60일선 이격, 눌림폭, 반등폭, 거래량 비율, 변동성 최대
  - 최소, 최대, 최근
  - 규칙은 최대 6개까지 AND로 적용됩니다. 예: 20일선 < 5일선 (최근 5일) / 20일선 기울기 > 0 / 현재가 > 20일선
  - 필터 적용, 필터 초기화
  - 조건 1~조건 6
- 콤보 항목:
  - 시그널: 전체, 상승 후보, 하락 주의, 지지 이탈
  - MA 상태: 전체, 정배열, 혼합
  - 최근 추세 변화: 전체, 정배열 최근 5일, 정배열 최근 10일, 5일선 상향돌파 최근 5일, 5일선 상향돌파 최근 10일
  - 최근 급락·회복: 전체, 최근 큰하락 후 반등, 최근 큰하락 후 정배열, 박스 상단 근접
  - 패턴 체크: 초기 반전, 눌림 베이스, 돌파 직전, 상승 채널
  - 비교연산: >, >=, <, <=, 상향돌파, 하향이탈
  - 기간: 현재, 최근 3일, 최근 5일, 최근 10일, 최근 20일
- 결과 테이블 헤더:
  - 코드, 종목명, 시그널, MA 상태, 패턴, 패턴점수, RS 점수, 20일선 이격, 변동성, 리스크, 대응
- 요약/초기 텍스트:
  - 결과 0개

### Main 탭 숫자(기본값/범위)

- 패턴점수 spin: 0~100, 소수 1자리, 기본 0
- RS점수 spin: 0~100, 소수 1자리, 기본 0
- 유사도 spin: 0~1, step 0.05, 소수 2자리, 기본 0
- 수치필터 spin:
  - gap20/gap60: -50~50 (기본 최소값 상태)
  - pullback/rebound: 0~60
  - vol_ratio: 0~10
  - atr_max: 0~20
- 비교 규칙 숫자값 spin: -9999~9999, 소수 2자리, step 0.5
- 규칙 개수: 최대 6개

### 추천 탭 정적 문자열

- 라벨/버튼:
  - 추천 모드, 가중치, RS 점수, 패턴 점수, 수치 품질, 시그널
  - 새로고침, 선택 종목 담기, Watch List
  - 추천 결과 없음
- 시그널 콤보:
  - 전체, 상승 후보만, 하락 주의만, 지지 이탈만
- 테이블 헤더:
  - 관심, 순위, 추천점수, 시그널, 코드, 종목명, 그룹, 패턴, 패턴 점수, RS 점수, 수치 품질, 근거
- Watch List 다이얼로그:
  - 타이틀: Watch List
  - 저장된 관심종목
  - 총 0개 / 최근 이슈 갱신: -
  - 테이블 헤더: 코드, 종목명, 추가시각, 최근 이슈, 방향, 강도, 업데이트
  - 버튼: 선택 삭제, 닫기
- 메시지:
  - 추천 목록에서 종목 한 개를 먼저 선택하세요.
  - 삭제할 종목을 먼저 선택하세요.
  - 관심종목 이슈 상세

### 추천 탭 숫자(기본값/범위)

- 가중치 spin 3개 공통: 0~100
- 기본값:
  - RS 50
  - 패턴 35
  - 수치 품질 15

### RS 탭 정적 문자열

- 버튼: Compute RS
- 상태: RS 결과 없음
- 헤더: Code, Name, FinalScore, Leader, Similarity, Group
- 리더 표기: LEADER

### 차트 탭 정적 문자열

- 입력/버튼/라벨:
  - Code, Name
  - 차트 조회, +, -, Reset
  - Group, Rows, LastDate, LastClose
  - 분석 요약
  - 종목코드 입력 예: 005930
  - 종목을 선택하거나 코드를 입력하세요.
  - 차트 정보를 불러오면 여기에 표시됩니다.
- 메시지 기본값(상태별):
  - 차트 데이터가 없습니다.
  - 차트 데이터가 비어 있습니다.
  - 차트 데이터 형식을 확인하세요.
  - 차트 데이터 복사에 실패했습니다.
  - 차트 필수 컬럼(open/high/low/close)이 없습니다.
  - 표시할 차트 구간이 없습니다.
  - 표시할 분석 정보가 없습니다.

### 차트 탭 숫자(기본값/범위)

- renderer 기본:
  - lookback=120
  - min_lookback=20
  - max_lookback=300
  - offset 초기값=0
- 줌 배율:
  - zoom_in: lookback * 0.8
  - zoom_out: lookback * 1.25
- pan 스크롤:
  - singleStep=5
  - pageStep=20

### 공통 시그널/패턴 라벨

- 시그널 라벨:
  - BULLISH_CANDIDATE -> 상승 후보
  - BEARISH_WATCH -> 하락 주의
  - BREAKDOWN -> 지지 이탈
  - NEUTRAL -> 중립
- 패턴 라벨:
  - EARLY_TURN -> 초기 반전
  - TIGHT_BASE -> 눌림 베이스
  - BREAKOUT_READY -> 돌파 직전
  - UP_CHANNEL -> 상승 채널
  - EXTENDED -> 과열
  - WEAK_MIXED -> 애매한 흐름
  - NONE -> 패턴 없음

## 11.8 신규 반영: 서비스 대기/추격금지 + 상세 페이지

### 서비스 대기 추격금지 가능(운영 옵션)

- 목적:
  - 신호 직후 급등 구간에서 즉시 진입을 제한하고, 눌림/재확인 구간에서만 후보를 유지
- 적용 대상:
  - 상승 후보(BULLISH_CANDIDATE) 및 돌파 직전(BREAKOUT_READY) 계열
- 핵심 개념:
  - 대기(wait): 신호는 유지하되 즉시 실행/강한 매수 사유를 보류
  - 추격금지(no_chase): 최근 급등/이격 과다 구간에서는 매수 행동을 차단
- 입력 데이터(판단 근거):
  - gap_ma20_pct, gap_ma60_pct
  - pullback_from_20d_high_pct, rebound_from_20d_low_pct
  - vol_ratio_5_20, atr_pct
  - box_upper/box_lower 거리, 최근 n봉 수익률
- 출력 데이터(표시/활용):
  - wait_state: ALLOW | WAIT | BLOCK_NO_CHASE
  - wait_reason: 사람이 읽을 수 있는 사유 문자열
  - reentry_hint: 재진입 조건 요약(예: 20일선 재지지, 거래량 정상화)

운영 해석:

- ALLOW:
  - 즉시 후보 유지 가능(과열/추격 리스크 낮음)
- WAIT:
  - 종목은 유지하되 확인 캔들/눌림 조건 대기
- BLOCK_NO_CHASE:
  - 추격 매수 금지 상태, 알림/표시만 유지

### 상세 페이지(Detail Page) 정의

- 진입 경로:
  - 메인/추천/RS/관심종목 표에서 코드 더블클릭
  - 관심종목 이슈 컬럼 더블클릭(이슈 상세 팝업)
- 화면 목적:
  - 단일 종목의 시그널 근거, 수치 상태, 이벤트 요약을 한 화면에서 점검
- 입력:
  - code (필수)
  - 선택: 기준 날짜/룩백/lookback, 시그널 필터 컨텍스트
- 출력:
  - 기본 정보: code, name, group_key, last_date, last_close
  - 기술 요약: ma_status, pattern_name, pattern_score, RS/quality/total
  - 리스크/대응: signal_reasons, risk_reasons, 대응 가이드
  - 대기/추격금지: wait_state, wait_reason, reentry_hint
  - 이벤트: 최근 공시/뉴스 요약(방향/강도/리스크/촉매)
  - 차트: 캔들/이평/거래량/박스권/외인 평단

API/함수 대응:

- GET /api/stocks/{code}: 종목 단건 요약 데이터
- GET /api/stocks/{code}/chart: 차트 payload
- GET /api/stocks/{code}/events: 이벤트 요약 데이터
- RecommendationQueryService.detail(code): 상세 조회 모델 생성

검증 포인트:

- 코드가 동일할 때 메인/추천/RS/관심종목에서 상세 수치가 일관돼야 함
- wait_state가 BLOCK_NO_CHASE인 경우 추천 근거에 추격금지 문구가 포함돼야 함
- 이슈 상세 팝업의 방향/강도/리스크/촉매가 이벤트 원문 요약과 논리적으로 일치해야 함

---

## 12) 데이터 타입 요약 (입출력 형태)

- SymbolMeta: code/name/group_key 등 종목 메타
- CollectedSymbolData: raw+정규화 일봉 DataFrame + 수집상태
- AnalysisResult: feature_dict + pattern + ma_status
- ScanItemResult: 스캔 통과 여부 포함 아이템 결과
- MainRowData: 화면/추천/필터 공통 행 모델
- RSItem/RSComputedData: 리더-후발주 계산 결과
- RecommendationRowData/Snapshot: 추천 결과 및 저장 포맷
- ChartPayload: 차트 렌더링 입력 포맷

---

## 13) 기능추가 시 체크리스트

- 새 지표 추가 시:
  - compute_feature_bundle 출력에 추가
  - MainRowData 필드 추가
  - 추천/필터/API 응답 매핑 추가

- 새 패턴 추가 시:
  - classify_pattern 조건 정의
  - score_pattern 보정치 추가
  - UI 라벨/프리셋/FILTER_PRESETS 반영

- 새 시그널 상태 추가 시:
  - decide_signal_state 임계값
  - 추천 필터 콤보/UI 색상/API 필터 동시 반영

- 새 이벤트 규칙 추가 시:
  - event_rules.py 패턴/심각도/태그 추가
  - 요약 템플릿(EVENT_TEMPLATES) 추가

---

## 14) 주의사항

- 본 문서의 수치는 현재 코드 하드코딩 기준이며, 향후 튜닝에 따라 변경될 수 있다.
- 운영 변경 시 반드시 코드와 문서를 함께 갱신한다.
- 점수는 확률 보조지표이지 매매 확정 신호가 아니다.
