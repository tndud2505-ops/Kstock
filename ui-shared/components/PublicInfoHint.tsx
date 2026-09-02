import { useEffect, useId, useRef, useState, type MouseEvent as ReactMouseEvent, type PointerEvent as ReactPointerEvent, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";

type PublicInfoHintProps = {
  label: string;
  detail: ReactNode;
  children: ReactNode;
  focusable?: boolean;
  touchEnabled?: boolean;
};

type ActivePublicInfoHint = {
  id: string;
  ref: RefObject<HTMLSpanElement | null>;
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
    if (!activePublicInfoHint?.ref.current?.contains(event.target as Node)) dismissActivePublicInfoHint();
  };
  const closeOnViewportChange = () => dismissActivePublicInfoHint();

  window.addEventListener("keydown", closeOnEscape);
  document.addEventListener("pointerdown", closeOnOutsidePointer);
  window.addEventListener("scroll", closeOnViewportChange, true);
  window.addEventListener("resize", closeOnViewportChange);
}

function openPublicInfoHint(id: string, ref: RefObject<HTMLSpanElement | null>, hide: () => void) {
  attachPublicInfoHintListeners();
  if (activePublicInfoHint?.id !== id) dismissActivePublicInfoHint();
  activePublicInfoHint = { id, ref, hide };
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
 * Public-only progressive help: no permanent info icon, just a tooltip while
 * the unfamiliar term is being inspected.
 */
export function PublicInfoHint({ label, detail, children, focusable = true, touchEnabled = true }: PublicInfoHintProps) {
  const tooltipId = useId();
  const hintId = useId();
  const hintRef = useRef<HTMLSpanElement>(null);
  const [point, setPoint] = useState<{ x: number; y: number } | null>(null);
  const [touchPinned, setTouchPinned] = useState(false);

  const hide = () => {
    setTouchPinned(false);
    setPoint(null);
    closePublicInfoHint(hintId);
  };
  const showAt = (x: number, y: number) => {
    setPoint({ x, y });
    openPublicInfoHint(hintId, hintRef, hide);
  };
  const isCoarsePointer = () => typeof window !== "undefined"
    && window.matchMedia("(hover: none), (pointer: coarse), (max-width: 720px)").matches;
  const updateFromMouse = (event: ReactMouseEvent<HTMLSpanElement>) => {
    if (!touchEnabled && isCoarsePointer()) return;
    showAt(event.clientX, event.clientY);
  };
  const showFromElement = (element: HTMLSpanElement) => {
    const rect = element.getBoundingClientRect();
    showAt(rect.left + Math.min(rect.width / 2, 120), rect.bottom);
  };
  useEffect(() => {
    return () => closePublicInfoHint(hintId);
  }, [hintId]);
  const handlePointerDown = (event: ReactPointerEvent<HTMLSpanElement>) => {
    if (!touchEnabled || event.pointerType !== "touch") return;
    if (touchPinned) {
      hide();
      return;
    }
    setTouchPinned(true);
    showFromElement(event.currentTarget);
  };

  const tooltip = point && typeof document !== "undefined"
    ? createPortal(
        <div
          id={tooltipId}
          className="public-info-tooltip"
          role="tooltip"
          style={tooltipPosition(point)}
        >
          <strong>{label}</strong>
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
        aria-label={focusable ? `${label} help` : undefined}
        aria-describedby={point ? tooltipId : undefined}
        onMouseEnter={updateFromMouse}
        onMouseMove={updateFromMouse}
        onMouseLeave={hide}
        onPointerDown={handlePointerDown}
        onFocus={(event) => {
          if (!touchEnabled && isCoarsePointer()) return;
          showFromElement(event.currentTarget);
        }}
        onBlur={hide}
      >
        {children}
      </span>
      {tooltip}
    </>
  );
}
