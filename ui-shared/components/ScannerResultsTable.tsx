import type { CSSProperties, PointerEvent as ReactPointerEvent, ReactNode } from "react";
import { normalizePublicSignalRows } from "../adapters/publicReadModels";
import type { PublicSignalRow } from "../types/publicSignals";
import { formatNumber } from "../utils/formatters";
import { ScoreBar } from "./ScoreBar";
import { StatusBadge } from "./StatusBadge";
import { ResizableTableHeader, useResizableTableColumns, type ResizableColumnSpec } from "./ResizableTableHeader";

type SignalRowLike = Partial<PublicSignalRow> & Pick<PublicSignalRow, "code" | "name" | "signal_state">;

export type ScannerTableLabels = {
  code: string;
  name: string;
  state: string;
  total: string;
  pattern: string;
};

type ScannerHeaderKey = "code" | "name" | "state" | "total" | "pattern";

type TrailingColumn<T extends SignalRowLike> = {
  header: ReactNode;
  dataLabel: string;
  help?: ReactNode;
  renderCell: (row: T, normalized: PublicSignalRow) => ReactNode;
  initialWidth?: number;
  minWidth?: number;
  maxWidth?: number;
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
  enableColumnResize = false,
  headerHelp,
  columnWidths,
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
  enableColumnResize?: boolean;
  headerHelp?: Partial<Record<ScannerHeaderKey, ReactNode>>;
  columnWidths?: Partial<Record<ScannerHeaderKey, number>>;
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
  const columnSpecs: ResizableColumnSpec[] = [
    ...(showCodeColumn ? [{ key: "code", initialWidth: columnWidths?.code ?? 86, minWidth: 68, maxWidth: 180 }] : []),
    { key: "name", initialWidth: columnWidths?.name ?? 190, minWidth: 128, maxWidth: 440 },
    ...(showStateColumn ? [{ key: "state", initialWidth: columnWidths?.state ?? 122, minWidth: 92, maxWidth: 240 }] : []),
    { key: "total", initialWidth: columnWidths?.total ?? 160, minWidth: 112, maxWidth: 320 },
    { key: "pattern", initialWidth: columnWidths?.pattern ?? 184, minWidth: 120, maxWidth: 380 },
    ...trailingColumns.map((column) => ({
      key: `trailing:${column.dataLabel}`,
      initialWidth: column.initialWidth ?? 150,
      minWidth: column.minWidth ?? 96,
      maxWidth: column.maxWidth ?? 360,
    })),
  ];
  const resizable = useResizableTableColumns(columnSpecs);
  const resolvedTableClassName = [tableClassName, enableColumnResize ? "is-resizable-data-table" : ""].filter(Boolean).join(" ");
  const resolvedTableStyle = enableColumnResize ? { ...tableStyle, ...resizable.tableStyle } : tableStyle;

  const renderHeaderCell = ({
    key,
    label,
    help,
    content,
    className,
    style,
  }: {
    key: string;
    label: string;
    help?: ReactNode;
    content: ReactNode;
    className?: string;
    style?: CSSProperties;
  }) => {
    if (!enableColumnResize) return <th className={className} style={style}>{content}</th>;
    const spec = columnSpecs.find((item) => item.key === key);
    return (
      <ResizableTableHeader
        key={key}
        columnKey={key}
        label={label}
        help={help ?? `${label} 열에 표시되는 값입니다.`}
        width={resizable.widthFor(key)}
        minWidth={spec?.minWidth}
        maxWidth={spec?.maxWidth}
        className={className}
        style={style}
        onResizeStart={(event) => resizable.startResize(key, event)}
        onResizeKeyDown={(event) => resizable.handleResizeKeyDown(key, event)}
        onResetWidth={() => resizable.resetWidth(key)}
      >
        {content}
      </ResizableTableHeader>
    );
  };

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
                    <div className="mobile-result-primary">
                      <span>{mobilePrimaryLabel || labels.total}</span>
                      <strong>{renderMobilePrimaryMetric ? renderMobilePrimaryMetric(row, normalized) : formatNumber(normalized.total_score, 1)}</strong>
                    </div>
                  </div>
                  {renderMobileBadge ? <div className="mobile-result-badges">{renderMobileBadge(row, normalized)}</div> : null}
                  <div className="mobile-result-summary">
                    {renderMobileSummary ? renderMobileSummary(row, normalized) : renderPatternCell ? renderPatternCell(row, normalized) : normalized.pattern_name}
                  </div>
                  <div className="mobile-result-decision-metric">
                    <span>{mobileSecondaryLabel || "선행·후행 / 안정성"}</span>
                    <strong>{renderMobileSecondaryMetric ? renderMobileSecondaryMetric(row, normalized) : `${formatNumber(normalized.rs_score, 1)} / ${formatNumber(normalized.quality_score, 1)}`}</strong>
                  </div>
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
                  <span>{mobileSecondaryLabel || "선행·후행 / 품질"}</span>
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
      <table className={resolvedTableClassName} style={resolvedTableStyle}>
        {enableColumnResize ? (
          <colgroup>
            {columnSpecs.map((spec) => <col key={spec.key} style={{ width: resizable.widthFor(spec.key) }} />)}
          </colgroup>
        ) : null}
        <thead>
          <tr>
            {showCodeColumn ? renderHeaderCell({ key: "code", label: labels.code, help: headerHelp?.code, content: labels.code }) : null}
            {enableColumnResize ? renderHeaderCell({ key: "name", label: labels.name, help: headerHelp?.name, content: labels.name }) : (
              <th className={onNameColumnResizeStart ? "is-resizable-column" : undefined}>
                <span className="table-header-label">{labels.name}</span>
                {onNameColumnResizeStart ? (
                  <button type="button" className="column-resize-handle" aria-label="종목 컬럼 폭 조절" onPointerDown={onNameColumnResizeStart} />
                ) : null}
              </th>
            )}
            {showStateColumn ? renderHeaderCell({ key: "state", label: labels.state, help: headerHelp?.state, content: labels.state }) : null}
            {renderHeaderCell({ key: "total", label: labels.total, help: headerHelp?.total, content: renderTotalHeader || labels.total })}
            {renderHeaderCell({ key: "pattern", label: labels.pattern, help: headerHelp?.pattern, content: renderPatternHeader || labels.pattern })}
            {trailingColumns.map((column) => renderHeaderCell({
              key: `trailing:${column.dataLabel}`,
              label: column.dataLabel,
              help: column.help,
              content: column.header,
              style: column.headerStyle,
            }))}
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
