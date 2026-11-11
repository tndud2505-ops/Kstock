import { useCallback, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { MAX_SEARCH_NAME_LENGTH, type SavedSearch } from "./browserResearchStorage";
import { useBrowserResearch } from "./useBrowserResearch";
import "./savedResearch.css";

type Position = { left: number; top: number; width: number; maxHeight: number; above: boolean };

export function SavedSearchMenu({ query, onApply }: { query: string; onApply: (query: string) => void }) {
  const { searches, error, saveSearch, renameSearch, removeSearch } = useBrowserResearch();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<{ id: string; name: string } | null>(null);
  const [undo, setUndo] = useState<SavedSearch | null>(null);
  const [position, setPosition] = useState<Position | null>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const renameRef = useRef<HTMLInputElement>(null);
  const id = useId();
  const close = useCallback((restoreFocus = true) => {
    setOpen(false);
    setEditing(null);
    setPosition(null);
    if (restoreFocus) triggerRef.current?.focus();
  }, []);

  useEffect(() => {
    if (!open) return;
    const place = () => {
      const rect = triggerRef.current?.getBoundingClientRect();
      if (!rect) return;
      const viewport = window.visualViewport;
      const width = viewport?.width ?? window.innerWidth, height = viewport?.height ?? window.innerHeight;
      const leftEdge = (viewport?.offsetLeft ?? 0) + 12, topEdge = (viewport?.offsetTop ?? 0) + 12;
      const bottomEdge = topEdge + height - 24, panelWidth = Math.min(360, Math.max(0, width - 24));
      const below = Math.max(0, bottomEdge - Math.max(topEdge, rect.bottom + 6));
      const above = Math.max(0, Math.min(bottomEdge, rect.top - 6) - topEdge);
      const useAbove = below < Math.min(320, height - 24) && above > below;
      setPosition({
        left: Math.max(leftEdge, Math.min(rect.right - panelWidth, leftEdge + width - 24 - panelWidth)),
        top: useAbove ? Math.min(bottomEdge, rect.top - 6) : Math.max(topEdge, rect.bottom + 6),
        width: panelWidth, maxHeight: useAbove ? above : below, above: useAbove,
      });
    };
    const outside = (event: Event) => {
      if (event.target instanceof Node && !panelRef.current?.contains(event.target) && !triggerRef.current?.contains(event.target)) close(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); close(); }
    };
    place();
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    document.addEventListener("keydown", escape, true);
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    window.visualViewport?.addEventListener("resize", place);
    window.visualViewport?.addEventListener("scroll", place);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
      document.removeEventListener("keydown", escape, true);
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
      window.visualViewport?.removeEventListener("resize", place);
      window.visualViewport?.removeEventListener("scroll", place);
    };
  }, [open, close]);

  useEffect(() => {
    if (open && position !== null) nameRef.current?.focus();
    // Position follows scrolling; moving the popup must not steal input focus.
  }, [open, position !== null]);
  useEffect(() => { if (editing) { renameRef.current?.focus(); renameRef.current?.select(); } }, [editing?.id]);

  return <>
    <button ref={triggerRef} type="button" className="saved-search-trigger" aria-haspopup="dialog"
      aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => open ? close() : setOpen(true)}>
      저장한 검색
      <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="m4 6 4 4 4-4" /></svg>
    </button>
    {open && typeof document !== "undefined" && createPortal(
      <div ref={panelRef} id={id} className="kstock-saved-research-dialog" role="dialog"
        aria-labelledby={`${id}-title`} aria-describedby={`${id}-storage`} tabIndex={-1}
        style={position ? { left: position.left, top: position.top, width: position.width, maxHeight: position.maxHeight,
          transform: position.above ? "translateY(-100%)" : undefined } : { visibility: "hidden" }}>
        <div className="kstock-saved-research-header">
          <h3 id={`${id}-title`}>저장한 검색</h3>
          <button type="button" onClick={() => close()} aria-label="저장한 검색 닫기">닫기</button>
        </div>
        <p id={`${id}-storage`} className="kstock-saved-research-note">이 브라우저에 저장</p>
        {searches.length > 0 ? <ul className="kstock-saved-research-list">
          {searches.map(search => <li key={search.id}>
            {editing?.id === search.id ? <form className="kstock-saved-research-rename" onSubmit={event => {
              event.preventDefault();
              if (renameSearch(search.id, editing.name)) { setEditing(null); nameRef.current?.focus(); }
            }}>
              <label className="kstock-saved-research-sr-only" htmlFor={`${id}-rename`}>검색 이름 변경</label>
              <input ref={renameRef} id={`${id}-rename`} value={editing.name} maxLength={MAX_SEARCH_NAME_LENGTH}
                onChange={event => setEditing({ id: search.id, name: event.target.value })} autoComplete="off" />
              <div className="kstock-saved-research-row-actions">
                <button type="submit">변경</button>
                <button type="button" onClick={() => { setEditing(null); nameRef.current?.focus(); }}>취소</button>
              </div>
            </form> : <>
              <button type="button" className="kstock-saved-research-apply" onClick={() => { close(); onApply(search.query); }}>{search.name}</button>
              <div className="kstock-saved-research-row-actions">
                <button type="button" aria-label={`${search.name} 이름 변경`} onClick={() => setEditing({ id: search.id, name: search.name })}>이름 변경</button>
                <button type="button" aria-label={`${search.name} 삭제`} onClick={() => {
                  if (removeSearch(search.id)) { setUndo(search); nameRef.current?.focus(); }
                }}>삭제</button>
              </div>
            </>}
          </li>)}
        </ul> : <p className="kstock-saved-research-empty">저장한 검색이 없습니다.</p>}
        {undo && <div className="kstock-saved-research-undo" role="status">
          <span>검색을 삭제했습니다.</span>
          <button type="button" onClick={() => { if (saveSearch(undo.name, undo.query)) setUndo(null); }}>실행 취소</button>
        </div>}
        <form className="kstock-saved-research-save" onSubmit={event => {
          event.preventDefault();
          if (saveSearch(name, query)) { setName(""); nameRef.current?.focus(); }
        }}>
          <label htmlFor={`${id}-name`}>현재 검색 저장</label>
          <div className="kstock-saved-research-input-row">
            <input ref={nameRef} id={`${id}-name`} value={name} onChange={event => setName(event.target.value)}
              maxLength={MAX_SEARCH_NAME_LENGTH} placeholder="검색 이름" autoComplete="off" />
            <button type="submit">저장</button>
          </div>
        </form>
        {error && <p className="kstock-saved-research-error" role="alert">{error}</p>}
      </div>, document.body)}
  </>;
}

export default SavedSearchMenu;
