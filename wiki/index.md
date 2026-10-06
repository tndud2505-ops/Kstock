# KIWOM Wiki

This wiki is the navigation layer for humans and agents.

Use it to choose the right active doc or record entrypoint. Do not treat it as
the place that owns raw history, operator rules, validation commands, or
scratch artifacts.

## First Read Path

차트 점수 개편(2026-10-06 승인, 구현 진행 중)은
[확정 계약과 TradingView/Fidelity 근거](../docs/research/classic-chart-patterns.md#approved-public-comparison-contract),
[하네스 검증 범위](../docs/process/task-validation-matrix.md#chart-comparison-agreement-bundle)를 먼저 읽는다.
공개 비교 모드에서만 두 점수를 교체한다. 이전의 ‘차트 모양은 점수 영향 없음’은
기존 기준 설명이며 새 비교 모드까지 금지하는 지침으로 적용하지 않는다.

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
