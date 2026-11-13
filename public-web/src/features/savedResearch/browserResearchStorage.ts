export type SavedSearch = { id: string; name: string; query: string };
export type BrowserResearchSnapshot = {
  watchlist: string[];
  searches: SavedSearch[];
  error: string | null;
};
export type BrowserResearchMutation = BrowserResearchSnapshot & { success: boolean };

export const BROWSER_RESEARCH_STORAGE_KEY = "kstock.saved-research.v1";
export const BROWSER_RESEARCH_CHANGE_EVENT = "kstock:saved-research-change";
export const MAX_SEARCH_NAME_LENGTH = 120;
export const MAX_SEARCH_QUERY_LENGTH = 32768;

const damagedStorage = "저장된 목록을 읽지 못했습니다. 기존 내용은 그대로 보관됩니다.";
const unavailableStorage = "브라우저 저장소에 접근할 수 없습니다. 브라우저 설정을 확인해 주세요.";
const failedWrite = "저장하지 못했습니다. 브라우저 저장 공간과 설정을 확인해 주세요.";
const invalidQuery = "검색 조건만 저장할 수 있습니다. 전체 주소 대신 현재 검색을 저장해 주세요.";
const emptySnapshot = (): BrowserResearchSnapshot => ({ watchlist: [], searches: [], error: null });
const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);
export const isStockCode = (value: unknown): value is string => typeof value === "string" && /^\d{6}$/.test(value);

function searchName(value: unknown): string | null {
  if (typeof value !== "string" || /[\u0000-\u001f\u007f]/.test(value)) return null;
  const name = value.trim();
  return name.length > 0 && name.length <= MAX_SEARCH_NAME_LENGTH ? name : null;
}
const nameKey = (name: string) => name.normalize("NFC").toLowerCase();

/** Accept query parameters only; keep ordering/repeated filters and remove pagination. */
export function normalizeSavedSearchQuery(value: unknown): string | null {
  if (typeof value !== "string" || value.length > MAX_SEARCH_QUERY_LENGTH || /[\u0000-\u001f\u007f#\\]/.test(value)) return null;
  const query = value.startsWith("?") ? value.slice(1) : value;
  if (!query) return "";
  if (/^[a-z][a-z\d+.-]*:/i.test(query) || query.startsWith("/") || /%(?![a-f\d]{2})/i.test(query)) return null;
  try { decodeURIComponent(query); } catch { return null; }
  if (query.split("&").some(part => !part || !part.includes("="))) return null;
  const params = new URLSearchParams(query);
  for (const key of params.keys()) {
    if (!/^[a-z][a-z\d_.-]*$/i.test(key)) return null;
  }
  params.delete("page");
  const normalized = params.toString();
  return normalized.length <= MAX_SEARCH_QUERY_LENGTH ? normalized : null;
}

/** Partial valid data remains visible, but damaged/future data is never overwritten. */
export function parseBrowserResearch(raw: string | null): BrowserResearchSnapshot {
  const snapshot = emptySnapshot();
  if (raw === null) return snapshot;
  let value: unknown;
  try { value = JSON.parse(raw); } catch { return { ...snapshot, error: damagedStorage }; }
  if (!isRecord(value)) return { ...snapshot, error: damagedStorage };
  let damaged = value.version !== 1 || !Array.isArray(value.watchlist) || !Array.isArray(value.searches)
    || Object.keys(value).some(key => !["version", "watchlist", "searches"].includes(key));
  const codes = new Set<string>();
  if (Array.isArray(value.watchlist)) {
    for (const code of value.watchlist) {
      if (!isStockCode(code) || codes.has(code)) { damaged = true; continue; }
      codes.add(code);
      snapshot.watchlist.push(code);
    }
  }
  const ids = new Set<string>(), names = new Set<string>();
  if (Array.isArray(value.searches)) {
    for (const item of value.searches) {
      if (!isRecord(item)) { damaged = true; continue; }
      const name = searchName(item.name), query = normalizeSavedSearchQuery(item.query);
      if (typeof item.id !== "string" || !/^[a-z\d_-]{1,128}$/i.test(item.id) || ids.has(item.id) || name === null || query === null) {
        damaged = true;
        continue;
      }
      if (names.has(nameKey(name)) || Object.keys(item).some(key => !["id", "name", "query"].includes(key))) damaged = true;
      ids.add(item.id);
      names.add(nameKey(name));
      snapshot.searches.push({ id: item.id, name, query });
    }
  }
  snapshot.error = damaged ? damagedStorage : null;
  return snapshot;
}

export function readBrowserResearch(): BrowserResearchSnapshot {
  if (typeof window === "undefined") return emptySnapshot();
  try { return parseBrowserResearch(window.localStorage.getItem(BROWSER_RESEARCH_STORAGE_KEY)); }
  catch { return { ...emptySnapshot(), error: unavailableStorage }; }
}

export function subscribeBrowserResearch(listener: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const storageChanged = (event: StorageEvent) => {
    if (event.key !== BROWSER_RESEARCH_STORAGE_KEY && event.key !== null) return;
    try { if (event.storageArea && event.storageArea !== window.localStorage) return; } catch { /* Re-read to surface denied access. */ }
    listener();
  };
  window.addEventListener(BROWSER_RESEARCH_CHANGE_EVENT, listener);
  window.addEventListener("storage", storageChanged);
  return () => {
    window.removeEventListener(BROWSER_RESEARCH_CHANGE_EVENT, listener);
    window.removeEventListener("storage", storageChanged);
  };
}

function mutate(update: (current: BrowserResearchSnapshot) => string | void): BrowserResearchMutation {
  // Read for every operation, never from a mounted component's potentially stale copy.
  const current = readBrowserResearch();
  if (typeof window === "undefined") return { ...current, error: unavailableStorage, success: false };
  if (current.error) return { ...current, success: false };
  const next = { ...current, watchlist: [...current.watchlist], searches: current.searches.map(search => ({ ...search })) };
  const error = update(next);
  if (error) return { ...current, error, success: false };
  try {
    window.localStorage.setItem(BROWSER_RESEARCH_STORAGE_KEY, JSON.stringify({ version: 1, watchlist: next.watchlist, searches: next.searches }));
  } catch { return { ...current, error: failedWrite, success: false }; }
  // A notification error cannot undo a successful synchronous storage write.
  try { window.dispatchEvent(new CustomEvent(BROWSER_RESEARCH_CHANGE_EVENT)); } catch { /* Persistence already succeeded. */ }
  return { ...next, error: null, success: true };
}

export function toggleBrowserWatchlist(code: string): BrowserResearchMutation {
  return mutate(current => {
    if (!isStockCode(code)) return "관심종목에는 6자리 종목 코드만 저장할 수 있습니다.";
    current.watchlist = current.watchlist.includes(code) ? current.watchlist.filter(item => item !== code) : [...current.watchlist, code];
  });
}

/** Add/remove express the user's intent even when another window changed the list. */
export function addBrowserWatchlist(code: string): BrowserResearchMutation {
  return mutate(current => {
    if (!isStockCode(code)) return "관심종목에는 6자리 종목 코드만 저장할 수 있습니다.";
    if (!current.watchlist.includes(code)) current.watchlist.push(code);
  });
}

export function removeBrowserWatchlist(code: string): BrowserResearchMutation {
  return mutate(current => {
    if (!isStockCode(code)) return "관심종목에는 6자리 종목 코드만 저장할 수 있습니다.";
    current.watchlist = current.watchlist.filter(item => item !== code);
  });
}

export function saveBrowserSearch(nameInput: string, queryInput: string): BrowserResearchMutation {
  return mutate(current => {
    const name = searchName(nameInput), query = normalizeSavedSearchQuery(queryInput);
    if (name === null) return `검색 이름을 1~${MAX_SEARCH_NAME_LENGTH}자로 입력해 주세요.`;
    if (query === null) return invalidQuery;
    if (current.searches.some(search => nameKey(search.name) === nameKey(name))) return "같은 이름의 검색이 있습니다. 다른 이름을 입력해 주세요.";
    let id: string;
    do { id = globalThis.crypto?.randomUUID?.() ?? `s_${Date.now().toString(36)}_${Math.random().toString(36).slice(2)}`; }
    while (current.searches.some(search => search.id === id));
    current.searches.push({ id, name, query });
  });
}

export function renameBrowserSearch(id: string, nameInput: string): BrowserResearchMutation {
  return mutate(current => {
    const name = searchName(nameInput), saved = current.searches.find(search => search.id === id);
    if (!saved) return "이 검색은 이미 삭제되었습니다.";
    if (name === null) return `검색 이름을 1~${MAX_SEARCH_NAME_LENGTH}자로 입력해 주세요.`;
    if (current.searches.some(search => search.id !== id && nameKey(search.name) === nameKey(name))) return "같은 이름의 검색이 있습니다. 다른 이름을 입력해 주세요.";
    saved.name = name;
  });
}

export function removeBrowserSearch(id: string): BrowserResearchMutation {
  return mutate(current => {
    if (!current.searches.some(search => search.id === id)) return "이 검색은 이미 삭제되었습니다.";
    current.searches = current.searches.filter(search => search.id !== id);
  });
}
