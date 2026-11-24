import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";

type Geometry = { x: number; y: number; width: number; height: number };
// `sized` marks a height the user chose; otherwise each opening fits the content.
type SavedGeometry = Geometry & { sized?: boolean };
type Gesture = { pointerId: number; target: Element; x: number; y: number; geometry: Geometry; resize: boolean };
const compactQuery = "(max-width: 900px), (pointer: coarse)";
const headerControls = "a,button,input,select,textarea,summary,label,details,iframe,object,embed,audio[controls],video[controls],"
  + "[tabindex]:not(.stock-detach-title),[contenteditable]:not([contenteditable='false']),[draggable='true'],"
  + "[role='button'],[role='link'],[role='checkbox'],[role='radio'],[role='switch'],[role='tab'],[role='menuitem'],"
  + "[role='menuitemcheckbox'],[role='menuitemradio'],[role='combobox'],[role='listbox'],[role='option'],"
  + "[role='slider'],[role='spinbutton'],[role='textbox'],[role='searchbox'],[role='treeitem'],[role='dialog'],[role='alertdialog']";
let frontPanel: HTMLElement | null = null;
let sheetLocks = 0;
let previousOverflow = "";

function lockPageScroll() {
  if (sheetLocks++ === 0) {
    previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
  }
  return () => {
    // A route owner may already have released its own fullscreen scroll lock.
    if (--sheetLocks === 0 && document.body.style.overflow === "hidden") document.body.style.overflow = previousOverflow;
  };
}

function savedGeometry(key: string): SavedGeometry | null {
  try {
    const value = JSON.parse(localStorage.getItem(key) || "null");
    return value && ["x", "y", "width", "height"].every(field => typeof value[field] === "number" && Number.isFinite(value[field]))
      && value.width > 0 && value.height > 0 ? value : null;
  } catch { return null; }
}

function bounded(value: Geometry): Geometry {
  const clamp = (n: number, min: number, max: number) => Math.min(Math.max(n, min), max);
  const availableWidth = Math.max(1, window.innerWidth - 16), availableHeight = Math.max(1, window.innerHeight - 16);
  const width = clamp(value.width, Math.min(360, availableWidth), availableWidth);
  const height = clamp(value.height, Math.min(140, availableHeight), availableHeight);
  return { width, height, x: clamp(value.x, 8, Math.max(8, window.innerWidth - width - 8)), y: clamp(value.y, 8, Math.max(8, window.innerHeight - height - 8)) };
}

/** One mounted subtree moves between its original slot, a desktop window and a
 * native modal sheet. No clone/remount of disclosures, help or live data. */
export function DetachableInfoSection({ id, title, className, hidden = false, heading, children }: {
  id: string; title: string; className: string; hidden?: boolean; heading?: ReactNode; children: ReactNode;
}) {
  const [host] = useState(() => document.createElement("div"));
  const [sheet] = useState(() => document.createElement("dialog"));
  const [detached, setDetached] = useState(false);
  const [compact, setCompact] = useState(() => window.matchMedia(compactQuery).matches);
  const slot = useRef<HTMLDivElement>(null);
  const toggleButton = useRef<HTMLButtonElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const geometry = useRef<Geometry | null>(null);
  const sized = useRef(false);
  const gesture = useRef<Gesture | null>(null);
  const unlock = useRef<(() => void) | null>(null);
  const previousActive = useRef(false);
  const detachedScroll = useRef(0);
  const titleId = useId(), keyboardId = useId();
  const active = detached && !hidden;
  const key = `kstock.info-section.geometry.v1.${id}`;

  function applyGeometry(value: Geometry) {
    const next = bounded(value);
    geometry.current = next;
    Object.assign(host.style, { left: `${next.x}px`, top: `${next.y}px`, width: `${next.width}px`, height: `${next.height}px` });
  }
  function persist() {
    if (!geometry.current) return;
    try { localStorage.setItem(key, JSON.stringify({ ...geometry.current, sized: sized.current })); } catch { /* Keep this session's geometry. */ }
  }
  function raise() {
    // Full-chart workspace is 1000; bookmarks are 1200 in the existing shell.
    if (frontPanel && frontPanel !== host) frontPanel.style.zIndex = "1001";
    frontPanel = host;
    host.style.zIndex = "1002";
  }
  function stopGesture() {
    const current = gesture.current;
    if (!current) return;
    gesture.current = null;
    if (current.target.hasPointerCapture(current.pointerId)) current.target.releasePointerCapture(current.pointerId);
    host.classList.remove("is-moving");
    persist();
  }
  function startGesture(event: PointerEvent<HTMLElement>, resize = false) {
    if (!active || compact || event.defaultPrevented || event.button !== 0 || !event.isPrimary || gesture.current || !geometry.current) return;
    const target = event.target instanceof Element ? event.target : null;
    if (!resize) {
      // React portal events also bubble here; only the header's own passive area drags.
      if (!target || !event.currentTarget.contains(target)) return;
      const control = target.closest(headerControls);
      if (control && event.currentTarget.contains(control)) return;
    }
    event.preventDefault();
    event.stopPropagation();
    raise();
    // Keep the original click target so title double-clicks still reach the h2.
    const captureTarget = resize ? event.currentTarget : target!;
    captureTarget.setPointerCapture(event.pointerId);
    gesture.current = { pointerId: event.pointerId, target: captureTarget, x: event.clientX, y: event.clientY, geometry: { ...geometry.current }, resize };
    host.classList.add("is-moving");
  }
  function finishGesture(event: PointerEvent<HTMLElement>) {
    if (gesture.current?.pointerId === event.pointerId) stopGesture();
  }
  function moveGesture(event: PointerEvent<HTMLElement>) {
    const current = gesture.current;
    if (!current || current.pointerId !== event.pointerId) return;
    event.stopPropagation();
    const dx = event.clientX - current.x, dy = event.clientY - current.y;
    if (current.resize) sized.current = true;
    applyGeometry(current.resize ? { ...current.geometry, width: current.geometry.width + dx, height: current.geometry.height + dy }
      : { ...current.geometry, x: current.geometry.x + dx, y: current.geometry.y + dy });
  }
  function adjustWithKeyboard(event: KeyboardEvent<HTMLElement>, resize = false) {
    if (!active || compact || !geometry.current || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
    event.preventDefault();
    event.stopPropagation();
    const dx = event.key === "ArrowLeft" ? -12 : event.key === "ArrowRight" ? 12 : 0;
    const dy = event.key === "ArrowUp" ? -12 : event.key === "ArrowDown" ? 12 : 0;
    const value = geometry.current;
    if (resize || event.shiftKey) sized.current = true;
    applyGeometry(resize || event.shiftKey ? { ...value, width: value.width + dx, height: value.height + dy }
      : { ...value, x: value.x + dx, y: value.y + dy });
    persist();
  }
  function toggle() { stopGesture(); setDetached(value => !value); }

  useEffect(() => {
    const media = window.matchMedia(compactQuery);
    const change = () => {
      // Leaving a mobile sheet returns to the original slot; desktop geometry survives.
      if (!media.matches && sheet.open) setDetached(false);
      setCompact(media.matches);
    };
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, [sheet]);

  useLayoutEffect(() => {
    if (!slot.current) return;
    const slotRect = slot.current.getBoundingClientRect();
    stopGesture();
    const focused = document.activeElement instanceof HTMLElement && host.contains(document.activeElement) ? document.activeElement : null;
    // Close an existing bookmark through its own trigger before changing native
    // modal ancestry. Reopening then targets the sheet's top layer, not the page.
    for (const trigger of host.querySelectorAll<HTMLButtonElement>("[data-public-info-trigger='true'][aria-expanded='true']")) trigger.click();
    const scrollNodes = [host, ...host.querySelectorAll<HTMLElement>("*")].filter(node => node.scrollTop || node.scrollLeft)
      .map(node => ({ node, top: node.scrollTop, left: node.scrollLeft }));
    if (previousActive.current && !active) detachedScroll.current = body.current?.scrollTop || 0;
    host.className = `stock-info-panel stock-detachable-root${active ? " is-detached" : ""}${active && compact ? " is-sheet" : ""}`;
    host.hidden = hidden;
    sheet.className = "stock-info-sheet";
    sheet.setAttribute("aria-labelledby", titleId);
    if (active && compact) {
      sheet.appendChild(host);
      document.body.appendChild(sheet);
      if (!sheet.open) sheet.showModal();
      unlock.current ||= lockPageScroll();
      host.removeAttribute("style");
    } else {
      if (sheet.open) sheet.close();
      unlock.current?.(); unlock.current = null;
      (active ? document.body : slot.current).appendChild(host);
      sheet.remove();
      if (active) {
        const previous: SavedGeometry | null = geometry.current ? { ...geometry.current, sized: sized.current } : savedGeometry(key);
        sized.current = Boolean(previous?.sized);
        const width = bounded({ width: previous?.width ?? 460, height: 140, x: 8, y: 8 }).width;
        let height = previous?.height ?? 140;
        if (!sized.current) {
          // Measure at the floating width without a fixed height stretching the body.
          Object.assign(host.style, { width: `${width}px`, height: "auto" });
          const bodyHeight = body.current?.getBoundingClientRect().height || 0;
          const contentHeight = (body.current?.scrollHeight || 0) + host.getBoundingClientRect().height - bodyHeight;
          height = Math.min(Math.max(140, Math.ceil(contentHeight)), Math.max(1, window.innerHeight - 32));
        }
        if (previous) applyGeometry({ x: previous.x, y: previous.y, width, height });
        else {
          const besideX = slotRect.left - width - 12;
          const fitsBeside = besideX >= 8 && besideX + width <= window.innerWidth - 8;
          applyGeometry({ width, height, x: fitsBeside ? besideX : (window.innerWidth - width) / 2,
            y: fitsBeside ? slotRect.top : (window.innerHeight - height) / 2 });
        }
        raise();
      } else host.removeAttribute("style");
    }
    for (const entry of scrollNodes) { entry.node.scrollTop = entry.top; entry.node.scrollLeft = entry.left; }
    if (active && !previousActive.current && body.current) body.current.scrollTop = detachedScroll.current;
    if (active || previousActive.current) (focused || toggleButton.current)?.focus({ preventScroll: true });
    previousActive.current = active;
    if (hidden && detached) setDetached(false);
  }, [active, compact, hidden, host, sheet, key, titleId]);

  useEffect(() => {
    const cancel = (event: Event) => { event.preventDefault(); setDetached(false); };
    const containFocus = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Tab" || !sheet.open) return;
      const controls = [...sheet.querySelectorAll<HTMLElement>("a[href],button,input,select,textarea,summary,[tabindex]")]
        .filter(node => node.tabIndex >= 0 && !node.matches(":disabled") && node.getClientRects().length);
      const first = controls[0], last = controls[controls.length - 1];
      if (!first) { event.preventDefault(); return; }
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    const resize = () => { if (!window.matchMedia(compactQuery).matches && host.classList.contains("is-detached") && geometry.current) applyGeometry(geometry.current); };
    sheet.addEventListener("cancel", cancel);
    sheet.addEventListener("keydown", containFocus);
    window.addEventListener("resize", resize);
    window.addEventListener("blur", stopGesture);
    return () => {
      stopGesture();
      sheet.removeEventListener("cancel", cancel);
      sheet.removeEventListener("keydown", containFocus);
      window.removeEventListener("resize", resize);
      window.removeEventListener("blur", stopGesture);
      unlock.current?.(); unlock.current = null;
      if (sheet.open) sheet.close();
      sheet.remove(); host.remove();
      if (frontPanel === host) frontPanel = null;
    };
  }, [host, sheet]);

  const action = active ? "다시 붙이기" : compact ? "크게 보기" : "떼어 보기";
  const content = <section id={id} className={`stock-info-group ${className}`} aria-labelledby={titleId}
    role={active && !compact ? "dialog" : undefined} aria-modal={active && !compact ? false : undefined}
    onPointerDown={() => { if (active && !compact) raise(); }} onFocusCapture={() => { if (active && !compact) raise(); }}
    onKeyDown={event => { if (active && !event.defaultPrevented && event.key === "Escape") { event.preventDefault(); event.stopPropagation(); setDetached(false); } }}>
    <div className="stock-info-heading stock-detach-header" onPointerDown={event => startGesture(event)} onPointerMove={moveGesture}
      onPointerUp={finishGesture} onPointerCancel={finishGesture} onLostPointerCapture={finishGesture}>
      <h2 id={titleId} className="stock-detach-title" tabIndex={-1} onDoubleClick={() => { if (!compact) toggle(); }}>{title}</h2>
      {heading}
      <button ref={toggleButton} type="button" className="stock-section-detach" aria-label={`${title} ${action}`} aria-controls={id}
        aria-expanded={active} aria-describedby={active && !compact ? keyboardId : undefined} title={action} onClick={toggle} onKeyDown={event => adjustWithKeyboard(event)}>
        <svg viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d={active ? "M9 7H4v5m0 0 8-8M2 3V1h13v13h-2" : "M9 2h5v5m0-5L7 9M6 3H2v11h11v-4"} stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" strokeLinejoin="round" /></svg>
        {active && <span>다시 붙이기</span>}
      </button>
    </div>
    <div ref={body} className="stock-section-body">{children}</div>
    {active && !compact && <>
      <span id={keyboardId} className="stock-detach-keyboard-help">방향키로 이동, Shift와 방향키로 크기 조절, Escape로 다시 붙입니다.</span>
      <button type="button" className="stock-section-resize" aria-label={`${title} 크기 조절`} aria-describedby={keyboardId}
        onKeyDown={event => adjustWithKeyboard(event, true)} onPointerDown={event => startGesture(event, true)} onPointerMove={moveGesture}
        onPointerUp={finishGesture} onPointerCancel={finishGesture} onLostPointerCapture={finishGesture} />
    </>}
  </section>;
  return <>
    <div ref={slot} className="stock-info-section-slot" hidden={hidden}>
      {active && <div className="stock-section-placeholder"><span>{title}</span><button type="button" onClick={() => setDetached(false)} aria-controls={id} aria-label={`${title} 원래 자리에 붙이기`}>다시 붙이기 ↙</button></div>}
    </div>
    {createPortal(content, host)}
  </>;
}
