import { useState } from "react";
import { isStockCode } from "./browserResearchStorage";
import { useBrowserResearch } from "./useBrowserResearch";
import "./savedResearch.css";

export function WatchlistButton({ code, name }: { code: string; name: string }) {
  const { watchlist, error, toggleWatchlist } = useBrowserResearch();
  const [showError, setShowError] = useState(false);
  const selected = watchlist.includes(code);
  const label = `${name || code} 관심종목 ${selected ? "해제" : "추가"}`;
  return <>
    <button type="button" className="kstock-watchlist-button" aria-label={label} title={label}
      aria-pressed={selected} disabled={!isStockCode(code)}
      onPointerDown={event => event.stopPropagation()} onPointerMove={event => event.stopPropagation()} onPointerUp={event => event.stopPropagation()}
      onClick={event => {
        event.stopPropagation();
        setShowError(!toggleWatchlist(code));
      }}>
      <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
        <path d="m12 3 2.78 5.63L21 9.54l-4.5 4.39 1.06 6.2L12 17.2l-5.56 2.93 1.06-6.2L3 9.54l6.22-.91L12 3Z" />
      </svg>
    </button>
    {showError && error && <span className="kstock-watchlist-error" role="alert"
      onPointerDown={event => event.stopPropagation()} onPointerMove={event => event.stopPropagation()} onPointerUp={event => event.stopPropagation()}>
      <span>{error}</span><button type="button" onClick={event => { event.stopPropagation(); setShowError(false); }}>닫기</button>
    </span>}
  </>;
}

export default WatchlistButton;
