# 장기 산업 전환 초기 + AI 리서치 전략 v1 리뷰 문서

작성일: 2026-05-24  
상태: 리뷰용 초안  
범위: 장기 리서치 보드 전용, 실주문/자동매매 미연결

## 1. 한 줄 정의

이 전략은 "계속 오른 종목을 바로 사는 전략"이 아니다.

정확한 정의는 다음과 같다.

> 이미 많이 오른 종목을 추격하는 것이 아니라, 12개월은 약했거나 중립이지만 3/6개월 개선이 시작된 산업을 먼저 찾고, 그 안에서 회복 초입 후보와 공식 근거를 분리해 몇 달간 paper 검증으로 실제 유효성을 확인하는 전략.

## 2. 하지 않는 것

- 오늘 강한 종목을 바로 매수하지 않는다.
- 12개월 수익률이 이미 높은 종목을 자동으로 상위 후보로 올리지 않는다.
- 뉴스 제목이나 정치 테마만으로 장투 점수를 올리지 않는다.
- 6개월 데이터밖에 없는데 12개월 추세라고 말하지 않는다.
- 장투 후보를 기존 단기 추천/오토트레이드 후보와 섞지 않는다.
- Gateway, 계좌, 주문, 리스크, 자동매매 로직에 연결하지 않는다.

## 3. 왜 산업군을 먼저 보는가

장기 투자에서는 개별 종목이 오른 이유보다 먼저 **산업의 국면이 바뀌는지**가 중요하다.

같은 1년 +40% 종목이라도 의미가 완전히 다르다.

| 상황 | 해석 | 처리 |
|---|---|---|
| 종목도 강하고 산업군도 강함 | 이미 추세가 진행됐을 수 있음 | 보유/관찰 또는 추격 위험 검토 |
| 종목만 강하고 산업군은 약함 | 일회성 테마, 개별 뉴스, 과열 가능성 | 리스크 검토 |
| 산업군은 약했는데 3/6개월 회복 | 전환 초기 후보일 수 있음 | 핵심 paper 검토 |
| 산업군은 강한데 종목만 약함 | 업종 내 낙오 또는 회복 후보 | 공식 근거와 낙오 사유 확인 |
| 시장 전체가 강해서 대부분 올랐음 | 종목 고유 강도가 아닐 수 있음 | KOSPI/업종 대비 초과수익 확인 |

산업군 분석의 목적은 "계속 오른 종목을 찾는 것"이 아니라, **돈의 이동 방향이 막 시작되는 산업을 찾고, 이미 너무 오른 산업은 추격 위험으로 낮추는 것**이다.

## 4. 필요한 데이터

### 4.1 필수 가격 데이터

| 항목 | 최소 조건 | 부족할 때 처리 |
|---|---:|---|
| 3개월 추세 | 약 63거래일 이상 | 단기 데이터 부족 |
| 6개월 추세 | 약 126거래일 이상 | 중기 데이터 부족 |
| 12개월 추세 | 약 252거래일 이상 | 장투 판정 금지, `12개월 데이터 부족` |

현재 시스템이 6개월치 데이터만 가지고 있다면 12개월 수익률, 12개월 상대강도, 12개월 추세 지속성은 계산하면 안 된다. 이 경우 후보는 "장투 확정 후보"가 아니라 "중기 관찰 후보" 또는 "데이터 보강 필요"로 표시한다.

### 4.2 비교 기준

- 개별 종목 수익률
- KOSPI 또는 KOSDAQ 대비 초과수익
- 같은 산업군 평균 대비 초과수익
- 산업군 자체의 KOSPI 대비 초과수익
- 산업군 내부 상승 종목 비율
- 장기 이동평균 위 종목 비율
- 거래대금과 유동성
- 변동성, 최대 낙폭, 최근 3개월 꺾임

## 5. 평가 구조

장투 핵심 점수는 100점 만점으로 두되, 점수는 매수 신호가 아니라 월간 리뷰 우선순위다.

| 구성 요소 | 비중 | 의미 |
|---|---:|---|
| 산업 전환 초기 | 40% | 12개월 과열이 아니라 3/6개월 회복과 breadth 개선이 시작됐는가 |
| 종목 회복 품질 | 25% | 종목이 업종 회복을 따라오되 과열 추격 상태는 아닌가 |
| 리스크/유동성 | 15% | 거래대금, 변동성, 낙폭, 과열, 집중 위험 |
| 공식 이벤트 | 10% | DART, KIND, KRX, 정부/기관 자료처럼 공식 근거가 있는가 |
| 분류 품질 | 10% | 산업 분류가 수동 taxonomy 또는 검증된 group key로 신뢰 가능한가 |

뉴스, AI 요약, 정치 테마, 커뮤니티 루머는 핵심 점수에 직접 반영하지 않는다. 이들은 `watch_reason`, `theme_risk`, `research_note`로만 표시한다.

## 6. 세부 평가 항목

### 6.1 산업 전환 초기 점수

산업군별로 다음을 본다.

| 항목 | 좋은 상태 | 나쁜 상태 |
|---|---|---|
| 12개월 산업 수익률 - KOSPI 수익률 | 약함/중립에서 회복 여지 있음 | 이미 과열 또는 데이터 부족 |
| 5거래일/1개월 산업 수익률 - KOSPI 수익률 | 약세 산업에서 먼저 회복 신호가 생김 | 단기 반등만 있고 확산 지표가 없음 |
| 6개월 산업 수익률 - KOSPI 수익률 | 개선 시작 또는 회복 확인 | 12개월은 강한데 6개월이 꺾임 |
| 3개월 산업 수익률 - KOSPI 수익률 | 6개월보다 먼저 개선 | 급격한 음전환 |
| 산업 내부 상승 종목 비율 | 바닥권에서 넓게 개선 | 한두 종목만 상승 |
| 장기 MA 위 종목 비율 | 점진적으로 회복 | 업종 리더만 남고 대부분 이탈 |
| 거래대금 변화 | 업종 전체 거래대금 증가 | 일시적 급등 후 감소 |

현재 코드의 `cycle_phase` 의미:

| 값 | 의미 | 처리 |
|---|---|---|
| `early_turn` | 12개월/6개월은 아직 약하거나 미확인인데 5D·1M 또는 3개월이 먼저 살아남 | 핵심 paper 검토 |
| `confirmed_recovery` | 3개월과 6개월 회복이 같이 확인됨 | 관찰, 과열 점검 |
| `extended_momentum` | 12개월 강세가 길게 진행됨 | 추격 위험 플래그 |
| `rollover` | 12개월은 좋아 보이나 3개월이 꺾임 | 리스크 검토 |
| `laggard` | 12개월 약세와 단기 약세가 지속됨 | 후순위 |
| `data_insufficient` | 기간 데이터 부족 | 데이터 보강 |

### 6.2 종목 장기 추세 점수

종목별로 다음을 본다.

| 항목 | 좋은 상태 | 경고 상태 |
|---|---|---|
| 종목 12개월 수익률 - KOSPI | 시장 대비 강함 | 시장과 비슷하거나 약함 |
| 종목 12개월 수익률 - 산업군 | 업종 내 리더 | 업종 평균보다 약함 |
| 3/6/12개월 배열 | 장기 강세, 단기 꺾임 없음 | 12개월은 강한데 3개월이 음전환 |
| 장기 이동평균 | MA120/MA200 위 | 장기선 이탈 |
| 변동성 | 통제 가능 | 급등락 큼 |
| 최대 낙폭 | 낮거나 회복 중 | 큰 낙폭 반복 |

### 6.3 공식 근거 점수

점수에 들어갈 수 있는 근거는 엄격하게 제한한다.

`score_input_ready=true` 조건:

- 공식/준공식 출처 URL이어야 한다.
- 발행일이 있어야 한다.
- 영향을 받는 산업군 또는 종목 코드가 연결되어야 한다.
- 180일 이상 지난 이벤트는 새 후속 근거가 없으면 점수 반영에서 제외한다.

허용 출처 예:

- KRX
- KIND
- DART/OpenDART
- 금융위원회, 금감원, 한국은행, 정부부처

뉴스만 있는 경우:

- 후보 설명에는 표시 가능
- 점수 반영 금지
- 자동주문 연결 금지

정치/정책 테마:

| 분류 | 의미 | 점수 반영 | 주문 연결 |
|---|---|---:|---:|
| `verified_policy` | 공식 정책 자료가 있고 산업/종목 연결 가능 | 제한적 가능 | 금지 |
| `news_theme` | 주요 언론 중심의 테마 | 금지 | 금지 |
| `rumor_theme` | 루머, 커뮤니티, 미확인 인맥 테마 | 금지 | 금지 |

## 7. 후보 분류

| 분류 | 조건 | 사용자 행동 |
|---|---|---|
| `core_review` | 12개월 데이터 충분, 산업 전환 초기 또는 회복 확인, 과열 낮음, 공식 근거 있음 | 월간 paper 후보 |
| `watch_review` | 회복 방향은 좋지만 일부 근거나 데이터가 부족 | 관찰 |
| `risk_review` | 과열, 큰 낙폭, 최근 3개월 꺾임, 테마 쏠림 | 매수 검토 금지, 리스크 확인 |
| `data_check` | 12개월 데이터, 벤치마크, 공식 근거 매핑 부족 | 데이터 보강 |
| `low_priority` | 시장/업종 대비 약함 | 후순위 |

## 8. 매수 개념

이 전략은 "계속 오르는 것을 사는 것"이 아니다.

실제 매수 후보로 넘어가려면 최소한 다음 순서가 필요하다.

1. 산업군이 약세/중립에서 회복 초입으로 바뀐다.
2. 종목이 업종 회복을 따라오되 이미 과열 추격 상태가 아니다.
3. 12개월 데이터가 충분하다.
4. 최근 3개월 추세가 무너지지 않았다.
5. 공식 근거가 있거나 최소한 근거 부족이 명확히 표시된다.
6. 변동성, 낙폭, 거래대금이 감당 가능하다.
7. 몇 달간 paper outcome에서 KOSPI 또는 업종 벤치마크를 이긴다.
8. 그 다음에야 별도 승인으로 실전 리밸런싱 규칙을 논의한다.

즉, 지금 v1의 결론은 "매수"가 아니라 다음 중 하나다.

- paper 관찰
- 월간 기준 저장
- 데이터 보강
- 리스크 검토
- 보류

## 9. 예시 시나리오

아래 예시는 실제 추천이 아니라 리뷰용 가상 사례다.

### 예시 1. 전환 초기 산업 + 회복 후보

| 항목 | 값 |
|---|---:|
| KOSPI 12개월 | +8% |
| 전력기기 산업군 12개월 | -6% |
| 전력기기 산업군 6개월 | +4% |
| 전력기기 산업군 3개월 | +9% |
| 후보 A 12개월 | -3% |
| 후보 A 6개월 | +8% |
| 후보 A 3개월 | +11% |
| 산업 내부 상승 종목 비율 | 31% → 58% |
| 공식 근거 | 수주 공시, 정부 전력망 투자 자료 |
| 리스크 | 최근 급등 과열 낮음, 거래대금 개선 |

판단:

- 12개월 숫자만 보면 아직 화려하지 않다.
- 하지만 3/6개월 회복과 breadth 개선이 같이 나온다.
- 공식 근거가 있다.
- `early_turn` 또는 `confirmed_recovery` 후보로 `core_review` 가능.
- 단, 바로 매수하지 않고 월간 paper 후보로 저장한다.

### 예시 1-2. 이미 너무 강한 산업

| 항목 | 값 |
|---|---:|
| 반도체 산업군 12개월 | +68% |
| 반도체 산업군 3개월 | +22% |
| 후보 A 12개월 | +110% |
| 후보 A 3개월 | +35% |

판단:

- 좋아 보이지만 이 전략의 메인 타깃은 아니다.
- `extended_momentum_chase_risk`를 붙이고 추격 위험을 먼저 본다.
- 단기 전략과 겹치므로 장투 신규 매수 후보가 아니라 보유/관찰 쪽이다.

### 예시 2. 종목만 강하고 산업군은 약함

| 항목 | 값 |
|---|---:|
| KOSPI 12개월 | +8% |
| 바이오 산업군 12개월 | -6% |
| 후보 B 12개월 | +45% |
| 후보 B 3개월 | +38% |
| 산업 내부 상승 종목 비율 | 22% |
| 공식 근거 | 없음, 뉴스 중심 |
| 리스크 | 단기 급등, 테마 쏠림 |

판단:

- 종목은 강하지만 산업군 전체가 약하다.
- 한 종목 또는 일부 테마만 움직인 상태일 수 있다.
- 뉴스만 있으면 점수 반영 금지.
- `risk_review` 또는 `watch_review`.
- 장투 핵심 후보로 올리면 안 된다.

### 예시 3. 산업군은 강하지만 종목이 낙오

| 항목 | 값 |
|---|---:|
| KOSPI 12개월 | +8% |
| 조선 산업군 12개월 | +31% |
| 후보 C 12개월 | +5% |
| 후보 C 업종 대비 | -26%p |
| 산업 내부 상승 종목 비율 | 61% |
| 공식 근거 | 수주 감소 공시 |

판단:

- 산업은 좋지만 후보 C는 업종 내 약자다.
- 싸 보인다는 이유만으로 사면 안 된다.
- 낙오 이유가 해소되는 공식 근거가 생기기 전까지 `low_priority`.

### 예시 4. 6개월 데이터만 있는 경우

| 항목 | 값 |
|---|---:|
| 보유 가격 데이터 | 130거래일 |
| 6개월 수익률 | 계산 가능 |
| 12개월 수익률 | 계산 불가 |
| 화면 표시 | `12개월 데이터 부족` |
| 후보 분류 | `data_check` 또는 중기 관찰 |

판단:

- 12개월 로테이션 전략이라고 부르면 안 된다.
- "6개월 중기 흐름은 좋다"까지만 말할 수 있다.
- 장투 핵심 점수는 제한하거나 신뢰도를 낮춘다.

### 예시 5. 정치 테마주

| 항목 | 값 |
|---|---|
| 후보 D | 특정 정치인 관련 테마로 급등 |
| 공식 정책 자료 | 없음 |
| 뉴스 | 다수 |
| DART/KIND | 사업 관련 직접 공시 없음 |
| 거래대금 | 급증 |

판단:

- `rumor_theme` 또는 `news_theme`.
- 장투 점수 반영 금지.
- 주문 연결 금지.
- 정치/정책 고위험 탭에서만 별도 감시.

### 예시 6. 12개월은 강하지만 3개월이 꺾인 경우

| 항목 | 값 |
|---|---:|
| 후보 E 12개월 | +70% |
| 후보 E 6개월 | +18% |
| 후보 E 3개월 | -12% |
| 최대 낙폭 | -28% |

판단:

- 12개월 숫자만 보면 좋아 보인다.
- 하지만 최근 3개월이 음전환했고 낙폭이 크다.
- `trend_rollover_3m` 리스크 플래그.
- `risk_review`로 내려야 한다.

### 예시 7. 산업군 상승이 너무 좁은 경우

| 항목 | 값 |
|---|---:|
| 산업군 12개월 | +25% |
| 산업 내 상승 종목 비율 | 18% |
| 상위 2개 종목 기여도 | 매우 큼 |

판단:

- 산업군 지수는 좋아도 breadth가 나쁘다.
- 업종 전체 로테이션이 아니라 대형주 집중일 수 있다.
- 리더 종목은 관찰하되 산업 전체 점수는 낮춘다.

### 예시 8. 좋은 후보가 한 산업에 몰린 경우

| 항목 | 값 |
|---|---:|
| 상위 10개 후보 중 반도체 | 7개 |
| 다른 산업 후보 | 3개 |
| 종목별 점수 | 대부분 높음 |

판단:

- 개별 점수는 높아도 포트폴리오 집중 위험이 크다.
- 월간 검증 탭에서 `sector_concentration` 경고.
- paper 시나리오에서는 산업 비중 상한을 둔다.

## 10. 월간 paper 검증 방식

장투 전략은 최소 몇 달 검증해야 한다.

매월 같은 날짜에 다음을 저장한다.

- 후보 목록
- 산업군 점수
- 후보 점수
- 공식 근거 상태
- 데이터 부족 상태
- 벤치마크 준비 상태
- 리스크 플래그

그 뒤 1/3/6개월 뒤에 평가한다.

| 검증 항목 | 기준 |
|---|---|
| 절대수익률 | 후보가 올랐는가 |
| KOSPI 대비 초과수익 | 시장보다 나았는가 |
| 업종 벤치마크 대비 초과수익 | 같은 산업을 이겼는가 |
| hit rate | 후보 중 몇 개가 플러스였는가 |
| best/worst | 한두 종목 운빨인지 확인 |
| 회전율 | 후보가 너무 자주 바뀌는가 |
| 비용 스트레스 | 세금, 슬리피지, 스프레드 고려 후에도 의미가 있는가 |

최소 기준:

- 1개월: KOSPI 또는 업종 벤치마크 대비 +0.5%p 이상
- 3개월: +1.5%p 이상
- 6개월: +3.0%p 이상

이 기준을 넘지 못하면 "올랐다"가 아니라 "벤치마크 대비 검증 실패"로 본다.

## 10.1 종목 수와 산업 분류 정책

현재 로컬 감사 결과:

| 항목 | 값 |
|---|---:|
| 현재 장투/스캔 universe | 1,142개 |
| 현재 `group_key` 보유 | 1,142개 |
| 현재 `sub_industry` | 1,142개 모두 null |
| 업종명 기반 보정 필요 | 36개 |
| 현재 universe 12개월 일봉 준비 | 1,135 / 1,142개, 99.39% |
| 현재 universe 일봉 미준비 | 7개, 6개는 12개월 부족, 1개는 캐시 없음 |
| `cache/all_stocks.json` 원시 종목 수 | 4,243개 |
| 상품 필터 후 보통주 유사 후보 | 약 2,535개 |
| 추가 보통주 후보 | 약 1,395개 |
| 추가 후보 12개월 일봉 준비 | 0 / 1,395개 |
| 추가 후보 일봉 준비 큐 | 1,395개 대기, 200개 단위 7회 |
| 첫 200개 KIND/수동 taxonomy 준비 | 180개 준비, 20개 추가 검토 |
| 첫 200개 다음 행동 | 180개 일봉 준비, 20개 taxonomy 검토 후 일봉 준비 |

판단:

- 3,000개로 무작정 늘리면 안 된다.
- 원시 4,243개에는 ETF/ETN/레버리지/인버스/채권형/스팩/우선주/리츠가 섞여 있다.
- 장투 산업 분석은 우선 보통주 중심 약 2,500개 수준까지 단계 확장하는 것이 맞다.
- 확장 전에는 12개월 daily cache, 산업 taxonomy, KOSPI/업종 benchmark cache가 같이 준비되어야 한다.
- 현재 1,142개 universe는 12개월 일봉 준비율이 높지만, 추가 후보 1,395개는 아직 daily cache가 없어 바로 점수화하면 안 된다.
- 추가 후보는 `daily_cache_backfill_plan`에 준비 대기 큐로 남기며, 12개월 일봉이 준비되기 전까지 `score_blocked_until_ready=true`로 점수화를 차단한다.
- `--include-kind` export는 공개 KIND 상장법인 표를 읽어 첫 배치 업종을 보강한다. 그래도 taxonomy에 없는 `other`성 분류는 준비 완료로 보지 않고 별도 검토 CSV로 남긴다.
- export JSON/CSV는 `readiness_status`, `next_action`, `blocker_counts`를 같이 남겨서 "일봉만 준비하면 되는 종목"과 "산업 taxonomy를 먼저 검토해야 하는 종목"을 분리한다.
- audit/export payload는 `schema_version=1`로 고정하고, export는 기본적으로 `output/` 밖에 쓰지 않는다. 테스트나 별도 작업에서만 명시 플래그로 외부 출력을 허용한다.
- 데이터 부족 또는 산업 분류 미확인 후보는 `score_blocked=true`, `rank_eligible=false`로 두고 검토 점수를 39.9 이하로 제한한다. 따라서 장투 보드에 들어오더라도 "검토 가능 상위" 후보로 표시하지 않는다.
- 월간 `검토 기록 저장`은 `outcome_ready_candidates_only` 정책을 사용한다. `data_check`, `score_blocked`, `rank_eligible=false` 후보는 저장 시 제외 개수와 이유만 남기고 1/3/6개월 forward outcome 표본에는 넣지 않는다.
- Kiwoom API의 `sub_industry=null` 문제는 `config/longterm_industry_taxonomy.json`의 수동 taxonomy로 보완하되, 애매한 종목은 `data_check`로 남겨야 한다.
- `group_key`가 있어도 틀릴 수 있다. 예를 들어 자동차 제조업이 `shipbuilding`으로 들어가거나 보험업이 `auto`로 들어가는 경우는 한국어 `industry` 키워드 보정으로 바로잡는다.

실무 순서:

1. `scripts/audit_longterm_universe.py`로 현재 universe와 전체 상장 목록을 감사한다.
2. ETF/ETN/SPAC/우선주/리츠를 제외한 보통주 후보만 확장 후보로 본다.
3. 현재 universe의 12개월 일봉 미준비 종목 7개를 `data_check`로 유지하고, 추가 후보는 daily cache가 생기기 전까지 장투 점수에 넣지 않는다.
4. 추가 후보 일봉은 200개 단위 준비 큐로 나누고, `scripts/export_longterm_daily_backfill_batch.py --include-kind`로 첫 배치 JSON/CSV와 taxonomy 리뷰 CSV를 내보낸 뒤 `next_action` 기준으로 180개 일봉 준비와 20개 taxonomy 검토를 분리한다.
5. 현재 31개 `group_key`는 taxonomy alias로 100% 커버한다.
6. 잘못 묶인 대형 종목은 `code_overrides`로 하나씩 교정한다.
7. 수동 교정 근거는 DART 사업보고서, KRX 업종, KIND/공식 자료를 우선한다.
8. 분류가 없거나 의심스러운 종목은 점수를 높이지 않고 `industry_classification_missing` 또는 `data_check`로 둔다.
9. AI/Codex 리서치 payload는 잘못된 confidence나 문자열 code 입력이 들어와도 안전하게 정규화하고, malformed 입력 때문에 refresh가 500으로 실패하지 않게 한다.

## 10.2 AI/Codex 리서치 파일 입력 정책

AI 검색 결과는 말로 된 요약 그대로 점수에 넣지 않는다. 아래 파일에 구조화된 evidence로 들어온 경우에만 장투 보드가 읽는다.

파일:

- `config/longterm_research_evidence.json`

필수 필드:

- `claim`
- `source_url`
- `source_tier`
- `published_at`
- `affected_sector` 또는 `affected_codes`
- `confidence`
- `score_eligible`

점수 반영 조건:

- 출처 URL이 KRX/KIND/DART/정부/기관 등 allowlist에 있어야 한다.
- 발행일이 있어야 한다.
- 산업군 또는 종목 코드 매핑이 있어야 한다.
- 180일을 넘긴 이벤트는 새 후속 근거 없이는 점수에서 제외한다.

뉴스/정치/루머:

- 파일에 넣을 수는 있지만 watch context로만 남는다.
- 장투 핵심 점수에는 직접 반영하지 않는다.
- 주문/자동매매와 연결하지 않는다.

## 11. UI 요구사항

장투 보드는 기존 단타/오토트레이드와 분리된 화면이어야 한다.

필요 탭:

| 탭 | 목적 |
|---|---|
| 산업군 분석 | 3/6/12개월 산업 상대강도, breadth, 거래대금, MA 위 종목 비율 |
| 장투 후보 | 산업 점수, 종목 추세, 리스크, 데이터 품질, 공식 근거 상태 |
| 분류/유니버스 | 현재 universe, 전체 상장 목록 필터, 보통주 후보 수, taxonomy 누락 |
| AI/뉴스 근거팩 | 공식 근거, 뉴스 요약, 차단된 근거 이유 |
| 정치/정책 테마 | verified_policy/news_theme/rumor_theme 분리 |
| 월간 검증 | concentration, data quality, benchmark readiness, warning |
| 성과 추적 | 저장한 후보의 1/3/6개월 forward outcome |
| paper 시나리오 | 비중 가정, 비용 스트레스, 보류/관찰 verdict |

중요한 UI 문구:

- `매수 점수` 금지
- `장투 리뷰 점수` 사용
- `추천`보다 `후보` 또는 `검토` 사용
- 12개월 데이터가 없으면 반드시 `12개월 데이터 부족` 표시
- 뉴스/정치 테마는 `점수 미반영` 표시
- 모든 시나리오는 `paper-only` 표시

## 12. 리뷰어에게 받을 질문

리뷰어는 아래 질문에 답해야 한다.

### 전략 관점

- 이 전략은 alpha 후보인가, 단순한 보기 좋은 정렬인가?
- 산업군 momentum이 한국 시장에서도 충분히 유지되는가?
- 최근 3개월 꺾임을 얼마나 강하게 벌점 처리해야 하는가?
- 과열을 피하려면 수익률 상한, 변동성, drawdown 중 무엇이 더 중요한가?

### 데이터 관점

- 12개월 데이터가 없는 종목은 점수 상한을 둘 것인가, 후보에서 제외할 것인가?
- 산업군 분류는 KRX 업종, 자체 테마, 사용자 태그 중 무엇을 기준으로 할 것인가?
- 상장폐지/거래정지/신규상장 survivorship bias를 어떻게 줄일 것인가?
- KOSPI와 업종 벤치마크 캐시가 없을 때 결과를 어떻게 표시할 것인가?

### 리스크 관점

- 한 산업군에 후보가 몰릴 때 최대 비중을 어떻게 둘 것인가?
- 정치 테마를 완전히 제외할 것인가, 고위험 감시로만 둘 것인가?
- 거래대금이 작지만 점수가 높은 종목을 어떻게 처리할 것인가?
- 시장 전체 하락장에서는 이 전략을 현금 비중 증가 신호로 쓸 수 있는가?

### 실행 관점

- v1 paper 검증 기간을 3개월로 할 것인가, 6개월로 할 것인가?
- paper 검증 통과 후에도 실주문 연결은 별도 프로젝트로 분리할 것인가?
- 월 1회 리밸런싱과 분기 1회 리밸런싱 중 무엇이 현실적인가?
- 세금, 슬리피지, 스프레드 비용 가정을 얼마로 둘 것인가?

## 13. 실패 조건

다음 중 하나라도 발생하면 전략을 실전 후보로 올리지 않는다.

- 후보가 KOSPI는 이겼지만 업종 벤치마크를 못 이긴다.
- 후보가 올랐지만 hit rate가 낮고 한 종목에만 의존한다.
- 12개월 데이터가 부족한데 장투 후보로 표시된다.
- 뉴스/정치 테마가 점수에 섞인다.
- 후보 회전율이 너무 높아 장투가 아니라 단타 리스트처럼 변한다.
- 비용 스트레스 후 초과수익이 사라진다.
- 고득점 후보가 특정 산업군에 과도하게 몰린다.

## 14. 현재 프로젝트 적용 원칙

현재 KIWOM에서는 이 전략을 다음처럼 유지한다.

- `domains/longterm` 독립 도메인
- `/api/longterm/*` 독립 API
- `/longterm` 독립 UI
- 기존 단기 추천/오토트레이드 후보와 분리
- 실주문, Gateway, 계좌, 리스크, 자동매매 미연결
- 월간 paper review와 forward outcome이 쌓이기 전에는 실전 전환 금지

## 15. 리뷰 결론 초안

verdict: `needs_evidence`

confirmed_from_code:

- 장투 보드는 독립 research-only lane으로 설계되어야 한다.
- 후보는 `order_enabled=false`, `autotrade_eligible=false`를 유지해야 한다.

confirmed_from_docs:

- 기존 프로젝트 정책은 장투 리서치를 단타/자동매매와 분리하도록 요구한다.
- 공식 출처만 점수 입력으로 허용하고 뉴스/정치 테마는 watch-only로 둔다.

not_confirmed:

- 한국 시장에서 이 조합이 실제 초과수익을 내는지.
- 6개월 데이터만으로 장투 판단이 가능한지.
- 세금/슬리피지/리밸런싱 비용 후에도 edge가 남는지.

failure_modes:

- 강한 종목 추격매수로 변질.
- 12개월 데이터 부족을 숨김.
- 뉴스/정치 테마가 점수에 섞임.
- 특정 산업군 집중 위험을 무시.
- paper 성과가 부족한데 실전 연결을 서두름.

required_verification:

- 최소 3~6개월 monthly paper outcome.
- KOSPI 및 업종 벤치마크 대비 초과수익.
- hit rate, worst case, drawdown, turnover, 비용 스트레스.
- 데이터 부족/공식 근거 부족 표시가 UI에 항상 노출되는지 확인.

recommended_next_action:

- 12개월 daily cache 준비.
- 산업군 benchmark cache 준비.
- 매월 같은 날짜에 후보 baseline 저장.
- 3개월 뒤 첫 forward outcome review.
- 그 전까지는 관찰/리서치 전용으로 유지.

## 16. 참고 자료

방법론 참고 자료는 전략 구조를 설계하는 근거일 뿐, 개별 종목 매수 근거가 아니다.

- Moskowitz and Grinblatt, "Do Industries Explain Momentum?", Journal of Finance, 1999. https://ideas.repec.org/a/bla/jfinan/v54y1999i4p1249-1290.html
- Jegadeesh and Titman, "Returns to Buying Winners and Selling Losers", Journal of Finance, 1993. https://docslib.org/doc/4860204/jegadeesh-and-titman-1993
- Moskowitz, Ooi, and Pedersen, "Time Series Momentum", Journal of Financial Economics, 2012. https://w4.stern.nyu.edu/facdir/lpederse/papers/TimeSeriesMomentum.pdf
- Daniel and Moskowitz, "Momentum Crashes", NBER working paper. https://www.nber.org/system/files/working_papers/w20439/w20439.pdf
- Kang, Ryu, and Webb, "Momentum and reversal effects in the Korean stock market", Investment Analysts Journal, 2025. https://www.nisc.co.za/products/abstracts/38749/journals/momentum-and-reversal-effects-in-the-korean-stock-market
- KRX Data Marketplace. https://data.krx.co.kr/contents/MDC/MAIN/main/index.cmd
- Financial Services Commission KRX Listed Stock Information OpenAPI. https://www.data.go.kr/en/data/15094775/openapi.do
- KIND. https://kind.krx.co.kr/main.do?method=loadInitPage
- OpenDART. https://opendart.fss.or.kr/
- Financial Services Commission. https://www.fsc.go.kr/

## 17. Paper Validation Gate Update

The live-review path is now explicitly staged:

- Stage 1: prepare taxonomy and 12-month daily cache. Data-check rows are
  blocked from ranking and from paper outcome baselines.
- Stage 2: save monthly review baselines using the same candidate rules.
- Stage 3: wait for 1/3/6 month forward outcomes, with the 3-month gate used as
  the first practical checkpoint.
- Stage 4: only if at least 3 monthly baselines, 3 outcome-ready baselines with
  5+ eligible candidates, and 3 available 3-month outcomes exist can the system
  show `paper_review_candidate`.

Important boundary:

- `paper_review_candidate` is not live approval.
- The gate output remains `paper_only=true`, `order_enabled=false`,
  `autotrade_eligible=false`, and `live_trading_approved=false`.
- A separate human review, risk model, sizing policy, order design, and
  rollback plan are required before any future live-trading discussion.
