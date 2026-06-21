export const LONG_TERM_STOCK_AXIS_GUIDE = [
  {
    id: "composite",
    manualId: "stock-score",
    label: "사용자 점수",
    summary: "45/35/20 합성 점수",
    manualHeadline: "종목 회복, 산업 전환, 유동성·리스크 합성",
    manualDecision: "45/35/20 기본 가중치",
    visualKind: "stock-score",
    exampleMetrics: [
      { label: "사용자 점수", value: "88.6" },
      { label: "종목 회복", value: "82.1" },
      { label: "리스크", value: "74.4" },
    ],
  },
  {
    id: "recovery",
    manualId: "stock-recovery",
    label: "종목 회복",
    summary: "120일선과 회복 강도",
    manualHeadline: "120일선과 장기 회복 강도",
    manualDecision: "종목 회복 80+",
    visualKind: "stock-recovery",
    exampleMetrics: [
      { label: "종목 회복", value: "80+" },
      { label: "120일선", value: "위" },
      { label: "상태", value: "회복" },
    ],
  },
  {
    id: "industry",
    manualId: "stock-industry",
    label: "산업 전환",
    summary: "소속 산업의 전환 점수",
    manualHeadline: "소속 산업 흐름과 종목 회복 동행",
    manualDecision: "산업 전환 단독 강세 제외",
    visualKind: "stock-industry",
    exampleMetrics: [
      { label: "산업 전환", value: "57.2" },
      { label: "최근 지속성", value: "2/3" },
      { label: "선두 비율", value: "27.6%" },
    ],
  },
  {
    id: "liquidity",
    manualId: "stock-liquidity",
    label: "유동성·리스크",
    summary: "변동성과 낙폭 안정성",
    manualHeadline: "변동성과 낙폭 안정성",
    manualDecision: "낙폭·변동성 확대 제외",
    visualKind: "stock-liquidity",
    exampleMetrics: [
      { label: "변동성", value: "낮음" },
      { label: "6M 낙폭", value: "관리" },
      { label: "유동성", value: "확인" },
    ],
  },
] as const;

export type LongTermStockAxisGuide = (typeof LONG_TERM_STOCK_AXIS_GUIDE)[number];
export type LongTermStockAxisManualVisualKind = LongTermStockAxisGuide["visualKind"];
