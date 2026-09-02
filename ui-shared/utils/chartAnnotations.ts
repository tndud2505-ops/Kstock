export type ChartAnnotationAnchor = {
  date: string;
  price: number;
};

export type ChartPointAnnotation = {
  id: string;
  type: "point";
  point: ChartAnnotationAnchor;
  color?: string;
};

export type ChartLineAnnotation = {
  id: string;
  type: "line";
  start: ChartAnnotationAnchor;
  end: ChartAnnotationAnchor;
  color?: string;
};

export type ChartAnnotation = ChartPointAnnotation | ChartLineAnnotation;

const STORAGE_PREFIX = "kiwom.chartAnnotations.v1";
const STORAGE_VERSION = 1;
const MAX_ANNOTATIONS_PER_STOCK = 120;

function isAnchor(value: unknown): value is ChartAnnotationAnchor {
  if (!value || typeof value !== "object") return false;
  const anchor = value as Partial<ChartAnnotationAnchor>;
  return typeof anchor.date === "string"
    && anchor.date.length > 0
    && anchor.date.length <= 24
    && typeof anchor.price === "number"
    && Number.isFinite(anchor.price)
    && anchor.price > 0;
}

function isAnnotationColor(value: unknown) {
  return value === undefined || (typeof value === "string" && /^#[0-9a-f]{6}$/i.test(value));
}

function isAnnotation(value: unknown): value is ChartAnnotation {
  if (!value || typeof value !== "object") return false;
  const annotation = value as Partial<ChartAnnotation> & Record<string, unknown>;
  if (typeof annotation.id !== "string" || !annotation.id || annotation.id.length > 80) return false;
  if (annotation.type === "point") return isAnchor(annotation.point) && isAnnotationColor(annotation.color);
  if (annotation.type === "line") return isAnchor(annotation.start) && isAnchor(annotation.end) && isAnnotationColor(annotation.color);
  return false;
}

export function chartAnnotationStorageKey(stockCode: string) {
  const normalizedCode = stockCode.trim();
  return normalizedCode ? `${STORAGE_PREFIX}:${encodeURIComponent(normalizedCode)}` : null;
}

export function readChartAnnotations(stockCode: string): ChartAnnotation[] {
  const storageKey = chartAnnotationStorageKey(stockCode);
  if (!storageKey || typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (!raw) return [];
    const payload = JSON.parse(raw) as { version?: unknown; items?: unknown };
    if (payload.version !== STORAGE_VERSION || !Array.isArray(payload.items)) return [];
    return payload.items.filter(isAnnotation).slice(-MAX_ANNOTATIONS_PER_STOCK);
  } catch {
    return [];
  }
}

export function writeChartAnnotations(stockCode: string, items: ChartAnnotation[]) {
  const storageKey = chartAnnotationStorageKey(stockCode);
  if (!storageKey || typeof window === "undefined") return;
  try {
    const safeItems = items.filter(isAnnotation).slice(-MAX_ANNOTATIONS_PER_STOCK);
    window.localStorage.setItem(storageKey, JSON.stringify({ version: STORAGE_VERSION, items: safeItems }));
  } catch {
    // Browser storage can be unavailable or full; drawing still works for the current view.
  }
}
