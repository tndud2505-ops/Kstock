import type { PublicStockChart } from "@shared/types/publicStocks";
import { fetchPublicDataManifest } from "./publicDataMeta";

export const FIVE_YEAR_PERIOD = 1827;
export type HistoryDescriptor = { path: string; sha256: string; bytes: number; start: string; end: string; bars: number };
export type HistoryManifest = { chart_history?: { stocks: Record<string, HistoryDescriptor> } };

export async function fetchHistoryManifest(): Promise<HistoryManifest> {
  const manifest = await fetchPublicDataManifest();
  if (!manifest) throw new Error("과거 자료 목록을 불러오지 못했습니다");
  return manifest as HistoryManifest;
}

const dateKey = (date: string) => date.replace(/-/g, "").slice(0, 8);
const fields = ["open", "high", "low", "close", "volume"] as const;

export function validateHistory(payload: PublicStockChart, code: string, descriptor: HistoryDescriptor, recent: PublicStockChart): PublicStockChart {
  const candles = payload.candles;
  if (payload.code !== code || !Array.isArray(candles) || candles.length !== descriptor.bars
      || candles[0]?.date !== descriptor.start || candles[candles.length - 1]?.date !== descriptor.end
      || descriptor.end !== dateKey(recent.candles?.[recent.candles.length - 1]?.date || "")) throw new Error("과거 자료와 최근 차트의 기준일이 다릅니다");
  const byDate = new Map(candles.map((bar) => [dateKey(bar.date), bar]));
  if (candles.some((bar, index) => !/^\d{8}$/.test(bar.date) || index > 0 && bar.date <= candles[index - 1].date
      || fields.some((key) => typeof bar[key] !== "number" || !Number.isFinite(bar[key]) || bar[key]! < 0)
      || bar.close! <= 0 || bar.high! < Math.max(bar.open!, bar.close!, bar.low!) || bar.low! > Math.min(bar.open!, bar.close!)))
    throw new Error("과거 일봉 자료를 확인할 수 없습니다");
  if (recent.candles?.some((bar) => fields.some((key) => byDate.get(dateKey(bar.date))?.[key] !== bar[key])))
    throw new Error("과거 자료와 최근 차트의 가격이 다릅니다");
  return { ...payload, static_fallback: true };
}

export async function fetchChartHistory(code: string, descriptor: HistoryDescriptor, recent: PublicStockChart, signal?: AbortSignal) {
  if (!/^\d{6}$/.test(code) || !/^[a-f0-9]{64}$/.test(descriptor.sha256)
      || descriptor.path !== `data/chart-history/${code}-${descriptor.sha256}.json`
      || descriptor.bytes <= 0 || descriptor.bytes > 4 * 1024 * 1024) throw new Error("과거 자료 경로를 확인할 수 없습니다");
  const response = await fetch(`/${descriptor.path}`, { signal });
  if (!response.ok) throw new Error("5년 자료를 불러오지 못했습니다");
  const bytes = await response.arrayBuffer();
  const hash = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), (b) => b.toString(16).padStart(2, "0")).join("");
  if (bytes.byteLength !== descriptor.bytes || hash !== descriptor.sha256) throw new Error("5년 자료 검증에 실패했습니다");
  return validateHistory(JSON.parse(new TextDecoder().decode(bytes)), code, descriptor, recent);
}
