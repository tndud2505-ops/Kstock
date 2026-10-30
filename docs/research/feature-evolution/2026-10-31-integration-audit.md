# 2026-10-31 브랜치·작업트리 반영 확인

사용자 요청: 배포 지연과 다른 브랜치·미커밋 변경의 main/운영 반영 여부 확인.
00:46~00:52 KST의 읽기 전용 조사이며 다른 소유자의 파일·배포는 변경하지 않았다.

## 확인 결과

- 원격 main: `bf8939bfbfbc248c9374a5d80cc6b45cc953033a`.
- www/apex 운영 marker: 둘 다 `e7cf464896012938ef89580f29b60e4bf1b19eb0`, data `521942555716ec610daba68e0fa464550721a9a3e7f149579de343e50a917d74`.
- 따라서 main과 현재 공개 운영은 같지 않다. 진행 중인 bf89 full/all 배포는 공개 자료 내보내기·품질 검사 이후 TypeScript/Vite 빌드로 진행했다. 배포 종료 영수증은 아직 없다.
- 기존 250검색 작업의 production/full 빌드와 PC·모바일 하네스는 통과했다. 코드 `062cc4fe26`, 문서 `858050074e`는 로컬에만 있으며 원격 main과 운영에는 없다. 새 main 통합 후 배포 대상 identity를 다시 맞춰야 하며 기존 봉인의 commit만 고쳐 사용하지 않는다.

## 이름 있는 브랜치

| 브랜치 | 판단 |
| --- | --- |
| codex/chart-explanations-rsi | 250검색·사이트 패치 내역·공시 검토 2커밋 미통합·미push |
| codex/download-ui-review | 154e8b78e3는 원격 별도 브랜치에만 있음. main 조상 및 동일 patch가 아님. 현재가 상·하한 표시 묶기, 이 조건만 보기 등 구현이 현재 소스에서 발견되지 않음. 과거 UX 변경을 그대로 합치기 전 현재 요구와 대조 필요 |
| codex/longterm-data-preparation | 브랜치 조상만 보면 미통합이지만 모바일 건수 2패치는 main에 동일 patch 존재. 준비된 산업행 재사용은 dc809d379d로 반영되어 실제 rows={industryRows}/useMemo 확인. 문서 차이 때문에 커밋 전체 patch-id가 달라짐. 기능 누락으로 처리하지 않음 |
| codex/strategy-instances / codex/longterm-runup-loss-guard 및 나머지 이름 있는 브랜치 | 현재 커밋이 origin/main 조상 또는 동일. 이것은 소스 통합 증거이며 모든 운영 활성화의 증거는 아님 |

## 작업트리와 미커밋 파일

등록된 작업트리 44개 중 경로가 존재하는 것은 37개, 7개는 과거 경로 흔적이다.
미커밋·미추적 항목이 남은 작업트리는 11개다. 그중 2개는 공개 생성자료나
Git bundle만 남고, 나머지 9개에는 코드·문서 후보도 있다.

원본 `C:/DeVelop/Kstock`의 로컬 main은 `3d1cf003c4`로 원격보다131커밋 뒤다.
생성자료·첨부이미지를 제외한 코드·문서 상태항목은33개다. 오래된 작업트리에서
미추적이라고 표시되는 문서도 최신 main에는 이미 있을 수 있으므로 이 수치를
누락 기능 수로 해석하면 안 된다. 자동 reset·clean·일괄 add를 하지 않았다.

이름 없는 과거 작업트리8곳에도 main 조상/동일 patch로 확인되지 않는 커밋이
있다. 토큰 복구, 엔진 정규화, 하네스 단순화, 과거 차트·배포·시뮬레이션 작업이다.
현재 구현으로 대체됐는지까지 의미 검토하지 않았으므로 전부 신규 누락이라고
단정하거나 과거 코드를 일괄 병합하면 안 된다.

## 증거와 후속

- 원시 inventory: `C:/DeVelop/KIWOM_Data/feature-evolution/2026-10-30/high-filter-disclosures/branch-integration-audit.json`.
- 커밋 patch 동등성: 작업트리 `tmp/high250-release/detached-patch-audit.json`.
- 250검색 최종 검증: `tmp/high250-release/final-build-session.json`, `tmp/kstock_sealed_dist_smoke_receipt.json`.
- 다른 소유자 배포: `/home/ubuntu/Kstock/tmp/source-handoff.20261030T142941Z`, `/tmp/kstock-deploy.full.all.20261030T142947Z.log`.
- 우선 현재 배포 종료 후 승인된250검색을 최신 main에 통합한다. 과거 미커밋 파일과 download-ui-review는 별도 검토 목록으로 보존한다. 이 조사만으로 다른 소유자 코드나 거래 동작을 변경하지 않는다.

## 원본 작업폴더의 문서 대조

미추적 표시가 있던 Aside 스킬/playbook, 10월20~25일 조사, 미완성W 검토,
기능 에이전트 도구 및 HTML 안내는 최신 작업트리에 모두 존재한다. 일부는 완전
동일하고 나머지는 후속 기록이 추가된 버전이다. AGENTS의 원본 추가 문장도
최신 내용에 포함된다. 운영규칙·source registry·project map의 일일 조사 경로는
이미 최신 위치로 통합돼 있어 예전 문장을 중복 삽입하지 않는다.
실제 빠진 10월20일 다운로드 UI 작업의 역사 기록은 해당 날짜 이력에 회수했다.
원본 공개 UI 코드 변경은154e8b78e3와 같은 작업이며 현재 구조에 맞춘 통합 담당이
처리한다. 원본 폴더 자체의 미커밋 상태/생성자료는 보존한다.

## 과거 작업의 의미 대조 및 통합 결정

후속 읽기전용 검토는8개 옛 detached 작업트리의14개 고유커밋과9개 작업폴더의
230개 소스·문서·bundle 경로를 대조했다. 전체원문은 원시증거로 보존하며
파일 존재나patch-id만으로 동작이 같다고 결론내리지 않았다.

| 과거 작업 | 확인한 현재 근거·처리 |
| --- | --- |
| REST 토큰 복구 | 3270532221의 동일 transport/test blob, 이후 a8877e27·33d08621ab의 별도 실행/수집 경로로 대체. 실행 alias나 합성 무거래봉을 복원하지 않음 |
| 엔진 정규화·q | 차트 도구는19f66c61cb/eccb066f82 및 후속차트로 대체. 옛20/6/4 한도는 현행 동적 funded24/16 정책과 충돌하여 제외 |
| 전체 차트 | ae7276b837·1e85c8efc1에 동일 차트·페이지·스타일·테스트 blob 존재. 후속 기능 유지 |
| 과거 숫자 필터·공시검증 | 284570a54a·5ec80b23d1·994d3e4a71·afa02ca0be에 동일 구현 근거. 옛 고정종목수/버전 차단은 현행 부분게시 허용정책으로 대체 |
| 공시 JSON1984개 | 과거 생성자료이며 소스 변경이 아님. 최신 public manifest와 무관하게 복사하지 않음. 현재 공시제공 문제는10월30일 검토결과를 따름 |
| 시뮬레이션 | 5ba94e5ed8에 동일 구현, ccc36265de에서 명시적폐지·981e5df03a 스타일제거. 복원하지 않음 |
| 주간 자동매매 정책 | 옛63/37 자동권한은 source-bound seal과weekly_search_enabled=false 경로로 대체. 복원하지 않음 |
| 공개 API 선택자료·검증표시 | 실제누락 재현 후 수정. A자료의 선택receipt를행과함께보존하고 점수정리 전 회수하여 B포인터 재조회 제거. fallback/default/empty는 unverified. 실제 endpoint 회귀검증 통과 |
| 하네스 단순화 | 비안전 분류/supportmetadata가 전체검사를차단하는부분과 파일수만으로자동capture하는부분만 좁게통합. 현행필수읽기·core/JSON무결성검사는유지 |
| 9월9일 완료기록 | 원시browser ok=true/engine active·paused=false·pending0/cycleOK/금액한도3skip을 주에이전트확인해 해당날짜이력·리뷰에역사추가. 현재runtime상태문서는옛값으로교체하지않음 |

원시 보고서 `tmp/high250-release/legacy-integration-findings.md/json`은 버전별경로와
동일blob근거를 포함한다. 다른 소유자의 파일·생성자료·복구bundle은 그대로 보존한다.

## 통합 검증 후 현재 상태

앞의 표는 최초 조사 시점이다. 이후 승인에 따라 154e8 UI를 최신 구조로 포팅해
로컬 커밋했고 PC1440·모바일390/320에서 범위 묶기·한 조건 그림·이전 표시 복원을
검증했다. API receipt 수정과 제한적 작업도구 정리도 통합했으며 primary의
API/카탈로그/workbench 검사57개 및26개 subtest가 통과했다. 코드와 문서는
별도 커밋한다. 다른 소유자의 bf89 실제 배포가 끝나기 전에는 remote main과
서버를 변경하지 않는다. 현재 수정의 운영 배포 완료를 뜻하지 않는다.
