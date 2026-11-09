/** Reserve vertical space for price captions, highest price first. */
export function priceCaptionYRange(
  heights: readonly number[], index: number, top: number, bottom: number,
  previousBottom?: number,
): { min: number; max: number } {
  const total = heights.reduce((sum, height) => sum + height, 0);
  const gap = 6;
  if (total + gap * (heights.length - 1) > bottom - top) {
    // An overcrowded chart cannot fit every caption without overlap. Keep
    // readable sizes and price order; horizontal placement still avoids ink.
    const tallest = Math.max(...heights);
    const start = top + tallest / 2;
    const span = Math.max(0, bottom - top - tallest);
    const center = start + span * index / Math.max(1, heights.length - 1);
    const y = center - heights[index] / 2;
    return { min: y, max: y };
  }
  const remaining = heights.slice(index).reduce((sum, height) => sum + height, 0)
    + gap * (heights.length - index - 1);
  return { min: previousBottom === undefined ? top : previousBottom + gap, max: bottom - remaining };
}
