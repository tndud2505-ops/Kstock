export type PublicDataManifest = {
  data_as_of?: Record<string, string | null>;
};

export function publicDataIsStale(value: string | null | undefined, maxAgeHours: number, now = Date.now()) {
  const at = value ? Date.parse(value) : NaN;
  return !Number.isFinite(at) || at > now || now - at > maxAgeHours * 60 * 60 * 1000;
}

let pendingManifest: Promise<PublicDataManifest | null> | null = null;

// Share only concurrent reads; the next request still checks the current release.
export function fetchPublicDataManifest(signal?: AbortSignal): Promise<PublicDataManifest | null> {
  if (signal?.aborted) return Promise.reject(signal.reason);
  if (!pendingManifest) {
    pendingManifest = readPublicDataManifest().finally(() => { pendingManifest = null; });
  }
  const shared = pendingManifest;
  if (!signal) return shared;
  return new Promise((resolve, reject) => {
    const abort = () => reject(signal.reason);
    signal.addEventListener("abort", abort, { once: true });
    shared.then(resolve, reject).finally(() => signal.removeEventListener("abort", abort));
  });
}

async function readPublicDataManifest(): Promise<PublicDataManifest | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15_000);
  try {
    const response = await fetch("/data/manifest.json", {
      cache: "no-store",
      signal: controller.signal,
      headers: { Accept: "application/json" },
    });
    if (!response.ok) return null;
    if (Number(response.headers.get("content-length") || 0) > 64 * 1024 * 1024) return null;
    const bytes = await response.arrayBuffer();
    if (bytes.byteLength > 64 * 1024 * 1024) return null;
    return JSON.parse(new TextDecoder().decode(bytes).replace(/^\uFEFF/, "")) as PublicDataManifest;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

export function latestPublicDataTimestamp(manifest?: PublicDataManifest | null) {
  return Object.values(manifest?.data_as_of ?? {})
    .filter((value): value is string => typeof value === "string" && publicDataDay(value) !== null)
    .sort((left, right) => Date.parse(right) - Date.parse(left))[0] ?? null;
}

function publicDataDay(value?: string | null) {
  if (!value || !Number.isFinite(Date.parse(value))) return null;
  const isoDay = value.match(/^\d{4}-\d{2}-\d{2}(?=T|$)/)?.[0];
  if (isoDay && new Date(`${isoDay}T00:00:00Z`).toISOString().slice(0, 10) !== isoDay) return null;
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit",
  }).format(new Date(value));
}

export function formatPublicDataDate(value?: string | null) {
  if (!publicDataDay(value)) return "";
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Seoul", month: "2-digit", day: "2-digit",
  }).format(new Date(value!));
}

export function formatPublicDataDateTime(value?: string | null) {
  if (!publicDataDay(value)) return "";
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "Asia/Seoul", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).format(new Date(value!));
}

export function publicDataDateMismatch(
  manifest: PublicDataManifest | null | undefined,
  pathname: string,
  pageDates: { scanner?: string | null; longterm?: string | null; anomaly?: string | null } = {},
) {
  const recentDay = publicDataDay(latestPublicDataTimestamp(manifest));

  const source = pathname === "/anomaly"
    ? pageDates.anomaly
      ? { label: "공매도 기준", at: pageDates.anomaly, maxAgeHours: 10 * 24 }
      : { label: "공매도 갱신", at: manifest?.data_as_of?.anomaly, maxAgeHours: 96 }
    : pathname === "/longterm" || pathname.startsWith("/longterm/")
      ? { label: "산업군 갱신", at: pageDates.longterm ?? manifest?.data_as_of?.longterm, maxAgeHours: 7 * 24 }
      : pathname === "/" || pathname === "/rs"
        ? { label: pathname === "/rs" ? "선행·후행 갱신" : "종목검색 갱신", at: pageDates.scanner ?? manifest?.data_as_of?.scanner, maxAgeHours: 72 }
        : null;
  const sourceDay = publicDataDay(source?.at);
  if (!source) return null;
  const stale = publicDataIsStale(source.at, source.maxAgeHours);
  return stale || sourceDay !== recentDay ? { ...source, stale } : null;
}
