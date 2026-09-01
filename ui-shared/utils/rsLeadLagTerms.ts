import type { RsLeadLagPairStatus } from "../types/rsLeadLag";

export type RsLeadLagTermKey =
  | "industry"
  | "memberCount"
  | "eligibleCount"
  | "industryMomentum"
  | "industryReturn20"
  | "industryReturn60"
  | "positiveBreadth"
  | "leaderCount"
  | "confirmedFollowerCount"
  | "leader"
  | "leaderScore"
  | "currentStrength"
  | "historicalLead"
  | "follower"
  | "followerScore"
  | "optimalLag"
  | "historicalRelation"
  | "relationshipStatus"
  | "relationshipMetrics"
  | "adjustedReturn20"
  | "adjustedReturn60"
  | "return20Rank"
  | "return60Rank"
  | "relativeVolume"
  | "industryRank"
  | "relationshipCoverage"
  | "lagCorrelation"
  | "reverseLagCorrelation"
  | "sameDayCorrelation"
  | "directionAsymmetry"
  | "meanCar3d"
  | "positiveCarRatio"
  | "eventCount"
  | "sampleCount"
  | "stability"
  | "spreadZscore"
  | "currentResponse"
  | "shortResponseTurn"
  | "roleBonus";

export const RS_LEAD_LAG_TERMS: Record<RsLeadLagTermKey, { label: string; detail: string }> = {
  industry: {
    label: "업종",
    detail: "공식 업종 정보를 17개 넓은 분석 업종으로 묶은 값입니다. 포지션 집중도에 쓰는 group_key와는 별도입니다.",
  },
  memberCount: {
    label: "구성종목",
    detail: "해당 분석 업종에 분류된 전체 종목 수입니다.",
  },
  eligibleCount: {
    label: "분석 가능",
    detail: "최소 141거래일과 가격·거래량 관측률 95% 조건을 충족한 종목 수입니다.",
  },
  industryMomentum: {
    label: "업종 모멘텀",
    detail: "업종의 20·60거래일 수익률 순위와 20일 상승 종목 비율을 합친 0~100점 흐름 지표입니다. 종목의 매수·매도 신호가 아닙니다.",
  },
  industryReturn20: {
    label: "20일 업종수익률",
    detail: "최근 20거래일 동안 업종 구성 종목의 일간수익률 중앙값을 복리로 누적한 값입니다.",
  },
  industryReturn60: {
    label: "60일 업종수익률",
    detail: "최근 60거래일 동안 업종 구성 종목의 일간수익률 중앙값을 복리로 누적한 값입니다.",
  },
  positiveBreadth: {
    label: "상승종목비율",
    detail: "분석 가능한 업종 구성 종목 중 최근 20거래일 수익률이 양수인 종목의 비율입니다.",
  },
  leaderCount: {
    label: "선행 종목 수",
    detail: "같은 업종 종목보다 1~5거래일 먼저 움직인 관계가 확인된 종목 수입니다. 화면에는 선행 점수 상위 3종목까지만 표시합니다.",
  },
  confirmedFollowerCount: {
    label: "후행 관계 수",
    detail: "표본·시차상관·방향 차이·3일 누적초과수익률(CAR)·기간별 일관성 기준을 모두 충족한 후행 관계 수입니다. 상승 예측 종목 수가 아닙니다.",
  },
  leader: {
    label: "선행 종목",
    detail: "최근 120거래일에 이 종목의 움직임 뒤 같은 업종 종목이 1~5거래일 후 움직인 관계가 반복된 종목입니다.",
  },
  leaderScore: {
    label: "선행 점수",
    detail: "현재 강도와 과거 선행 관계를 합친 0~100점 KSTOCK 비교점수입니다. 높은 값은 상승확률이나 매수 신호가 아닙니다.",
  },
  currentStrength: {
    label: "현재 강도 점수",
    detail: "20·60일 업종 대비 수익률의 업종 내 순위와 5일/20일 상대거래량을 합친 0~100점 KSTOCK 비교점수입니다. 일반적인 상대강도(RS)나 RSI와 다른 값입니다.",
  },
  historicalLead: {
    label: "선행 관계 점수",
    detail: "후행 확인 비율, 시차상관, 선행 방향 차이, 3일 누적초과수익률(CAR), 60·120일 일관성을 합친 0~100점 KSTOCK 비교점수입니다.",
  },
  follower: {
    label: "후행 후보",
    detail: "선택한 선행 종목과 같은 업종에서 1~5거래일 뒤 움직였는지 비교하는 종목입니다. 관계 미확인 종목도 빠짐없이 표시합니다.",
  },
  followerScore: {
    label: "후행 점수",
    detail: "과거 후행 관계와 최근 수익률 격차·거래량·단기 반응을 합친 0~100점 KSTOCK 비교점수입니다. 미래 수익률이나 성공확률이 아닙니다.",
  },
  optimalLag: {
    label: "최대 상관 시차",
    detail: "선행 종목의 오늘 수익률과 후행 후보의 1~5거래일 뒤 수익률 중 양의 시차상관이 가장 큰 기간입니다. 동률이면 더 짧은 시차를 사용합니다.",
  },
  historicalRelation: {
    label: "후행 관계 점수",
    detail: "시차상관, 선행 방향 차이, 3일 누적초과수익률(CAR), CAR 양수 비율, 기간별 일관성을 합친 0~100점 KSTOCK 비교점수입니다.",
  },
  relationshipStatus: {
    label: "관계 상태",
    detail: "과거 관계 충족 여부, 최근 60·120일 일관성, 20일 수익률 격차와 단기 반응으로 구분한 현재 상태입니다. 매수·매도 지시가 아닙니다.",
  },
  relationshipMetrics: {
    label: "관계 지표",
    detail: "시차상관, 누적초과수익률(CAR), 이벤트 수와 수익률 격차 등 점수의 원자료를 펼쳐 봅니다.",
  },
  adjustedReturn20: {
    label: "20일 업종조정 수익률",
    detail: "최근 20거래일 동안 종목 일간수익률에서 같은 업종 중앙수익률을 뺀 값을 누적한 비율입니다. 양수면 같은 기간 업종 중앙값보다 강했고, 음수면 약했다는 뜻입니다.",
  },
  adjustedReturn60: {
    label: "60일 업종조정 수익률",
    detail: "최근 60거래일 동안 종목 일간수익률에서 같은 업종 중앙수익률을 뺀 값을 누적한 비율입니다. 장기 상대흐름을 보며 미래 수익률 예측값은 아닙니다.",
  },
  return20Rank: {
    label: "20일 업종 대비 수익률 순위",
    detail: "종목 일간수익률에서 같은 업종 중앙수익률을 뺀 값을 20거래일 누적하고, 업종 안에서 0~100 순위점수로 바꾼 값입니다.",
  },
  return60Rank: {
    label: "60일 업종 대비 수익률 순위",
    detail: "종목 일간수익률에서 같은 업종 중앙수익률을 뺀 값을 60거래일 누적하고, 업종 안에서 0~100 순위점수로 바꾼 값입니다.",
  },
  relativeVolume: {
    label: "상대거래량",
    detail: "최근 5거래일 평균 거래량을 최근 20거래일 평균으로 나눈 비율입니다. 1.2배는 최근 거래량이 20일 평균보다 20% 많다는 뜻입니다.",
  },
  industryRank: {
    label: "업종 내 순위",
    detail: "분석 가능한 같은 업종 종목을 20일 업종조정 수익률이 높은 순서로 정렬한 현재 순위입니다. 동률이면 종목 코드 순서를 사용합니다.",
  },
  relationshipCoverage: {
    label: "후행 확인 비율",
    detail: "분석 가능한 같은 업종 종목 가운데 이 선행 종목과 후행 관계가 확인된 종목의 비율입니다.",
  },
  lagCorrelation: {
    label: "시차상관",
    detail: "최근 120거래일의 업종 대비 일간수익률로 선행 종목 t와 후행 후보 t+1~t+5를 비교한 피어슨 상관계수입니다. 업종 대비 일간수익률은 종목 수익률에서 업종 중앙수익률을 뺀 값이며, 상관계수 범위는 -1~1입니다.",
  },
  reverseLagCorrelation: {
    label: "역방향 시차상관",
    detail: "후행 후보 t가 선행 종목 t+1~t+5보다 먼저 움직였다고 놓고 계산한 최대 상관입니다. 선행 방향 차이를 확인하는 비교값입니다.",
  },
  sameDayCorrelation: {
    label: "동시상관",
    detail: "두 종목의 같은 날 업종 대비 일간수익률 상관입니다. 함께 움직였는지만 보여주며 선행·후행 점수에는 넣지 않습니다.",
  },
  directionAsymmetry: {
    label: "선행 방향 차이",
    detail: "선행→후행 최대 시차상관에서 역방향 최대 시차상관을 뺀 값입니다. 클수록 어느 종목이 먼저 움직였는지가 더 뚜렷합니다.",
  },
  meanCar3d: {
    label: "평균 3일 누적초과수익률(CAR)",
    detail: "선행 이벤트 다음 날부터 3거래일까지 후행 후보의 업종 대비 수익률을 누적한 뒤 이벤트별로 평균한 값입니다. 이벤트 연구의 누적초과수익률(CAR)을 업종 중앙수익률 기준으로 계산하며 단위는 %입니다.",
  },
  positiveCarRatio: {
    label: "CAR 양수 비율",
    detail: "분석 이벤트 가운데 후행 후보의 3일 누적초과수익률(CAR)이 0%보다 컸던 비율입니다.",
  },
  eventCount: {
    label: "분석 이벤트 수",
    detail: "선행 종목의 업종 대비 일간수익률이 +2% 이상이고 당일 거래량이 직전 20일 평균의 1.2배 이상이었던 사건 중 3일 후행 자료가 있는 횟수입니다. 관계 확인에는 8회 이상이 필요합니다.",
  },
  sampleCount: {
    label: "분석 표본",
    detail: "시차상관 계산에 사용한 최근 거래일 수입니다. 이 모델은 최대 120거래일을 사용하고 전체 분석 가능 여부에는 최소 141거래일 이력이 필요합니다.",
  },
  stability: {
    label: "기간별 일관성",
    detail: "같은 최대 상관 시차의 상관이 최근 60일과 120일에서 각각 양수인지 확인한 0·50·100점 값입니다.",
  },
  spreadZscore: {
    label: "20일 수익률 격차 Z점수",
    detail: "현재의 선행 종목 20일 수익률과 후행 후보 20일 수익률 차이가 직전 120개 격차의 평균에서 표준편차 몇 배 떨어졌는지 나타냅니다. 현재값은 기준 분포에서 제외합니다.",
  },
  currentResponse: {
    label: "최근 반응 점수",
    detail: "20일 수익률 격차 Z점수, 상대거래량, 단기 업종 대비 수익률 개선을 합친 0~100점 KSTOCK 비교점수입니다.",
  },
  shortResponseTurn: {
    label: "단기 수익률 개선",
    detail: "최근 1일 업종 대비 수익률에서 직전 3일의 일평균 업종 대비 수익률을 뺀 값의 양의 순위점수입니다.",
  },
  roleBonus: {
    label: "추천 가산",
    detail: "선행·후행 점수에 설정 한도를 곱해 사용자 추천점수에만 더하는 최대 5점의 화면 가산입니다. 이 값을 바꿔도 표의 선행·후행 점수와 저장점수·자동매매·주문은 바뀌지 않습니다.",
  },
};

export const RS_LEAD_LAG_STATUS_LABELS: Record<RsLeadLagPairStatus, string> = {
  insufficient_sample: "표본 부족",
  relationship_unconfirmed: "관계 미확인",
  relationship_departed: "최근 관계 약화",
  waiting: "관계 확인·미반응",
  reaction_start: "최근 반응 확인",
  caught_up: "수익률 격차 해소",
};

export const RS_LEAD_LAG_STATUS_HELP: Record<RsLeadLagPairStatus, string> = {
  insufficient_sample: "141거래일, 관측률 95%, 분석 이벤트 8회 등 최소 표본을 충족하지 못했습니다.",
  relationship_unconfirmed: "시차상관·선행 방향 차이·3일 누적초과수익률(CAR)·CAR 양수 비율 조건 가운데 하나 이상을 충족하지 못했습니다.",
  relationship_departed: "과거 조건은 충족했지만 최근 60일 또는 120일의 같은 시차상관이 양수가 아닙니다.",
  waiting: "과거 후행 관계와 양의 수익률 격차는 확인됐지만 최근 단기 수익률 개선은 확인되지 않았습니다.",
  reaction_start: "과거 후행 관계와 양의 수익률 격차가 있고 최근 1일 업종 대비 수익률이 직전 3일 평균보다 개선됐습니다.",
  caught_up: "현재 20일 수익률 격차 Z점수가 0 이하라 과거 평균보다 격차가 벌어진 상태가 아닙니다.",
};
