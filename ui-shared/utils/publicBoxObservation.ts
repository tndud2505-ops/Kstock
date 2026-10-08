import type { PublicBoxStatus } from "../types/publicStocks";
import { formatNumber } from "./formatters";

/** Missing legacy reasons must not be interpreted as a failed box condition. */
export function boxLevelText(value: unknown, status?: PublicBoxStatus | null): string {
  if (typeof value === "number" && Number.isFinite(value) && value > 0) {
    return `${formatNumber(value, 0)}원`;
  }
  if (status === "not_formed") return "박스권 미형성";
  if (status === "insufficient_data") return "자료 부족";
  return "확인 불가";
}
