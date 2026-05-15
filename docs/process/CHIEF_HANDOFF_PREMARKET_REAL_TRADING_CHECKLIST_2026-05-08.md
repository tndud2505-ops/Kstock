# Chief Handoff For 2026-05-08 Pre-Market

이 문서는 `2026-05-08` 기준 handoff 기록이다.
현재 운영에서 그대로 복사해 상태 판정값으로 쓰지 말고, go/no-go 항목과 hang/stale/stub contamination 점검 포인트 위주로 참고한다.

## Purpose

이 문서는 다른 총괄 담당이 `2026-05-08` 장 시작 전 KIWOM 자동매매를 점검하고, `실거래 시작 가능 / 불가`를 최종 판정하기 위한 운영 기준 문서다.

핵심 원칙:

- `connected`와 `ready`를 혼동하지 않는다.
- UI가 보여주는 상태보다 API와 로그를 우선한다.
- 하나라도 핵심 블로커가 남아 있으면 `real start`를 하지 않는다.
- `실거래 가능` 판정은 보수적으로 내린다.

## Current Status Snapshot

작성 시점 기준 현재까지 확인된 사실:

- 서버는 기동/재기동 구조를 정리했다.
- `Connect Kiwoom API` 로그인 경로는 예전처럼 팝업만 띄우고 끝나는 구조는 아니게 수정했다.
- 계좌 인증 입력은 반영될 수 있다.
- 그러나 아래 3개는 아직 최종 통과 상태가 아니다.
  - `account refresh / overview -> ready`
  - `autotrade start/stop timeout 제거`
  - `실보유 / 미체결 / live sync 실제 값 반영`

즉 현재 판정은:

- `서버 기동`: 부분 통과
- `키움 로그인`: 부분 통과
- `실계좌 ready`: 미통과
- `실거래 자동매매 승인`: 미통과

추가 확인 (`2026-05-07 22:46 KST`, chief 재점검):

- `POST /api/account/connect`는 `curl` 기준 즉시 응답하며 `connected=true`, `resolved_account_no=<masked-account>`, `auth_status=needs_password`까지는 올라간다.
- 그러나 `POST /api/account/refresh`는 여전히 `GET /health`까지 함께 timeout 시킬 정도로 서버를 묶는다.
- `account_overview_start_v2` 이후 `opw00001 / opw00018` 성공/실패 로그가 남지 않아, overview TR 진입 후 main-thread blocking 또는 hang 가능성이 높다.
- 예외 처리 경로에서 추가 timeout을 만드는 문제는 일부 완화했지만, 근본 원인인 live TR 실행 모델 문제는 아직 남아 있다.

## Absolute No-Start Conditions

아래 중 하나라도 해당되면 `09:15 real autotrade start`를 실행하지 않는다.

- `GET /api/account/overview` 기준 `auth_status != ready`
- `deposit == null`
- `orderable_cash == null`
- `resolved_account_no == null`
- `connected != true`
- `password_configured != true`
- 현재 모드가 `paper`인데 `GET /api/autotrade/state` 기준 `real_mode_available != true`
- `GET /api/autotrade/state` 기준 `live_trading_available != true`
- `last_live_sync_at == null`
- `last_live_positions_sync_at == null`
- `last_live_orders_sync_at == null`
- `POST /api/autotrade/start` 또는 `stop`이 timeout 또는 hung 상태
- stale snapshot만 있고 당일 장전 기준 최신 계산이 없음
- 주문 목록이 `stub_seed` 같은 샘플 데이터와 섞여 있음
- 서버가 5분 이상 안정적으로 응답하는지 확인되지 않음

## Required Pass Checklist

아래는 장전 총괄이 반드시 닫아야 할 체크리스트다.

### 1. Server Stability

- [ ] `http://127.0.0.1:8000/health` 3회 연속 정상 응답
- [ ] `http://127.0.0.1:8000/__workspace_signature` 정상 응답
- [ ] 5분 이상 `localhost:8000` 응답 유지
- [ ] `POST /api/account/refresh` 실행 후 서버 전체가 멈추지 않음
- [ ] `POST /api/autotrade/start` 실행 후 서버 전체가 멈추지 않음
- [ ] `POST /api/autotrade/stop` 실행 후 서버 전체가 멈추지 않음

### 2. Kiwoom Session And Account Readiness

- [ ] `GET /api/account/auth-status` 기준 `connected=true`
- [ ] `server_mode=real`
- [ ] `resolved_account_no` 존재
- [ ] `password_configured=true`
- [ ] `auth_status=ready`
- [ ] `last_error` 없음 또는 무해한 정보성 메시지

### 3. Account Overview Integrity

- [ ] `GET /api/account/overview` 기준 `deposit` 실값 존재
- [ ] `orderable_cash` 실값 존재
- [ ] `withdrawable_cash` 실값 존재
- [ ] `positions_count` 실보유 기준과 일치
- [ ] `total_equity` 또는 동등한 평가값이 null 아님
- [ ] overview refresh 후 값이 다시 null로 돌아가지 않음

### 4. Live Sync Integrity

- [ ] `last_live_sync_at` 존재
- [ ] `last_live_positions_sync_at` 존재
- [ ] `last_live_orders_sync_at` 존재
- [ ] `last_live_order_history_sync_at` 존재 또는 의도적으로 비활성인 이유 확인
- [ ] `live_positions_count`가 실제 보유 종목 수와 일치
- [ ] `live_open_orders_count`가 실제 미체결 수와 일치
- [ ] 포지션에 `qty`, `sellable_qty`, `avg_price`, `current_price`가 정상 표시
- [ ] 주문 항목에 `order_status`, `filled_qty`, `remaining_qty`가 실제와 일치

### 5. Trading Controls And Safety

- [ ] 동일 종목 중복매수 차단 확인
- [ ] `sellable_qty` 기준 매도 동작 확인
- [ ] partial/accepted 상태 주문이 있을 때 추가 주문 차단 확인
- [ ] start/stop이 UI와 API에서 모두 동작
- [ ] 장시간 gate가 정상 반영
- [ ] `09:00~09:15 신규매수 금지`
- [ ] `15:00 이후 신규매수 금지`
- [ ] `paper -> real` 전환 조건이 실제 ready 상태를 반영

### 6. Recommendation And Scan Freshness

- [ ] 당일 장전 최신 스캔 또는 장전 재계산 수행
- [ ] `scan snapshot` 원본 시각이 stale가 아님
- [ ] recommendation list가 `stub_seed`나 샘플 데이터와 섞이지 않음
- [ ] `watch queue`, `recommendations`, `positions`, `orders`의 데이터 출처가 명확히 구분됨

### 7. UI Operator Clarity

- [ ] 사용자가 한눈에 `지금 매수 검토 / 감시만 / 매수 금지`를 구분 가능
- [ ] 보유 종목에서 `왜 팔아야 하는지`가 숫자만이 아니라 문장으로 드러남
- [ ] 주문/후보/보유/리스크가 과도한 빈 박스 없이 정보 중심으로 보임
- [ ] 한국어/영어 용어가 혼재돼도 의미를 바로 이해 가능
- [ ] `connected`, `ready`, `real`, `paper`, `blocked`가 오해 없이 구분됨

## Mandatory API Checks

아래 API는 총괄이 직접 확인해야 한다.

- `GET http://127.0.0.1:8000/health`
- `GET http://127.0.0.1:8000/__workspace_signature`
- `GET http://127.0.0.1:8000/api/account/auth-status`
- `GET http://127.0.0.1:8000/api/account/overview`
- `POST http://127.0.0.1:8000/api/account/refresh`
- `GET http://127.0.0.1:8000/api/autotrade/state`
- `GET http://127.0.0.1:8000/api/autotrade/summary?limit=30`
- `POST http://127.0.0.1:8000/api/autotrade/start`
- `POST http://127.0.0.1:8000/api/autotrade/stop`

## Mandatory Log Checks

아래 로그/파일은 꼭 본다.

- `C:\DeVelop\KIWOM\cache\debug\kiwoom_client.jsonl`
- `C:\DeVelop\KIWOM\cache\debug\account_service.jsonl`
- `C:\DeVelop\KIWOM\tmp\api_server_stdout.log`
- `C:\DeVelop\KIWOM\tmp\api_server_stderr.log`
- `C:\DeVelop\KIWOM\cache\orders.json`
- `C:\DeVelop\KIWOM\cache\positions.json`

주의:

- 기존 문서/스크립트에 `logs\...` 경로가 남아 있어도, 실제 디버그 JSONL은 현재 `cache\debug\*.jsonl`에 쌓인다.
- chief 재현 로그는 `C:\DeVelop\KIWOM\tmp\pre_market_readiness_2026-05-08.log`, `C:\DeVelop\KIWOM\tmp\conditional_real_autotrade_start_2026-05-08.log`, `C:\DeVelop\KIWOM\tmp\server_probe.log`도 함께 본다.

로그에서 특히 확인할 것:

- `login_ok`
- `account_no_loaded`
- `account_overview_start_v2`
- `opw00001`
- `opw00018`
- timeout / hang / exception 흔적
- `QAxWidget` 관련 에러 재발 여부

## Known Likely Root Causes

다른 총괄 담당이 바로 의심해야 할 현재 구조상 문제:

1. `Kiwoom TR`이 FastAPI 메인 이벤트 루프를 막는 구조
- `C:\DeVelop\KIWOM\platform\api\api_server.py`
- `_MainThreadKiwoomProxy`
- blocking Kiwoom call이 HTTP 서버 응답까지 같이 멈추게 만들 수 있음
- `2026-05-07 22:46 KST` chief 재현에서 `refresh` 도중 `/health` timeout 확인

2. `overview`는 connected까지만 올라가고 `ready`까지 못 가는 문제
- `opw00001 / opw00018` TR 흐름이 hang 또는 timeout

3. holdings/positions output record 불일치 가능성
- `C:\DeVelop\KIWOM\kiwoom_client.py`
- `get_account_holdings()`가 `opw00018`의 어떤 output record를 읽는지 반드시 재검토

4. stale data와 sample ledger 혼입
- `stub_seed`
- 오래된 snapshot
- runtime과 persisted cache 불일치

5. runtime credential 비영속
- 재기동 후 `account_hint/password`가 runtime 메모리에서 사라질 수 있음
- fresh server에서 `credential_source=none`, `password_configured=false`로 시작하는지 항상 확인

## Recommended Subagent Assignment

총괄은 직접 다 하지 말고 아래처럼 나눠서 본다.

- `runtime-owner`
  - 서버 다운, timeout, main-thread blocking, scheduler 점검
- `broker-owner`
  - Kiwoom login, auth-status, overview, opw00001, opw00018, live sync 점검
- `autotrade-owner`
  - start/stop, mode switch, risk gate, duplicate order guard 점검
- `frontend-owner`
  - operator UI clarity, stale/misleading state, action labels 점검
- `reviewer`
  - 승인/반려만 담당

## Reviewer Approval Rules

리뷰어는 아래 조건이 다 맞지 않으면 `approved`를 주지 않는다.

- `connected=true`와 `auth_status=ready`를 모두 확인
- `deposit/orderable_cash/positions`가 null 아님
- `refresh/start/stop` timeout 재현 안 됨
- live sync timestamps 존재
- 실보유/미체결 값이 실제와 일치
- 화면에서 `왜 살 수 있는지 / 왜 못 사는지 / 왜 팔아야 하는지`가 보임
- `live_trading_available=true`
- 현재 모드가 `paper`면 `real_mode_available=true`

## Decision Table

### Real Start Allowed

아래가 모두 true일 때만 `09:15 real start` 허용:

- `connected=true`
- `auth_status=ready`
- `password_configured=true`
- `resolved_account_no` 존재
- `deposit > 0`
- `orderable_cash >= 0`
- `live_trading_available=true`
- 현재 모드가 `paper`면 `real_mode_available=true`
- live sync timestamp 존재
- `start/stop` timeout 없음
- stale snapshot 아님
- 샘플 ledger 혼입 없음

### Real Start Denied

아래 중 하나라도 해당되면 무조건 `real start denied`:

- `auth_status != ready`
- overview 값 null
- live sync null
- UI는 살아 있으나 API가 hung
- start/stop timeout
- 미체결/보유 동기화 불일치
- 서버 5분 안정성 불합격

## Suggested Execution Order For The Next Chief

1. 서버 안정성 확인
2. 로그인 세션 확인
3. `auth-status -> overview -> refresh` 확인
4. `autotrade/state -> summary -> live sync` 확인
5. `start/stop` timeout 확인
6. stale snapshot 여부 확인
7. UI operator clarity 확인
8. 리뷰어 승인
9. 그 뒤에만 `09:15 real start`

## Copy-Paste Handoff Prompt

아래 프롬프트를 다음 총괄 담당에게 그대로 넘기면 된다.

```text
너는 KIWOM 자동매매 시스템의 총괄 담당이다.

목표:
2026-05-08 장 시작 전에 실제 거래 가능한 수준인지 최종 점검하고, 가능하면 09:15 KST 이후 real autotrade start까지 연결한다.

절대 원칙:
- connected와 ready를 혼동하지 말 것
- UI보다 API와 로그를 우선할 것
- 하나라도 핵심 블로커가 남아 있으면 real start를 금지할 것
- false positive로 “준비 완료”라고 말하지 말 것

반드시 읽을 문서:
- C:\DeVelop\KIWOM\docs\process\CHIEF_HANDOFF_PREMARKET_REAL_TRADING_CHECKLIST_2026-05-08.md
- C:\DeVelop\KIWOM\docs\strategy\AUTOTRADE_RECOMMENDATION_AND_RISK_LOGIC_2026-05-05.md
- C:\DeVelop\KIWOM\docs\process\AI_HANDOFF_GUIDE.md
- C:\DeVelop\KIWOM\docs\process\AGENT_COMMUNICATION_PROTOCOL.md

우선순위 3개:
1. account refresh / overview가 왜 ready로 못 올라가는지 끝까지 해결
2. autotrade start/stop timeout 원인 제거
3. 실보유/미체결/live sync 실제 값 반영 확인

반드시 점검할 API:
- GET /health
- GET /__workspace_signature
- GET /api/account/auth-status
- GET /api/account/overview
- POST /api/account/refresh
- GET /api/autotrade/state
- GET /api/autotrade/summary?limit=30
- POST /api/autotrade/start
- POST /api/autotrade/stop

반드시 볼 로그:
- C:\DeVelop\KIWOM\cache\debug\kiwoom_client.jsonl
- C:\DeVelop\KIWOM\tmp\api_server_stdout.log
- C:\DeVelop\KIWOM\tmp\api_server_stderr.log
- C:\DeVelop\KIWOM\cache\orders.json
- C:\DeVelop\KIWOM\cache\positions.json

현재 알려진 구조상 의심 지점:
- C:\DeVelop\KIWOM\platform\api\api_server.py 의 _MainThreadKiwoomProxy
- C:\DeVelop\KIWOM\kiwoom_client.py 의 opw00001 / opw00018 overview/holdings 흐름
- stale snapshot과 stub_seed ledger 혼입

서브에이전트 배치:
- runtime-owner: 서버 다운, timeout, main-thread blocking
- broker-owner: Kiwoom login, auth-status, overview, opw00001/opw00018, live sync
- autotrade-owner: start/stop, mode switch, duplicate order guard, sellable_qty
- frontend-owner: operator UI clarity, misleading state, stale 표시
- reviewer: approved / rework / blocked만 판정

리뷰어 승인 조건:
- connected=true
- auth_status=ready
- deposit/orderable_cash/positions null 아님
- refresh/start/stop timeout 없음
- live sync timestamps 존재
- 실보유/미체결 값 실제와 일치
- live_trading_available=true
- 현재 모드가 paper면 real_mode_available=true
- 화면에서 왜 살 수 있는지 / 왜 못 사는지 / 왜 팔아야 하는지가 드러남

최종 보고 형식:
1. 현재 상태 요약
2. 통과/실패 체크리스트
3. 남은 블로커
4. real start 가능 여부
5. 실제 start를 했다면 근거와 로그

하나라도 핵심 조건이 틀리면 real start를 하지 말고 blocked로 끝낼 것.
```

## Final Output Expected From The Next Chief

다음 총괄 담당의 최종 보고는 아래 형식이면 충분하다.

- `현재 상태`
- `통과한 항목`
- `실패한 항목`
- `남은 블로커`
- `real start 가능 / 불가`
- `즉시 필요한 다음 행동`
