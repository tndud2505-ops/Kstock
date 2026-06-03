# Review Of Operator Onboarding Deck

## Verdict

The deck is useful for understanding the current project structure.

It is accurate enough for onboarding, but it needed five operator-facing clarifications to better match real usage:

1. real-trading readiness is often blocked by account/Gateway/session state, not only by candidate logic
2. pending-order and cancel continuity must be tracked separately from engine on/off state
3. current long-term/AI issue collection is still news-first by default, while the official-evidence-first path is a target direction rather than a fully completed default path
4. document memory also needs a trust boundary: core docs are current rules, `.harness/` is a support layer, and archived Superpowers plans are history
5. short-term live ordering is no longer best described as globally disabled; it is explicitly armed behind Gateway gates and hard caps, while AI Lab / Long-Term remain non-ordering

## Findings

### 1. Missing explicit real-trading readiness explanation

- Why it matters:
  operators can leave the deck thinking recommendation/execution logic is the main blocker, while real start is frequently blocked earlier by Gateway, account auth, password, or stale live sync conditions.
- Confirmed from:
  `docs/strategy_memory/SHORTTERM_AUTOTRADE_RUNTIME_GUIDE.md`
  readiness section and freshness windows.
- Action taken:
  added extra speaker notes after Slide 05.

### 2. Missing explicit pending-order continuity explanation

- Why it matters:
  operators can wrongly assume engine stop equals order stop, or can misunderstand `fill_pending` as a filled local state.
- Confirmed from:
  `docs/strategy_memory/SHORTTERM_AUTOTRADE_RUNTIME_GUIDE.md`
  and `docs/strategy_memory/STRATEGY_CATALOG.md`
  pending-order continuity sections.
- Action taken:
  added extra speaker notes after Slide 06.

### 3. Current-vs-target issue collection mode needed clearer separation

- Why it matters:
  the deck correctly said the issue loop is AI- and queue-mediated, but operators still need a sharper statement that the current default automation is news-first and not yet the same thing as a complete official-evidence pipeline.
- Confirmed from:
  `docs/strategy_reviews/2026-05-28_longterm_ai_issue_queue_plan.md`
  and the current collector/classifier workflow.
- Action taken:
  added extra speaker notes after Slide 10.

### 4. Document lifecycle boundary needed to match current governance

- Why it matters:
  operators and future agents can over-read old planning artifacts or assume
  every validation should create more documents.
- Confirmed from:
  `AI_CONTEXT.md`, `docs/PROJECT_MAP.md`, and
  `docs/process/OPERATING_SYSTEM.md`.
- Action taken:
  added a deck slide and notes explaining that core docs are the current source
  of truth, `.harness/` is a thin support layer, and
  `docs/archive/superpowers/` is completed planning history.

### 5. Live-order guardrail wording needed to match the current runtime

- Why it matters:
  operators can misread `live ordering disabled` as a permanent architecture
  statement, when the current short-term runtime actually uses explicit
  Gateway arming plus hard order caps.
- Confirmed from:
  `docs/daily_history/2026-06-02.md`, current Gateway status, and the live
  runtime behavior after capped re-arming.
- Action taken:
  updated the deck note, speaker notes, and addendum so AI Lab remains
  non-ordering while short-term live submit is described as explicit arming
  plus hard caps rather than a blanket disabled state.

## Result

- Deck: still valid
- Speaker notes: strengthened
- Documentation lifecycle boundary: added
- Live-order guardrail wording: updated to explicit arming + hard caps
- Recommended usage:
  present the PPT together with the updated notes file so the operator hears both the clean structure and the real operational caveats
