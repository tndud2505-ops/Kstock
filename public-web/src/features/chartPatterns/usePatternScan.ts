import { useMemo } from "react";
import type { PublicSignalRow } from "@shared/types/publicSignals";
import { candleDateKey, type PatternAnalysis, type PatternObservation, type PatternOptions } from "./patternPresentation";
import { factsMatchRow, matchesChartSelection, type PublishedChartRow } from "./publishedAnalysis";
import { usePublishedChartIndex } from "./usePublishedChartIndex";
import { comparisonAnalysis } from "./comparisonPresentation";

/** One saved summary request; changing filters/windows never fetches stock candles. */
export function usePatternScan(rows: PublicSignalRow[], options: PatternOptions, epoch: string, refreshScanner?: () => void, comparison = false) {
  // A restored filter URL must not request the same index under an empty epoch
  // and then again when the scanner metadata arrives.
  const enabled = Boolean(epoch);
  const query = usePublishedChartIndex(enabled);
  const current = useMemo(() => {
    const results = new Map<string, PatternAnalysis<PatternObservation>>();
    const publishedRows = new Map<string, PublishedChartRow>();
    let usable = 0, insufficient = 0, invalid = 0, stale = 0, errors = 0;
    const dates: string[] = [];
    const epochMatches = !epoch || query.data?.scanner_as_of === epoch;
    if (query.data && epochMatches) for (const row of rows) {
      const published = query.data.rows[row.code];
      if (!published || !factsMatchRow(published.facts, row)) { errors += 1; continue; }
      publishedRows.set(row.code, published);
      const analysis = comparison ? comparisonAnalysis(published.comparison) : published.windows[options.lookback];
      results.set(row.code, analysis);
      if (analysis.status === "ok") usable += 1;
      else if (analysis.status === "insufficient") insufficient += 1;
      else invalid += 1;
      const date = analysis.asOf ? candleDateKey(analysis.asOf) : "";
      if (date) {
        dates.push(date);
        const iso = `${date.slice(0, 4)}-${date.slice(4, 6)}-${date.slice(6, 8)}`;
        if (Date.now() - Date.parse(`${iso}T15:30:00+09:00`) > 10 * 86400000) stale += 1;
      }
    }
    const error = Boolean(query.error || query.data && !epochMatches);
    dates.sort();
    return { results, publishedRows, usable, insufficient, invalid, stale,
      errors: error ? rows.length : errors,
      message: query.error ? (query.error instanceof Error ? query.error.message : "사전 분석 자료를 불러오지 못했습니다. 다시 불러오세요.") : !epochMatches && query.data ? "검색 스냅샷과 분석 기준이 다릅니다. 자료 갱신이 필요합니다." : errors ? "일부 종목의 분석 입력이 검색 스냅샷과 다릅니다." : "",
      firstDate: dates[0] || null, lastDate: dates[dates.length - 1] || null,
      ready: Boolean(query.data && epochMatches),
    };
  }, [query.data, query.error, rows, epoch, options.lookback, comparison]);
  return { ...current,
    total: rows.length, done: current.ready ? rows.length : 0,
    running: query.loading, paused: false,
    resume: () => { refreshScanner?.(); void query.retry(); },
    matches: (code: string) => matchesChartSelection(current.publishedRows.get(code), options, comparison),
  };
}

export type PatternScanProgress = ReturnType<typeof usePatternScan>;
