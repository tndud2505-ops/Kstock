/** Explanatory metadata for the saved Python predicates, NOT a second evaluator. */
export type SetupCriterion = { field: string; label: string; requirement: string; unit?: string };
export const SETUP_CRITERIA: Record<string, SetupCriterion[]> = {
  TIGHT_BASE: [
    { field: "slope20", label: "20일 종가 회귀 기울기", requirement: "> 0.02" },
    { field: "slope60", label: "60일 종가 회귀 기울기", requirement: "≥ 0" },
    { field: "gap20", label: "20일선 거리", requirement: "−2 ~ +3%", unit: "%" },
    { field: "pullback20", label: "20일 최고 종가 대비 조정", requirement: "3 ~ 12%", unit: "%" },
    { field: "atr", label: "14일 ATR / 종가", requirement: "< 1.8%", unit: "%" },
  ],
  BREAKOUT_READY: [
    { field: "slope20", label: "20일 종가 회귀 기울기", requirement: "≥ 0" },
    { field: "slope60", label: "60일 종가 회귀 기울기", requirement: "≥ 0" },
    { field: "pullback20", label: "20일 최고 종가 대비 조정", requirement: "0 ~ 4%", unit: "%" },
    { field: "gap20", label: "20일선 거리", requirement: "≥ −1%", unit: "%" },
    { field: "vol_ratio", label: "평균 거래량 5일 / 20일", requirement: "≥ 0.9배", unit: "배" },
  ],
  EARLY_TURN: [
    { field: "ma_status", label: "이동평균 배열", requirement: "혼조 (MIXED)" },
    { field: "slope20", label: "20일 종가 회귀 기울기", requirement: "> 0.03" },
    { field: "slope60", label: "60일 종가 회귀 기울기", requirement: "≥ 0" },
    { field: "gap20", label: "20일선 거리", requirement: "−2.5 ~ +4%", unit: "%" },
    { field: "gap60", label: "60일선 거리", requirement: "≥ −3%", unit: "%" },
    { field: "rebound20", label: "20일 최저 종가 대비 반등", requirement: "≥ 5%", unit: "%" },
    { field: "atr", label: "14일 ATR / 종가", requirement: "< 3%", unit: "%" },
  ],
  UP_CHANNEL: [
    { field: "slope20", label: "20일 종가 회귀 기울기", requirement: "> 0.03" },
    { field: "slope60", label: "60일 종가 회귀 기울기", requirement: "> 0.01" },
    { field: "gap20", label: "20일선 거리", requirement: "−1.5 ~ +8%", unit: "%" },
    { field: "atr", label: "14일 ATR / 종가", requirement: "< 3.8%", unit: "%" },
  ],
};
export const SETUP_NOTES: Record<string, string> = {
  TIGHT_BASE: "이동평균 근처의 가격 위치와 고점 대비 조정, 완만한 상승 기울기·낮은 변동성을 함께 검사합니다. 깃발이나 W 모양은 필요하지 않습니다.",
  BREAKOUT_READY: "최근 최고 종가와 가까운 위치에 기울기·이평선 거리·거래량 조건을 더한 조합입니다. 실제 경계 돌파를 확인했다는 뜻은 아닙니다.",
  EARLY_TURN: "이평선 배열은 혼조지만 종가 기울기, 반등과 이평선 거리 조건을 함께 만족한 경우입니다. 쌍바닥이나 상승 전환 확정을 뜻하지 않습니다.",
  UP_CHANNEL: "종가 회귀 기울기가 양수이고 이평선 거리·변동성 범위에 드는 조합입니다. 실제 고점·저점 상승이나 평행 채널 검출과는 별개입니다.",
};
