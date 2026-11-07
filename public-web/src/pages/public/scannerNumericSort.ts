/** Keep missing/nonfinite readings last independently of the requested direction. */
export function compareScannerNumbers(
  left: number | null | undefined,
  right: number | null | undefined,
  direction: "asc" | "desc",
): number {
  const l = left != null && Number.isFinite(left) ? left : null;
  const r = right != null && Number.isFinite(right) ? right : null;
  if (l === null) return r === null ? 0 : 1;
  if (r === null) return -1;
  if (l === r) return 0;
  const order = l < r ? -1 : 1;
  return direction === "asc" ? order : -order;
}
