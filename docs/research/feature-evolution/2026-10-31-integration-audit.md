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
