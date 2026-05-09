# desktop-runtime IMPLEMENTATION

## TOP

### 현재 구조

- 진입점: `app.py`
- 조립: `app/bootstrap/container.py`
- 실제 흐름 집중 지점: `app/bootstrap/main_window.py`

### 설계 원칙

1. `MainWindow`는 UI 조립과 이벤트 라우팅 중심으로 유지한다.
2. 긴 워크플로우는 coordinator/service 객체로 빼낸다.
3. 외부 상태는 화면에서 직접 계산하지 않고 서비스 결과를 소비한다.

### 주요 결합 지점

- 로그인/계좌 동기화
- 유니버스 재구성
- 스캔 시작/완료
- 추천 갱신
- 자동매매 타이머
- 포지션 모니터링

### 리팩터링 방향

- `MainWindow -> workflow coordinator -> domain/application service`

## MID-DR-001

예상 분리 대상:

- `scan_run_coordinator`
- `autotrade_run_coordinator`
- `account_sync_coordinator`

## BOTTOM

주의:

- 데스크톱 이벤트 순서가 바뀌면 회귀가 크므로 단계별 smoke 검증을 남긴다.
