import { Children, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { MAX_SEARCH_NAME_LENGTH, readBrowserResearch, type SavedSearch } from "./browserResearchStorage";
import { useBrowserResearch } from "./useBrowserResearch";
import "./savedResearch.css";

export function SavedCombinationSave({ query, canSave, onSaved }: {
  query: string; canSave: boolean; onSaved: (search: SavedSearch) => void;
}) {
  const { error, saveSearch } = useBrowserResearch();
  const [name, setName] = useState("");
  const [savedName, setSavedName] = useState("");
  const id = useId();
  return <form className="kstock-combination-save" onSubmit={event => {
    event.preventDefault();
    if (!canSave || !saveSearch(name, query)) return;
    const search = readBrowserResearch().searches.find(item => item.name === name.trim());
    if (search) { onSaved(search); setSavedName(search.name); setName(""); }
  }}>
    <label htmlFor={`${id}-name`}>조합 이름</label>
    <input id={`${id}-name`} value={name} onChange={event => { setName(event.target.value); setSavedName(""); }}
      maxLength={MAX_SEARCH_NAME_LENGTH} placeholder="새 조합 이름" autoComplete="off" title="현재 선택을 이 브라우저에 저장합니다." />
    <button type="submit" disabled={!canSave || !name.trim()}>저장</button>
    {error && <span className="kstock-saved-research-error" role="alert">{error}</span>}
    {savedName && !error && <span className="kstock-combination-save-status" role="status">{savedName} 저장됨</span>}
  </form>;
}

/** Defaults and browser v1 searches share one catalog. Loading only changes the dialog draft. */
export function SavedSearchMenu({ onApply, searchTerm = "", selectedId, modified = false, children }: {
  onApply: (query: string, search: SavedSearch) => void; searchTerm?: string; selectedId?: string; modified?: boolean; children?: ReactNode;
}) {
  const { searches, error, saveSearch, renameSearch, removeSearch } = useBrowserResearch();
  const [editing, setEditing] = useState<{ id: string; name: string } | null>(null);
  const [undo, setUndo] = useState<SavedSearch | null>(null);
  const renameRef = useRef<HTMLInputElement>(null);
  const catalogRef = useRef<HTMLDivElement>(null);
  const id = useId();
  const term = searchTerm.trim().normalize("NFKC").toLowerCase();
  const visibleSearches = searches.filter(search => search.name.normalize("NFKC").toLowerCase().includes(term));
  const focusCatalog = () => catalogRef.current?.focus();
  useEffect(() => { if (editing) { renameRef.current?.focus(); renameRef.current?.select(); } }, [editing?.id]);

  return <div className="kstock-saved-research-manager" onKeyDown={event => {
    if (event.key === "Escape" && editing) {
      event.preventDefault(); event.stopPropagation(); setEditing(null); focusCatalog();
    }
  }}>
    {error && <p className="kstock-saved-research-error" role="alert">{error}</p>}
    <div ref={catalogRef} className="condition-combination-catalog" role="group" aria-label="저장된 조합" tabIndex={-1}>
      {children}
      {visibleSearches.map(search => <div className={`condition-recommendation-choice${selectedId === search.id ? " is-selected" : ""}`} key={search.id}>
        {editing?.id === search.id ? <form className="kstock-saved-research-rename" onSubmit={event => {
          event.preventDefault();
          if (renameSearch(search.id, editing.name)) { setEditing(null); focusCatalog(); }
        }}>
          <label className="kstock-saved-research-sr-only" htmlFor={`${id}-rename`}>조합 이름 변경</label>
          <input ref={renameRef} id={`${id}-rename`} value={editing.name} maxLength={MAX_SEARCH_NAME_LENGTH}
            onChange={event => setEditing({ id: search.id, name: event.target.value })} autoComplete="off" />
          <div className="kstock-saved-research-row-actions"><button type="submit">변경</button>
            <button type="button" onClick={() => { setEditing(null); focusCatalog(); }}>취소</button></div>
        </form> : <>
          <button type="button" className="condition-recommendation-toggle" aria-label={search.name}
            aria-pressed={selectedId === search.id} onClick={() => onApply(search.query, search)}>
            <span><strong>{search.name}{selectedId === search.id && modified ? " · 수정됨" : ""}</strong><small>내 조합</small></span>
            <span className="condition-recommendation-mark" aria-hidden="true">{selectedId === search.id ? "✓" : "+"}</span>
          </button>
          <details className="kstock-combination-actions"><summary aria-label={`${search.name} 관리`}>관리</summary>
            <div className="kstock-saved-research-row-actions">
              <button type="button" aria-label={`${search.name} 이름 변경`} onClick={() => setEditing({ id: search.id, name: search.name })}>이름 변경</button>
              <button type="button" aria-label={`${search.name} 삭제`} onClick={() => {
                if (removeSearch(search.id)) { setUndo(search); focusCatalog(); }
              }}>삭제</button>
            </div>
          </details>
        </>}
      </div>)}
    </div>
    {!Children.count(children) && !visibleSearches.length && <p className="kstock-saved-research-empty" role="status">일치하는 조합이 없습니다.</p>}
    {undo && <div className="kstock-saved-research-undo" role="status"><span>{undo.name} 삭제됨</span>
      <button type="button" onClick={() => {
        if (saveSearch(undo.name, undo.query)) { setUndo(null); focusCatalog(); }
      }}>실행 취소</button>
    </div>}
  </div>;
}

export default SavedSearchMenu;
