# Scan Analysis Implementation Notes

## TOP

### 현재 구조

- 수집: `market_data_collector_infra.py`
- 분석: `analysis_logic_domain.py`
- 시그널: `signal_logic_domain.py`
- 필터: `filter_logic_domain.py`
- 서비스 진입점: `scan_service_application.py`

### 설계 원칙

1. 브로커 원본 데이터는 정규화 후 사용한다.
2. 분석 결과와 조회 결과를 구분한다.
3. 자유로운 `feature_dict`는 유지하되 핵심 필드는 점진적으로 명시화한다.

### 핵심 계약

- `CollectedSymbolData`
- `AnalysisResult`
- `MainRowData`

### 차트 조건의 중첩과 대표분류 호환 (2026-09-19)

`shared/analysis/chart_setups.py::evaluate_chart_setups()`는 기존 수치 조건을
모두 반환한다. `domains/scan/analysis_logic_domain.py::classify_pattern()`은
기존 우선순위의 첫 항목만 반환해 점수·후보·매매 사용처를 유지한다. 임계값이나
종가 기울기를 이평선 변화율로 바꾸지 않는다. 같은 관측을 여러 조건이 설명해도
새 가점은 없으며 `score_pattern`과 추천·진입·손절·매도 구현은 그대로다.

공개 export에서 동일 조건과 순수 패턴 검출을 사전 계산한다. 공개 스캐너에 없는
이평선 배열은 기존 `compute_ma_status`와 실제 공개 일봉으로 보완하고 출처를 기록한다.
상세 저장·해시·기준일 및 오류 계약은
[차트 분석 정본](../../../research/classic-chart-patterns.md)을 따른다.
공개 결과는 아직 매매엔진의 입력 원본이나 날짜별 연구 신호 테이프가 아니다.

## MID-SA-001

대표 검증 흐름:

- `get_daily`
- `CollectedSymbolData`
- `AnalysisResult`
- `ScanDecision`
- `MainRowData`

## BOTTOM

주의:

- 규칙식 튜닝은 작은 수치 변경도 추천/자동매매 전반에 파급된다.
