import { normalizePublicSignalRows } from "../adapters/publicReadModels";
import type { PublicSignalRow, PublicSnapshotMeta } from "../types/publicSignals";
import { formatDateTime, formatInteger, formatNumber } from "../utils/formatters";
import { formatPublicChartCondition } from "../utils/publicLabels";
import { StatusBadge } from "./StatusBadge";

const SCANNER_DELAY_AFTER_MS = 72 * 60 * 60 * 1000;

function isOlderThan(value: string | null | undefined, maxAgeMs: number) {
  if (!value) return false;
  const timestamp = new Date(value).getTime();
  return Number.isFinite(timestamp) && Date.now() - timestamp > maxAgeMs;
}

function countByState(rows: PublicSignalRow[], state: string) {
  return rows.filter((row) => row.signal_state === state).length;
}

function toneForState(state: string): "positive" | "warning" | "danger" | "muted" | "info" {
  if (state === "BULLISH_CANDIDATE" || state === "BREAKDOWN" || state === "BEARISH_WATCH") return "info";
  return "muted";
}

function labelForState(state: string) {
  const labels: Record<string, string> = {
    BULLISH_CANDIDATE: "상승 후보",
    NEUTRAL: "중립",
    BEARISH_WATCH: "하락 주의",
    BREAKDOWN: "이탈 주의",
  };
  return labels[state] || state.replace(/_/g, " ");
}

function labelForPattern(pattern: string | null | undefined) {
  return pattern ? formatPublicChartCondition(pattern) || pattern.replace(/_/g, " ") : null;
}

export function SignalSnapshotStrip({
  rows,
  snapshotMeta,
  contextLabel,
  topHrefBuilder,
}: {
  rows: Array<Partial<PublicSignalRow> & Pick<PublicSignalRow, "code" | "name" | "signal_state">>;
  snapshotMeta?: PublicSnapshotMeta | null;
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
  const scannedAt = snapshotMeta?.scanned_at ?? normalizedRows.find((row) => row.scanned_at)?.scanned_at ?? null;
  const snapshotUpdatedAt = snapshotMeta?.snapshot_updated_at ?? null;
  const scanIsStale = Boolean(snapshotMeta?.snapshot_is_stale) || isOlderThan(scannedAt, SCANNER_DELAY_AFTER_MS);
  const topPattern = labelForPattern(topRow?.primary_chart_state || topRow?.pattern_name);

  return (
    <section className="shared-summary-strip">
      <div className="shared-summary-line">
        <StatusBadge tone="info">{contextLabel}</StatusBadge>
        {scannedAt ? <span>{`스캔 기준 ${formatDateTime(scannedAt)}`}</span> : null}
        {snapshotUpdatedAt ? <span>{`사이트 반영 ${formatDateTime(snapshotUpdatedAt)}`}</span> : null}
        {scanIsStale ? <StatusBadge tone="warning">지연 데이터</StatusBadge> : null}
        <span>갱신 기준 72시간</span>
        <span>{`종목 ${formatInteger(normalizedRows.length)}`}</span>
        <span>{`상승 후보 ${formatInteger(countByState(normalizedRows, "BULLISH_CANDIDATE"))}`}</span>
        <span>{`중립 ${formatInteger(countByState(normalizedRows, "NEUTRAL"))}`}</span>
        <span>{`하락 주의 ${formatInteger(countByState(normalizedRows, "BEARISH_WATCH"))}`}</span>
        <span>{`이탈 주의 ${formatInteger(countByState(normalizedRows, "BREAKDOWN"))}`}</span>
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
            {typeof topRow.total_score === "number" && Number.isFinite(topRow.total_score) ? <span>{`기본 점수 ${formatNumber(topRow.total_score, 1)}`}</span> : null}
            {topPattern ? <span>{`차트 상태 ${topPattern}`}</span> : null}
          </>
        ) : (
          <>
            <StatusBadge tone="muted">비어 있음</StatusBadge>
            <span>아직 표시할 검색 결과가 없습니다.</span>
          </>
        )}
      </div>
    </section>
  );
}
