import type { CSSProperties, PointerEvent as ReactPointerEvent, ReactNode } from "react";
import { normalizePublicSignalRows } from "../adapters/publicReadModels";
import type { PublicSignalRow } from "../types/publicSignals";
import { formatNumber } from "../utils/formatters";
import { ScoreBar } from "./ScoreBar";
import { StatusBadge } from "./StatusBadge";

type SignalRowLike = Partial<PublicSignalRow> & Pick<PublicSignalRow, "code" | "name" | "signal_state">;

type ScannerTableLabels = {
  code: string;
  name: string;
  state: string;
  total: string;
  pattern: string;
};

type TrailingColumn<T extends SignalRowLike> = {
  header: ReactNode;
  dataLabel: string;
  renderCell: (row: T, normalized: PublicSignalRow) => ReactNode;
  headerStyle?: CSSProperties;
  cellStyle?: CSSProperties;
};

const DEFAULT_LABELS: ScannerTableLabels = {
  code: "코드",
  name: "종목",
  state: "상태",
  total: "필터값",
  pattern: "대표 차트 상태",
};

function toneForSignalState(state: string): "positive" | "warning" | "danger" | "muted" | "info" {
  if (state === "BULLISH_CANDIDATE" || state === "BREAKDOWN" || state === "BEARISH_WATCH") return "info";
  return "muted";
}

function labelForSignalState(state: string) {
  const labels: Record<string, string> = {
    BULLISH_CANDIDATE: "비교값 높음",
    BEARISH_WATCH: "비교값 낮음",
    BREAKDOWN: "범위 밖",
    NEUTRAL: "중립",
  };
  return labels[state] || state;
}

export function ScannerResultsTable<T extends SignalRowLike>({
  rows,
  labels = DEFAULT_LABELS,
  showCodeColumn = true,
  showMobileList = true,
  showStateColumn = true,
  tableClassName = "data-table",
  tableShellClassName = "",
  tableStyle,
  onNameColumnResizeStart,
  renderTotalHeader,
  renderPatternHeader,
  renderCodeCell,
  renderNameCell,
  renderStateCell,
  renderTotalCell,
  renderPatternCell,
  renderMobileSummary,
  renderMobileBadge,
  renderMobilePrimaryMetric,
  mobilePrimaryLabel,
  renderMobileSecondaryMetric,
  mobileSecondaryLabel,
  showMobileSecondaryMetric,
  renderMobileExplanation,
  renderMobileDetailHref,
  renderMobileDetailLink,
  renderMobileTitleLink,
  mobileVariant = "standard",
  mobileRankOffset = 0,
  trailingColumns = [],
}: {
  rows: T[];
  labels?: ScannerTableLabels;
  showCodeColumn?: boolean;
  showMobileList?: boolean;
  showStateColumn?: boolean;
  tableClassName?: string;
  tableShellClassName?: string;
  tableStyle?: CSSProperties;
  onNameColumnResizeStart?: (event: ReactPointerEvent<HTMLButtonElement>) => void;
  renderTotalHeader?: ReactNode;
  renderPatternHeader?: ReactNode;
  renderCodeCell?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderNameCell?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderStateCell?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderTotalCell?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderPatternCell?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderMobileSummary?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderMobileBadge?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderMobilePrimaryMetric?: (row: T, normalized: PublicSignalRow) => ReactNode;
  mobilePrimaryLabel?: ReactNode;
  renderMobileSecondaryMetric?: (row: T, normalized: PublicSignalRow) => ReactNode;
  mobileSecondaryLabel?: ReactNode;
  showMobileSecondaryMetric?: boolean;
  renderMobileExplanation?: (row: T, normalized: PublicSignalRow) => ReactNode;
  renderMobileDetailHref?: (row: T, normalized: PublicSignalRow) => string;
  renderMobileDetailLink?: (href: string, row: T, normalized: PublicSignalRow) => ReactNode;
  renderMobileTitleLink?: (href: string, row: T, normalized: PublicSignalRow, children: ReactNode) => ReactNode;
  mobileVariant?: "standard" | "decision";
  mobileRankOffset?: number;
  trailingColumns?: Array<TrailingColumn<T>>;
}) {
  const normalizedRows = normalizePublicSignalRows(rows);
  const shellClassName = ["table-shell", tableShellClassName].filter(Boolean).join(" ");

  return (
    <div className={shellClassName}>
      {showMobileList ? <div className="mobile-result-list">
        {rows.map((row, index) => {
          const normalized = normalizedRows[index];
          const detailHref = renderMobileDetailHref ? renderMobileDetailHref(row, normalized) : undefined;
          return (
            <article className={`mobile-result-row${mobileVariant === "decision" ? " is-decision" : ""}`} key={`mobile-${normalized.code}-${normalized.scanned_at || index}`}>
              {mobileVariant === "decision" ? (
                <>
                  <div className="mobile-result-decision-head">
                    <span className="mobile-result-rank">{mobileRankOffset + index + 1}</span>
                    <div className="mobile-result-title">
                      {detailHref ? (
                        renderMobileTitleLink ? renderMobileTitleLink(detailHref, row, normalized, (
                          <><strong>{normalized.name || normalized.code}</strong><span>{normalized.code}</span><i aria-hidden="true">›</i></>
                        )) : (
                          <a href={detailHref}><strong>{normalized.name || normalized.code}</strong><span>{normalized.code}</span><i aria-hidden="true">›</i></a>
                        )
                      ) : <><strong>{normalized.name || normalized.code}</strong><span>{normalized.code}</span></>}
                    </div>
                    <div className="mobile-result-decision-pattern">
                      {renderMobileSummary ? renderMobileSummary(row, normalized) : renderPatternCell ? renderPatternCell(row, normalized) : normalized.pattern_name}
                    </div>
                    <div className="mobile-result-primary">
                      <span>{mobilePrimaryLabel || labels.total}</span>
                      <strong>{renderMobilePrimaryMetric ? renderMobilePrimaryMetric(row, normalized) : formatNumber(normalized.total_score, 1)}</strong>
                    </div>
                  </div>
                  {renderMobileBadge ? <div className="mobile-result-badges">{renderMobileBadge(row, normalized)}</div> : null}
                  {showMobileSecondaryMetric !== false ? (
                    <div className="mobile-result-decision-metric">
                      <span>{mobileSecondaryLabel || "RS / 안정성"}</span>
                      <strong>{renderMobileSecondaryMetric ? renderMobileSecondaryMetric(row, normalized) : `${formatNumber(normalized.rs_score, 1)} / ${formatNumber(normalized.quality_score, 1)}`}</strong>
                    </div>
                  ) : null}
                  {renderMobileExplanation ? (
                    <details className="mobile-result-explanation">
                      <summary>점수 구성</summary>
                      <div className="mobile-result-explanation-body">{renderMobileExplanation(row, normalized)}</div>
                    </details>
                  ) : null}
                </>
              ) : (
                <>
              <div className="mobile-result-main">
                <div className="mobile-result-title">
                  <strong>{normalized.name || normalized.code}</strong>
                  <span>{normalized.code}</span>
                </div>
                {detailHref ? (
                  renderMobileDetailLink ? renderMobileDetailLink(detailHref, row, normalized) : (
                    <a className="mobile-result-action" href={detailHref}>
                      상세
                    </a>
                  )
                ) : null}
              </div>
              {renderMobileBadge ? <div className="mobile-result-badges">{renderMobileBadge(row, normalized)}</div> : null}
              <div className="mobile-result-summary">
                {renderMobileSummary ? renderMobileSummary(row, normalized) : renderPatternCell ? renderPatternCell(row, normalized) : normalized.pattern_name}
              </div>
              <div className="mobile-result-metrics">
                <div>
                  <span>{mobilePrimaryLabel || labels.total}</span>
                  <strong>{renderMobilePrimaryMetric ? renderMobilePrimaryMetric(row, normalized) : formatNumber(normalized.total_score, 1)}</strong>
                </div>
                <div>
                  <span>{mobileSecondaryLabel || "RS / 품질"}</span>
                  <strong>{renderMobileSecondaryMetric ? renderMobileSecondaryMetric(row, normalized) : `${formatNumber(normalized.rs_score, 1)} / ${formatNumber(normalized.quality_score, 1)}`}</strong>
                </div>
              </div>
              {renderMobileExplanation ? (
                <details className="mobile-result-explanation">
                  <summary>점수 상세</summary>
                  <div className="mobile-result-explanation-body">{renderMobileExplanation(row, normalized)}</div>
                </details>
              ) : null}
                </>
              )}
            </article>
          );
        })}
      </div> : null}
      <table className={tableClassName} style={tableStyle}>
        <thead>
          <tr>
            {showCodeColumn ? <th>{labels.code}</th> : null}
            <th className={onNameColumnResizeStart ? "is-resizable-column" : undefined}>
              <span className="table-header-label">{labels.name}</span>
              {onNameColumnResizeStart ? (
                <button type="button" className="column-resize-handle" aria-label="종목 컬럼 폭 조절" onPointerDown={onNameColumnResizeStart} />
              ) : null}
            </th>
            {showStateColumn ? <th>{labels.state}</th> : null}
            <th>{renderTotalHeader || labels.total}</th>
            <th>{renderPatternHeader || labels.pattern}</th>
            {trailingColumns.map((column) => (
              <th key={column.dataLabel} style={column.headerStyle}>
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => {
            const normalized = normalizedRows[index];
            return (
              <tr key={`${normalized.code}-${normalized.scanned_at || index}`}>
                {showCodeColumn ? <td data-label={labels.code}>{renderCodeCell ? renderCodeCell(row, normalized) : normalized.code}</td> : null}
                <td data-label={labels.name}>{renderNameCell ? renderNameCell(row, normalized) : normalized.name}</td>
                {showStateColumn ? (
                  <td data-label={labels.state}>
                    {renderStateCell ? (
                      renderStateCell(row, normalized)
                    ) : (
                      <StatusBadge tone={toneForSignalState(normalized.signal_state)}>{labelForSignalState(normalized.signal_state)}</StatusBadge>
                    )}
                  </td>
                ) : null}
                <td data-label={labels.total}>
                  {renderTotalCell ? (
                    renderTotalCell(row, normalized)
                  ) : (
                    <div className="cell-stack">
                      <ScoreBar value={normalized.total_score} />
                      <span className="metric-inline">{formatNumber(normalized.total_score, 1)}</span>
                    </div>
                  )}
                </td>
                <td data-label={labels.pattern}>{renderPatternCell ? renderPatternCell(row, normalized) : normalized.pattern_name}</td>
                {trailingColumns.map((column) => (
                  <td key={column.dataLabel} data-label={column.dataLabel} style={column.cellStyle}>
                    {column.renderCell(row, normalized)}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
