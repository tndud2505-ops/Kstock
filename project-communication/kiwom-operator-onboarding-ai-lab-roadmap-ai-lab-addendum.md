# AI Lab / Long-Term Provenance Addendum

## 운영자 관점 핵심 한 줄

- 장기 리서치와 AI Lab은 둘 다 실주문 엔진이 아니라, 서로 다른 목적의 `research-only / watch-only` 해석 레이어다.

## 1. 정보는 어디서 오는가

- 장기 리서치
  - `/api/longterm/summary`
  - `/api/longterm/themes`
  - `/api/longterm/theme-map`
  - `/api/longterm/evidence`
  - 실제 바닥 입력은 all_stocks, current universe, 12개월 daily cache, taxonomy, evidence packs

- AI Lab
  - `/api/research-lab/summary`
  - `/api/stocks/{code}/events`
  - `/api/stocks/{code}/intel`
  - 실제 바닥 입력은 최근 이벤트 보관함, 공용 형식으로 정리한 연구 항목, 추가 확인 대기 목록, 후보 종목 묶음, 로컬에 복사해 둔 upstream 참고 저장소 상태

## 2. API인지 LLM인지

- API / provider 층
  - 뉴스, 공시, long-term summary, evidence, theme map 같은 원천/요약 응답을 공급한다.
  - 이 층은 원문과 기본 필드를 주지, 운영용 판정을 대신 내려주지 않는다.

- 규칙 집계 층
  - `event_cache_count`: 최근 모아 둔 이벤트 수
  - `candidate_count`: 현재 후보 종목 수
  - `official_item_count`: 공식 근거로 분류된 항목 수
  - `watch_only_item_count`: 추적만 하고 점수/주문에 쓰지 않는 항목 수
  - `source_tier` 기반 그룹 수: 출처 등급별 묶음 수
  - `mapping_tier`, `score_state`, `review_bucket`처럼 운영 판정에 가까운 값도 여기서 붙는다.
  - 이런 값은 모델 예측이 아니라 운영용 집계값이다.

- heuristic digest 층
  - `event_regime`: 이벤트 분위기 분류
  - `headline`: 제목 한 줄
  - `summary`: 짧은 요약
  - `operator_note`: 운영자 메모
  - 현재 구현 기준으로는 실시간 외부 LLM 호출보다 내부 요약 로직에 가깝다.

- LLM / FinGPT 성격 층
  - 지금은 live execution보다 설명 톤과 task inventory 참고축에 가깝다.
  - 실주문과 직접 연결되어 있지 않다.

## 3. 장기 리서치는 무엇을 어떻게 분류하나

- 먼저 말 바꾸기
  - `source tier` = 출처 신뢰도 등급
  - `theme map` = 테마 연결표
  - `score_input_ready` = 점수 반영 가능
  - `official_but_not_ready` = 공식 근거는 있으나 연결 보강 필요
  - `watch_only` = 관찰 전용

- source tier
  - official
  - government
  - exchange
  - disclosure
  - semi_official
  - major_news
  - other

- 근거 1건에 실제로 붙는 값
  - `published_at`: 언제 나온 자료인지
  - `affected_industries`: 어떤 산업에 영향이 가는지
  - `affected_sub_industries`: 더 세부적으로 어디인지
  - `affected_codes`: 어떤 종목이 직접 연결되는지
  - `reference_codes`: 참고만 되는 연결 종목인지
  - `theme_id / theme_name`: 어떤 테마로 묶을지
  - `mapping_tier`: 직접 수혜 / 밸류체인 수혜 / 참고용 중 무엇인지

- score state
  - `score_input_ready`: 점수 계산 검토에 바로 올릴 수 있는 상태
  - `official_but_not_ready`: 공식 근거는 있지만 연결 정보 보강이 더 필요한 상태
  - `watch_only`: 추적은 하되 점수/주문 판단에 직접 쓰지 않는 상태

- review bucket
  - `core_review`
  - `watch_review`
  - `risk_review`
  - `data_check`

- 활용
  - 공식 근거 + 날짜 + 산업/종목 연결이 다 맞으면 점수 계산 검토 후보가 된다.
  - 공식 근거라도 연결 정보가 비면 `official_but_not_ready`로 남는다.
  - 뉴스, 정치, rumor는 기본적으로 `watch_only`다.
  - 테마 쪽에는 official evidence 수, watch evidence 수, mapping tier 수가 쌓인다.
  - 종목 쪽에는 linked themes, official evidence 수, watch evidence 수, direct beneficiary 여부가 쌓인다.

## 3A. 장기 화면 탭은 지금 이렇게 읽는다

- `RS / CTX`: 점수와 흐름을 보는 연구용 메인 판
- `Themes & Evidence`: 감시 중인 테마, 연결 관계, 공식 근거를 같이 읽는 통합 watch board
- `Candidate Board`: ready-now / taxonomy blocked / daily-cache blocked를 보는 확장 상태판
- 즉 지금 구조는 탭 수를 늘리기보다 "무슨 역할의 판인가"를 분명히 하는 방향이다.

## 4. AI Lab은 무엇을 어떻게 분류하나

- 먼저 말 바꾸기
  - `event_regime` = 이벤트 분위기 요약
  - supportive = 호재 쪽이 더 많은 상태
  - caution = 악재 쪽이 더 많은 상태
  - mixed = 호재/악재가 섞인 상태
  - quiet = 이벤트 정보가 거의 없는 상태

- 원천 사건 분해
  - direct events
  - sector events
  - macro events

- AI Lab이 직접 만드는 값
  - 최근 이벤트 수
  - 출처 구성이 어떻게 섞였는지
  - freshness 상태
  - 이벤트 분위기 요약

- AI Lab이 직접 만들지 않는 값
  - source tier의 원판정
  - mapping tier의 원판정
  - 점수 반영 가능 / 보강 필요 / 관찰 전용의 원판정
  - 산업/종목/테마 연결의 원생성

- 설명용 상태
  - `event_regime`
    - supportive
    - caution
    - mixed
    - quiet
  - `freshness_status`
    - fresh
    - aging
    - stale
    - no_event_data

- 활용
  - 운영자에게 제목 한 줄, 짧은 요약, 운영자 메모를 보여준다.
  - watch-only 메모를 더 읽기 쉽게 만든다.
  - order path를 열거나 막는 최종 권한은 갖지 않는다.

## 4A. 90% 감사 범위는 왜 좁혀서 시작하나

- 현재 구조는 전 기사 전체 90%를 보장하는 구조가 아니다.
- 먼저 audited 90%를 노리는 대상:
  - 공시
  - 반복 issuer 이벤트
  - issuer가 명확한 공식 업데이트
- review-first로 남기는 대상:
  - mixed-issuer narrative
  - methodology reference
  - weak-signal row
- 즉 AI Lab `매핑 감사`는 "자동 만능 매칭"을 약속하는 화면이 아니라, 범위를 고정해서 감사 강도를 올리는 화면이다.

## 4B. Bridge-upgrade queue가 뜻하는 것

- `매핑 감사`의 bridge-upgrade queue는 공식 근거를 실제 분류 bridge로 승격시키는 작업면이다.
- 읽는 순서는 대체로:
  - news-topic seed
  - taxonomy 연결
  - code 연결
- 이 큐는 모든 종목을 수동으로 붙이자는 뜻이 아니라, official candidate부터 구조화해 자동 매칭 범위를 넓히자는 뜻이다.

## 4C. Official bridge taxonomy는 무엇이 달라졌다는 뜻인가

- `KRX / KIND / OpenDART` 3건은 이제 설명용 source 힌트가 아니라 등록된 official bridge topic이다.
- `market_breadth_official`
  - broader market context
- `issuer_notice_official`
  - initial 90% scope
- `issuer_filing_official`
  - initial 90% scope
- 즉 운영자는 `issuer_notice_official / issuer_filing_official`을 먼저 bridge-upgrade 대상이라고 읽고, `market_breadth_official`은 market-wide context로 읽으면 된다.

## 4D. Official topic rollup과 issuer 승격 규칙

- `Official topic rollup`은 official evidence를 한 줄씩 세는 대신 topic backlog로 읽게 만든다.
- topic별로 바로 보는 값:
  - total rows
  - `in-scope / total`
  - `fallback-derived`
  - taxonomy target
  - next action
- issuer-clear official row는 제목 정보만으로도 일부 승격될 수 있다.
  - `exact-code`: 제목에 6자리 종목코드가 직접 있는 경우
  - `alias-match`: 코드가 없어도 현재 후보 유니버스에서 종목명이 유일하게 맞는 경우
- 이 규칙의 목적은 모든 종목을 수동 태깅하는 것이 아니라, official bridge coverage를 먼저 높이는 것이다.

## 5. 지금 나오면 안 되는 것

- LLM summary -> live order execution
- AI Lab -> order submit
- rumor -> score input promotion
- FinRL -> live trading bridge

## 5A. 단기 실주문 guardrail은 무엇이 다른가

- 장기 리서치와 AI Lab은 여전히 `research-only / watch-only`이며 order submit 권한이 없다.
- short-term 실주문 경로는 "항상 disabled"가 아니라 Gateway live-submit을 명시 arming했을 때만 열린다.
- 이 arming은 추천 점수나 AI 설명과 분리된 운영자 승인 단계이며, `max_order_qty`, `max_order_value` 같은 hard cap을 함께 둬야 한다.
- readiness fail도 한 가지 뜻이 아니다. live-submit 잠금 때문에 막힌 것인지, 이미 살아 있는 working order 때문에 경고가 뜨는 것인지 구분해서 읽어야 한다.

## 6. 주기 감각

- Long-Term summary cache poll: 120초
- Long-Term auxiliary layers: 300초
- AI Research Lab summary refetch: 120초
- 종목 이벤트 캐시 freshness 감각: 약 30분
- weekly issue sync 기준 시각: 수요일 18:10 KST

## 7. 발표할 때 강조할 문장

- "이 화면은 AI가 직접 사라고 말하는 화면이 아니라, 어떤 데이터가 어디서 왔고 지금 어느 검토 단계에 있는지를 운영자에게 설명하는 화면입니다."

## 8. 문서와 하네스는 어떻게 믿어야 하나

- 먼저 믿는 현재 규칙:
  - `AI_CONTEXT.md`
  - `docs/PROJECT_MAP.md`
  - `docs/process/OPERATING_SYSTEM.md`
  - `docs/strategy_memory/STRATEGY_CATALOG.md`
  - `docs/daily_history/INDEX.md`

- `.harness/`의 의미:
  - validator, review, result, skill/routing candidate를 담는 얇은 작업 보조층이다.
  - durable strategy memory나 결정 기록의 원천이 아니다.
  - routine 성공 검증마다 결과 파일을 남기지 않는다.

- post-review capture 기본값:
  - review/result 저장은 auto-create 추천 또는 명시 `-SaveReview` / `-SaveResult`가 있을 때만 한다.
  - daily history 기록은 `-UpdateDailyHistory`가 있을 때만 한다.

- `docs/archive/superpowers/`의 의미:
  - 완료된 Superpowers plan/spec/prompt 이력이다.
  - 현재 시스템 동작을 설명하는 문서로 바로 믿지 않는다.
  - 필요한 교훈은 core docs에 흡수된 내용만 현재 규칙으로 읽는다.

- 발표할 때 한 줄:
  - "하네스는 검증 작업대, archive는 과거 계획 이력, core docs가 현재 운영 규칙입니다."
