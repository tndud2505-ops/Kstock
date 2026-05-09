# desktop-runtime TASKS

## 현재 우선순위

### DR-001 MainWindow 오케스트레이션 분리

목표:

- `MainWindow`에서 자동매매, 스캔, 갱신 루프를 별도 coordinator로 분리한다.

완료 조건:

- `MainWindow`가 UI 이벤트 바인딩 중심으로 얇아진다.
- 자동매매 시작/정지 흐름이 별도 단위에서 테스트 가능해진다.

### DR-002 운영 상태 표시 강화

목표:

- paper/mock/real/미연결 상태를 화면에서 명확히 구분한다.

완료 조건:

- 브로커 미연결 상태를 성공 상태처럼 보이지 않게 만든다.

### DR-003 데스크톱 검증 결과 표준화

목표:

- 데스크톱 검증 결과를 `output/runs/<run_id>/desktop-report.json`으로 남긴다.

완료 조건:

- 최소 scan/autotrade/chart 상태가 리포트에 구조화된다.
