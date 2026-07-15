export const INDUSTRY_RETURN_HORIZON_POSITION_UNITS = {
  "12M": 0,
  "6M": 2,
  "3M": 4,
  "1M": 5,
  "5D": 5.5,
} as const;

function resolveHorizonUnit(label: string, fallbackIndex: number, itemCount: number) {
  const weightedUnit =
    INDUSTRY_RETURN_HORIZON_POSITION_UNITS[label as keyof typeof INDUSTRY_RETURN_HORIZON_POSITION_UNITS];
  if (typeof weightedUnit === "number") return weightedUnit;
  if (itemCount <= 1) return 0;
  return (fallbackIndex / (itemCount - 1)) * 5.5;
}

export function buildWeightedHorizonXPositions<T extends { label: string }>(
  items: T[],
  options: {
    left: number;
    right: number;
  },
) {
  if (!items.length) return [] as Array<T & { x: number }>;

  const positioned = items.map((item, index) => ({
    item,
    unit: resolveHorizonUnit(item.label, index, items.length),
  }));
  const minUnit = Math.min(...positioned.map((entry) => entry.unit));
  const maxUnit = Math.max(...positioned.map((entry) => entry.unit));
  const range = maxUnit - minUnit;

  return positioned.map(({ item, unit }) => ({
    ...item,
    x: range === 0 ? options.left : options.left + (((unit - minUnit) / range) * (options.right - options.left)),
  }));
}
