import type { PublicStockChart } from "../types/publicStocks";

export type LeadLagActualSeries = {
  dates: string[];
  leader: (number | null)[];
  follower: (number | null)[];
};

function closesByDate(chart: PublicStockChart): Map<string, number | null> {
  const closes = new Map<string, number | null>();
  for (const candle of chart.candles ?? []) {
    const raw = candle.date;
    const date = /^\d{8}$/.test(raw)
      ? `${raw.slice(0, 4)}-${raw.slice(4, 6)}-${raw.slice(6, 8)}`
      : raw;
    const parsed = new Date(`${date}T00:00:00Z`);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !Number.isFinite(parsed.getTime())
      || parsed.toISOString().slice(0, 10) !== date || closes.has(date)) {
      throw new Error("비교 차트의 일봉 날짜가 올바르지 않습니다");
    }
    const close = candle.close;
    closes.set(date, typeof close === "number" && Number.isFinite(close) && close > 0 ? close : null);
  }
  return closes;
}

function dailyReturn(closes: Map<string, number | null>, date: string, previousDate?: string): number | null {
  const current = closes.get(date);
  const previous = previousDate ? closes.get(previousDate) : null;
  if (typeof current !== "number" || typeof previous !== "number") return null;
  const value = (current / previous - 1) * 100;
  return Number.isFinite(value) ? value : null;
}

/**
 * Raw daily returns (%) on the same union calendar, with no lag shift or industry
 * adjustment. These curves do not reconstruct the published pair coefficient R.
 */
export function buildLeadLagActualSeries(
  leader: PublicStockChart,
  follower: PublicStockChart,
): LeadLagActualSeries {
  const leaderCloses = closesByDate(leader);
  const followerCloses = closesByDate(follower);
  const calendar = [...new Set([...leaderCloses.keys(), ...followerCloses.keys()])].sort();
  const start = Math.max(0, calendar.length - 120);
  const dates = calendar.slice(start);
  // Use the previous UNION date, including the one just outside the viewport.
  // Missing/suspended bars break both their own return and the next day's return.
  const leaderReturns = dates.map((date, i) => dailyReturn(leaderCloses, date, calendar[start + i - 1]));
  const followerReturns = dates.map((date, i) => dailyReturn(followerCloses, date, calendar[start + i - 1]));
  if (leaderReturns.filter((value, i) => value !== null && followerReturns[i] !== null).length < 2) {
    throw new Error("같은 날짜의 일간 수익률이 2개 이상 필요합니다");
  }
  return { dates, leader: leaderReturns, follower: followerReturns };
}
