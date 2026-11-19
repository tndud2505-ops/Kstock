import {
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type HTMLAttributes,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from "react";
import { PublicInfoHint } from "./PublicInfoHint";

export type ResizableColumnSpec<Key extends string = string> = {
  key: Key;
  initialWidth: number;
  minWidth?: number;
  maxWidth?: number;
};

type ResizeSession = {
  key: string;
  startX: number;
  startWidth: number;
};

const DEFAULT_MIN_WIDTH = 72;
const DEFAULT_MAX_WIDTH = 560;

function clampWidth(value: number, spec: ResizableColumnSpec) {
  return Math.round(Math.min(spec.maxWidth ?? DEFAULT_MAX_WIDTH, Math.max(spec.minWidth ?? DEFAULT_MIN_WIDTH, value)));
}

export function useResizableTableColumns<Key extends string>(specs: ResizableColumnSpec<Key>[]) {
  const specsRef = useRef(new Map<string, ResizableColumnSpec>());
  specsRef.current = new Map(specs.map((spec) => [spec.key, spec]));
  const [widths, setWidths] = useState<Record<string, number>>(() => Object.fromEntries(
    specs.map((spec) => [spec.key, clampWidth(spec.initialWidth, spec)]),
  ));
  const activeSessionRef = useRef<ResizeSession | null>(null);
  const stopResizeRef = useRef<(() => void) | null>(null);

  useEffect(() => () => stopResizeRef.current?.(), []);

  const widthFor = (key: Key) => {
    const spec = specsRef.current.get(key);
    if (!spec) return DEFAULT_MIN_WIDTH;
    return widths[key] ?? clampWidth(spec.initialWidth, spec);
  };

  const setColumnWidth = (key: Key, value: number) => {
    const spec = specsRef.current.get(key);
    if (!spec) return;
    setWidths((current) => ({ ...current, [key]: clampWidth(value, spec) }));
  };

  const stopResize = () => {
    window.removeEventListener("pointermove", handlePointerMove);
    window.removeEventListener("pointerup", stopResize);
    window.removeEventListener("pointercancel", stopResize);
    document.body.classList.remove("is-table-column-resizing");
    activeSessionRef.current = null;
    stopResizeRef.current = null;
  };

  const handlePointerMove = (event: PointerEvent) => {
    const session = activeSessionRef.current;
    if (!session) return;
    setColumnWidth(session.key as Key, session.startWidth + event.clientX - session.startX);
  };

  const startResize = (key: Key, event: ReactPointerEvent<HTMLButtonElement>) => {
    event.preventDefault();
    event.stopPropagation();
    stopResizeRef.current?.();
    activeSessionRef.current = {
      key,
      startX: event.clientX,
      startWidth: widthFor(key),
    };
    document.body.classList.add("is-table-column-resizing");
    window.addEventListener("pointermove", handlePointerMove);
    window.addEventListener("pointerup", stopResize);
    window.addEventListener("pointercancel", stopResize);
    stopResizeRef.current = stopResize;
  };

  const handleResizeKeyDown = (key: Key, event: ReactKeyboardEvent<HTMLButtonElement>) => {
    const spec = specsRef.current.get(key);
    if (!spec) return;
    const step = event.shiftKey ? 32 : 12;
    let nextWidth: number | null = null;
    if (event.key === "ArrowLeft") nextWidth = widthFor(key) - step;
    if (event.key === "ArrowRight") nextWidth = widthFor(key) + step;
    if (event.key === "Home") nextWidth = spec.initialWidth;
    if (event.key === "End") nextWidth = spec.maxWidth ?? DEFAULT_MAX_WIDTH;
    if (nextWidth === null) return;
    event.preventDefault();
    event.stopPropagation();
    setColumnWidth(key, nextWidth);
  };

  const resetWidth = (key: Key) => {
    const spec = specsRef.current.get(key);
    if (spec) setColumnWidth(key, spec.initialWidth);
  };

  const totalWidth = specs.reduce((total, spec) => total + widthFor(spec.key), 0);
  const tableStyle: CSSProperties = {
    width: `${totalWidth}px`,
    minWidth: "100%",
  };

  return {
    tableStyle,
    widthFor,
    startResize,
    handleResizeKeyDown,
    resetWidth,
  };
}

export function ResizableTableHeader({
  columnKey,
  label,
  help,
  width,
  minWidth,
  maxWidth,
  className,
  style,
  children,
  showHelpIndicator = false,
  focusHelp = false,
  suspendHelp = false,
  onContextMenu,
  onKeyDown,
  tabIndex,
  onResizeStart,
  onResizeKeyDown,
  onResetWidth,
}: {
  columnKey: string;
  label: string;
  help: ReactNode;
  width: number;
  minWidth?: number;
  maxWidth?: number;
  className?: string;
  style?: CSSProperties;
  children?: ReactNode;
  showHelpIndicator?: boolean;
  focusHelp?: boolean;
  suspendHelp?: boolean;
  onContextMenu?: HTMLAttributes<HTMLTableCellElement>["onContextMenu"];
  onKeyDown?: HTMLAttributes<HTMLTableCellElement>["onKeyDown"];
  tabIndex?: number;
  onResizeStart: (event: ReactPointerEvent<HTMLButtonElement>) => void;
  onResizeKeyDown: (event: ReactKeyboardEvent<HTMLButtonElement>) => void;
  onResetWidth: () => void;
}) {
  return (
    <th
      scope="col"
      className={[className, "resizable-table-header"].filter(Boolean).join(" ")}
      data-column-key={columnKey}
      onContextMenu={onContextMenu}
      onKeyDown={onKeyDown}
      tabIndex={tabIndex}
      style={{
        ...style,
        "--resizable-column-width": `${Math.min(maxWidth ?? width, Math.max(minWidth ?? width, width))}px`,
      } as CSSProperties}
    >
      {(!focusHelp || help) && !suspendHelp ? <PublicInfoHint
        label={label}
        detail={help}
        focusable={focusHelp || (!showHelpIndicator && (children === undefined || typeof children === "string" || typeof children === "number"))}
      >
        <span className="resizable-table-header-content">
          <span className="resizable-table-header-main">{children ?? label}</span>
          {showHelpIndicator ? (
            <button
              type="button"
              className="resizable-table-header-help"
              data-public-info-trigger="true"
              aria-label={`${label} 도움말`}
            >?</button>
          ) : null}
        </span>
      </PublicInfoHint> : <span className="resizable-table-header-content"><span className="resizable-table-header-main">{children ?? label}</span></span>}
      <button
        type="button"
        className="resizable-table-column-handle"
        aria-label={`${label} 열 너비 조절`}
        title="드래그하거나 좌우 방향키로 열 너비 조절 · 두 번 눌러 초기화"
        onPointerDown={onResizeStart}
        onKeyDown={onResizeKeyDown}
        onDoubleClick={onResetWidth}
      />
    </th>
  );
}

export function ResizableGridHeader({
  columnKey,
  label,
  help,
  className,
  children,
  showHelpIndicator = false,
  onResizeStart,
  onResizeKeyDown,
  onResetWidth,
}: {
  columnKey: string;
  label: string;
  help: ReactNode;
  className?: string;
  children?: ReactNode;
  showHelpIndicator?: boolean;
  onResizeStart: (event: ReactPointerEvent<HTMLButtonElement>) => void;
  onResizeKeyDown: (event: ReactKeyboardEvent<HTMLButtonElement>) => void;
  onResetWidth: () => void;
}) {
  return (
    <span role="columnheader" className={[className, "resizable-grid-header"].filter(Boolean).join(" ")} data-column-key={columnKey}>
      <PublicInfoHint
        label={label}
        detail={help}
        focusable={!showHelpIndicator && (children === undefined || typeof children === "string" || typeof children === "number")}
      >
        <span className="resizable-table-header-content">
          <span className="resizable-table-header-main">{children ?? label}</span>
          {showHelpIndicator ? (
            <button
              type="button"
              className="resizable-table-header-help"
              data-public-info-trigger="true"
              aria-label={`${label} 도움말`}
            >?</button>
          ) : null}
        </span>
      </PublicInfoHint>
      <button
        type="button"
        className="resizable-table-column-handle"
        aria-label={`${label} 열 너비 조절`}
        title="드래그하거나 좌우 방향키로 열 너비 조절 · 두 번 눌러 초기화"
        onPointerDown={onResizeStart}
        onKeyDown={onResizeKeyDown}
        onDoubleClick={onResetWidth}
      />
    </span>
  );
}
