export type LeadLagExample = {
  leader: number[];
  follower: number[];
  lag: number;
  correlation: number;
};

function normalize(values: number[]): number[] {
  const mean = values.reduce((sum, value) => sum + value, 0) / values.length;
  const centered = values.map((value) => value - mean);
  const deviation = Math.sqrt(
    centered.reduce((sum, value) => sum + value * value, 0) / values.length,
  );
  return centered.map((value) => value / deviation);
}

/**
 * One synthetic example, not a reconstruction: R does not determine a history.
 * Plot leader[i] at i and follower[i] at i + lag; arrays are already aligned.
 * At least three samples are needed for two independent centered directions.
 */
export function buildLeadLagExample(
  lag: number,
  correlation: number,
  size = 24,
): LeadLagExample | null {
  if (
    !Number.isInteger(lag) || lag < 1 || lag > 5
    || !Number.isFinite(correlation) || correlation < -1 || correlation > 1
    || !Number.isSafeInteger(size) || size < 3
  ) {
    return null;
  }

  const leader = normalize(Array.from({ length: size }, (_, i) => (
    Math.sin(i * 1.79 + 0.4)
    + 0.7 * Math.cos(i * 0.67)
    + 0.4 * Math.sin(i * i * 0.31 + 0.2)
  )));
  const independent = Array.from({ length: size }, (_, i) => (
    Math.cos(i * 2.43 + 0.8)
    + 0.6 * Math.sin(i * 0.91 + 1.2)
    + 0.3 * Math.cos(i * i * 0.57)
  ));
  const mean = independent.reduce((sum, value) => sum + value, 0) / size;
  const centered = independent.map((value) => value - mean);
  const projection = centered.reduce(
    (sum, value, i) => sum + value * leader[i], 0,
  ) / size;
  const orthogonal = normalize(centered.map((value, i) => value - projection * leader[i]));
  const independentWeight = Math.sqrt(1 - correlation * correlation);
  const follower = leader.map(
    (value, i) => correlation * value + independentWeight * orthogonal[i],
  );

  return { leader, follower, lag, correlation };
}
