# 자동매매 전략 및 추천전략 현행 구현 리뷰

Date: `2026-05-15`
Status: `code-reviewed / document-updated`
Purpose: 현재 코드 기준으로 매매전략, 추천전략, 자동매매 실행전략, 실전 운용성, 문서-코드 일치 여부를 다시 정리한다.

## 0. 이번 문서의 결론

- 현재 시스템은 "추천 엔진"과 "자동매매 실행 엔진"이 분리된 구조다.
- 추천전략 자체는 꽤 구조화되어 있다. `RS + 패턴 + 품질` 점수화, `pullback / breakout / rebound` 셋업 분류, 손절/익절/비중 산정까지 연결된다.
- 실전성은 경로별 차이가 크다.
- `platform/api/web_shell_service.py` 기반 경로는 실전 운영에 가까워졌지만, 수익성이 검증됐다고 말할 근거는 아직 부족하다.
- `app/bootstrap/main_window.py` 기반 데스크톱 경로는 여전히 실전 자동매매 엔진으로 보기 어렵다.
- 기존 문서에서 특히 수정이 필요한 포인트는 아래 4개다.
- `warning_text`는 더 이상 자동매매 후보의 직접 차단 기준이 아니다.
- 스냅샷 신선도 기준은 하나가 아니라 `15분 운영 경고`, `180분 매수 프리플라이트`, `180분 real 시작 전 스캔 freshness`로 나뉜다.
- Web Shell real 모드는 live price를 실제로 요구한다.
- 데스크톱 경로는 `snapshot_age_minutes`를 넘기지 않아 신규 매수가 구조적으로 막힐 수 있다.

## 1. 검토 범위

이번 정리는 아래 파일을 기준으로 했다.

- `domains/scan/analysis_logic_domain.py`
- `domains/scan/signal_logic_domain.py`
- `domains/recommendation/scoring_logic_domain.py`
- `domains/recommendation/trade_plan_logic_domain.py`
- `domains/recommendation/recommendation_service_application.py`
- `domains/recommendation/query_service_application.py`
- `domains/analysis_gateway/analysis_gateway_service_application.py`
- `domains/risk/risk_logic_domain.py`
- `domains/risk/risk_service_application.py`
- `domains/execution/order_logic_domain.py`
- `domains/execution/execution_service_application.py`
- `domains/execution/broker_client_infra.py`
- `domains/position/position_service_application.py`
- `app/bootstrap/main_window.py`
- `platform/api/web_shell_service.py`
- `shared/config/presets.py`
- `shared/models/recommendation.py`
- `shared/models/scan.py`
- `tests/test_autotrade_start_scan_refresh.py`
- `tests/test_live_holdings_sync.py`
- `cache/autotrade_state.json`
- `cache/orders.json`
- `cache/positions.json`

## 2. 시스템의 큰 흐름

현재 구조는 아래 순서로 이어진다.

1. 유니버스 선정
2. 일봉 데이터 수집
3. 패턴 분류
4. 상승/하락/이탈 점수 계산
5. 추천 점수 계산
6. 트레이드 플랜 생성
7. 자동매매 후보 선별
8. 매수 프리플라이트 검사
9. 주문 수량 계산
10. 매수 실행 또는 차단
11. 보유 포지션 손절/분할익절/최종익절 모니터링

핵심은 아래 두 계층이 분리되어 있다는 점이다.

- 추천 엔진: 많은 종목을 점수화하고 랭킹한다.
- 실행 엔진: 그중 일부만 실제 매수 후보로 좁힌다.

## 3. 현재 추천전략

### 3.1 추천전략의 목적

현재 추천전략은 "지금 당장 자동으로 사야 하는 종목만 뽑는 전략"이 아니다.

- 상승 후보를 넓게 탐색한다.
- 차트 패턴을 `EARLY_TURN`, `TIGHT_BASE`, `BREAKOUT_READY`, `UP_CHANNEL`, `EXTENDED`, `WEAK_MIXED`, `NONE`으로 분류한다.
- 위험한 과열 구간을 낮게 평가한다.
- RS, 패턴, 품질을 합쳐 전체 랭킹을 만든다.
- 이후 UI 추천 목록과 자동매매 후보의 공통 원본 데이터가 된다.

즉, 추천전략은 "랭킹 + 실행 검토용 전략"에 가깝다.

### 3.2 패턴 분류 로직

`domains/scan/analysis_logic_domain.py` 기준 핵심 패턴은 아래와 같다.

- `EARLY_TURN`
- `ma_status == MIXED`
- `slope20 > 0.03`
- `slope60 >= 0.0`
- `-2.5 <= gap20 <= 4.0`
- `gap60 >= -3.0`
- `rebound20 >= 5.0`
- `atr < 3.0`

- `TIGHT_BASE`
- `slope20 > 0.02`
- `slope60 >= 0.0`
- `-2.0 <= gap20 <= 3.0`
- `3.0 <= pullback20 <= 12.0`
- `atr < 1.8`

- `BREAKOUT_READY`
- `slope20 >= 0.0`
- `slope60 >= 0.0`
- `0.0 <= pullback20 <= 4.0`
- `gap20 >= -1.0`
- `vol_ratio >= 0.9`

- `UP_CHANNEL`
- `slope20 > 0.03`
- `slope60 > 0.01`
- `-1.5 <= gap20 <= 8.0`
- `atr < 3.8`

- `EXTENDED`
- `gap20 > 12.0`

정리하면, 전략의 중심은 "20일선 기준 적정 이격과 우상향 구조"다.

### 3.3 점수화 방식

패턴점수는 아래 항목을 더하는 구조다.

- `slope20`
- `slope60`
- `gap20`
- `gap60`
- `pullback20`
- `rebound20`
- `atr`
- `vol_ratio`
- 패턴명 보정치

시그널은 별도로 계산한다.

- `bullish_score = pattern_score + 상승 보너스`
- `bearish_score = 하락/악화 누적 점수`
- `breakdown_score = 지지 이탈 및 붕괴 위험 점수`

최종 상태는 아래 4개다.

- `BULLISH_CANDIDATE`
- `BEARISH_WATCH`
- `BREAKDOWN`
- `NEUTRAL`

### 3.4 추천 총점

`compute_total_score()`는 `RS + pattern + quality` 가중합이다.

기본 프리셋 수치는 아래와 같다.

- 균형형: `RS 50 / Pattern 35 / Quality 15`
- RS 우선형: `65 / 25 / 10`
- 패턴 우선형: `35 / 50 / 15`
- 안정형: `40 / 30 / 30`

주의:

- `shared/config/presets.py`의 한글 프리셋 라벨은 일부 문자열이 깨져 있다.
- 가중치 숫자 로직은 정상으로 보이지만, 표시용 텍스트는 정리 필요가 있다.

## 4. 현재 자동매매 실행전략

### 4.1 자동매매 후보가 되는 조건

현재 자동매매는 추천 종목 전체를 바로 매수하지 않는다.

`platform/api/web_shell_service.py`와 `domains/analysis_gateway/analysis_gateway_service_application.py` 기준 후보 조건은 거의 아래와 같다.

- `signal_state == BULLISH_CANDIDATE`
- `trade_setup in {pullback, breakout, rebound}`
- `execution_status in {now, wait}`
- `total_score >= 55`
- `risk_reward_1 >= 1.5`
- `pattern_name != EXTENDED`

중요:

- 예전 문서와 달리 `warning_text`는 현재 하드 차단 기준이 아니다.
- 다만 과거 `warning text blocked` 캐시가 있으면 Web Shell이 후보 스냅샷을 강제로 재생성한다.

### 4.2 실행전략 1: `pullback`

현재 코드상 가장 실전형에 가까운 전략이다.

조건:

- `pattern_name in {TIGHT_BASE, UP_CHANNEL}`
- `-2.5 <= gap20 <= 4.5`
- `2.0 <= pullback20 <= 12.0`
- `atr <= 3.0` 또는 정보 없음

구조:

- 진입은 `MA20` 근처 범위
- 손절은 `box_lower` 또는 `MA20`, 그리고 `close - 1.1ATR` 중 보수적인 쪽
- 익절은 `1.5R`, `2.5R`
- 비중은 기본 `10%`, 좋으면 `12~15%`

평가:

- 현재 코드와 가장 자연스럽게 연결된다.
- 추격보다 눌림 매수에 유리한 구조다.
- 실제 메인전략 후보로 가장 적합하다.

### 4.3 실행전략 2: `breakout`

조건:

- `box_upper` 존재 또는 `BREAKOUT_READY`
- `breakout_proximity_pct <= 2.8`
- `vol_ratio >= 0.8`
- `bullish_score >= 55`

구조:

- 진입가를 박스 상단 근처 좁은 범위로 잡는다.
- 손절은 `MA20` 또는 `box_lower`, 그리고 `close - 1ATR` 중 보수적인 쪽
- 비중은 기본 `10%`에서 보수 조정

평가:

- 논리상 가능하지만 실시간 체결/호가 확인이 없으면 오진입 위험이 있다.
- 그래서 Web Shell real 모드는 live quote를 요구한다.
- 실전에서는 `pullback`보다 보조 전략으로 두는 편이 맞다.

### 4.4 실행전략 3: `rebound`

조건:

- `pattern_name == EARLY_TURN`
- 또는 `rebound20 >= 5.0 and pattern_score >= 45`

구조:

- 진입은 `close` 또는 `MA20` 기준 근처
- 손절은 대략 `1ATR` 이상 아래
- 익절은 `1.5R`, `2.5R`
- 비중은 `pullback`, `breakout`보다 낮아진다

평가:

- 탐색형 전략이다.
- 성공 시 빠를 수 있지만 실패 확률도 높다.
- 메인전략보다는 소형 비중 전략으로 보는 편이 맞다.

### 4.5 하락 전략

코드에는 `short_like`와 `breakdown_follow`가 있다.

하지만 현 시점 자동매매의 실제 실행 엔진은 아래와 같다.

- 롱 매수 중심
- 하락은 감시/경고/방어 계획
- 공매도 자동집행 엔진은 아님

즉, 하락 전략은 아직 "실행 전략"이 아니라 "방어용 판단 로직"이다.

## 5. 리스크 관리와 청산

### 5.1 현재 리스크 규칙

`RiskConfig` 기준 핵심 값은 아래와 같다.

- 일 손실 한도: `300,000`
- 동일 그룹 최대 포지션: `2`
- 동시 보유 최대: `5`
- 일 신규매수 최대: `3`
- 연속 손절 최대: `3`
- 1회 거래 리스크: 계좌의 `0.6%`
- 최소 손절폭: `0.8%`
- 최대 손절폭: `12%`
- 신규매수 허용 시간: `09:15 ~ 15:00 KST`
- 매수 프리플라이트용 스냅샷 최대 나이: `180분`

### 5.2 스냅샷 신선도 기준은 하나가 아니다

이 부분은 기존 문서에서 가장 오해하기 쉬운 부분이다.

- `RiskService.build_buy_preflight()` 차단 기준: `180분`
- real 시작 전 스캔 신선도 기준: `180분`
- 후보 캐시 재생성 주기: `15분`
- Web Shell runtime에서 `snapshot_refresh_due` 표시 기준: `15분`

즉:

- "15분이 지나면 무조건 매수 차단"이 아니다.
- "15분이면 운영 경고/후보 재구성"
- "180분이 넘으면 실제 프리플라이트/real start에서 차단"

### 5.3 주문 수량 계산

수량은 아래 두 기준 중 작은 값으로 정해진다.

- 현금 배분 기준 수량
- 손절 리스크 기준 수량

조정 요소:

- 전략 multiplier
- ATR 과열 감점
- RR1 부족 감점
- 동일 그룹 보유 감점
- 거래량 과열 penalty
- 당일 손실 penalty
- cash reserve

전략 multiplier는 아래와 같다.

- `pullback = 1.0`
- `breakout = 0.85`
- `rebound = 0.6`

### 5.4 청산

현재 청산 로직은 단순하고 명확하다.

- `stop_loss` 이하면 전량 매도
- `target_1` 도달 시 절반 매도
- `target_2` 도달 시 잔량 전량 매도

아직 없는 것:

- trailing stop
- break-even stop 상향
- 익절 후 손절가 자동 상향
- 이벤트 기반 긴급 청산

## 6. 어떤 전략을 추천할 것인가

### 6.1 추천 전략

현재 코드와 실전성을 함께 고려하면 추천 순서는 아래가 가장 자연스럽다.

1. `pullback` 중심
2. `breakout` 보조
3. `rebound` 탐색형 소형 비중
4. `BREAKDOWN`은 신규 진입이 아니라 방어/감시

### 6.2 이유

- `pullback`은 현재 리스크 계산, 진입 범위, 손절/익절 구조와 가장 잘 맞는다.
- `breakout`은 실시간가 의존도가 높고 추격금지 로직과 충돌이 잦다.
- `rebound`는 전략 성격상 승률보다 기대값 변동성이 크다.
- 하락 전략은 아직 숏 자동매매로 연결되지 않는다.

## 7. 그 외 전략 메모

현재 코드에서 전략적으로 같이 기록해둘 만한 점은 아래와 같다.

- 추천전략은 long-only가 아니라 bearish/breakdown 판정도 한다.
- 하지만 실행전략은 사실상 long-only다.
- 추천 점수는 랭킹용이고, 자동매매는 별도 필터를 또 거친다.
- `trade_plan`이 있다고 해서 모두 자동매수 대상은 아니다.
- `execution_status == now`라도 runtime preflight와 live quote 조건을 통과해야 실제 매수 가능하다.

## 8. 실제로 매매가 잘 되는지, 실용적인지

### 8.1 수익성이 검증됐다고 말할 수는 없다

이번 리뷰는 코드 리뷰와 상태 파일 리뷰다.

현재 확인 가능한 사실:

- `cache/orders.json`은 비어 있다.
- 즉, 이 저장소 안에서 엔진이 누적 주문 기록을 남기며 성과가 검증된 흔적은 현재 없다.
- `cache/positions.json`에는 실계좌 동기화로 보이는 보유 1건이 있으나 `last_action = SYNC`이고, 전략 손절/익절 값도 없다.

따라서 지금 단계에서 아래처럼 표현하는 것이 맞다.

- "실전 운용 구조는 갖춰지는 중"
- "실수 방지 장치는 많음"
- "성과가 검증된 전략이라고 말할 근거는 부족"

### 8.2 실용성 평가는 경로별로 다르다

`platform/api/web_shell_service.py` 경로:

- 실계좌 연결
- 계좌 동기화
- 보유/주문/체결 반영
- live quote 요구
- stale scan 차단
- runtime preflight 재평가

이 요소들이 있어 운영형에 가깝다.

`app/bootstrap/main_window.py` 경로:

- 후보 갱신은 가능
- 보유 매도 모니터링도 가능
- 그러나 live quote 기반 실행 엔진이라고 보기 어렵다
- 신규매수는 구조적으로 막힐 수 있다

즉, 실용성은 Web Shell 쪽이 훨씬 높다.

## 9. 로직 전략과 실제 동작이 맞는지

### 9.1 대체로 맞는 부분

- 추천전략과 실행전략이 분리된 구조
- `pullback / breakout / rebound` 셋업별 진입가/손절가/익절가 계산
- 비중 계산에 ATR, RR, 그룹 노출, 거래량 과열을 반영하는 구조
- real 모드에서 live quote를 요구하는 보수적 운영 방식
- 실계좌 동기화 실패 시 real 엔진을 pause하는 방향

### 9.2 실제 동작과 어긋나는 부분

#### A. 기존 문서의 `warning_text 차단` 설명은 이제 틀리다

현재 후보 차단은 `signal_state`, `trade_setup`, `execution_status`, `total_score`, `risk_reward_1`, `EXTENDED` 기준이다.

즉:

- `warning_text`는 설명/주의 문구다
- 하드 블로커는 아니다

다만 과거 캐시 호환성 때문에 `warning text blocked`가 들어 있는 오래된 candidate cache는 강제 refresh한다.

#### B. 데스크톱 경로는 신규매수가 막힐 수 있다

`main_window.py`의 `handle_autotrade_refresh()`는 `evaluate_and_buy()` 호출 시 `snapshot_age_minutes`를 넘기지 않는다.

그런데 `RiskService.build_buy_preflight()`는:

- `snapshot_age_minutes is None`이면
- `"Candidate snapshot age is unknown."`로 차단한다

즉, 데스크톱 경로는 후보가 좋아도 매수 차단 가능성이 높다.

#### C. 데스크톱 경로 가격은 스냅샷 파생값에 가깝다

데스크톱 경로의 후보 현재가는 대체로 `ma20 * (1 + gap20/100)`에서 유도된다.

즉:

- 실시간 체결가와 다를 수 있다
- 진입/손절/익절 판정 품질이 낮다

#### D. Web Shell real 모드는 문서보다 더 보수적이다

현재 real 모드에서는 아래가 추가된다.

- stale scan 차단
- live quote 필수
- live holdings/orders sync 상태 확인
- 계좌 auth/financial snapshot readiness 확인

즉, 단순히 후보가 좋다고 바로 주문하지 않는다.

#### E. 스캔 시점과 후보 생성 시점은 분리된다

현재 candidate snapshot에는 아래 두 시간이 공존한다.

- `scanned_at`: 원본 추천 스냅샷 시점
- `built_at`: candidate snapshot 재구성 시점

따라서 후보를 방금 다시 만들었다고 해서 원본 스캔 데이터가 최신이라는 뜻은 아니다.

## 10. 2026-05-15 실제 상태 파일 기준 운영 현실

`cache/autotrade_state.json` 기준 확인된 값:

- `mode = real`
- `engine_state = STOPPED`
- `candidate_snapshot.built_at = 2026-05-15T11:56:48+09:00`
- `candidate_snapshot.scanned_at = 2026-05-14T23:06:18+09:00`
- `source_age_minutes = 770.501`
- `source_stale = true`
- 계좌 snapshot은 `auth_status = ready`
- 실계좌 보유는 `live_positions_count = 1`
- live sync timestamp는 존재
- start scan refresh도 최근 실행 흔적이 있다

의미:

- 계좌 연결/동기화 구조는 실제로 돌아간다.
- 하지만 후보 원본 스캔은 이미 stale 상태였다.
- 즉, "주문 인프라"와 "추천 신선도"는 별개 문제다.

## 11. 최종 판단

현재 시스템을 한 문장으로 요약하면 아래와 같다.

- "RS/패턴/품질로 상승 후보를 랭킹하고, `pullback / breakout / rebound` 트레이드 플랜을 만든 뒤, 강한 리스크 필터와 계좌 상태 검증을 거쳐 일부만 롱 진입하려는 반자동에 가까운 실전 지향 시스템"

판단을 더 분명히 적으면 아래와 같다.

- 추천전략은 충분히 문서화할 가치가 있는 수준으로 구조화되어 있다.
- 자동매매 실행전략도 논리적으로 연결되어 있다.
- 그러나 "실제로 잘 되는 전략"이라고 결론내리기에는 주문 이력, 백테스트, 체결 품질, 누적 PnL 근거가 부족하다.
- Web Shell real 경로는 실전 운영형으로 발전 중이다.
- 데스크톱 경로는 실전 경로로 보기 어렵다.

## 12. 다음 수정 우선순위

전략 자체보다 먼저 손봐야 할 운영 이슈는 아래 순서가 적절하다.

1. 데스크톱 경로에도 `snapshot_age_minutes` 전달
2. 데스크톱 경로 live quote 사용
3. 스냅샷 신선도 기준을 문서/화면/프리플라이트에서 일관되게 설명
4. 후보 원본 `scanned_at` stale 문제를 더 강하게 표기
5. trailing stop / break-even stop 도입
6. 전략별 시간대 정책 분리
7. 실거래 성과 로그와 백테스트/리플레이 검증 추가

## 13. 전략 회의용 권장 결론

다음 회의에서는 아래처럼 정리해서 쓰는 것이 좋다.

- 메인 실전전략: `pullback`
- 보조 실전전략: `breakout`
- 탐색전략: `rebound`
- 하락전략: 당분간 숏이 아니라 방어/감시
- 운영 엔진 기준 경로: `Web Shell`
- 데스크톱 경로: 시연/보조 점검용

이 문서는 "현재 코드가 실제로 어떻게 동작하는가"를 기준으로 다시 맞춘 현행 리뷰 문서다.
