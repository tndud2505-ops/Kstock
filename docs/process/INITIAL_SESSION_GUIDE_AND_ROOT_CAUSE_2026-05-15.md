# Initial Session Guide and Root Cause

작성일: 2026-05-15
대상: 자동매매를 처음 켜는 사용자, 이미 로그인된 상태에서 다시 시작하는 사용자, 자동시작 스크립트를 쓰는 운영자

## 문서 목적

이 문서는 초기 세션에서 사용자가 어떤 순서로 준비하고 시작해야 하는지, UI에서 어떤 상태를 봐야 하는지, 왜 같은 로그인/계좌/스캔 이슈가 반복되는지를 한 번에 정리한다.

핵심 결론은 다음과 같다.

1. 지금 구조는 "하나의 키움 세션"으로 움직이지 않는다.
2. 계좌 준비, 시작 전 스캔, 실제 시작이 서로 다른 경로에서 각각 로그인/연결을 다시 시도할 수 있다.
3. 상태 파일에는 `running` 같은 플래그만 남고 실제 프로세스 생존 여부를 같이 확인하지 않아서, 이미 끝난 작업도 UI에서는 계속 진행 중처럼 보일 수 있다.

## 2026-05-15 현재 확인된 실제 상태

`C:\DeVelop\KIWOM\cache\autotrade_state.json` 기준:

- `engine_state=STOPPED`
- `mode=real`
- `account_snapshot.auth_status=ready`
- `account_snapshot.connected=true`
- `last_live_sync_status=SYNCING`
- `last_live_sync_at=2026-05-15T11:59:43+09:00`
- `last_start_scan_refresh_status=running`
- `last_start_scan_refresh_attempt_at=2026-05-15T11:59:44+09:00`
- `last_start_scan_refresh_result`는 없음

즉, 엔진은 이미 멈춰 있는데 상태상으로는 "시작 전 스캔이 아직 도는 중"으로 남아 있었다.

`C:\DeVelop\KIWOM\cache\debug\kiwoom_client.jsonl` 기준:

- `2026-05-15 12:03:04` 계좌 조회는 정상 완료됨
- 바로 뒤 `2026-05-15 12:03:05`에 새로운 `login_start`가 다시 발생함
- 이후 `login_automation_result`, `login_timeout`이 이어짐

이 로그는 "계좌는 이미 준비된 것처럼 보였지만 다른 경로에서 별도 로그인 흐름이 다시 열렸다"는 점을 보여준다. 이 부분은 별도 프로세스/별도 클라이언트 경로가 기존 세션을 재사용하지 못하고 있다는 강한 증거다.

## 사용자 기준 정상 시작 순서

초기 세션은 아래 5단계를 순서대로 통과해야 한다.

### 1. 키움 로그인

사용자가 봐야 할 상태:

- `connected=true`
- `server_mode=real`

사용자 메시지 원칙:

- 로그인 안 됐으면 "키움 로그인 필요"로 막아야 한다.
- 이미 로그인되어 있으면 새 로그인 창을 또 띄우면 안 된다.

### 2. 계좌 선택

사용자가 봐야 할 상태:

- `resolved_account_no`가 비어 있지 않음

사용자 메시지 원칙:

- 계좌가 여러 개인데 선택이 안 됐으면 "계좌를 먼저 선택"으로 막아야 한다.
- 로그인은 되어 있어도 계좌가 안 잡히면 바로 시작 버튼을 활성화하면 안 된다.

### 3. 4자리 계좌 비밀번호 적용

사용자가 봐야 할 상태:

- `password_configured=true`

사용자 메시지 원칙:

- 비밀번호가 없으면 "계좌 조회/주문용 비밀번호 적용 필요"로 막아야 한다.
- 이 단계는 로그인 완료와 별개 상태로 보여줘야 한다.

### 4. 계좌 조회 완료

사용자가 봐야 할 상태:

- `auth_status=ready`
- `financial_snapshot_ready=true`
- 예수금/주문가능금액이 실제 숫자로 보임

사용자 메시지 원칙:

- 로그인은 됐지만 예수금 조회가 안 되면 "계좌 준비 완료"로 보이면 안 된다.
- 이 단계에서 실패하면 먼저 계좌 조회 재시도, 그 다음에만 계좌 비밀번호 창 안내로 가야 한다.

### 5. 시작 전 스캔 갱신

사용자가 봐야 할 상태:

- 오래된 스캔이면 새 스캔 실행
- 새 스캔이 끝나면 `scan_refresh_in_progress=false`
- 그 다음에만 엔진 시작

사용자 메시지 원칙:

- 이 단계는 "주문 시작 전 준비 작업"으로 보여야 한다.
- 여기서 로그인 창이 다시 뜨면 안 된다.
- 실패하면 "스캔 갱신 실패"로 멈추고, 로그인 중복 시도 없이 원인만 보여줘야 한다.

## 사용자 시나리오별 기대 동작

### 시나리오 A. 처음 켜는 경우

1. 로그인
2. 계좌 선택
3. 비밀번호 적용
4. 계좌 조회
5. 시작 전 스캔
6. 엔진 시작

### 시나리오 B. 이미 키움에 로그인된 상태에서 시작하는 경우

1. 기존 로그인 세션 재사용
2. 계좌/비밀번호/예수금만 확인
3. 필요 시 스캔만 갱신
4. 엔진 시작

이 경우 새 로그인 창이 뜨면 버그다.

### 시나리오 C. 자동시작인 경우

1. API 서버 health 확인
2. 계좌 refresh
3. 계좌 상태 ready 확인
4. 자동매매 상태 확인
5. 시작 요청

현재 `C:\DeVelop\KIWOM\scripts\conditional_real_autotrade_start.ps1`도 이 순서를 따른다. 하지만 마지막 시작 API 안에서 다시 계좌 갱신과 스캔 갱신이 별도로 돌아서, 수동 시작과 같은 중복 문제가 반복될 수 있다.

### 시나리오 D. 로그인은 되어 있지만 계좌 설정이 안 된 경우

이 경우는 시작이 아니라 "준비 미완료"여야 한다.

사용자에게 보여야 하는 메시지:

- 계좌 선택 필요
- 4자리 비밀번호 적용 필요
- 계좌 조회 필요

보이면 안 되는 메시지:

- 엔진 시작 가능
- 스캔 갱신 중
- 주문 시작 중

## 왜 같은 이슈가 반복되는가

### 원인 1. 로그인 경로가 하나가 아니라 셋 이상이다

실제 코드상 로그인 관련 진입점이 나뉘어 있다.

- `C:\DeVelop\KIWOM\platform\api\account_bundle_cli.py`
  - `action == "connect"`일 때 `client.login()` 호출
  - `action == "show_account_window"` 또는 일반 bundle 경로에서 `client.ensure_login()` 호출
- `C:\DeVelop\KIWOM\scripts\run_real_scan.py`
  - 시작 전 스캔에서 `client.ensure_login()` 호출
- `C:\DeVelop\KIWOM\platform\api\web_shell_service.py`
  - `connect_account_api()` 마지막에 `_ensure_primary_client_login()`을 다시 호출할 수 있음
  - `start_autotrade()`는 시작 직전에 `refresh_account_overview()`와 `_refresh_scan_before_real_start_if_needed()`를 다시 호출함

즉, 사용자는 한 번만 로그인했다고 생각하지만 내부적으로는 helper, primary client, scan script가 각자 "내가 로그인해야 하나?"를 따로 판단한다. 이 구조에서는 한 경로가 끊기거나 타임아웃이 나면 다른 경로가 다시 로그인 창을 띄울 가능성이 높다.

### 원인 2. 시작 전 스캔은 별도 프로세스인데, 상태는 문자열만 남긴다

`C:\DeVelop\KIWOM\platform\api\web_shell_service.py`에서 시작 전 스캔은 `subprocess.run(...)`으로 `C:\DeVelop\KIWOM\scripts\run_real_scan.py`를 실행한다.

이때 상태 파일에는 다음만 저장된다.

- `last_start_scan_refresh_attempt_at`
- `last_start_scan_refresh_status`
- `last_start_scan_refresh_error`

당시 문제는 UI 요약에서 `scan_refresh_in_progress`를 사실상 `last_start_scan_refresh_status == "running"`만 보고 계산한다는 점이었다. 실제 프로세스 PID, heartbeat, 완료 시각 검증이 없어서 프로세스가 이미 죽었어도 `running`이 남으면 UI는 계속 "스캔 중"으로 보일 수 있었다.

현재 코드는 이 부분을 일부 완화했다.

- refresh lock을 함께 확인한다.
- orphaned `running` 상태는 `interrupted`로 정리한다.

따라서 이 섹션은 현재 동작 설명이라기보다, 왜 해당 보호 로직이 들어갔는지에 대한 역사적 원인 분석으로 읽는 것이 맞다.

이번 실제 상태도 여기에 해당한다.

### 원인 3. 연결 상태의 단일 진실 원천이 없다

`get_account_auth_status()`는 live probe와 cached snapshot을 섞어서 보여준다. 그래서 다음이 동시에 일어날 수 있다.

- 캐시상으로는 `ready`
- helper 쪽은 끊김
- 다른 프로세스는 다시 로그인 시도
- UI는 잠깐 연결됨으로 보였다가 다시 로그인 문제 발생

사용자 입장에서는 "분명 로그인돼 있었는데 왜 또 로그인하지?"로 보일 수밖에 없다.

### 원인 4. `prepare`와 `start`의 책임이 겹친다

`prepare`는 아래를 담당한다.

- 연결 확인
- 필요 시 connect
- 계좌 refresh
- 필요 시 account window

그런데 `start`도 real 모드에서는 다시 아래를 수행한다.

- `refresh_account_overview()`
- 필요 시 live sync
- `run_real_scan.py` 기반 스캔 갱신

즉, 사용자가 이미 준비를 마쳤다고 생각해도 시작 버튼을 누르는 순간 또 다른 준비 루틴이 열린다. 그래서 "준비는 성공했는데 시작에서 다시 로그인 이슈가 남"는 현상이 반복된다.

### 원인 5. TR 타임아웃이 세션 재로그인으로 이어진다

현재 로그에는 `opt10075` 조회 타임아웃 뒤에 `login_start`가 이어진 기록이 있다. 이 흐름은 "일부 TR 실패"가 "세션 전체가 끊겼다"로 해석되거나, 다른 경로가 별도 클라이언트에서 연결 상태를 다시 확인하며 재로그인을 시작할 수 있음을 보여준다.

즉, 타임아웃 복구가 "현재 세션 재사용"이 아니라 "다시 로그인 시도" 쪽으로 기울어져 있다.

## 현재 사용자 경험 문제를 한 문장으로 요약하면

초기 세션이 하나의 상태 머신으로 통제되지 않고, 여러 프로세스가 각자 로그인/준비/스캔을 따로 수행하기 때문에 같은 버튼을 눌러도 내부 경로가 달라지고 그때마다 로그인 중복, 준비 상태 꼬임, 죽은 진행 상태가 반복된다.

## 사용자 관점에서 필요한 제품 동작

### 반드시 보장되어야 할 규칙

1. 이미 로그인된 상태에서는 어떤 버튼도 새 로그인 창을 띄우지 않아야 한다.
2. 계좌 미선택, 비밀번호 미적용, 예수금 미조회 상태는 명확히 구분되어야 한다.
3. 시작 전 스캔은 기존 실서버 세션을 재사용해야 한다.
4. 스캔 프로세스가 죽었으면 `running` 상태를 자동 정리해야 한다.
5. `prepare` 완료 후 `start`는 같은 준비를 다시 반복하지 않거나, 반복하더라도 로그인 없이 이어져야 한다.

### 추천 상태 머신

1. `DISCONNECTED`
2. `LOGGED_IN`
3. `ACCOUNT_SELECTED`
4. `PASSWORD_CONFIGURED`
5. `ACCOUNT_READY`
6. `SCAN_REFRESHING`
7. `READY_TO_START`
8. `RUNNING`
9. `ERROR_RECOVERY`

각 단계는 하나의 진입점만 가져야 하고, 다음 단계로 넘어갈 때 이전 단계의 부수 프로세스를 정리해야 한다.

## 운영자가 지금 봐야 할 로그와 파일

- 상태 파일
  - `C:\DeVelop\KIWOM\cache\autotrade_state.json`
- 로그인/연결 로그
  - `C:\DeVelop\KIWOM\cache\debug\kiwoom_client.jsonl`
- 계좌 해석/조회 로그
  - `C:\DeVelop\KIWOM\cache\debug\account_service.jsonl`
- 자동매매 루프 로그
  - `C:\DeVelop\KIWOM\cache\debug\autotrade_loop.jsonl`
- 자동시작 로그
  - `C:\DeVelop\KIWOM\tmp\conditional_real_autotrade_start_YYYY-MM-DD.log`
- 준비 스크립트 로그
  - `C:\DeVelop\KIWOM\tmp\prepare_kiwoom_account_session_YYYY-MM-DD.log`

## 다음 수정 우선순위

1. 시작 전 스캔이 별도 로그인 프로세스를 띄우지 못하게 막기
2. `last_start_scan_refresh_status=running` 고착 상태를 PID 또는 heartbeat 기준으로 자동 정리하기
3. helper session, primary client, scan process의 연결 상태를 하나의 세션 상태로 통합하기
4. `prepare`와 `start`의 중복 준비 단계를 분리하거나 idempotent하게 만들기
5. TR timeout을 재로그인으로 바로 연결하지 말고, 먼저 동일 세션 재시도와 상태 복구로 처리하기

이 다섯 가지를 정리하지 않으면, 사용자는 앞으로도 "로그인돼 있었는데 또 로그인 뜸", "엔진은 멈췄는데 스캔 중이라고 나옴", "자동시작이 계좌 준비 직전/직후에 다시 꼬임" 문제를 반복해서 겪게 된다.
