# Autotrade Premarket Readiness and Auto-Start

이 문서는 출근 전에 한 번만 확인하면 되는 실매매 준비 절차와, 조건부 자동 시작이 어떤 순서로 동작하는지 고정한다.

## 목표

1. 실매매 시작 전에 로그인, 계좌, 비밀번호, 예수금 상태를 먼저 확인한다.
2. readiness 미충족 상태에서는 실매매 시작을 시도하지 않는다.
3. 자동 시작은 장중 시작 가능 시간과 readiness를 모두 다시 확인한 뒤에만 실행한다.
4. 실패 시에는 조용히 넘어가지 않고 로그를 남긴다.

## 출근 전 체크리스트

1. 키움 로그인
   - 키움 데스크톱 로그인 완료
   - 서버 상태에서 `connected=true` 확인
2. 사용할 계좌 선택
   - `/autotrade`에서 실매매에 사용할 계좌 확정
   - `resolved_account_no`가 실제 계좌번호로 잡혔는지 확인
3. 4자리 비밀번호 적용
   - 계좌 조회/주문용 4자리 비밀번호 적용
   - `password_configured=true` 확인
4. 계좌 상태 새로고침
   - 예수금, 주문가능금, 출금가능금이 실제 숫자로 표시되는지 확인
   - `financial_snapshot_ready=true` 확인
5. 실거래 readiness 확인
   - `/autotrade`의 시작 상태가 차단이면 이유를 먼저 해소
   - live blockers가 남아 있으면 실매매 시작 금지

## 조건부 자동 시작 흐름

1. 서버 health 확인
   - `http://127.0.0.1:8000/health`
2. 계좌 overview 새로고침
   - `/api/account/refresh`
   - 실계좌 overview가 ready 상태인지 확인
3. 자동매매 상태 확인
   - `/api/autotrade/state`
   - `real_mode_available=true` 또는 `live_trading_available=true` 인지 확인
   - `start_available`는 paper 모드에서도 true일 수 있으므로 실거래 readiness 단독 기준으로 쓰지 않는다.
   - `start_reason`이 비어 있거나 시작 가능 메시지인지 확인한다.
4. 실거래 모드 전환
   - 현재 모드가 `paper`면 `real`로 전환
5. 엔진 시작
   - 장중 시작 가능 시간(`09:15 KST` 이후)인지 다시 확인
   - readiness가 통과된 경우에만 start 요청
6. 실패 시 로그 남기고 중단
   - 시작 불가면 억지로 재시도하지 않음
   - 이유를 로그에 남기고 종료

## 자동 시작 스크립트

- 스크립트: `C:\DeVelop\KIWOM\scripts\conditional_real_autotrade_start.ps1`
- 현재 동작:
  - health 확인
  - account refresh 시도
  - overview ready 여부 확인
  - wrapper 스크립트는 `/api/autotrade/state`의 `start_available`만 빠른 사전 차단 신호로 확인한다
  - `start_available=false`면 `start_reason`을 로그에 남기고 중단한다
  - `start_available=true`여도 그것만으로 실거래 readiness가 확정되는 것은 아니다
  - wrapper 스크립트는 그다음 `real` 전환 후 start 요청만 전달한다
  - authoritative real-trading gate는 API start 경로이며, 여기서 `real_mode_available`, `live_trading_available`, live blockers를 다시 강하게 검사한다

## 실패 로그 위치

- 자동 시작 로그
  - `C:\DeVelop\KIWOM\tmp\conditional_real_autotrade_start_YYYY-MM-DD.log`
- readiness/사전 점검 로그
  - `C:\DeVelop\KIWOM\tmp\pre_market_readiness_YYYY-MM-DD.log`
- 계좌/엔진 디버그 로그
  - `C:\DeVelop\KIWOM\cache\debug\account_service.jsonl`
  - `C:\DeVelop\KIWOM\cache\debug\autotrade_loop.jsonl`
  - `C:\DeVelop\KIWOM\cache\debug\kiwoom_client.jsonl`

## 운영 원칙

1. readiness가 막혀 있으면 실매매 시작을 시도하지 않는다.
2. 장 시간 밖에서는 보유/미체결이 없는 한 엔진 시작을 차단한다.
3. 실시간 조회는 watch set에 한정하고, 전체 유니버스를 반복 조회하지 않는다.
4. 실매매 성공보다 잘못된 주문 방지가 우선이다.
