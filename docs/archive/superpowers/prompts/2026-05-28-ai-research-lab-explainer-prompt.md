# AI Research Lab Explainer Prompt

아래 요구를 기준으로 `AI Research Lab` 탭을 설명형 운영 UI로 완성한다.

## Goal

`AI Research Lab`을 단순 상태 카드 모음이 아니라, 운영자가 다음 내용을 바로 이해하는 화면으로 바꾼다.

- 무엇을 위해 AI를 쓰는지
- 어떤 데이터를 모으는지
- 어떤 값이 AI 결과인지 / 규칙 기반 집계인지
- 강화학습은 어디에 있고 왜 아직 운영 경로에 안 붙는지
- 실주문과 왜 분리되는지

## Product Intent

- `Long-Term Research`는 연구 판단 화면이다.
- `AI Research Lab`은 AI 도구 / 모듈 / 설명 계층 현황판이다.
- 두 화면은 같은 `research_shared` 데이터를 읽을 수 있지만, 역할은 섞지 않는다.
- `AI Research Lab`은 예측 엔진처럼 보이면 안 되고, 정보 구조화 + 운영자 설명 + paper-only 연구 분리 원칙이 선명해야 한다.

## Must Keep

- `watch_only=true`
- `order_link_allowed=false`
- `paper_only=true`
- 실주문 / 브로커 / 리스크 / 실행 경로는 변경 금지

## Required Copy Themes

- 한국어 중심으로 쓴다.
- 영어 용어는 `FinNLP`, `FinGPT`, `FinRL`, `paper-only`, `watch-only`처럼 꼭 필요한 고유명사만 남긴다.
- 운영자 관점으로 설명한다.
- “AI가 하는 일 / AI가 하지 않는 일”을 분명히 적는다.

## Required Data Explanation

화면에서 최소한 아래 내용을 직접 설명해야 한다.

1. 어떤 데이터를 모으는가
- 종목별 이벤트 묶음
- 뉴스 / 공시 기반 구조화 결과
- 장기 리서치 근거
- 이슈 큐
- 테마 연결 정보
- upstream snapshot

2. 어떤 값을 계산하는가
- 이벤트 캐시 수
- 장기 후보 수
- 공용 연구 항목 수
- 근거 항목 수
- 이슈 큐 수
- 마지막 갱신 시각

3. 무엇이 AI인가
- 텍스트 구조화
- 요약 / 설명 / 운영자 메모 생성

4. 무엇이 AI가 아닌가
- 단순 개수 집계
- snapshot 존재 여부
- 후보 수 / 근거 수 / 큐 수 같은 규칙 기반 집계

5. 강화학습은 어디에 있는가
- FinRL 계열은 `paper-only`
- 현재는 연구 inventory / 메모 / 분리 이유 설명까지만
- 실주문 경로에는 연결하지 않음

## Recommended Sections

- Hero 설명
- 이 탭의 원리
- 현재 계산하는 값
- AI와 비AI의 경계
- 원본 저장소 현황
- 모듈 상태
- 강화학습은 지금 어디까지 왔나
- 운영 가드레일
- 한 줄 정리

## Owned Files

- `C:\DeVelop\Stock_Trading\KIWOMWEB\src\pages\ResearchLabPage.tsx`
- `C:\DeVelop\Stock_Trading\KIWOMWEB\src\types\researchLab.ts`
- `C:\DeVelop\Stock_Trading\KIWOMWEB\src\styles\global.css`
- `C:\DeVelop\Stock_Trading\tests\test_ai_intel_contract.py`

## Read First

- `C:\DeVelop\Stock_Trading\AI_CONTEXT.md`
- `C:\DeVelop\Stock_Trading\docs\PROJECT_MAP.md`
- `C:\DeVelop\Stock_Trading\docs\process\OPERATING_SYSTEM.md`
- `C:\DeVelop\Stock_Trading\docs\superpowers\plans\2026-05-28-research-shared-layer-plan.md`
- `C:\DeVelop\Stock_Trading\domains\research_shared\research_shared_service.py`

## Do Not Touch

- live order path
- broker execution path
- risk gates
- account / order mutation logic

## Verification

- `.\.venv\Scripts\python.exe -m unittest tests.test_ai_intel_contract`
- `cd KIWOMWEB && npm run typecheck`
- `cd KIWOMWEB && npm run build`
- `http://127.0.0.1:8000/api/research-lab/summary`
- `http://127.0.0.1:8000/research-lab`

## Report Format

- 이미 된 것
- 이번에 바꾼 것
- fresh verification evidence
- 남은 실제 리스크
