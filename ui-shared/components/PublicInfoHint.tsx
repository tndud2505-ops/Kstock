import { useEffect, useId, useRef, useState, type CSSProperties, type MouseEvent as ReactMouseEvent, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";

type PublicInfoHintProps = {
  label: string;
  detail: ReactNode;
  children: ReactNode;
  focusable?: boolean;
  touchEnabled?: boolean;
  activation?: "hover" | "click";
};

type ActivePublicInfoHint = {
  id: string;
  triggerRef: RefObject<HTMLSpanElement | null>;
  tooltipRef: RefObject<HTMLDivElement | null>;
  hide: (restoreFocus?: boolean) => void;
  clickOnly: boolean;
  refreshPosition?: () => void;
};

let activePublicInfoHint: ActivePublicInfoHint | null = null;
let publicInfoHintListenersAttached = false;

function dismissActivePublicInfoHint(restoreFocus = false) {
  const activeHint = activePublicInfoHint;
  if (!activeHint) return;
  activePublicInfoHint = null;
  activeHint.hide(restoreFocus);
}

function attachPublicInfoHintListeners() {
  if (publicInfoHintListenersAttached || typeof window === "undefined") return;
  publicInfoHintListenersAttached = true;

  const closeOnEscape = (event: KeyboardEvent) => {
    if (event.key === "Escape" && activePublicInfoHint) {
      event.preventDefault();
      event.stopImmediatePropagation();
      dismissActivePublicInfoHint(true);
    }
  };
  const closeOnOutsidePointer = (event: PointerEvent) => {
    const activeHint = activePublicInfoHint;
    if (!activeHint || activeHint.clickOnly) return;
    const target = event.target as Node;
    if (activeHint.triggerRef.current?.contains(target) || activeHint.tooltipRef.current?.contains(target)) return;
    dismissActivePublicInfoHint();
  };
  let positionFrame = 0;
  const refreshClickPosition = () => {
    if (!activePublicInfoHint?.clickOnly || positionFrame) return;
    positionFrame = window.requestAnimationFrame(() => {
      positionFrame = 0;
      if (activePublicInfoHint?.clickOnly) activePublicInfoHint.refreshPosition?.();
    });
  };
  const handleViewportResize = () => {
    if (activePublicInfoHint?.clickOnly) refreshClickPosition();
    else dismissActivePublicInfoHint();
  };
  const handlePageScroll = (event: Event) => {
    const activeHint = activePublicInfoHint;
    if (!activeHint?.clickOnly) return;
    if (activeHint.tooltipRef.current?.contains(event.target as Node)) return;
    refreshClickPosition();
  };

  window.addEventListener("keydown", closeOnEscape, true);
  document.addEventListener("pointerdown", closeOnOutsidePointer);
  window.addEventListener("resize", handleViewportResize);
  document.addEventListener("scroll", handlePageScroll, true);
  window.visualViewport?.addEventListener("resize", refreshClickPosition);
  window.visualViewport?.addEventListener("scroll", refreshClickPosition);
}

function openPublicInfoHint(
  id: string,
  triggerRef: RefObject<HTMLSpanElement | null>,
  tooltipRef: RefObject<HTMLDivElement | null>,
  hide: (restoreFocus?: boolean) => void,
  clickOnly = false,
  refreshPosition?: () => void,
) {
  attachPublicInfoHintListeners();
  if (activePublicInfoHint?.id !== id) dismissActivePublicInfoHint();
  activePublicInfoHint = { id, triggerRef, tooltipRef, hide, clickOnly, refreshPosition };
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

function clickPanelPosition(trigger: HTMLElement | null): CSSProperties | undefined {
  if (!trigger) return undefined;
  const rect = trigger.getBoundingClientRect();
  const viewport = window.visualViewport;
  const viewportLeft = viewport?.offsetLeft ?? 0;
  const viewportTop = viewport?.offsetTop ?? 0;
  const viewportWidth = viewport?.width ?? window.innerWidth;
  const viewportHeight = viewport?.height ?? window.innerHeight;
  const inset = 12;
  const viewportBottom = viewportTop + viewportHeight;
  const maxWidth = Math.max(0, viewportWidth - inset * 2);
  if (window.matchMedia("(max-width: 720px)").matches) {
    return {
      left: viewportLeft + inset,
      right: "auto",
      top: "auto",
      bottom: `max(${window.innerHeight - viewportBottom + inset}px, env(safe-area-inset-bottom))`,
      width: maxWidth,
      maxHeight: Math.max(0, Math.min(viewportHeight * 0.55, viewportHeight - inset * 2)),
    };
  }
  const rem = parseFloat(window.getComputedStyle(document.documentElement).fontSize) || 16;
  const width = Math.min(22.5 * rem, maxWidth);
  // Once its trigger scrolls offscreen, keep the pinned panel at that viewport edge.
  const anchorTop = Math.max(viewportTop + inset, Math.min(rect.top, viewportBottom - inset));
  const anchorBottom = Math.max(viewportTop + inset, Math.min(rect.bottom, viewportBottom - inset));
  const gap = 8;
  const spaceBelow = viewportBottom - anchorBottom - gap - inset;
  const spaceAbove = anchorTop - viewportTop - gap - inset;
  const above = spaceBelow < Math.min(320, spaceAbove);
  return {
    left: Math.max(viewportLeft + inset, Math.min(rect.left, viewportLeft + viewportWidth - width - inset)),
    width,
    ...(above
      ? { bottom: window.innerHeight - anchorTop + gap }
      : { top: anchorBottom + gap }),
    maxHeight: Math.max(0, Math.min(24 * rem, above ? spaceAbove : spaceBelow)),
  };
}

/**
 * Public-only progressive help. Hover/focus previews the explanation, while a
 * click pins it until the user clicks outside, presses Escape, or clicks again.
 * Opt-in click activation stays pinned through outside clicks and scrolling until
 * explicitly closed or replaced by another explicitly activated hint.
 */
export function PublicInfoHint({ label, detail, children, focusable = true, touchEnabled = true, activation = "hover" }: PublicInfoHintProps) {
  const tooltipId = useId();
  const hintId = useId();
  const hintRef = useRef<HTMLSpanElement>(null);
  const tooltipRef = useRef<HTMLDivElement>(null);
  const activationTriggerRef = useRef<HTMLElement | null>(null);
  const [point, setPoint] = useState<{ x: number; y: number } | null>(null);
  const [pinned, setPinned] = useState(false);
  const [panelPosition, setPanelPosition] = useState<CSSProperties>();
  const clickOnly = activation === "click";
  const open = point !== null;

  const hide = (restoreFocus = false) => {
    setPinned(false);
    setPoint(null);
    closePublicInfoHint(hintId);
    if (clickOnly && restoreFocus) activationTriggerRef.current?.focus({ preventScroll: true });
  };
  const refreshPanelPosition = () => setPanelPosition(clickPanelPosition(activationTriggerRef.current));
  const showAt = (x: number, y: number, explicit = false) => {
    // Passive hover/focus previews cannot replace an intentionally pinned panel.
    if (!explicit && activePublicInfoHint?.clickOnly && activePublicInfoHint.id !== hintId) return;
    if (clickOnly) refreshPanelPosition();
    setPoint({ x, y });
    openPublicInfoHint(hintId, hintRef, tooltipRef, hide, clickOnly, clickOnly ? refreshPanelPosition : undefined);
  };
  const isCoarsePointer = () => typeof window !== "undefined"
    && window.matchMedia("(hover: none), (pointer: coarse), (max-width: 720px)").matches;
  const updateFromMouse = (event: ReactMouseEvent<HTMLSpanElement>) => {
    if (clickOnly) return;
    if (!touchEnabled && isCoarsePointer()) return;
    if (pinned) return;
    showAt(event.clientX, event.clientY);
  };
  const showFromElement = (element: HTMLElement, explicit = false) => {
    const rect = element.getBoundingClientRect();
    showAt(rect.left + Math.min(rect.width / 2, 120), rect.bottom, explicit);
  };
  useEffect(() => {
    return () => closePublicInfoHint(hintId);
  }, [hintId]);
  useEffect(() => {
    if (clickOnly && open) tooltipRef.current?.focus({ preventScroll: true });
  }, [clickOnly, open]);
  useEffect(() => {
    if (!clickOnly || focusable) return;
    // A caller-owned button remains the sole tab stop and receives dialog state.
    const trigger = hintRef.current?.querySelector<HTMLElement>("[data-public-info-trigger='true']");
    if (!trigger) return;
    const attributes = {
      "aria-haspopup": "dialog",
      "aria-expanded": String(open),
      "aria-controls": open ? tooltipId : null,
    };
    const previous = Object.keys(attributes).map((name) => [name, trigger.getAttribute(name)] as const);
    for (const [name, value] of Object.entries(attributes)) {
      if (value === null) trigger.removeAttribute(name);
      else trigger.setAttribute(name, value);
    }
    return () => {
      for (const [name, value] of previous) {
        if (value === null) trigger.removeAttribute(name);
        else trigger.setAttribute(name, value);
      }
    };
  }, [children, clickOnly, focusable, open, tooltipId]);
  const handleClick = (event: ReactMouseEvent<HTMLSpanElement>) => {
    if (!touchEnabled && isCoarsePointer()) return;
    const target = event.target as HTMLElement;
    const interactiveChild = target.closest("button, a, input, select, textarea, [role='button']");
    const explicitHelpControl = target.closest(".resizable-table-header-help, .stock-full-chart-help-mark, [data-public-info-trigger='true']");
    if (interactiveChild && !explicitHelpControl) return;
    if (clickOnly) event.stopPropagation();
    if (pinned) {
      hide();
      return;
    }
    setPinned(true);
    activationTriggerRef.current = clickOnly && explicitHelpControl instanceof HTMLElement
      ? explicitHelpControl : event.currentTarget;
    showFromElement(clickOnly ? activationTriggerRef.current : event.currentTarget, true);
  };

  const tooltip = point && typeof document !== "undefined"
    ? createPortal(
        <div
          ref={tooltipRef}
          id={tooltipId}
          className={`public-info-tooltip${pinned ? " is-pinned" : ""}${clickOnly ? " public-info-click-panel" : ""}`}
          role={clickOnly ? "dialog" : "tooltip"}
          aria-label={clickOnly ? label : undefined}
          tabIndex={clickOnly ? -1 : pinned ? 0 : undefined}
          data-pinned={pinned ? "true" : undefined}
          style={clickOnly ? panelPosition : tooltipPosition(point)}
          onClick={clickOnly ? (event) => event.stopPropagation() : undefined}
        >
          {clickOnly ? (
            <div className="public-info-click-panel-header">
              <strong>{label}</strong>
              <button
                type="button"
                className="public-info-click-panel-close"
                aria-label={`${label} 도움말 닫기`}
                onClick={(event) => { event.stopPropagation(); hide(true); }}
              >
                닫기 <span aria-hidden="true">×</span>
              </button>
            </div>
          ) : <strong>{label}</strong>}
          <div className={clickOnly ? "public-info-click-panel-body" : undefined} tabIndex={clickOnly ? 0 : undefined}>{detail}</div>
        </div>,
        hintRef.current?.closest("dialog") ?? document.body,
      )
    : null;

  return (
    <>
      <span
        ref={hintRef}
        className="public-info-hint"
        tabIndex={focusable ? 0 : undefined}
        role={clickOnly && focusable ? "button" : undefined}
        aria-label={focusable ? `${label} 도움말` : undefined}
        aria-describedby={!clickOnly && point ? tooltipId : undefined}
        aria-haspopup={clickOnly && focusable ? "dialog" : undefined}
        aria-controls={clickOnly && focusable && open ? tooltipId : undefined}
        aria-expanded={clickOnly ? (focusable ? open : undefined) : point ? true : undefined}
        data-open={point ? "true" : undefined}
        onMouseEnter={updateFromMouse}
        onMouseMove={updateFromMouse}
        onMouseLeave={() => {
          if (!pinned) hide();
        }}
        onClick={handleClick}
        onKeyDown={(event) => {
          if (event.target !== event.currentTarget || !["Enter", " "].includes(event.key)) return;
          event.preventDefault();
          if (pinned) hide();
          else {
            activationTriggerRef.current = event.currentTarget;
            setPinned(true);
            showFromElement(event.currentTarget, true);
          }
        }}
        onFocus={(event) => {
          if (clickOnly) return;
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
