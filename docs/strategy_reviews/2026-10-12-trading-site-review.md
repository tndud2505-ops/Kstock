---

> Historical evidence preserved during main consolidation on 2026-10-13. Findings below describe the dated observation, not current runtime status; consult the subsequent 2026-10-13 recovery and validation receipts.
title: 2026-10-12 장기·단기 매매 및 사이트 상태 검토
date: 2026-10-12
status: read-only-review-needs-followup
---

# 2026-10-12 장기·단기 매매 및 사이트 상태 검토

review_date: 2026-10-12 KST, 10:35 이후 장중 점검
verdict: useful_now for operational diagnosis; needs_evidence for profitability

## 판정

단기 실전 모니터링은 작동하고 미체결·대사 문제가 관측되지 않았다.
장기는 현재 프로필과 계획이 불일치하고 실행 가능한 계획이 없어 새 close
plan이 필요하다. 오늘 공개 게시도 소스 검증에서 실패했다. 배포 전 사이트는
검색·차트 동작이 확인됐지만 오래된 자료의 경고와 모바일 산업군 표시에 문제가 있다.
서비스 healthy를 수익성이나 다음 주문 성공의 증명으로 해석하지 않는다.

## evidence_checked / confirmed_from_runtime_or_cache

- 기존 known_hosts와 일치하는 SSH 대상에서 읽기 전용으로 확인했다.
  서버 소스는 `4a4603949554ad51dddd962e7f2c51f0b7099a9a`였다.
  계좌 인증정보를 읽거나 출력하지 않았다.
- 단기는 trading-api 내부의 수동 갱신을 하지 않는
  `GET http://127.0.0.1:8200/api/autotrade/control-state`와 저장 캐시,
  범위를 제한한 `scripts/search_runtime_events.py` 결과를 사용했다.
  호스트의 8000 포트 접속 실패는 잘못 선택한 포트이며 서비스 장애가 아니다.
- 10:49:56 control-state: `RUNNING`, active, 직전 cycle 10:49:46 `OK`,
  stalled=false, BUY pause=false, 14개 보유, pending/working=0,
  context live quotes=48. 앞선 동기화 기록 10:40:59는 성공,
  financial_snapshot_ready=true, reconciliation_required=false였다.
  전략별 보유는 단기 10개 / 장기 4개다.
- 오늘 단기 SELL 14주가 10:18:01 체결됐다. 원장 가격 손익은 -3,780원이다.
  이는 비용 후 계좌 총손익이나 전략 성과가 아니다. 기간별 손익과 진입 유형
  분석은 [별도 손실 리뷰](2026-10-12-loss-autopsy.md)에 있다.
- 10:43경 실제 cycle의 actionable=0, 후보=666, price_errors=0이었다.
  저장 스캔의 NOW 표시와 실제 주문 가능 상태는 서로 다르다.
  07:53 계좌 조회 오류 및 일부 종목 일봉 부족은 이후 동기화 성공과 구분했다.
- 10:49:56까지 latest_scan은 10:19:53, 1,983행이었다. 10:49:46 cycle은
  age=29.8분이어서 `scan_already_fresh`가 정상이다. 10:50:21 기존 API 소유자가
  120종목 append refresh를 시작했고, 10:50:53은 `running`, 70/120,
  refresh error/overload 없음, 엔진 `PRICE_WARMUP`이었다. 실행 중 저장 시각이
  그대로인 것만으로 갱신 누락이라 판정하지 않는다. 이 동일한 갱신은 정상 완료됐다.
  완료 결과는 ok/refreshed=true, 120/120 처리, 61.119초, scan_blocker=null이다.
  주 에이전트가 10:54:54에 latest_scan의 10:51:20 시각 / 1,983행과 일치하는
  결과를 재확인했다. 직전 cycle 10:54:29은 OK, pending=0, BUY pause=false,
  엔진 표시 PRICE_WARMUP이었다. 갱신 누락 결함은 입증되지 않았다.
- 장기 `trading-api:/app/cache/longterm_engine_state.json`의 저장 guard를
  주 에이전트가 재확인했다. 계획 profile `deployment-gpt:1cb92a0d497cbfc7:long-default`,
  현재 profile `deployment-gpt:e648f44f618db7f8:long-default`,
  `orders_submitted=false`, `new_close_plan_required=true`다.
  계획은 10/9 22:37 생성, 19 actions / 0 actionable, HOLD 15 / HOLD_NO_ADD 4,
  allocation fallback, orders_ready=false, 예산·상한 0이다.
  active/order-enabled 플래그만으로 계획 실행 가능을 주장하지 않는다.
- 이전 scheduler 세대의 09:08:05 기록은
  `longterm_profile_changed_since_plan`, submitted/rejected=0이었다.
  점검 도중 scheduler가 10:44:22부터 새 세대로 바뀌었다. 10:48 현재 receipt의
  `last_longterm_open=null`, `event_attempts={}`를 오늘 성공 실행으로 해석하지 않는다.
  현재 다음 close/open 시각은 10/12 18:05 / 10/13 09:01이다.
- 오늘 AWS 장기 공개 자료는 06:38 스캔 / 08:20 갱신이며, 일봉 수집은
  06:20 완료, 1,983종목 accounted, 실패 0, 자료 끝 10/8이었다.
  [KRX 공식 10월 휴장 안내](https://trn.krx.co.kr/index.jsp)는 10/9 휴장을 명시한다.
  일봉 끝 날짜만으로 이 수집을 실패라고 보지 않는다.
  공식 근거의 score_input_ready=0이며 1,983개가 watch_only다.
- `/home/ubuntu/Kstock/tmp/linux_pipeline_morning.last.json`을 직접 재확인했다.
  08:20 시작 / 08:56 종료, failed_stage=`public_deploy`, 오류는
  `Production Pages source is not the verified current remote main; promote the public source before publishing`다.
  공개 게시 실패와 private trading_data_ready=true를 구분한다.
- 처음 메모리 표본에서는 한도가 없었으나 상태가 점검 중 바뀌었다.
  10:46:57 직접 읽은 cgroup memory.max는 public-api 640 / trading-api 849 /
  morning-pipeline 1,483 / scheduler 425 MiB로 승인된 합계 3,397 MiB와 일치했다.
  처음 관측을 현재의 한도 누락으로 보고하지 않는다. 이번 리뷰가 서비스나 한도를 바꾼 것은 아니다.

## site_or_contract_findings

검토 대상은 기본 의미인 배포 전 `public-web`, `http://127.0.0.1:4275/anomaly`다.
실제 production www/apex 화면이나 최종 게시 marker는 이번에 검증하지 않았다.

1. **오래된 자료의 stale 경고가 누락된다.** 로컬 scanner/longterm은 9/21,
   anomaly as-of는 9/17, 차트 일봉은 9/18 기준이다. 장기 JSON은 여전히
   `freshness_status=fresh`; static fallback은 현재 나이를 검증하지 않는다.
   [장기 화면](../../ui-shared/components/LongTermStockWorkspace.tsx)의 890행은
   이 문자열만 보고 stale 여부를 판단하고,
   [페이지](../../public-web/src/pages/public/LongTermPage.tsx)의 39행은 내부 시각 표시를 숨긴다.
   실제 헤더와 도움말은 `최근 자료 09/21`, 실시간이 아니라는 설명을 보이지만
   21일 지난 상태라는 경고는 없다. AWS의 오늘 생성 자료와 이 오래된 로컬 자료를 섞지 않는다.
   anomaly 화면은 실제로 1,981행을 표시했다. 소스의 static fallback age 검사만
   보고 화면이 불능이라고 판단한 초기 추론은 렌더링 증거에 의해 철회했다.
2. **모바일 산업군의 초기 선택과 결과가 다르다.** `상승 추세`가 선택된 듯
   표시되지만 첫 결과에는 회복·전환·과열 산업군도 포함된다.
   [컴포넌트](../../ui-shared/components/LongTermIndustryExplorer.tsx)의 초기 state 756행과
   첫 목록 선택 787행이 원인이다.
   실제 탭을 누르면 정상 필터링된다.
3. **3M 지표 설명을 구분할 필요가 있다.** 통신 모바일 `3개월 평균 -0.1%`와
   desktop/상세 `3M +2.8%`를 관측했다. 전자는 절대 평균 -0.15%, 후자는
   전체 기준 -2.98% 대비 초과수익 +2.84%이므로 계산은 맞는다.
   같은 기간의 평균과 초과수익 차이가 표면 레이블에서 명확하지 않다.
4. **격리된 두 종목의 장기 상세 링크가 남는다.** 082640/096610은 장기 candidates에
   있지만 accepted detail manifest에는 없다. [페이지](../../public-web/src/pages/public/LongTermPage.tsx)의 35행에서 직접 링크 생성이
   존재하고, 082640 상세의 HTTP 404를 직접 확인했다.
   해당 행의 상세 불가 표시나 링크 억제로 처리할 문제다. accepted 1,981개
   결과를 폐기하거나 전체 자료를 재생성해야 한다는 뜻이 아니다.

## confirmed_from_tests / rendered_verification

- 현재 frontend `npm.cmd run typecheck` 통과.
- canonical harness의 새 build는 Python/Pandas/NumPy ABI 충돌로 validation 전에
  실패했다. 프로젝트 .venv가 없어 PATH의 hermes-agent Python을 사용했으며,
  NumPy 2.4.6과 기존 pandas binary의 호환 문제가 나타났다. 의존성을 변경하지 않았다.
- 기존 10/7 KST sealed preview의 dist/data/served asset integrity 검증 통과.
  release source `d3a9975a9`, dist SHA-256 `374c0749260ac9672e402a0bb694de463d8eac42b0b96a6c93b5bbbc8129608f`.
  이는 오늘 새 소스를 빌드했다는 증명이 아니다.
- ui-fast browser run은 10:39에 `tmp/kstock_public_site_browser.json`에 ok=true를
  저장했다. 검색·설정·점수 parity·RS·anomaly·chart·retired simulation 및
  1440/880/390/320 폭 검사를 완료했으나 stdout cp949 출력에서 em dash를
  인코딩하지 못해 harness exit=1이었다. 검사 실패와 결과 출력 실패를 구분한다.
- UTF-8을 해당 프로세스에만 지정해 `-UseSealedDist -BrowserProfile none` 재검증은
  exit=0이었다. 브라우저 검사를 다시 실행하거나 source를 수정하지 않았다.
  최종 `tmp/kstock_site_harness.json`의 browser_verification=null은 이 후속 실행의 범위다.
- Native Codex 브라우저에서 desktop 1280×720 및 mobile 390×844 화면을 직접 확인했다.
  산업군 펼침/탭 전환, 삼성전자 코드 검색 → 상세 차트 → 005930 검색 조건 유지 복귀를
  확인했고 관련 app console error/warn은 관측되지 않았다. 스크린샷을 시각 점검했다.
- card/copy scanner는 실제 workspace 소스에 실행했다. card density 문제는 없었고,
  copy 경고 다수는 desktop/mobile 중복 템플릿과 aria-label의 정적 휴리스틱이었다.
  실제 화면에서 확인되지 않은 중복을 결함이나 차단 사유로 승격하지 않았다.
- 주문·취소·계좌 갱신·broker sync·재시작·배포·프로필/한도 변경을 실행하지 않았다.
  독립 조사는 Luna/xhigh 읽기 전용 agents에 맡겼고 핵심 상태·guard·receipt·UI는
  주 에이전트가 대조했다. 제품 변경이 없어 광범위 회귀 테스트를 추가하지 않았다.

## recommended_next_action / required_verification / rollback_condition

1. 장기 다음 open 전에 기존 close 소유자가 현재 profile/source/session의 새 계획을
   만들었는지 확인한다. 계획이 바뀌기 전 profile guard를 풀거나 이전 주문을 재생하지 않는다.
2. 공개 소스 promotion과 publication receipt를 정상 소유 경로에서 회복한다.
   새 로컬 UI와 실제 production source/data를 함께 검증한 뒤 게시 성공을 주장한다.
3. 사이트 stale 안내, 모바일 초기 필터, 지표 이름, 두 격리 상세 링크를 좁게 개선한다.
4. 장기 score-ready 공식 근거와 forward outcome, 단기 비용 포함 PIT 재현은 여전히
   미완료다. 단기 작동이나 오늘 SELL 체결은 alpha 증거가 아니다.

현재 리뷰는 운영·전략 규칙을 바꾸지 않아 rollback 작업은 없다. 향후 실전 변경은
별도 승인과 이전 소스/프로필/원장 대사 경로를 요구한다. 오늘 13:50/14:40 preclose,
18:05 close 및 다음 09:01 결과는 아직 미래이며 자동 후속 감시를 생성하지 않았다.

## memory_or_doc_update

당일 기록과 리뷰 색인에 결과를 남기며 기존 손실 리뷰를 보존한다. 새 관측을
수익성 입증이나 영구 전략 규칙으로 자동 승격하지 않는다.
