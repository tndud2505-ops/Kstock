/** Shared meanings for the same observation on lists and stock detail. */
export const PUBLIC_METRIC_HELP = {
  riskScore: "공매도 거래량·거래대금과 대차잔고 변화로 계산한 0~100점입니다. 하락확률이나 매도 신호가 아닙니다.",
  recommendationPenalty: "위험점수 ÷ 100 × 설정한 최대 감점을 종합점수에서 뺍니다. 최대 감점이 0점이면 차감하지 않습니다.",
  shortTradeRatio: "기준일 공매도 체결수량 ÷ 전체 거래량 × 100입니다. 남아 있는 공매도 잔고 비율은 아닙니다.",
  shortTradeRatio5d: "최근 5개 관측일의 하루별 공매도 거래량 비중을 평균한 값입니다. 5일 총수량을 나눈 통합비율은 아닙니다.",
  shortTradeRatio20d: "최근 20개 관측일의 하루별 공매도 거래량 비중을 평균한 값입니다. 20일 총수량을 나눈 통합비율은 아닙니다.",
  shortTradeValue: "기준일 공매도로 체결된 금액의 합계입니다. 남아 있는 공매도 잔고 금액은 아닙니다.",
  shortTradeValueRatio: "기준일 공매도 거래대금 ÷ 전체 거래대금 × 100입니다. 거래량 비중과 달리 금액을 비교합니다.",
  shortTradeValue40d: "기준일 공매도 거래대금 ÷ 직전 40개 관측일 평균입니다. 공식 KRX 과열 지정 수치와는 다를 수 있습니다.",
  shortAveragePrice: "기준일 공매도 거래대금 ÷ 공매도 체결수량입니다. 현재 남은 포지션의 평단가는 아닙니다.",
  loanChange5d: "대차잔고가 5개 관측일 전보다 변한 비율입니다. 실제 공매도 잔고나 예정 매도물량을 뜻하지 않습니다.",
  loanBalance: "기준일에 빌려진 주식의 계약 잔량입니다. 실제 공매도 잔고와 다르며 미관측은 0이 아닙니다.",
} as const;
