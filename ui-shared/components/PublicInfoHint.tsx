import { useId, useState, type MouseEvent as ReactMouseEvent, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";

type PublicInfoHintProps = {
  label: string;
  detail: ReactNode;
  children: ReactNode;
};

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
export function PublicInfoHint({ label, detail, children }: PublicInfoHintProps) {
  const tooltipId = useId();
  const [point, setPoint] = useState<{ x: number; y: number } | null>(null);
  const [touchPinned, setTouchPinned] = useState(false);

  const showAt = (x: number, y: number) => setPoint({ x, y });
  const updateFromMouse = (event: ReactMouseEvent<HTMLSpanElement>) => showAt(event.clientX, event.clientY);
  const showFromElement = (element: HTMLSpanElement) => {
    const rect = element.getBoundingClientRect();
    showAt(rect.left + Math.min(rect.width / 2, 120), rect.bottom);
  };
  const hide = () => {
    setTouchPinned(false);
    setPoint(null);
  };
  const handlePointerDown = (event: ReactPointerEvent<HTMLSpanElement>) => {
    if (event.pointerType !== "touch") return;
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
        className="public-info-hint"
        tabIndex={0}
        aria-label={`${label} help`}
        aria-describedby={point ? tooltipId : undefined}
        onMouseEnter={updateFromMouse}
        onMouseMove={updateFromMouse}
        onMouseLeave={hide}
        onPointerDown={handlePointerDown}
        onFocus={(event) => showFromElement(event.currentTarget)}
        onBlur={hide}
      >
        {children}
      </span>
      {tooltip}
    </>
  );
}
