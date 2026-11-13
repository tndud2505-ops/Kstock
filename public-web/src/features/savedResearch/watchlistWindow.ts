let watchlistWindow: Window | null = null;

/** Open from a user gesture. Returning false leaves the link's new-tab fallback available. */
export function openWatchlistWindow(): boolean {
  if (typeof window === "undefined") return false;
  try {
    if (watchlistWindow && !watchlistWindow.closed) {
      watchlistWindow.focus();
      return true;
    }
  } catch { watchlistWindow = null; }
  let opened: Window | null;
  try {
    const width = Math.min(1480, window.screen?.availWidth || 1480);
    const height = Math.min(920, window.screen?.availHeight || 920);
    opened = window.open("/watchlist", "kstock-watchlist", `popup=yes,width=${width},height=${height},resizable=yes,scrollbars=yes`);
  } catch { return false; }
  if (!opened) return false;
  watchlistWindow = opened;
  try { opened.opener = null; opened.focus(); } catch { /* The separate window is already open. */ }
  return true;
}
