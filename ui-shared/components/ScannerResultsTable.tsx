import { useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKeyboardEvent, type MouseEvent as ReactMouseEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { normalizePublicSignalRows } from "../adapters/publicReadModels";
import type { PublicSignalRow } from "../types/publicSignals";
import { formatNumber } from "../utils/formatters";
import { MobileResearchRow } from "./MobileResearchRow";
import { PublicInfoHint } from "./PublicInfoHint";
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

export type ScannerResultColumn<T extends SignalRowLike> = {
  showHelpIndicator?: boolean;
  key?: string;
  header: ReactNode;
  dataLabel: string;
  help?: ReactNode;
  renderCell: (row: T, normalized: PublicSignalRow) => ReactNode;
  initialWidth?: number;
  minWidth?: number;
  maxWidth?: number;
  headerStyle?: CSSProperties;
  cellStyle?: CSSProperties;
  alignment?: "numeric" | "action";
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
  enableColumnVisibility = false,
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
  renderMobileLeadingAction,
  mobileVariant = "standard",
  mobileRankOffset = 0,
  leadingColumns = [],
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
  enableColumnVisibility?: boolean;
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
  renderMobileLeadingAction?: (row: T, normalized: PublicSignalRow) => ReactNode;
  mobileVariant?: "standard" | "decision";
  mobileRankOffset?: number;
  leadingColumns?: ScannerResultColumn<T>[];
  trailingColumns?: ScannerResultColumn<T>[];
}) {
  const normalizedRows = normalizePublicSignalRows(rows);
  const tableRef = useRef<HTMLTableElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const settingsRef = useRef<HTMLButtonElement>(null);
  const menuId = useId();
  const [hiddenKeys, setHiddenKeys] = useState<string[]>([]);
  const [columnMenu, setColumnMenu] = useState<{ key: string | null; x: number; y: number; trigger: HTMLElement } | null>(null);
  type TableColumn = ResizableColumnSpec & {
    label: string;
    help?: ReactNode;
    header: ReactNode;
    renderCell: ScannerResultColumn<T>["renderCell"];
    headerClassName?: string;
    cellClassName?: string;
    headerStyle?: CSSProperties;
    cellStyle?: CSSProperties;
    showHelpIndicator?: boolean;
  };
  const extraColumns = (columns: ScannerResultColumn<T>[], placement: "leading" | "trailing"): TableColumn[] => columns.map((column) => ({
      ...column,
      key: `${placement}:${column.key ?? column.dataLabel}`,
      label: column.dataLabel,
      initialWidth: column.initialWidth ?? 150,
      minWidth: column.minWidth ?? 96,
      maxWidth: column.maxWidth ?? 360,
      headerClassName: [placement === "leading" ? "is-added-scanner-column" : "", column.alignment ? `is-${column.alignment}` : ""].filter(Boolean).join(" "),
      cellClassName: column.alignment ? `is-${column.alignment}` : undefined,
    }));
  const columns: TableColumn[] = [
    ...(showCodeColumn ? [{ key: "code", label: labels.code, header: labels.code, help: headerHelp?.code,
      initialWidth: columnWidths?.code ?? 86, minWidth: Math.min(68, columnWidths?.code ?? 68), maxWidth: 180,
      renderCell: renderCodeCell ?? ((_row: T, normalized: PublicSignalRow) => normalized.code) }] : []),
    { key: "name", label: labels.name, header: labels.name, help: headerHelp?.name,
      initialWidth: columnWidths?.name ?? 190, minWidth: Math.min(128, columnWidths?.name ?? 128), maxWidth: 440,
      renderCell: renderNameCell ?? ((_row, normalized) => normalized.name) },
    ...extraColumns(leadingColumns, "leading"),
    ...(showStateColumn ? [{ key: "state", label: labels.state, header: labels.state, help: headerHelp?.state,
      initialWidth: columnWidths?.state ?? 122, minWidth: 92, maxWidth: 240,
      renderCell: renderStateCell ?? ((_row: T, normalized: PublicSignalRow) => <StatusBadge tone={toneForSignalState(normalized.signal_state)}>{labelForSignalState(normalized.signal_state)}</StatusBadge>) }] : []),
    { key: "total", label: labels.total, header: renderTotalHeader || labels.total, help: headerHelp?.total,
      initialWidth: columnWidths?.total ?? 160, minWidth: Math.min(112, columnWidths?.total ?? 112), maxWidth: 320,
      headerClassName: "is-numeric", cellClassName: "is-numeric",
      renderCell: renderTotalCell ?? ((_row, normalized) => <div className="cell-stack"><ScoreBar value={normalized.total_score} /><span className="metric-inline">{formatNumber(normalized.total_score, 1)}</span></div>) },
    { key: "pattern", label: labels.pattern, header: renderPatternHeader || labels.pattern, help: headerHelp?.pattern,
      initialWidth: columnWidths?.pattern ?? 184, minWidth: Math.min(120, columnWidths?.pattern ?? 120), maxWidth: 380,
      renderCell: renderPatternCell ?? ((_row, normalized) => normalized.pattern_name) },
    ...extraColumns(trailingColumns, "trailing"),
  ];
  // Forget removed conditional columns so adding them again starts visible.
  const currentKeys = new Set(columns.map((column) => column.key));
  const currentHiddenKeys = enableColumnVisibility ? hiddenKeys.filter((key) => currentKeys.has(key)) : [];
  if (currentHiddenKeys.length === columns.length) currentHiddenKeys.pop();
  if (currentHiddenKeys.length !== hiddenKeys.length) setHiddenKeys(currentHiddenKeys);
  const hiddenColumns = columns.filter((column) => currentHiddenKeys.includes(column.key));
  const visibleColumns = columns.filter((column) => !currentHiddenKeys.includes(column.key));
  const resizable = useResizableTableColumns(visibleColumns);
  const shellClassName = ["table-shell", tableShellClassName, enableColumnVisibility ? "has-column-visibility" : ""].filter(Boolean).join(" ");
  const resolvedTableClassName = [tableClassName, enableColumnResize ? "is-resizable-data-table" : "", enableColumnVisibility ? "is-column-visibility-enabled" : ""].filter(Boolean).join(" ");
  const codeVisible = visibleColumns.some((column) => column.key === "code");
  const codeWidth = resizable.widthFor("code");
  const resolvedTableStyle = {
    ...tableStyle,
    ...(enableColumnResize ? resizable.tableStyle : {}),
    ...(enableColumnVisibility ? { "--scanner-code-width": codeVisible ? `${codeWidth}px` : "0px" } : {}),
  } as CSSProperties;

  useLayoutEffect(() => {
    if (!enableColumnVisibility) return;
    const table = tableRef.current;
    const header = table?.querySelector<HTMLTableCellElement>('th[data-column-key="code"]');
    if (!table || !header) return;
    const updateWidth = () => table.style.setProperty("--scanner-code-width", `${header.getBoundingClientRect().width}px`);
    updateWidth();
    const observer = new ResizeObserver(updateWidth);
    observer.observe(header);
    return () => observer.disconnect();
  }, [enableColumnVisibility, codeVisible, codeWidth]);

  const closeMenu = (restoreFocus = false) => {
    setColumnMenu(null);
    if (restoreFocus) {
      const trigger = columnMenu?.trigger;
      if (trigger?.isConnected && trigger.tabIndex >= 0) trigger.focus({ preventScroll: true });
      else settingsRef.current?.focus({ preventScroll: true });
    }
  };
  useLayoutEffect(() => {
    if (!columnMenu || !enableColumnVisibility) return;
    const menu = menuRef.current;
    if (!menu) return;
    const rect = menu.getBoundingClientRect();
    menu.style.left = `${Math.max(8, Math.min(columnMenu.x, window.innerWidth - rect.width - 8))}px`;
    menu.style.top = `${Math.max(8, Math.min(columnMenu.y, window.innerHeight - rect.height - 8))}px`;
    menu.querySelector<HTMLButtonElement>("button:not(:disabled)")?.focus({ preventScroll: true });
  }, [columnMenu, enableColumnVisibility]);
  useEffect(() => {
    if (!columnMenu || !enableColumnVisibility) return;
    const dismiss = (event: PointerEvent) => {
      const target = event.target as Node;
      if (!menuRef.current?.contains(target) && !columnMenu.trigger.contains(target)) setColumnMenu(null);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      closeMenu(true);
    };
    const dismissOnScroll = (event: Event) => {
      if (!menuRef.current?.contains(event.target as Node)) setColumnMenu(null);
    };
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("keydown", escape);
    window.addEventListener("resize", dismissOnScroll);
    document.addEventListener("scroll", dismissOnScroll, true);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("keydown", escape);
      window.removeEventListener("resize", dismissOnScroll);
      document.removeEventListener("scroll", dismissOnScroll, true);
    };
  }, [columnMenu, enableColumnVisibility]);

  const openColumnMenu = (key: string, event: ReactMouseEvent<HTMLElement>) => {
    event.preventDefault();
    event.stopPropagation();
    setColumnMenu({ key, x: event.clientX, y: event.clientY, trigger: event.currentTarget });
  };
  const headerKeyDown = (key: string, event: ReactKeyboardEvent<HTMLElement>) => {
    if (!(event.shiftKey && event.key === "F10") && event.key !== "ContextMenu") return;
    event.preventDefault();
    event.stopPropagation();
    const rect = event.currentTarget.getBoundingClientRect();
    setColumnMenu({ key, x: rect.left, y: rect.bottom, trigger: event.target as HTMLElement });
  };
  const toggleColumn = (key: string) => {
    if (currentHiddenKeys.includes(key)) setHiddenKeys((current) => current.filter((item) => item !== key));
    else if (visibleColumns.length > 1) setHiddenKeys((current) => [...current, key]);
  };

  const renderHeaderCell = (column: TableColumn) => {
    const { key, label, help, header: content } = column;
    const interactions = enableColumnVisibility ? {
      onContextMenu: (event: ReactMouseEvent<HTMLTableCellElement>) => openColumnMenu(key, event),
      onKeyDown: (event: ReactKeyboardEvent<HTMLTableCellElement>) => headerKeyDown(key, event),
      tabIndex: help ? undefined : 0,
    } : {};
    if (!enableColumnResize) return <th key={key} scope="col" data-column-key={key} className={[column.headerClassName, key === "name" && onNameColumnResizeStart ? "is-resizable-column" : ""].filter(Boolean).join(" ") || undefined} style={column.headerStyle} {...interactions}>
      {enableColumnVisibility && help && !columnMenu ? <PublicInfoHint label={label} detail={help}>{content}</PublicInfoHint> : key === "name" ? <span className="table-header-label">{content}</span> : content}
      {key === "name" && onNameColumnResizeStart ? <button type="button" className="column-resize-handle" aria-label="종목 컬럼 폭 조절" onPointerDown={onNameColumnResizeStart} /> : null}
    </th>;
    return (
      <ResizableTableHeader
        key={key}
        columnKey={key}
        label={label}
        help={enableColumnVisibility ? help : help ?? `${label} 열에 표시되는 값입니다.`}
        showHelpIndicator={enableColumnVisibility ? false : column.showHelpIndicator}
        focusHelp={enableColumnVisibility}
        suspendHelp={enableColumnVisibility && Boolean(columnMenu)}
        width={resizable.widthFor(key)}
        minWidth={column.minWidth}
        maxWidth={column.maxWidth}
        className={column.headerClassName}
        style={column.headerStyle}
        {...interactions}
        onResizeStart={(event) => resizable.startResize(key, event)}
        onResizeKeyDown={(event) => resizable.handleResizeKeyDown(key, event)}
        onResetWidth={() => resizable.resetWidth(key)}
      >
        {content}
      </ResizableTableHeader>
    );
  };

  return (
    <>
    <div className={shellClassName}>
      {showMobileList && !enableColumnVisibility ? <div className="mobile-result-list">
        {mobileVariant === "decision" ? <div className="mobile-list-column-head"><span>종목</span><PublicInfoHint label={labels.total} detail={headerHelp?.total || "현재 자료의 비교·정렬값이며 매수 신호나 상승 확률이 아닙니다."}>{mobilePrimaryLabel || labels.total} ⓘ</PublicInfoHint></div> : null}
        {rows.map((row, index) => {
          const normalized = normalizedRows[index];
          const detailHref = renderMobileDetailHref ? renderMobileDetailHref(row, normalized) : undefined;
          if (mobileVariant === "decision") {
            const chartLink = detailHref ? (renderMobileTitleLink
              ? renderMobileTitleLink(detailHref, row, normalized, <>상세 차트 <span aria-hidden="true">→</span></>)
              : <a href={detailHref}>상세 차트 <span aria-hidden="true">→</span></a>) : null;
            return <MobileResearchRow key={`mobile-${normalized.code}`} name={normalized.name || normalized.code}
              leadingAction={renderMobileLeadingAction?.(row, normalized)}
              code={normalized.code} valueLabel={typeof mobilePrimaryLabel === "string" ? mobilePrimaryLabel : labels.total}
              value={renderMobilePrimaryMetric ? renderMobilePrimaryMetric(row, normalized) : formatNumber(normalized.total_score, 1)}
              secondary={renderMobileSummary ? renderMobileSummary(row, normalized) : normalized.pattern_name}
              status={renderMobileBadge?.(row, normalized)} action={chartLink}>
              {renderMobileExplanation?.(row, normalized)}
            </MobileResearchRow>;
          }
          return (
            <article className="mobile-result-row" key={`mobile-${normalized.code}-${normalized.scanned_at || index}`}>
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
            </article>
          );
        })}
      </div> : null}
      <table ref={tableRef} className={resolvedTableClassName} style={resolvedTableStyle}>
        {enableColumnResize ? (
          <colgroup>
            {visibleColumns.map((column) => <col key={column.key} data-column-key={column.key} style={{ width: resizable.widthFor(column.key) }} />)}
          </colgroup>
        ) : null}
        <thead>
          <tr>
            {visibleColumns.map(renderHeaderCell)}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => {
            const normalized = normalizedRows[index];
            return (
              <tr key={`${normalized.code}-${normalized.scanned_at || index}`}>
                {visibleColumns.map((column) => (
                  <td key={column.key} data-column-key={column.key} data-label={column.label} style={column.cellStyle} className={column.cellClassName}
                    onContextMenu={enableColumnVisibility ? (event) => openColumnMenu(column.key, event) : undefined}>
                    {column.renderCell(row, normalized)}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
    {enableColumnVisibility ? <div className="scanner-column-footer">
      <div className="scanner-hidden-columns" aria-label="숨긴 열">
        {hiddenColumns.length > 0 ? <span>숨긴 열</span> : null}
        {hiddenColumns.map((column) => <button key={column.key} type="button" aria-label={`${column.label} 열 복원`} onClick={() => { toggleColumn(column.key); settingsRef.current?.focus({ preventScroll: true }); }}>{column.label} <span aria-hidden="true">↩</span></button>)}
        {hiddenColumns.length > 1 ? <button type="button" onClick={() => { setHiddenKeys([]); settingsRef.current?.focus({ preventScroll: true }); }}>모두 복원</button> : null}
      </div>
      <button ref={settingsRef} type="button" className="scanner-column-settings" aria-label="열 표시 설정" aria-haspopup="menu" aria-expanded={Boolean(columnMenu)} aria-controls={columnMenu ? menuId : undefined}
        onClick={(event) => {
          if (columnMenu) { closeMenu(); return; }
          const rect = event.currentTarget.getBoundingClientRect();
          setColumnMenu({ key: null, x: rect.left, y: rect.bottom, trigger: event.currentTarget });
        }}>열 표시</button>
    </div> : null}
    {enableColumnVisibility && columnMenu && typeof document !== "undefined" ? createPortal(
      <div ref={menuRef} id={menuId} role="menu" aria-label={columnMenu.key ? "열 설정" : "열 표시"} className="scanner-column-menu"
        style={{ position: "fixed", left: columnMenu.x, top: columnMenu.y, maxWidth: "calc(100vw - 16px)", maxHeight: "calc(100dvh - 16px)", overflowY: "auto", zIndex: 1200 }}
        onKeyDown={(event) => {
          if (event.key === "Tab") { closeMenu(); return; }
          const items = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>("button:not(:disabled)"));
          const index = items.indexOf(document.activeElement as HTMLButtonElement);
          const next = event.key === "ArrowDown" ? (index + 1) % items.length : event.key === "ArrowUp" ? (index - 1 + items.length) % items.length : event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 : null;
          if (next !== null) { event.preventDefault(); items[next]?.focus(); }
        }}>
        {(columnMenu.key ? columns.filter((column) => column.key === columnMenu.key) : columns).map((column) => {
          const hidden = currentHiddenKeys.includes(column.key);
          return <button key={column.key} type="button" role={columnMenu.key ? "menuitem" : "menuitemcheckbox"} aria-checked={columnMenu.key ? undefined : !hidden}
            aria-label={`${column.label} 열 ${hidden ? "복원" : "숨기기"}`} disabled={!hidden && visibleColumns.length === 1}
            onClick={() => { toggleColumn(column.key); if (columnMenu.key) { setColumnMenu(null); settingsRef.current?.focus({ preventScroll: true }); } }}>
            {columnMenu.key ? `${column.label} 열 ${hidden ? "복원" : "숨기기"}` : <><span aria-hidden="true">{hidden ? "○" : "✓"}</span> {column.label}</>}
          </button>;
        })}
        {columnMenu.key ? <button type="button" role="menuitem" onClick={() => setColumnMenu({ ...columnMenu, key: null })}>열 표시</button> : null}
      </div>, columnMenu.trigger.closest("dialog") ?? document.body,
    ) : null}
    </>
  );
}
