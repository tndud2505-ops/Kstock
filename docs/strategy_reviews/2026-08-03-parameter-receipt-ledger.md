# 파라미터 증거 리시트 장부 — 2026-08-03 재감사

review_date: 2026-08-03 19:50 KST

verdict: `needs_evidence`

## 한 줄 결론

파라미터는 코드대로 계산되고 안전 게이트까지 전달되는 증거는 강하다. 반면
“이 숫자가 미래 수익을 예측한다”는 증거는 대부분 약하거나 반대 방향이다.
현재 믿어도 되는 것은 **계산 계약과 방어 한도**이고, 믿으면 안 되는 것은
**최적 가중치·수익 보장·점수만으로 매수/매도 가능하다는 해석**이다.

상세 산식은
`docs/strategy_reviews/2026-08-03-calculation-logic-reliability-audit.md`에 있고,
이 문서는 각 주장을 뒷받침하는 파일·fingerprint·hash·테스트를 리시트로 고정한다.

## 판정 기준

| 등급 | 판정 |
|---|---|
| A | 정의·코드·소비자·테스트·현재 리시트가 일치함 |
| B | 계산/방어 입력으로는 사용 가능하지만 데이터 시점·완전성 한계가 있음 |
| C | 연구·표시용. 실제 적용 또는 예측력 증거가 부족함 |
| D | 현재 수익 판단·자동승격·실거래 근거로 사용하면 안 됨 |

등급은 두 축으로 읽어야 한다.

- `구현 신뢰도`: 코드가 정의한 대로 계산·전달되는가
- `경제적 신뢰도`: 실제로 미래 수익/낙폭 개선을 증명했는가

## 현재 리시트 목록

### R01 — 원본 파라미터 설정

- 파일: `config/premarket_parameter_policy.json`
- SHA-256:
  `8e71f844768ccb00bd839b11a3ab4d2186c3ebc5393c8f45f07a268377374efa`
- 정규화 config fingerprint:
  `100f1939c404de8fde980ea2bcf9109fc687a6d5e5559757d7f4266d73528fa5`
- 정책: `latest_63_session_best`, 최근 63 완료 세션, 단기 외부 가중치만 탐색,
  post-selection validation 없음
- 판정: 구현 A / 경제성 C

이 파일은 현재 모든 leaf-level 기본값과 탐색 범위의 기계 원본이다. 다만 숫자의
통계적 타당성을 증명하는 파일은 아니다.

### R02 — 공개 기본 파라미터 artifact

- 파일: `public-web/public/data/parameter-defaults.json`
- SHA-256:
  `1cf285962d0f51a329c8c24a7dcd4daaff188e775919d6be9643e018914a2109`
- config fingerprint:
  `100f1939c404de8fde980ea2bcf9109fc687a6d5e5559757d7f4266d73528fa5`
- 상태: `checked_in_fallback_automatically_applied`
- 기본 외부 가중치: `RS 50 / 패턴 35 / 품질 15`
- 검증: exporter의 fingerprint validator 통과
- 판정: 공개 기본값 리시트 A / 수익성 C

R01과 R02의 정규화 fingerprint는 현재 일치한다. 이 artifact는 계좌값·주문 권한을
포함하지 않으며, 브라우저 reset/설명용 기본값이다.

### R03 — 로컬 active runtime profile

- 파일: `cache/active_trading_parameter_profile.json`
- SHA-256:
  `dd68b606266f2ddb5df2422bdc74d752fbc899dde1e193b202f511aa0bd9edbf`
- 세션: `2026-07-31`
- 상태: `fallback_applied`
- profile fingerprint:
  `e3a7bc4d95eebad97dba62d1bcede0ea2341f44c146c198c3010efd69f284c0b`
- 외부 가중치: `50/35/15`
- `evidence_fingerprint`: 비어 있음
- 판정: 과거 fallback 사실 B / 현재 세션 적용 증거 D

이 파일은 parse 가능하지만 오늘의 selected/runtime/consumer parity를 증명하지
않는다. 현재 설정 fingerprint도 과거 profile의 config fingerprint와 다르다.

### R04 — 공개 연구용 3개월 가중치

- 파일: `public-web/public/data/candidate-weight-policy.json`
- SHA-256:
  `6dc4227236c73ba196e7bb6fcb8c14cf164b537b45c3856805074288a6729e79`
- 생성 세션: `2026-08-01`
- 선택 가중치: `RS 65 / 패턴 15 / 품질 20`
- 26개 후보 중 선택
- 기록 성과: 누적 `+3.4588%`, 최대낙폭 `-14.7736%`, 평균 거래
  `-0.4628%`, 승률 `29.73%`, 148건
- `research_only=true`, `live_authority=false`, `promotion_eligible=false`,
  `evidence_status=needs_evidence`
- 결손: point-in-time membership 없음, 수수료·슬리피지 없음,
  공매도 과거행은 `derived_unverified_scored`
- 판정: 연구 리시트 C / 자동승격·수익성 D

누적수익이 양수여도 평균 거래가 음수이고 낙폭이 크며 비용이 빠졌다. 현재 종목군을
과거에 다시 적용한 생존편향이 있어 “65/15/20이 최적”이라는 증거가 아니다.

### R05 — 로컬 공개 scanner snapshot

- 파일: `public-web/public/data/scan-snapshot.json`
- SHA-256:
  `e9ce715f8c53fb025c5b55e4442038d37fccf210d896fcc9ff5b15b991775ad1`
- 스캔: `2026-07-29 16:15 KST`
- 행 수: 946
- membership fingerprint:
  `8717408914d8d3765c8d689c8d950821bb9d2a422eafc708c8e5c266c820022a`
- 적용 표시 가중치: 공개 연구용 `65/15/20`
- production validator 결과: 72시간 한도 초과로 stale 실패
- 판정: 구조 리시트 B / 현재 추천 근거 D

여기의 `65/15/20`은 R04의 공개 연구 표시값이다. R02/R03의 runtime fallback과
같은 권한이 아니다.

### R06 — 로컬 단기 simulation snapshot

- 파일: `public-web/public/data/shortterm-simulation-summary.json`
- SHA-256:
  `835f2d002f5647bd8a4200b4a131be01128e166819cfa22b5f73e90f32ded858`
- 종료일: `2026-07-29`, 현재 공통 946종목을 과거에 재생
- 가중치: `65/15/20`, 최소점수 55
- recommendation lifecycle: 누적 `+2.0926%`, MDD `-5.4956%`, 33건
- plan guard 비교: 누적 `+3.9412%`, MDD `-5.7485%`
- 수수료·슬리피지 미포함, current-core replay, 과거 anomaly 공개시각 미검증
- 판정: 설명용 C / 실전 기대수익 D

### R07 — 로컬 공매도·대차 artifact

- 파일: `public-web/public/data/anomaly-summary.json`
- SHA-256:
  `41546b34fc6fd34a3c9b0570cbf07b89366d00cd8bb74125a94d74bef475854f`
- 기준일: `2026-07-29`, 수집: `2026-07-30`
- 버전: `kiwoom-rest-anomaly-v1`
- 공매도 관측: 889/946
- v2 전수 `risk_pressure` 없음, 순공매도잔고 없음
- 판정: 원시 참고 C / 현재 v2 감점 적용 증거 D

문서에는 AWS 2026-08-02 v2 artifact의 hash
`d4161e8208dd4f2ea85f63d927626bcb83e7c918ab817538fcdaab6d6db65917`
와 903/946 short, 946/946 loan이 기록돼 있다. 하지만 현재 로컬 파일은 다른 구 v1
artifact다. 배포 리시트와 로컬 현재 파일을 같은 것으로 말하면 안 된다.

### R08 — 로컬 장기 연구 snapshot

- 파일: `public-web/public/data/longterm-summary.json`
- SHA-256:
  `7245ee92661d89dec7e0db29ec7d94319c4be7f50559ef71e1450751d9c53114`
- 시점: `2026-08-01 01:43 KST`
- 946개 후보, `watch_only` 945, `data_check` 1
- `research_only=true`, `autotrade_eligible=false`
- ATR 0/946, anomaly 감점 0/946, 20일 평균거래대금 0/946
- 판정: 연구판 구조 B / 종목 순위·매수 근거 D

### R09 — 최근 63세션 선택 후보

- 문서 리시트: `docs/daily_history/2026-08-03.md`,
  `docs/strategy_memory/agent_state.json`
- 후보: `RS 55 / 패턴 15 / 품질 30`
- 130개 모델 거래, 누적 `-52.9218%`, MDD `-66.6604%`
- AWS 배포·주문 없음
- 현재 `cache/`에는 해당 선택값의 active profile 리시트가 없음
- 판정: 선택사실 C / 실전 사용 D

이 결과는 “최근 구간에서 가장 덜 나쁜 조합을 선택할 수 있다”는 코드 동작만
보여 준다. 수익성이나 안정성은 오히려 반증 방향이다.

### R10 — 계산·전달 회귀 테스트

- 실행:
  `tests/test_scoring_parameter_effectiveness.py`,
  `tests/test_anomaly_scoring_policy.py`,
  `tests/test_longterm_parameter_policy.py`,
  `tests/test_premarket_parameter_policy.py`,
  `tests/test_runtime_parameter_profile.py`,
  `tests/test_public_parameter_defaults_contract.py`
- 결과: `134 passed`, 16 deprecation warnings
- 증명: 파라미터 mutation이 점수에 반영됨, 범위/감점/프로필/fail-closed 계약
- 미증명: provider 실제값, PIT, 체결, 비용, 미래 수익
- 판정: 구현 A / 경제성 미해당

### R11 — 현재 정적 bundle 검증

- production validator: scanner age 72시간 한도 초과로 실패
- `--ignore-freshness --audit-all`: candidate-weight policy가 현재 세션용이 아니어서 실패
- 판정: 현재 로컬 bundle은 release-ready 아님

## 파라미터별 원리와 신뢰 판정

| 파라미터군 | 현재 원리·기본값 | 구현 | 경제성 | 최종 판정 |
|---|---|---:|---:|---|
| MA/이격/상승률 | MA5/20/60/120, `gap=(현재/MA-1)×100`, 20일 고저 대비 조정·반등 | A | C | 계산값으로 사용 가능, 상승예측으로 단독 사용 금지 |
| 기울기 | 최근 20/60일 종가 OLS 기울기÷평균종가 | A | C | 추세 설명용 |
| 거래량비 | 최근 5일 평균÷20일 평균 | A | C | 과열/확인 보조. 호가 유동성 대체 불가 |
| 현 `ATR` | 14일 `abs(종가차)` 평균÷평균종가 | A | D | 표준 ATR 아님. 이름과 해석 불신 |
| RS | leader 20일 수익률 gap 70% + 최대 64개 일수익률 상관 30% | A | D | 강한 종목 RS가 아니라 후발주 수렴 가설 |
| 패턴 | slope/gap/pullback/rebound/ATR/volume 가중합, label 보정 | A | D | 체계화된 휴리스틱, 독립 OOS 없음 |
| 품질 | ATR/gap20/gap60/volume 각 25, 관측항목만 재평균 | A | C/D | 결측 항목이 분모에서 빠져 비교 왜곡 가능 |
| 최종 runtime 기본 | `50/35/15 - anomaly penalty` | A | C | 안전한 fallback일 뿐 최적값 아님 |
| 공개 연구 가중치 | `65/15/20` | B | D | 사이트 연구 표시 전용, live 권한 없음 |
| 최근 63세션 후보 | `55/15/30` | B | D | 큰 손실/MDD, 적용 금지 |
| 공매도 창 | 오늘/5/20 관측 `50/30/20`, 10→40%를 0→100 위험으로 변환 | A | C/D | 방어 감점으로만 조건부 사용 |
| 대차 변화 | 5관측일 증감 10→50%, short flow 확인 후 15% 혼합 | A | D | 대차≠공매도. 단독 예측 금지 |
| 순공매도잔고 | collector 없음, `enabled=false` | A | 미수집 | 제외가 맞음 |
| 최대 anomaly 감점 | risk score×10점, 직접 BUY/SELL false | A | C | 최대 10점 방어 차감은 사용 가능 |
| 최소 총점/RR | 총점 55, RR 1.5 | A | D | 휴리스틱 gate. 낮추거나 높일 근거 부족 |
| 활동 상한 | 최대보유 12, 일 8, cycle 4 | A | C | 목표 거래량이 아니라 안전 상한 |
| setup | pullback/breakout/rebound만 BUY 연결 | A | C/D | 구조는 신뢰, setup별 edge는 미검증 |
| CTX | leader32/breadth28/self25/market15 방어 혼합 | A | C/D | WAIT/size brake로만 조건부 신뢰 |
| stop/target | stop 기준, target1=1.5R, target2=2.5R, trailing/break-even | A | C | 보호 계약은 신뢰, 비표준 ATR 영향 상속 |
| 주문수량 | 현금·stop risk·ATR·RR·그룹·setup·일/rolling cap의 최소치 | A | B | 수익모델이 아니라 손실제한 모델 |
| 장기 점수 | 산업60/회복25/유동성15 - anomaly | A | D | 연구 우선순위만, 매수점수 아님 |
| 장기 threshold | watch58/core72/add68/hold55/trim48/exit40 | A | D | 자동 SELL 근거 아님, OOS 없음 |
| 시장강도 | `100-(시장40+breadth30+CTX30)` | A | C | 노출 brake로만 사용 |
| 노출 curve | strength 0/25/50/75/100 → target 10/15/35/55/70%, ceiling 15/20/45/65/75% | A | C | 강제 매수/매도 금지, 보수적 상한으로만 사용 |
| 일·5·20일 BUY cap | .5~4% / 1~10% / 2~16%, 60세션 ramp | A | B/C | 계좌 보호에는 유용, 수익 최적화 증거 없음 |
| 주문 권한 | profile 적용과 분리, account/quote/idempotency/reconciliation 필수 | A | 안전계약 A | 반드시 유지 |

## 왜 이런 숫자가 만들어졌는가

확인된 직접 출처는 세 종류다.

1. **시장 원자료**: Kiwoom 일봉·공매도·대차 응답과 공통 유니버스
2. **체계화된 휴리스틱**: MA 창, ATR 범위, 패턴 보정, RR, CTX, 장기 threshold,
   배분 curve를 사람이 체크인한 설정
3. **제한된 replay 선택**: 공개 3개월 연구용 `65/15/20`, 최근 63세션 후보
   `55/15/30`

ATR/RS/패턴/threshold 숫자가 특정 논문, 공식 통계, 독립 holdout에서 직접
도출됐다는 provenance는 찾지 못했다. 장기 모멘텀·업종 모멘텀 관련 논문은
방법론 참고일 뿐 현재 숫자의 직접 근거가 아니며 주문 트리거도 아니다.

## 최종 사용 규칙

- **믿어도 됨**: 산식, 파라미터 전달, 최대 감점, 수량·예산·주문 fail-closed gate
- **조건부 사용**: MA/gap/volume/공매도·대차/CTX를 설명·위험 차감에 사용
- **연구 전용**: 공개 `65/15/20`, 장기 점수·rank, simulation 수익률
- **믿으면 안 됨**: 현 ATR을 표준 ATR로 해석, 대차=공매도, 점수=주문,
  `55/15/30` 또는 `65/15/20`을 검증된 최적값으로 해석

## 다음 증거가 있어야 등급을 올릴 수 있다

1. 매 세션 exact membership의 immutable PIT snapshot과 source receipt
2. 표준 True Range ATR과 현 close-to-close 값의 병렬 shadow 결과
3. 고정한 파라미터로 수수료·슬리피지·시가 갭을 포함한 독립 OOS
4. KOSPI/업종 benchmark 초과수익, 표본 수, MDD, setup별 성과
5. selected profile → runtime profile → consumer marker의 동일 fingerprint
6. candidate → setup → score/RR → quote → authorizer → broker submit → fill 전 구간 리시트

rollback_condition: 새 파라미터가 계좌/호가/stop/RR/idempotency/reconciliation
게이트를 우회하거나, shadow/OOS 낙폭을 악화시키면 즉시 checked-in fallback으로
되돌리고 live 적용을 금지한다.

memory_or_doc_update: 리시트 장부만 추가했다. 주문·리스크·브로커·런타임
파라미터는 변경하지 않았다.
