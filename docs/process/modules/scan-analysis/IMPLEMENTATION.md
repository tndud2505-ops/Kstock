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
