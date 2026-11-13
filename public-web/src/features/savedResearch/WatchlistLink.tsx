import type { ReactNode } from "react";
import { openWatchlistWindow } from "./watchlistWindow";

export function WatchlistLink({ className, children, onOpened }: { className?: string; children?: ReactNode; onOpened?: () => void }) {
  return <a href="/watchlist" target="kstock-watchlist" rel="noopener" className={className}
    title="관심종목 새 창" aria-label="관심종목 새 창으로 열기"
    onClick={event => { if (openWatchlistWindow()) event.preventDefault(); onOpened?.(); }}>
    {children ?? <><span aria-hidden="true">☆</span><strong>관심종목 <small aria-hidden="true">↗</small></strong></>}
  </a>;
}
