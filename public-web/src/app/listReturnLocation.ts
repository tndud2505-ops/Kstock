// Remembers the last list screen in this tab so a stock detail page can return to it,
// including entries from plain links that carry no router state.
const LAST_LIST_KEY = "kstock-last-list-location";

const LIST_LABELS: Array<[(pathname: string) => boolean, string]> = [
  [pathname => pathname === "/" || pathname === "/scanner", "종목검색"],
  [pathname => pathname === "/longterm" || pathname.startsWith("/longterm/"), "산업"],
  [pathname => pathname === "/anomaly", "공매도"],
  [pathname => pathname === "/rs", "선행·후행"],
];

export function listLocationLabel(location: string): string | null {
  const pathname = location.split(/[?#]/)[0] || "/";
  return LIST_LABELS.find(([matches]) => matches(pathname))?.[1] ?? null;
}

export function isInternalPath(value: unknown): value is string {
  return typeof value === "string" && value.startsWith("/") && !value.startsWith("//");
}

export function rememberListLocation(pathname: string, search: string) {
  const location = `${pathname}${search}`;
  if (!listLocationLabel(location)) return;
  try { window.sessionStorage.setItem(LAST_LIST_KEY, location); } catch { /* Storage is optional. */ }
}

export function readListLocation(): string | null {
  try {
    const value = window.sessionStorage.getItem(LAST_LIST_KEY);
    return isInternalPath(value) && listLocationLabel(value) ? value : null;
  } catch { return null; }
}
