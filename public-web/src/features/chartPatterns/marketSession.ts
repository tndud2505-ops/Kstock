export type MarketCalendar = {
  valid_from: string; valid_to: string; closed_dates: string[];
  time_zone: "Asia/Seoul"; close_minutes: number;
};

function validDate(key: unknown): key is string {
  if (typeof key !== "string" || !/^\d{8}$/.test(key)) return false;
  const date = new Date(`${key.slice(0, 4)}-${key.slice(4, 6)}-${key.slice(6)}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10).replace(/-/g, "") === key;
}
function dateOf(key: string) { return new Date(`${key.slice(0, 4)}-${key.slice(4, 6)}-${key.slice(6)}T00:00:00Z`); }
function keyOf(date: Date) { return date.toISOString().slice(0, 10).replace(/-/g, ""); }
export function validMarketCalendar(value: unknown): value is MarketCalendar {
  const c = value as MarketCalendar | null;
  return Boolean(c && c.time_zone === "Asia/Seoul" && validDate(c.valid_from) && validDate(c.valid_to)
    && c.valid_from < c.valid_to && Number.isInteger(c.close_minutes) && c.close_minutes >= 0 && c.close_minutes < 1440
    && Array.isArray(c.closed_dates) && c.closed_dates.every(validDate));
}
function isSession(date: Date, calendar: MarketCalendar) {
  return date.getUTCDay() !== 0 && date.getUTCDay() !== 6 && !calendar.closed_dates.includes(keyOf(date));
}
export function latestCompletedSession(calendar: unknown, now = new Date()): string | null {
  if (!validMarketCalendar(calendar) || !Number.isFinite(now.getTime())) return null;
  const kst = new Date(now.getTime() + 9 * 60 * 60 * 1000);
  const today = keyOf(kst);
  if (today < calendar.valid_from || today > calendar.valid_to) return null;
  const candidate = dateOf(today);
  if (kst.getUTCHours() * 60 + kst.getUTCMinutes() < calendar.close_minutes || !isSession(candidate, calendar)) candidate.setUTCDate(candidate.getUTCDate() - 1);
  while (keyOf(candidate) >= calendar.valid_from) {
    if (isSession(candidate, calendar)) return keyOf(candidate);
    candidate.setUTCDate(candidate.getUTCDate() - 1);
  }
  return null;
}
export function sessionLag(actual: string | null, expected: string | null, calendar: unknown): number | null {
  if (!validMarketCalendar(calendar) || !validDate(actual) || !validDate(expected)
    || actual < calendar.valid_from || expected > calendar.valid_to || actual > expected) return null;
  let lag = 0;
  const date = dateOf(actual);
  while (keyOf(date) < expected) {
    date.setUTCDate(date.getUTCDate() + 1);
    if (isSession(date, calendar)) lag += 1;
  }
  return lag;
}

export function confirmedPublicationLag(actual: string | null, latestSession: string | null, calendar: unknown, scannerAsOf: string | null): number | null {
  // Compare with the session covered by the published scan, not with a close
  // that happened after that scan and may still be awaiting collection.
  const scannedSession = scannerAsOf ? latestCompletedSession(calendar, new Date(scannerAsOf)) : null;
  return scannedSession && latestSession && scannedSession <= latestSession
    ? sessionLag(actual, scannedSession, calendar) : null;
}

export function dailyFreshnessLabel(actual: string | null, expected: string | null, calendar: unknown): string | null {
  if (!expected || !validMarketCalendar(calendar)) return "최신성 확인 불가";
  const lag = sessionLag(actual, expected, calendar);
  if (lag === null) return "일봉 기준일 확인 필요";
  return lag > 0 ? `${lag}거래일 지연` : null;
}
