import { normalizePublicSignalRows } from "../adapters/publicReadModels";
import type { PublicSignalRow, PublicSnapshotMeta } from "../types/publicSignals";
import { formatInteger } from "../utils/formatters";

export function SignalSnapshotStrip({
  rows,
  snapshotMeta,
}: {
  rows: Array<Partial<PublicSignalRow> & Pick<PublicSignalRow, "code" | "name" | "signal_state">>;
  snapshotMeta?: PublicSnapshotMeta | null;
}) {
  const normalizedRows = normalizePublicSignalRows(rows);
  const scanIsStale = Boolean(snapshotMeta?.snapshot_is_stale);

  return (
    <p className="scanner-result-meta">
      <span>
        <strong>검색 결과</strong>{" "}
        {`${formatInteger(normalizedRows.length)}종목`}
      </span>
      {scanIsStale ? <span className="scanner-result-meta-status">지연 데이터</span> : null}
    </p>
  );
}
