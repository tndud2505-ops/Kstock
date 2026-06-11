import { normalizePublicSignalRows } from "../adapters/publicReadModels";
import type { PublicSignalRow } from "../types/publicSignals";
import { formatDateTime, formatInteger, formatNumber } from "../utils/formatters";
import { StatusBadge } from "./StatusBadge";

function countByState(rows: PublicSignalRow[], state: string) {
  return rows.filter((row) => row.signal_state === state).length;
}

function toneForState(state: string): "positive" | "warning" | "danger" | "muted" | "info" {
  if (state === "BULLISH_CANDIDATE") return "positive";
  if (state === "BREAKDOWN") return "danger";
  if (state === "BEARISH_WATCH") return "warning";
  return "muted";
}

export function SignalSnapshotStrip({
  rows,
  contextLabel,
  topHrefBuilder,
}: {
  rows: Array<Partial<PublicSignalRow> & Pick<PublicSignalRow, "code" | "name" | "signal_state">>;
  contextLabel: string;
  topHrefBuilder?: (row: PublicSignalRow) => string;
}) {
  const normalizedRows = normalizePublicSignalRows(rows);
  const topRow =
    [...normalizedRows].sort((left, right) => {
      const leftScore = left.total_score ?? Number.NEGATIVE_INFINITY;
      const rightScore = right.total_score ?? Number.NEGATIVE_INFINITY;
      return rightScore - leftScore;
    })[0] || null;
  const scannedAt = normalizedRows.find((row) => row.scanned_at)?.scanned_at ?? null;

  return (
    <section className="shared-summary-strip">
      <div className="shared-summary-line">
        <StatusBadge tone="info">{contextLabel}</StatusBadge>
        <span>{`Snapshot ${formatDateTime(scannedAt)}`}</span>
        <span>{`Rows ${formatInteger(normalizedRows.length)}`}</span>
        <span>{`Bullish ${formatInteger(countByState(normalizedRows, "BULLISH_CANDIDATE"))}`}</span>
        <span>{`Neutral ${formatInteger(countByState(normalizedRows, "NEUTRAL"))}`}</span>
        <span>{`Bearish ${formatInteger(countByState(normalizedRows, "BEARISH_WATCH"))}`}</span>
        <span>{`Breakdown ${formatInteger(countByState(normalizedRows, "BREAKDOWN"))}`}</span>
      </div>
      <div className="shared-summary-line">
        {topRow ? (
          <>
            <StatusBadge tone={toneForState(topRow.signal_state)}>{topRow.signal_state}</StatusBadge>
            {topHrefBuilder ? (
              <a href={topHrefBuilder(topRow)}>{`${topRow.code} ${topRow.name}`}</a>
            ) : (
              <strong>{`${topRow.code} ${topRow.name}`}</strong>
            )}
            <span>{`Top score ${formatNumber(topRow.total_score, 1)}`}</span>
            <span>{topRow.pattern_name || "NONE"}</span>
          </>
        ) : (
          <>
            <StatusBadge tone="muted">EMPTY</StatusBadge>
            <span>No read-only rows yet.</span>
          </>
        )}
      </div>
    </section>
  );
}
