# 산출 로직·파라미터·신뢰성 감사 — 2026-08-03

review_date: 2026-08-03 KST

verdict: `needs_evidence`

## 결론

현재 시스템은 계산식, 설정 전달, 범위 제한, 주문 전 안전 게이트는 상당 부분
코드와 계약 테스트로 확인된다. 그러나 그것은 **계산이 의도대로 작동한다**는
증거이지, 각 점수나 추천 순위가 수익을 예측한다는 증거는 아니다.

- 단기 최신 63 완료 세션의 36개 외부 가중치 선택은 `RS 55 / 패턴 15 /
  품질 30`을 골랐지만, 동일 리플레이는 130건, 누적 `-52.9218%`, 최대낙폭
  `-66.6604%`였다. 따라서 해당 가중치를 수익성 있는 알파라고 부를 수 없다.
- 현재 로컬 활성 프로필은 더 오래된 2026-07-31 `fallback_applied`
  (`50/35/15`)이다. 8월 3일 선택 프로필의 AWS 적용·주문 증거는 이 작업공간에
  없다.
- 공매도/대차는 최대 10점의 방어적 감점일 뿐이다. 대차잔고는 공매도 체결량도
  아니고 순공매도잔고도 아니다.
- 장기 점수와 포트폴리오는 연구/감시용이다. 현재 장기 산출물에는 ATR·대차·평균
  거래대금 입력이 사실상 비어 있어 순위의 식별력이 낮다.

신뢰도 표기:

| 등급 | 의미 |
|---|---|
| 높음 | 코드·설정·테스트가 같은 계약을 확인하고, 데이터 의미도 비교적 명확함 |
| 중간 | 산식/전달은 검증됐으나 입력의 시점·완전성 또는 의미에 한계가 있음 |
| 낮음 | 수익 예측력/OOS/실제 체결 근거가 없거나 현 입력이 결측됨 |

## 산출 전체 흐름

`공통 유니버스` → `일봉 OHLCV/종목 메타` → `기술 특징·RS·패턴·품질`
→ `공매도/대차 위험 감점` → `단기/장기 연구 점수` → `진입 계획·시장강도·
매수 한도` → `별도의 계좌·호가·주문 안전 게이트` 순서다.

공통 유니버스는 `data/tradable_core_reference_kr.json`에서 시작하고, 성공한
전수 스캔의 정확한 membership/fingerprint를 스캐너·추천·RS·공매도/대차·
시뮬레이션·수출이 공유해야 한다. 전수는 고정 900/946/2000 종목 계약이 아니다.

기계가 읽는 모든 기본값/탐색 경계의 원본은
`config/premarket_parameter_policy.json`이며, 사람이 읽는 소유권 표는
`docs/strategy_memory/premarket-parameter-inventory.md`다. 아래 표는 그 파일을
중복 복사하지 않고, 실제 산출값별 의미·공식·소비자를 감사한 색인이다.

## 1. 가격·차트·상승률 입력

| 산출값 | 실제 계산/기본 창 | 데이터 출처·소비자 | 신뢰도와 한계 |
|---|---|---|---|
| MA5/20/60/120 | 최근 종가 단순평균 | Kiwoom 일봉 `ka10081` → `MarketDataCollector` → `compute_feature_bundle` | 중간. 정규화/유효성 확인은 있으나 액면분할·정정주가·PIT 일봉의 독립 검증은 이번 감사 범위 밖 |
| 상승률/이격도 `gap20`, `gap60` | `(현재가 / MA20·MA60 - 1) × 100` | 위 일봉; 패턴·품질·진입·장기 회복 | 중간. 정의는 명확하나 과열/반전 예측력은 미검증 |
| 추세 기울기 | 최근 20/60일 종가 OLS 기울기 ÷ 평균종가 × 100 | 패턴 | 중간. 결정론적이지만 창 길이와 절단값은 휴리스틱 |
| 조정/반등률 | 20일 최고가 대비 하락률 / 20일 최저가 대비 반등률 | 패턴·진입 | 중간. 동일 |
| 거래량비율 | 최근 5일 평균 거래량 ÷ 최근 20일 평균 거래량 | 패턴·품질·유동성·진입 | 중간. 거래량은 확인하지만 유동성/호가스프레드 자체를 대체하지 않음 |
| 박스 상·하단 | 최근 40일 고가 82% 분위·저가 18% 분위. 폭 4~35%, 밴드 내 종가 30% 이상 필요 | 돌파 진입·손절 기준 | 낮음. 임계값의 OOS 근거 없음 |

### ATR 수정 결과와 남은 한계

2026-08-03 사용자 승인에 따라 `atr_pct`는 표준 Wilder True Range ATR14로
교체했다. 각 일봉의 `TR=max(고가-저가, |고가-전일종가|,
|저가-전일종가|)`를 구하고, 첫 14개 TR 산술평균 뒤
`ATR_t=(13×ATR_t-1+TR_t)/14`로 평활한다. 공개값은
`ATR14 / 최신 일봉 종가 × 100`이며 버전은
`wilder_true_range_14_v1`이다. 실시간 현재가만으로는 당일 고가·저가가 완성되지
않으므로 일봉 ATR 마지막 봉을 현재가로 덮어쓰지 않는다.

구형 값은 `close_move_pct_14`로 남겨 비교·롤백에만 쓴다. 구형 스냅샷은
`atr_definition`이 없으므로 새 ATR로 표시하지 않는다. 기존 보유 포지션에 저장된
ATR도 소급 덮어쓰지 않는다.

영향은 작지 않다. 로컬 946종목, 219,892개 비교행에서 구형 중앙값은 1.8324%,
표준 ATR 중앙값은 4.0815%였다. `3.0 이하` 통과율은 76.77%에서 27.69%로
줄었고 107,933행이 통과에서 탈락으로 바뀌었다. 고정 3종목 리플레이에서 표준
ATR은 41거래·가중 평균 0.0927R, 구형은 56거래·0.1274R이었다. 이 작은 고정
표본만으로 임계값 우열을 확정할 수 없으므로 기존 1.8/2.2/2.8/3.0/3.5/3.8/4/9
기준은 **표준 ATR에 최적화된 값이 아니다**. 계산식 신뢰도는 높아졌지만 임계값과
수익성 신뢰도는 여전히 낮다.

### 외국인 기간 매수평균가

기존 `opt10045` 추정평균가와 외국인 순매매수량 기반 값은 사용하지 않는다.
REST `ka10059` 또는 classic `opt10059`를 매수(`trde_tp/매매구분=1`)로 두 번
조회해 금액과 수량을 받고, 금액 단위 백만원을 원으로 변환한다.

`최근 N거래일 외국인 기간 매수평균가 = Σ 외국인 총매수대금 / Σ 외국인 총매수수량`

전 거래일이 금액·수량으로 관측되고 음수나 결측이 없을 때만 5/20/40일 값을
발행한다. 버전은 `gross_foreign_buy_vwap_v1`이다. 이 값은 해당 기간의 총매수
VWAP이지 현재 외국인 보유분의 실제 원가, 남은 수량의 평단가, 수익구간 또는
매수 신호가 아니다. 구형 artifact는 버전이 없어 공개 UI에서 숨긴다.

## 2. 단기 추천 점수와 진입 파라미터

### RS: 선도주 추종 후보 점수

- 그룹/업종 안에서 20일 수익률 최고 종목을 leader로 잡는다.
- `rs_gap = (leader 20일 수익률 - 본인 수익률) × 100`.
- `similarity`는 현재 구현상 최대 64개 일수익률의 피어슨 상관계수다.
- 기본값은 `RS = 70% × clamp(rs_gap) + 30% × clamp(similarity × 100)`이며
  0~100으로 제한된다. leader는 gap 0, similarity 100으로 30점이다.
- 기본 탐색값: gap 40~85(5 단위), similarity는 `100-gap`, score max 80/90/100.

따라서 이는 강한 선도주 모멘텀 점수가 아니라, 선도주와 동행하면서 수익률 격차가
큰 **후발/수렴 가설** 점수다. `trend_score`는 호환 입력일 뿐 실제 점수에는 쓰지
않는다. 계산 신뢰도는 중간, 반전·수렴 알파 신뢰도는 낮음이다.

### 패턴 점수 (0~100)

기본 구성은 slope20 `22`(상한 .20), slope60 `13`(.12), gap20 `12`
(-2~6, 이상 1.5), gap60 `8`(최소 -3), pullback `10`(3~15), rebound `10`
(최소 5, 상한 15), ATR `15`(0~3 역비례), 거래량 `10`(0.9~1.8 만점;
0.7~0.9와 1.8~2.5는 60%)이다.

패턴 보정은 `EARLY_TURN +8`, `TIGHT_BASE +10`, `UP_CHANNEL +6`,
`BREAKOUT_READY +8`, `WEAK_MIXED -10`, `EXTENDED -20`, `NONE -15`,
MA 혼조 추가 `-3`이다. 모든 가중치 합은 100이며 component weight 5~30,
보정/범위 scale은 연구 탐색만 가능하다. 기준값은 경험적 휴리스틱이고 수익성
근거는 없다.

### 품질 점수 (0~100)

ATR/gap20/gap60/거래량 비율을 기본 각 `25`로 관측된 항목만 가중평균한다.

- ATR: 0~3 역비례
- gap20: 이상 1.5, span 8
- gap60: -3~10, 이상 2, span 10
- 거래량비율: .5~3, 이상 1.2, span 1.2

결측은 0점이 아니라 분모에서 빠진다. 따라서 입력이 적은 종목이 남은 항목만으로
상대적으로 유리해질 수 있다. 점수 계산은 중간 신뢰도, 결측 처리의 비교 가능성은
낮음이다.

### 최종 단기 점수·활동 한도

`총점 = clamp(0,100, 0.50×RS + 0.35×패턴 + 0.15×품질 - 공매도/대차 감점)`이
현재 fallback 기본값이다. 최신 63세션 선택 규칙은 외부 세 가중치만 36개 조합에서
선택하며, 나머지 파라미터는 기본값을 유지한다. 현 기본 진입값은 총점 `55` 이상,
RR `1.5` 이상, WAIT 허용 `0%`, 최대 보유 `12`, 일 신규매수 최대 `8`, cycle 최대
`4`다. 이는 **최소 거래 수가 아닌 상한**이다.

정상 BUY 후보는 pullback/breakout/rebound만 가능하다. 진입영역·손절·목표1=1.5R·
목표2=2.5R을 계산하고, 과열 gap, ATR, 컨텍스트, 시장위험, 호가·계좌·주문 게이트를
통과해야 한다. 예를 들어 기본 pullback은 gap20 -2.5~4.5, pullback 2~12,
ATR≤3을 요구한다. 계산/차단 계약은 중간~높음, 수익성은 낮음이다.

### 별도 신호·CTX 브레이크

`BULLISH_CANDIDATE`는 bullish≥45와 bearish<40, `BREAKDOWN`은
breakdown≥35, 나머지 약세 조건은 `BEARISH_WATCH`다. bullish는 패턴점수에
MA 정배열·기울기 가점을 더하고, bearish/breakdown은 음의 기울기·MA 이탈·조정폭·
거래량·변동성을 휴리스틱 가중한다. CTX는 leader 약화 32%, group breadth 약화 28%,
자기 약화 25%, 시장 약화 15%(단일종목 그룹은 자기 70%, 시장 30%)의 방어 점수다.

CTX는 총점에서 직접 빼지 않지만 WAIT, 크기 축소, preclose 감점, regime을 바꾼다.
그래서 높은 추천 순위는 실제 실행 가능을 뜻하지 않는다. 이 임계값들도 코드상
결정론적이지만 outcome proof가 없어 예측 신뢰도는 낮다.

## 3. 공매도·대차·순공매도잔고

### 데이터 의미를 분리해야 한다

| 항목 | 실제 의미 | 시스템 현 상태 |
|---|---|---|
| 공매도 거래비중 | 특정일 체결 공매도 수량 ÷ 거래량 | `ka10014`로 오늘·5·20 관측행을 수집해 사용 |
| 대차잔고 | 빌린 주식의 잔고. ETF 설정·결제부족 등에도 쓰일 수 있어 공매도 체결/대기량과 동일하지 않음 | `ka90012` 스냅샷과 `ka20068` 종목 추이로 5관측일 변화율만 보조 사용 |
| 순공매도잔고 | 보고의무 대상 투자자의 순보유잔고 합계. T+2 공개·정정 가능 | DTO 필드는 있으나 collector가 없어 전부 null, 점수 사용 금지 |

KRX는 공매도 거래비중을 공매도 거래대금/전체 거래대금으로 정의해 제공하며,
순공매도잔고는 보고의무 대상 합계이고 T+2까지 보고/정정될 수 있다고 명시한다.
[KRX 공매도 거래](https://data.krx.co.kr/comm/srt/srtLoader/index.cmd?screenId=MDCSTAT301)
[KRX 순공매도잔고](https://data.krx.co.kr/comm/srt/srtLoader/index.cmd?screenId=MDCSTAT305)
또한 KRX의 대차 설명은 대차 증가분 전체가 공매도 대기 물량이 아님을 예시한다.
[KRX 대차와 공매도 설명](https://data.krx.co.kr/contents/MDC/STAT/srt/MDCSTAT317.jsp)

### 실제 v2 산식

`r(x;a,b)=clamp((x-a)/(b-a)×100)`으로 변환한다.

1. `S0/S5/S20 = r(공매도 거래비중; 10%,40%)`
2. `F=(50×S0 + 30×S5 + 20×S20)/100`
3. `L=r(대차잔고 5일 증감률;10%,50%) × F/100`
4. `R=(85×F + 15×L)/100`
5. `감점=R/100×max_penalty`, 기본 max penalty는 `10`

당일 공매도 값 S0가 없으면 F와 R은 결측이다. 5/20일 결측은 강한 값으로
재분배하지 않고 해당 고정 지분을 0으로 남긴다. 대차 L은 F가 확인되지 않으면
0이므로 대차만으로 위험을 만들 수 없다. 이 산식은 `short-loan-composite-risk-v2`
로 결정론적이며, 직접 SELL과 직접 BUY 차단은 false다.

수집기는 active common universe 전체에 대해 120일을 요청하고 short/loan 각각
90% 미만이면 발행을 실패시킨다. 다만 공매도 5/20일은 KRX 거래일 검증이 아닌
시간정렬 관측행 평균(최소 4/15행)이고, 대차 5일 변화는 최신 대 여섯 번째 관측행
비교다. 과거 row는 `derived_unverified`여서 PIT 공개시각 검증을 마치지 못했다.
따라서 **산식/방어적 격리는 중간~높음, 입력 시점과 예측력은 낮음**이다.

로컬에는 `cache/anomaly_scoring_latest.json`이 없어 private 감점이 실제로 적용된
현재 스냅샷을 검증할 수 없다. 로컬 public anomaly 파일은 2026-07-29 기준 구 v1,
946 중 889개 short 관측이며 risk-pressure 점수가 없다. 문서에는 AWS 2026-08-02
v2(903/946 short, 946/946 loan)가 기록됐지만, 그 원본 receipt는 이 작업공간에
없어 독립 확인하지 못했다. 이 차이를 해결하기 전에는 사이트의 0점 감점을
“공매도 위험 없음”으로 읽으면 안 된다.

## 4. 장기 연구 점수·포트폴리오

장기 보드는 명시적으로 `longterm_research_only`, `order_enabled=false`,
`autotrade_eligible=false`다. 점수는
`0.60×산업전환 + 0.25×종목회복 + 0.15×유동성/안정성 - anomaly 감점(0~10)`이다.

| 구성 | 기본값·입력 | 현재 판단 |
|---|---|---|
| 산업전환 60% | group_key의 63/126/252바 수익률, 3개월 양전환 breadth, MA120 상회 breadth, 평균 RS. base 52, 가속 +12/둔화 -8, 과열 12개월 감점 | 중간. 그룹 분류와 과거 일봉 의존, 알파는 미검증 |
| 종목회복 25% | 3/6/12개월 수익, MA120 +5, early turn +12, extended -14; 수익 결측 시 RS/gap20/gap60 .35/.35/.30 대체 | 중간 이하. 대체 지표는 원래 수익률과 다른 의미 |
| 유동성/안정 15% | base 72; vol≥1.2 +12, <.7 -12, ATR≤4 +8, ≥9 -18, 20일 거래대금 존재 +4 | 낮음. 현 public artifact에서 ATR·거래대금이 0/946이라 대부분 base 72 |
| 공식 이벤트 | allowlist URL, 일자, 종목/업종 매핑, 180일을 검사 | 현 최종 점수에는 0%로 미합산; context/gate 전용이며 `longterm_research_evidence.json`도 비어 있음 |

포트폴리오 기준은 watch `58`, core `72`, add `68`, hold `55`, trim `48`, exit `40`,
최대 10종목, 종목 10%, 섹터 30%, 리밸런싱 20세션, 최소보유 20세션이다. 점수·섹터·
공매도 위험 때문에 보유종목을 자동 SELL하지 않으며 `HOLD_NO_ADD`로만 바뀐다.
SELL은 price trigger, 보유기간, 소유/가격 재확인이 필요하지만 production trigger
producer가 없어 자동 장기 SELL은 비활성이다.

2026-08-01 로컬 장기 artifact는 946 후보 전체가 `data_check`/`daily_cache_missing`이며
public summary는 score_input_ready 0, watch_only 945, data_check 1이다. 따라서 장기
순위는 지금 매수 근거가 될 수 없다. OOS 1/3/6개월, KOSPI·KRX 섹터 벤치마크,
세금·슬리피지·시가 갭·PIT 구성종목·실제 체결 모두 미확인이다.

## 5. 시장강도·배분·수량·주문 안전 경계

시장강도는
`100 - (시장위험×40 + breadth 약화×30 + context 약화×30)/100`이며 0~100을
제한한다. 0/25/50/75/100에서 target exposure는 `10/15/35/55/70%`, ceiling은
`15/20/45/65/75%`, 단기 share는 `30/35/50/55/60%`, 일 BUY cap은
`.5/1/2/3/4%`, 5일은 `1/2/4/7/10%`, 20일은 `2/4/8/12/16%`다. 사이 값은 선형보간한다.

5세션 EMA, 상향 target 하루 최대 +2.5%p, regime 최소 3세션 보유를 쓰되 위험 악화는
즉시 축소한다. 실제 새 BUY 여력은
`min(정책 일 한도, target÷60일 ramp, target gap, ceiling room)`이고, 보유금액과
미체결 BUY 예약을 먼저 차감한다. target은 BUY/SELL 강제가 아니다.

주문수량은 현금 2% reserve, 제안 비중, stop 폭, 계좌위험, ATR≥3 80% 축소,
RR<2 85% 축소, 동일그룹 65% 축소, 변동성/손실 패널티, 게이트웨이 수량·금액 한도를
차례로 적용한다. 이 계산은 안전용이지 수익성 모델이 아니다.

실제 주문은 여기에 더해 현재 세션 runtime profile consumer marker, 계좌·보유·
미체결 주문, 실시간 가격, idempotency, 권한, reconciliation, BUY pause를 모두
통과해야 한다. 파라미터 적용은 `orders_authorized=false`를 반환하며 주문 권한을
부여하지 않는다. 장기 BUY는 09:01~09:10, double opt-in, 계획 기준가의 103% 이하
현재가 지정가, 공유 일/5/20일 한도를 별도로 요구한다.

안전성 구현은 중간~높음이지만 현 2026-08-03 runtime event에는 14:21
`start_scan_refresh_failed: get_daily_failed:gateway_disconnected`가 남아 있다.
그러므로 당시 세션의 최신 스캔/추천/주문 준비 상태를 이 감사에서 정상이라고
판정하지 않는다.

단기 BUY preflight의 별도 방어 경계에는 실현 일손실 한도, 일 총 거래 20건,
동일그룹 최대 2건(프로필별 상향 가능), 동시 보유≤12, 종목당 일 1회, 연속 stop-loss
3회 차단, 미실현 손실 한도, 스냅샷≤180분, 09:15~15:20, RR≥1.5(런타임 1.3~5),
stop 폭 0.8~12%, `stop < 현재가 < target1`이 있다. SELL은 순위/RS/공매도와 독립해
stop, target1 부분매도, target2 전량, break-even/trailing 순서로만 관리된다. 따라서
공매도 위험이나 추천 순위는 보유종목의 자동 SELL 신호가 아니다.

## 검증 근거와 미확인 항목

### 이번에 통과한 테스트

`.venv`에서 다음 집중 회귀를 실행해 `160 passed`를 확인했다.

```text
.venv\Scripts\python.exe -m pytest tests/test_scoring_parameter_effectiveness.py tests/test_anomaly_scoring_policy.py tests/test_anomaly_snapshot_builder.py tests/test_longterm_parameter_policy.py tests/test_premarket_parameter_policy.py tests/test_strategy_parameter_effectiveness_audit.py tests/test_runtime_parameter_profile.py -q
```

분리 검토에서 단기 점수/RS/진입, 공매도 snapshot·public contract, 장기 score/engine,
allocation/risk contract도 각각 통과했다. 테스트는 파라미터가 실제 소비자까지
전달되고 범위/감점/안전 게이트가 살아 있음을 보여 준다. 제공자 필드의 경제적 의미,
PIT, 비용/슬리피지, 표본외 수익은 증명하지 않는다.

ATR·외국인 매수평균가 변경 뒤에는 표준 True Range/Wilder 평활, 갭 반영,
일봉 정렬, 현재가 비혼입, 매수대금/수량 VWAP, legacy 순매매행 거부,
REST `ka10059`, classic `opt10059`, 출처 버전 전달과 구형 artifact 차단을 포함한
집중 회귀 45건과 public TypeScript 검사를 통과했다.

### 신뢰할 수 없는 주장

- 현재 가중치가 최적이거나 수익 난다는 주장
- 대차잔고 증가가 곧 공매도 증가/하락 예고라는 주장
- 순공매도잔고가 점수에 들어간다는 주장
- 장기 보드의 높은 점수가 매수·주문 권한이라는 주장
- 로컬의 오래된 profile/cache가 오늘 AWS의 준비/주문/체결을 증명한다는 주장

### Windows 수집 경로의 오래된 계약

production Linux 수집 경로 `scripts/run_linux_morning_pipeline.py`는
`daily → scan → anomaly` 순서와 `active_common_universe.json` handoff를 사용해
문서의 exact-membership 계약을 따른다. 반면 Windows fixed-IP fallback
`scripts/run_rest_morning_pipeline.py`는 `daily → anomaly → scan` 순서이며 anomaly에
새 active universe를 넘기지 않는다. 배포 전 품질 게이트가 membership mismatch를
막을 수는 있지만, 수집 시점/PIT 혼선을 남긴다. 이 경로는 운영용 최신 계약으로
신뢰하면 안 되며 Linux와 동일한 handoff로 정렬해야 한다. 이 지적은 로직 감사이며
이번에 수집·배포 동작을 변경하지 않았다.

## 우선순위 권고

1. **표준 ATR 임계값 OOS 검증:** 표준 ATR 산출은 적용됐지만 임계값은 구형 값에서
   그대로 남았다. `close_move_pct_14` shadow와 표준 ATR을 함께 보존해 충분한
   point-in-time 리플레이에서 score/entry/stop/체결후보·비용·낙폭을 비교하고,
   근거 없는 분위수 치환으로 거래 수만 복원하지 않는다.
2. **PIT 데이터 완결성:** 같은 common-universe fingerprint로 일봉·ATR·거래량·
   거래대금·공매도 v2·대차를 immutable snapshot/receipt로 남기고, 결측은 0점이 아닌
   `unknown`으로 표시한다.
3. **알파 검증:** 고정 파라미터와 선택 파라미터를 분리해 1/3/6개월 OOS, KOSPI·섹터
   초과수익, 세금·슬리피지·시가 갭, 표본 수·최대낙폭을 함께 평가한다. 63세션 선택은
   post-selection holdout가 없으므로 연구용으로만 본다.
4. **공매도/대차:** 공식 순공매도잔고 adapter를 PIT/T+2/정정 처리와 함께 추가하기
   전에는 현 제외 상태를 유지한다. 대차/공매도 감점의 유효성도 별도 OOS로 검증한다.
5. **운영 진실성:** 세션별 funnel(스캔→setup→점수/RR→호가→권한→broker submit→fill)을
   남기고, 추천 수나 로컬 attempt가 아닌 broker journal/reconciliation만 실행 증거로
   본다.

rollback_condition: 새 ATR, 가중치, 임계값, 배분 또는 활동량 변경이 계좌 신선도,
실시간 호가, stop/RR, idempotency, reconciliation, BUY pause 중 하나를 우회하거나
그림자/OOS 최대낙폭을 유의하게 악화시키면 해당 변경을 폐기하고 checked-in fallback으로
되돌린다.

memory_or_doc_update: 이 감사는 표준 ATR14와 외국인 기간 총매수 VWAP로 바뀐
산출 의미, 공개 명칭, provenance gate를 기록한다. 주문 권한·브로커·리스크 한도·
프로필은 변경하지 않았지만 새 스캔부터 ATR 소비값은 달라진다.

## 주요 코드·증거 경로

- 가격 특징·외국인 매수평균가: `shared/analysis/price_features.py`,
  `domains/scan/market_data_collector_infra.py`, `domains/scan/analysis_logic_domain.py`
  `domains/market_data/kiwoom_rest_client.py`, `kiwoom_client.py`
- RS/추천/진입: `domains/rs/rs_logic_domain.py`,
  `domains/recommendation/scoring_logic_domain.py`,
  `domains/recommendation/trade_plan_logic_domain.py`,
  `domains/recommendation/recommendation_service_application.py`
- 공매도/대차: `domains/market_data/kiwoom_rest_client.py`,
  `domains/anomaly/rest_snapshot_application.py`, `domains/anomaly/scoring_policy.py`
- 장기/배분/실행: `domains/longterm/scoring_policy.py`,
  `domains/longterm/research_service_application.py`,
  `domains/longterm/engine_service_application.py`,
  `domains/risk/premarket_parameter_policy.py`, `domains/risk/daily_buy_budget_policy.py`,
  `domains/execution/order_logic_domain.py`
- 현재/과거 artifact: `cache/active_trading_parameter_profile.json`,
  `cache/trading_parameter_harness_latest.json`, `cache/longterm_research.json`,
  `cache/public_anomaly_summary.json`, `public-web/public/data/parameter-defaults.json`
