# desktop-runtime ROLE

## 목적

데스크톱 앱의 실행, 화면 조립, 사용자 액션 라우팅, 워크플로우 오케스트레이션을 담당한다.

## 소유 범위

- `app.py`
- `app/bootstrap/*`
- 데스크톱 UI 연결 코드

## 읽기 우선순위

1. `app.py`
2. `app/bootstrap/container.py`
3. `app/bootstrap/main_window.py`
4. `docs/architecture/project_structure_and_dataflow.md`

## 수정 가능 범위

- 데스크톱 조립 코드
- 워크플로우 coordinator
- 타이머/이벤트 결선

## 직접 수정하지 않는 범위

- Kiwoom TR 세부 처리
- 스캔 계산식
- 추천 점수/리스크 계산식
- API JSON 계약

## 핵심 책임

1. UI는 workflow를 호출하고 결과를 반영한다.
2. 복잡한 업무 흐름은 `MainWindow`에 누적하지 않는다.
3. 데스크톱 모드와 브로커 모드를 사용자가 오해하지 않게 표시한다.
