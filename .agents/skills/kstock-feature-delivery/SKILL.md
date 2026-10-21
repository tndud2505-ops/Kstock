---
name: kstock-feature-delivery
description: Implement KSTOCK public search or chart features with consistent dates, numeric evidence, contextual help and search-to-detail verification. Use for requested feature implementation; daily TradingView research stays in kstock-feature-evolution.
---

# KSTOCK public feature delivery

Read the project context map and operating system first. Use the existing site
harness; do not create another release runner or make daily research implement
features automatically.

## Decide what the user needs to see

For each new condition or indicator, trace: input and observation date → saved
value → search comparison → matching date → detail reading. Identify missing
data and warmup explicitly. A chart viewport is not a calculation seed. Keep
search periods fixed or clearly labelled when chart settings are adjustable.

Choose placement by the decision:

- Search criterion and example: beside its input, with `PublicInfoHint`.
- Selected-date value and unit: beside the chart or oscillator that depicts it.
  Reuse the right-axis value badge and shared hover/click date; avoid a duplicate
  reading row or separate date-navigation controls unless explicitly requested.
- Why this stock matched: existing search-results row, with the saved match date.
- Candidate / confirmed / ended state and actual score inclusion: existing
  pattern analysis row. A visible drawing does not establish score inclusion.
- General concept or schematic: collapsed help in that row. Label the picture
  as a concept; never draw an unobserved future leg as actual price.

Reuse existing rows and help interactions. Don't add another summary card or
repeat a whole explanation in the search, legend and sidebar simultaneously.
Help should explain what the number means, its unit/date and relevant limitation;
keep source plumbing out of the product.

## Preserve meaning

For scored shapes use saved `ComparisonEvidence`, projected by
`comparisonAnalysis`, and `evidenceLifecycle`. Do not borrow thresholds from the
separate educational classic detector. Recognition, breakout, reaction and
termination dates mean different events. Derive an absent numeric threshold
only when saved anchors and the actual scorer unambiguously establish it; otherwise
explain the rule without inventing a price. An outer support guide is not
necessarily the failure landmark.

For public RSI use the shared chart calculator and `rsiSearchColumn`; preserve
warmup/null and completed-session semantics. RSI is a dimensionless 0–100
indicator, not a comparison score. Missing export columns must not become zero.
Search values use the published prefix; chart settings do not change search.

Presentation/search work does not authorize recommendation weights or live
order/risk changes. Classify publication correctly: additive search-history
exports are data changes and must not enter the immutable-data UI-only lane.

## Verify proportionately

Use `scripts/run_kstock_site_harness.ps1` with the actual worktree and available
port. Confirm its marker before judging the screen. The existing browser
verifier includes the feature-explanation flow; extend that flow when a new
feature needs a distinct user interaction.

For relevant additions inspect:

1. A real matching stock: search → detail, same date/value/criterion.
2. One counterexample or missing-data case that could mislead users.
3. Candidate vs confirmed vs ended when lifecycle meaning is involved.
4. Desktop and narrow view: readable value, open/close help with touch/keyboard,
   no clipped controls, no browser error introduced by the change.

Test formulas, data identity and meaningful semantic boundaries. Avoid tests
that merely pin wording, timestamps or counts. Record source, rendered marker,
observed data date, screenshots and limitations in the daily history. Use the
existing deployment/recovery rules after verification.
