/** Research exclusion changes only the named evidence kinds, preserving score availability. */
export function applyExclusions(factors, excludedKinds, registry, aggregateEvidence) {
  for (const kind of excludedKinds) if (!registry[kind]) throw Error('Unknown excluded kind: ' + kind);
  const evidence = (factors.evidence ?? []).filter(e => !excludedKinds.includes(e.kind));
  const patterns = evidence.filter(e => e.bucket === 'pattern');
  const unavailable = patterns.some(e => registry[e.kind]?.enabledForScore && e.phase === 'unavailable');
  const chartScore = excludedKinds.length
    ? (unavailable ? null : aggregateEvidence(patterns, ['pattern'])) : factors.chartScore;
  return {evidence, chartScore, trendScore: factors.trendScore};
}
