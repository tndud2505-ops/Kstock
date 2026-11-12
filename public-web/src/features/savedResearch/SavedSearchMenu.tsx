import { useEffect, useId, useRef, useState } from "react";
import { MAX_SEARCH_NAME_LENGTH, type SavedSearch } from "./browserResearchStorage";
import { useBrowserResearch } from "./useBrowserResearch";
import "./savedResearch.css";

export function SavedSearchMenu({ query, onApply, canSave = true }: {
  query: string; onApply: (query: string) => void; canSave?: boolean;
}) {
  const { searches, error, saveSearch, renameSearch, removeSearch } = useBrowserResearch();
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<{ id: string; name: string } | null>(null);
  const [undo, setUndo] = useState<SavedSearch | null>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const renameRef = useRef<HTMLInputElement>(null);
  const id = useId();
  useEffect(() => { if (editing) { renameRef.current?.focus(); renameRef.current?.select(); } }, [editing?.id]);

  return <section className="kstock-saved-research-manager" aria-label="저장 필터" aria-describedby={`${id}-storage`}
    onKeyDown={event => {
      if (event.key === "Escape" && editing) {
        event.preventDefault(); event.stopPropagation(); setEditing(null); nameRef.current?.focus();
      }
    }}>
        <p id={`${id}-storage`} className="kstock-saved-research-note">이 브라우저에 저장</p>
        {searches.length > 0 ? <ul className="kstock-saved-research-list">
          {searches.map(search => <li key={search.id}>
            {editing?.id === search.id ? <form className="kstock-saved-research-rename" onSubmit={event => {
              event.preventDefault();
              if (renameSearch(search.id, editing.name)) { setEditing(null); nameRef.current?.focus(); }
            }}>
              <label className="kstock-saved-research-sr-only" htmlFor={`${id}-rename`}>필터 이름 변경</label>
              <input ref={renameRef} id={`${id}-rename`} value={editing.name} maxLength={MAX_SEARCH_NAME_LENGTH}
                onChange={event => setEditing({ id: search.id, name: event.target.value })} autoComplete="off" />
              <div className="kstock-saved-research-row-actions">
                <button type="submit">변경</button>
                <button type="button" onClick={() => { setEditing(null); nameRef.current?.focus(); }}>취소</button>
              </div>
            </form> : <>
              <button type="button" className="kstock-saved-research-apply" onClick={() => onApply(search.query)}>{search.name}</button>
              <div className="kstock-saved-research-row-actions">
                <button type="button" aria-label={`${search.name} 이름 변경`} onClick={() => setEditing({ id: search.id, name: search.name })}>이름 변경</button>
                <button type="button" aria-label={`${search.name} 삭제`} onClick={() => {
                  if (removeSearch(search.id)) { setUndo(search); nameRef.current?.focus(); }
                }}>삭제</button>
              </div>
            </>}
          </li>)}
        </ul> : <p className="kstock-saved-research-empty">저장한 필터가 없습니다.</p>}
        {undo && <div className="kstock-saved-research-undo" role="status">
          <span>필터를 삭제했습니다.</span>
          <button type="button" onClick={() => { if (saveSearch(undo.name, undo.query)) { setUndo(null); nameRef.current?.focus(); } }}>실행 취소</button>
        </div>}
        <form className="kstock-saved-research-save" onSubmit={event => {
          event.preventDefault();
          if (canSave && saveSearch(name, query)) { setName(""); nameRef.current?.focus(); }
        }}>
          <label htmlFor={`${id}-name`}>현재 필터 저장</label>
          <div className="kstock-saved-research-input-row">
            <input ref={nameRef} id={`${id}-name`} value={name} onChange={event => setName(event.target.value)}
              maxLength={MAX_SEARCH_NAME_LENGTH} placeholder="필터 이름" autoComplete="off" />
            <button type="submit" disabled={!canSave}>저장</button>
          </div>
          {!canSave && <p className="kstock-saved-research-error" role="status">필터의 기준값을 확인한 뒤 저장하세요.</p>}
        </form>
        {error && <p className="kstock-saved-research-error" role="alert">{error}</p>}
  </section>;
}

export default SavedSearchMenu;
