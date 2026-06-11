import { useDeferredValue, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { fetchScannerSnapshot } from "../api/signalsApi";
import { Panel } from "@shared/components/Panel";
import { ScannerPublicOverview } from "@shared/components/ScannerPublicOverview";
import { StatusBadge } from "@shared/components/StatusBadge";
import type { PublicSignalRow } from "@shared/types/publicSignals";
import { formatDateTime, formatInteger } from "@shared/utils/formatters";

const SORT_ACCESSORS: Record<string, (row: PublicSignalRow) => number> = {
  total_score: (row) => row.total_score ?? Number.NEGATIVE_INFINITY,
  bullish_score: (row) => row.bullish_score ?? Number.NEGATIVE_INFINITY,
  bearish_score: (row) => row.bearish_score ?? Number.NEGATIVE_INFINITY,
  breakdown_score: (row) => row.breakdown_score ?? Number.NEGATIVE_INFINITY,
  rs_score: (row) => row.rs_score ?? Number.NEGATIVE_INFINITY,
  pattern_score: (row) => row.pattern_score ?? Number.NEGATIVE_INFINITY,
  gap20: (row) => row.gap20 ?? Number.NEGATIVE_INFINITY,
};

function countByState(rows: PublicSignalRow[], state: string) {
  return rows.filter((row) => row.signal_state === state).length;
}

export function ScannerPage() {
  const [query, setQuery] = useState("");
  const [signalState, setSignalState] = useState("all");
  const [groupKey, setGroupKey] = useState("");
  const [patternName, setPatternName] = useState("");
  const [sortBy, setSortBy] = useState("total_score");
  const deferredQuery = useDeferredValue(query.trim().toLowerCase());

  const snapshotQuery = useQuery({
    queryKey: ["public", "scanner", "snapshot"],
    queryFn: fetchScannerSnapshot,
  });

  const rows = snapshotQuery.data?.rows ?? [];
  const snapshotMeta = snapshotQuery.data?.snapshot;
  const filters = snapshotQuery.data?.filters;
  const scannedAt = snapshotMeta?.scanned_at ?? rows.find((row) => row.scanned_at)?.scanned_at ?? null;

  const filteredRows = useMemo(() => {
    const sortAccessor = SORT_ACCESSORS[sortBy] ?? SORT_ACCESSORS.total_score;
    return [...rows]
      .filter((row) => {
        if (signalState !== "all" && row.signal_state !== signalState) return false;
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
  }, [deferredQuery, groupKey, patternName, rows, signalState, sortBy]);

  const signalStates = filters?.signal_states ?? ["BULLISH_CANDIDATE", "BEARISH_WATCH", "BREAKDOWN", "NEUTRAL"];
  const sortOptions = filters?.sort_options ?? [{ value: "total_score", label: "Total score" }];
  const activeFilterCount = [signalState !== "all", Boolean(groupKey), Boolean(patternName), Boolean(deferredQuery)].filter(Boolean).length;
  const staleLabel = snapshotMeta?.snapshot_is_stale ? "Stale snapshot" : "Snapshot ready";

  return (
    <div className="page-grid">
      <section className="page-intro">
        <div>
          <p className="eyebrow">Public scanner</p>
          <h2>Ranked snapshot explorer</h2>
          <p className="page-copy">Precomputed read-only rows. Search, filter, and sort stay in the browser.</p>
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

        <div className="subrail">
          <span>{`Visible ${formatInteger(filteredRows.length)}`}</span>
          <span>{`Active filters ${formatInteger(activeFilterCount)}`}</span>
          <span>{`Updated ${formatDateTime(snapshotMeta?.snapshot_updated_at ?? scannedAt)}`}</span>
          {snapshotMeta?.snapshot_stale_delta_minutes ? (
            <span>{`Stale ${formatInteger(snapshotMeta.snapshot_stale_delta_minutes)}m`}</span>
          ) : null}
        </div>

        <ScannerPublicOverview
          rows={filteredRows}
          contextLabel={snapshotQuery.isLoading ? "Loading public snapshot" : "Public read-only snapshot"}
          topHrefBuilder={(row) => `/stocks/${row.code}`}
          renderCodeCell={(row) => <Link to={`/stocks/${row.code}`}>{row.code}</Link>}
          emptyTitle={snapshotQuery.isLoading ? "Loading public signal rows" : "No public signals found"}
          emptyDescription="This public screen exposes ranked read-only rows only."
        />
      </Panel>
    </div>
  );
}
