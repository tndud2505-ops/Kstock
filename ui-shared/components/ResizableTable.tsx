import { useEffect, useRef, type ReactNode, type TableHTMLAttributes } from "react";

type ResizableTableProps = TableHTMLAttributes<HTMLTableElement> & {
  children: ReactNode;
};

type ColumnTarget = {
  cell: HTMLTableCellElement;
  column: number;
};

const MIN_COLUMN_WIDTH = 72;
const COLUMN_HANDLE_CLASS = "table-column-resizer";

function headerColumnTargets(table: HTMLTableElement): ColumnTarget[] {
  const rows = Array.from(table.tHead?.rows ?? []);
  const occupied: boolean[][] = [];
  const targets: ColumnTarget[] = [];
  let maxColumns = 0;

  rows.forEach((row, rowIndex) => {
    occupied[rowIndex] ||= [];
    let column = 0;
    Array.from(row.cells).forEach((cell) => {
      while (occupied[rowIndex][column]) column += 1;
      const columnSpan = Math.max(1, cell.colSpan || 1);
      const rowSpan = Math.max(1, Math.min(cell.rowSpan || 1, rows.length - rowIndex));
      for (let rowOffset = 0; rowOffset < rowSpan; rowOffset += 1) {
        const targetRow = rowIndex + rowOffset;
        occupied[targetRow] ||= [];
        for (let columnOffset = 0; columnOffset < columnSpan; columnOffset += 1) {
          occupied[targetRow][column + columnOffset] = true;
        }
      }
      if (columnSpan === 1) targets.push({ cell, column });
      column += columnSpan;
      maxColumns = Math.max(maxColumns, column);
    });
  });

  return targets.length ? targets : Array.from(table.tHead?.rows[0]?.cells ?? []).map((cell, column) => ({ cell, column }));
}

function ensureColumnGroup(table: HTMLTableElement, count: number) {
  let group = table.querySelector< HTMLTableColElement >("colgroup[data-resizable-columns]");
  if (!group) {
    group = document.createElement("colgroup");
    group.dataset.resizableColumns = "true";
    table.insertBefore(group, table.firstChild);
  }
  while (group.children.length < count) group.appendChild(document.createElement("col"));
  return Array.from(group.children) as HTMLTableColElement[];
}

function columnCount(table: HTMLTableElement) {
  const rows = Array.from(table.rows);
  return rows.reduce((maximum, row) => (
    Math.max(maximum, Array.from(row.cells).reduce((sum, cell) => sum + Math.max(1, cell.colSpan || 1), 0))
  ), 0);
}

function applyColumnWidth(table: HTMLTableElement, columns: HTMLTableColElement[], column: number, width: number) {
  const nextWidth = Math.max(MIN_COLUMN_WIDTH, Math.round(width));
  const target = columns[column];
  if (!target) return;
  target.style.width = `${nextWidth}px`;
  const totalWidth = columns.reduce((sum, item) => sum + (Number.parseFloat(item.style.width) || 0), 0);
  if (totalWidth > 0) {
    table.style.minWidth = `${Math.max(table.getBoundingClientRect().width, totalWidth)}px`;
  }
}

/**
 * Adds lightweight, session-scoped column resizing to a normal HTML table.
 * The table remains keyboard accessible and keeps its own scroll container.
 */
export function ResizableTable({ children, className, ...props }: ResizableTableProps) {
  const tableRef = useRef<HTMLTableElement>(null);

  useEffect(() => {
    const table = tableRef.current;
    if (!table) return undefined;

    const targets = headerColumnTargets(table);
    const columns = ensureColumnGroup(table, columnCount(table));
    const handles: HTMLButtonElement[] = [];
    let stopActiveResize: (() => void) | null = null;

    const setWidth = (column: number, width: number) => applyColumnWidth(table, columns, column, width);

    targets.forEach(({ cell, column }) => {
      cell.classList.add("is-resizable-column");
      const handle = document.createElement("button");
      handle.type = "button";
      handle.className = COLUMN_HANDLE_CLASS;
      handle.tabIndex = 0;
      handle.setAttribute("role", "separator");
      handle.setAttribute("aria-orientation", "vertical");
      handle.setAttribute("aria-label", `${cell.textContent?.replace(/\s+/g, " ").trim() || "열"} 열 너비 조절`);
      handle.title = "드래그하거나 방향키로 열 너비 조절";

      const resizeBy = (delta: number) => {
        const currentWidth = cell.getBoundingClientRect().width;
        setWidth(column, currentWidth + delta);
      };

      handle.addEventListener("keydown", (event) => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        resizeBy(event.key === "ArrowRight" ? 16 : -16);
      });

      handle.addEventListener("pointerdown", (event) => {
        if (event.button !== 0) return;
        event.preventDefault();
        event.stopPropagation();
        stopActiveResize?.();
        const startX = event.clientX;
        const startWidth = cell.getBoundingClientRect().width;
        table.classList.add("is-column-resizing");

        const onMove = (moveEvent: PointerEvent) => {
          setWidth(column, startWidth + moveEvent.clientX - startX);
        };
        const onUp = () => {
          window.removeEventListener("pointermove", onMove);
          window.removeEventListener("pointerup", onUp);
          table.classList.remove("is-column-resizing");
          stopActiveResize = null;
        };
        stopActiveResize = onUp;
        window.addEventListener("pointermove", onMove);
        window.addEventListener("pointerup", onUp, { once: true });
      });

      cell.appendChild(handle);
      handles.push(handle);
    });

    return () => {
      stopActiveResize?.();
      handles.forEach((handle) => handle.remove());
      targets.forEach(({ cell }) => cell.classList.remove("is-resizable-column"));
      table.querySelector("colgroup[data-resizable-columns]")?.remove();
      table.style.minWidth = "";
      table.classList.remove("is-column-resizing");
    };
  }, []);

  return (
    <table
      {...props}
      ref={tableRef}
      className={`${className ?? ""} is-column-resizable`.trim()}
      data-resizable-table="true"
    >
      {children}
    </table>
  );
}
