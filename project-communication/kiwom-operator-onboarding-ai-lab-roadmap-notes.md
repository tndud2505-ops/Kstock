# KIWOM 운영 로직과 장기 리서치 / AI Lab 설명 메모

## 발표 목적

- 이 자료는 코드 walkthrough가 아니라 운영자 온보딩 자료다.
- 핵심 질문은 세 가지다.
  - 무엇이 실주문 권한을 갖는가
  - 장기 리서치와 AI Lab은 어떤 정보를 어디서 읽는가
  - AI / 규칙 집계 / 사람 승인이 어디서 갈리는가

## Slide 01. 전체 개요

- recommendation, execution, long-term research, AI Lab은 한 프로젝트 안에 있지만 권한이 다르다.
- execution만 실주문 경로다.
- 장기 리서치와 AI Lab은 watch-only / paper-only 축이다.

## Slide 02. 기능별 읽는 법

- 이 HTML은 사건별 기록이 아니라 기능별 설명서로 읽어야 한다.
- 기본 탭 축은:
  - 정보 수집: 무엇을 언제 받는가
  - 계산 / 추천: 무엇을 다시 만드는가
  - 매매 / 실행: 무엇이 주문을 막거나 허용하는가
  - 정보 / 리서치: 어떤 원천과 분류를 쓰는가
  - AI / 설명: 어떤 설명이 보조 문장인가
- 특정 오류나 오늘 수정한 코드 이름보다 기능, 원리, 시간축을 먼저 제목에 둔다.

## Slide 03. 권한 구조

- recommendation은 후보와 점수를 만든다.
- execution은 live readiness, risk, pending을 확인한다.
- long-term research는 느린 review board다.
- AI Lab은 설명 가능한 연구 상태판이다.

## Slide 04. 용어 해석

- `industry turnaround`는 업황이 바닥을 지나 다시 좋아지는지 보는 말이다.
- `stock recovery`는 그 종목이 실제로 회복 흐름을 타는지 보는 말이다.
- `official event`는 공시, 거래소 자료, 정부/정책 자료처럼 공식 자료로 확인되는 사건이다.
- `source tier`는 출처 신뢰도 등급이다.
- `theme map`은 어떤 산업/종목이 같은 이슈로 묶이는지 보여주는 테마 연결표다.
- `event regime`는 호재/악재/혼합 같은 이벤트 분위기 요약이다.

## Slide 05A. 정보 수집 시간

- live quote는 현재가 판단에 쓰는 짧은 시간축이다.
- daily cache는 pattern, ranking, preclose score에 쓰는 긴 시간축이다.
- 현재가는 최신이어도 당일 고가, 저가, 거래량, 진행 중 일봉 형태가 늦을 수 있다.

## Slide 05B. 계산 갱신 원리

- 전 종목 장중 강제 refresh는 TR 부하가 커서 쓰지 않는다.
- 대신 계산 갱신 대상 우선순위를 둔다:
  - 보유종목
  - pending order 종목
  - preclose pullback 후보
  - 그룹 대표 종목
  - 남은 top bullish 후보
- `force_refresh=True`로 받은 fresh daily는 cached daily와 `date` 기준으로 merge하고, 같은 날짜 row는 최신 row로 교체한다.
- refresh 뒤에는 pattern, ranking, trade plan, preclose score를 다시 계산한다.

## Slide 05C. 추천과 실행 경계

- 추천 점수는 ranking input이지 주문 허가증이 아니다.
- 기본 weight는 RS 50, Pattern 35, Quality 15다.
- CTX는 알파 확정보다 chase-risk를 줄이는 defensive signal로 읽는 편이 맞다.
- `breakdown_follow`는 현재 long-only engine에서 watch-only다.

## Slide 05D. 매매 readiness

- 운영자가 자주 막히는 곳은 추천 품질보다 readiness다.
- 세션, Gateway, 인증, fresh candidate, fresh holdings, open-orders sync가 모두 맞아야 한다.
- `start_available / live_ready`를 추천 점수와 분리해서 봐야 한다.
- `capabilities.order_submit`이 기본 잠금일 수 있으므로, API 복구와 live-submit arming을 같은 단계로 보면 안 된다.
- readiness fail은 live-submit 잠금일 수도 있고, 이미 살아 있는 working order 잔존일 수도 있다.
- pending 주문은 filled와 다르며, 엔진 stop이 자동 취소를 의미하지 않는다.

## Slide 05E. 매매 영향과 한계

- pullback은 당일 고가 변화가 pullback 폭과 entry pocket을 바꿀 수 있다.
- breakout은 당일 고가, 박스 상단, 거래량 drift에 민감하다.
- rebound는 당일 저가와 rebound 폭이 늦으면 반등 강도가 좋아 보일 수 있다.
- preclose intraday는 종가 전 당일 candle과 volume 변화가 가장 중요하므로 preclose pullback을 refresh 우선순위에 둔다.
- 남는 한계는 전 종목 최신화가 아니라는 점이다. 대신 실매매와 가까운 종목부터 drift를 줄인다.

## Slide 05. 장기 리서치 역할

- 장기 리서치는 주문 엔진이 아니라 review priority 보드다.
- 업황이 다시 좋아지는지, 종목 자체가 회복 흐름을 타는지, 공식 자료로 확인된 사건이 있는지를 합쳐 본다.
- 높은 점수는 매수 신호가 아니라 더 읽을 가치가 있다는 뜻이다.

## Slide 06. 장기 정보 출처

- 장기 화면은 `/api/longterm/summary`, `/api/longterm/themes`, `/api/longterm/theme-map`, `/api/longterm/evidence`를 읽는다.
- 실제 핵심은 "근거 1건이 들어왔을 때 어떤 필드가 붙느냐"다.
- provider / 원문 입력은 뉴스, 공시, 정책, 거래소 자료, URL, 제목, 게시 시각을 준다.
- 내부 규칙은 source tier, source class, affected industries, affected codes, theme id, mapping tier를 붙인다.
- 그다음 점수 반영 가능 / 공식 근거는 있으나 연결 보강 필요 / 관찰 전용으로 나눈다.

## Slide 07. 장기 분류와 승격

- 장기 리서치는 먼저 근거 1건을 분류하고, 그다음 테마 보드와 종목 보드에 따로 반영한다.
- 테마 보드에서는 official evidence count, watch evidence count, source class counts, mapping tier counts를 본다.
- 종목 보드에서는 linked themes, official evidence 수, watch evidence 수, direct beneficiary 여부, review bucket을 본다.
- `score_input_ready`는 공식 출처, 날짜, 종목/산업 연결이 다 갖춰져 점수 계산 검토에 올릴 수 있는 상태다.
- `official_but_not_ready`는 공식 근거는 있지만 아직 종목/산업 연결 보강이 더 필요한 상태다.
- `watch_only`는 뉴스나 이슈를 계속 추적하되 바로 점수나 주문 판단에 쓰지 않는 상태다.

## Slide 07A. Long-Term 탭 읽는 법

- `RS / CTX`는 연구용 메인 판이다. 그룹 리더, 대분류 리더, 소분류 리더, 종목 흐름을 같이 본다.
- `Themes & Evidence`는 예전의 `Themes And Issues`, `Theme Network`, `Official Evidence`를 합친 watch board다.
- 즉 운영자는 테마/관계/공식 근거를 따로 탭 세 개로 오가며 읽는 대신, 한 흐름으로 같이 본다.
- `Candidate Board`는 확장 준비 상태를 읽는 판이다.

## Slide 08. 장기 운영 주기

- 현재 장기 유니버스는 1,142개이고 현실적 ceiling은 2,535개다.
- 운영은 주마다 최대 200개씩 검토 묶음을 고정하는 방식이다.
- summary는 120초, 보조 테마/근거 계층은 300초 주기로 다시 읽는다.
- 수요일 18:10 KST를 주간 이슈 정리의 기본 기준 시각으로 둔다.

## Slide 09. AI Lab 역할

- AI Lab은 예측 엔진이 아니라 설명 가능한 연구 상태판이다.
- 핵심은 장기 리서치가 만든 분류 결과를 다시 판정하지 않는다는 점이다.
- 보여주는 것은 event cache 수, candidate 수, recent research items, vendored upstream snapshot이다.
- 보여주지 않는 것은 주문 submit, 장기 점수 반영 상태의 원판정, AI의 즉시 실거래 판단이다.

## Slide 10. AI Lab과 장기 분리

- 장기 리서치는 `이 근거를 점수에 넣어도 되나`를 분류한다.
- AI Lab은 `이 근거와 최근 이벤트를 운영자가 빨리 읽게 어떻게 설명하나`를 맡는다.
- 장기 리서치가 source tier, mapping tier, score state를 만든다.
- AI Lab은 출처 구성, 최근성, 이벤트 분위기, 제목 한 줄, 짧은 요약, 메모를 붙인다.

## Slide 11. AI Lab 정보 원천

- AI Lab은 직접 읽는 입력과 공용 레이어에서 받아오는 입력이 다르다.
- 직접 읽는 입력은 `/api/stocks/{code}/events`, provider 뉴스/공시, 최근 이벤트 보관함이다.
- 공용 레이어에서 받아오는 입력은 공용 형식 연구 항목, 장기 근거 자료, 출처 등급, watch-only 여부, 분류 결과다.
- 운영 숫자용 입력은 최근 스캔 시각, 후보 수, 최근 이벤트 수다.
- upstream snapshot은 참고 저장소 상태와 수집기/프롬프트 재고 설명용이다.

## Slide 12A. 90% 감사 범위

- `90% 매칭`은 전 기사 전체를 뜻하지 않는다.
- 먼저 범위를 고정하는 대상:
  - 공시
  - 반복 issuer 이벤트
  - issuer가 명확한 공식 업데이트
- 처음부터 같은 목표 안에 넣지 않는 대상:
  - mixed-issuer narrative
  - methodology reference
  - weak-signal row
- 즉 장기/AI Lab 구조의 목표는 "무조건 자동 90%"가 아니라, 공식성 높고 issuer가 분명한 범위에서 audited 90%를 먼저 만드는 것이다.

## Slide 13A. Bridge-upgrade queue

- AI Lab `매핑 감사`의 bridge-upgrade queue는 "다음에 무엇을 붙일지"를 보여 주는 작업면이다.
- 현재 읽는 순서는 대체로:
  - news-topic seed
  - taxonomy 연결
  - code 연결
- 이 큐는 "모든 종목을 수동으로 하나씩 붙인다"는 뜻이 아니라, 공식 근거부터 bridge seed를 붙여 자동 매칭 범위를 넓히는 보강판이다.

## Slide 13B. Official bridge taxonomy

- `KRX / KIND / OpenDART` 3건은 이제 설명용 후보가 아니라 등록된 official bridge taxonomy 자산이다.
- `market_breadth_official`
  - broader market context
- `issuer_notice_official`
  - initial 90% scope
- `issuer_filing_official`
  - initial 90% scope
- 운영자는 `issuer_notice_official / issuer_filing_official`을 먼저 bridge 승격 후보로 읽고, `market_breadth_official`은 broader context로 읽으면 된다.

## Slide 13C. Official topic rollup

- `Official topic rollup`은 official evidence를 row 나열이 아니라 topic backlog로 읽게 한다.
- topic별로 바로 보는 것:
  - total rows
  - `in-scope / total`
  - `fallback-derived`
  - taxonomy target
  - next action
- 목적은 `KIND / OpenDART`를 초기 90% 범위 안쪽 bridge backlog로 더 빨리 우선순위화하는 것이다.

## Slide 13D. Issuer 승격 규칙

- issuer-clear official row는 제목 정보만으로도 bridge evidence로 승격될 수 있다.
- `exact-code`
  - 제목에 `005930` 같은 6자리 종목코드가 직접 있는 경우
- `alias-match`
  - 코드가 없어도 현재 후보 유니버스에서 종목명이 딱 1개만 맞는 경우
- 즉 목적은 모든 종목을 수동 태깅하는 것이 아니라, issuer가 분명한 official row부터 bridge coverage를 늘리는 것이다.

## Slide 12. AI Lab API / heuristic / LLM

- 운영에서 중요한 것은 `누가 만든 값인가`다.
- provider / API는 원문, 게시 시각, 근거 목록, 요약 응답을 준다.
- 내부 규칙 집계는 source tier, mapping tier, score state, 최근 이벤트 수, 후보 수를 만든다.
- heuristic digest는 이벤트 분위기, 제목 한 줄, 짧은 요약, 운영자 메모를 만든다.
- LLM / FinGPT 성격은 현재 실시간 외부 호출보다 설명 톤 참고축에 가깝다.

## Slide 13. AI Lab 분류와 활용

- AI Lab은 장기 분류를 새로 하지 않는다.
- 직접 집계하는 것은 출처 구성, 이벤트 분위기, 데이터 신선도, 관찰 전용 항목 수다.
- 붙이는 설명은 제목 한 줄, 짧은 요약, 운영자 메모, 핵심 포인트 목록이다.
- AI Lab은 여전히 `order_link_allowed=false`이고, short-term 실주문도 Gateway live-submit을 명시 arming하고 hard cap을 걸었을 때만 열린다.

## Slide 14. 이슈 1건 예시

- 뉴스/공시/정책 이슈 1건이 들어오면 먼저 provider가 원문과 게시 시각을 모은다.
- 장기 리서치가 source tier, affected industries/codes, theme id, mapping tier를 붙인다.
- 그 결과가 테마 보드와 종목 보드에 각각 반영된다.
- AI Lab은 그 분류 결과를 읽어 이벤트 분위기, 요약, 메모를 만든다.
- 최종 승격은 장기 근거 판정과 사람 승인을 거친다.

## Slide 15. 공용 research layer

- long-term과 AI Lab은 같은 `research_shared` 바닥을 쓴다.
- 하지만 long-term은 "점수에 넣어도 되는가"를 보고,
  AI Lab은 "어떻게 설명해야 하는가"를 본다.
- 같은 데이터라도 목적과 권한이 다르다.

## Slide 16. review / trust matrix

- 지금 operationally 직접 쓰는 것은 trade plan, runtime blockers, CTX brake, live readiness, working-order reconciliation이다.
- long-term score, AI summary, event regime은 설명과 검토용으로 읽어야 한다.
- `LLM summary -> live order`, `rumor -> score input`, `FinRL -> live bridge`는 아직 연결하면 안 된다.
- short-term 실주문 경로도 "항상 disabled"가 아니라 "기본 잠금 + 명시 arming + hard cap"으로 읽어야 현재 운영과 맞다.

## Slide 17. 문서 / 하네스 경계

- 문서도 거래 판단처럼 source-of-truth와 작업 흔적을 나눠 읽어야 한다.
- 먼저 믿는 것은 `AI_CONTEXT.md`, `docs/PROJECT_MAP.md`, `docs/process/OPERATING_SYSTEM.md`, `STRATEGY_CATALOG.md`, daily history index다.
- `.harness/`는 validator, review, result, candidate를 담는 얇은 작업 보조층이다.
- 완료할 때마다 review/result/daily 기록을 모두 남기는 구조가 아니다.
- `capture_post_review_artifacts.ps1`는 `-UpdateDailyHistory`가 있을 때만 daily history를 쓴다.
- `docs/archive/superpowers/`는 완료된 계획/스펙 이력이다. 현재 동작 설명으로 바로 믿지 않고, 핵심 교훈이 core docs에 흡수됐는지를 먼저 본다.

## 마무리 문장

- 이 프로젝트의 핵심은 AI 이름을 많이 붙이는 것이 아니라, 권한 경계를 지키면서 좋은 판단 보조 체계를 쌓는 것이다.
- short-term execution은 보수적으로, long-term과 AI Lab은 watch-only / paper-only로 두고 evidence가 쌓일 때만 승격하는 방향이 현재 구현과 가장 잘 맞는다.
- 문서도 같은 원칙이다. core docs는 현재 규칙, harness는 검증 작업대, archive는 과거 설계 흔적이다.
