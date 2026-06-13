# Public vs Operator UI Gap Review

Date: 2026-06-12
Branch: `web-service`

## Compared Surfaces

- Operator UI:
  - `KIWOMWEB/src/pages/ScanPage.tsx`
  - `KIWOMWEB/src/pages/StockDetailPage.tsx`
  - `KIWOMWEB/src/pages/AutoTradePage.tsx`
- Public UI:
  - `public-web/src/pages/ScannerPage.tsx`
  - `public-web/src/pages/StockDetailPage.tsx`
  - `public-web/src/pages/LongTermPage.tsx`

## Keep Out Of Public

- Account connection
- Watchlist mutation
- Broker-session control
- Order/execution state controls
- Private automation start/stop/mode controls

## Gaps Found

- Scanner had weaker operator-style review flow:
  - no signal tabs with counts
  - no active filter chips
  - group and pattern filters were visible but disabled
  - no compact current-view leader/review queue summary
  - no group-strength pulse to move from a flat table into sector/group review
  - no public-safe composite review lenses comparable to the operator custom
    condition workflow
- Stock detail had weaker operator-style quick read:
  - no top symbol brief before metrics/chart
  - no immediate reason-depth preview count
  - read-only boundary was present in copy but not visible in the working area
  - public chart was close-line only, while the operator chart included
    candles, volume, MA lines, and box boundaries
  - public chart did not show the operator-style recent candle tape
  - public detail did not show same-group peer rank, group average, or peer
    alternatives from the scanner snapshot
  - public detail did not connect the current symbol to its long-term research
    candidate context

## Implemented This Pass

- Public home / tool hub:
  - replaced the `/` scanner redirect with a Cloudflare Pages first screen
    modeled on the observed RabbitStock pattern of visible feature tools,
    `Top 3` entry points, and an all-tools section
  - replaced the first-pass right-side free-preview card with a
    RabbitStock-style `Stock discovery tools` launcher containing compact
    tool icons, `Most used Top3`, and `All tools`
  - after checking the deployed Pages screenshots, shortened the hero headline
    and public copy and reduced header/launcher spacing so the first viewport
    behaves more like a compact stock-tool directory
  - added `Public pulse`, a scanner-snapshot powered stock strip that adapts
    RabbitStock's popular/community stock flow to real public score leaders
    without adding user posting or private account features
  - compacted the mobile header after live screenshot review: primary nav is
    now a single horizontal scroll row and the `Upgrade` CTA is no longer a
    full-width block on mobile
  - added a live snapshot summary strip to the hero using public scanner
    counts and freshness data so the first viewport feels active even before
    the user enters the full scanner
  - reduced the shared Pages shell header into a lighter product bar so the
    home hero and launcher start higher on the page
  - shortened the home hero copy and changed the mobile CTA row to two columns
    so the `Public pulse` section begins inside the first mobile viewport
  - upgraded `Public pulse` cards with rank, public signal label, `Gap20`,
    score/RS, and a score meter so the stock strip reads closer to
    RabbitStock's popular-symbol row without showing fake live returns
  - added `Recommendation scanner`, `Long-term analyzer`, `Stock detail
    review`, insights, methodology, Pro depth, and API freshness entry points
  - added a login-free preview panel and a read-only boundary strip so the
    public site can sell depth without implying account, broker, order, or
    autotrade access
  - added Home to the primary nav and included the root URL in the sitemap
- Public scanner:
  - added signal-state tabs with counts
  - added quick score filters for high score, strong RS, quality, and near-20D
    rows
  - added operator-style row comparison text: group under name, RS/quality under
    total score, and pattern score/gap20 under pattern
  - enabled group and pattern filters within the free preview cap
  - added a `Group pulse` section showing current-view group leaders, average
    score, average RS, bullish count, and leader symbol
  - added a `Setup pulse` section showing current-view pattern leaders,
    bullish count, average total score, average quality score, and leader
    symbol, with one-click pattern filtering
  - added `Review lens` composite filters for public-safe slices: momentum,
    quality setup, near trend, and risk pressure
  - added removable active filter chips and `Clear all`
  - added URL query initialization for public filters so a shared scanner link
    can open directly into a group, pattern, signal, score, lens, sort, or
    search state
  - added `Share view` so the current public scanner filters produce a
    reusable read-only link and `Open link` reopens that state
  - added a `Review queue` strip showing current leader, preview depth, and
    read-only boundary
- Public stock detail:
  - added `Symbol review` strip
  - added `Reason depth` count
  - added read-only boundary inside the working area
  - added public-safe `Signal brief`, `Price anatomy`, and `Structure checks`
    blocks derived from existing score, trend, chart, and reason fields
  - upgraded the chart from close-only line to a public-safe structure chart
    with candles, volume bars, MA5/MA20/MA60, box upper/lower, `Structure` /
    `Close` view controls, and `40 bars` / `80 bars` / `All` zoom controls
  - added a `Recent bars` table with latest date, close, intraday move, and
    volume using the already-loaded public chart data
  - added `Peer context` from the public scanner snapshot: same-group rank,
    group average score, current score, group leader, and top peer links
  - added `Peer comparison` so stock detail can compare the current symbol
    against same-group public rows by rank, total score, group delta, RS,
    quality, gap20, and pattern
  - added `Open group scanner` from peer context so stock detail can jump into
    the same public group review queue
  - added `Open similar setup` from peer context so stock detail can jump into
    a public scanner view filtered by group, pattern, and signal state
  - added `Long-term research` context from the public long-term summary:
    review bucket, board rank, long-term score, industry, public theme tags,
    and a focused link to `/longterm` carrying the symbol, review bucket,
    industry, and first public theme tag
- Public long-term analyzer:
  - added review-bucket tabs with counts
  - added theme focus tabs so users can drill into a public-safe theme without
    recomputing backend results
  - added `Candidate focus` so symbol-filtered research shows the current
    anchor, stock-detail link, and related theme expansion actions
  - added `Open scanner match` from candidate focus so long-term research can
    jump back into `/scanner?q={code}` for the same public symbol
  - added `Industry pulse` so the current long-term candidate view can be
    focused by public industry leaders, core/risk counts, average long-term
    score, and leading candidate
  - added `Focus industry` actions in the industry taxonomy table so taxonomy
    review can jump directly into an industry-filtered candidate queue
  - tightened the split-panel research evidence card layout so review bucket
    labels stay readable beside the taxonomy table
  - unified theme focus actions so related-theme and theme-map clicks clear
    stale search/industry filters before showing the selected theme queue
  - biased the first theme focus controls toward themes with matching public
    candidates instead of crowding the row with zero-count disclosure themes
  - added active filter chips and `Clear all`
  - added URL query initialization for long-term search, review bucket, theme,
    and industry focus so shared research links can reopen the same public view
  - added `Share research view` so the current public long-term filters produce
    a reusable read-only link and `Open link` reopens that state
  - added `Focus theme` actions to the theme map table
  - added a `Research queue` strip showing current leader, preview depth, and
    research-only boundary
  - hardened panel/badge wrapping so public pages do not create body-level
    horizontal scroll on mobile

## Remaining Safe Improvements

- Continue comparing the public home against RabbitStock's tool hub pattern and
  tighten the first viewport after live Pages screenshots.
- If conversion still feels weak after the mobile-density pass, test whether
  the first public pulse can carry an even smaller score-trend visual using
  only existing scanner/chart evidence and without pretending to be live
  trading data.
- Add saved views only after account/login design is explicit.
- Add richer static stock-detail fallback if production needs every detail page
  to render without live API.
- Add public-safe group drilldown pages only if group-level content grows beyond
  the scanner pulse.
- Add richer peer comparison columns only if the stock-detail peer context grows
  beyond the current rank/score/RS/quality/gap20/pattern table.
- Add deeper stock-to-longterm drilldown only after the public long-term board
  has enough symbol-level evidence fields to justify a dedicated page.
- Add deeper theme-status tabs only if the public theme map grows beyond the
  current focus-tab preview size.

## Verification

- `python -m pytest tests/test_public_api_contract.py tests/test_public_runtime_launch_contract.py tests/test_public_web_scaffold_contract.py -q`
- `npm run build`
- Browser local render:
  - `/`: public home tool hub renders Top3 public workflows, all-tools grid,
    login-free preview panel, and read-only boundary; desktop first viewport
    shows the Top3 section, mobile 390px viewport shows the Top3 heading after
    compact header/navigation tuning, no console errors, and no body-level
    horizontal overflow; direct `/scanner` destination render verified the
    primary scanner path after Browser click CDP timeout on the card
  - `/` RabbitStock launcher pass: live RabbitStock desktop/mobile and live
    KIWOM desktop/mobile screenshots were compared before edits; local Browser
    render verified the new `Stock discovery tools` launcher with `Most used
    Top3`, `All tools`, 11 launcher links, `align-items: start`, no console
    errors, and no overflow; Playwright screenshots verified desktop and
    mobile first viewports
  - `/` live-density pass: deployed Pages desktop/mobile screenshots were
    inspected after the launcher deploy, then local screenshots verified the
    shortened hero copy and tighter launcher spacing; mobile 390px shows the
    launcher beginning inside the first viewport with no horizontal overflow
  - `/` scanner-pulse pass: Browser local render verified 5 public scanner
    pulse items, first link `/stocks/073110`, score text, no console errors,
    and no overflow; Playwright desktop/mobile screenshots verified the pulse
    appears inside the first viewport and remains horizontally scrollable on
    mobile
  - `/` compact-mobile-header pass: Playwright mobile screenshot verified the
    nav and `Upgrade` button share one row with `Long-term` readable; Browser
    mobile render verified nowrap nav, horizontal nav scrolling, flex
    header-actions, no console errors, and no overflow
  - `/` live-overview pass: local Playwright desktop screenshot verified the
    hero now includes real snapshot metrics (`Scanned`, `Bullish`,
    `Bearish watch`, `Top avg score`, `Updated`) above the CTA row, populated
    public pulse items remain visible, and the lighter shell header starts the
    actual home product sooner; local Playwright mobile screenshot verified
    the lighter shell header plus two-column summary strip without body-level
    horizontal overflow
  - `/` mobile-density pass: fresh RabbitStock desktop/mobile screenshots were
    compared against deployed KIWOM Pages screenshots; local Playwright
    desktop screenshot verified the shorter scanner-first hero copy keeps the
    launcher and pulse visible, and local Playwright mobile verification
    showed `Public pulse` starting at `531px` in a `664px` viewport with no
    body-level horizontal overflow
  - `/` pulse-card pass: local Playwright desktop screenshot verified the
    public pulse cards now show ranks, public signal labels, `Gap20`,
    score/RS pairs, and score meters; local mobile verification showed
    `bodyOverflow=false`, `pulseTop=531`, first card height `178`, and first
    movement text `Gap20 +4.4%`
  - `/` reference-style launcher pass: fresh RabbitStock desktop render was
    compared against the local KIWOM home before edits; local Playwright
    desktop screenshot verified the updated launcher has a compact mark,
    scanner search button, grey `Most used Top3` and `All tools` section
    bars, per-tool status labels, and no body-level horizontal overflow;
    mobile screenshot verified the launcher still starts after the pulse row
    without horizontal overflow
  - `/` score-sparkline pass: local Playwright desktop/mobile screenshots
    verified the `Top score curve` mini chart renders from public scanner
    scores, is labeled `Score-only scanner shape`, keeps body-level horizontal
    overflow false, and still leaves the public pulse visible inside the
    mobile first viewport
  - `/` desktop quick-rail pass: fresh RabbitStock render confirmed the
    reference uses a fixed left-side tool rail; local Playwright desktop
    screenshot verified KIWOM now renders a six-link public quick rail with
    active Home state, shifted content clear of the rail, and no body-level
    horizontal overflow; mobile screenshot verified the rail is hidden under
    the 980px breakpoint; quick-rail Scanner and Long-term click flows
    navigate to `/scanner` and `/longterm` with the correct active rail item
    after SPA render
  - `/` research-notes pass: home now renders three existing operator-published
    public insight links under `Research notes`; local Playwright desktop and
    mobile checks verified the links render without body-level horizontal
    overflow and the metadata uses ASCII separators so visible text does not
    corrupt on Windows rendering paths
  - `/` research-notes-order pass: fresh RabbitStock render confirmed its
    information cards appear directly after the market/community overview;
    local Playwright verified KIWOM now places `Research notes` before
    `Most used tools`, moves the notes top from about `1123px` to `848px` on
    desktop and from about `2123px` to `1447px` on mobile, and keeps
    body-level horizontal overflow false
  - `/` launcher-status pass: local Playwright verified the right tool
    launcher now uses `Saved views` instead of account-like wording, shows one
    `Coming soon` flag and three `Preview` flags, and keeps body-level
    horizontal overflow false
  - `/` pulse-tabs pass: fresh RabbitStock render was used as the compact tab
    reference; local Playwright verified the home `Public pulse` now has
    `Score rank` and `Gap20` tabs, defaults to score order, switches to gap
    order on click with the first row changing from `073110` to `126640`, and
    keeps body-level horizontal overflow false on desktop and mobile
  - `/` RabbitStock-style main pass: the home page was reduced to a
    community-ready main surface with three public windows only: news feed,
    stock search, and industry-flow review; local Browser verification found
    3 window links, 3 news cards, 5 stock-search rows, 5 industry rows, no
    stock-discovery-tools block, and no body-level horizontal overflow
  - `/scanner`: review queue and quick score filters visible, score-filter
    interaction creates active chips, group pulse click creates a group chip,
    setup pulse click creates a pattern chip and narrows the result set,
    review-lens click creates a lens chip and narrows the result set, row
    comparison text visible, `/scanner?group=other` opens with `Group: other`
    and a focused 12 / 983 preview queue, `Share view` produces
    `/scanner?signal=BULLISH_CANDIDATE&group=other&pattern=BREAKOUT_READY`
    for the similar setup view, no console errors, no horizontal overflow
  - `/longterm`: research queue visible, bucket tabs and theme focus visible,
    candidate focus visible after symbol search, stock-detail link works,
    scanner match link opens `/scanner?q=073110` with `Search: 073110`,
    related theme buttons and theme-map focus both clear stale search/industry
    filters into a theme chip, active filter
    chips work after bucket/theme selection, industry pulse click creates an
    industry chip and focuses candidates, taxonomy `Focus industry` also
    creates an industry chip and share link, `/longterm?bucket=risk_review&industry=Unclassified`
    opens with those filters active, `Share research view` shows the same
    reusable read-only path, `Open link` reopens that state, no console errors,
    no body-level horizontal overflow on desktop or mobile
  - `/stocks/073110`: symbol review, signal brief, price anatomy, and structure
    checks visible after data load; structure chart renders candles, volume,
    MA lines, box boundaries, close/zoom controls, recent bars table, and peer
    context; peer comparison renders current-row highlighting, six stock links,
    and same-group comparison columns; `Open group scanner` links to
    `/scanner?group=other`; `Open similar setup` links to
    `/scanner?group=other&pattern=BREAKOUT_READY&signal=BULLISH_CANDIDATE`
    with three active filters and a 3 / 3 preview queue; long-term research
    context links to a focused `/longterm` URL with symbol, bucket, industry,
    and theme filters; first peer link navigates to `/stocks/134060`;
    no console errors; no body-level horizontal overflow on desktop or mobile
