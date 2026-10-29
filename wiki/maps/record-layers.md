# Record Layers

## 원본 근거와 계산 결과

매수 근거 SQLite는 당시 사실과 후속 사건을 보존하는 비공개 기록이다.
주문·체결의 권한과 실제 수량은 기존 원장이 소유한다. 캐시·리뷰 요약은
교체될 수 있으므로 원본 근거와 동일시하지 않는다.
[보존·식별자·평균원가 계약](../../docs/strategy_memory/entry-evidence-and-performance.md)을
먼저 읽고, 정정은 원본을 바꾸지 않는 후속 사건으로 연결한다.
[10월29일 정정 리뷰](../../docs/strategy_reviews/2026-10-29-strategy-performance-and-score-alignment-review.md)는
11:16 KST 동결 자료이며 현재 계좌 상태가 아니다.

Use this page when the question is about history, rationale, or review evidence.

These layers stay raw on purpose. The wiki should point to them, not rewrite
their day-by-day content into summary prose.

## Record Layers

| Layer | Purpose | Entry doc |
| --- | --- | --- |
| Daily history | What changed on a given day and why | `docs/daily_history/daily-history-index.md` |
| Decision history | Durable rationale for choices that should outlive one day | `docs/decision_history/decision-history-guide.md` |
| Strategy reviews | Review-by-review market and trading evidence | `docs/strategy_reviews/strategy-review-guide.md` |

## Rules

- Keep daily notes as daily notes.
- Keep decision files as rationale records, not wiki summaries.
- Keep strategy reviews as evidence records, not rewritten guidance pages.
- When the same lesson repeats, promote only the durable part into an active
  core doc such as `docs/strategy_memory/durable-strategy-memory.md`,
  `docs/project-map.md`, or `docs/process/operating-system.md`.

## When To Promote Instead Of Repeat

- The same confusion or rediscovery happened more than once.
- A workflow rule changed and future agents need it early.
- A strategy lesson is now durable enough to live in strategy memory.
- A record entry is still accurate but too slow to rediscover repeatedly.
