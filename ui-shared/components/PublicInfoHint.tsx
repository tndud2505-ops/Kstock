import { useEffect, useId, useRef, useState, type MouseEvent as ReactMouseEvent, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";

type PublicInfoHintProps = {
  label: string;
  detail: ReactNode;
  children: ReactNode;
  focusable?: boolean;
  touchEnabled?: boolean;
  focusOnOpen?: boolean;
};

type ActivePublicInfoHint = {
  id: string;
  triggerRef: RefObject<HTMLSpanElement | null>;
  tooltipRef: RefObject<HTMLDivElement | null>;
  hide: () => void;
};

let activePublicInfoHint: ActivePublicInfoHint | null = null;
let publicInfoHintListenersAttached = false;

function dismissActivePublicInfoHint() {
  const activeHint = activePublicInfoHint;
  if (!activeHint) return;
  activePublicInfoHint = null;
  activeHint.hide();
}

function attachPublicInfoHintListeners() {
  if (publicInfoHintListenersAttached || typeof window === "undefined") return;
  publicInfoHintListenersAttached = true;

  const closeOnEscape = (event: KeyboardEvent) => {
    if (event.key === "Escape") dismissActivePublicInfoHint();
  };
  const closeOnOutsidePointer = (event: PointerEvent) => {
    const activeHint = activePublicInfoHint;
    if (!activeHint) return;
    const target = event.target as Node;
    if (activeHint.triggerRef.current?.contains(target) || activeHint.tooltipRef.current?.contains(target)) return;
    dismissActivePublicInfoHint();
  };
  const closeOnViewportResize = () => dismissActivePublicInfoHint();

  window.addEventListener("keydown", closeOnEscape);
  document.addEventListener("pointerdown", closeOnOutsidePointer);
  window.addEventListener("resize", closeOnViewportResize);
}

function openPublicInfoHint(
  id: string,
  triggerRef: RefObject<HTMLSpanElement | null>,
  tooltipRef: RefObject<HTMLDivElement | null>,
  hide: () => void,
) {
  attachPublicInfoHintListeners();
  if (activePublicInfoHint?.id !== id) dismissActivePublicInfoHint();
  activePublicInfoHint = { id, triggerRef, tooltipRef, hide };
}

function closePublicInfoHint(id: string) {
  if (activePublicInfoHint?.id === id) activePublicInfoHint = null;
}

function tooltipPosition(point: { x: number; y: number }) {
  const width = 360;
  const left = Math.min(point.x + 12, Math.max(12, window.innerWidth - width - 12));
  return {
    left: `${left}px`,
    ...(point.y > window.innerHeight * 0.58
      ? { bottom: `${Math.max(12, window.innerHeight - point.y + 12)}px` }
      : { top: `${point.y + 12}px` }),
  };
}

/**
 * Public-only progressive help. Hover/focus previews the explanation, while a
 * click pins it until the user clicks outside, presses Escape, or clicks again.
 */
export function PublicInfoHint({ label, detail, children, focusable = true, touchEnabled = true, focusOnOpen = false }: PublicInfoHintProps) {
  const tooltipId = useId();
  const hintId = useId();
  const hintRef = useRef<HTMLSpanElement>(null);
  const tooltipRef = useRef<HTMLDivElement>(null);
  const [point, setPoint] = useState<{ x: number; y: number } | null>(null);
  const [pinned, setPinned] = useState(false);
  const returningFocus = useRef(false);

  const hide = () => {
    const restore = focusOnOpen && tooltipRef.current?.contains(document.activeElement);
    setPinned(false);
    setPoint(null);
    closePublicInfoHint(hintId);
    if (restore) {
      returningFocus.current = true;
      (hintRef.current?.querySelector<HTMLElement>("[data-public-info-trigger='true']") ?? hintRef.current)?.focus();
      returningFocus.current = false;
    }
  };
  const showAt = (x: number, y: number) => {
    setPoint({ x, y });
    openPublicInfoHint(hintId, hintRef, tooltipRef, hide);
  };
  const isCoarsePointer = () => typeof window !== "undefined"
    && window.matchMedia("(hover: none), (pointer: coarse), (max-width: 720px)").matches;
  const updateFromMouse = (event: ReactMouseEvent<HTMLSpanElement>) => {
    if (!touchEnabled && isCoarsePointer()) return;
    if (pinned) return;
    showAt(event.clientX, event.clientY);
  };
  const showFromElement = (element: HTMLSpanElement) => {
    const rect = element.getBoundingClientRect();
    showAt(rect.left + Math.min(rect.width / 2, 120), rect.bottom);
  };
  useEffect(() => {
    return () => closePublicInfoHint(hintId);
  }, [hintId]);
  useEffect(() => {
    if (pinned && focusOnOpen) tooltipRef.current?.focus();
  }, [pinned, focusOnOpen]);
  const handleClick = (event: ReactMouseEvent<HTMLSpanElement>) => {
    if (!touchEnabled && isCoarsePointer()) return;
    const target = event.target as HTMLElement;
    const interactiveChild = target.closest("button, a, input, select, textarea, [role='button']");
    const explicitHelpControl = target.closest(".resizable-table-header-help, .stock-full-chart-help-mark, [data-public-info-trigger='true']");
    if (interactiveChild && !explicitHelpControl) return;
    if (pinned) {
      hide();
      return;
    }
    setPinned(true);
    showFromElement(event.currentTarget);
  };

  const tooltip = point && typeof document !== "undefined"
    ? createPortal(
        <div
          ref={tooltipRef}
          id={tooltipId}
          className={`public-info-tooltip${pinned ? " is-pinned" : ""}`}
          role={pinned && focusOnOpen ? "dialog" : "tooltip"}
          aria-label={pinned && focusOnOpen ? `${label} 도움말` : undefined}
          tabIndex={pinned ? 0 : undefined}
          data-pinned={pinned ? "true" : undefined}
          style={tooltipPosition(point)}
          onKeyDown={(event) => {
            if (focusOnOpen && event.key === "Escape") { event.stopPropagation(); hide(); }
          }}
        >
          <strong>{label}</strong>
          {pinned && focusOnOpen && <button type="button" className="public-info-close" onClick={hide} aria-label={`${label} 도움말 닫기`}>닫기 ×</button>}
          <div>{detail}</div>
        </div>,
        document.body,
      )
    : null;

  return (
    <>
      <span
        ref={hintRef}
        className="public-info-hint"
        tabIndex={focusable ? 0 : undefined}
        aria-label={focusable ? `${label} 도움말` : undefined}
        aria-describedby={point ? tooltipId : undefined}
        aria-expanded={point ? true : undefined}
        data-open={point ? "true" : undefined}
        onMouseEnter={updateFromMouse}
        onMouseMove={updateFromMouse}
        onMouseLeave={() => {
          if (!pinned) hide();
        }}
        onClick={handleClick}
        onFocus={(event) => {
          if (returningFocus.current) return;
          if (!touchEnabled && isCoarsePointer()) return;
          showFromElement(event.currentTarget);
        }}
        onBlur={() => {
          if (!pinned) hide();
        }}
      >
        {children}
      </span>
      {tooltip}
    </>
  );
}
