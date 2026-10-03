/** Keep a data index beneath a moving pinch midpoint, bounded by the saved bars. */
export function anchoredChartViewport(total: number, count: number, anchorIndex: number, fraction: number) {
  const shown = Math.max(1, Math.min(total, Math.round(count)));
  const start = Math.round(anchorIndex - Math.max(0, Math.min(1, fraction)) * shown + 0.5);
  return { count: shown, offset: Math.max(0, Math.min(total - shown, total - shown - start)) };
}
