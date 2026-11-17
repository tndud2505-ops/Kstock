export type LeadLagExample = {
  leader: number[];
  follower: number[];
  lag: number;
  correlation: number;
};

export type LeadLagExampleState =
  | 'leader'
  | 'waiting'
  | 'reaction_start'
  | 'caught_up'
  | 'relationship_unconfirmed'
  | 'relationship_departed'
  | 'insufficient_sample';

export type LeadLagStateExample = LeadLagExample & {
  leaderPath: number[];
  followerPath: (number | null)[];
  recentStart: number;
};

export type LeadLagFollowEvent = {
  start: number;
  end: number;
  direction: 'up' | 'down';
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

/** Illustration coordinates only: these amplitudes are not classifier thresholds. */
function recentResponse(state: LeadLagExampleState, progress: number): number {
  switch (state) {
    case 'leader': return 0.35 + 0.4 * Math.sin(Math.PI * progress) + 0.15 * progress;
    case 'waiting': return 0;
    case 'reaction_start': return 1.2 * progress ** 2;
    case 'caught_up': return 1.3 * (1 - progress) ** 2 + 0.12;
    case 'relationship_unconfirmed': return 0.08 + 0.35 * Math.sin(2 * Math.PI * progress);
    case 'relationship_departed': return -0.12 - 0.9 * progress;
    case 'insufficient_sample': return 0.12 + 0.25 * Math.cos(Math.PI * progress);
  }
}

function cumulative(returns: number[]): number[] {
  let total = 0;
  return returns.map((value) => (total += value));
}

/**
 * Deterministic, state-conditioned illustration, never an inferred price history.
 *
 * Anchor the follower's daily shape so a flat ending/turn/catch-up survives every
 * R, then mix the aligned leader: A = mean(B) + sd(B) * (R*x + sqrt(1-R²)*z),
 * where x is standardized B and z is centered, unit variance and orthogonal to x.
 * Hence Pearson(A, B) = R, including negative R. Positive R makes A's pattern
 * appear first on the calendar because B is plotted lag observations later.
 * This is symmetric correlation algebra, not a claim that B predicts A.
 *
 * Paths sum daily relative movements from a common zero BEFORE each series'
 * first observation; they are additive illustration units, not compounded prices.
 * Both end NOW at size + lag - 1. Only A[0..size-1] participates in paired R;
 * A's latest lag increments have no observed future B partner and are excluded.
 * recentStart is a calendar index, including the initial missing follower ticks.
 *
 * No R implies no example. A finite R for insufficient_sample does not establish
 * sufficient evidence: the renderer still owns its missing-data schematic. High R
 * for unconfirmed stays high; no event counts or failure reasons are inferred.
 * At |R|=1 the aligned vectors must be affine copies: in particular a departed
 * example cannot also have opposite recent aligned returns at R=1. Unpaired
 * current movement can separate the calendar paths, but proves no classifier state.
 */
export function buildLeadLagStateExample(
  lag: number,
  correlation: number,
  state: LeadLagExampleState,
  size = 40,
): LeadLagStateExample | null {
  if (
    !Number.isInteger(lag) || lag < 1 || lag > 5
    || !Number.isFinite(correlation) || correlation < -1 || correlation > 1
    || !Number.isSafeInteger(size) || size < 3
    || ![
      'leader', 'waiting', 'reaction_start', 'caught_up',
      'relationship_unconfirmed', 'relationship_departed', 'insufficient_sample',
    ].includes(state)
  ) {
    return null;
  }

  // Short requested drawings retain exact R but cannot depict an eight-day story.
  const recentCount = Math.min(8, Math.floor(size / 3));
  const responseStart = size - recentCount;
  const follower = Array.from({ length: size }, (_, i) => {
    const t = i / (size - 1);
    if (i >= responseStart) {
      const progress = recentCount === 1 ? 1 : (i - responseStart) / (recentCount - 1);
      return recentResponse(state, progress);
    }
    return 0.12
      + 0.5 * Math.sin(2 * Math.PI * (3.2 * t - 0.18))
      + 0.22 * Math.cos(2 * Math.PI * (6.3 * t + 0.12))
      + 0.7 * Math.exp(-(((t - 0.25) / 0.07) ** 2))
      + 0.55 * Math.exp(-(((t - 0.58) / 0.09) ** 2));
  });
  // Center the older history on its own mean: the recent state must not impose
  // an artificial compensating trend on the past. Keep its response untouched.
  const historicalOffset = follower.slice(0, responseStart).reduce(
    (sum, value) => sum + value, 0,
  ) / responseStart;
  for (let i = 0; i < responseStart; i += 1) follower[i] -= historicalOffset;
  const x = normalize(follower);
  const noise = follower.map((value, i) => {
    const t = i / (size - 1);
    if (state === 'relationship_departed') {
      // Concentrate disagreement near the right edge; older waves remain related
      // when R allows it. The orthogonal component vanishes continuously at |R|=1.
      return i < responseStart ? value : -3 * value;
    }
    return Math.cos(2 * Math.PI * (4.5 * t + 0.3))
      + 0.35 * Math.sin(2 * Math.PI * 9.2 * t)
      + (state === 'relationship_unconfirmed'
        ? 1.4 * Math.exp(-(((t - 0.53) / 0.04) ** 2)) : 0);
  });
  const noiseMean = noise.reduce((sum, value) => sum + value, 0) / size;
  const centeredNoise = noise.map((value) => value - noiseMean);
  const projection = centeredNoise.reduce((sum, value, i) => sum + value * x[i], 0) / size;
  const z = normalize(centeredNoise.map((value, i) => value - projection * x[i]));
  const mean = follower.reduce((sum, value) => sum + value, 0) / size;
  const deviation = Math.sqrt(
    follower.reduce((sum, value) => sum + (value - mean) ** 2, 0) / size,
  );
  const noiseWeight = Math.sqrt(1 - correlation * correlation);
  const leader = x.map((value, i) => mean + deviation * (
    correlation * value + noiseWeight * z[i]
  ));

  // Paired histories have equal cumulative endpoints, not necessarily zero.
  // Latest A increments retain the current illustrative gap; never append future B.
  const currentGap = state === 'caught_up' ? 0.12
    : state === 'waiting' ? 3.4
      : state === 'reaction_start' ? 2.4
        : state === 'relationship_departed' ? 3.8
          : state === 'leader' ? 2.8
            : state === 'relationship_unconfirmed' ? 0.7 : 0.3;
  const currentLeader = Array.from({ length: lag }, () => currentGap / lag);
  return {
    leader,
    follower,
    lag,
    correlation,
    leaderPath: cumulative([...leader, ...currentLeader]),
    followerPath: [...Array<null>(lag).fill(null), ...cumulative(follower)],
    recentStart: size + lag - Math.min(8, size),
  };
}

/**
 * Inclusive incoming daily-step indices on leaderPath; the matching follower
 * steps are start + lag through end + lag. Each window has at least two steps
 * with the same nonzero direction on both displayed paths, entirely before
 * recentStart. These observed illustration moves do not establish causality.
 */
export function selectLeadLagFollowEvents(
  example: LeadLagStateExample,
  maxEvents = 2,
): LeadLagFollowEvent[] {
  const limit = Math.floor(maxEvents);
  if (example.correlation <= 0 || !(limit > 0)) return [];

  const { leaderPath, followerPath, lag, recentStart } = example;
  const historyEnd = Math.min(example.leader.length - 1, recentStart - lag - 1);
  const scale = leaderPath.reduce((largest, value, i) => Math.max(
    largest, Math.abs(value), Math.abs(followerPath[i] ?? 0),
  ), 0);
  const tolerance = 32 * Number.EPSILON * scale;
  type Candidate = LeadLagFollowEvent & { strength: number };
  const candidates: Candidate[] = [];
  // Start at one so both paths have an observed preceding point; the missing
  // follower prefix and the unpaired latest leader ticks cannot become arrows.
  for (let i = 1; i <= historyEnd; i += 1) {
    const a = leaderPath[i] - leaderPath[i - 1];
    const b = (followerPath[i + lag] as number) - (followerPath[i + lag - 1] as number);
    const direction = !Number.isFinite(a) || !Number.isFinite(b) ? null
      : a > tolerance && b > tolerance ? 'up'
        : a < -tolerance && b < -tolerance ? 'down' : null;
    if (!direction) continue;
    const strength = Math.min(Math.abs(a), Math.abs(b));
    const run = candidates.at(-1);
    if (run?.direction === direction && run.end === i - 1) {
      run.end = i;
      run.strength += strength;
    } else {
      candidates.push({ start: i, end: i, direction, strength });
    }
  }

  // Rank movement shared by both lines rather than arbitrary peaks or offsets.
  const matched = candidates.filter((event) => event.end > event.start).sort(
    (a, b) => b.strength - a.strength || a.start - b.start,
  );
  const upward = matched.find((event) => event.direction === 'up');
  const ranked = upward
    ? [upward, ...matched.filter((event) => event !== upward)] : matched;
  const selected: LeadLagFollowEvent[] = [];
  for (const candidate of ranked) {
    const separated = selected.every((event) => {
      const spacing = Math.max(
        Math.ceil((historyEnd + 1) / 4),
        lag + Math.max(candidate.end - candidate.start + 1, event.end - event.start + 1),
      );
      return candidate.start - event.end >= spacing || event.start - candidate.end >= spacing;
    });
    if (separated) {
      const { start, end, direction } = candidate;
      selected.push({ start, end, direction });
      if (selected.length >= limit) break;
    }
  }
  return selected;
}
