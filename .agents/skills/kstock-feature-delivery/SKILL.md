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
  Reuse the right-axis value badge and shared hover/click date. For related lines
  that users need to compare together (ADX/+DI/−DI), put all readings in the
  existing pane legend, following one date without extra clicks. Keep the axis
  selection optional, missing values as dashes, and small nonzero values visible.
  Avoid a separate reading panel or duplicate date-navigation controls.
- Why this stock matched: existing search-results row, with the saved match date.
- Candidate / confirmed / ended state and actual score inclusion: existing
  pattern analysis row. A visible drawing does not establish score inclusion.
- General concept or schematic: collapsed help in that row. Label the picture
  as a concept; never draw an unobserved future leg as actual price.

Reuse existing rows and help interactions. Don't add another summary card or
repeat a whole explanation in the search, legend and sidebar simultaneously.
Keep the default screen uncluttered: search-selected metrics add their result
columns and relevant chart panes/overlays temporarily. Removing the search removes
those automatic additions. Keep explicitly edited indicator preferences separate;
changing another control must not save all search-added indicators as manual choices.
Multiple search indicators remain visible when focusing one result's date.
Help should explain what the number means, its unit/date and relevant limitation;
keep source plumbing out of the product.

For multi-parameter indicators use precise input names (DI period versus ADX
averaging period). Lead help with what the values mean; keep calculation details
in a closed disclosure. Reuse `verify_adx_split_chart` for simultaneous readings,
shared pointer/selected date, independent numeric evidence, settings and
keyboard/touch help at desktop/mobile widths. Do not change formulas to match
a screenshot from a different feed or seed history.

Before copying a new TradingView interaction, follow the evolution skill's
direct-reference procedure: actual application and observed result, official
help/video when available, and restoration. Carry the source/captures and any
video URL/time range into the dated report and existing `explain` brief. Reuse
valid recent evidence for small refinements. This reference check informs the
existing site harness; it is not a second release framework or permission to
implement unselected daily recommendations.

Keep result labels short. Put fixed periods, meaning and units in the existing
header help; use a unit in the column label where needed instead of repeating it
in every numeric cell. Latest values share the page's data date; repeat a row date
only for historical matches or older observations. Round for scanning without
changing raw filtering/sorting or hiding the sign of a small nonzero value.

For every new user-visible feature, concise contextual help, actual screenshot
patch notes and desktop/mobile verification are required by the user's standing
instruction. Apply them within the existing feature/browser flow, not a new gate.
For public patch notes, group related released changes under one concise Korean
summary that expands to one actual screenshot and a short explanation. Preserve
release dates and original meaning, label historical imagery as illustrative,
and let users open the image at full size. Don't present unshipped previews as
released. Reuse the site's browser verifier for disclosure keyboard/touch access,
image loading, help, dates and numeric readability at desktop/mobile widths.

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

MACD (12/26/9) and BBW (20/2) search columns use `indicatorSearchColumns`
from the same calculator. Preserve numeric precision for threshold and zero-cross
comparisons; round only display text and keep a small nonzero value visibly nonzero.
`requestedIndicator` opens the matching pane at the selected date using the fixed
search settings. MACD histogram is MACD minus signal, not the MACD line value.

When the user requests one feature at a time with feedback, finish the selected
feature with desktop/mobile captures and receive that feedback before starting
the next. Honor an agreed pre-publication preview instead of publishing it through
the automatic completed-UI lane; record the current target in the daily history.

Presentation/search work does not authorize recommendation weights or live
order/risk changes. Classify publication correctly: additive search-history
exports are data changes and must not enter the immutable-data UI-only lane.

## Timeframe views

Keep day/week/month aggregation shared between public period-search export and the detail display. Recompute OHLCV, moving
averages and indicators from same-frequency bars, including available warmup;
never mix daily indicator history into weekly/monthly calculations. Exclude a
truncated leading period from calculation. Use the published market calendar and
actual data cutoff to distinguish closed periods; stale data is not a completed
current period merely because wall-clock time advanced.

Analyze patterns on closed period bars only. Show candidates, confirmations and
invalidations with the selected timeframe and observed anchors, and say explicitly
that these patterns can filter public search but do not contribute to daily scores or orders.
Keep drawings scoped to stock and interval. Opening a daily search match returns
to daily view. Reuse `verify_chart_timeframes` in the existing site verifier for
OHLCV, independently calculated RSI, pattern selection, help, mobile layout and
return-to-daily checks. Do not add a separate publication gate.

Period-pattern search belongs in the existing chart-shape filter. Add its result
column only while selected; keep the chart score daily-based. Export summaries
into the existing chart-analysis index after immutable history export, using the
same closed-period detector as detail. Keep daily detail and score artifacts
unchanged when attaching period summaries. Route results with interval, pattern
identity, as-of and source hash; never silently show a changed pattern as the
original match. Missing history stays unavailable, not zero or a positive match.
Reuse `verify_period_pattern_search` for real filter selection, conditional
columns, mobile access, reload/clear and matching detail overlays. This is a full
data release and the existing publisher source must retain the export step.


## Timeframe search navigation

Use one compact timeframe selector in the chart and filter. Reuse pattern
diagrams for weekly/monthly choices while preserving their distinct lifecycle
conditions. Hide the search-results menu for direct or symbol-only entry.
Group pattern evidence by the actual criterion timeframe: a short heading for
one group, tabs for multiple groups. Keep requested period evidence and source
identity independent of the currently viewed chart. Activating even an already
checked pattern restores its timeframe without toggling it off. Daily numeric
evidence opens the matching daily date and indicator through the value itself.

Avoid global show/hide controls, generic date/empty/return-to-daily banners and
separate RSI navigation buttons. Keep concise contextual help and independent
loading/error/retry for daily and period evidence; do not hide daily errors when
a period condition exists. Reuse `verify_period_pattern_search` for mixed
daily/period tabs, period reactivation and daily numeric navigation on desktop
and mobile, along with the existing source-identity checks.

## Past-date chart view

The detail chart's replay (캔들 카드 ▶ 여기서 재생, one TradingView-style block: play/pause, inline speed·bars choices, exit) truncates the source with `chartUntil` before every
derived calculation: daily/period bars, indicators, shapes (same precompute scorer on
the prefix), comparison pane and disclosure markers. Hide current-only levels and any
search drawing anchored after the date; keep score/info/trading values on latest data.
Keep the control to the single compact group; no date or helper copy (the quote shows the date). A new chart feature must read the truncated source,
not `chart` directly. `verify_as_of_view` checks quote/date against source closes.

## Verify proportionately

For public industry comparison, reuse the existing published parent groups and
state classification. Selecting an industry updates both its period-return graph
and stock table. A selected stock adds one comparison series; replacing/clearing
it, changing industries or excluding it with a filter must not leave an unrelated
line. Plot absolute returns (%) against the same-period industry and accepted
candidate means. The table's industry-relative difference is percentage points
(%p), not the stock's plotted return. Missing history stays missing; do not bridge
it with invented zero returns. Label the overall cohort as 전체 후보 평균, never
a market index. These horizons are overlapping return windows, not a price path.

Keep existing stock judgments and liquidity meaning. The top visible stock is
compared by default; selecting a row replaces it. The comparison area shows the
stock name with an arrow as its detail link and one line of judgment reasons, so
rows show only the Korean name, period differences and judgment. Reuse the 종목검색
control shell for search and keep the list and detail frames inside the same
outer box and height rule as the shared public tables. Sorting uses the column
headers. Keep one %p help in the table header. Preserve industry navigation and browser history
on desktop/mobile without adding separate chart/table tabs. Validate these flows
inside the existing public browser verifier and use an actual comparison screenshot
for the expandable patch entry.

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


## Temporary chart range measurement

Reuse the drawing menu and `verify_range_measurement` in the existing browser
verifier. Pointer/touch endpoints use selected height prices; keyboard endpoints
use closes. Explain that distinction beside the tool. Returns use the first
selected price, while bar intervals and calendar days are non-negative. Count
only the same close-valid candles the chart plots; same-bar selection is zero
intervals. For week/month use observed last-session dates and mark incomplete
periods. Keep one transient result outside saved annotations, scope it to stock
and interval, and reject secondary touch pointers. Preserve the existing drawings.
Keep preview patch entries visibly marked until the user approves publication.
