# 자동매매 전략 및 추천전략 현행 구현 정리 최종본

Date: `2026-05-06`
Status: `implementation-verified final draft`
Purpose: 현재 코드 기준 자동매매/추천전략을 리뷰 가능한 문서로 재정리하고, 다음 전략 수립 회의의 기준 문서로 사용한다.

## 0. 결론 요약

- 기존 전략 문서는 방향 자체는 맞는 문서였다.
- 다만 기존 내용은 `target architecture + implementation review baseline` 성격이 강해서, "지금 코드가 실제로 어떻게 동작하는가"를 그대로 설명하는 최종본으로 보기에는 부족했다.
- 이번 문서는 실제 구현 파일을 기준으로 재작성했다.
- 특히 `추천전략`, `자동매매 진입전략`, `손절/익절`, `리스크 제한`, `엔진 상태`, `실제 동작 경로`, `현행 문제점`, `다음 전략 수립 권장안`을 구분해서 정리했다.

## 1. 검증 기준 파일

이 문서는 아래 구현 파일을 기준으로 작성했다.

- `domains/scan/analysis_logic_domain.py`
- `domains/scan/signal_logic_domain.py`
- `domains/recommendation/scoring_logic_domain.py`
- `domains/recommendation/trade_plan_logic_domain.py`
- `domains/recommendation/recommendation_service_application.py`
- `domains/risk/risk_logic_domain.py`
- `domains/risk/risk_service_application.py`
- `domains/execution/order_logic_domain.py`
- `domains/execution/execution_service_application.py`
- `app/bootstrap/main_window.py`
- `platform/api/web_shell_service.py`
- `shared/config/presets.py`
- `shared/models/recommendation.py`
- `shared/models/scan.py`
- `cache/autotrade_state.json`

## 2. 현재 시스템의 큰 흐름

현재 시스템은 하나의 단순 매매전략이 아니라, 아래 파이프라인으로 구성된다.

1. 유니버스 선정
2. 종목별 일봉 데이터 수집
3. 패턴 분류
4. 상승/하락/이탈 점수 계산
5. 추천 점수 계산
6. 종목별 트레이드 플랜 생성
7. 자동매매 후보 선별
8. 리스크 프리플라이트 검사
9. 주문 수량 계산
10. 매수 실행 또는 차단
11. 보유 포지션 손절/분할익절/최종익절 모니터링

즉, 현재 구조는 "추천엔진"과 "실행엔진"이 분리되어 있다.

- 추천엔진은 많은 종목을 점수화한다.
- 실행엔진은 그중 일부만 자동매수 대상으로 본다.

## 3. 현재 추천전략의 핵심 구조

### 3.1 추천전략의 목적

현재 추천전략은 "지금 바로 사도 되는 종목"만 뽑는 엔진이 아니다.

- 상승 정렬 후보 찾기
- 눌림/돌파/초기반전 같은 셋업 분류
- 위험한 과열 구간 제외
- 차트 구조와 RS를 종합 점수화
- UI 추천 목록과 자동매매 후보의 공통 원본 제공

즉, 추천전략은 "종목 랭킹 및 실행 검토용 전략"이다.

### 3.2 패턴 분류 로직

`domains/scan/analysis_logic_domain.py` 기준 현재 패턴은 아래처럼 분류된다.

#### `EARLY_TURN`

초기 반전형이다.

조건:

- `ma_status == MIXED`
- `slope20 > 0.03`
- `slope60 >= 0.0`
- `-2.5 <= gap20 <= 4.0`
- `gap60 >= -3.0`
- `rebound20 >= 5.0`
- `atr < 3.0`

의미:

- 완전한 상승정렬은 아니지만
- 20일선 방향이 살아나고
- 20일 저점 대비 반등이 확인되는 초기 회복형

#### `TIGHT_BASE`

타이트한 박스 눌림형이다.

조건:

- `slope20 > 0.02`
- `slope60 >= 0.0`
- `-2.0 <= gap20 <= 3.0`
- `3.0 <= pullback20 <= 12.0`
- `atr < 1.8`

의미:

- 과열되지 않았고
- 20일선 근처에서
- 변동성이 작으며
- 눌림 뒤 재상승 가능성이 있는 구조

#### `UP_CHANNEL`

우상향 추세형이다.

조건:

- `slope20 > 0.03`
- `slope60 > 0.01`
- `-1.5 <= gap20 <= 8.0`
- `atr < 3.8`

의미:

- 이미 추세가 형성된 종목
- 너무 과열되지 않은 범위에서 지속형 상승 추세를 보는 구조

#### `BREAKOUT_READY`

돌파 준비형이다.

조건:

- `slope20 >= 0.0`
- `slope60 >= 0.0`
- `0.0 <= pullback20 <= 4.0`
- `gap20 >= -1.0`
- `vol_ratio >= 0.9`

의미:

- 상단 돌파 직전이거나
- 이미 고점 근처에 붙어있는 종목

#### `EXTENDED`

과열 확장형이다.

조건:

- `gap20 > 12.0`

의미:

- 20일선과 이격이 너무 커서 추격매수 위험이 높다.

#### `WEAK_MIXED` / `NONE`

- 상승도 하락도 명확하지 않거나
- 조건 충족이 애매한 상태

### 3.3 패턴 점수 계산

`score_pattern()` 기준 패턴 점수는 대략 아래 항목으로 합산된다.

- `slope20` 최대 `22점`
- `slope60` 최대 `13점`
- `gap20` 적정 구간 가산 최대 `12점`
- `gap60` 조건 충족 시 `8점`
- `pullback20` 적정 눌림 시 `10점`
- `rebound20` 반등 강도 최대 `10점`
- `atr` 안정적이면 최대 `15점`
- `vol_ratio` 적정 거래량이면 최대 `10점`
- 패턴명 자체에 따라 추가 보정

패턴명 보정:

- `EARLY_TURN`: `+8`
- `TIGHT_BASE`: `+10`
- `UP_CHANNEL`: `+6`
- `BREAKOUT_READY`: `+8`
- `WEAK_MIXED`: `-10`
- `EXTENDED`: `-20`
- `NONE`: `-15`

추가 보정:

- `ma_status == MIXED`이면 `-3`

### 3.4 시그널 점수 계산

`domains/scan/signal_logic_domain.py` 기준 시그널은 3개 점수로 나뉜다.

#### `bullish_score`

기본 구조:

- `bullish_score = pattern_score + 보너스`

보너스:

- `ma_status == BULLISH`: `+10`
- `slope20 > 0.05`: `+5`
- `slope60 > 0.03`: `+3`

즉, 현재 상승점수는 패턴점수를 기반으로 한 "상승확신도 보정형"이다.

#### `bearish_score`

하락주의 점수는 아래 조건들이 누적된다.

- `slope20 < 0`
- `slope60 < 0`
- `gap20 < 0`
- `gap60 < 0`
- `pullback20 > 10`
- `rebound20 < 3`
- `atr > 3`
- `vol_ratio < 0.6`
- 거래량 급증 + 음의 이격 조합

추가 보정:

- `ma_status == BULLISH`이면 `-10`

즉, 상승정렬 중인 종목은 bearish_score가 쉽게 높아지지 않게 설계돼 있다.

#### `breakdown_score`

이탈 위험 점수는 아래에서 만든다.

- 40일 박스 하단 이탈
- 전일 대비 당일 `MA20` 하향 이탈
- 전일 대비 당일 `MA60` 하향 이탈
- 거래량 증가 + 음의 이격
- 최근 고점 대비 낙폭이 큰데 반등이 약함

### 3.5 최종 시그널 판정

현재 최종 상태 판정 기준은 아래와 같다.

- `breakdown_score >= 35`: `BREAKDOWN`
- `bullish_score >= 45` and `bearish_score < 40`: `BULLISH_CANDIDATE`
- `bearish_score >= 40` and `bullish_score < 45`: `BEARISH_WATCH`
- 나머지: `NEUTRAL`

즉, 현재 시스템은 `BULLISH_CANDIDATE`, `BEARISH_WATCH`, `BREAKDOWN`, `NEUTRAL` 네 가지로 종목을 분류한다.

### 3.6 추천 품질 점수

`compute_quality_score()` 기준 품질 점수는 아래 항목 평균이다.

- `atr`
- `gap20`
- `gap60`
- `vol_ratio`
- `similarity`

핵심 성향:

- `atr`는 낮을수록 유리
- `gap20`은 `1.5%` 부근 선호
- `gap60`은 `2%` 부근 선호
- `vol_ratio`는 `1.2` 부근 선호
- `similarity`는 높을수록 유리

즉, quality는 "차트 구조가 너무 거칠지 않고 매매하기 좋은 상태인가"를 보는 점수다.

### 3.7 최종 추천 점수

`compute_total_score()` 기준:

- `total_score = RS + pattern + quality` 가중합

기본 가중치:

- `RS 50`
- `Pattern 35`
- `Quality 15`

코드상 다른 프리셋도 존재한다.

- `65 / 25 / 10`
- `35 / 50 / 15`
- `40 / 30 / 30`

의미:

- RS 우선형
- 패턴 우선형
- 품질 안정형

단, 프리셋 라벨 문자열은 일부 인코딩 정리가 필요하다.

## 4. 현재 자동매매 전략의 핵심 구조

### 4.1 자동매매가 실제로 매수 대상으로 보는 후보

자동매매는 추천종목 전체를 바로 사지 않는다.

`domains/analysis_gateway/analysis_gateway_service_application.py` 기준 아래 조건을 모두 봐서 후보를 만든다.

- `signal_state == BULLISH_CANDIDATE`
- `trade_setup in {pullback, breakout, rebound}`
- `execution_status in {now, wait}`
- `total_score >= 55`
- `risk_reward_1 >= 1.5`
- `pattern_name != EXTENDED`
- `warning_text`에 금지 문구가 없을 것

즉, 현재 자동매매는 "상승 후보 중 일부 장기/단기 진입 셋업"만 허용한다.

중요:

- `BEARISH_WATCH`
- `BREAKDOWN`
- `short_like`

는 차트와 계획은 만들지만, 현재 자동매매 매수엔 사용되지 않는다.

### 4.2 현재 자동매매 진입전략 1: 돌파형 `breakout`

조건:

- `box_upper` 존재
- `breakout_proximity_pct <= 2.8`
- `vol_ratio >= 0.8` 또는 거래량 정보 없음
- `bullish_score >= 55`

진입가:

- `entry_min = box_upper * 0.997`
- `entry_max = box_upper * 1.005`

손절:

- 기준선은 `MA20` 또는 `box_lower`
- 동시에 `close - 1ATR`도 계산
- 둘 다 있으면 더 보수적인 값 사용

익절:

- `target_1 = entry + risk * 1.5`
- `target_2 = entry + risk * 2.5`

포지션 비중:

- 기본 `10%`에서 시작
- bullish/breakdown/ATR/RR1 조건으로 `5~15%` 범위 보정

성격:

- 추세 추종형
- 다만 추격금지 경고가 강하게 걸린다.

### 4.3 현재 자동매매 진입전략 2: 눌림형 `pullback`

조건:

- `pattern_name in {TIGHT_BASE, UP_CHANNEL}`
- `-2.5 <= gap20 <= 4.5`
- `2.0 <= pullback20 <= 12.0`
- `atr <= 3.0` 또는 정보 없음

진입가:

- `MA20` 중심
- 폭은 대략 `0.45 ATR`
- ATR이 없으면 `MA20 * 1%`

손절:

- `box_lower` 또는 `MA20`
- 동시에 `close - 1.1ATR` 계산
- 둘 중 더 보수적인 값 사용

익절:

- `1.5R`, `2.5R`

포지션 비중:

- 기본 `10%`
- 좋은 구조는 `12~15%`까지

성격:

- 현재 시스템에서 가장 실전형에 가까운 구조
- 과열 추격을 피하고 분할 진입을 암시하는 설명을 붙인다.

### 4.4 현재 자동매매 진입전략 3: 초기반전형 `rebound`

조건:

- `pattern_name == EARLY_TURN`
- 또는 `rebound20 >= 5.0 and pattern_score >= 45`

진입가:

- `close` 또는 `MA20` 기준
- 폭은 대략 `0.5 ATR`

손절:

- 진입 기준값에서 `1ATR` 이상 아래

익절:

- `1.5R`, `2.5R`

포지션 비중:

- 변동성이나 RR에 따라 더 낮아질 수 있음
- 보통 `rebound`는 `breakout`, `pullback`보다 보수적으로 취급된다.

성격:

- 탐색성 진입 전략
- 실패 가능성이 높아 경고성 텍스트가 붙는다.

### 4.5 하락/이탈 전략

코드에는 하락 대응용 계획도 있다.

- `trade_side = short_like`
- `trade_setup = breakdown_follow`

하지만 현재 구현은 실제 공매도/숏 자동집행 엔진이 아니다.

정리:

- 하락 감시는 한다.
- 하락형 트레이드 플랜은 만든다.
- 그러나 현재 자동매매는 실질적으로 롱 진입 엔진이다.

### 4.6 실행 상태 `execution_status`

현재 트레이드 플랜은 아래 상태를 가진다.

- `now`: 진입 가능 구간
- `wait`: 아직 진입 구간 미도달
- `chase_forbidden`: 추격금지

판정 기준:

- 현재가가 진입구간보다 `1%` 이상 위면 `chase_forbidden`
- 현재가가 진입 하단보다 너무 아래면 `wait`
- 진입 범위 안이면 `now`
- 추가로 `gap20 >= 9.0`이면 과열로 `chase_forbidden`

## 5. 현재 리스크 관리 전략

### 5.1 리스크 기본 설정값

`RiskConfig` 기준:

- 일 실현손실 한도: `300,000`
- 동일 그룹 최대 포지션: `2`
- 총 동시 보유 최대: `5`
- 일 신규매수 최대: `3`
- 동일 종목 일 매수 최대: `1`
- 연속 손절 최대: `3`
- 1회 거래 리스크 예산: `계좌의 0.6%`
- 최소 손절폭: `0.8%`
- 최대 손절폭: `12%`
- 스냅샷 허용 신선도: `15분`
- 신규매수 허용 시간: `09:15 ~ 15:00 KST`

### 5.2 매수 전 프리플라이트 체크

현재 자동매매 매수 전에는 아래가 차단 조건이다.

- 일 손실한도 초과
- 일 신규매수 횟수 초과
- 동일종목 일 매수 횟수 초과
- 최대 동시보유 초과
- 연속 손절 제한 도달
- 동일 그룹 익스포저 초과
- 매수 허용시간 외
- 스냅샷 나이 미확인 또는 초과
- 이미 보유 중
- 매수 주문 대기 중
- 현재가 없음
- 1주도 못 살 만큼 현금 부족
- suggested position 없음
- `risk_reward_1 < 1.5`
- 손절가 없음
- 손절폭이 너무 좁음
- 손절폭이 너무 넓음
- 손절가가 현재가 위에 있음
- `target_1`이 현재가 아래에 있음

### 5.3 주문 수량 계산 전략

`build_order_plan()` 기준 현재 수량은 아래 두 축 중 작은 값으로 결정된다.

- 현금 배분 기준 수량
- 손절 리스크 기준 수량

세부 조정:

- suggested position을 `1%~30%` 범위로 clamp
- `atr >= 3.0`이면 비중 `20%` 축소
- `RR1 < 2.0`이면 비중 `15%` 축소
- 같은 그룹 보유 중이면 비중 `35%` 축소
- 전략별 multiplier 적용
- 거래량 과열 penalty 적용
- 당일 손실 구간이면 drawdown penalty 적용
- 현금 `2%`는 기본 reserve로 남김

전략 multiplier:

- `pullback`: `1.0`
- `breakout`: `0.85`
- `rebound`: `0.6`

거래량 과열 penalty:

- `vol_ratio >= 3.5`: `0.5`
- `vol_ratio >= 2.2`: `0.7`

손실 penalty:

- 당일 손익 양수: `1.0`
- 손실이 일한도의 절반 이상: `0.5`
- 손실 구간 초기: `0.75`
- 일한도 초과 수준: 사실상 신규매수 차단

## 6. 현재 청산 전략

### 6.1 손절

보유 포지션에서 현재가가 `stop_loss` 이하가 되면 전량 매도한다.

### 6.2 1차 익절

- `partial_taken == False`
- 현재가가 `target_1` 이상

이면 절반 매도한다.

### 6.3 2차 익절

현재가가 `target_2` 이상이면 잔량 전부 매도한다.

### 6.4 현재 청산 엔진의 특징

- trailing stop은 아직 없다.
- break-even stop 상향도 아직 없다.
- 익절 후 stop을 자동 끌어올리는 구조도 없다.
- 즉, 현재는 `고정 손절 + 1차 분할익절 + 2차 전량익절` 구조다.

## 7. 엔진 상태와 실제 동작 경로

### 7.1 상태값 목록

설계상 상태는 아래가 정의돼 있다.

- `STOPPED`
- `INIT_DATA_LOADING`
- `ACCOUNT_SYNCING`
- `BUILDING_SNAPSHOT`
- `PRICE_WARMUP`
- `READY`
- `RUNNING`
- `PAUSED`
- `STOPPING`
- `ERROR`

### 7.2 실제 구현 경로는 두 갈래다

#### A. 데스크톱 UI 경로

파일:

- `app/bootstrap/main_window.py`
- `domains/execution/execution_service_application.py`

특징:

- 자동매매 시작 시 `INIT_DATA_LOADING`으로 시작
- 스캔 실행
- 30분마다 후보 새로고침
- 20초마다 보유 포지션 매도 모니터링
- 실제 상태 전이는 제한적

현실 평가:

- UI 시연형에 가깝다
- 실시간 자동매매 엔진으로는 아직 미완성 요소가 많다

#### B. Web Shell 경로

파일:

- `platform/api/web_shell_service.py`

특징:

- 상태머신을 더 충실히 사용
- `ACCOUNT_SYNCING -> BUILDING_SNAPSHOT -> PRICE_WARMUP -> READY/RUNNING/PAUSED`
- 실시간 현재가 수집 가능
- 계좌/보유/체결/미체결 동기화 로직 포함
- 스냅샷 나이 계산을 실제 프리플라이트에 넣음
- 후보별 watch level 계산

현실 평가:

- 현재 코드베이스에서 더 운영형에 가까운 자동매매 경로

## 8. 기존 문서와 실제 구현의 차이

### 8.1 "15분마다 전체 재계산"은 현재 데스크톱 경로와 다르다

기존 문서는 전체 재계산이 정기적으로 계속 돌아가는 것처럼 보이지만, 데스크톱 경로 기준 실제 구현은 그렇지 않다.

- 자동매매 시작 시 스캔 1회
- 이후 30분 타이머는 후보 새로고침 중심
- 새 스캔을 지속 반복하는 구조는 데스크톱 경로에서 약하다

### 8.2 상태머신은 문서보다 Web Shell 쪽이 더 가깝다

기존 문서의 상태머신 설명은 Web Shell 경로에는 상당 부분 맞지만, 데스크톱 경로에는 과한 설명이다.

### 8.3 "주문 직전 현재가 재확인"은 경로별 차이가 있다

- Web Shell real 모드: live price 수집 경로가 있다
- 데스크톱 경로: snapshot 기반 가격에 의존하는 구간이 존재한다

### 8.4 "보유/주문/계좌 동기화" 완성도 차이

- Web Shell real 모드: 계좌/보유/체결 반영 루프가 더 진짜에 가깝다
- 데스크톱 경로: 그 수준까지는 아직 아니다

## 9. 현행 구현 리뷰 포인트

아래는 다음 전략 수립 전에 반드시 인지해야 할 핵심 리뷰 포인트다.

### 9.1 데스크톱 경로는 매수 프리플라이트가 사실상 막힐 수 있다

`main_window.py`의 `evaluate_and_buy()` 호출은 `snapshot_age_minutes`를 넘기지 않는다.

그런데 `RiskService.build_buy_preflight()`는:

- 스냅샷 나이 미확인 시 차단

을 수행한다.

즉, 데스크톱 경로에서는 신규매수가 계속 차단될 가능성이 높다.

### 9.2 데스크톱 경로는 현재가가 실시간가가 아닐 수 있다

데스크톱 경로에서는 후보 현재가와 모니터링 가격을 사실상 스냅샷 파생값으로 쓰는 부분이 있다.

의미:

- 진입 판정이 실제 체결 가능 시세와 다를 수 있음
- 손절/익절 타이밍도 왜곡될 수 있음

### 9.3 `warning_text` 차단 규칙이 과도할 수 있다

현재 자동매매 후보 생성 로직은 `warning_text`에 금지 문구가 있으면 차단한다.

문제:

- `breakout`, `pullback` 플랜은 안내성 경고 문구를 자주 붙인다
- 그 결과 원래는 "주의" 수준이어야 할 종목도 자동으로 `blocked` 될 수 있다

실제 상태 파일 `cache/autotrade_state.json`에서도 다수 후보가 `warning text blocked`로 기록돼 있다.

### 9.4 하락 전략은 감시만 있고 실행전략은 아니다

`BREAKDOWN`과 `breakdown_follow` 계획은 존재하지만, 현재 자동매매는 롱 매수 엔진 중심이다.

즉:

- 숏 실행전략은 아직 없다
- 하락 전략은 추천/경고/감시 성격이다

### 9.5 고정형 익절/손절만 있고 동적 방어가 부족하다

현재는:

- 고정 손절
- 1차 절반 익절
- 2차 전량 익절

만 있다.

아직 없는 것:

- 추세추종형 trailing stop
- 수익구간 stop 상향
- 장중 변동성 재계산
- 이벤트 기반 긴급 청산

### 9.6 후보 스냅샷과 원본 스캔 시점이 벌어질 수 있다

`cache/autotrade_state.json` 기준 확인된 상태:

- candidate snapshot built 시점: `2026-05-06 20:48 KST`
- snapshot scanned 시점: `2026-05-03 11:19:49 KST`

즉, 후보 리스트는 최근에 다시 만들었더라도 원본 스캔 데이터는 훨씬 오래됐을 수 있다.

이 구조는 실전 자동매매에 매우 치명적이다.

## 10. 현재 전략을 한 문장으로 요약하면

현재 시스템의 본질은 아래와 같다.

- "상승 후보를 RS/패턴/품질로 랭킹하고, 눌림/돌파/초기반전 셋업으로 트레이드 플랜을 만든 뒤, 강한 리스크 필터를 거쳐 일부만 자동매수하려는 롱 중심 시스템"

## 11. 다음 전략 수립을 위한 권장 전략 구조

이 섹션은 "현재 코드에 가장 자연스럽게 연결되는 다음 단계 전략안"이다.

### 11.1 전략을 4계층으로 분리할 것

권장 구조:

1. 스캔 전략
2. 추천 전략
3. 실행 전략
4. 청산 전략

현재는 이 네 층이 일부 섞여 있다.

특히 권장:

- 추천은 넓게
- 실행은 좁게
- 청산은 전략별로 다르게

### 11.2 권장 실행전략 A: 추세 눌림형

가장 우선 추천하는 실전형 전략이다.

대상:

- `TIGHT_BASE`
- `UP_CHANNEL`
- `gap20`이 너무 크지 않음
- `ATR`이 안정적
- `RS` 중상위

권장 규칙:

- 기본전략으로 채택
- 진입은 `MA20` 근처 분할
- 손절은 `box_lower` 또는 `1ATR` 아래
- 1차 익절 후 stop을 진입가 이상으로 상향
- 전략 multiplier는 가장 높게 유지

이유:

- 현재 코드와 가장 잘 맞고
- 과열 추격을 줄이며
- 손익비도 비교적 안정적

### 11.3 권장 실행전략 B: 박스 돌파 확인형

대상:

- `BREAKOUT_READY`
- `UP_CHANNEL`
- 상단 박스 근접
- 거래량 확인

권장 규칙:

- 현재가가 entry 상단 돌파 후 바로 매수하지 말고
- 최소 1회 재확인 또는 짧은 시간 유지 조건 추가
- 실시간가 필수
- 장초반 15분은 제외 유지
- breakout은 pullback보다 비중 낮게 유지

이유:

- 현재 구조상 추격금지와 충돌이 많음
- 실시간가/체결 기반이 아니면 오진입 가능성이 큼

### 11.4 권장 실행전략 C: 초기반전 탐색형

대상:

- `EARLY_TURN`
- `rebound20 >= 5`
- `ma_status == MIXED`에서 개선 중

권장 규칙:

- 비중은 가장 작게
- `5~8%` 수준의 탐색성 배분
- 진입 후 빠르게 실패 판정
- 1차 익절을 더 짧게
- 재진입 허용은 당일 0회 또는 매우 제한

이유:

- 성공하면 빠르지만
- 실패 확률도 크다

### 11.5 권장 방어전략 D: 하락/이탈 대응형

이건 신규매수 전략이 아니라 방어전략이다.

대상:

- `BEARISH_WATCH`
- `BREAKDOWN`

권장 규칙:

- 신규매수 금지
- 보유종목만 감시
- `MA20`, `box_lower`, `급락 거래량` 기준으로 감시 강화
- watch level을 `FAST`까지 올릴 수 있게 개선

이유:

- 현재 시스템이 롱 엔진이므로
- 하락 시나리오는 "숏 진입"보다 "보유 리스크 축소"에 먼저 써야 한다

## 12. 다음 개발 우선순위 제안

전략 수립 전에 먼저 고쳐야 하는 항목 우선순위는 아래가 좋다.

### 1순위

- 데스크톱 경로에도 `snapshot_age_minutes` 전달
- 데스크톱 경로 live price 재조회 추가
- 자동매매 후보 차단에서 `warning_text`와 `hard blocker` 분리

### 2순위

- 정기 재스캔 루프 추가
- 후보 스냅샷과 원본 스캔 시점 동기화
- 포지션 청산에 trailing stop / break-even 도입

### 3순위

- 전략별 리스크 budget 분리
- breakout/pullback/rebound 별 시간대 정책 분리
- 이벤트 뉴스 리스크를 보유/진입 판단에 직접 연결

## 13. 최종 판단

현재 시스템은 "추천엔진"은 어느 정도 구조화되어 있고, "자동매매 실행엔진"은 Web Shell 경로를 중심으로 발전 중인 상태다.

좋은 점:

- 추천과 실행이 분리되어 있다
- 점수/패턴/손절/손익비/비중이 체계적으로 연결돼 있다
- 무리한 진입을 막는 방어장치가 많다

주의할 점:

- 일부 방어장치가 과해서 실제 매수가 거의 안 될 수 있다
- 경로별 완성도 차이가 크다
- 데스크톱 경로는 실전 엔진으로 보기엔 아직 부족하다
- 스냅샷 신선도와 실시간가 사용이 가장 중요하다

다음 전략 회의에서는 아래 질문을 기준으로 결정하는 것이 좋다.

- 실전 메인전략을 `pullback` 중심으로 둘 것인가
- `breakout`을 신호전략으로만 두고 실행은 더 보수화할 것인가
- `rebound`를 탐색전략으로 축소할 것인가
- 하락 전략은 숏 실행이 아니라 방어 전략으로 먼저 고도화할 것인가

이 문서를 기준으로 다음 단계는 "전략 리디자인 버전 2"를 설계하면 된다.
