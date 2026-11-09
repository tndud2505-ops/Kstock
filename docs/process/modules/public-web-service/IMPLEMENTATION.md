# Public Web Service Implementation Notes

## November 7 — public observations and detachable information

`scripts/public_daily_trade_values.py` supplements the exported public copy
from existing `cache/daily` files. Legacy `trading_value`/`거래대금` values are
won; REST `trade_value` retains ka10081's million-won unit and is converted once.
Twenty-session averages end at the saved price session and require twenty valid
observations. Short-sale denominators use the exact numerator session recovered
from the matching saved anomaly snapshot. Missing, conflicting or invalid data
remains unavailable. This path neither collects broker data nor writes shared
research/anomaly caches. Original score inputs and saved scores are preserved;
supplemented short-sale ratios are display-only observations.

Public fundamentals freshness uses the existing latest-completed-KRX-session
calendar, so midnight and weekends do not invalidate a current observation.
Future timestamps, explicit failed/stale observations and genuinely older data
remain stale. Same-day collection reuse is separate and does not skip the next
scheduled collection. Cached re-export projects the original fundamentals cache.

The stock-information sections share `DetachableInfoSection.tsx`: desktop
title double-click or the adjacent action detaches/redocks the existing subtree;
dragging and resizing persist geometry only. A new visit starts docked. Narrow
or coarse-pointer screens use a modal sheet. Live selection, expanded content
and graph settings remain shared with the original section. The approved concept
is a design reference; its headline and mock figures are not production content.
Bookmark help covers definition, formula, units, source, time and interpretation.
The user guide is `project-communication/kstock-chart-reading.html`; validation
and actual publication status are recorded in the November 7 daily history.

## November 5 — one publication harness across models

`run_public_ui_release.py` copies the hash-verified production bundle into its
existing run directory and passes `-DataRoot` to `build_public_pages_bundle.ps1`.
The build uses that same input for quality checks, Vite copying and the source
seal. It never swaps `public-web/public/data`; a Windows reader holding the
checkout directory no longer creates a rename/restore failure. Vite's build-only
`KSTOCK_PUBLIC_DATA_ROOT` is set and restored by the existing build script, not
a separately maintained operator configuration. Data refresh cannot be combined
with this read-only input. Deploy reads the sealed dist, not checkout data.

Publication uses the existing `ui-fast` browser profile; `full` retains feature
acceptance interactions. Data validation remains independent: UI-only reuse of
the existing production-marker data hash selects fast validation only when the
resolver proves the actual staged input matches and no canonical calculation or
contract path changed. Unverifiable/changed inputs promote to full; scheduled
data publication remains full. Both browser profiles preserve exact sealed identity, core rendered
routes, required assets and private/API-write boundaries. Failed checks invalidate
the prior smoke receipt. The full feature suite is not claimed as run by the fast
profile. No new service, schedule or model-specific harness is introduced.

The UI wrapper and validation profile resolver share source-authority resolution.
A server public projection is not a canonical-main ancestor: a legacy equivalent-tree
projection is admitted only through a matching successful handoff receipt and exact
reconstructed Git identity. New server seals export `approved_main_commit` only from
the validated image-owned proof, with no retained public UI/calculation drift; marker
and receipt must agree. Canonical ancestry, unchanged data and UI-path admission still
apply. Actual production commit/data/asset identity remains the concurrency and recovery
key. Repository-only publisher maintenance files do not run in a static upload and
are installed separately through the existing public source handoff. No baseline flag,
SSH dependency or persistent override is added to the UI release lane. The source
snapshot includes the sealer so future publisher builds retain this authority.
The preview harness also prints the original bundle-sync failure before validating
a fallback local bundle, so a later freshness failure cannot erase its cause.

Native Codex and Claude follow `AGENTS.md` (`CLAUDE.md` imports it). Their actual
completion proof is the existing deploy receipt and production marker, not model
wording, a preflight, unit tests or a successful push. Claude's native login and
the Codex-connected Claude 2 reviewer are distinct environments. See the November
5 daily history for observed validation and actual deployment status.

## November 4 — selected-company industry information (implementation)

The industry workspace keeps the existing left industry accordion and lower
stock-selection table. The selected row drives the upper return/company/trading/
short-sale-and-lending tabs; tab changes do not reorder or replace the lower
list. Return mode and visible-series controls sit above the plot. Subjective
stock judgments and volume adjectives are removed from this public surface;
classification formulas and private trading logic are unchanged.

`domains/market_data/public_company_fundamentals.py` owns the public-only
projection of Kiwoom `ka10001` market capitalization (`mac`, provider units of
100 million KRW), PER, PBR and ROE. Dividend yield is intentionally excluded.
`scripts/refresh_public_company_fundamentals.py` uses the existing REST transport,
credentials and rate limit. The existing daily pipeline invokes it with the
accepted active universe before the static export; no new scheduler is added.
Cache-only/resumed publication reuses cached observations without broker calls.

`cache/public_company_fundamentals.json` is projected to the accepted published
membership in `data/company-fundamentals.json`. The static exporter, manifest
hashes, release receipt and quarantine keep that file coherent. This optional
dataset does not impose an all-stock coverage gate. Failed observations retain
their original timestamp and stale status, or explicit unavailable values.
Only the public metric whitelist is exported; no account/order fields or raw
broker response is serialized. The browser reads this public snapshot.

`collected_at` records retrieval, not the fiscal reporting date. Kiwoom describes
PER/ROE as external-vendor data updated weekly or around earnings announcements.
Do not invent TTM/forward/consolidated bases or a fiscal period absent from the
source. Missing data remains null; signed ROE is preserved. Rollback is the prior
source/release; optional snapshots are backward compatible and have no execution
authority. Actual validation and deployment status are in the November 4 history.
User guide: `project-communication/kstock-chart-reading.html`.

## October17 shared long-term industry definition

`config/industry_groups.json` is shared by the public reader, route generator and
long-term research/trading board. Official labels resolve at the long-term board
boundary; global/short-term group keys are unchanged. Industry scores/states and
sector allocation caps use those same parents. The public comparison remains a
read-only projection; its accepted subset can be smaller than the private input,
so identical group definitions do not guarantee identical displayed counts or
averages. Missing official classifications never form a trading peer group.
See October17 history for matched-input evidence and actual deployment status.

## October11 report corrections: public presentation only

Pattern overlays and checkbox state are keyed by the saved event ID, not just
pattern kind. Search and analysis share a drawing only for the same event.
Distinct dates/directions remain independent; compact rows and + disclosure stay.
A directional pattern whose first close breaks the opposite way explains that
termination explicitly and omits inoperative target/failure thresholds.

Selected chart flags reuse the verified recommendation evidence path in search
results, including the actual satisfied EXTENDED OR branch. Complete selected
presets become one summary item with inclusive bounds shown as ranges. Predicate
matching is unchanged; manual, historical and co-owned rules remain independent.
The dialog counts constituent search criteria; scanner/results count summary
items; the chart count describes drawable overlays. Chosen score sorting has
priority over query relevance, which only breaks ties. Category lookup case-folds
both labels and queries.

Public scanner labels/options/filter keys prefer the existing stored
`rs_group_key=industry:...` identity. This corrects Hyundai Marine (001450) from
the legacy auto label to 보험업, consistent with
[KRX/KIND](https://kind.krx.co.kr/external/2025/03/27/001365/20250327003562/10800.htm).
The same source keeps Kia/Bohae out of the old shipbuilding filter. Old auto,
insurance and shipbuilding links map only to matching industry descriptions;
unmapped old category links retain their prior membership for compatibility.
New scanner options use exact stored industry identities. Verified broad aliases
and parent comparison names/routes are read from `config/industry_groups.json` by
both the UI and route generator. Missing industry metadata keeps
the existing fallback. The public lead/lag page also passes a copied industry
view so its text search cannot match a discarded legacy automotive classification.
Legacy shared `group_key`, private group limits, data,
comparison scoring and live execution are untouched. Rollback is the previous
sealed UI release; actual publication evidence belongs in October11 history.

`publicLongTermIndustries.ts` also builds a public comparison view from the same
stored identities and already-published candidate returns. Since October17, reviewed parent groups in `config/industry_groups.json` map exact
official labels to broader KSTOCK comparison industries. These are product
comparison categories, not exchange classifications. Exact labels remain in
`sub_industry` and the detail/filter UI; new unmapped official labels stay visible
as their own group rather than being assigned from legacy trading identities.
Official-label bookmarks resolve to the parent with that sub-industry filter;
verified old aliases resolve through their actual official members. It rebuilds cohort counts/means,
stock-minus-cohort excess returns, whole-candidate baselines, persistence and
within-cohort research-score order together. Both LongTermPage and stock-detail
performance consume that paired view, so an insurer cannot retain automotive
peer returns. Unclassified candidates keep their stock data but have no peer
comparison. Input board/taxonomy JSON and return observations are never mutated.
A sub-industry filter narrows displayed stocks only: all parent members still
contribute to the comparison mean. Missing period returns are omitted from that
period mean, while their stocks remain in the membership count. Unclassified
stocks keep no peer comparison. Existing research-classification flags do not
remove accepted public comparison stocks; stored flags and scores remain intact.
The detail panel shows the parent count and the stock's official sub-industry.

Collection-time `longterm_score` remains a separately labelled research score:
its industry input was calculated under the research snapshot's classification.
The public comparison does not recalculate that score or private scoring policy.
It suppresses the old `industry_turnaround_score`, and the workspace/explorer's
explicit `officialIndustryComparison` flag prevents adapter proxy scores from
reappearing as official-cohort scores. Incompatible inherited auto/insurance/
shipbuilding theme tags are omitted from this view. The flag defaults off for
operator callers. Workspace prepares normalized data and industry rows once with
useMemo; the explorer consumes these same rows without repeating normalization. This is an existing-data UI read model; backend, export,
static JSON and live order/risk behavior remain untouched.

## Runtime Shape

The public service has three separable layers:

1. `public-web/`: static React application for Cloudflare Pages, with generated
   HTML shells for explicitly valid routes and a real `404.html` fallback.
2. `platform/api/public_api.py`: canonical read-only public API implementation
   (`public_api.py` remains the root compatibility entrypoint).
3. Static snapshot files under `public-web/public/data/`: validated read-only
   fallback data for Pages when the backend server is unavailable. The anomaly
   placeholder is an explicit unavailable marker, not sample market data, and
   production export rejects it until a real fresh REST snapshot exists.

Cloudflare Pages should serve only the static bundle. The backend remains a
read-only public API on the user's machine or a later hosted API. Operator API
and Gateway processes stay outside this site.

## Site Structure

### Shared score explanations and draft settings (2026-10-08 preview)

Short score meanings live in `ui-shared/utils/publicChartScoreHelp.ts`; repeated
short-sale/lending metric meanings live in `publicMetricHelp.ts`. Scanner, active
stock detail, relationship table and anomaly table reuse the applicable shared
strings. `publicScoreExplanation.ts` formats observed inputs, component weights,
contributions and missing-data states without changing score calculations.
Pattern and trend evidence keep saved contributions authoritative; detailed
dates/criteria are disclosed separately from the short causal arithmetic.

Settings show all four outer weights together, then quality's separate inner
weights, maximum deduction, and read-only criteria. Ratios are normalized for
display. Changes and default restoration stay in the draft until Apply; Cancel,
Close, outside dismissal and Escape discard the draft. The setting preview shows
draft values, not a simulated stock score. Changes affect only browser comparison.
Shared help closes on the first Escape; an enclosing panel closes on the next.
Industry excess returns are percentage points (`%p`).

Current public rows contain only the selected relationship score and relationship
context. They do not expose separate leader/follower or underlying component
scores. The UI explicitly shows this absence; providing actual separate values
remains a public-export/API task, not a UI reconstruction from the final score.
This work is preview-only pending the consolidated user review.

### High-close / estimated-box evidence grouping (2026-10-06)

The public `breakout_watch` label is `20일 고점·40일 상단 동시 근접`.
Its saved representative state, flag and numeric predicates are unchanged.
Chart analysis groups its BREAKOUT_READY and BOX_TOP_NEAR constituents under
one row, with two price/distance observations and only their two reference
lines. Full trend/volume criteria remain in expandable help. When the composite
does not match, independent constituent rows remain available.
BOX_TOP_NEAR explains the distance branch first when met, otherwise the saved
narrow-width plus 20-day-high branch; missing inputs remain unavailable.
The search selector names the full OR condition and retains individual choices.
Search-results evidence stays separate from all-stock chart analysis and retains
selected conditions, dates, missing-data states and chart alignment checks.

October 7 follow-up connects the selected `breakout_watch` search result to the
same grouped evidence and overlay identity as chart analysis. Its complete,
preset-owned lower/upper rules become one recommendation with both the 20-day
highest close and 40-day estimated upper reference. Independent manual and
historical rules stay separate. A selected `BOX_TOP_NEAR` exposes the actual
distance or narrow-width/high-close branch and its verified chart geometry.
Saved searches from a different scanner epoch cannot borrow current evidence.
Score summaries use `≈` only when the displayed operands do not reproduce the
shown total; they do not repeat rounding prose. Weighted quality/total rows show
score, weight and contribution without implying exact arithmetic on shortened
values. Decimal presentation never changes stored scoring or selection.

The scanner uses compact column widths so a 1065px desktop viewport includes
all score columns and the detail action. Quality inputs remain in its tooltip.
Public tables align names/descriptions left and comparable numbers right; compact
detail actions are centered. Header sort controls inherit the same alignment. The header label and body value
share the same cell inset; numeric sort arrows sit before the label so they do
not reserve an empty gutter after it. Mixed one/two-line rows align their primary
text baselines. The lead/lag table remains the visual reference.
Scanner numeric/action columns declare their role instead of using column numbers,
so adding or hiding a column cannot leave quality scores aligned as prose.
All pattern families share dated freshness explanations in score tooltips and
stock detail: signal/recognition date, trading bars elapsed, time-decay factor,
and current contribution. The factor is not a success probability or an outer
score weight. Formation/terminal/unavailable states keep their distinct meaning.
High/low progression belongs to trend/location, not the pattern score.
Score evidence names rising/falling contributions and shows the contribution
before time decay, the time-decay factor and current contribution. Same-direction
alternatives are listed as not additionally counted. The pre-decay contribution
already includes structure fit, phase and volume; it is not a fixed shape score.

The shell brand restores the original boxed K plus Stock label and original gap,
following the user's explicit rollback request. Do not replace it with the newer
centered unboxed KStock wordmark. Mobile retains its original compact K/Stock treatment.
Neutral primary and secondary text in public tables, mobile lists, search filters
and chart evidence reuse the shared text/muted colors. Preserve semantic direction,
selection and chart-series colors. Color consistency must not introduce extra copy,
new line breaks or changes to existing text sizes, weights and line heights.
Full-chart headers
use stock name, back arrow, close and signed percentage (including positive `+`),
without the separate KSTOCK brand/list wording. The code stays in stock info and
the name tooltip. The same header is used in all three detail tabs.
Right-hand evidence checkboxes and left-hand legend buttons share plot visibility;
opening a right-hand disclosure only opens its explanation. Enabling a condition
adds its legend. Disabling it from either location removes the geometry and leaves
the legend muted for re-enabling, with the checkbox synchronized. Untouched hidden
conditions do not populate the legend. Workspace SVG top padding is 8px because
the wrapping legend already occupies its own flow row; oscillator panes remain
conditional on added/visible indicators. Price-axis range and scoring are intact.

### Search condition count excludes ranking settings (2026-10-06)

Stored user-score preferences do not appear as a search-condition chip or add
to the applied-condition count. The existing user-score heading and shared
parameter panel still expose the active ranking basis and durable reset.
Search reset appears for actual conditions or a sort different from the active
score basis's default descending order. Score calculations, stored weights,
sorting and URL-restored search criteria are unchanged.

### Mobile chart space and progressive startup (2026-10-06)

Mobile chart axes reserve at least 52px for full KRW prices, expanding with the
number of digits; the left inset is 10px. Price labels use 10px type. Desktop
geometry stays at 82px/16px. The same padding drives candles, overlays, hit
targets, zoom/pan bounds and the lower indicator pane.

Public pages load as separate React lazy chunks. The shell/navigation and a
compact loading placeholder render while the requested page arrives. Page-chunk
failures retain the shell and expose a reload action. A missing
accepted-stock manifest cannot fall back to the scanner's full unfiltered rows.
Stock detail starts recent candles and stock identity first; disclosure, anomaly and
industry queries start after the chart request settles, so each section fills
independently. Concurrent header/history/scanner/analysis manifest reads share
one pending request, with no persistent manifest cache. Consumer cancellation
does not cancel other readers; the existing timeout/size and content-integrity
checks remain. The scanner still waits for its existing group bridge and saved
analysis when those are required by the active filters. Public data and scoring
are unchanged. These changes reduce startup work; actual handset speed depends
on network, cache and device performance.

### Unified mobile research UI (2026-10-03)

The October 3 compact revision follows the image concepts in
`project-communication/assets/mobile-compact-v2/` (illustrative values only).
The earlier `kstock-mobile-ui-proposal.html` is historical. Public mobile lists
share `MobileResearchRow`: identity, comparison value, and the primary condition
precede inline observations and the chart link. Header, search, sorting and
column labels use compact rows; routine result-count copy is omitted. Freshness,
loading, errors and missing observations remain available. Sort, help and the
recommendation-deduction state share one mobile row; duplicated column captions
are omitted. Expanded observations use label/value lines with smaller secondary
amounts; summaries already covered by those lines collapse while a row is open.
The public industry-to-lead/lag shortcut is removed. Search expansion shows score
composition first and retains secondary chart/quality metrics in a nested
disclosure. Industry candidate period, flow and stability observations follow
the same label/value pattern, with explanation in accessible help. Desktop tables retain
their layout and search/return state stays in the existing router path.

Industry overview restores five-period bars for actual industry average return
(%) alongside the 3-month average. Detail bars use market-relative differences
(%p); candidate rows use industry-relative differences (%p). Missing periods are
not zero-filled. Each graph uses its own data range including zero, so bar heights
across different industries are not a shared magnitude scale. Sort comparators
and active-sort evidence are unchanged.

At widths up to 900px, the chart owns the viewport. Back, stock name, closing
price and change share one 44px header. Selection, chart type, indicators and
drawing follow search results, chart analysis and stock information in one
horizontally scrolling 44px toolbar. Mobile period/zoom/reset buttons are hidden.
The single chart ad is below the plot. Initial view shows 54 candles; pinch zoom
can show 6 candles with wider bodies or zoom out to all loaded candles. Desktop
limits and controls are unchanged. Source code
and close date move into stock information (also available in the quote's
accessible label). The legend scrolls horizontally. The SVG stage and gesture
handlers remain intact: pinch zoom anchors beneath the fingers and dragging
right reveals older bars. Native touch handling is disabled only on the chart.

Search results, chart analysis and stock information use the same order in the
toolbar and dialog tabs. The mobile dialog opens below the top quote row
with Escape, focus return/trapping and inert background. Information starts with
compact score factors and independently hideable groups for chart state, price/volume,
industry comparison, short selling/lending and disclosures, including DART links.
Mobile analysis overlays start hidden; conditions remain independently selectable.
Browser-local settings under More
and all data, scoring, signal and broker behavior are unchanged.

Verification evidence for this revision:
`C:/DeVelop/KIWOM_Data/ui-review/2026-10-04/mobile-chart-v4/` (chart refinement)
and `C:/DeVelop/KIWOM_Data/ui-review/2026-10-03/mobile-expanded-v3/` (lists).


The September 21 chart integration supersedes the browser-job workaround:
the exporter produces saved analysis, scanner/detail share one hash-keyed summary,
and missing/corrupt artifacts never invoke client detection. Analysis status and
candle dates sit with the search-result summary, including failures and retry.
Static `/data/*` and `/assets/*` exclude Functions.
See the chart contract and September 21 history for publication evidence.

### Scanner freshness and setup help (2026-09-24)

The header's `최근 자료` is the latest valid manifest `data_as_of` value across
public data families, not a promise of candle coverage. Click/hover/keyboard help
explains this distinction. The badge date and help timestamp both use
`Asia/Seoul`, regardless of the browser timezone; the help explicitly names
Korean time. Search results include the saved-analysis population
and its earliest/latest last-candle dates; the chart filter no longer repeats
match counts or status. These dates cover the base analysis population, not only
the final matched rows. Each setup has an independent help button reusing
`SETUP_DETAILS`; opening it does not change selection. No data was refreshed.

The compact date stays unchanged when the active page's date matches it. A KST
calendar-day mismatch adds only that page's date beside it: `공매도 기준` uses
the anomaly snapshot's actual `as_of_date`; scanner/lead-lag and industry `갱신`
use their scan timestamps, which do not prove the dates of all underlying bars.
Existing page query keys supply these dates without a separate data request.

### Chart workspace layout (2026-10-07)

Chart type, indicators and drawing controls sit in the top toolbar. The stock
name, latest saved close, change and actual candle date sit inside the price
surface. These values remain the latest saved daily observation during panning.
A dashed crosshair shows the nearest real trading date below and the pointer's
price-axis value on the right. That price is a coordinate, not a quote or the
hovered candle's close. The latest-close line remains independent; its badge
briefly yields when the cursor badge overlaps it. The date guide stays aligned
with lower indicators. Symmetric price-range padding leaves more breathing
room without changing data, indicators, scores or orders.

### Daily chart indicators (2026-09-21)

The stock workspace adds optional Bollinger Bands, Bollinger BandWidth (BBW),
Wilder RSI and MACD through the shared searchable `지표` menu. Bands overlay the
price pane; one lower
pane switches among the enabled RSI/MACD/BBW series. It shares the price chart's
dates, pan/zoom and selected/hovered date, with independent value scales. The
menu combines existing MA/box/foreign-average lines and new indicators in one
list. Name/use searches include Korean and English aliases; each row has a
visibility check, one-line purpose and inline `설명·설정` for interpretation and
period/color controls. There is no secondary dialog. Existing technical settings
remain compatible: an unchecked item is hidden and retains its periods/colors.
Preferences remain browser-local. Existing observed pattern geometry,
disclosure markers and drawing tools keep their original ownership.

The chart-type, indicator, drawing and analysis dropdowns are mutually exclusive
within each chart toolbar for pointer and keyboard use. Outside clicks dismiss
them; nested analysis explanations and saved indicator settings remain intact.

Daily volume is also a selectable item in this menu (2026-09-22). It defaults
to visible for new and older preferences; hiding it expands the price plot into
the freed space and persists locally. It can coexist with the lower oscillator
pane. The source volume and numeric detail readings remain unchanged.

The price/lower-indicator boundary is vertically draggable by mouse or touch.
Its height ratio is browser-local and shared across RSI/MACD/BBW; double-click
resets it. Focused separator arrows adjust the height, with Home/End selecting
the bounded minimum/maximum. Both plots retain usable space and text sizes;
SVG coordinates follow the actual resized viewport.

Default lower-pane height is 144px on desktop and 120px on narrow screens;
saved user ratios remain intact. Right-side ticks and the final visible bar's
value provide scale context; the latter does not follow the historical cursor
or claim live prices. Nearby tick labels yield to that value to avoid collisions.
RSI retains the 0–100 scale with a neutral 30–70 reference band, while BBW/MACD
retain their existing zero-inclusive scales. Indicator warmup remains missing
when older source history is unavailable.

`ui-shared/components/chartIndicators.ts` computes on the entire loaded daily
history before viewport slicing, without mutating the payload. The public route
retains at least the largest supported view (240 bars) across 60/120/240 changes;
static fallback uses its actual retained history. Since September 23, export
requests up to 300 additional real bars and stores them in `indicator_history`.
Only indicator calculation consumes that prefix; displayed candles and saved
pattern windows are unchanged. Missing history is never invented. Existing
published bundles can be staged with `scripts/backfill_public_chart_history.py`:
the local trusted daily cache must agree on overlapping OHLCV before either
snapshot's final (possibly intraday) session and must cover the join date.
Mismatched symbols retain their original chart and receive an explicit warning.
Data changes use full validation and regenerate the hash-bound saved analysis.
Scanner, ranking, simulation and execution formulas are unchanged.

### Chart characteristics (2026-09-23)

Scanner rows and stock information use `차트 특징`: one label in the order
pattern structure, trend/position, search combination. Within a category the
existing picker order decides the representative, never a fabricated confidence.
Hover, focus or tap opens all applicable items grouped by those three categories;
selected chart conditions are marked `이번 검색`. The saved summary loads even
without chart filters, so representation does not switch back to legacy primary
classification. Old URL filters remain compatible; scoring semantics are intact.

### Search evidence on the detail chart (2026-09-23)

October 3 display clarification: condition rows and the chart legend share the
saved overlay color. Structural views retain their saved high/low anchors and
guide geometry, omit the distracting cross-side zigzag, and show only the last
high/low labels by default. October 7 correction: legend selection now toggles
the actual geometry, synchronized with the right-hand checkbox. Individual marks
reveal dated prices on hover/focus. Structural guides use solid observed segments
and dashed extensions from their last supporting anchor. Resistance/support are
the saved two-high/two-low mean levels, not sloped connections between those
extrema; the current dated close distance divides by that saved level.
Search and analysis share visibility for the same pattern. Row-level
`이 조건만 보기` and `전체 보기` are directly available. Search labels ending in
the same window suffix are not counted twice; applied conditions and visible
chart conditions have separate labels. Pending candle/analysis requests render
loading, while confirmed missing/failed analysis exposes retry. No classification,
score, data, or trading-rule change.

Structural condition help now uses the same schematic in search results and
chart analysis. Support/resistance examples contain one two-pivot mean level;
trend examples label three highs and three lows and join only their last two
same-side anchors. Colors match the overlay, supported segments are solid,
and extensions are dashed. Captions distinguish conceptual prices from actual
dated evidence. Generic text documents the existing 1.5% touch/2% position and
0.5% high/low progression rules; detection and saved inputs are unchanged.
Structural-only filter controls show the 3-bar confirmation and 20-bar recency
basis; recent/stage/breakout-volume controls appear only for a selected
non-structural pattern, where they actually affect the saved-result filter.

`검색 조건` carries the selected pattern, trend/position, setup, numeric and line
relationship filters into the detail URL. Its independent checkboxes toggle only
the corresponding overlays; all-on, all-off and one-condition-only controls do
not rewrite filters or the scanner return location. It participates in the same
single-open toolbar rule. Reload/new-tab numeric links retain their conditions;
visibility starts enabled for available evidence on each detail visit.

Pattern/position coordinates come exclusively from the verified saved analysis.
MA distances, 20-session close-high pullback/close-low rebound, 40-session box
distance/width and simple price/MA above-below relations use actual dated candles
and saved box levels. Percent denominators are explicit. A mismatch with saved
source values, missing history or unsatisfied condition prevents guessed geometry.
The four setup combinations show their price measurements first and keep full
numeric criteria in `수치와 기준`; no slope/ATR/volume geometry is invented.
MA traces use indicator colors, stronger strokes and direct names. Distances use
solid double-headed vertical arrows with guides to real price anchors. Rebound/pullback use
dated extreme-close baselines, without an extra close zigzag or diagonal return
line. Duplicate geometry is suppressed; displaced labels retain leader lines.
Analysis uses the same checkbox UI and shares visibility for overlapping kinds.

All selected numeric and line-relationship conditions remain in the menu. Standalone
20/60-session close slopes draw the actual fitted regression line, normalized by
the period's mean close and labeled `종가 회귀선 기울기` in `%/일`. A rise/run
triangle uses a visible 5/10-session interval (shortened only to fit the visible
history); clicking its label opens a modal enlarged schematic with actual mean,
daily change and formula. The schematic does not claim a numeric screen angle.
Chart labels use interior line anchors and two-dimensional collision-aware placement
with leaders to the unchanged price points. MA changes measure the latest versus
previous trading day's MA. Volume ratios compare actual 5/20-session means in a
separate bar readout, without changing the volume-indicator setting. ATR compares
the saved Wilder ATR magnitude with the latest gap-aware true range in KRW bars;
its price arrow explicitly measures that day's TR, never an expected price band.
20/60-session closing ranges draw highest/lowest close levels and date marks,
with a solid double-headed difference arrow using the highest close as denominator.
All measurement connectors are solid. Other numeric conditions, including scores,
show observed values above the chart;
scanner navigation retains the exact effective score used for that result.
Direct entry labels score evidence as the current value with no search-time value;
an explicitly missing scanner observation never falls back to a current value.
Missing observations remain explicit disabled rows. Crossing drawings use the
published detail event age and matching adjacent candle values, with a ring at
the interpolated line intersection, the event date and a current-relation arrow.
They never scan for replacement events or imply continuous holding after a cross.
Missing history, mismatched observations and failed current-side conditions stay
explicit. Industry/theme and legacy quick
categories remain scanner context rather than price geometry.

`searchConditionDefinitions.ts` is the common source of numeric names, units,
threshold labels and help for ScannerPage and detail evidence. Setup/pattern help
is shared through `patternExplanations.ts`. Threshold labels preserve small values
such as 0.03 instead of rounding them to zero. Compound setups retain their full
numeric criteria in the disclosure; only their grounded price/MA components are
drawn. The readout strip gets its own automatic grid row so the price pane retains
the remaining viewport height on desktop and mobile.
No search formula, match ranking, indicator definition or public data changes.

Terminology review (September 23): distance names identify both values; signed
MA gaps distinguish current position from a period return. Directional gap chips
use explicit above/below wording only for bounds that imply that direction;
cross-zero bounds retain signed values. Line comparisons read subject-first
(`20일선이 5일선보다 높음`), volume names expose the 5/20-session means, and
ATR/ranges distinguish volatility from returns. The detail metric rail reuses
the same definitions and includes percent units. Quick-condition names describe
their actual thresholds; a single stored crossing is not called a re-crossing.
Historical short/loan observations use `기준일` rather than `오늘`.

- BB defaults to close SMA20 ± 2 population standard deviations. BBW is
  `(upper-lower)/middle*100`, with separately configurable period/deviation.
- RSI14 seeds average gains/losses from 14 changes, then uses Wilder smoothing.
  An entirely flat seed is displayed as 50; loss-free rises are 100.
- MACD defaults to EMA12 − EMA26 with EMA9 signal. Each EMA starts from an SMA
  seed; histogram is MACD minus signal. Initial values remain unavailable until
  their own warmup completes (default signal: 34 closes).
- Missing/nonpositive closes restart warmup. Missing points are never replaced
  by zero or bridged by a rendered line. EMA/RSI values depend on retained
  history and seed conventions, so exact TradingView parity is not claimed.
- This is a derived display change over unchanged public data. Publication
  retains the production data hash and runs full existing data validation plus
  browser checks. Formula checks run with
  `node --test ui-shared/components/chartIndicators.test.mjs` (Node 24).

Later indicator candidates and their data boundaries live in
[TASKS.md](TASKS.md#chart-indicator-follow-ups).

### Experimental classic chart geometry (2026-09-19)

The scanner combines numeric setup predicates, trend/location observations and
geometric patterns in one `차트로 찾기` panel. Its three tabs preserve each other's
selection and AND with existing filters. Legacy `pattern` and quick-preset links
retain the original exclusive representative semantics; new repeated `setup`
parameters query every satisfied numeric predicate, while `chart_fact` and
`shape` select observations. Sixteen detectable forms still have educational SVG
help and observed pivot/neckline overlays. No new score bonus or trade rule exists.

The existing exporter calls `scripts/precompute_public_chart_analysis.py` before
quality validation and atomic promotion. It reuses the shared Python setup
predicates and the existing pure TypeScript detector in one Node batch. The
browser reads `data/chart-analysis.json`; immutable hashed stock details hold the
full coordinates. It does not download a universe of candles or detect locally.
The scanner input and detail/chart identities are validated; unknown/short history
and load failures stay explicit. Same-event cross-window observations share an
event identity, not extra score credit. Legacy MA status missing from public rows
is computed by the existing `compute_ma_status` from actual published candles,
with its provenance recorded, rather than inferred from the old primary label.
Candidate, close-confirmed, invalidated and structural observations stay distinct.
The [classic chart-pattern contract](../../../research/classic-chart-patterns.md)
owns source attribution, heuristic tolerances, 60/120/240-bar periods,
recent 5/10/20-bar recognition, data freshness and verification. The scanner now
shows only the picker, selections and live loading/data-status controls: no
introductory paragraphs, pattern-family subtitle, experiment badge or educational
help block. Stock detail also omits tutorial paragraphs and schematic help.
Its selector contains only observed matches from the verified saved window that
pass the current recent/stage/volume conditions. Loading, unavailable data,
insufficient history and a valid empty result remain separate states. Sources
remain in the internal chart-pattern contract. No removed guide route is restored.

The browser-only legacy scan now retains completed/partial jobs and explicit pause
across stock-detail navigation. `patternScanSource.ts` uses public snapshot inputs
and the already-fetched manifest chart hashes, not a query download timestamp.
`patternScanSession.ts` owns bounded tab-local reuse and cancellation; the hook only
subscribes. Progress and retry live inside the picker with a collapsed-header status.
This does not activate the separately staged server-precompute migration.

### Daily price display types (2026-09-21)

The stock-chart toolbar separates the selected price display type from `지표`,
`그리기` and saved-pattern `분석`. The selector follows TradingView's plain-price
groups: bars/candles/hollow, line/markers/step, area/HLC area/baseline, and
columns/high-low. All eleven use the same published daily OHLC values and date
positions; choosing a type does not fetch, detect, score or transform prices.
Hollow bodies compare open/close while their color compares previous close;
columns also use previous-close color. Existing Korean-market candle colors stay
unchanged. Baseline defaults to 50% of the visible price-pane height, adjustable
inside the selector. High-low price labels appear when zoom leaves room.
The display choice persists locally; indicator visibility, zoom, pattern anchors,
drawings and original-price tooltips survive switching. Escape/outside click
closes the scrollable picker. Volume candles remain excluded: Basic blocks direct
reference verification and the exact width scaling is undocumented. Intrabar
profiles/footprints/TPO and synthetic-price chart types are also not offered.
Reference: TradingView's official chart-type guides and observed Supercharts UI.
`node public-web/scripts/check-chart-display.mjs` checks rendering geometry and
source immutability; browser QA verifies real interactions separately.

### Existing public surfaces

Core public pages should be treated as product surfaces, not operator tools:

- Home or main page: scanner-first service entry point.
- Scanner: stock/code/category search, score rows, and stock detail entry.
  The visible toolbar contains search, reset, condition search and removable
  applied conditions. Theme/industry selection lives in the condition-search
  dialog's `테마·산업군` section as plain lists. Its draft applies only on
  `검색에 적용`; cancel/Escape leaves current filters intact. Themes retain
  the existing `q` search semantics and industry retains its independent
  `industry` value; they combine with AND. Selected choices appear as removable
  chips, with no separate category disclosure above the results. Recommendation
  choices toggle independently and preserve shared predicate ownership.
- 선행·후행: `/rs` now consumes `industry-lead-lag-daily-role-max-v1`: official-industry-adjusted daily returns, 1–5-session lag/reverse correlations, event next-three-session reaction and 60/120-session stability. The existing RS score slot holds one maximum eligible leader/follower role score, not legacy gap/correlation plus a bonus. Internal temporal weights are fixed; users and training adjust its outer recommendation weight. Old gap/similarity sliders are removed and browser settings use `kiwom.dailyLeadLagSettings.v1`. Old snapshots, learned profiles and replay summaries cannot be presented as the new model. Fresh full-universe artifacts and training/capacity evidence remain pending; no deployment or order-rule change is claimed.
- Simulation: short-term replay and weight/range validation at `/simulation`.
  - Compatibility receipt fields `rs_component_row_count` and `rs_component_coverage_ratio` still count legacy gap/similarity raw inputs. Their zero value is expected for the daily scalar model, not evidence of zero analyzed scores or failed collection. Do not use them to admit the obsolete internal RS weight search.
- Long-term: industry list at `/longterm` and industry detail at `/longterm/:industry`.
- Short-selling/anomaly: REST-backed lending and short-sale summary at `/anomaly`.
- Stock detail: `/stocks/:code` directly renders the full daily-chart workspace
  with score breakdowns and objective observations. There is no intermediate
  public detail screen and `?view=chart` is not required. Returning from the
  workspace restores the originating stock-search location when available.
- The full-chart controls stay in one compact horizontal row on desktop. Do not
  restore a standalone candle-only (`봉만`/`캔들`) toggle or chart-wide `전체`
  reset control; drawing undo and drawing-clear remain separate tools.
- The chart-first view initially shows candles, volume and MA20. Other moving
  averages, foreign average and box levels are selected through `지표`; drawing
  tools live in `그리기`. `+` opens the rail, which starts collapsed on mobile. Pattern overlays require the explicit display checkbox. Visible
  indicators alone contribute to the display scale; underlying values and
  analysis are unchanged. The chart measures its rendered canvas so price/date
  ticks, labels and annotation coordinates remain aligned when the rail resizes.
  The latest-close tag is shown only when the latest candle is in view; the
  footer always identifies the actual daily-data date.
- The workspace reuses the existing detail and daily-chart payloads and must not
  imply realtime, intraday-bar, order, broker, or execution capability.
- Detail information retains three tabs: 종목정보, 차트분석 and 검색결과.
  Desktop + opens the information rail. Mobile uses the top scrolling
  search-results, analysis and information actions with a top-opening dialog. Each tab's 표시 항목 menu hides content groups independently and
  stores the choice in browser localStorage. Hiding a group does not change
  chart overlay selections, search predicates, scores, or data. The existing
  chart-display checkboxes own overlays. Full-chart range shortcuts are removed;
  desktop zoom, pan and the neutral 최근 reset remain; mobile uses pinch and pan.
- All active display ads use Kakao AdFit. Eligible lists use the existing
  160x600 `DAN-nAlLQwAbcgXEhRnk` right rail on desktop at1024px and wider;
  narrower desktop/mobile/tablet layouts use a centered top banner instead.
  stock detail uses a single full-width bottom row outside the information rail.
  Desktop uses native 728x90 `DAN-Uv3alcRAev4IbHur`; mobile/tablet uses native
  320x50 `DAN-BSqyibr7MQgFxk0p`. The list and detail routes are mutually exclusive,
  so each page mounts one unit. Device signals own reporting; a narrow PC never
  substitutes the mobile unit. Hide placements that cannot fit their native width
  and reclaim no-fill space. Panel toggles preserve the detail ad instance.
  Adsterra loaders/iframes are removed. The restored rail returned a real creative
  during October15 browser verification. Rectangle units remain unused.
  The desktop horizontal unit aggregates narrow-list top and stock-detail bottom
  placements; its report name is not an exclusive list-top counter. AdFit report
  absence does not establish a rendering defect or zero mobile visitors. The
  October17 adjustment extends the rail to 1024px PC windows; mobile IDs and
  device classification remain unchanged.
- Keep the chart copy concise. Do not restore repeated browser-setting, order,
  score/recommendation, return-methodology, raw ISO timestamp, or daily-session
  helper sentences when the adjacent labels already convey the information.
- The full-chart `gap20` and `gap60` values are signed percentages calculated
  as `(current price / moving average - 1) * 100`. Render them as
  `20일선 대비 +2.67%` and `60일선 대비 -1.25%`; never omit the sign meaning
  or percent unit.
- Full-chart short-sale and lending observations come from the same validated
  `/api/anomaly/summary` snapshot already used by `/anomaly`. Render executed
  short-sale quantity, value, current value ratio, average price, prior-40-day
  value comparison, and current lending balance with explicit units. Missing
  observations remain unavailable rather than zero. Executed flow and lending
  balance are not remaining net short positions, and this display does not
  change KSTOCK scoring or execution authority.
- Contextual help: plain-language explanations stay beside the active table or
  stock-detail field; there is no separate methodology route.

Canonical route rules:

- `/` is the scanner canonical; `/scanner` permanently redirects to `/`.
- `/anomaly` is a valid public route; `/news` returns a real 404 while it is
  incomplete.
- `/methodology` and `/manual` return 404 after the standalone guide was removed.
- Arbitrary paths and unknown stock codes do not receive generated route shells.

## Shared UI Boundary

`ui-shared/` contains read-only components and public API factories used by
`public-web`. The local `/autotrade` console may reuse generic presentation
primitives, but that reuse does not create a local public route. Shared
components must not import operator API clients, account types, autotrade
controls, broker state, Gateway controls, or AI Lab clients.

Keep app responsibility separate:

- `public-web`: scanner, RS, simulation, long-term research, anomaly, policy,
  and stock detail.
- `KIWOMWEB`: `/autotrade` only, including the short-term engine console and
  its embedded long-term execution lane.
- `ui-shared`: reusable read-only UI/read-model/API factory code plus generic
  presentation primitives; it owns no route.

Shared scanner/recommendation display, short-term simulation replay,
long-term industry exploration, and the public-safe stock chart should live in
`ui-shared` and be routed by `public-web`. `KIWOMWEB` may reuse table or section
rendering inside `/autotrade`, but it must not recreate these public pages.

The current long-term shared UI truth is:

- `ui-shared/components/LongTermIndustryExplorer.tsx`
- `ui-shared/components/LongTermStockWorkspace.tsx`

Supporting long-term endpoints such as taxonomy, theme-map, evidence, reviews,
and universe-audit still exist, but they are not the default route story for
the public long-term product.

## Data Rules

- Prefer precomputed rows and snapshots for common-core market work.
- `parameter-defaults.json` is the effective runtime-profile contract shared by
  the public scanner, initial simulation controls, and the private 08:20
  trading consumer. Public scan totals and the daily simulation summary use
  this profile; a browser user may change only their local comparison inputs.
- `candidate-weight-policy.json` is separate research evidence. The default
  26-combination three-month grid is prepared by
  `public-research-scheduler`, normally once per week, and retained for at most
  192 hours. Its evidence date, base ID, and membership may differ from the
  current daily bundle. It is research-only and has no live authority. Each
  combination records its index, weights, and elapsed seconds; the artifact and
  site harness also retain total, average, minimum, maximum, and projected grid
  duration.
- Research preparation requests one simulation combination at a time and writes
  `tmp/public_shortterm_weight_grid_3m.progress.json` after every completed
  combination. A timeout or process restart resumes only the remaining rows
  when the session date, scanner timestamp, and universe fingerprint still
  match. A changed identity invalidates the checkpoint and starts a new grid.
- Daily collection/export/deploy must load the sealed research artifact
  read-only. It must never call the weight-grid endpoint, require the research
  base ID to equal the daily replay base ID, or apply research-candidate weights
  to scanner totals or simulation defaults. A manual research refresh uses
  `python -m scripts.run_public_research_scheduler --prepare-now` outside the
  deploy transaction.
- Public web may filter, sort, and render already-prepared data in the browser.
- Backend owns collection, scan calculation, score generation, long-term
  research projection, cache generation, and public read-only API responses.
- `domains/universe/tradable_core.py` owns
  `public_scan_common_equity_v1`, the shared active calculation universe.
  Its current membership and count are derived from the active snapshot; the
  production size range is only a fail-closed data-quality bound, not a target.
  Short-term scan/recommendation, RS, simulation, short-sale/lending, trading
  candidates, and long-term research all start from the same active code set
  within one run. Filtering may produce fewer eligible candidates, but it must
  not change the calculation universe. Scanner, long-term, anomaly, detail,
  chart, and simulation membership drift is a static-readiness failure. The
  retired 2,000-code list is restoration-only under `data/reference/` and must
  never be loaded by runtime, public export, or test fixtures.
- Read-only collection defaults to the provider returned by
  `domains/market_data/provider_factory.py`, which defaults to Kiwoom REST.
  `domains/market_data/kiwoom_rest_client.py` allows only the stock-list,
  daily-bar, daily trade-detail, lending, and short-sale TR/path pairs used by
  this pipeline. It does not expose account or order methods. Credentials can
  be sent only to
  the official `api.kiwoom.com` or `mockapi.kiwoom.com` HTTPS origins;
  transient OAuth/data network failures use bounded retries.
- Maintain the exact current common-core daily-cache universe with
  `scripts/refresh_public_longterm_daily_via_rest.py`. Each usable history must
  contain at least 20 current rows; incomplete source histories remain explicit
  failures or insufficient-history cases instead of synthetic data.
- After the common-core cache refresh, collect short-sale/lending inputs and
  then project the exact same public scanner set
  with `scripts/refresh_public_scan_via_rest.py`. It validates code/cache counts
  and requires a 1.0 scan success ratio in the unattended Linux path. It
  atomically replaces `cache/latest_scan.json` only after the contract passes.
- Rebuild `cache/longterm_research.json` with
  `scripts/refresh_public_longterm_research.py`. It consumes local market-data
  caches under forced research-only mode and rejects execution-eligible output.
  A clean server seeds the engine from the common-core rows, while
  `data/tradable_core_reference_kr.json` supplies metadata for exactly those codes. The
  ignored `cache/universe_today.json` is not a deployment prerequisite. It does
  not invent return values for insufficient histories.
- Build `cache/public_anomaly_summary.json` with
  `scripts/refresh_public_anomaly_via_rest.py`. The public contract accepts only
  `source=kiwoom_rest`, `freshness_status=fresh`, and a source list that matches
  its calculation version. New v3 snapshots use `ka90012`, `ka20068`,
  `ka10014`, and `ka10015`; v1/v2 readers retain their three-source
  compatibility path and legacy scoring meaning. Production requires exact
  common-core membership, non-zero accepted short-sale evidence, and source
  rows within the bounded as-of window. Coverage is a warning/receipt metric
  unless a special release explicitly requests a floor. A fresh valid snapshot supplies one
  shared warning/scoring overlay: public recommendation research and long-term
  research may lose at most 10 points; live candidate consumers remain capped
  at zero in `shadow` mode. It is not a direct BUY block. Stale, malformed, or legacy
  2,000-row summaries are neutral and cannot affect scoring. Limited smoke runs
  must use an explicit non-production output path.
- The anomaly calculation contract is deliberately narrow:
  - `ka90012` resolves the latest complete KOSPI/KOSDAQ lending snapshot and
    selects up to 200 symbols by lending balance as the detail-query candidate
    set.
  - `ka20068` supplies each candidate's daily lending trend. `loan_change_5d_pct`
    compares the latest row with the sixth most recent row, and
    `loan_repayment_qty` uses the latest repayment quantity.
  - `ka10014` supplies each universe symbol's daily short-sale trade quantity,
    trade value, trade ratio, and average price. `short_trade_qty_5d` and
    `short_trade_qty_20d` are strict sums of five and twenty complete rows. The
    matching ratio fields are averages of exactly five and twenty observed
    trading days; partial windows remain unavailable.
  - The public anomaly table must not place those five/twenty-day quantity sums
    under the matching ratio averages as though they were the same statistic.
    It shows the three ratio periods together, the actual current-day quantity
    separately, and labels current trade-value ratio, current trade value, and
    prior-40-day-average multiple as independent observations. An unavailable
    ratio must not make an observed amount or multiple look unavailable.
  - `ka10015` supplies same-symbol total trade value as the denominator for the
    current `short_trade_value_ratio`. `short_trade_value_40d_multiple` divides
    the current `ka10014` short trade value by the mean of the prior 40 observed
    days, excluding the current day. This is a KSTOCK internal comparison, not
    an official KRX 40-day ratio or overheat designation.
  - `ka10014` trade value is converted from thousand KRW to KRW, while
    `ka10015` total trade value is converted from million KRW to KRW before the
    ratio is calculated. `short_avg_price_krw` is the `ka10014` average-price
    observation, not the average cost of an outstanding short position.
  - For general market context, `volume_ratio` is the latest total trading
    volume divided by the mean of the previous five rows, and
    `price_change_5d_pct` compares the latest close with the sixth most recent
    close.
  - The public anomaly workspace is one searchable, sortable full-common-
    universe table. `risk_pressure` contains one row per common-universe code;
    missing short-sale observations remain null and sort after observed values
    instead of being converted to zero.
  - `loan_pressure` and `short_pressure` remain top-20 compatibility
    projections. The table uses the full risk projection first and merges the
    compatibility rows only for legacy v1 fallback.
  - Current lending balance comes from the `ka90012` market snapshot when
    available across the common universe. Five-day lending change remains
    limited to the `ka20068` detail-query set of up to 200 lending-balance
    leaders, and the UI marks the remaining component as uncollected.
    These fields are descriptive observations, not forecasts or trade signals.
  - Lending balance can support uses other than short selling. Neither executed
    short flow nor lending balance is a remaining net short position. Reported
    net short balance and KRX short-sale-overheat designation are uncollected
    and excluded from scoring and controls.
  - The current scoring contract is `short-value-loan-composite-risk-v3`.
    Quantity-ratio flow first combines current, exact 5-day, and exact 20-day
    ratios at 50/30/20. Short evidence then combines that flow at 70, current
    short-value ratio at 15, and the prior-40-day value multiple at 15. The
    final mix is short evidence 85 and observed five-day lending-balance change
    15. Lending is multiplied by observed short-evidence confirmation.
  - Every stage uses its fixed 100-point denominator. A missing window, value
    ratio, value spike, or lending observation contributes no points and its
    weight is not reassigned to observed evidence. Missing evidence remains
    unknown/neutral rather than proof of low risk. The final deduction is
    `risk_score / 100 * max_penalty`, capped at 10 points.
  - Public research screens may vary the three period weights, three short-
    evidence weights, short/loan mix, conversion-range scale, and
    `max_penalty: 0..10` in the browser. The deployed profile supplies reset
    values, but these settings are browser-local and research-only: they never
    write the runtime profile, change broker/execution settings, or grant BUY or
    SELL authority.
  - v1/v2 anomaly artifacts remain readable for backward compatibility. They
    keep legacy short-ratio/lending scoring and never infer missing v3 trade-
    value evidence. New collection and publication use v3.
  - A static-only Pages build publishes schema-v5 full-universe replay data.
    The browser Web Worker recalculates the replay when RS, score, anomaly,
    date-range, or TOP-N controls change; it must not call a same-origin
    simulation API. The replay descriptor, byte length, and SHA-256 are sealed
    in `manifest.json`, and Python/Worker parity is a release contract.
  - Older checked-in v1/v2 artifacts are compatibility or historical evidence,
    not proof of current v3 publication. A fresh full-universe export must pass
    the v3 source, field, membership, and freshness contract before being
    described as current.
- The older `refresh_public_scan_via_gateway.py` and
  `refresh_public_longterm_daily_via_gateway.py` scripts remain explicit
  legacy rollback paths. Provider construction narrows both the Gateway and
  in-process OpenAPI clients to an explicit market-data-only adapter, so the
  scanner cannot call account, submit, or cancel methods through this boundary.
  They are not the scheduled default.
- Public stock detail does not render the news/disclosure evidence panel. The
  shared workspace defaults event evidence off, while the underlying read-model
  contract remains available for future public research work. `KIWOMWEB` has no
  local stock-detail route. Static validation rejects generic placeholder copy.
- `scripts/ensure_public_api_server.ps1` and
  `scripts/run_public_api_server.ps1` force `KIWOM_RESEARCH_ONLY_API=1`. The
  public API therefore cannot use the direct broker fallback or operator web
  shell services.
- If a Pages build includes static data, it is a fallback snapshot, not a live
  trading runtime.
- Static export is atomic. It completes in a staging directory and replaces the
  current fallback only after the core indexes parse and the accepted stock
  detail/chart subset is coherent and non-empty. Coverage is recorded in the
  receipt; a floor is enforced only when a special release explicitly sets one.
- The scanner remains the source calculation universe. An isolated malformed
  stock detail or chart is quarantined with its code and reason; the coherent
  accepted detail/chart subset is published without rebuilding successful
  artifacts. The accepted manifest, descriptors, detail files, chart files,
  and generated route shells must agree with each other.
- Cross-surface membership and fingerprint equality remain a calculation-time
  rule for the source scan, anomaly, simulation, research, and private runtime
  inputs. They are not an exact-count publication rule for optional stock
  detail routes. A partial public detail release grants no broker, order, or
  runtime-profile authority.
- Scanner data older than 72 hours and long-term data older than seven days
  still block a build or deploy. A partial detail manifest is allowed when it
  is internally coherent; an unreadable core manifest, zero accepted stocks,
  an explicitly requested floor violation, or seal/hash mismatch
  blocks publication.
- Anomaly collection older than 96 hours, a market as-of date older than ten
  days, a non-REST source, or the committed unavailable marker blocks static
  promotion. Isolated missing rows stay explicit and may publish only when the
  accepted evidence is non-zero; they are never
  relabeled as observed zero values.
- The production Pages branch is `main`; other branches are preview-only.
- Scheduled deploys may mark only generated `public-web/public/data/**` files
  dirty. `-CommitDirty` rejects source changes, renames, and every other path.
- Use `scripts/export_public_pages_static_snapshots.ps1` to refresh the Pages
  fallback JSON from the read-only public API. The script exports scanner,
  long-term, evidence/theme-map, and the complete current active-membership
  detail/chart set into `public-web/public/data/`; no stock count is fixed.
- Use `scripts/build_public_pages_bundle.ps1 -RefreshStaticSnapshots` or
  `scripts/deploy_public_pages_bundle.ps1 -RefreshStaticSnapshots` when the
  Pages bundle should include freshly exported fallback data in the same
  build/deploy action.
- Use `scripts/register_daily_public_pages_deploy_task.ps1` to register the
  legacy build/deploy-only task when collection is managed elsewhere.

### Market-data lifecycle policy (canonical)

This section is the single behavior contract for Docker/Windows daily caches.
Shorter runtime documents link here instead of restating it.

- The normal mode is `append`, not a full refresh. A cache is reused only when
  its complete OHLCV schema, ordered unique dates, positive OHLC bounds,
  non-negative volume, minimum row count, and exact latest completed KRX
  session date are valid. Missing or stale symbols alone receive a REST
  append/repair. `--force-full-refresh` is the explicit bootstrap/recovery
  escape hatch.
- KST session ownership is fixed: from 15:30 until 23:59, the just-closed
  session is the requested target; from midnight until the next close, the
  previous completed KRX session is requested. Weekend handling is built in.
  `KIWOM_KRX_MARKET_CLOSED_DATES` remains an operator override, but an implicit
  run also probes up to three liquid anchor symbols when no current cache can
  confirm the requested date. It moves to a prior session only when at least
  two provider results agree and the clock is at least 16:20 KST, so an omitted
  temporary holiday does not trigger a full common-core set of futile requests,
  close-settlement delay is not mistaken for a holiday, and one provider error
  cannot invent a closure.
- `cache/`, `tmp/`, and `public-web/public/data/` are shared host bind mounts
  for all Docker services. They are runtime state, not image layers: recreating
  containers or running `docker compose down` must retain them. Do not delete
  those paths as routine Docker cleanup. A missing persistent cache is a
  bootstrap case and may legitimately require the one-time full collection.
- Unreadable pickle files, invalid/missing columns, duplicate or unordered
  dates, malformed OHLCV, and impossible OHLC bounds are moved to
  `cache/daily/quarantine/` before a targeted repair. They are retained for
  diagnosis and are never served to the scanner. A core provider/index failure
  keeps the last known-good deployment. An isolated symbol failure is reported
  and quarantined; the coherent non-empty accepted subset may publish
  instead of forcing every successful artifact to be rebuilt.
- Quarantine evidence is retained for 30 days by default and bounded to 500
  files or 512 MiB, newest first. Pruning is reported in the daily refresh
  status. These limits are explicit CLI settings and never apply to healthy
  `cache/daily/*.pkl` files.
- Successful scan promotion removes its temporary snapshot and recovery-backup
  files. A leftover `cache/.latest_scan.json.*.bak.tmp` is diagnostic residue,
  not a reusable cache or publication input. Residue is retained for seven
  days and capped at 20 files; unrelated backup files are never matched.
- Keep statuses distinct: `reused`, `append_required`, `quarantined_corrupt`,
  `insufficient_history`, `excluded_policy`, `provider_failed`, and
  `blocked_no_publish`. A configured policy exclusion is durable; a missing or
  quarantined cache is a runtime exclusion from the public scan; weak
  liquidity/actionability is a neutral/no-trade downgrade, not a deletion.
- A provider-confirmed `insufficient_history` code is excluded from the current
  scanner and entry-candidate snapshot even if an older chart cache exists.
  This runtime exclusion applies equally to `012510`, `057050`, or any future
  code. `config/symbol_exclusions.json` remains a separate durable/manual block;
  a transient provider result is not automatically promoted into that file.
- Anomaly failures are scoped to anomaly ranking, not the whole stock universe.
  The public payload exposes aggregate coverage only. The private
  `tmp/public_anomaly_collection.last.json` records each excluded code, API ID,
  sanitized reason, observed retry count, and aggregate retry metrics. Coverage
  is reported as a receipt metric; zero accepted evidence or an explicitly
  requested floor violation blocks publication.
- The daily refresh script may recalculate a same-day scan from its own reused
  market-data cache during Stage 1 collection. In contrast, the Linux pipeline
  flag `--reuse-current-cache` is a strict deploy-only contract: it runs no
  Kiwoom/KRX collection, fixed-IP probe, scanner, long-term refresh, simulation
  API, or stock-detail API export. It validates the already exported static
  data, builds it, validates `dist`, and optionally uploads that exact bundle.
  Stage 1 seals every file below `public-web/public/data` in
  `cache/public_static_release_receipt.json`, including SHA-256, byte length,
  scanner membership, anomaly snapshot, and manifest parity. Cache-only release
  verifies that receipt against both source data and built `dist/data`; one
  added, removed, or changed file blocks upload. Source verification runs once
  in the existing recorded `public_release_receipt_source_verify` stage. Its
  successful compact result supplies the anomaly identity comparison before
  quality/build; an inline second full semantic pass is not required. Dist
  verification and the quality stage's distinct checks remain. The receipt writer
  performs full semantic validation. Verification of an exact copy checks actual
  inventory, sizes, hashes, core-index identity and private-field boundaries
  without recomputing chart geometry. It uses the existing publisher-created
  receipt, not an arbitrary caller's claim of valid calculations. The whole `dist` bundle tree
  is also hashed after validation and rechecked immediately before the pinned
  Wrangler upload. Reusing data never bypasses freshness, membership, receipt,
  or quality gates and never falls back to a collection path.
- Do not prune healthy daily rows merely from file mtime. Retention applies
  only to quarantined forensic copies and known temporary scan residue.

Run the deterministic policy harness without REST, Docker, or broker access:

```bash
python3 scripts/verify_market_data_lifecycle.py --project-root /app
```

## Unattended Windows Morning Pipeline

Use `scripts/run_rest_morning_pipeline.py` as the fail-closed orchestration
entrypoint and `scripts/register_rest_morning_task.ps1` to register its weekday
Windows Task Scheduler trigger. The intended sequence is:

1. `rest_daily_core`: refresh the policy-filtered canonical reference histories
   through Kiwoom REST.
2. `rest_scan_core`: validate the scanner and atomically seal that run's active
   membership after bounded insufficient-history exclusions.
3. `rest_anomaly_core` then `longterm_research`: consume that exact active file;
   RS, recommendation, simulation, export, and quality gates use the same count
   and fingerprint.
4. `public_api_ready`, `public_bundle`, then `public_deploy`: ensure the
   read-only public API, export validated static snapshots, build the public
   bundle, and deploy Cloudflare Pages.

The server must have a stable outbound IPv4 registered for the Kiwoom REST App
Key. `KIWOOM_REST_EXPECTED_OUTBOUND_IP` is checked before collection; mismatch
or missing registration stops the run. Kiwoom error `8050` is a
designated-device/IP authentication failure, not a port number.

Copy `kiwoom.rest.env.example` and `public_pipeline.env.example` to ignored,
machine-local env files. Protect them with Windows ACLs and make Python, Node,
Wrangler, and PowerShell available to the scheduled-task runtime account.
Install the server Python environment from `requirements-server.txt`. The
PowerShell chain below remains Windows-specific; the approved Linux equivalent
is the Docker path described in the next section.

Task registration fails unless the server timezone is `Korea Standard Time`,
Node/npm/npx/Git/PowerShell are on the machine-wide PATH, and both env files
deny broad access while granting `NT AUTHORITY\SYSTEM` access. Missed triggers
are not replayed later in the trading day. The loopback public API starts with
the pipeline Python, clears broker/deploy secrets from its child environment,
and refuses to terminate a non-workspace process that already owns its port.

The pipeline rejects `KIWOOM_REST_LIVE_ORDERS=1` and
`KIWOOM_GATEWAY_ENABLE_LIVE_ORDERS=1`, forces research-only public API mode,
uses a single-run lock, and stops before publication when any required stage
fails. The public pipeline never reads or writes live account/order state. The
optional private `trading-api` lane owns that state and still requires
separate explicit live confirmation plus the REST execution mode's account,
hard-cap, idempotency, freshness, and reconciliation gates. The default Linux
mode is the existing engine's multi-symbol `general` composition; the isolated
pilot remains a rollback option.

## Linux Docker Runtime

The Linux public path remains limited to the read-only REST collector, the
research-only public API, static JSON export, and the Pages build. The optional
private Linux execution path is a separate `trading-api` service using the
dedicated REST execution adapter; it has no published host port and is not
reachable from the public API. `Dockerfile` contains no PyQt/COM/Windows
broker gateway dependencies. `compose.yaml` runs
`scripts/run_linux_autotrade_scheduler.py` for the morning and post-close KST
windows. The scheduler starts private autotrade only after a same-day fresh
pipeline and explicit live confirmation. When autotrade is explicitly enabled,
the post-close event also requests a private account/holdings/open-orders/order-
history refresh; the response payload is not copied into public status or
Cloudflare data.

The image still contains the backend, collection scripts, research code, and
`public-web` React source because the server is the build factory. Cloudflare
receives only the generated `public-web/dist` directory, which contains the
static UI and the validated public JSON. The public API container has no REST
App Key/Secret, execution credentials, or Cloudflare token. The collector gets
only the read-only REST/pipeline env files; `trading-api` gets only the
dedicated execution env; the build stage receives no broker secret; and the
Cloudflare token is passed only to the final Pages deploy command. Account,
order, position, journal, and arm SQLite files stay in the private host
`cache/` mount and are never exported.

The current production delivery is Cloudflare Pages with a sealed R2 shard
descriptor as the primary replay lane and the prior sealed Pages gzip as the
complete fallback. Production deployment
`e24fc90c-b79c-4cf5-bdb6-bf7815863d9c` activated release
`60dc72a2e8db9d747dc4a8831ce42c4cd3e459b70b323378dfc9f2bb52c088c6`
on 2026-08-10. The deployed browser loaded all ten R2 shards and made no Pages
replay or public simulation API request.
`scripts/public_r2_release.py` prepares deterministic code-boundary shards with
gzip `mtime=0`, compressed/uncompressed hashes, immutable release paths, and a
canonical receipt. The separate one-shot `scripts/upload_public_r2_release.py`
publisher enforces `If-None-Match: *`, verifies every object through HEAD and
bounded GET, and uploads the receipt last; it has no delete, copy, overwrite,
or Pages-pointer operation. The first sealed 946-symbol release was verified
through `data.kstockclock.com`, and the browser Worker can consume its shards
sequentially with the Pages gzip as full fallback. R2 activation keeps the
Pages manifest as the only release pointer and keeps R2 credentials out of the
build, broker, Pages, and trading stages. The morning pipeline does not yet
publish R2 automatically.

Run the deployable path on an AWS Linux host with:

```bash
bash scripts/prepare_linux_server.sh
# Fill the public files. Keep execution disabled until the REST general path is verified.
python3 scripts/verify_docker_stack.py --project-root /app
bash deployment/install_kstock_service.sh
```

The smoke command must pass `compose config`, image build, and the public API
health check before the scheduler is left running. Add `--run-pipeline` only
after the REST App Key/Secret and registered fixed outbound IPv4 are present.
`scripts/verify_public_data_quality.py` is the production gate: stale data,
synthetic chart values, malformed text, incomplete inventories, mismatched
detail/chart rows, non-reconciled anomaly/simulation data, and actionable
no-trade rows fail publication. `scripts/run_linux_morning_pipeline.py` never
enables live orders and can be run with `--skip-deploy` for a collection-only
rehearsal. It also checks the post-build `dist/data` copy, so a successful
source export cannot be deployed if the screen and JSON are not bundled
together. `KIWOM_PIPELINE_SKIP_DEPLOY=1` is a safe collection/build-only mode;
the default scheduled mode requires `CLOUDFLARE_API_TOKEN` and keeps the
production branch on `main`. `scripts/check_linux_pipeline_health.py` marks
the scheduler unhealthy after a failed or stale run while leaving the last
successful Cloudflare deployment untouched. The Linux REST execution path now
has a multi-symbol `general` composition for the existing engine and keeps the
single-symbol/one-share pilot as rollback. Neither path is evidence of a real
account go-live until the AWS/Docker/real-account smoke is completed.

## Indicator Provenance Contract

- Public ATR is shown only when `atr_definition` equals
  `wilder_true_range_14_v1`. It is Wilder True Range ATR14 divided by the latest
  completed daily close. Unversioned snapshots are hidden, not relabeled.
- Public foreign average lines are shown only when `foreign_avg_method` equals
  `gross_foreign_buy_vwap_v1`. The value is period gross foreign buy amount
  divided by gross foreign buy quantity and must be described as a period buy
  VWAP, never as the cost basis of current foreign holdings.
- Static fallback sanitizes older scan, chart, and long-term JSON that lacks
  those method identifiers. Missing or legacy values remain unavailable until
  the next verified export.
- Public RS wording describes the leader-follow comparison formula (20-session
  return gap plus daily-return correlation), and public short-sale/lending
  wording describes an observation score rather than relative strength or a
  decline probability.

## Validation Entry

The combined existing and Linux-specific acceptance list is maintained in
`docs/process/modules/public-web-service/VALIDATION-CHECKLIST.md`.

Run the site-specific workbench validator before treating the public site as
launchable:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .workbench\sites\kiwom-public-web\validators\validate_public_web_service.ps1
```

This complements the broader repo tests. It checks the public site boundary,
required files, public routes, Pages config, and forbidden operator API wiring.

### Chart control feedback (2026-09-21)

The stock-search back button sits between the brand and stock name. Workspace tools have 44px
targets and labelled drawing actions. Each indicator and the drawing menu has
an adjacent color input, retaining the existing saved color/annotation storage.
Detail analysis loads and verifies without a prior pattern selection. Its
checkboxes change display state only and never rewrite the original search URL.
Analysis history is retained when the visible chart period changes.

### Unified chart analysis menu (2026-09-21)

The September 23 feedback replaces exclusive pattern selection / `표시 안 함`
with the same per-item checkboxes and all/on/off/exclusive controls as search
conditions. Multiple observed patterns can be shown together. Both menus share
visibility by pattern kind, so a searched pattern cannot remain visibly drawn
after being unchecked in the other menu. Each option retains its own collapsed
explanation and stage. Toggling an item keeps its menu open.
The existing default 120-bar/recent-10 analysis remains internal; incoming scanner
query conditions remain authoritative, preserving the result the visitor opened.
No detector, stored result or data formula changed. Pan/zoom changes only the view.
The toolbar shows `일봉 · N봉` as text instead of period/zoom buttons. Wheel,
keyboard +/− and two-finger pinch handle zoom. Stock information keeps its rail.

### Contextual pattern explanation (2026-09-21)

The compact analysis menu includes a collapsed `[pattern] 설명 보기` disclosure
for each verified match. It reuses the pattern definition and explains the
saved stage in plain language, with the existing matching schematic labelled as
a shape example (solid price path, dotted boundaries). It does not restore the full tutorial, range picker
or range picker. Empty/loading/error results have no explanation.

### Parameterized search and observation dates (2026-09-24, v2 compatibility)

The earlier v2 editor used 수치·위치 / 선 관계·교차 / 점수. Numeric
families select MA/window/lag parameters beside the field, with calculation and
observation timing on separate rows. Latest daily close is the default. Recent
3/5/10/20-session windows include the latest bar; current-state checks default
off and exclude only candidates failing the latest predicate. Between is one
inclusive, same-session predicate. Different rules can match different dates.
Scores remain latest-only. Legacy scalar URLs/presets preserve their meaning;
new tokens retain parameters, upper bound, recent window, current state, and v2
window semantics (N sessions instead of the old inclusive event-age bound).

Each condition-builder tab remembers its last inputs and the active tab in
browser-local storage, including periods, bounds and current-state checks.
These drafts are separate from applied URL filters: restoring inputs never
adds a condition. Incomplete between ranges remain editable and cannot be
applied until valid; unavailable storage falls back to the existing defaults.

`scripts/public_search_history.py` runs inside the existing chart precompute.
It stores dated columns (22 bars to retain crossing predecessors) in immutable
details and a compressed shared index payload. Scanner filtering reads that
verified index; it never fetches per-stock candles to search. Detail shares the
same observed values, offers matching dates newest-first, and moves evidence
to the selected date. Missing or partial history is explicit. ATR is computed
only from the canonical daily-cache prefixes whose OHLC overlap and latest
Wilder value agree with the public source; unavailable cache leaves ATR null.
Healthy canonical cache history also supplies long-MA warmup, including MA120
versus 60 sessions ago; otherwise chart-derived windows require actual warmup.
No filler values or future bars are used.
The data-release lane validates index/detail history parity and quarantines
unusable stocks without affecting coherent peers. Trading scores and orders
are unchanged. Rollback uses the previous sealed Pages artifact.

### General, event and score search; one results rail (2026-09-24)

The replacement follows the four reviewed mockups in `output/search-remake-20260924`.
`SearchConditionBuilders.tsx` owns 일반 / 이벤트 / 점수. General predicates use
the latest confirmed daily close, including the eleven existing metric families
and current/MA or distinct-MA above/below relationships. Inclusive between must
hold on one date. The eight scores retain their existing authority and weights.

`searchEvents.ts` owns explicit `event=3:...` tokens over the already verified
22-date public columns. It never downloads individual stock candles to discover
candidates. Recent 3/5/10/20 means exactly N sessions including the latest, with
a predecessor for simple transitions. Entry is false→true; range exit true→false.
Equality follows the selected operator. Continuous truth and jumping across a
range without landing inside are not entry. Missing values do not become zero.
Crossings use previous ≤ and current >, or previous ≥ and current <. Independent
events may occur on different dates. Current restrictions are separate general rules.

Composite stages are ordered and all inside the selected window: highest close
before a subsequent low and threshold rebound; initial then reverse crossing;
breakout then re-exit of the frozen preceding-day published box upper. Help text
states anchors, inequalities, missing-data behavior and limited windows. Legacy
v1/v2 rule/compare links retain any-day/current-side and inclusive-age semantics
and are labelled 기존 조건, not silently reinterpreted as new events.

`searchConditionDrafts.ts` stores each editor separately from applied URL filters.
Migration preserves parameters and retains incompatible old timing as explicit
legacy drafts requiring a user click to apply. Incomplete ranges remain editable;
storage denial/corruption fails safely. Restoring a draft never applies a filter.

`PublicStockFullChartView` has one resizeable rail with 종목정보 / 차트분석 / 검색결과.
Search navigation defaults to results; direct no-condition navigation to chart
analysis. Toolbar actions open this rail and close other chart menus. Existing
scores, metrics, industry, short/loan observations and disclosures remain.
Chart analysis shows saved, verified patterns and fulfilled setup types without
requiring a search. Its active/recent-10-bar presentation is independent of the
search's stage, volume and recent-event restrictions; the requested analysis
window is retained. It does not run detection in the browser. If search evidence
has no drawable geometry, one available analysis overlay appears by default.
Only supported fulfilled setups enter this list; an unclassified state remains
in stock information and cannot become an unnamed analysis row.
Historical search evidence uses distinct IDs so it cannot replace an automatic
analysis overlay. Current verified recommendation evidence shares an ID across
the two tabs to avoid duplicate lines and legends. Detail navigation carries the
selected quick condition and ownership tokens. Saved snapshotAsOf is the bundle
epoch; scannedAt remains the stock's completed-bar date. A legacy saved selection
without that epoch retains its original evidence rather than borrowing new facts.
Compact list rows retain current evidence and expand full explanations inline.
Opening details does not select an overlay; checkboxes own overlay selection.

### Unified detail presentation (2026-11-05)

The three tabs share `DetailPanelPrimitives`: compact label/value pairs, structured
current/criterion tables and inline heading disclosure controls. Stock information keeps
its two-pair rows and visible industry table, with additional details opened by the
heading's chevron rather than a separate footer row. Search and analysis use the same evidence
renderer without repeating the search panel inside analysis. Parent explanation,
OR branch assumptions, inherited setup thresholds and child evidence survive.
Recommendation identity is preserved per item rather than one fixed combo ID;
only the same verified recommendation is shared between search and analysis.

The selection dialog groups existing choices by trend, pullback, recovery and
price position. Related choices and full descriptions expand separately. Volume
and caution conditions remain independently selectable without predicate changes.
The analysis panel separates volume and caution observations. Price references
and crossings lead the chart; regression and same-session comparison clutter is
reduced for combinations. ATR never uses one day's TR as its price annotation.
The price date/freshness remains visible. Measurement help lives beside its tool.
Exclusive focus is available only when another condition picture can be hidden,
or when returning from focus. Legend hiding retains membership; panel unchecking
removes the item. This changes presentation only, not scores or trading rules.

The analysis rail groups recommendation combinations, volume evidence, caution states
and chart patterns using the same reading structure. Indicator membership and settings
remain in the existing chart-top menu. Selected legend entries use thin color lines
and quiet text; hiding a legend retains membership and removing it in the menu removes
the legend. The shared two-pair/disclosure layout remains, with unfilled headings and
lighter rules rather than boxed controls. The industry table is visible without
opening details. Its absolute (%) / industry-relative (%p) switch preserves missing
observations; the full industry workspace shares its chart mode with table values
and sorting. Current values and criteria remain in the disclosures; definitions and full calculations use the adjacent bookmark help panel.
In relative mode the industry chart uses the industry average as zero while the
selected stock line is shown, and the all-candidate average as zero otherwise, so
the industry line keeps the industry-state direction (industry minus candidates).
The stock detail chart and table show stock − industry and industry − all
candidates. The industry company-info tab shows values on thin row lines without
definition paragraphs or source/time lines.
On desktop, the industry search shares the left list's column width; the right
chart/table frame spans the full height of that search-plus-list column. Mobile
retains its single-column navigation and table scrolling.
Search/analysis rows combine the existing label and current state in one header;
the header expands all evidence below without toggling chart selection. Full dates,
conditions and calculation inputs remain available. Industry chart controls combine
series selection with the selected period's values, removing the duplicate legend
row and empty selection instruction. Missing quality summaries and explanations
share the existing `total_score` availability guard; unavailable explanations show
raw observations and the published unavailable state. When a selected score basis still has a numeric total, its total explanation explicitly identifies the quality contribution actually used; it does not present that as a valid published quality score.
Recommendation analysis evaluates all five curated presets, four published quick
conditions and four overlapping saved setups. Only fulfilled entries appear;
the same names and extracted scanner predicates are shared through
`recommendationDefinitions.ts`. Presets retain representative-state requirements,
inclusive crossing ages and missing-value behavior. The verified scanner snapshot
provides crossing ages and saved box flags; detail facts alone cannot supply them.
Epoch/source mismatch suppresses recommendation entries with an unavailable message;
failed candle verification suppresses every automatic match. Extended prices and
high ATR carry a caution label. Match counts are coverage, never a score. Existing
search overlays and the single default analysis overlay remain unchanged.

`SearchResultsPanel` groups general/events/scores as divider lists without cards or inner tabs. It exposes
the exact criterion, recorded dates, prior/event/current observations and
per-condition/all/exclusive visibility. Date selection rebuilds actual candle
geometry. Bands are only price-dimensional (price/MA distance/MA spread). Cross
markers denote closing-value confirmation, not invented intraday intersections.
ATR/TR and equal-unit volume bars live in the rail; scores and volume-only
evidence do not create price coordinates or extra chart-top blocks. Indicators,
volume pane, colors, drawing, pan/zoom, touch behavior and ad slots remain.

The open detail rail owns tab navigation; collapsed-rail shortcuts restore the
chosen tab and keyboard focus. Active indicator/condition legends wrap in a
bounded scroll area instead of clipping later keys. Chart-family filter buttons
retain their selected treatment through the help wrapper; mobile structural
choices use two columns. Scanner rows keep distinct values while repeated
definitions live in header help. Public mobile anomaly amounts appear once.
The mobile industry overview explicitly starts at All and offers the six existing
flow filters in one select; filtering and return-to-All preserve the same rows and
classifications. RS distinguishes loading from failed fetches and supports retry.

`scannerMatchContext.ts` captures explicitly selected public results only. Its
bounded local cache (eight selections, seven days) keys exact code/query, keeping
search-time scores, history and return URL across reload/new tabs. Fresh direct
visitors are labelled current-public rather than given invented historical
provenance. Newer public history can update separately dated current values while
occurrence dates remain those found in the original search.

Focused JS tests cover boundaries, missing data, ordered/frozen anchors, legacy
tokens, drafts, snapshots and date-specific geometry. The canonical full browser
test retains prior score/filter/mobile/chart contracts with updated tab IDs.
`public-web/src/features/chartPatterns/verify_search_remake.py` independently
computes event counts in Python from actual published data and checks rendered
dates, grouping, navigation, controls and mobile widths. Release uses full sealed
build/browser/publication gates with verified production data; no AWS/runtime
handoff or order/engine change is implied.

### Five-calendar-year price history (2026-10-04)

**조회 기간과 분석·매매 입력 기간은 별개다.** 5년까지 차트를 축소해 보는 것은 가격·거래량
이력을 늘리는 동작이며, 기존 계산에 과거 자료를 추가하는 동작이 아니다.
모든 기능이 공통으로 143일을 쓰는 구조도 아니다.

| 기능 | 유지할 의미와 범위 |
| --- | --- |
| 공개 차트 | 확보·검증된 종목만 최대 5달력년 표시. 화면 밖 이전 300봉은 차트 지표 준비용 |
| 조건·이벤트 / 모양 | 기존 최근 자료와 저장된 분석 결과 / 60·120·240봉 유지 |
| 선행·후행 | 기존 최소 141거래일 자료 기준, 120일 상관·60일 안정성 구간 유지 |
| 공매도·대차 | 기존 수집·분석 유지. 이번 변경에 5년 확장 없음 |
| 점수·ATR·추천·매매·시뮬레이션·장기 분석 | 각 소비자의 기존 입력·산식·주문 권한 유지 |

제공 여부는 현재 `manifest.json`의 `chart_history.stocks`로 판단한다. 초기 검증
19종목은 2026-10-04의 관측값이며 전체 종목 수나 영구적인 통과 기준이 아니다.
신규 상장·미수집·오류 종목은 실제 확보 구간 또는 최근 차트만 제공한다.

60·120·240봉은 기존 모양 분석의 설정 범위이지, 모든 공개 자료가 240봉을
확보했다는 뜻은 아니다. 현재 정적 게시의 최근 차트는 120봉과 별도 지표 준비용
300봉을 제공한다. 정적 조회는 이 최근 차트를 그대로 반환하며, 240봉 분석은
최근 봉이 부족하면 기존 `insufficient` 결과를 유지한다. 준비용 300봉이나 5년
이력을 붙여 분석 입력을 늘리지 않는다.

The public chart archive lives in `cache/public-chart-history/<code>.json.gz`,
separate from the trading/scoring `cache/daily` input. It retains five calendar
years ending at the published close plus up to 300 preceding indicator bars.
REST `ka10081` is read sequentially until that prefix is verified or the provider
reports exhaustion (shorter listed history). An incomplete page limit cannot
be promoted. Atomic per-stock replacement preserves the last good archive.

The worker may narrow its merge input to the existing published chart plus its
indicator preparation only when the manifest SHA-256, symbol, final date and
entire row sequence prove an exact suffix of the daily cache. Older cache-only
rows then remain untouched in trading storage while the history provider supplies
that older display period. Missing/stale/malformed proof retains the strict full
daily-cache comparison. Current published overlap and export checks are unchanged.

The exporter adds hashed `chart_history.stocks` descriptors to the existing
manifest, quarantines an unavailable/mismatched stock's optional history, and
leaves its recent chart untouched. Release validation and bundle sync include
the declared history files. The browser initially reads the recent chart and
automatically loads that stock's immutable history file after recent data is ready.
The recent viewport remains unchanged when older bars arrive; wheel/pinch zoom and
pan can reach the complete saved history without a period selector. It verifies its
hash, close date and overlapping OHLCV against the recent chart; failure keeps
the recent display with retry. The actual available start/end dates are shown.

The longer viewport does not enlarge analysis. Saved condition/event evidence,
60/120/240-bar shapes, 141-session lead/lag inputs and 120-session correlations,
short selling/lending, trading, recommendation, simulation and long-term inputs
retain their existing contracts. Saved overlays are validated using the recent
chart and attached only to their real dates in the longer viewport. The archive
is not injected into the canonical daily cache or any scoring consumer.

`scripts/refresh_public_chart_history.py` runs after successful publication under
the existing public scheduler, with one worker, a 700 MiB RSS monitor, 2 GiB
available-memory floor and per-symbol shared pipeline/heavy-work locks. Normal
actions run first; owners with embedded trading enabled defer history. Collection
reuses the current daily cache with at least five overlapping sessions where
available, fetching a complete replacement only for initial/gapped/adjusted
history. The default bounded pass is 300 seconds and at most 100 network symbols;
unfinished symbols resume from the archive and the last receipt. This pass feeds
the **next** normal public export. No new service or schedule is added.

The exporter merges current recent candles before generating the public history,
so an existing archive need not be a session ahead of publication. It validates
overlap without mutating the archive, recent chart or trading cache. A newly
bootstrapped symbol becomes visible on the next export. The pending scheduler
trigger is in memory: restart may defer that pass to the next successful publish,
while completed per-stock archives persist. The RSS threshold is a sampled stop
guard, not a Docker hard limit. See the AWS operations guide for resource policy.

Verification: `python scripts/run_test_suite.py chart-history`. The
[validation matrix](../../task-validation-matrix.md#public-chart-history-bundle)
separates offline contracts from browser checks, production markers and the first
actual scheduled-run receipt. Tests must not pin today's accepted stock count.

Rollback: disable `KIWOM_PUBLIC_CHART_HISTORY_ENABLED` on the existing public
owner or restore its previous sealed publisher image through public source
handoff recovery. The existing recent chart/API remains available; preserve
archives for retry. No shared Docker cleanup or USED WEB changes belong here.

### Public-only source promotion and canonical search history (2026-09-24)

`scripts/run_aws_public_source_handoff.py` is the bounded source-activation path
when the reviewed diff changes only public readers/exporters, presentation and
their tests/docs. It verifies an incremental Git bundle against the still-active
shared source and current remote `main`, then builds an image-owned, self-contained
Git identity. It does not advance the shared checkout, reseal the calculation
profile, or recreate `public-api`, `trading-api`, or `trading-scheduler`.
Only the existing `morning-pipeline` image/tag is promoted. Its schedule, mounts
and disabled startup/trading switches remain unchanged. The existing deployment,
runtime-recreation, pipeline and heavy-work locks exclude concurrent owners.
Before/after runtime IDs and protected-file hashes, the rollback image and exact
build/source receipts are retained in the explicitly named output directory.
Run without `--apply` first; a verified plan is not source activation or publication.
Failure after changing the publisher tag restores only that publisher image.

The November 6 morning build exposed a retained `PublicInfoHint.tsx` whose
props no longer matched the public reader. Its exact public presentation path
is now included in the projection. Before any publisher image/tag transition,
the handoff typechecks the actual built public image with networking disabled;
the existing handoff receipt records the result and log. A local main typecheck
does not prove that a projected tree compiles. The source-handoff script is
classified alongside its snapshot helper as publisher-only for static-release
scope resolution; the UI wrapper does not execute or attest AWS activation.

`public_release_source.py` distinguishes immutable public code identity from the
unchanged shared calculation source. A verified public-only path manifest and
live shared HEAD check bind read-only collector/export children to their existing
sealed calculation profile. No private profile or execution source is changed.
Full build/seal/upload uses the new public commit. Immediately before publication,
`git ls-remote` must still agree with that source; a stale mounted `origin/main`
alone can never admit an older publisher. A later main advance or shared-engine
change blocks stale publication and requires a coherent source promotion.

ATR history uses the same full `cache/daily/<code>.pkl` as public collection,
validated for dates, OHLCV overlap, health and `wilder_true_range_14_v1` definition.
Each date is computed from its own full prefix, never from the chart viewport or
the latest scalar. An otherwise valid canonical history is not discarded merely
because a previously exported latest scalar differs; the comparison is recorded
as `atr_latest_matches_scanner`. Missing canonical/definition/overlap evidence
remains insufficient; no zero or copied-current backfill is permitted.

For a same-event successful collection less than twelve hours old,
`run_linux_morning_pipeline.py --reuse-completed-collection --collection-receipt
<successful-receipt> --status-path <different-new-receipt>` reuses the existing
validated collection stages and re-exports public data, including search history.
It validates active scan membership, anomaly provenance and long-term evidence,
then runs the normal full quality/build/quarantine/seal/browser/upload stages.
The original receipt is preserved. This is not `--reuse-current-cache`, which
continues to mean zero collection and zero export. Normal scheduled runs still
perform their original selective append/repair collection before export.

### Repository read access for scheduled publication (2026-09-28)

For a private canonical repository, public-only promotion accepts
`--github-key <host-key> --github-known-hosts <verified-host-keys>`. Register the
corresponding public key as a read-only deploy key on this repository only.
Keep the private key owner-only outside the checkout; never transfer a personal
GitHub token or bake a key into an image. Verify GitHub host keys against its
official SSH fingerprints and retain strict host checking.

The handoff probes canonical main over SSH, then uses the same canonical remote
inside the image-owned Git identity. Its external Compose override at
`~/.config/kstock/public-source.compose.json` mounts only this key and known-hosts
file read-only into morning-pipeline. The running container must pass the full
production source guard before promotion is considered successful. This proves
recurring source checks can authenticate, not just the initial host preflight.
Other services receive neither the key nor environment changes. The ignored
operational root `.env` selects the base and external override with COMPOSE_FILE,
so ordinary Compose recreations retain the mounts. An existing different override
is not silently replaced. On failure, the prior override, operational `.env` and
publisher image are restored. The key must be outside the checkout. A future
unified source deployment must preserve SSH client availability in its publisher
image or deliberately migrate this repository read access; missing access blocks
publication instead of allowing an old source to overwrite the site.
Explicit `docker compose -f` commands bypass COMPOSE_FILE: a future four-service
rollback must include the public-auth override as well. This public-only handoff
does not edit or invoke that private rollback workflow. Its own rollback restores
the previous Compose selection and image together.

### Public display corrections from the October 15 browser review (2026-10-16)

Static route shells cover the official industry identities used by the reader,
including Korean names, as well as legacy taxonomy keys. Reader links and shell
generation normalize whitespace, hyphens and slashes to underscores; unknown
routes still return404. This fixes industry-detail refreshes without a blanket
SPA fallback.

Chart evidence remains the saved scored evidence: missing up/down-trend guide
segments connect the last two saved same-side pivots, without recalculation or
extrapolation. MA overlays label their own visible endpoints with period and
price. A missing trend score does not invalidate an available chart score.
All-zero industry-relative periods are described as equal, including the
single-member limitation; industry-table excess-return units remain visible.
Score-filter help explicitly distinguishes the raw filter value from display
rounding. None of these changes alters score formulas or trading behavior.

The Downloads workbook/PDF findings, scoped validation and actual publication
status are recorded in `docs/daily_history/2026-10-16.md`.

The optional AdFit device/resize matrix shares the existing browser timeout
across its steps. Exhaustion records a warning before continuing mandatory
page, score, mobile and private-boundary checks. The sealed artifact/profile
binding remains enforced; the outer process has the bounded budget below.

Component-sort smoke checks wait for the requested field, explicit direction
and numeric cells together using the existing browser page timeout. Reloads
must restore the ascending data before the next header is clicked. Wrong order,
missing numeric data and unavailable values interleaved with numeric scores
remain failures. This removes the separate15-second score wait and prevents
the second click from being credited while the previous direction is visible.
Initial scanner/detail score readiness and custom-score labels use the same
native page timeout. The server failure screenshot showed valid numeric scores
after the old initial-readiness predicate had already timed out; retaining a
second shorter wait there caused another false publication failure. Application
fetch timeouts and score/integrity comparisons are unchanged.

The public-source handoff's existing base-image build budget is30minutes.
Two cold builds hit the former20-minute limit after successful dependency
installation and layer commits; a warm continuation completed. The budget is
still bounded and introduces no new setting. The identity-image build budget,
target/seal checks, private preservation and rollback are unchanged.

The pipeline browser stage retains a30-minute outer process deadline through the existing
`KIWOM_PIPELINE_SMOKE_TIMEOUT_SECONDS` (accepted range60–1800seconds). The
October16 server run completed the then-full browser checks and the final seal in
about23minutes, after its manual20-minute client had timed out. This successful
late receipt is not a passing20-minute invocation. The canonical pipeline stage
owns the deadline and terminates its process group on timeout; do not substitute
a host-side `timeout docker exec` that can leave the in-container child running.
The November5 publication profile removes feature interactions from the daily
critical path and uses a bounded core-page loading budget inside that deadline;
explicit full feature review remains available. No new timer or service is added.

### Public anomaly reuse must be serveable (2026-09-28)

Before skipping REST anomaly collection, the public pipeline retains all existing
premarket receipt/session/schema checks and probes the running public API's
`/api/anomaly/summary`. A successful response must identify the same snapshot,
as-of date and universe fingerprint. `503 stale_anomaly_snapshot` makes the
existing collection stage run; other HTTP, transport or identity errors stop
with an explicit availability error instead of starting unrelated collection.
Completed-collection reuse also requires this probe. Cache-only publication
keeps its existing no-API contract.

This fixes the September28 morning failure: private premarket validation allowed
an eight-day wall age, while the public API rejected a roughly110-hour-old
snapshot at its96-hour limit. Calling the actual API honors both its collection
age and market-date limits without duplicating configuration or weakening the
private readiness policy. A successful probe is eligibility to reuse, not proof
of a completed export or deployment; normal final validation still applies.

October17 route generation adds populated comparison parents from the shared mapping.
Raw legacy research-taxonomy keys without a current reader resolution are not
published as empty industry shells or sitemap links. Verified auto/insurance/ship
aliases retain their official-member definition, including automotive parts sales.

Public browser-computed totals use the concise label `사용자 점수` across scanner, filters, detail and settings, including default weights. Stored server totals and individual component scores retain distinct names. The stock-information industry heading includes its category (`산업군(교육)`); disclosed evidence keeps the same label/value edges as the section headings, using weight and thin rules for hierarchy; disclosure arrows sit at the right without nested indentation or cards.


### November 5 — compact evidence and bookmark help

Search results, chart analysis and stock information separate evidence expansion from help. The heading chevron reveals current values, criteria and essential observations. An adjacent outline bookmark opens one pinned, non-modal explanation panel containing definitions, calculation details and concept diagrams. There is no global help-mode switch and no extra help row. Clicking another bookmark replaces the panel; close, the same bookmark or Escape dismisses it. Outside clicks and scrolling retain the explanation. Desktop uses a floating panel; narrow screens use a bounded bottom panel.

Recommendation tables deduplicate exact repeated parent/child evidence while retaining distinct OR branches, dates, unknown values and unique criteria. Score summaries and disclosures use lead/lag, trade quality, short/lending penalty, chart, trend/price position and user-total order. A null contribution is explicitly uncalculated. Industry comparison restores its graph above the table with shared absolute/relative values. These are presentation changes, not changes to recommendation predicates, weights or trading behavior.

Use `관측값` for dated evidence tables. Shared recommendation summaries and metric definitions feed both selection and detail help; a bookmark must not repeat the expanded evidence table. Retain inclusive ages, signed distances, AND/OR alternatives and missing-value states while removing generic guarantee disclaimers. Source reviews covered 13 recommendation choices and 16 pattern kinds with Claude 2 Opus 5.5 and Astra; rendered checks are recorded separately in the daily history.

### November 6 — industry graph viewing preferences

The industry workspace remembers one common set of selected stock/industry/candidate-average series and the absolute/relative display choice in browser-local storage. Changing companies, clearing/reselecting a company, changing industries, returning to the page or refreshing preserves a user-selected combination. Until the user changes a control, the existing defaults still adapt to whether a company is selected. Missing series and all-disabled choices do not replace the stored preference. Valid explicit sort URLs take precedence over a remembered mode, and the table keeps the corresponding units/sort column. Unavailable storage falls back to usable state for the current mount; no account or server setting is written. Hovered period readings remain temporary. Return calculations, comparison references, recommendations and live execution are unchanged.
