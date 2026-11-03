---
title: TradingView 비교 기반 KSTOCK 기능 발전
updated: 2026-10-31
scope: public-web
---

# TradingView 비교 기반 KSTOCK 기능 발전

TradingView를 Aside로 직접 사용하고 공개 사이트의 같은 사용자 흐름을 비교해,
다른 필터와 유용한 기능을 매일 정리하고 추천한다. 제품 구현·배포는 일일 조사에 포함하지 않는다. TradingView를 복제하거나 기능 수를 맞추는 작업이 아니다.
기존 KSTOCK의 국내 주식 탐색·차트 근거·산업 비교에 도움이 되는지를 판단한다.

## 운영

- 사용자 승인: 2026-10-20, 공개 사이트 중심, 매일 한국시간 오전 9시.
- 등록 상태: `매일 TradingView 기능 비교·추천` / automation ID `tradingview` /
  ACTIVE. 이전kstock-2는 전체 알람 삭제 때 제거됐고2026-10-22 사용자 승인으로 복구했다.
  10월23일09시 실행 턴이 없어19:04부터 수동 보충 조사했다. 활성 설정과 실제 실행은 구분한다.
  같은 날19:25 heartbeat 도착 확인 후 이미 마친 조사를 중복하지 않았다. 오전 정시 실행 검증은 별개다.
- 실행 주체: 이 채팅에 연결된 Codex 일일 heartbeat. 단순 OS 스크립트가
  자율 판단하는 구조가 아니다. 실제 예약 상태는 자동화 도구가 기준이다.
- 작업 지침: [프로젝트 스킬](../../.agents/skills/kstock-feature-evolution/SKILL.md).
- 준비 도구: `python scripts/run_kstock_feature_agent.py prepare`.
- 자료 수집: 검증된 Aside 직접 REPL/MCP, 필요 시 명시한 native 도구 대체.
  별도 Aside AI에게 위임할 때는 전역 모델·전송 규칙을 먼저 확인한다.
- 비교 검증: `scripts/run_kstock_site_harness.ps1`과 실제 화면 조작.
- Aside 선택 기준: 기존 전역 `superpowers-aggressive-operator` 작업지침.
- TradingView 조작법: 프로젝트 로컬 스킬의
  `references/tradingview-aside-playbook.md`. 상세차트 조작을 익혀 재사용한다.
- 보고서: [날짜별 기록](feature-evolution/). 같은 날 재실행은 기존 보고서를 갱신한다.
- 누적 규칙: 날짜별 행동·실패·근거 → 이 원장의 같은 기능 ID 상태 갱신 → 성공한
  Aside 절차만 playbook에 반영. 구현·배포를 확인하면 기존 후보를 완료로 바꾸고 재추천하지 않는다.
- 사용자 설명: 실제 비교 캡처를 답변에 직접 표시하고 볼 위치·현재 차이·이점·최소 제안을 설명한다.
  기존 준비 도구의 `explain` 명령으로 이미 검토한 이미지와 설명을 묶는다. 저장 경로만 보내지 않는다.
- 로컬 실행: PC·Codex 앱·Aside 실행 환경이 필요하다. 미실행일은 새 발견으로 채우지 않고
  실행 누락과 실제 보충 시각을 남긴다. [10월23일 실제 결과](feature-evolution/2026-10-23.md).
- 최신 정정: 직접 사용·비교·기록·추천 중심. 앞선 자동 구현 요청보다 우선한다.
  특정 후보를 자동 선택·구현·배포하지 않는다. 이후 선택한 구현은 별도 작업이다.

## 기능을 정의하는 기준

제품 이름보다 **사용자 → 목적 → 입력·조작 → 화면 결과 → 제약**을 비교한다.
같은 이름이 있어도 동작이 다르면 부분 지원이다. 문서·소스·실제 화면·배포본을
구분하고, 발견하지 못한 것을 전역적인 부재로 단정하지 않는다.
기능이 있더라도 KRX 종목·요금제·데이터 권한에 적용되는지는 별도 확인한다.

아래는 2026-10-20에 시작한 선택적 기준표다. 모든 세부 기능의 전수조사나
현재 배포본 인증이 아니다. 초기 KSTOCK 판단은 소스 조사이며 브라우저 검증은
각 보고서에 따로 기록한다. 카테고리를 매일 전수 재조사하지 않고 변경 부분과
오래 확인하지 않은 범주를 순환 검토한다.

| ID / 범주 | 사용자 목적·비교 단위 | TradingView 공식 근거 | KSTOCK 소스 기준 현황 | 마지막 조사 |
|---|---|---|---|---|
| chart / 차트·지표·그리기 | 가격 흐름과 분석 표시를 조절 | [Supercharts][tv-chart] | 일·주·월 및 간격별 패턴 완료. 10월25일 운영/동일 봉인16b814에서 날짜 선택 OHLC·거래량 표시 재확인. 기존 선·점 및 10월26일 구간 측정 정식 제공 | 2026-10-25 |
| screen / 조건 검색·저장 | 조건 조합·결과 비교·재사용 | [Stock Screener][tv-screen], [표 사용법][tv-tables] | RSI/MACD/BBW 및 주·월 패턴 검색 완료. 250거래일 종가 위치는 10월31일 운영 반영 완료. 평균 거래량5/20·5/60·20/60 검색 지원; 하루/직전10일 상대 거래량은 조사 범위 미발견. 기간 수익률은 상세 지원·검색 미지원 | 2026-10-31 |
| watch / 관심종목 | 선택한 종목을 모아 반복 관찰 | [Supercharts][tv-chart], [관심목록 알림][tv-watch] | 10월25일 Aside 기존 목록 전환→심볼·가격·등락 표 실사용 확인. KSTOCK 운영16b814·동일 봉인 검색/상세에서 개인 관심목록 미발견. 알림/클라우드 저장은 범위 밖 | 2026-10-25 |
| alert / 알림 | 조건 발생을 사용자에게 전달 | [관심목록 알림][tv-watch] | 공개 가격 알림 경로 미발견. 서버 감시·전송·신선도 설계가 필요하므로 초기 자동 UI 구현 대상에서 제외 | 2026-10-20 |
| compare / 비교·히트맵 | 산업·종목 간 차이 파악 | [기능 개요][tv-features] | 산업별 기간표/추세 분류/상세 종목 및 산업·전체 후보 그래프 지원. 전체 산업 성과맵은 조사 범위 미발견. Edge 한국 히트맵 묶기 전환 확인, 절대%/상대%p 구별 필요 | 2026-11-02 |
| fundamental / 재무 | 실적·가치·배당 비교 | [Stock Screener][tv-screen], [재무 그래프][tv-fundamental] | 공개 PER/PBR/ROE/실적/배당 계약·화면은 조사 범위 미발견. TV KR 배당TTM4~6%로2,647→240개 및배당 FY/FQ/배당성향/연속기간 열 적용 성공 | 2026-10-23 |
| event / 뉴스·공시·일정 | 사건·발표 시점 확인 | [Supercharts][tv-chart] | D마커·공시목록 UI는 소스에 있으나 정적 공개 내보내기에 공시 파일이 없어 운영은 미제공 문구만 표시(10월28일 정정). TV는 과거·예정 실적과 배당락·지급일을 차트에 표시. 예정 일정 원천 미보유. 독립/news 폐기 유지 | 2026-10-28 |
| replay / 과거 재생·검증 | 특정 과거 시점부터 관찰·전략 검토 | [Bar Replay][tv-replay] | 공개 `/simulation`은 의도적으로 폐기. 내부 연구와 공개 사용자 기능을 혼동하지 않음. `public-web/src/app/App.tsx`, 프로젝트 맵 | 2026-10-20 |
| scripts / 사용자 지표·커뮤니티 | 사용자 정의 분석과 공유 | [기능 개요][tv-features] | 임의 스크립트 실행·공개 커뮤니티 미발견. 실행 보안·운영 부담 때문에 우선 보류 | 2026-10-20 |
| execution / 주문·포트폴리오 | 주문과 계좌 자산 운영 | [Supercharts][tv-chart], [기능 개요][tv-features] | 공개 사이트 범위 밖. 로컬 운영 앱의 존재를 공개 기능으로 계산하지 않음 | 2026-10-20 |

## 후보와 결정

기능이 이미 추가됐거나 근거가 바뀌면 같은 ID의 결정을 고친다. 우선순위는
이용 가치, 기존 자료 충족도, 유지 비용, 위험을 함께 보고 판단한다.
매일 새 후보 수를 채우지 않으며, 상세차트의 실제 사용 능력과 근거를 먼저 확보한다.

| 후보 | 상태 / 우선순위 | 기대 효과와 최소 동작 | 검증·제약 |
|---|---|---|---|
| technical-indicator-filters | RSI·MACD·MACD 막대·BBW 완료 | 선택한 지표 검색·결과값·상세 연결. RSI14 검색과 차트 설정은 구분 | 10월24일 별도 승인 배포 d4db→16b814. 10월25일 운영 marker16b814/data195b 및 이전 PC·모바일 영수증 대조. 신규 후보에서 제외 |
| result-metric-columns | 완료·운영 복구 확인 | 검색에 선택한 지표만 값·정렬 표시, 과거 충족일은 해당 조건에서 표시 | 10월24일 오전907db 미반영 이력은 보존. 이후 승인 배포16b814와 public publisher source 반영 기록 확인. 10월25일 운영marker 일치. 새 기능으로 재추천하지 않음 |
| multi-timeframe-view | 일·주·월 차트 및 주·월 패턴 검색 완료 | 간격별 가격·거래량·지표·패턴, 주/월 검색은 별도 조건. 점수·매매는 일봉 유지 | 10월24일 별도 승인 구현/배포46a75→16b814. 10월25일 운영의 일·주·월 버튼과 봉인16b814 대조. 기존 제안은 완료로 승격 |
| symbol-overlay-comparison | 자료 확인·제안 / 우선 | 임의2~3종목을 공통 시작일0% 가격 변화로 비교 | 10월20일 Aside 중첩 이력. 10월23일 삼성전자/하이닉스 공개 일봉 SHA·공통 날짜 확인. 조정가격·결측·짧은 이력 처리, 배당 포함 총수익률로 부르지 않음 |
| filtered-sector-map | 실사용 검증·제안 / 우선·미선정 | 기존 산업 화면에 기간별 성과맵→기존 산업 상세 연결. 실제 수익률%와 전체 후보 대비%p를 구분 | 11월2일 Aside 연결 실패 후 Edge 한국 히트맵 묶기 전환·원복, KSTOCK 운송·물류 상세26종목 확인. 실제1M −2.8%와 상대 +6.8%p는 다름. 기존 평균 자료 활용/동일 크기 타일부터. [기록](feature-evolution/2026-11-02.md) |
| macd-bbw-filters | 완료 | MACD·MACD 막대·BBW 검색과 조건별 실제값·정렬·상세 연결 | 10월24일 d4db full 데이터 배포, 현재16b814/data195b. 구현·배포 영수증과10월25일 운영marker 확인. 추가 검색 후보로 반복하지 않음 |
| chart-range-measure | 정식 배포·운영 검증 완료 | 그리기→구간 측정. 두 지점의 가격차·변화율·봉 간격·달력 일수. 포인터는 선택 높이, 키보드는 종가 | 10월25일 사용자 선택. 기존 저장 선/점과 분리한 임시 도구. 일·주·월, 역방향·동일 봉, PC 드래그·모바일 두 번 터치 검증. 구현3edfaefb26, 10월26일 승인 배포a350cff975/Pagesbba9ffde. 운영 PC·모바일8항목 확인. [배포 기록](../daily_history/2026-10-26.md) |
| complementary-indicators | 완료·정식 배포 | ADX/DMI로 추세 강도·방향 확인, 차트 전용 | 코드d2a main 포함·전체 봉인검증 통과. 최신자료 배포 담당으로 통합. 사용감 비교 후 세 값 동시표시·DI/ADX 기간 명확화·접힌 계산 도움말을 추가 검증. 운영 영수증 확인 전 완료로 표시하지 않음 |
| paired-chart-layout | 완료·정식 배포 | 두 종목 또는 일/주/월을 독립 차트로 나란히, 모바일은 세로 | 코드d2a main 포함·전체 봉인검증 통과. 같은 시작일0% 중첩 비교와 구별. 최신자료 배포와 운영 영수증 확인 대기 |
| price-scale-mode | 실사용 검증·제안 / 중간 | 표시 설정에서 일반/로그 가격축 선택. 같은 비율 변화를 같은 높이로 읽기 | 10월26일 Aside 삼성전자1시간 L 실제 전환→이번 변경만 undo→원복 저장 확인. KSTOCK 운영3b6a 화면·d2a priceY는 선형. 기존 OHLC 활용, 가격 오버레이/측정/역변환 일관성 필요. [기록](feature-evolution/2026-10-26.md) |
| period-return-filter | 기존 표시 지원·검색 확장 제안 | 이미 있는 종목별 기간 수익률을 검색 조건·선택 열·정렬에도 연결 | 10월30일 운영 종목정보의5D/1M/3M/6M/12M 종목·산업군·전체 후보 수익률 확인. 검색 조건은 없음. 10월29일 “산업 평균만 있음” 정정. 이번 사용자 요청에서는 신규 구현 미선정 |
| high52-position | 정식 배포·운영 검증 완료 | 기존 고점·저점 대비 위치에250거래일 추가. 최고 종가 대비0%는 동률 포함 구간 최고값 | 10월31일 main a874, 실제 Pages5b8277db/data c06422. PC1440·모바일390 실제250 수식·검색·과거일/상세 연결 및 primary 운영39.31% 확인. 정확한52주·장중 고가와 구별, 유효250종가 필요. [배포 기록](../daily_history/2026-10-31.md) |
| relative-volume-filter | 실사용 비교 완료·미선정 / 중간 | 확정일 하루 거래량÷직전10거래일 평균으로 급증 검색, 선택 값·정렬·해당 날짜 거래량 연결 | 10월31일 Aside TV 1날 상대 볼륨>2 적용·원복. KSTOCK 평균 거래량5/20 조건은 이미 제공하고 IAB 실제 적용 확인. 현재일 제외·분모0·이력 부족 처리 필요. [기록](feature-evolution/2026-10-31.md) |
| saved-screens | 미선정 후보 / 재평가 | 현재 검색 URL 상태를 이름으로 저장·적용·이름 변경·삭제. 반복 조건 입력 감소 | 고정 추천 조합 및 편집 파라미터 기억과 구별. 새로고침 후 보존·기존 링크 호환·저장소 사용 불가 확인. 점수는 그대로 |
| local-watchlist | 보류 / 미구현 | 검색 결과 별표→관심종목만 기존 표로 보기. 한 기기 목록1개부터 | 10월25일 Aside Red list0→기존 Watchlist26 표 적용 확인. 신규 추가/삭제·종목 클릭 전환/동기화는 미시험. KSTOCK16b814 검색/상세 관심목록 조작 미발견. 자료 없는 저장 코드는 최신 가격으로 표시하지 않음 |
| industry-visual-comparison | filtered-sector-map에 통합 | 기존 산업 비교 수치를 성과맵으로 연결 | 중복 후보로 별도 구현하지 않음. 후보 평균을 실제 KOSPI/KOSDAQ 지수라고 표시하지 않음 |
| cloud-alerts | 보류 / 별도 설계 | 조건 발생 통지 | 데이터 주기·서버·동의·전송 채널 필요. 브라우저가 닫혀도 동작한다고 오인시키지 않음 |
| disclosure-markers-restore | 10월30일 공개 제공 누락 재확인·연결 검토 필요 | 공시 접수일·제목·DART 링크의 공개 내보내기 연결 후 기존 목록·D마커 활용 | 운영005930 미제공 문구,005930/000660 파일404. 정적 export에 생성 연결 미발견. 내부 OpenDART/KIND 조회 구현은 있으나 운영 수집 성공/공개 연결 미검증. 비용은 연결 경로 검토 후 판단. 이번에는 검토만 수행 |
| fundamentals-calendar | 배당 필터 실사용·자료 경로 조사 / 후속 | PER/PBR/ROE·실적/배당 탐색과 예정 일정은 각각 구분 | TV 후행배당4~6%/배당표 확인. ka10001 현재 경로는 가격만 추출하며 공개 재무 연결 미발견. 회계기간·자료 원천·정정·확정 일정·재배포 조건 필요. 뉴스 분류/공시 접수일을 예정 일정으로 대체하지 않음 |
| as-of-chart-replay | 구현·배포 진행 | 캔들 카드 ▶ 여기서 재생→자동 재생. 가격 옆 한 묶음(멈춤·N봉 앞으로·속도 0.5/1/2×·이동 1/5/20봉·끝내기). 가격·지표·주/월봉·차트 모양·비교 차트가 같은 기준일을 따름 | 11월3일 사용자 선택 후 구현 cd095d8405, 자동 재생·설정은 후속 커밋. Astra 시안 반영. 로컬 PC·모바일과 verify_as_of_view 통과. 운영 영수증은 일일 이력. [비교](feature-evolution/2026-11-03.md) |

10월23일 후속 적용성 검토는 같은 날짜 보고서의 ‘기능군별 적용 가능성 검토’에 누적했다. 우선 권고는 기존 MACD/BBW 검색 연결→주/월봉·선택 종목 비교→산업 성과맵이다. 이는 구현 순서 제안이며 자동 착수 승인이 아니다. 이미 배포된 RSI·업종 복수 선택·결과 값/날짜/정렬을 새 후보로 반복하지 않는다.

10월24일11:43 도착한 일일 호출에서 구간 측정 후보를 실제 검증했다. 별도로 운영 검색 개선분 미반영을 발견했으며 원인·복구는 미확인이다. 이전 배포 성공 이력과 현재 운영 상태를 분리한다. 정시 실행 성공·자동 복구 완료로 보고하지 않으며 매일 예약을 유지한다.

10월25일 정정: 위10월23~24일 제안 순서는 당시 기록이다. 이후 사용자 승인으로 MACD/BBW·일주월·주월 패턴 검색이 배포됐으므로 미구현으로 재추천하지 않는다. 운영 미반영 문제도 후속 공개 publisher source 반영으로 처리됐으며, 오늘 www marker16b814를 확인했다. 실제 일일 비교 결과는 [10월25일 보고서](feature-evolution/2026-10-25.md)에 누적한다.

## Aside 연결 기준

공식 개발자 문서: https://docs.aside.com/help/developers

2026-10-20 공식 Windows 설치 스크립트의 Authenticode 게시자
`AT YOUR SIDE INC`와 타임스탬프를 확인해 CLI 1.26.1020.1855를 설치했다.
사용자 PATH는 변경하지 않았다. 현재 실행 경로는
`%LOCALAPPDATA%/Aside/CLI/current/aside.exe`다.

실제 `repl`에서 TradingView Stock Screener 문서를 열고 본문을 읽었다.
이는 별도 Aside AI 모델 호출이나 MCP 전역 등록 성공을 의미하지 않는다.
명령 도움말과 `guide repl`을 읽은 후 지원되는 API만 사용한다.
CLI 설치·읽기 연결과 로그인·모델 위임·게시 권한은 서로 다른 상태다.

```powershell
python scripts/run_kstock_feature_agent.py prepare
python scripts/run_kstock_feature_agent.py observe --url "https://www.tradingview.com/support/solutions/43000718866-tradingview-stock-screener-trade-smarter-not-harder/"
python scripts/run_kstock_feature_agent.py observe --url "http://127.0.0.1:4275/anomaly"
```

마지막 명령은 기존 하네스로 공개 프리뷰가 실행돼 있어야 한다.
관찰 도구가 종료 코드 0을 반환해도 로딩·차단·오류 화면이면 기능 검증이 아니다.

[tv-chart]: https://www.tradingview.com/support/solutions/43000746464-getting-started-with-supercharts/
[tv-screen]: https://www.tradingview.com/support/solutions/43000718866-tradingview-stock-screener-trade-smarter-not-harder/
[tv-tables]: https://www.tradingview.com/support/solutions/43000718744-working-with-tables/
[tv-watch]: https://www.tradingview.com/support/solutions/43000739708-watchlist-alerts-your-trading-edge/
[tv-features]: https://www.tradingview.com/features/
[tv-fundamental]: https://www.tradingview.com/blog/en/smarter-insights-with-fundamental-graphs-53091/
[tv-replay]: https://www.tradingview.com/support/solutions/43000474024-how-do-i-turn-bar-replay-on/

### 10월25일 사용자 선택 후 구현 순서

구간 측정 하나를 먼저 완성해 실제 캡처와 결과를 전달하고 피드백을 받는다. 다음 후보는 목적별 추가 보조지표, 그다음 분할 차트다. 지표 종류·계산/검색 연결 범위는 아직 선택하지 않았으며 뒤 기능을 자동 착수하지 않는다. 관심목록·검색 저장·종목 비교·산업 성과맵은 보류 후보로 유지한다. 관심목록/검색 저장은 계정 없이 기기 내 저장으로도 가능하므로 계정이 필수라는 판단은 하지 않는다.

### 10월26일 후속 선택과 직접 검증

사용자가 ADX/DMI·분할 차트를 선택해 구현·검증했고, 실제 TradingView 비교 후 세 수치 동시표시와 간결한 설정/도움말도 승인했다. 앞의 10월25일 미선정 상태는 이후 선택으로 대체된다. 새로운 추천으로 반복하지 않는다. [날짜 보고서](feature-evolution/2026-10-26.md)에 계산 근거·실제 조작·수치·원복·제약을 보존했다. TradingView3선DMI와 영상 재생은 이번 미확인이다.

앞으로 새 상호작용은 Aside 직접 사용→보이는 결과 확인→KSTOCK 같은 동작 비교→원복·캡처 설명 순서로 검토한다. 관련 공식 영상이 있으면 실제 재생 구간을 기록하고, 없거나 재생하지 못했으면 구분한다. 상세 절차는 로컬 evolution/delivery 스킬과 기존 explain 도구 한 곳에서 관리한다.

10월27일: ADX/DMI·분할은 b0c938c로, 세 값 동시표시·기간명·접힌 도움말 개선은 9b0de83a6c로 운영 배포와 PC·모바일 확인을 마쳤다. 새 추천에서 제외한다.

10월28일: event 범주를 직접 비교했다. 운영 공시 표시 정정과 disclosure-markers-restore 후보를 추가했고 예정 일정은 fundamentals-calendar에서 자료 확보 후로 유지한다. [기록](feature-evolution/2026-10-28.md)
11월3일: Aside 직접 REPL이 다시 정상 동작했다. 상세차트 바 리플레이를 실제 사용·원복하고 KSTOCK 검색 충족일 화면과 비교해 as-of-chart-replay를 추가했다. [기록](feature-evolution/2026-11-03.md)

10월29일: 조건 검색에서 기간 수익률·52주 고저를 직접 비교해 두 후보를 추가했다. [기록](feature-evolution/2026-10-29.md)
