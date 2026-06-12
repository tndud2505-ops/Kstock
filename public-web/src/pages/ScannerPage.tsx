import { useDeferredValue, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { fetchScannerSnapshot } from "../api/signalsApi";
import { UpgradePrompt } from "../components/UpgradePrompt";
import { LockedFeaturePanel } from "../components/LockedFeaturePanel";
import { PreviewLimitBanner } from "../components/PreviewLimitBanner";
import { FREE_PREVIEW_LIMITS } from "../config/monetization";
import { Panel } from "@shared/components/Panel";
import { ScannerPublicOverview } from "@shared/components/ScannerPublicOverview";
import { StatusBadge } from "@shared/components/StatusBadge";
import type { PublicSignalRow } from "@shared/types/publicSignals";
import { formatDateTime, formatInteger, formatNumber } from "@shared/utils/formatters";

const SORT_ACCESSORS: Record<string, (row: PublicSignalRow) => number> = {
  total_score: (row) => row.total_score ?? Number.NEGATIVE_INFINITY,
  bullish_score: (row) => row.bullish_score ?? Number.NEGATIVE_INFINITY,
  bearish_score: (row) => row.bearish_score ?? Number.NEGATIVE_INFINITY,
  breakdown_score: (row) => row.breakdown_score ?? Number.NEGATIVE_INFINITY,
  rs_score: (row) => row.rs_score ?? Number.NEGATIVE_INFINITY,
  pattern_score: (row) => row.pattern_score ?? Number.NEGATIVE_INFINITY,
  gap20: (row) => row.gap20 ?? Number.NEGATIVE_INFINITY,
};

const SIGNAL_LABELS: Record<string, string> = {
  BULLISH_CANDIDATE: "Bullish",
  BEARISH_WATCH: "Bearish watch",
  BREAKDOWN: "Breakdown",
  NEUTRAL: "Neutral",
};

type QuickFilterKey = "all" | "high_score" | "strong_rs" | "quality" | "near_20d";
type ReviewLensKey = "all" | "momentum" | "quality_setup" | "near_trend" | "risk_pressure";

const QUICK_FILTERS: Array<{ value: QuickFilterKey; label: string; matches: (row: PublicSignalRow) => boolean }> = [
  { value: "all", label: "All scores", matches: () => true },
  { value: "high_score", label: "High score", matches: (row) => (row.total_score ?? Number.NEGATIVE_INFINITY) >= 55 },
  { value: "strong_rs", label: "Strong RS", matches: (row) => (row.rs_score ?? Number.NEGATIVE_INFINITY) >= 60 },
  { value: "quality", label: "Quality", matches: (row) => (row.quality_score ?? Number.NEGATIVE_INFINITY) >= 50 },
  { value: "near_20d", label: "Near 20D", matches: (row) => Math.abs(row.gap20 ?? Number.POSITIVE_INFINITY) <= 5 },
];

const REVIEW_LENSES: Array<{ value: ReviewLensKey; label: string; hint: string; matches: (row: PublicSignalRow) => boolean }> = [
  { value: "all", label: "All lenses", hint: "Full preview", matches: () => true },
  {
    value: "momentum",
    label: "Momentum",
    hint: "Score + RS",
    matches: (row) => (row.total_score ?? Number.NEGATIVE_INFINITY) >= 55 && (row.rs_score ?? Number.NEGATIVE_INFINITY) >= 55,
  },
  {
    value: "quality_setup",
    label: "Quality setup",
    hint: "Quality + pattern",
    matches: (row) => (row.quality_score ?? Number.NEGATIVE_INFINITY) >= 50 && (row.pattern_score ?? Number.NEGATIVE_INFINITY) >= 40,
  },
  {
    value: "near_trend",
    label: "Near trend",
    hint: "Not extended",
    matches: (row) => Math.abs(row.gap20 ?? Number.POSITIVE_INFINITY) <= 5 && (row.total_score ?? Number.NEGATIVE_INFINITY) >= 40,
  },
  {
    value: "risk_pressure",
    label: "Risk pressure",
    hint: "Bearish/breakdown",
    matches: (row) => row.signal_state === "BEARISH_WATCH" || row.signal_state === "BREAKDOWN",
  },
];

function readQuickFilter(value: string | null): QuickFilterKey {
  return QUICK_FILTERS.some((item) => item.value === value) ? (value as QuickFilterKey) : "all";
}

function readReviewLens(value: string | null): ReviewLensKey {
  return REVIEW_LENSES.some((item) => item.value === value) ? (value as ReviewLensKey) : "all";
}

function readSignalState(value: string | null) {
  return value && SIGNAL_LABELS[value] ? value : "all";
}

function readSortBy(value: string | null) {
  return value && SORT_ACCESSORS[value] ? value : "total_score";
}

function readGroupKey(value: string | null) {
  return value && value !== "Ungrouped" ? value : "";
}

function buildScannerViewHref(values: {
  query: string;
  signalState: string;
  quickFilter: QuickFilterKey;
  reviewLens: ReviewLensKey;
  groupKey: string;
  patternName: string;
  sortBy: string;
}) {
  const params = new URLSearchParams();
  const trimmedQuery = values.query.trim();
  if (trimmedQuery) params.set("q", trimmedQuery);
  if (values.signalState !== "all") params.set("signal", values.signalState);
  if (values.quickFilter !== "all") params.set("score", values.quickFilter);
  if (values.reviewLens !== "all") params.set("lens", values.reviewLens);
  if (values.groupKey) params.set("group", values.groupKey);
  if (values.patternName) params.set("pattern", values.patternName);
  if (values.sortBy !== "total_score") params.set("sort", values.sortBy);
  const queryString = params.toString();
  return queryString ? `/scanner?${queryString}` : "/scanner";
}

function countByState(rows: PublicSignalRow[], state: string) {
  return rows.filter((row) => row.signal_state === state).length;
}

function average(values: Array<number | null | undefined>) {
  const numbers = values.filter((value): value is number => typeof value === "number" && Number.isFinite(value));
  if (!numbers.length) return null;
  return numbers.reduce((sum, value) => sum + value, 0) / numbers.length;
}

export function ScannerPage() {
  const [searchParams] = useSearchParams();
  const [query, setQuery] = useState(() => searchParams.get("q") || "");
  const [signalState, setSignalState] = useState(() => readSignalState(searchParams.get("signal")));
  const [quickFilter, setQuickFilter] = useState<QuickFilterKey>(() => readQuickFilter(searchParams.get("score")));
  const [reviewLens, setReviewLens] = useState<ReviewLensKey>(() => readReviewLens(searchParams.get("lens")));
  const [groupKey, setGroupKey] = useState(() => readGroupKey(searchParams.get("group")));
  const [patternName, setPatternName] = useState(() => searchParams.get("pattern") || "");
  const [sortBy, setSortBy] = useState(() => readSortBy(searchParams.get("sort")));
  const deferredQuery = useDeferredValue(query.trim().toLowerCase());

  const snapshotQuery = useQuery({
    queryKey: ["public", "scanner", "snapshot"],
    queryFn: fetchScannerSnapshot,
  });

  const rows = snapshotQuery.data?.rows ?? [];
  const snapshotMeta = snapshotQuery.data?.snapshot;
  const filters = snapshotQuery.data?.filters;
  const scannedAt = snapshotMeta?.scanned_at ?? rows.find((row) => row.scanned_at)?.scanned_at ?? null;
  const quickFilterMatcher = QUICK_FILTERS.find((item) => item.value === quickFilter)?.matches ?? QUICK_FILTERS[0].matches;
  const reviewLensConfig = REVIEW_LENSES.find((item) => item.value === reviewLens) ?? REVIEW_LENSES[0];

  const filteredRows = useMemo(() => {
    const sortAccessor = SORT_ACCESSORS[sortBy] ?? SORT_ACCESSORS.total_score;
    return [...rows]
      .filter((row) => {
        if (signalState !== "all" && row.signal_state !== signalState) return false;
        if (!quickFilterMatcher(row)) return false;
        if (!reviewLensConfig.matches(row)) return false;
        if (groupKey && (row.group_key || "") !== groupKey) return false;
        if (patternName && (row.pattern_name || "") !== patternName) return false;
        if (!deferredQuery) return true;
        const haystack = `${row.code} ${row.name} ${row.group_key || ""} ${row.pattern_name || ""}`.toLowerCase();
        return haystack.includes(deferredQuery);
      })
      .sort((left, right) => {
        const delta = sortAccessor(right) - sortAccessor(left);
        if (Number.isFinite(delta) && delta !== 0) return delta;
        return left.code.localeCompare(right.code);
      });
  }, [deferredQuery, groupKey, patternName, quickFilterMatcher, reviewLensConfig, rows, signalState, sortBy]);

  const groupPulseRows = useMemo(
    () =>
      rows.filter((row) => {
        if (signalState !== "all" && row.signal_state !== signalState) return false;
        if (!quickFilterMatcher(row)) return false;
        if (!reviewLensConfig.matches(row)) return false;
        if (patternName && (row.pattern_name || "") !== patternName) return false;
        if (!deferredQuery) return true;
        const haystack = `${row.code} ${row.name} ${row.group_key || ""} ${row.pattern_name || ""}`.toLowerCase();
        return haystack.includes(deferredQuery);
      }),
    [deferredQuery, patternName, quickFilterMatcher, reviewLensConfig, rows, signalState],
  );

  const groupPulses = useMemo(() => {
    const groups = new Map<string, PublicSignalRow[]>();
    groupPulseRows.forEach((row) => {
      const key = row.group_key || "Ungrouped";
      const groupRows = groups.get(key) || [];
      groupRows.push(row);
      groups.set(key, groupRows);
    });
    return Array.from(groups.entries())
      .map(([key, groupRows]) => {
        const sorted = [...groupRows].sort((left, right) => (right.total_score ?? -Infinity) - (left.total_score ?? -Infinity));
        return {
          groupKey: key,
          count: groupRows.length,
          bullishCount: countByState(groupRows, "BULLISH_CANDIDATE"),
          avgScore: average(groupRows.map((row) => row.total_score)),
          avgRs: average(groupRows.map((row) => row.rs_score)),
          leader: sorted[0] ?? null,
        };
      })
      .sort((left, right) => {
        const scoreDelta = (right.avgScore ?? -Infinity) - (left.avgScore ?? -Infinity);
        if (scoreDelta !== 0) return scoreDelta;
        return right.count - left.count;
      })
      .slice(0, 6);
  }, [groupPulseRows]);

  const setupPulseRows = useMemo(
    () =>
      rows.filter((row) => {
        if (signalState !== "all" && row.signal_state !== signalState) return false;
        if (!quickFilterMatcher(row)) return false;
        if (!reviewLensConfig.matches(row)) return false;
        if (groupKey && (row.group_key || "") !== groupKey) return false;
        if (!deferredQuery) return true;
        const haystack = `${row.code} ${row.name} ${row.group_key || ""} ${row.pattern_name || ""}`.toLowerCase();
        return haystack.includes(deferredQuery);
      }),
    [deferredQuery, groupKey, quickFilterMatcher, reviewLensConfig, rows, signalState],
  );

  const setupPulses = useMemo(() => {
    const patterns = new Map<string, PublicSignalRow[]>();
    setupPulseRows.forEach((row) => {
      const key = row.pattern_name;
      if (!key) return;
      const patternRows = patterns.get(key) || [];
      patternRows.push(row);
      patterns.set(key, patternRows);
    });
    return Array.from(patterns.entries())
      .map(([key, patternRows]) => {
        const sorted = [...patternRows].sort((left, right) => (right.pattern_score ?? -Infinity) - (left.pattern_score ?? -Infinity));
        return {
          patternName: key,
          count: patternRows.length,
          bullishCount: countByState(patternRows, "BULLISH_CANDIDATE"),
          avgScore: average(patternRows.map((row) => row.total_score)),
          avgQuality: average(patternRows.map((row) => row.quality_score)),
          leader: sorted[0] ?? null,
        };
      })
      .sort((left, right) => {
        const scoreDelta = (right.avgScore ?? -Infinity) - (left.avgScore ?? -Infinity);
        if (scoreDelta !== 0) return scoreDelta;
        return right.count - left.count;
      })
      .slice(0, 6);
  }, [setupPulseRows]);

  const signalStates = filters?.signal_states ?? ["BULLISH_CANDIDATE", "BEARISH_WATCH", "BREAKDOWN", "NEUTRAL"];
  const sortOptions = filters?.sort_options ?? [{ value: "total_score", label: "Total score" }];
  const activeFilterCount = [signalState !== "all", quickFilter !== "all", reviewLens !== "all", Boolean(groupKey), Boolean(patternName), Boolean(deferredQuery)].filter(Boolean).length;
  const currentViewHref = buildScannerViewHref({ query, signalState, quickFilter, reviewLens, groupKey, patternName, sortBy });
  const staleLabel = snapshotMeta?.snapshot_is_stale ? "Stale snapshot" : "Snapshot ready";
  const visibleRows = filteredRows.slice(0, FREE_PREVIEW_LIMITS.scannerRows);
  const hiddenRowCount = Math.max(filteredRows.length - visibleRows.length, 0);
  const strongestRow = filteredRows[0] ?? rows[0] ?? null;
  const signalTabs = [
    { value: "all", label: "All", count: rows.length },
    ...signalStates.map((state) => ({ value: state, label: SIGNAL_LABELS[state] || state, count: countByState(rows, state) })),
  ];
  const quickFilterTabs = QUICK_FILTERS.map((item) => ({
    value: item.value,
    label: item.label,
    count: rows.filter(item.matches).length,
  }));
  const reviewLensTabs = REVIEW_LENSES.map((item) => ({
    value: item.value,
    label: item.label,
    hint: item.hint,
    count: rows.filter(item.matches).length,
  }));
  const activeFilterChips = [
    signalState !== "all" ? { key: "signal", label: `Signal: ${SIGNAL_LABELS[signalState] || signalState}`, clear: () => setSignalState("all") } : null,
    quickFilter !== "all" ? { key: "quick", label: `Score: ${QUICK_FILTERS.find((item) => item.value === quickFilter)?.label || quickFilter}`, clear: () => setQuickFilter("all") } : null,
    reviewLens !== "all" ? { key: "lens", label: `Lens: ${reviewLensConfig.label}`, clear: () => setReviewLens("all") } : null,
    groupKey ? { key: "group", label: `Group: ${groupKey}`, clear: () => setGroupKey("") } : null,
    patternName ? { key: "pattern", label: `Pattern: ${patternName}`, clear: () => setPatternName("") } : null,
    deferredQuery ? { key: "query", label: `Search: ${query.trim()}`, clear: () => setQuery("") } : null,
  ].filter(Boolean) as Array<{ key: string; label: string; clear: () => void }>;
  const clearAllFilters = () => {
    setSignalState("all");
    setQuickFilter("all");
    setReviewLens("all");
    setGroupKey("");
    setPatternName("");
    setQuery("");
  };

  return (
    <div className="page-grid">
      <section className="page-intro">
        <div>
          <p className="eyebrow">Recommendation Search</p>
          <h2>Scan the market, keep the browser fast, and pay only for deeper depth</h2>
          <p className="page-copy">The public preview keeps search and signal-state review open. Pro unlocks more rows, deeper filters, and fuller board inspection.</p>
        </div>
        <div className="hero-stats" aria-label="Scanner summary">
          <div>
            <span>Universe</span>
            <strong>{formatInteger(snapshotMeta?.universe_total ?? rows.length)}</strong>
          </div>
          <div>
            <span>Rows</span>
            <strong>{formatInteger(rows.length)}</strong>
          </div>
          <div>
            <span>Bullish</span>
            <strong>{formatInteger(countByState(rows, "BULLISH_CANDIDATE"))}</strong>
          </div>
          <div>
            <span>Breakdown</span>
            <strong>{formatInteger(countByState(rows, "BREAKDOWN"))}</strong>
          </div>
        </div>
      </section>

      <Panel
        title="Recommendation screener"
        subtitle={scannedAt ? `Snapshot ${formatDateTime(scannedAt)}` : "Waiting for public snapshot"}
        actions={<StatusBadge tone={snapshotMeta?.snapshot_is_stale ? "warning" : "info"}>{staleLabel}</StatusBadge>}
      >
        <section className="operator-compare-strip" aria-label="Review queue">
          <div>
            <p className="eyebrow">Review queue</p>
            <strong>{strongestRow ? `${strongestRow.name || strongestRow.code} leads the current view` : "No active leader"}</strong>
            <span>{strongestRow ? `${strongestRow.code} - score ${formatNumber(strongestRow.total_score, 1)}` : "Change filters to build a public review queue."}</span>
          </div>
          <div>
            <p className="eyebrow">Preview depth</p>
            <strong>{`${formatInteger(visibleRows.length)} / ${formatInteger(filteredRows.length)}`}</strong>
            <span>{hiddenRowCount ? `${formatInteger(hiddenRowCount)} rows remain behind preview depth` : "All matching preview rows are visible."}</span>
          </div>
          <div>
            <p className="eyebrow">Boundary</p>
            <strong>Read-only</strong>
            <span>No account, order, or broker-session controls.</span>
          </div>
        </section>

        <div className="segmented-row" aria-label="Signal state tabs">
          {signalTabs.map((tab) => (
            <button
              key={tab.value}
              type="button"
              className={signalState === tab.value ? "is-active" : ""}
              onClick={() => setSignalState(tab.value)}
            >
              <span>{tab.label}</span>
              <strong>{formatInteger(tab.count)}</strong>
            </button>
          ))}
        </div>

        <div className="segmented-row segmented-row-secondary" aria-label="Quick score filters">
          {quickFilterTabs.map((tab) => (
            <button
              key={tab.value}
              type="button"
              className={quickFilter === tab.value ? "is-active" : ""}
              onClick={() => setQuickFilter(tab.value)}
            >
              <span>{tab.label}</span>
              <strong>{formatInteger(tab.count)}</strong>
            </button>
          ))}
        </div>

        <div className="segmented-row segmented-row-tertiary" aria-label="Review lens">
          {reviewLensTabs.map((tab) => (
            <button
              key={tab.value}
              type="button"
              className={reviewLens === tab.value ? "is-active" : ""}
              onClick={() => setReviewLens(tab.value)}
            >
              <span>{tab.label}</span>
              <strong>{formatInteger(tab.count)}</strong>
              <em>{tab.hint}</em>
            </button>
          ))}
        </div>

        <section className="group-pulse" aria-label="Group pulse">
          <div className="group-pulse-header">
            <div>
              <p className="eyebrow">Group pulse</p>
              <strong>{groupPulses.length ? "Current-view group leaders" : "No group pulse in this view"}</strong>
            </div>
            <span>{groupKey ? `Focused ${groupKey}` : "Click a group to filter the board"}</span>
          </div>
          {groupPulses.length ? (
            <div className="group-pulse-list">
              {groupPulses.map((pulse) => (
                <button
                  key={pulse.groupKey}
                  type="button"
                  className={groupKey === pulse.groupKey ? "is-active" : ""}
                  onClick={() => setGroupKey(pulse.groupKey === "Ungrouped" ? "" : pulse.groupKey)}
                >
                  <strong>{pulse.groupKey}</strong>
                  <span>{`${formatInteger(pulse.count)} rows - bullish ${formatInteger(pulse.bullishCount)}`}</span>
                  <span>{`Avg ${formatNumber(pulse.avgScore, 1)} / RS ${formatNumber(pulse.avgRs, 1)}`}</span>
                  <span>{pulse.leader ? `Leader ${pulse.leader.name || pulse.leader.code}` : "No leader"}</span>
                </button>
              ))}
            </div>
          ) : (
            <div className="group-pulse-empty">No grouped rows match the current public filters.</div>
          )}
        </section>

        <section className="group-pulse" aria-label="Setup pulse">
          <div className="group-pulse-header">
            <div>
              <p className="eyebrow">Setup pulse</p>
              <strong>{setupPulses.length ? "Current-view setup leaders" : "No setup pulse in this view"}</strong>
            </div>
            <span>{patternName ? `Focused ${patternName}` : "Click a setup to filter the board"}</span>
          </div>
          {setupPulses.length ? (
            <div className="group-pulse-list">
              {setupPulses.map((pulse) => (
                <button
                  key={pulse.patternName}
                  type="button"
                  className={patternName === pulse.patternName ? "is-active" : ""}
                  onClick={() => setPatternName(patternName === pulse.patternName ? "" : pulse.patternName)}
                >
                  <strong>{pulse.patternName}</strong>
                  <span>{`${formatInteger(pulse.count)} rows - bullish ${formatInteger(pulse.bullishCount)}`}</span>
                  <span>{`Avg ${formatNumber(pulse.avgScore, 1)} / Quality ${formatNumber(pulse.avgQuality, 1)}`}</span>
                  <span>{pulse.leader ? `Leader ${pulse.leader.name || pulse.leader.code}` : "No leader"}</span>
                </button>
              ))}
            </div>
          ) : (
            <div className="group-pulse-empty">No setup rows match the current public filters.</div>
          )}
        </section>

        <div className="toolbar-grid">
          <label className="field-block">
            <span>Search</span>
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Code, name, group, pattern"
              aria-label="Search public signals"
            />
          </label>
          <label className="field-block">
            <span>Signal</span>
            <select value={signalState} onChange={(event) => setSignalState(event.target.value)}>
              <option value="all">All states</option>
              {signalStates.map((state) => (
                <option key={state} value={state}>
                  {state}
                </option>
              ))}
            </select>
          </label>
          <label className="field-block">
            <span>Group</span>
            <select value={groupKey} onChange={(event) => setGroupKey(event.target.value)}>
              <option value="">All groups</option>
              {(filters?.group_keys ?? []).map((group) => (
                <option key={group} value={group}>
                  {group}
                </option>
              ))}
            </select>
          </label>
          <label className="field-block">
            <span>Pattern</span>
            <select value={patternName} onChange={(event) => setPatternName(event.target.value)}>
              <option value="">All patterns</option>
              {(filters?.pattern_names ?? []).map((pattern) => (
                <option key={pattern} value={pattern}>
                  {pattern}
                </option>
              ))}
            </select>
          </label>
          <label className="field-block">
            <span>Sort</span>
            <select value={sortBy} onChange={(event) => setSortBy(event.target.value)}>
              {sortOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
        </div>

        {activeFilterChips.length ? (
          <div className="filter-chip-row" aria-label="Active filters">
            {activeFilterChips.map((chip) => (
              <button key={chip.key} type="button" onClick={chip.clear}>
                {chip.label}
              </button>
            ))}
            <button type="button" className="clear-chip" onClick={clearAllFilters}>
              Clear all
            </button>
          </div>
        ) : null}

        <div className="share-view-strip" aria-label="Share scanner view">
          <div>
            <span>Share view</span>
            <strong>{activeFilterCount ? `${formatInteger(activeFilterCount)} active filters` : "Base scanner"}</strong>
          </div>
          <input readOnly value={currentViewHref} aria-label="Current scanner view link" />
          <Link to={currentViewHref}>Open link</Link>
        </div>

        <div className="subrail">
          <span>{`Visible ${formatInteger(visibleRows.length)} of ${formatInteger(filteredRows.length)}`}</span>
          <span>{`Active filters ${formatInteger(activeFilterCount)}`}</span>
          <span>{`Free preview ${formatInteger(FREE_PREVIEW_LIMITS.scannerRows)} rows`}</span>
          <span>{`Updated ${formatDateTime(snapshotMeta?.snapshot_updated_at ?? scannedAt)}`}</span>
          {snapshotMeta?.snapshot_stale_delta_minutes ? (
            <span>{`Stale ${formatInteger(snapshotMeta.snapshot_stale_delta_minutes)}m`}</span>
          ) : null}
        </div>

        <ScannerPublicOverview
          rows={visibleRows}
          contextLabel={snapshotQuery.isLoading ? "Loading public snapshot" : "Public read-only snapshot"}
          topHrefBuilder={(row) => `/stocks/${row.code}`}
          renderCodeCell={(row) => <Link to={`/stocks/${row.code}`}>{row.code}</Link>}
          renderNameCell={(row) => (
            <div className="cell-stack">
              <Link to={`/stocks/${row.code}`}>{row.name || row.code}</Link>
              <span className="cell-subtle">{row.group_key || "Ungrouped"}</span>
            </div>
          )}
          renderTotalCell={(row) => (
            <div className="cell-stack">
              <strong className="table-emphasis">{formatNumber(row.total_score, 1)}</strong>
              <span className="cell-subtle">{`RS ${formatNumber(row.rs_score, 1)} / Quality ${formatNumber(row.quality_score, 1)}`}</span>
            </div>
          )}
          renderPatternCell={(row) => (
            <div className="cell-stack">
              <strong>{row.pattern_name || "NONE"}</strong>
              <span className="cell-subtle">{`Pattern ${formatNumber(row.pattern_score, 1)} / Gap20 ${formatNumber(row.gap20, 2)}`}</span>
            </div>
          )}
          emptyTitle={snapshotQuery.isLoading ? "Loading public signal rows" : "No public signals found"}
          emptyDescription="This public screen exposes ranked read-only rows only."
        />
        <PreviewLimitBanner visibleCount={visibleRows.length} totalCount={filteredRows.length} label="Scanner preview limit" />
        <LockedFeaturePanel
          title="More board control opens with Pro"
          description="The public preview is meant for quick inspection. Pro is where the deeper review workflow lives."
          features={[
            "Numeric and comparison filters",
            "Full ranked board beyond the preview cap",
            "Deeper sort-and-review workflow",
          ]}
        />
        <UpgradePrompt
          compact={hiddenRowCount <= 0}
          title="Unlock the full scanner board"
          description="Keep the preview for fast browsing, then move to Pro when you want broader row access and more filtering control."
          bullets={["Full board visibility", "Advanced filters", "Saved review flow"]}
        />
      </Panel>
    </div>
  );
}
