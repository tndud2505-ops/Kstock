# Linux Docker · Pages · Autotrade Flow

## 매수 근거에서 성과까지

기존 엔진이 후보를 검토하고, 주문 직전의 근거와 주문 의도를 저장한 뒤
기존 브로커 경로를 호출한다. 이후 원장의 실제 체결을 보유 건과 매도 손익에
연결한다. 저장 실패 시 해당 매수는 보류하며 기존 매도 관리는 계속한다.
계좌·체결·근거 참조는 비공개이며 공개 JSON으로 전달하지 않는다.

장기 급등 대기는 기존 장 마감 계획에서 선정 목록을 매일 재검토한다.
해제 뒤 다음 장에는 현재 예산·보유·미체결을 다시 계산한다.
대기 해제 수량에도 현재 위험 상태의 감액을 적용한다. 이전 매수의 체결과
보유수량이 맞지 않으면 같은 종목의 새 매수를 보류한다.
보유 근거는 현재 보유 건에 참여한 실제 매수 전체를 연결하며, 동기화 시각을
체결 순서로 간주하거나 누락된 체결을 제외한 채 승률을 확정하지 않는다.
후보의 이후 주가와 실제 매매 성과는 기존 저녁 후속 성과 작업이 갱신한다.
새 서비스나 타이머는 없다. [계약과 계산 코드](../../docs/strategy_memory/entry-evidence-and-performance.md),
[정확한 장기 조건](../../docs/strategy_memory/strategy-catalog.md#approved-entry-quantity-and-long-term-risk-policy),
[DB 보존과 소스 복구](../../docs/process/aws-operations-strategy.md#entry-evidence-preservation)를 따른다.

현재 배포 가중치 생성은 거래 손익을 학습하는 자동 최적화가 아니다.
이번 가중치 유지 배포는 기존의 검토·봉인 절차를 거쳐 수치만 유지한다.
성과 보고서에서 제안한 배수를 자동 채택하는 연결은 없다.

AWS의 계산·학습·가중치 적용·배포를 이해하기 위한 안내다. 명령과 운영 정책은
아래 원본 문서가 소유한다. 이 페이지의 설명이나 로컬 테스트 통과가 실주문
권한·현재 배포·엔진 정상 작동을 뜻하지는 않는다.

## 합의한 흐름

10월7일 후속 승인으로 차트·추세 계산은 공개 사이트와 서버 추천·매수 순위가
공통 계산 모듈을 재사용한다. 기존 수집 스케줄이 완료 일봉 120봉을 준비하고,
서버 배치가 점수와 기준일·계산 근거를 저장한다. 장중 현재가 갱신이 완료 일봉의
기준일을 새것처럼 바꾸지는 않는다. 부족·손상·오래된 점수는 매수 후보에서 제외하며,
보유 종목 관리와 매도·위험 한도는 별도 기존 경로를 유지한다.

배포마다 선택하는 네 외부 가중치는 기존 GPT 제안·봉인·검증 흐름을 따른다.
AI가 현재 근거를 검토하고 같은 비중을 다시 선택할 수는 있다. 입력 검증이나
AI 판단 자체가 실패하면 새 소스 배포를 중단하고 기존 운영을 유지한다.
이전 비중을 새 판단으로 자동 재사용하지 않는다. 오전 스캔 생성 시각과
완료 일봉 기준일은 분리해 검증한다. 구현·검증의 원본은
[AWS 가중치 배포 계약](../../docs/process/aws-operations-strategy.md)이다.
브라우저의 설정이나 공개 JSON이 매매 설정을 덮어쓰지 않는다. 실제 활성화는
전체 AWS 배포 영수증으로 판정하며 [10월7일 기록](../../docs/daily_history/2026-10-07.md)에
공개 게시와 서버 전환 결과를 구분한다.

```text
읽기 전용 시장자료 수집
  → 날짜·공식 업종별 선행/후행 점수 계산 또는 동일 입력 캐시 재사용
  → 가중치 후보별 순위·매수/매도·현금/예약금 재현
  → 해당 경로의 검증을 통과한 프로필 또는 기본값
      ├─ 공개 기본값·시뮬레이션 자료 → 사이트 빌드·검증·배포
      └─ 별도 실전 준비·계좌·리스크 검사 → 엔진이 프로필 소비

별도 전체 종목 연구 보고서 ── 자동 실전 채택 연결 없음
GitHub 소스 반영           ── 자료·가중치 갱신과 별도 설정
```

선행·후행은 일봉 추천 점수 한 축이며 새로운 실시간 진입 엔진이 아니다.
내부 산식은 고정하고 추천 총점의 비중을 조정한다. 같은 점수의 재사용은
후보별 거래 시뮬레이션을 생략한다는 뜻이 아니며, 새 자료 계산은 계속 필요하다.
로컬 PC에서 매번 계산해야 하는 구조도 아니다. 최초 전체 계산의 비용은 남는다.

## 역할과 읽을 문서

### 5년 조회와 기존 분석의 구분

5년은 차트에서 보는 가격·거래량 이력이다. 분석·매매 데이터는 기존 입력을
유지하며, 모두가 143일을 쓰는 것은 아니다. 모양의 60·120·240봉과 선행·후행의
최소 141거래일 자료·120일 상관 기준은 서로 다른 범위다. 공매도·대차와 매매
규칙도 이번 차트 확장으로 늘어나지 않는다. 종목별 수집·검증이 끝난 만큼만
제공하므로 “기능 배포 완료”와 “전 종목 5년 확보 완료”도 구분한다.

범위의 원본은 [공개 차트 계약](../../docs/process/modules/public-web-service/IMPLEMENTATION.md#five-calendar-year-price-history-2026-10-04),
다음 작업의 검증 경로는 [차트 이력 하네스](../../docs/process/task-validation-matrix.md#public-chart-history-bundle)다.
운영 상태·첫 자동 실행 여부는 [날짜별 기록](../../docs/daily_history/daily-history-index.md)을 확인한다.

| 질문 | 먼저 읽을 원본 |
| --- | --- |
| RS 대신 무엇을 바꾸기로 했나? | [전략 합의](../../docs/strategy_memory/strategy-catalog.md#agreed-contract-and-evidence-routing) |
| 5천만원·하루 최대 5건·보유자산 목표는 무엇인가? | [자본·목표·추가매수](../../docs/strategy_memory/premarket-parameter-inventory.md#operator-holdings-goal-2026-09-07), [실행 기준](../../docs/strategy_memory/shortterm-autotrade-runtime-guide.md) |
| 어떤 검증을 실행하나? | [합의사항 검증 묶음](../../docs/process/task-validation-matrix.md#daily-leadlag-agreement-bundle) |
| 언제 학습하고 가중치가 반영되나? | [자동 채택과 공개의 구분](../../docs/process/aws-operations-strategy.md#automatic-weights-versus-automatic-publication) |
| 수집 중 배포·실패·재시작은 어떻게 다루나? | [AWS 운영·실행·롤백](../../docs/process/aws-operations-strategy.md) |
| 실제 매수·매도 시계와 조건은? | [운영 시계](../../docs/strategy_memory/trading-operations-strategy.md) |
| 이번 연구·배포가 완료됐나? | [최신 기록](../../docs/daily_history/daily-history-index.md), [작업 상태](../../docs/strategy_memory/agent_state.json)에서 날짜별 증거로 이동 |
| 운영자에게 화면으로 설명하려면? | [운영 핸드북](../../project-communication/kstock-operations-data-trading-handbook.html) |

## 서버의 주체

부팅 시 기존 systemd/Compose가 네 서비스를 복구한다.

- `morning-pipeline`: 공개 자료 수집·검증·사이트 배포.
- `trading-scheduler`: 실전 준비·프로필 적용·매매 시계. 다시간 수집과 별도.
- `trading-api`: 비공개 계좌·보유·주문·엔진 경계.
- `public-api`: 공개 읽기 전용 데이터 경계.

별도 `public-research-scheduler` 서비스는 퇴역했다. 이력 작업은 기존 공개
수집 주체의 제한된 후속 작업이며 새 상시 서비스를 만들지 않는다.

정확한 일정·명령은 [AWS 운영 기준](../../docs/process/aws-operations-strategy.md#scheduled-owners)과
[매매 시계](../../docs/strategy_memory/trading-operations-strategy.md)만 따른다.
위키에 별도 일정표나 재시작 명령을 복제하지 않는다.

## 실패를 구분한다

- 공개 결과물 일부 오류는 해당 항목 격리와 일관된 부분 공개로 다룬다.
  계산 종목 집합을 임의로 줄이거나 관측 종목 수를 새 고정값으로 삼지 않는다.
- 실전 매수에 필요한 자료가 준비되지 않으면 신규 BUY는 정지한다. 이미
  보유한 종목의 감시·보호 매도는 정상 시세·계좌·주문 조건 아래 유지한다.
- 사이트 전용 시뮬레이션·배포 실패를 전체 엔진 정지로 해석하지 않는다.
- 학습 후보가 탈락하면 기존 검증 경로의 프로필/기본값을 따른다. 브라우저
  가중치 설정이나 별도 연구 보고서는 실전 설정을 덮어쓰지 않는다.
- 배포는 장중이라는 이유만으로 금지하지 않는다. BUY 차단·엔진 안정 상태·
  미체결 대조·전후 확인을 갖춘 기존 배포 절차가 판단한다.
- 공개 도메인(`kstockclock.com`)에는 클라우드플레어 봇 통제가 켜져 있다
  (11/12). AWS 서버에서 이름 없는 파이썬 요청과 헤드리스 크롬은 403으로 막히고,
  이름을 붙인 하네스 요청은 통과한다. 서버 스크립트가 사이트를 읽을 때는
  반드시 User-Agent를 붙이고, 403 `error code: 1010`이나 "Just a moment"는
  게시 실패가 아니라 봇 통제로 해석한다. 상세: [AWS 운영 문서](../../docs/process/aws-operations-strategy.md#cloudflare-bot-control-and-server-side-site-checks-november-12).
- 매수 기준을 풀지 판단할 때는 [5천만원 모의 평가](../../docs/strategy_memory/paper-50m-evaluation.md)를
  먼저 본다. 엔진이 걸러낸 후보를 샀다면 어땠을지를 매일 저녁 시가·고가 두 가격과
  비용 차감으로 계산하는 경고 지표이며, 실주문을 바꾸지 않는다.

## 현재 상태를 읽는 법

합의는 목표와 경계를 정한 것이다. `로컬 검증`, `AWS 연구 중`, `후보 채택`,
`사이트 공개`, `실전 프로필 소비`, `실제 주문 체결`을 따로 확인한다.
장시간 작업의 마지막 단계 표시는 완료 증거가 아니다. 종료 코드·OOM 여부와
완성된 결과물을 함께 확인한다. 과거 날짜 연구를 오늘 배포 준비 완료로 쓰지 않는다.
