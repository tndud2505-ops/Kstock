import { useCallback, useEffect, useState } from "react";
import {
  readBrowserResearch, subscribeBrowserResearch, toggleBrowserWatchlist,
  saveBrowserSearch, renameBrowserSearch, removeBrowserSearch,
  type BrowserResearchMutation,
} from "./browserResearchStorage";

export function useBrowserResearch() {
  const [snapshot, setSnapshot] = useState(readBrowserResearch);
  useEffect(() => {
    const refresh = () => setSnapshot(readBrowserResearch());
    const unsubscribe = subscribeBrowserResearch(refresh);
    refresh(); // Covers changes between render and subscription, including hydration.
    return unsubscribe;
  }, []);
  const finish = useCallback((result: BrowserResearchMutation): boolean => {
    setSnapshot({ watchlist: result.watchlist, searches: result.searches, error: result.error });
    return result.success;
  }, []);
  const toggleWatchlist = useCallback((code: string) => finish(toggleBrowserWatchlist(code)), [finish]);
  const saveSearch = useCallback((name: string, query: string) => finish(saveBrowserSearch(name, query)), [finish]);
  const renameSearch = useCallback((id: string, name: string) => finish(renameBrowserSearch(id, name)), [finish]);
  const removeSearch = useCallback((id: string) => finish(removeBrowserSearch(id)), [finish]);
  return { ...snapshot, toggleWatchlist, saveSearch, renameSearch, removeSearch };
}
