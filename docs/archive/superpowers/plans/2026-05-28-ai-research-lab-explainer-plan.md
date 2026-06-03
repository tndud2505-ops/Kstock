# AI Research Lab Explainer UI Plan

## Goal

`AI Research Lab` 탭을 단순 상태판이 아니라, 운영자가 바로 이해할 수 있는 설명형 화면으로 바꾼다.

- 어떤 데이터를 모으는지
- 어떤 값이 AI 결과인지 / 규칙 기반 집계인지
- FinNLP / FinGPT / FinRL이 각각 어디에 쓰이는지
- 강화학습이 왜 아직 `paper-only`인지
- 실주문과 왜 분리되는지

## Constraints

- `watch_only=true` 유지
- `order_link_allowed=false` 유지
- `paper_only=true` 유지
- 실주문 / 브로커 / 리스크 / 실행 경로는 변경하지 않는다
- 영어 위주 카피를 한국어 중심으로 바꾼다

## Implementation Steps

1. `ResearchLabPage.tsx`를 설명형 레이아웃으로 재구성한다.
2. `researchLab.ts` 타입에 공용 연구 집계 필드를 반영한다.
3. `global.css`에 설명형 섹션 레이아웃과 반응형 규칙을 추가한다.
4. `tests/test_ai_intel_contract.py`의 화면 토큰 검증을 새 카피에 맞춘다.
5. `127.0.0.1:8000` 실서버에서 실제 렌더와 API 응답을 다시 확인한다.

## Expected UI Sections

- 상단 요약: 운영 범위, 캐시 수, 후보 수, 공용 연구 항목 수
- 이 탭의 원리: 데이터 수집, AI 역할, 비AI 집계, RL 위치
- 현재 계산하는 값: 이벤트 구조화, 운영자 설명, 공용 연구 항목, RL 연구 위치
- AI와 비AI의 경계
- 원본 저장소 현황
- 모듈 상태
- 강화학습은 지금 어디까지 왔나
- 운영 가드레일
- 한 줄 정리

## Verification

- `.\.venv\Scripts\python.exe -m unittest tests.test_ai_intel_contract`
- `cd KIWOMWEB && npm run typecheck`
- `cd KIWOMWEB && npm run build`
- `http://127.0.0.1:8000/api/research-lab/summary`
- `http://127.0.0.1:8000/research-lab`
- `output/ui_checks/research_lab_explainer_8000.png`
