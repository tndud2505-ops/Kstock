import { buildLeadLagActualSeries, type LeadLagActualSeries } from "@shared/components/leadLagActual";
import type { PublicSignalRow } from "@shared/types/publicSignals";
import { fetchChartHistory, type HistoryManifest } from "./chartHistory";
import { fetchPublicDataManifest } from "./publicDataMeta";
import { fetchStockChart } from "./stocksApi";

const normalizedCode = (value: string | null | undefined) => (value ?? "").trim().toUpperCase().replace(/^A/, "");

// The existing recent-chart API has no signal argument. Stop awaiting its result
// on dismissal; history requests below use native fetch cancellation as well.
function abortable<T>(request: Promise<T>, signal: AbortSignal): Promise<T> {
  signal.throwIfAborted();
  return new Promise((resolve, reject) => {
    const abort = () => reject(signal.reason);
    signal.addEventListener("abort", abort, { once: true });
    request.then(resolve, reject).finally(() => signal.removeEventListener("abort", abort));
  });
}

export async function fetchLeadLagComparison(row: PublicSignalRow, signal: AbortSignal): Promise<LeadLagActualSeries> {
  signal.throwIfAborted();
  const codes = [normalizedCode(row.leader_code), normalizedCode(row.code)];
  if (codes.some(code => !/^\d{6}$/.test(code)) || codes[0] === codes[1]) {
    throw new Error("비교할 선행·후행 종목 쌍이 없습니다");
  }
  const recent = await abortable(Promise.all(codes.map(code => fetchStockChart(code, 240))), signal);
  if (recent.some((chart, i) => normalizedCode(chart.code) !== codes[i])) {
    throw new Error("비교 차트의 종목이 요청한 종목과 다릅니다");
  }
  const manifest = await fetchPublicDataManifest(signal) as HistoryManifest | null;
  const charts = await Promise.all(recent.map((chart, i) => {
    const descriptor = manifest?.chart_history?.stocks?.[codes[i]];
    // Only absent history falls back to recent. A declared history's fetch,
    // hash, schema or recent-price mismatch must propagate, never be hidden.
    return descriptor ? fetchChartHistory(codes[i], descriptor, chart, signal) : chart;
  }));
  signal.throwIfAborted();
  return buildLeadLagActualSeries(charts[0], charts[1]);
}
