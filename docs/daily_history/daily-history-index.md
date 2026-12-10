# KIWOM Daily History Index

Last updated: 2026-12-10

- [2026-12-10 — KSTOCK 서비스 중지와 Git 백업](2026-12-10.md)에 엔진·컨테이너 정지, 공개 사이트 중지 문구, 로컬 작업 백업 브랜치를 기록했다.

- [2026-12-05 — 로컬 작업 폴더와 보관 기준 정리](2026-12-05.md)에 삭제한 작업 폴더·데이터 사본·개발 로그와 보관 기준을 기록했다.

- [2026-12-04 — N95 배포 복구와 저장 공간](2026-12-04.md)에 키움·원장 재대조, 배포 전 권한 확인, 전송본 정리와 백업 미완료를 기록했다.

- [2026-12-03 — N95 저녁 메모리와 번개장터 소실 매물](2026-12-03.md)에 OOM 기록, 장기 연구 중복 방지와 USED PICK 서버 검증을 기록했다.

- [2026-11-28 — 매매·운영 주간 점검과 장후 일정 변경](2026-11-28.md)에 보호매도 시세 리플레이, 게시·재수집과 모의 평가의 실행 순서, 장기 배분 근거를 기록했다.

- [2026-11-25 — 저녁 매매 분석 시간 분리](2026-11-25.md): 장 마감 업로드(20:30 전후)와 겹치던 장전 판단 결과 평가·체결비용 학습·모의투자를 21:40·21:50·22:00으로 옮겼다. 서버 설정 값만 바꾸고 매매 스케줄러만 같은 이미지로 다시 만들었으며, 남은 확인 항목을 함께 적었다.

- [2026-11-24 — 게시기 보류 원인 수정·종목정보 정리](2026-11-24.md): 메모리 부족으로 끊긴 11/23 업로드가 소스 교체와 다음 날 장 마감 게시를 막은 원인을 고쳤다. 거래 없는 종목의 기준가 표시, 차트 상태 7줄 정리와 떼어 본 창 크기 수정을 운영에 올리고, 매매 정상 여부를 읽기 전용으로 확인했다.

- [2026-11-23 — 공매도·대차, 공시 연결과 일봉 최신성 표시](2026-11-23.md): 공매도·대차 11개 값을 기본 화면에 두고 차트 D 표시와 DART 원문을 연결했다. 일봉 지연 경고 시점을 바로잡고 MORI CAM 광고 이미지를 교체했다.

- [2026-11-20 — 검색 결과표 가독성과 테마 검색어](2026-11-20.md): 종목검색 결과표를 정리하고 테마 버튼과 검색어 결과를 맞췄다. 정기 공개 게시기 반영 상태를 기록했다.

- [2026-11-19 — 종목 차트에서 돌아올 때 검색 복원](2026-11-19.md): 상세 차트에서 돌아와도 이전 검색 조건이 유지되게 했다.

- [2026-11-18 — R 배포 종료·정리 기록 main 반영 완료](2026-11-18.md): 최종 배포의 실제 종료 후 보류를 해제하고, 폴더 정리의 코드·문서 커밋을 최신 main과 통합했다. 원격 이력 보존을 확인하고 완료 확인 예약을 제거했다.

- [2026-11-17 — 저장 공간 복구·비교 화면·로컬 폴더 통합](2026-11-17.md): 운영 복구와 R 화면의 실제 반영/대기 상태를 기록했다. 원시 자료를 Kstock 내부로 통합하고, Git 이력이 보존된 작업 폴더와 내용이 같은 데이터·생성 캐시를 정리했다. 미저장 소스와 유일한 복구·거래 근거는 보존했다.

- [2026-11-13 — 봉봉이 운영 복구와 페이지별 포즈 반영](2026-11-13.md): 기존 봉봉이 복구 후 후원·소개·패치 내역·개인정보·약관·투자 유의사항의 여섯 포즈를 main에 반영하고 Pages8aea8bdb에 게시했다. 공개 게시기88b2af1baa65도 승격해 정기 게시 시 유지하며, 매매 서비스 보존과 PC·모바일 운영 검증을 완료했다.

- [2026-11-12 — 관심종목·저장 검색 운영 반영](2026-11-12.md): 실제 기준선 갱신 후 기존 UI 하네스로 1회 게시(d6590e316), 자료 해시 보존·www/apex 일치·PC/모바일 저장 동작 확인. 모아곰 배너와 네이버 태그도 운영 반영. 클라우드플레어 봇 통제의 서버 요청 영향과 규칙을 기록했고, 168330 장기 매도가 체결됐다.
- 같은 날 후속: 검색 설정으로 필터·저장 필터·관심종목을 통합하고 적용 필터를 접었다. 공통 목록의 여백·긴 업종 표시와 PC 가로형 운동 시연 배너를 정리했다. UI 게시76481eb7과 기존 공개 소스 전달까지 완료해 정기 게시기에도 같은 소스를 설치했다. 자료·매매 서비스 보존과 실제 PC/모바일 검증은 당일 기록에 있다.

- [2026-11-11 — 장기 매도 버그 수정 배포와 오늘 매매 점검](2026-11-11.md): 9/16 주문 전 차단 기록이 장기 매매를 막던 버그를 고쳐 배포했다(f1367973b, 03:00 검증). 오늘은 주문 0건이고, 장 마감 수집 보류 때문에 장기 계획이 없어 168330 매도는 다음 계획부터 가능하다.
- 같은 날 경쟁사 비교: TradingView 실제 필터 적용·원복과 FINVIZ·알파스퀘어 공식 자료를 비교했다. 12:31 보류 해제 후 남은 정기 게시 완료 확인·기존 하네스의 재발 처리를 우선하고, 후속 후보는 관심종목·검색조건 저장으로 정리했다. 제품 변경은 없으며 캡처 미확보 범위를 기록했다.
- 같은 날 사용자 선택 후 관심종목·검색조건 저장을 시안에 따라 구현했다(ad8a2390c). PC·모바일과 저장·복원·상세 차트 별표를 검증하고 main에 반영했다. 운영 배포는 누적 차이에 매매 스케줄러 변경이 있어 UI 전용 하네스가 업로드 전에 중단했으며, 기존 f1367973b 운영을 유지한다.
- [2026-11-09 — 기존 기능 사용감 개선 회차 시작](2026-11-09.md): 격일 사용감 개선 세션을 이 채팅 heartbeat로 인계했다. 운영 실사용 점검과 TradingView 공식 설명 비교로 재현된 표시·탐색 불편 5건을 고쳤다. 운영 반영 상태는 당일 기록을 따른다.

- [2026-11-07 — 공개 정보 누락과 상세 패널 개선](2026-11-07.md): 거래대금 보완의 사적 계산 보존 경계, 자정 이후 기업정보 지연 원인, 책갈피와 가독성, 차트 검증과 산업군 분리 시안. 검증·운영 반영 상태는 당일 기록을 따른다.

- [2026-11-06 — 산업군·상세 UI 인계 배포와 그래프 설정 유지](2026-11-06.md): 11/05 UI 전체와 후속 그래프 보기 저장을 운영 Pages에 반영하고 PC·모바일을 검증했다. 아침 게시의 공용 도움말 누락을 보완해 공개 게시기 교체도 exit 0으로 완료했다. 두 배포의 실제 영수증, 기존 봉인본의 npm 실행기 복구, 자료·사적 서비스 보존 근거를 구분해 기록한다.

- [2026-11-05 — 상세 화면 설명 UI 통합](2026-11-05.md): 검색결과·차트분석·종목정보의 설명 순서와 표시를 통일하고 전체 조건을 자세히에 보존했다. 검증·최종 리뷰·운영 반영 상태는 당일 기록을 따른다.

- [2026-11-04 — 산업 화면 기업 선택·정보 연결](2026-11-04.md): 상단 탭과 하단 선택 표, 키움 기업 지표의 기존 일일 수집 연결을 구현했다. 실제 서버 표본 응답과 로컬 테스트를 확인했으며 화면·운영 반영 상태는 당일 기록을 따른다. 기존 채팅의 코드·기록은 보존하고 새 매매 리뷰는 실행하지 않는다.

- [2026-11-03 — 야간 수정 배포 후 아침 수집·장 초반 매매 확인](2026-11-03.md): 11/02 장 마감 게시가 새 코드로 21:53 성공했고 사이트에 2f91ffaa0f가 반영됐다. 아침 수집에서 장전 빈 봉은 0개였다. 차트 전략은 09:15에 신호3개를 검사했고, 실시간 시세와 손익비 규칙으로 진입하지 않았다. 엔진·매수 차단·미체결 모두 정상이다.

- [2026-11-02 — 서버 복구와 공개 문구·후원 안내](2026-11-02.md): 산업 비교는 실제 조사만 수행했다. 서버 정리·재부팅과 조회 전용 연결 복구를 검증했다. 공개 소개·문의 문구 정리와 후원 페이지를 Pages 6fae408c로 게시하고 운영 PC·모바일 및 공개 데이터 해시 보존을 확인했다.

- [2026-10-31 — 매수 근거 릴리즈 복구·재배포 확인](2026-10-31.md): 첫 계좌 점검 실패와 자정 경계 복구를 보완한 뒤23ecc43ab7 실제 인계exit0. 네 서비스·현재 설정·새 장기 계획·원본 가격 기준1,973건 확인, 주문841·보유5·미체결0 보존. 4GiB 실제 유지 확인; 서버 정리·재부팅은 대기 중이며 아침 scheduler의 브로커 인증 점검 실패를 별도 기록했다. 정상 신규 매수·체결 연결은 미확인. 일일 TradingView 비교에서 하루 상대 거래량 검색을 기존 평균 거래량 검색과 구별해 후보·실제 캡처를 기록했다. 250거래일 검색·차트 UI·공개 API를 main a874에 통합하고 서버 및 Pages5b8277db/data c06422까지 게시·운영 검증했다.

- [2026-10-30 — 매수 근거·평균원가 성과·승인 위험 정책](2026-10-30.md): 구현·AWS 배포 후 22시 독립 확인. 필수742tests/128subtests·위키33통과, 실제 손실 회복 매도 생략과 정규 성과 실행 확인. 23시 사용자 승인으로 여섯 결함 보완, 필수798tests/146subtests 및 최종 보유 연결76tests/14subtests 통과; 하네스·위키·운영자 문서 갱신. 운영 릴리즈 영수증은 당일 기록 참조.

- [2026-10-29 — 공개 화면 수정 게시와 수익률·점수 정합성 리뷰](2026-10-29.md): 패턴 범례 합치기·거래 없는 기간 지표 안내·패치 내역을 게시하고 공개 게시 서비스만 6247eff3e6로 교체해 정기 게시에 유지. 운영 원장 기준 전략별 손익, 두 단기 전략 차이, 사이트 가중치 검토(매매 변경 없음). TradingView 52주·기간수익률 비교 포함.
- [2026-10-28 — 운영 배포 8e570f0f9d 완료](2026-10-28.md): 공개 검증 크롬 분리(2g)·공개 API 메모리 순위·배포 병목 수정을 네 번의 안전한 되돌림 끝에 반영했다. 08:20 premarket 정상 적용, 보유·주문 보존.
- [2026-10-27 — 장 시작 매매 점검과 운영 구조 검토](2026-10-27.md): 장 시작 매도 3건 확인, 운영·배포·토큰 구조 총괄 검토, 배포 병목 1·2번과 크롬 분리 구현, 공개 게시 OOM 원인 기록.
- [2026-10-26 — 구간 측정·봉별 패턴 검색 UI 배포](2026-10-26.md): 구간 측정 공개 후 봉 선택 메뉴·주월봉 그림 검색·결과 탐색 정리, 자동 publisher 반영과 운영 PC/모바일 확인.
- 같은 날 장기·단기 체결 리뷰와 향후 단기 전략 등록 구조를 구현했다. 새 전략 활성화 없이339tests/51subtests 통과, 운영 설명 검증; 실제 배포 상태는 일일 기록의 후속 결과를 확인한다.
- ADX/DMI·분할 검증, Aside 로그축·ADX 실제 비교, 세 수치 동시표시와 접힌 도움말, 직접 조작/영상 관찰 기록을 기존 스킬·하네스에 통합했다. 배포 상태는 같은 날짜 후속 기록을 따른다.

- [2026-10-25 — 관심목록 비교·누적 기록 통합과 분리 커밋 규칙](2026-10-25.md): Aside 실사용·원복, 완료 후보 갱신, 누락된 연구 도구/문서 통합과 코드·문서 별도 푸시 지침.
- [2026-10-23 — 기능군별 적용성·화면 설명](2026-10-23.md): RSI 결과 열·한국 히트맵·배당 필터 실사용과 캡처 기반 비교, 별도 기능 구현 이력.
- [2026-10-20 — 초기 Aside 조사·미완성 W 검토](2026-10-20.md): 일일 조사 범위, 전역/로컬 지침 분리 및 운영 회복 기록.


- [2026-10-24 — MACD·BBW 검색·이미지 패치 내역 정식 배포](2026-10-24.md): 서버 최신 자료의 전체 검증과 공개 publisher 반영, 실제 운영 PC/모바일 확인 완료. 도움말·실제 이미지 패치 내역·하네스를 기능 완료 절차로 지정. 일·주·월 차트와 주·월 패턴 검색, 오래된 개별 종목 제외까지 후속 배포 완료.

- [2026-10-21 — chart lifecycle explanations and RSI search](2026-10-21.md): Common state/score explanations, dated RSI search and chart readouts, contextual help and reusable feature-delivery checks.

- [2026-10-17 — AdFit laptop placement and reporting verification](2026-10-17.md): Right rail from1024px, confirmed report metrics and mobile-report evidence limits.
- [2026-10-16 — market-open runtime and public publisher recovery](2026-10-16.md): Separate engine observations and sealed publication/browser timeout recovery.
- [2026-10-15 — two-strategy handoff and public UI](2026-10-15.md): Actual engine handoff, advertising placement and public review fixes.

- [2026-10-14 — server publication autonomy repair](2026-10-14.md): Today's trading observation, collected-but-unpublished public data, installed-source publication and bounded upload recovery; AdFit-only display ad conversion.

- [2026-10-13 — recovery, shared memory and chart research integration](2026-10-13.md): Actual AWS/public recovery receipts, 3397 MiB pool, independent no-symmetric replay and main integration. Research remains order-free; previous replay and revised pool-binding validation are recorded separately.
- [2026-10-12 — deployment preparation and chart strategy research](2026-10-12.md): Industry repair, memory and handoff safeguards, loss review, matched exits and three-month chart replay.

- [2026-10-11 — report UI corrections, industry identity and handoff recovery](2026-10-11.md): Corrected event-to-overlay identity, selected condition evidence, score sorting, case-insensitive category lookup and count units; scanner and long-term peer comparisons use stored official-industry identity with research scores labelled separately. Also recorded guarded recovery and fresh publication.
- [2026-10-10 — short-sale absence, compact scanner status and advertising](2026-10-10.md): Made verified absent short histories informational across collection, operator consumption and public validation, with collected-count UI; also compacted scanner status and replaced the desktop detail ad placement.
- [2026-10-09 — long-term market baseline and table alignment](2026-10-09.md): Removed the clipped desktop action column, aligned the four remaining candidate columns, and added the whole-candidate market baseline to industry and stock return comparisons.
- [2026-10-08 — 점수 도움말·설정 및 산업군 UI](2026-10-08.md): 공통 도움말, 단계별 점수 근거, 적용·취소 설정과 산업군 그래프 개선. 최종 수정본 통합 배포 요청 및 검증 기록.
- [2026-10-07 — public chart score release](2026-10-07.md): New chart/trend basis, five settings groups, independent chart-score column and final AWS/public publication receipts.

Use this index before reading individual daily files.

## Recent Feature Timeline

- [2026-10-10 — PC 상세차트 Adsterra 300×250](2026-10-10.md#pc-상세차트-adsterra-300250-전환): 승인된 상세 placement를 발급해 기존 Adcash 슬롯과 정적 로더를 제거하고, 목록 160×600 Adsterra 및 모바일/태블릿 AdFit은 유지했다.

- [2026-10-09 — KSTOCK server storage retention](2026-10-09.md): Replaced
  multi-gigabyte full-history rollback clones with one verified shallow prior
  generation, added source-bundle cleanup, and reduced bounded Docker retention.

- [2026-10-09 — 장기 산업군 시장 평균·표 정렬](2026-10-09.md): 데스크톱 상세 열을 제거하고 네 열을 정확히 정렬. 산업군·종목 수익률 비교에 `시장 평균(전체 후보)`를 추가하되 지수 수익률이 아님을 명시.

- [2026-10-08 — 산업군 상세 흐름 차트](2026-10-08.md): 중복 비교 제목을 제거하고 산업명·추세를 큰 시장 대비 `%p` 그래프의 제목으로 통합. 데스크톱 후보 행을 세로 정렬하고 기존 모바일 막대·상세 펼침은 유지.

- [2026-10-06 — 공개 화면 표시·Adcash 배너·모바일 로딩](2026-10-06.md): 한국시간 통일, 패턴 조건 중복 제거와 산업군·검색어 링크 보존, 수평 가이드의 가격·역할 표시. PC 상세차트의 300×250 배너를 Adcash Display로 전환. 모바일 가격 축 축소, 페이지 코드 분리와 준비된 화면 우선 표시. 저장된 점수 설정을 적용 검색 조건에서 제외. 고점·박스 종합 조건과 구성 근거를 한 항목으로 묶고 실제 충족 분기로 설명.

- [2026-10-05 — 5년 자동 조회와 Adsterra 배너](2026-10-05.md): 공개 1,977종목 이력 연결과 휠·핀치 과거 조회, AWS 공개 게시 소스 통합. 승인된 160×600 PC 우측 배너 전환과 기존 소형/차트 AdFit 유지, 롤백·게시 증거 연결.

- [2026-10-04 — 상세차트·5년 조회와 운영 경계](2026-10-04.md): 세 탭·모바일·광고 통합 배포, 19종목 5년 차트 공개, 기존 분석·매매 입력 분리. 위키/운영 안내와 `chart-history` 검증 묶음 연결. 최초 정규 자동 실행과 중단 복구 보완점은 별도 확인 대상.

- [2026-10-03 — detail-chart evidence clarity](2026-10-03.md): Reproduced Noroo Paint resistance/downtrend overlap and duplicated condition counts. Shared color legends, reduced default labels, actual anchor prices and mean-level distance, solid/dashed segments, visible exclusive-view controls, shared tab visibility and honest loading/retry states. Public presentation only; score/data/trading rules unchanged.

- [2026-10-01 — trading review and authorized tomorrow-readiness repair](2026-10-01.md): Official unfilled SELL cancellation confirmed; stale-source collection preflight, scoped long-term freshness and dated order reconciliation repaired and locally tested. Guarded latest AWS release and data/plan receipts pending.

- [2026-09-30 — AWS public publisher continuity](2026-09-30.md): Authorized the existing public-only source handoff for the completed chart-analysis UI; preserve schedules and private services, with runtime receipts as activation evidence. Simplified scanner results to a count and made 검색 필터 visible with a funnel icon and blue tint. Extended automatic chart analysis to all recommendation combinations using shared scanner predicates and visible caution states.

- [2026-09-29 — search and chart presentation](2026-09-29.md): Staged condition search, independent recommendation selection, responsive ad coverage, automatic chart-analysis tab, compact evidence lists and theme/industry relocation.

- [2026-09-28 — production version mismatch](2026-09-28.md): Read-only checks
  confirmed www/apex and the AWS public publisher still use source16c02022,
  while the immutable search-remake recovery remains available. No redeployment
  or runtime mutation was performed.

- [2026-09-24 — public data receipt repair](2026-09-24.md#public-data-publication-receipt-recovery):
  Fixed publication inventory rejection of declared chart-analysis files while
  retaining integrity/private-field checks. Focused tests passed; server
  activation and refreshed publication remain pending.

- [2026-09-23 — indicator pane readability](2026-09-23.md): Reduced default
  lower-pane height, strengthened right-side scale/value readings and shaded
  the RSI 30–70 reference range without changing indicator scales or formulas;
  made chart toolbar menus open one at a time.
  Added real indicator calculation history, complete chart-characteristic
  help and agreed representative priority. The second user-requested release
  adds actual search-condition drawings with individual/all/exclusive toggles;
  ambiguous visual forms remain deferred for discussion.
  User feedback then unified analysis/search checkboxes and added named MA lines,
  endpoint distance brackets and simpler setup explanations.

- [2026-09-22 — optional daily volume](2026-09-22.md): Made volume selectable
  in the stock-detail indicator menu and added draggable price/indicator pane
  heights; queued subsequent classification and
  visual-explanation work for sequential discussion with the user.

- [2026-09-21 - daily chart indicators](2026-09-21.md#public-chart-indicators-phase-1):
  Added optional Bollinger/BBW, RSI and MACD with shared date navigation and
  browser-local settings; recorded later candidates in the public-service queue.

- [2026-09-21](2026-09-21.md): Integrated precomputed chart data with the compact
  UI, hash-keyed shared reads, no browser scan fallback and static delivery gates.
  Prior job code remains unreferenced; no score or trading-rule change.
  Approved chart-first redesign adds readable axes, MA20-only initial display,
  compact tool menus and on-demand analysis/information panels.

- [2026-09-19 — pattern scan navigation](2026-09-19.md#pattern-scan-navigation-and-inline-progress):
  Keep completed results and manual pause across stock-detail navigation, key reuse
  to actual public inputs rather than download time, and embed progress in the
  pattern picker. Separate server-precompute and live trading work remain unchanged.

- [2026-09-19 — scanner copy cleanup](2026-09-19.md#public-scanner-copy-cleanup):
  Removed repetitive theme/pattern instructions, picker help and experiment
  headline badges; tightened gaps while retaining filters, SVG cards, result
  statuses and optional detail help. UI-only publication, separate from the
  still-staged analysis/precomputation migration.

- [2026-09-19](2026-09-19.md): Simplified the existing scanner filters without
  adding save actions, promotional headings or new navigation. Search, presets
  and selected conditions remain visible; four independent option sections
  start collapsed and preserve URL state. Added scoped blue/white styling,
  keyboard tabs and desktop/mobile interaction regression checks. Follow-up
  groups quick presets/trade choices together and theme shortcuts with stock
  search, leaving three manual-condition tabs. Filtering,
  scores, production data and private trading behaviour are unchanged.

- [2026-09-19 — classic chart-pattern UI](2026-09-19.md#classic-chart-pattern-search-and-explanation):
  Added actual-pivot pattern filters and existing-chart overlays, with in-context
  SVG explanations, explicit recognition/failure states and independent periods.
  Kept public ranking, broker and execution authority unchanged.

- [2026-09-16](2026-09-16.md): Repaired long-term REST order routing so sealed
  plan actions use the general broker adapter instead of the
  operator-liquidation-only path, while non-REST gateway reservations remain
  unchanged. Only the exact historical no-submit route block is retryable;
  ordinary duplicate suppression and all account, down-only quantity,
  time-window, price, and plan-identity checks remain in force. Preclose broad
  preparation now gives unavailable rows the existing versioned
  `insufficient_sample` zero identity instead of invalidating the whole scan.
  The public score settings now expose the four real factors and chart/quality
  controls with fixed internals explained in help; weak, extended, and
  unclassified charts default to zero credit while live anomaly deduction
  remains sealed at zero.

- [2026-09-15](2026-09-15.md): Corrected two safe-but-inactive live paths:
  supported executable short-term setups now receive bounded live-quote
  priority, and an approved long-term close decision sized to zero only because
  allocation was unavailable can recover quantity from the next session's
  ready matching policy. Score, risk, budget, ownership, price, duplicate-order,
  and SELL gates remain unchanged.

- [2026-09-14](2026-09-14.md): Restored the completed grouped scanner UI in
  production and changed quick filters to a single-selection model: choosing a
  new preset or trade characteristic replaces the previous quick selection
  while preserving manually built conditions. Also retained the short-term
  55-point threshold while neutralizing only missing lead/lag evidence, allowed
  bounded soft-risk long-term candidates, and repaired profile-change close-plan
  recovery without weakening order gates.

- [2026-09-13](2026-09-13.md): Reorganized the public scanner around desired
  chart structure and current price location, added moving-average comparisons
  and recent-cross filters plus five presets, and moved score filters behind the
  structural filters. Public projection fields, tests, and desktop/mobile
  behavior were updated; live trading behavior is unchanged.

- [2026-09-10](2026-09-10.md): Preserved the corrected public UI and current
  production data after stale-source deployments, then implemented structural
  target/RR gating, no-uplift sizing, next-session strategy-scoped SELL
  recycling, a hard 1m general order cap, 30-minute scan freshness, the 15:15
  BUY cutoff, and exact protective SELL cancellation/reprice safety. Updated
  strategy/AWS/operator documentation and validated thirteen existing-stock
  scenarios without claiming profitability.

- [2026-09-09](2026-09-09.md): Restored complete inactive scanner sort labels, retired the standalone `이용안내` page and `/manual` alias, and kept metric formulas beside the active tables and stock-detail fields. TypeScript, release build, 95 focused contracts and desktop/mobile Playwright checks passed; score and trading logic were unchanged.

- [2026-09-08](2026-09-08.md): Activated `88aaf9733` with the 50m / 30-40m holdings-capacity policy and local funding UI. Ready short/long capacity is bounded at24/16; current staged increase gives target36.25m and22/16 slots. Cash, single-order1m, daily caps and SELL protections remain. Root/main UI builds, 249 integration and255 safety tests plus leadlag235 passed (overlapping suites). New daily-model study/artifacts and coherent source integration remain pending; preserve dirty work and deployed ancestry before enabling GitHub handoff.

- [2026-09-07](2026-09-07.md): Started an isolated, eight-hour-limited AWS historical bootstrap at 23:54: all 1,983 members, August 31 common cutoff, two short histories restored only in private copies from exactly matching backups. Full tape and research-only weight validation are in progress, not automatic promotion or deployment. Completed public API static/memory input invalidation and isolated AWS daily-factor capacity verification: two dates, 669.498s cold versus 60.651s warm, exact parity and 241.95 MiB peak RSS with existing services healthy. New-model rollout and current-data recovery remain pending. Local factor reuse and same-session tape repair retain candidate-specific trading replay. Daily leader/follower integration preserves model fields and official-industry peers, rejects mixed legacy scores, and aligns browser tape descriptors. Existing AWS public retry succeeded at 21:58 with September 7 legacy RS data; private readiness remains unresolved. Earlier work: added visible public stock-detail help for
  score, chart, market, and short-sale/lending labels, and hid the industry
  performance chart/table for unclassified industry buckets. This preserves the
  public read-only calculation boundary and changes no broker, order, strategy,
  or service behavior; the UI-only bundle was merged to `main`, pushed, and
  deployed to Cloudflare Pages using existing static Friday data. Also added an
  AWS boot automation contract proving the systemd boot owner starts the full
  public/private Compose stack, while public deployment and private trading
  clocks stay separated. The contract merge was pushed to GitHub `main`; AWS
  source handoff/deploy was not run because both documented Lightsail SSH hosts
  timed out from the workstation, even though the Cloudflare public site stayed
  reachable. Added a read-only AWS release-handoff preflight so the next attempt
  can check remote prerequisites before any upload, service recreation, deploy,
  broker call, or live-order path; the preflight now reports bounded JSON and
  confirms source handoff was not invoked when SSH times out. Added a
  fail-closed GitHub-to-AWS release-handoff workflow so `main` pushes can become
  automatic AWS handoffs only after explicit repo variables, confirmation, and
  SSH secrets are configured, including an explicit `stage-only` or `full` mode;
  manual runs default to read-only preflight. The first push-triggered run
  executed only the policy job and skipped AWS handoff because those variables
  are not configured. Added a guarded GitHub setup helper that defaults auto
  handoff to disabled and can launch a preflight-only workflow after the current
  Lightsail SSH target is known, plus a read-only Lightsail discovery helper
  for AWS CLI environments. The latest helper push again skipped the AWS
  handoff job because auto-handoff variables were unconfigured. Non-secret
  repository variables are now explicitly disabled; AWS SSH secrets remain
  unset. A manual preflight-only dispatch failed before AWS access at the
  missing-SSH-secret guard, proving the handoff wrapper was not invoked. Later
  recovered the actual Lightsail host, deployed the trading normalization as
  AWS `9008af81`, restored live quotes to 32/32 and nine-position monitoring,
  and passed private readiness/live-order audit. The increased 50m planning,
  1m/order, 10,000-share, and four/cycle ceilings are applied, while defensive
  policy and the scheduler-owned public-data pause correctly keep effective new
  BUY at zero until a qualifying public checkpoint. The separate collector
  token request remains a public-pipeline warning; no test order, cancel,
  manual pause release, or Cloudflare deploy was used.

- [2026-09-05](2026-09-05.md): Completed bounded account-evidence,
  order-journal, Linux lock, Docker rehearsal, and public partial-release
  repairs. Failed or malformed broker evidence now preserves local state,
  ambiguous submissions remain reconciliation-required, container rehearsal
  receives tests read-only, and coherent non-zero public subsets share one
  default policy. Also restored the previously completed public full-chart
  route, compact control row, concise copy, and approved visible AdFit detail
  slot without changing objective short-sale v3 calculations. No broker,
  service, or deployment action occurred.

- [2026-09-04](2026-09-04.md): Recovered objective short-sale v3 collection,
  scoring, public settings, table/full-chart fields, and simulation parity onto
  current main. Public research keeps a 0–10 point comparison range, while live
  candidates are explicitly capped at zero in shadow mode until a separate
  evidence-backed approval. The pre-deploy site moved from local port 4175 to
  dedicated port 4275 to avoid the VMCU localhost collision. Updated
  durable/operator docs; no deployment, broker call, order, or live activation
  occurred.

- [2026-09-02](2026-09-02.md): Restored the public scanner's filter labels,
  contextual help, and display units without changing calculation or URL
  contracts; consolidated full-chart color controls into one local-only
  popover; and added a full-chart-only industry-performance rail from existing
  public long-term data. No deployment, broker, order, engine, or autotrade
  behavior changed.

- [2026-08-30](2026-08-30.md): Added an isolated KSTOCK full-chart mode at
  `/stocks/:code?view=chart` using the existing completed daily-bar and stock
  detail payloads. The standard detail screen and score calculation remain
  unchanged; realtime, intraday bars, broker, orders, risk, and autotrade were
  not added. Desktop/mobile rendering and focused public UI contracts passed;
  the sealed site harness remained blocked by the existing stale static scan.

- [2026-08-26](2026-08-26.md): Changed the live scheduler's active-engine
  observation from the expensive full autotrade state to the lightweight
  control state, preventing false start timeouts while position monitoring is
  already active. The order, score, RR, stop, and buy-window rules are
  unchanged.

- [2026-08-25](2026-08-25.md): Added KSTOCK sitemap discovery, WebSite
  structured data, unique route/industry metadata, Open Graph synchronization,
  and data-derived sitemap dates; confirmed the supported Kakao AdFit SDK host.
  Added selected-symbol support to the production
  partitioned simulation stream, kept TOP 5 fixed, and verified the sealed
  1,984-symbol browser Worker without a public Simulation API call. Reused the
  completed post-close data instead of scanning again; no broker, order, risk,
  or live runtime authority changed.

- [2026-08-24](2026-08-24.md): Restored candle detail selection and the shared
  red-up/blue-down chart style, made the central criteria panel the only editor
  for RS and short-sale/lending research controls, and separated explicit RS
  leaders from the highest follower. Replaced rebuild-all public release gates
  with one sealed build and an explicit 90%-coverage partial-detail policy;
  core manifest, private-field, integrity, and zero-output failures still block.
  No broker, order, risk, or live runtime authority changed.

- [2026-08-19](2026-08-19.md): Prepared a local-only integration candidate
  that preserves the latest public UI and Kakao AdFit source while merging the
  verified engine recovery lineage through `bcfd5a19`. Engine/AWS/scheduler
  contracts, public UI contracts, and TypeScript typecheck passed. No runtime,
  broker, deployment, or external service was touched.

- [2026-08-17](2026-08-17.md): Removed the duplicate scanner score tab and
  explanatory panel while preserving score calculations, sorting, and global
  settings. Added the supplied Kakao AdFit 160×600 unit as a right rail at
  1360px and wider; narrower desktop and mobile layouts do not create the ad.
  No broker, order, risk, or autotrade behavior changed.

- [2026-08-13](2026-08-13.md): Kept the sealed 1,984-symbol trading and public
  data contracts intact while adding indexable stock route shells, per-stock
  search metadata, and an active-membership sitemap. Missing stock routes stay
  noindex, and the change grants no broker or order authority. Established
  avoidance of over-fitted management points as the first operating rule:
  derive changing counts and identities from the active seal, keep true
  capacity and authority invariants bounded, and do not hard-code one observed
  run as a second policy value. Also prevented an aged morning scan from
  launching another full public pipeline after the existing 08:40 autotrade
  clock; the observed 14:17 overlap had caused the 14:54 preclose live-quote
  pass to fail closed with Kiwoom 8005 errors.

- [2026-08-10](2026-08-10.md): Activated the sealed 946-symbol R2 replay in
  production Pages deployment `e24fc90c`, with ten sequential shards and the
  existing Pages gzip retained as full fallback. The deployed browser loaded
  all ten R2 shards, no Pages replay, and no simulation API; source, build,
  CORS, receipt, and full-universe checks passed. The archived 2,000-symbol
  universe remains blocked by the explicit 1,000-symbol safety caps and size
  evidence. Also reorganized the public simulation into primary
  performance, cumulative curve, always-visible period controls, and trade
  history. Removed the duplicate local weight panel, recommendation-lifecycle
  label, period toggle, and dual range slider while preserving the global
  settings event, replay calculations, static fallback, API/data contracts,
  and the unchanged local operator app. Updated the public methodology guide
  and responsive/DOM contracts to match. No broker, order, risk, or autotrade
  behavior changed. Later added the explicitly user-approved 946-symbol
  internal-weight canary: Sunday exact research, Monday 08:20 bounded profile
  application, four-position/one-new-BUY limits, after-close conservative fill
  cost learning, and automatic fallback on evidence/resource/profile failure.
  The 2,000-symbol production path remains blocked on the 2 GiB AWS host.

- [2026-08-08](2026-08-08.md): Fixed public scanner ordering so active user
  weights drive the default ranking, and changed gear-panel sliders to apply
  once after a short idle delay instead of recalculating on every slider step.
  Isolated weekly parameter input/search work into credential-restricted child
  workers, reduced a full local 946-symbol/36-profile run to 287.01 MiB peak
  RSS. Added the fail-closed R2 shard producer, one-shot create-only publisher,
  and sequential browser consumer; the first 946-symbol canary release was
  uploaded and verified through `data.kstockclock.com`, while production Pages
  remained on the single replay pending its clean-source switch. Browser
  settings remain comparison-only; 2,000-symbol activation, broker, order,
  risk, and autotrade behavior were not enabled or changed. Public-web
  typecheck and production build passed against the then-fresh snapshot.

- [2026-08-07](2026-08-07.md): Stopped prior public-pipeline failures from
  overriding the explicit no-run-on-restart policy, added bounded Docker image
  and build-cache retention to the AWS deploy harness, and replaced the
  Cloudflare-rejected 92.7MiB replay with one hashed gzip artifact that is
  decompressed and validated inside the browser Worker without dropping any of
  the 946 symbols.

- [2026-08-06](2026-08-06.md): Replaced the local long-term select pagination
  with the scanner-style numbered page window, ellipses, last-page shortcut,
  and previous/next controls. Corrected RS terminology,
  added exact metric explanations, and stopped manufacturing missing return-gap
  data from stored score differences. Added a hashed full-universe public replay
  bundle, browser-worker simulation, verified local bundle sync, and runtime-
  profile-aligned simulation defaults. Removed tracked runtime-generated
  `.artifacts` content from Git and the Docker context after it falsely blocked
  the AWS public pipeline. Added a fail-closed startup recovery that reruns the
  real public pipeline only after the previously failing production preflight is
  now clean; it never deletes the failure record or opens order authority. No
  order behavior changed. Also tightened narrow scanner table gutters, capped
  the table to its containing rail so the final action cannot be clipped, and
  added intentional right-side whitespace after the detail action; no data or
  recommendation behavior changed.
  Public scanner and short-sale surfaces were brought to the cleaner RS search
  rhythm, and public left/top navigation plus 이용안내 tabs now follow
  종목검색 → RS → 공매도 → 시뮬레이션 → 산업군.

- [2026-08-04](2026-08-04.md): Removed approximately 1,142 MiB of
  regeneration-only workspace artifacts while preserving runtime cache,
  dependencies, deployable bundles,
  environment files, source changes, and nested repositories with active or
  official-reference content. No trading or deployment behavior changed.

- 2026-08-03: Replaced scanner hover methodology prose with row-level numeric
  score arithmetic. Desktop hover/focus and mobile `점수 상세` now show raw
  quality inputs, 0-100 component scores, weights, contributions, combined
  score, and anomaly deduction; deployed without changing runtime trading.

- 2026-08-03: Published the shared short-sale/lending research editor with
  independently selectable today/five-day/twenty-day weights, an explicit
  five-session lending contract, combined-risk preview, and mobile layout.
  Recovered static production simulation by pinning it to the deployed profile
  and removing the defaults/policy load race; no broker, order, or autotrade
  behavior changed.

- 2026-08-03: Replaced the active walk-forward promotion gate with a latest-63-
  session, 36-profile short outer-weight selector and exact selected/runtime/
  consumer deployment parity checks. Local selection produced 55/15/30, but
  its replay lost -52.9218% with -66.6604% drawdown, so it was not deployed and
  no live order or safety gate changed.

- 2026-08-03: Published the container-width-aware scanner ledger layout to
  Cloudflare production. The eight result columns now compact to the actual
  content rail width, keeping the short-sale risk and detail columns visible
  beside the ad slot without changing the underlying snapshot.

- 2026-08-03: Recovered Kiwoom account authentication and the guarded AWS real
  engine, then replaced unbounded per-cycle debug JSONL with bounded daily
  runtime-event evidence and streaming search. Failures, warnings, order
  actions, and state changes remain reviewable; healthy cycles are sampled and
  full pipeline output is quiet by default. Trading, risk, order, and position
  behavior were not changed by the logging refactor.

- 2026-08-02: Completed fresh dynamic-membership anomaly v2 collection,
  weekly parameter evidence review, exact AWS stage-only safety verification,
  canonical public-site validation, and Cloudflare production deployment.
  Separated collection from cache-only static release, added source/dist/full-
  bundle receipts, removed prior-scan and fixed-count coupling, and retained
  all BUY brakes with zero orders. Non-fallback parameter promotion and the
  next real 08:20 application remain unproven.

- 2026-08-01: Reworked the public and local shared `/anomaly` view into a
  searchable/sortable full-universe table with visible score bands, 50/30/20
  short-sale windows, 85/15 short-flow/lending mix, observation coverage, and
  raw short-sale/lending fields. The sole 0..10 display deduction control is
  explicit about its non-execution boundary. When the static snapshot lacks
  full-universe `risk_pressure`, the UI reports score unavailability rather
  than zero and defaults to observed short-sale-ratio sorting. No deployment
  or live-order behavior changed.

- 2026-08-01: Unified scanner, recommendation, RS, short-sale/lending risk,
  long-term research, trading-candidate evaluation, and simulation on one exact
  active membership with a dynamically derived count. Smaller counts remain
  filter results. Removed active 2,000-code tooling/tests, kept one
  restoration-only archive, optimized point-in-time RS replay, and made public
  membership drift blocking. Strict static validation, 188 focused tests, and
  the canonical pre-deploy harness passed; no deployment or live-order behavior
  change was performed.

- 2026-08-01: Reverified the updated runtime-profile contract. Semantic,
  configured-domain, cross-field, current-session, and all-lane validation now
  pass; the active artifact directly validates as all-lane `fallback_applied`.
  Focused verification passed 126 tests plus three subtests. Non-fallback live
  promotion remains blocked by evidence and the unamended authority record.

- 2026-07-31: Finalized `short-loan-composite-risk-v2` with 50/30/20
  short-sale windows, 85/15 short-flow/lending weights, short-confirmed lending,
  no net-short component, and one `max_penalty 0..10` control. The anomaly UI
  uses one searchable/sortable full-common-universe table; the checked-in v1
  static artifact still requires a fresh v2 refresh. Also added shadow
  market/parameter research and a categorized fast-default test runner.
  Scanner-versus-long-term universe drift now emits a detailed warning while
  internal manifest and data-integrity failures remain blocking. No direct SELL
  rule or live order authority was added.

- 2026-07-30: Verified an 08:20 `operator_approved_auto_3m` application at
  RS 65 / chart 15 / quality 20 for the 946-code common core. This remains an
  explicit operator-approved path with 50/35/15 fallback, not proof of unbiased
  automatic promotion.

- 2026-07-29: Added the operator-approved recurring three-month 08:20 weight
  policy, exact common-core provenance and 50/35/15 fallback, common-core live
  entry allowlist derivation with allow-all still off, public weight-policy
  evidence, and a pre-build new-buy-fenced AWS deployment harness with rollback
  artifacts and strict account/runtime verification.

- 2026-07-28: Completed the shared 946-code calculation contract, added the
  max-10 short-sale/lending risk overlay, held 08:20 live weights at 50/35/15,
  updated the pre-deploy harness and operator docs, and verified fail-closed
  behavior against stale 2,000/125/one-year artifacts. Fresh static promotion
  remains blocked by invalid local Kiwoom credentials and a local
  NumPy/architecture cache mismatch.

- 2026-05-19: Added global KIWOM project operator skill, entry context docs,
  critical thinking protocol, multi-agent orchestration, daily project history,
  strategy catalog, agent introduction guide, decision history, UI verification
  guide, CTX UI/contract hardening, and then consolidated overlapping
  governance docs into `docs/process/operating-system.md`.
- 2026-05-20 to 2026-05-23: Hardened short-term autotrade readiness, CTX
  contracts, premarket checks, and Kiwoom session preservation/gateway split
  planning.
- 2026-05-24 to 2026-05-28: Added long-term research-only board work, gateway
  safety hardening, market/research shared-layer planning, and post-market
  review evidence.
- 2026-05-29 to 2026-06-01: Expanded ResearchLab / Long-Term official bridge
  workflows, issuer-clear evidence contracts, operator surfaces, and short-term
  autotrade pullback/sell-block visibility.
- 2026-06-02: Removed completed Superpowers plans from the active reading path,
  tightened post-review capture defaults, kept the support-layer workbench from
  turning into a second knowledge base, and recovered the Trading Center API
  before re-arming capped live orders and re-entering real autotrade.
- 2026-06-03: Added root quality-gate tool config and dependency metadata,
  excluded third-party/runtime noise from project-owned audits, and cleaned up
  the remaining workspace lint/dead-code/dependency findings surfaced by the
  raw report.
- 2026-06-04: Continued `/autotrade` operator copy cleanup by removing raw
  watch codes and English watch reasons, deduplicating watch-row notes,
  replacing `RR` with `손익비`, and shifting visible `API` / `CTX` / `RS`
  wording toward operator-facing action language.
- 2026-06-05: Improved stock-detail chart usability by making candles visible
  earlier, compacting the legend, moving the trade-plan summary below the
  chart, and scaling the chart around decision levels instead of distant
  targets; updated the operator onboarding HTML deck with the same chart-reading
  rule.
- 2026-06-06: Continued `/autotrade` operator cleanup by fixing stale blocked-tab
  drift, then added dedicated trading review agent routing, an operator-facing
  review-agent HTML guide, and a first-pass archive cleanup for stale early
  strategy/process notes.
- 2026-06-07 to 2026-06-09: Continued `/autotrade` operator/state cleanup,
  repaired Trading Center API/chart regressions, and added a weekday opening
  automation fallback path so the guarded real-autotrade start chain can run
  from the current workspace even when Windows Task Scheduler registration is
  denied.
- 2026-06-11: Cleaned up duplicate morning schedule owners by disabling stale
  `C:\DeVelop\KIWOM` Windows tasks, pausing duplicate Codex cron automations,
  keeping the repo-local Startup/forever-loop owner active, and re-arming
  Gateway live order submit ahead of the guarded `09:15` real-start window.
- 2026-06-13: Reviewed current real-trading readiness after the public/deploy
  split discussion, confirmed the local Trading Center API was initially down,
  verified Gateway/API startup still left Kiwoom disconnected and live trading
  blocked, and fixed the readiness checker so terminal `EXPIRED` partial orders
  do not appear as live working-order blockers.
- 2026-06-14: Kept the current public-web concept while expanding the stock
  search page into a read-only market explorer with incremental numeric and
  comparison filters, then simplified card-heavy areas and added a long-term
  industry flow table with verified stock/industry/theme search matching.
- 2026-06-15: Updated the public communication HTML board and operator
  onboarding deck so the public `/longterm` industry tab is described as a
  graph-first industry flow screen, then neutralized public-web scanner/detail
  wording so it reads as a search and filter engine rather than a
  recommendation or trading-signal surface, and added a second methodology page
  that explains concrete 산업군 탭 usage while leaving scanner-side help menu
  entry points for separate UI work.
- 2026-06-16: Added session-only `사용자 기준 점수` controls to the public
  scanner so users can re-rank search results with presets, `RS / 차트 / 품질`
  weights, and shallow quality-detail controls while preserving the saved
  snapshot score as the default baseline and keeping the public surface framed
  as search/comparison rather than recommendation.

- 2026-06-17: Removed the legacy desktop screener runtime and desktop-only
  PyQt UI layer, narrowed durable docs to the two active web UIs
  (`KIWOMWEB` and `public-web`), simplified stub validation so it no longer
  emits desktop runtime reports, and added the Obsidian knowledge overlay with
  repo-root Internal Vault lanes, a sibling Common Vault, and a sibling raw
  data layer.
- 2026-06-18: Fixed the Gateway account-hint path so `계좌번호 또는 뒤 4자리`
  no longer passes an unresolved suffix into Kiwoom account snapshot TR calls,
  which was triggering the `계좌번호 10자리` KHOpenAPI popup in some operator
  flows.
- 2026-06-18: Created and first-deployed the Cloudflare Pages
  `kiwom-public-web` public static site under the `user@example.invalid`
  account, using refreshed local read-only snapshots so the hosted site can
  update by daily redeploy without a live local API dependency.
- 2026-06-19: Recovered the logged-in morning real-autotrade path by refreshing
  Gateway/account state, arming capped Gateway live-order submit, waiting for a
  fresh full scan, and verifying the 09:15 engine start plus a reconciled
  partial target sell. Windows Scheduled Task registration still needs OS-level
  follow-up because the repo-local forever-loop fallback, not the scheduled
  tasks, owned the successful morning chain.
- 2026-06-19: Completed the public-web AdSense readiness pass by restoring the
  investment disclaimer route, replacing the news placeholder with market-memo
  copy, adding sitemap coverage, deploying the Pages production bundle, and
  verifying the live `/disclaimer`, `/news`, and `/sitemap.xml` routes.
- 2026-06-19: Consolidated the public `/methodology/industry` guide from
  repeated tab explanations into a single industry decision flow with distinct
  visuals for trend, turnaround, persistence, breadth, and stock selection.
- 2026-06-19: Clarified the KIWOM wiki/workbench separation by adding a
  physical `wiki/` project-understanding root, keeping `00_Hubs/` and
  `10_Project_Truth/` through `70_Communication/` as compatibility lanes,
  adding `.workbench/content-map.md` for support-layer routing, and adding
  `docs/process/task-validation-matrix.md` for scenario-based checks.
- 2026-06-19: Improved the local `KIWOMWEB` stock-detail chart labels so
  pullback entry bands read as `눌림 진입대` and rebound entry bands read as
  `반등 확인대` without changing recommendation or execution behavior.
- 2026-06-19: Cleaned up public methodology industry wording so it no longer
  reads like user-directed trading guidance, removed the old stock-review
  mini-guide labels, and consolidated the page around one `산업 흐름 구간`
  table including `과열 후 둔화`.
- 2026-06-20: Restructured the long-term industry workspace and public
  methodology page around two left modes, `산업군` and `개별종목`; `산업군`
  now has six fixed flow tabs with `3M/6M/12M` state-flow visuals and
  per-state 판단/확인/제외 copy, while `개별종목` has four score-axis tabs for
  selected-industry stock comparison.
- 2026-06-25: Audited the `docs/` tree by truth role, split the wiki into an
  active-docs map plus a record-layers guide, normalized active doc filenames,
  and removed empty dead doc buckets so future work starts from wiki navigation
  and core docs instead of folder crawling.
- 2026-06-26: Moved the local `/autotrade` summary strip onto shared local
  presentation primitives, tightened the operator route-boundary copy, and
  updated the local web docs/workbench so future UI cleanup can share public
  language without leaking execution controls into `ui-shared`.
- 2026-06-26: Recovered the real `09:15` opening chain for the current
  workstation by re-arming capped Gateway live-order submit, confirming the
  repo-local `run_kiwoom_auto_prepare_forever.ps1` fallback loop was already
  active, and documenting that Windows Scheduled Task registration is still
  blocked by local `0x80070005` access-denied permissions on this PC.
- 2026-06-26: Fixed the real autotrade daily buy/trade counters so
  non-submitted Gateway preview failures such as `PREVIEW_BLOCKED` no longer
  consume same-day buy slots, then applied the fix with an API-only restart and
  verified the live engine recovered with `003650` now blocked only by the
  Gateway max-order-value cap instead of a stale per-symbol buy-limit lockout.
- 2026-06-29: Disabled the active Windows Startup
  `KIWOM_Auto_Prepare_Forever.cmd` launcher again and wrote the repo-local
  `tmp/auto_prepare.paused` marker so Kiwoom auto-prepare no longer starts at
  PC logon by default.
- 2026-06-30: Fixed the public-web stock-detail/chart mismatch so the public
  scanner only exposes codes with real chart coverage or matching static stock
  assets, and direct unsupported stock routes now fail with an explicit detail
  error instead of a broken partial chart page.
- 2026-07-01: Disabled Kiwoom auto-prepare autostart by default, moved the
  pause-marker check before API/Gateway bootstrap, removed the current
  Startup/HKCU Run fallback triggers on the workstation, and stopped the
  running owner loop so Kiwoom API/login automation cannot recur unless
  explicitly re-enabled.
- 2026-07-02: Reviewed all public/local tab roles for practical news usage,
  confirmed the existing event pipeline already supports operator-grade
  summaries, inspected external Korean-market news/disclosure GitHub projects,
  and locked an operator-first news integration plan that starts with local
  watchlist and stock-detail evidence before any standalone public news page.
- 2026-07-03: Tightened the wiki-seeded Code GraphRAG so recent short-term
  simulation, pre-live verification, tomorrow go/no-go, and long-term engine
  changes route into dedicated task lanes instead of falling back to the older
  trading-review or generic execution buckets.
- 2026-07-04: Added a root workspace bootstrap path with `README.md`,
  `scripts/bootstrap_dev_env.ps1`, tracked Gateway/runtime env templates, and
  launcher-side env loading so a new Windows PC can clone the repo and recover
  docs, workbench, public-web, and local runtime entrypoints much faster.
- 2026-07-05: Restored the public manual/page guide shape, refreshed manual
  route previews, and reframed `/rs` from an `RS 점수` leaderboard into an
  industry leader/follower structure board with leader gap, similarity, trend
  state, and follower-candidate verdicts.
- 2026-07-06: Tried linking `/rs` to scanner-style `RS / chart / quality`
  weighting, then marked that approach superseded after the RS formula was
  narrowed on 2026-07-07.
- 2026-07-07: Simplified the visible RS formula to `leader gap + similarity`
  with trend fixed at zero, shared that RS formula between `/rs` and
  `종목검색`, and kept live recommendation/autotrade ranking untouched; also
  expanded the short-term autotrade operator communication deck with
  engine-state and `cycle_stalled` explanations.
- 2026-07-09: Aligned the backend short-term recommendation RS score with the
  visible `leader gap + similarity` RS formula, gave leaders the default
  similarity-only score, removed trend from backend RS scoring, removed
  similarity from recommendation quality scoring, and dropped the extra
  follower-strength preset similarity gate; added an autotrade candidate score
  basis so the operator can explicitly apply `RS / pattern / quality` weights
- 2026-07-15: Hardened the public Pages/AdSense review boundary with explicit
  route shells, real 404 responses, canonical and robots rules, an atomic
  948-stock export, and a research-only 2,000-stock long-term refresh while
  preserving anomaly code only on the local operator surface.
  before refreshing candidates while live execution/risk gates remain unchanged;
  added a reusable autotrade score-basis browser harness.
- 2026-07-16: Enabled the public `/anomaly` route with a verified Kiwoom REST
  snapshot from `ka90012`, `ka20068`, and `ka10014`, while keeping unsupported
  short-position balance and news claims out of the public contract.
- 2026-07-17: Reworked the shared public/local anomaly screen into a compact
  provenance rail plus two sticky-header tables, clarified lending versus
  executed short-sale meaning, and documented the exact collector formulas and
  limits without changing trading behavior; split the public methodology into
  separate `대차잔고` and `공매도 거래` guide tabs with legacy-link
  compatibility; also unified the shared simulation weight editor into one
  RS-style direct-adjustment disclosure, removed score presets and duplicate
  toggle text, and kept trading behavior unchanged; locked `사이트` to the
  current undeployed `public-web` bundle and added the canonical `4175` KSTOCK
  pre-deploy harness.
- 2026-07-18: Replaced the public methodology's generic diagrams for
  simulation, RS, and short-sale with screenshot-free virtual workspaces,
  compact example tables, and numbered reading steps while preserving the
  replay-only, comparison-only, and no-order safety boundaries.
- 2026-07-22 to 2026-07-23: Hardened the AWS public-data and private
  autotrade runtime, then replaced rounded scanner/long-term status panels and
  oversized simulation KPI cells with the shared compact information-rail
  pattern already used by the anomaly screen. The UI change preserves data,
  recommendation, and trading behavior.
- 2026-07-24: Rotated and hardened the AWS credential boundary, restored and
  audited private runtime health, then rebuilt and redeployed the 946-stock
  public bundle from AWS for AdSense re-review. The root `ads.txt`, crawler
  access, and custom-domain responses were verified after deployment.
- 2026-07-27: Added a public-only replay-base export for the short-term
  simulation page. Cloudflare Pages now serves an allowlisted one-year replay
  dataset, while the browser recalculates user-selected filters in a Worker;
  no account, order, position, or autotrade data crosses the public boundary.

## Recent Strategy / Policy Changes

- CTX context weakening is classified as an active defensive brake, not a
  proven price prediction engine.
- Preclose entry is classified as constrained pullback heuristic, not a broad
  next-day-riser engine.
- Pending-order continuity is classified as active execution safety behavior.
- Daily history must capture meaningful feature changes and rationale.
- `.workbench/` remains a thin development support layer, not a second memory
  system.
- The repo root is now the Internal Vault, `wiki/` is the physical
  project-understanding layer, `00_Hubs/` plus `10_Project_Truth/` through
  `70_Communication/` are compatibility lanes, `C:\DeVelop\Common_Knowledge_Vault`
  holds reusable external stock/UI knowledge, and `C:\DeVelop\KIWOM_Data`
  holds raw evidence outside durable docs.
- Completed Superpowers plans/specs should be deleted after their durable
  lessons are absorbed into core docs.
- Before adding a new document, first check whether the content belongs in
  `docs/project-map.md`, `docs/process/operating-system.md`,
  `docs/strategy_memory/strategy-catalog.md`, daily history, decision history,
  or strategy review evidence.

## Open Follow-Ups

- Refresh and validate a genuine full-universe
  `kiwoom-rest-anomaly-v3` / `short-value-loan-composite-risk-v3` static
  artifact before describing checked-in anomaly data as current or deploying
  it. Reported net short balance and KRX short-sale-overheat designation remain
  uncollected and excluded until separate verified adapters exist.
- Explicitly ratify the implemented 08:20 runtime-profile authority or restore
  the approved `operator_approved_auto_3m` lane in decision history. Runtime,
  deploy verification, and focused tests already use the profile contract.
- Retain configured-domain, lane-semantic, cross-field, current-session, and
  atomic all-lane validation. Keep the readiness failure contract explicit and
  tested: zero BUY caps, clear policy/consumer marker, block real start, and
  never treat stored candidate profile data as live application.
- Calibrate the continuous BUY curve against the operator's weak/good-market
  intent with replay evidence. At 20,000,000 KRW, strength 75 has a 600,000 KRW
  total hard cap and the 700,000 KRW level appears only near maximum strength;
  never lower candidate or RR gates merely to manufacture spend.
- Review preclose entry next-session outcomes with dated evidence.
- Keep Windows Discord/Gateway documents in rollback/diagnostic status unless
  an operator explicitly selects that lane.
- Keep this index current with weekly summaries so agents do not need to read
  every daily file.

## Links By Date

- `docs/daily_history/2026-05-19.md`
- `docs/daily_history/2026-05-20.md`
- `docs/daily_history/2026-05-21.md`
- `docs/daily_history/2026-05-22.md`
- `docs/daily_history/2026-05-23.md`
- `docs/daily_history/2026-05-24.md`
- `docs/daily_history/2026-05-25.md`
- `docs/daily_history/2026-05-26.md`
- `docs/daily_history/2026-05-27.md`
- `docs/daily_history/2026-05-28.md`
- `docs/daily_history/2026-05-29.md`
- `docs/daily_history/2026-05-30.md`
- `docs/daily_history/2026-05-31.md`
- `docs/daily_history/2026-06-01.md`
- `docs/daily_history/2026-06-02.md`
- `docs/daily_history/2026-06-03.md`
- `docs/daily_history/2026-06-04.md`
- `docs/daily_history/2026-06-05.md`
- `docs/daily_history/2026-06-06.md`
- `docs/daily_history/2026-06-07.md`
- `docs/daily_history/2026-06-09.md`
- `docs/daily_history/2026-06-11.md`
- `docs/daily_history/2026-06-12.md`
- `docs/daily_history/2026-06-13.md`
- `docs/daily_history/2026-06-14.md`
- `docs/daily_history/2026-06-15.md`
- `docs/daily_history/2026-06-16.md`
- `docs/daily_history/2026-06-17.md`
- `docs/daily_history/2026-06-18.md`
- `docs/daily_history/2026-06-19.md`
- `docs/daily_history/2026-06-20.md`
- `docs/daily_history/2026-06-22.md`
- `docs/daily_history/2026-06-23.md`
- `docs/daily_history/2026-06-24.md`
- `docs/daily_history/2026-06-25.md`
- `docs/daily_history/2026-06-26.md`
- `docs/daily_history/2026-06-29.md`
- `docs/daily_history/2026-06-30.md`
- `docs/daily_history/2026-07-01.md`
- `docs/daily_history/2026-07-02.md`
- `docs/daily_history/2026-07-03.md`
- `docs/daily_history/2026-07-04.md`
- `docs/daily_history/2026-07-05.md`
- `docs/daily_history/2026-07-06.md`
- `docs/daily_history/2026-07-07.md`
- `docs/daily_history/2026-07-09.md`
- `docs/daily_history/2026-07-10.md`
- `docs/daily_history/2026-07-15.md`
- `docs/daily_history/2026-07-16.md`
- `docs/daily_history/2026-07-17.md`
- `docs/daily_history/2026-07-18.md`
- `docs/daily_history/2026-07-19.md`
- `docs/daily_history/2026-07-20.md`
- `docs/daily_history/2026-07-21.md`
- `docs/daily_history/2026-07-22.md`
- `docs/daily_history/2026-07-23.md`
- `docs/daily_history/2026-07-24.md`
- `docs/daily_history/2026-07-27.md`
- `docs/daily_history/2026-07-28.md`
- `docs/daily_history/2026-07-29.md`
- `docs/daily_history/2026-07-30.md`
- `docs/daily_history/2026-07-31.md`
- `docs/daily_history/2026-08-01.md`
- `docs/daily_history/2026-08-06.md`
- `docs/daily_history/2026-08-07.md`
- `docs/daily_history/2026-08-08.md`
- `docs/daily_history/2026-08-10.md`
- `docs/daily_history/2026-08-11.md`
- `docs/daily_history/2026-08-12.md`
- `docs/daily_history/2026-08-13.md`
- `docs/daily_history/2026-08-14.md`
- `docs/daily_history/2026-08-19.md`
- `docs/daily_history/2026-08-21.md`
- `docs/daily_history/2026-08-24.md`
