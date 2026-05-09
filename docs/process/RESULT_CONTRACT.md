# KIWOM Result Contract

이 문서는 KIWOM 프로젝트에서 기능 사이를 연결하는 핵심 파일/응답 계약과 테스트 산출물 규칙만 짧게 정리한다.

## 공통 원칙

1. 내부 계산 모델과 외부 JSON 계약을 구분한다.
2. 외부 계약은 필드명, 타입, 필수 여부, enum 값을 우선 고정한다.
3. 필드 추가/삭제/의미 변경이 있으면 코드와 함께 이 문서를 갱신한다.

## 공통 실행 결과 경로

```text
output/runs/<run_id>/
```

## 공통 run-summary

```json
{
  "run_id": "<RUN_ID>",
  "task_id": "<TASK_ID>",
  "started_at": "<ISO_DATETIME>",
  "finished_at": "<ISO_DATETIME>",
  "duration_sec": 0,
  "modules": ["scan-analysis"],
  "status": "success | warning | failed | blocked",
  "overall_passed": true,
  "git_rev": "<OPTIONAL_SHA>",
  "summary": "<SHORT_TEXT>"
}
```

## 공통 output 파일

### `data-summary.json`

```json
{
  "snapshot_items": 0,
  "watchlist_count": 0,
  "event_cache_count": 0,
  "universe_total": 0,
  "daily_cache_files": 0,
  "stale_flags": []
}
```

### `contract-report.json`

```json
{
  "snapshot_schema_ok": true,
  "event_payload_schema_ok": true,
  "watchlist_schema_ok": true,
  "universe_schema_ok": true,
  "violations": []
}
```

### `api-report.json`

```json
{
  "endpoints": [
    {
      "path": "/api/scan/results",
      "status_code": 200,
      "ok": true,
      "latency_ms": 0,
      "response_shape_valid": true
    }
  ]
}
```

### `desktop-report.json`

```json
{
  "scan_completed": true,
  "scan_result_count": 0,
  "rs_group_count": 0,
  "chart_payload_valid": true,
  "autotrade_state": "STOPPED",
  "warnings": []
}
```

### `artifacts.json`

```json
{
  "screenshots": [],
  "logs": [],
  "samples": []
}
```

## 핵심 데이터 계약

### 1. Recommendation Snapshot File

파일: `cache/latest_scan.json`

```json
{
  "schema_version": 3,
  "scanned_at": "<ISO_DATETIME>",
  "weights": {
    "rs": 50.0,
    "pattern": 35.0,
    "quality": 15.0
  },
  "items": []
}
```

필수 규칙:

- 저장 스냅샷 JSON은 `group`, `pattern` 키를 사용한다.
- 앱 내부 read model/dataclass에서는 `group_key`, `pattern_name`을 사용한다.
- 계산 불가 값은 `null`, 실제 0은 `0`
- `trade_plan`은 nullable object이며 있으면 실행 힌트까지 함께 저장한다.

### 2. Scan Result Row

API/파일 공통 읽기 모델의 최소 필드:

```json
{
  "code": "005930",
  "name": "삼성전자",
  "group": "반도체",
  "signal_state": "BULLISH_CANDIDATE | BEARISH_WATCH | BREAKDOWN | NEUTRAL",
  "ma_status": "BULLISH | MIXED | INSUFFICIENT",
  "pattern": "EARLY_TURN | TIGHT_BASE | BREAKOUT_READY | UP_CHANNEL | EXTENDED | WEAK_MIXED | NONE",
  "pattern_score": 0.0,
  "rs_score": 0.0,
  "similarity": null,
  "warnings": []
}
```

### 3. Event Payload

파일: `cache/event_cache.json`

```json
{
  "items": {
    "005930": {
      "cached_at": "<ISO_DATETIME>",
      "payload": {
        "code": "005930",
        "name": "삼성전자",
        "last_updated_at": "<ISO_DATETIME>",
        "last_event_summary": "",
        "event_direction": "positive | neutral | negative",
        "event_severity": 0,
        "direct_events": [],
        "sector_events": [],
        "macro_events": [],
        "risk_tags": [],
        "catalyst_tags": []
      }
    }
  }
}
```

필수 규칙:

- top-level 캐시는 종목코드별 `items` 맵 구조를 사용한다.
- 시간은 ISO 8601
- 외부 원본 날짜는 필요 시 `raw_*` 필드로 별도 보관
- `event_direction`, `event_severity`, `event_type`은 enum 고정

### 4. AutoTrade Candidate

```json
{
  "code": "005930",
  "group_key": "반도체",
  "entry_min": 0.0,
  "entry_max": 0.0,
  "stop_loss": 0.0,
  "target_1": 0.0,
  "target_2": 0.0,
  "risk_reward_1": 0.0,
  "execution_status": "now | wait | chase_forbidden",
  "block_reason": null,
  "reference_price": 0.0,
  "as_of": "<ISO_DATETIME>"
}
```

### 5. Position Snapshot

```json
{
  "code": "005930",
  "qty": 0,
  "avg_price": 0.0,
  "current_price": 0.0,
  "unrealized_pct": 0.0,
  "group_key": "반도체",
  "partial_taken": false,
  "status": "OPEN | CLOSED | STOPPED",
  "updated_at": "<ISO_DATETIME>"
}
```

### 6. Order Event

```json
{
  "order_id": "<ID>",
  "action": "BUY | SELL | CANCEL",
  "code": "005930",
  "qty": 0,
  "requested_price": 0.0,
  "filled_price": null,
  "status": "REQUESTED | FILLED | PARTIAL | REJECTED",
  "reason": "",
  "realized_pnl": null,
  "ts": "<ISO_DATETIME>",
  "mode": "paper | real"
}
```

## 우선 검증 대상 API

- `/api/meta/snapshot`
- `/api/meta/filters`
- `/api/scan/results`
- `/api/stocks/{code}`
- `/api/stocks/{code}/chart`
- `/api/watchlist/{user}/signals`
- `/api/autotrade/summary`
- `/api/dashboard`

## 상태 의미

- `success`: 완료 조건 충족
- `warning`: 기능은 동작하나 후속 확인 필요
- `failed`: 실패
- `blocked`: 사용자 결정 또는 외부 조건 필요
