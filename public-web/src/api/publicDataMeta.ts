export type PublicDataManifest = {
  data_as_of?: Record<string, string | null>;
};

export async function fetchPublicDataManifest(): Promise<PublicDataManifest | null> {
  try {
    const response = await fetch("/data/manifest.json", {
      cache: "no-store",
      headers: { Accept: "application/json" },
    });
    if (!response.ok) return null;
    return await response.json() as PublicDataManifest;
  } catch {
    return null;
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
  if (!recentDay) return null;

  const source = pathname === "/anomaly"
    ? pageDates.anomaly
      ? { label: "공매도 기준", at: pageDates.anomaly }
      : { label: "공매도 갱신", at: manifest?.data_as_of?.anomaly }
    : pathname === "/longterm" || pathname.startsWith("/longterm/")
      ? { label: "산업군 갱신", at: pageDates.longterm ?? manifest?.data_as_of?.longterm }
      : pathname === "/" || pathname === "/rs"
        ? { label: pathname === "/rs" ? "선행·후행 갱신" : "종목검색 갱신", at: pageDates.scanner ?? manifest?.data_as_of?.scanner }
        : null;
  const sourceDay = publicDataDay(source?.at);
  return source && sourceDay && sourceDay !== recentDay ? source : null;
}
