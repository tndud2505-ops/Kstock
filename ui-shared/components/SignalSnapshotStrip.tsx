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

function labelForState(state: string) {
  const labels: Record<string, string> = {
    BULLISH_CANDIDATE: "상승 흐름",
    BEARISH_WATCH: "약세 주의",
    BREAKDOWN: "이탈",
    NEUTRAL: "중립",
  };
  return labels[state] || state;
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
        <span>{`업데이트 ${formatDateTime(scannedAt)}`}</span>
        <span>{`결과 ${formatInteger(normalizedRows.length)}`}</span>
        <span>{`상승 흐름 ${formatInteger(countByState(normalizedRows, "BULLISH_CANDIDATE"))}`}</span>
        <span>{`중립 ${formatInteger(countByState(normalizedRows, "NEUTRAL"))}`}</span>
        <span>{`약세 주의 ${formatInteger(countByState(normalizedRows, "BEARISH_WATCH"))}`}</span>
        <span>{`이탈 ${formatInteger(countByState(normalizedRows, "BREAKDOWN"))}`}</span>
      </div>
      <div className="shared-summary-line">
        {topRow ? (
          <>
            <StatusBadge tone={toneForState(topRow.signal_state)}>{labelForState(topRow.signal_state)}</StatusBadge>
            {topHrefBuilder ? (
              <a href={topHrefBuilder(topRow)}>{`${topRow.code} ${topRow.name}`}</a>
            ) : (
              <strong>{`${topRow.code} ${topRow.name}`}</strong>
            )}
            <span>{`점수 ${formatNumber(topRow.total_score, 1)}`}</span>
            <span>{topRow.pattern_name || "없음"}</span>
          </>
        ) : (
          <>
            <StatusBadge tone="muted">없음</StatusBadge>
            <span>표시할 종목이 없습니다.</span>
          </>
        )}
      </div>
    </section>
  );
}
