export const LONG_TERM_STOCK_AXIS_GUIDE = [
  {
    id: "comparison",
    manualId: "stock-comparison",
    label: "시장·산업·종목 비교",
    summary: "시장 평균, 산업 평균, 종목 실제 수익률",
    manualHeadline: "실제 상승과 산업 대비 차이를 함께 확인",
    manualDecision: "5D·1M·3M 중심, 12M·6M은 맥락",
    visualKind: "stock-comparison",
    exampleMetrics: [
      { label: "시장 평균", value: "+5.3%" },
      { label: "산업 평균", value: "+6.2%" },
      { label: "종목 실제", value: "+25.9%" },
    ],
  },
  {
    id: "risk",
    manualId: "stock-risk",
    label: "위험",
    summary: "120일선 위치와 변동성·낙폭",
    manualHeadline: "추세 위치와 위험 확대 여부",
    manualDecision: "낙폭·변동성 확대 제외",
    visualKind: "stock-risk",
    exampleMetrics: [
      { label: "120일선", value: "위" },
      { label: "변동성", value: "관리" },
      { label: "6M 낙폭", value: "관리" },
    ],
  },
  {
    id: "judgment",
    manualId: "stock-judgment",
    label: "판단",
    summary: "산업군 상태별 관찰·제외 기준",
    manualHeadline: "상태별로 다른 종목 해석",
    manualDecision: "상대 방어와 실제 회복 분리",
    visualKind: "stock-judgment",
    exampleMetrics: [
      { label: "전환 초입", value: "초기 선행" },
      { label: "약세 지속", value: "회복 감시" },
      { label: "과열 후 둔화", value: "추격 주의" },
    ],
  },
] as const;

export type LongTermStockAxisGuide = (typeof LONG_TERM_STOCK_AXIS_GUIDE)[number];
export type LongTermStockAxisManualVisualKind = LongTermStockAxisGuide["visualKind"];
