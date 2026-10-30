# KIWOM Wiki

## 매수 근거와 성과를 읽는 순서

기존 단기는 반등·눌림·돌파를, 차트 단기는 별도 패턴 신호를 사용한다.
장기는 산업·종목 회복과 배분을 사용한다. 세 전략의 후보와 실제 체결을
혼동하지 않도록 [근거·성과 계약](../docs/strategy_memory/entry-evidence-and-performance.md)에서
기록과 계산 경로를 찾는다. 정확한 배수·장기 조건은
[전략 원본](../docs/strategy_memory/strategy-catalog.md#approved-entry-quantity-and-long-term-risk-policy),
과거 집계 정정은 [10월29일 리뷰](../docs/strategy_reviews/2026-10-29-strategy-performance-and-score-alignment-review.md),
실제 적용 단계는 [10월30일 기록](../docs/daily_history/2026-10-30.md)을 따른다.
추가 감사에서 발견한 여섯 결함과 수정·검증·배포 단계는
[릴리즈 확인 기록](../docs/strategy_reviews/2026-10-30-entry-evidence-release-verification.md)을 본다.
코드 수정 완료와 실제 운영 적용, 자연 발생 체결 확인은 서로 다른 단계다.

추가 화면 정정: 기준 설정은 차트 / 추세·가격 위치 / 선행·후행 / 공매도·대차 / 품질 순서다. 네 점수 비중 100%와 별도 감점을 구분하며 검색표에도 차트 점수를 독립 표시한다.

This wiki is the navigation layer for humans and agents.

Use it to choose the right active doc or record entrypoint. Do not treat it as
the place that owns raw history, operator rules, validation commands, or
scratch artifacts.

## First Read Path

October 13 main integration combines the [recovery evidence](../docs/daily_history/2026-10-13.md)
with the [offline chart research report](../docs/strategy_reviews/2026-10-13-no-symmetric-validation.md).
The [independent Docker lane](../deploy/chart-validation/README.md) has no live
order authority; its historical replay is separate from the production strategy.

차트 점수 개편(2026-10-06 승인, 공개 프리뷰)은
[확정 계약과 TradingView/Fidelity 근거](../docs/research/classic-chart-patterns.md#approved-public-comparison-contract),
[하네스 검증 범위](../docs/process/task-validation-matrix.md#chart-comparison-agreement-bundle)를 먼저 읽는다.
10월7일 승인으로 공개 사이트는 두 새 점수를 기본 단일 기준으로 사용한다.
이전 선택·유형별 고정 점수표는 사용자 화면에서 제거하고 서버·실매매는 유지한다.
이전의 ‘차트 모양은 점수 영향 없음’은 기존 계산 설명이며 공개 점수에 적용하지 않는다.
새 비교의 점수·모양 검색·차트 근거는 같은 저장 관측을 사용한다. 만료 재활성화 방지와
50점 사유 설명의 변경·검증 결과는 [당일 기록](../docs/daily_history/2026-10-06.md)에서 확인한다.

1. Read this page.
2. Open [Active Docs Map](maps/docs-map.md) for current working truth or
   [Record Layers](maps/record-layers.md) for raw history and review evidence.
3. Read the smallest relevant core doc in `docs/`.
4. Read code, tests, and runtime evidence only after the doc route is clear.

## Wiki Pages

| Page | Summary | Status |
| --- | --- | --- |
| [Active Docs Map](maps/docs-map.md) | Current docs that should drive normal work, grouped by task type | active |
| [Record Layers](maps/record-layers.md) | How to use daily history, decision history, and strategy reviews without duplicating them in wiki prose | active |
| [Knowledge Layers](maps/knowledge-layers.md) | Internal Vault, Common Vault, raw data, and workbench boundaries | active |
| [Modules](modules/index.md) | Project module understanding map | active |
| [Flows](flows/index.md) | Runtime, review, and knowledge-routing flow map | active |
| [Linux Docker · Pages · Autotrade Flow](flows/linux-docker-pages-autotrade.md) | 선행·후행 계산·가중치 학습·조건부 채택·사이트/엔진 반영의 합의와 원본 문서 안내 | active |
| [Concepts](concepts/index.md) | Reusable distinctions and vocabulary | active |
| [Wiki Guidelines](wiki-guidelines.md) | How wiki pages are shaped and maintained | active |
| [Wiki Log](log.md) | Reverse chronological wiki change record | active |
| [Inbox Observations](inbox/observations.md) | Unconfirmed project-understanding notes before promotion | active |

## Category Purpose

| Category | Purpose |
| --- | --- |
| `maps/` | Entry maps for active docs, record layers, and knowledge boundaries |
| `modules/` | Stable module roles and ownership |
| `flows/` | How data, decisions, reviews, and knowledge move |
| `concepts/` | Terms and distinctions that prevent repeated confusion |
| `inbox/` | Useful but not-yet-promoted understanding |

## Authority Boundary

- The repository root is the Internal Vault boundary for project truth
  (current checkout: `C:\DeVelop\Kstock`).
- Wiki pages route.
- Within that boundary, `docs/` owns durable project truth.
- Record layers stay in their own `docs/` folders as raw ongoing evidence.
- Skills and process docs tell agents what to do.
- `.workbench/` validates, captures, reviews, and proposes promotion.
- `C:\DeVelop\KIWOM_Data` remains raw evidence storage.
