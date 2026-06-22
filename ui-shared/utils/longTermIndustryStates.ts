export const LONG_TERM_INDUSTRY_STATE_ORDER = ["상승 추세", "전환 초입", "회복 진행", "혼조 구간", "과열 후 둔화", "약세 지속"] as const;

export const LONG_TERM_INDUSTRY_STATE_PROFILES = {
  "상승 추세": {
    manualId: "industry-uptrend",
    className: "is-uptrend",
    title: "상승 추세",
    question: "초과수익 동행",
    visualTitle: "우상향 흐름",
    visualKind: "uptrend",
    summary: "3M·6M·12M 초과수익이 함께 살아 있는 구간",
    stateDecision: "3M·6M·12M 동반 강세",
    stateFocus: "최근 지속성 2/3 이상과 선두 비율·종목 수 유지",
    stateAvoid: "선두 비율·종목 수 약화",
    exampleReturns: [8.5, 12.4, 15.8],
    exampleConfirmations: { persistenceScore: 3, turnaroundScore: 62, leaderRatio: 28, leaderCount: 43 },
  },
  "전환 초입": {
    manualId: "industry-turnaround",
    className: "is-turnaround",
    title: "전환 초입",
    question: "단기 회복 시작",
    visualTitle: "하락 후 회복 초입",
    visualKind: "turnaround",
    summary: "3M이 먼저 올라오고 6M·12M은 아직 확인 중인 구간",
    stateDecision: "3M 양전환, 6M·12M 미확인",
    stateFocus: "산업 전환 40 이상 또는 선두 비율·종목 수 증가",
    stateAvoid: "3M 반등만 있는 단독 강세",
    exampleReturns: [5.2, -1.5, -4.0],
    exampleConfirmations: { persistenceScore: 1, turnaroundScore: 46, leaderRatio: 22, leaderCount: 18 },
  },
  "회복 진행": {
    manualId: "industry-recovery",
    className: "is-recovery",
    title: "회복 진행",
    question: "회복 확산",
    visualTitle: "확산 흐름",
    visualKind: "recovery",
    summary: "3M·6M 회복이 이어지고 12M은 확인 중인 구간",
    stateDecision: "3M·6M 회복 동행",
    stateFocus: "최근 지속성 1/3 이상 또는 선두 비율·종목 수 확산",
    stateAvoid: "3M·6M만 반등하고 확인 지표가 약한 일부 종목 쏠림",
    exampleReturns: [6.8, 4.1, -1.2],
    exampleConfirmations: { persistenceScore: 2, turnaroundScore: 54, leaderRatio: 26, leaderCount: 31 },
  },
  "혼조 구간": {
    manualId: "industry-mixed",
    className: "is-mixed",
    title: "혼조 구간",
    question: "방향 혼재",
    visualTitle: "엇갈린 흐름",
    visualKind: "mixed",
    summary: "3M·6M·12M 방향이 엇갈려 산업 판단이 갈리는 구간",
    stateDecision: "기간별 초과수익 엇갈림",
    stateFocus: "산업 전환과 선두 비율·종목 수 확인",
    stateAvoid: "기간별 엇갈림 해소 전 단독 추종 제외",
    exampleReturns: [2.6, -1.8, 3.1],
    exampleConfirmations: { persistenceScore: 1, turnaroundScore: 38, leaderRatio: 14, leaderCount: 12 },
  },
  "과열 후 둔화": {
    manualId: "industry-cooling",
    className: "is-cooling",
    title: "과열 후 둔화",
    question: "상승 뒤 둔화",
    visualTitle: "고점 이후 둔화",
    visualKind: "cooling",
    summary: "6M·12M 강세 뒤 3M 힘이 식는 구간",
    stateDecision: "3M 둔화, 6M·12M 잔존 강세",
    stateFocus: "선두 이탈 여부와 3M 둔화 폭 확인",
    stateAvoid: "선두 비율·종목 수 동반 축소",
    exampleReturns: [-0.9, 7.4, 12.6],
    exampleConfirmations: { persistenceScore: 1, turnaroundScore: 50, leaderRatio: 18, leaderCount: 16 },
  },
  "약세 지속": {
    manualId: "industry-weak",
    className: "is-weak",
    title: "약세 지속",
    question: "약한 흐름 유지",
    visualTitle: "하락 지속",
    visualKind: "weak",
    summary: "3M·6M·12M 초과수익이 모두 약한 구간",
    stateDecision: "3M·6M·12M 동반 약세",
    stateFocus: "선두 비율·종목 수 회복 여부만 분리",
    stateAvoid: "3M·6M·12M과 선두 지표 동반 약세",
    exampleReturns: [-2.4, -6.2, -9.1],
    exampleConfirmations: { persistenceScore: 0, turnaroundScore: 22, leaderRatio: 8, leaderCount: 5 },
  },
} as const;

export type LongTermIndustryStateLabel = keyof typeof LONG_TERM_INDUSTRY_STATE_PROFILES;

const INDUSTRY_VISUAL_AXIS_Y = 70;
const INDUSTRY_VISUAL_TOP_Y = 24;
const INDUSTRY_VISUAL_BOTTOM_Y = 96;
const INDUSTRY_VISUAL_MIN_DOMAIN = 12;

function toFiniteNumber(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

export function buildIndustryReturnChartPoints(values: Array<number | null | undefined>) {
  const normalized = values.map(toFiniteNumber);
  const domain = Math.max(
    INDUSTRY_VISUAL_MIN_DOMAIN,
    ...normalized.map((value) => Math.abs(value)),
  );
  const positiveRange = INDUSTRY_VISUAL_AXIS_Y - INDUSTRY_VISUAL_TOP_Y;
  const negativeRange = INDUSTRY_VISUAL_BOTTOM_Y - INDUSTRY_VISUAL_AXIS_Y;

  return normalized.map((value) => ({
    value,
    y:
      value >= 0
        ? INDUSTRY_VISUAL_AXIS_Y - (value / domain) * positiveRange
        : INDUSTRY_VISUAL_AXIS_Y + (Math.abs(value) / domain) * negativeRange,
  }));
}
