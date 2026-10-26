import type { PeriodCandle } from "../../../../ui-shared/components/chartTimeframe";
import { analyzeGeometryWindow } from "./classicPatterns.ts";

/** Shared by the public data factory and detail view; never returns a score. */
export function analyzeClosedPeriodPatterns(candles: PeriodCandle[]) {
  const closed = candles.filter(bar => bar.complete);
  const lookback = closed.length >= 120 ? 120 : closed.length >= 60 ? 60 : 40;
  const analysis = analyzeGeometryWindow(closed, lookback);
  const seen = new Set<string>();
  analysis.matches = analysis.matches.filter(match => {
    if (match.barsAgo >= 20 || seen.has(match.kind)) return false;
    seen.add(match.kind); return true;
  });
  return { closed, lookback, analysis };
}
