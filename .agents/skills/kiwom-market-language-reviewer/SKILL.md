---
name: kiwom-market-language-reviewer
description: Verify KSTOCK stock-market terminology, calculation meaning, and user-facing explanations against current authoritative sources and actual code. Use for every KIWOM trading, strategy, recommendation, methodology, filter, score, or user-perspective UI review that contains market terms or numeric criteria.
---

# KIWOM Market Language Reviewer

## Purpose

Make every KSTOCK review answer three questions before judging the screen:

1. Is this a term people actually use in the Korean stock market?
2. Does the site calculate what that term normally means?
3. Can a non-expert tell what to look for and what the value does not prove?

This is a review skill. It does not authorize changes to scoring, recommendation,
orders, risk, autotrading, collection, or deployment.

## Required Workflow

For every user-visible market term, score, filter, or numeric threshold in scope:

1. Read the exact producer/consumer code and data field. Record formula, lookback,
   unit, denominator, sign/direction, missing-data behavior, and whether the
   threshold is fixed or configurable.
2. Search the current web for the term and its real market use. Prefer KRX,
   Financial Services Commission, Financial Supervisory Service/DART, Korea
   Securities Depository, Korea Financial Investment Association, Bank of
   Korea, and other first-party rule or data documentation. Use academic papers
   for theory and broker education/glossaries only to establish common usage
   when an official definition is unavailable.
3. Cite the exact page supporting each external claim. If current authoritative
   evidence cannot be found, mark the term `not_verified`; do not call it an
   official or standard term from memory.
4. Classify the label as one of:
   - `official_or_regulatory_term`
   - `common_market_or_technical_term`
   - `site_internal_label`
   - `ambiguous_or_misleading`
5. Compare source meaning with code meaning. A familiar term with a different
   formula is still misleading. Never infer a resistance line, trend channel,
   breakout, short-sale position, or predictive probability from a proxy that
   does not calculate it.
6. Translate the result into user language: what it is, how this site measures
   it, what high/low means, when it helps, and the main misreading risk.
7. Recommend the shortest accurate screen label plus one- or two-sentence hover
   help. Keep formulas and methodology detail on the methodology page when they
   would overload the working screen.

## Numeric And Theory Rules

- Every visible number needs a unit, range or scale, lookback, comparison
  direction, and a concrete example when the raw number is not self-explanatory.
- Separate a legal/reporting threshold, an observed empirical boundary, a
  technical-analysis convention, and a KSTOCK starting value. Label KSTOCK-only
  thresholds `사이트 내부 기준`; never present them as universal market rules.
- Separate correlation from direction, volume from value, short-sale execution
  from lending balance, balance from change, price location from breakout, and
  risk-control evidence from proven return edge.
- Treat investment theory as a hypothesis unless current academic or repeated
  out-of-sample evidence supports predictive use. A commonly used term is not
  proof that the filter improves returns.

## Review Output

Use a compact table when several terms are in scope:

```text
화면 용어 | 분류 | 실제 시장 의미 | 우리 계산 | 사용자 해석 | 오해 위험 | 권장 이름/도움말 | 출처
```

Then report:

```text
confirmed_from_code:
confirmed_from_sources:
site_internal_or_inference:
not_verified:
highest_priority_user_gap:
recommended_next_action:
```

Rank missing data or copy changes as `필수`, `있으면 좋음`, or `보류`. Prefer a
small number of decision-changing facts over adding every available statistic.
