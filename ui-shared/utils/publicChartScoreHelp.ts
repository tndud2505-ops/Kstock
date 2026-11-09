/** Shared help, grounded in comparisonScoring, userScore, publicParameterSettings
 * and publicScoreExplanation. Keep this detail inside progressive help. */
import { PUBLIC_METRIC_HELP } from "./publicMetricHelp";

const scoreHelp = (definition: string, formula: string, source: string, asOf: string, caution: string) =>
  `정의: ${definition}\n계산: ${formula}\n단위: 0~100점\n출처: ${source}\n기준 시점: ${asOf}\n해석 주의: ${caution}`;
export const CHART_SCORE_HELP = scoreHelp("차트 패턴의 상승·하락 근거를 종합한 점수로, 50점은 중립입니다.", "50 + 가장 큰 상승 패턴 기여 − 가장 큰 하락 패턴 기여, 0~100으로 제한. 개별 기여 = 방향 × 구조 적합도 × 최근성 × (단계 배점 + 거래량 보강).", "키움증권 일봉 · KSTOCK 차트 비교 분석", "표시된 분석 기준일까지 완료된 일봉 120봉. 차트 표시 범위·주월봉 선택과 별개입니다.", "그림이 보인다고 점수에 모두 합산하지 않습니다. 자료 충분·근거 없음은 중립, 필수 자료 부족은 미산출이며 상승확률이 아닙니다.");
export const TREND_SCORE_HELP = scoreHelp("고점·저점의 추세와 지지·저항 반응을 종합하며 50점은 중립입니다.", "50 + 추세의 가장 큰 상승 기여 − 가장 큰 하락 기여 + 지지·저항 반응의 가장 큰 상승 기여 − 가장 큰 하락 기여, 0~100으로 제한. 추세 기여 = 방향 × 최근성 × 구조 적합도 × 30. 확인된 반응 기여 = 방향 × 가격 거리 강도 × 20; 거리 강도는 ATR 기준으로 계산하고 기준선에서 3ATR 이상 떨어지면 0입니다.", "키움증권 일봉 · KSTOCK 차트 비교 분석", "표시된 분석 기준일까지 완료된 일봉 120봉.", "확인 전 반응과 종료된 근거는 기여하지 않습니다. 추세와 반응에서 방향별 최대 근거만 선택하며 필수 자료가 없으면 미산출입니다.");
export const LEAD_LAG_SCORE_HELP = scoreHelp("같은 업종의 선행·후행 관계를 비교한 점수입니다.", "선행 = 현재 강도 × 50% + 과거 선행관계 × 50%. 후행 = 과거 관계 × 70% + 현재 반응 × 30%. 유효한 두 점수 중 높은 하나를 반영합니다. 관계 미확인·표본 부족은 중립 50점입니다.", "키움증권 일봉 · KSTOCK 업종조정 선행·후행 분석", "공개 점수 자료의 기준일. 관계 시차는 거래일입니다.", "현재 공개 자료는 최종 관계점수만 제공하므로 선행·후행 개별 점수는 역산하지 않습니다. 관계점수가 없으면 현재 합산은 0점 기여이며 실시간 신호나 미래 수익률이 아닙니다.");
export const QUALITY_SCORE_HELP = scoreHelp("14일 ATR 비율과 5일÷20일 평균 거래량 비율로 본 거래 품질입니다.", "ATR이 0% 초과·3% 미만이면 (1−ATR÷3)×100, 그 밖은 0점. 거래량 배율 v가 0.5~3배이면 max(0, (1−|v−1.2|÷1.2)×100), 그 밖은 0점. 각 구성 점수 × 비중을 합산하고, 미관측 항목의 비중은 관측 항목에 재배분합니다.", "키움증권 일봉 · KSTOCK 공개 품질점수/사용자 품질 비중", "공개 가격·점수 자료의 마지막 일봉.", "기본 설정은 공개된 품질점수를 사용하고 사용자 비중 변경 시 관측값으로 계산합니다. 두 항목 모두 없으면 계산 기여는 0이며, 원자료 미관측을 실제 변동성 0이나 거래량 0으로 해석하지 마세요.");
export const SHORT_LOAN_PENALTY_HELP = PUBLIC_METRIC_HELP.recommendationPenalty;
export const TOTAL_SCORE_HELP = scoreHelp("이 브라우저에서 종목을 비교하는 사용자 점수입니다.", "max(0, 선행·후행×비중 + 차트×비중 + 추세·가격 위치×비중 + 거래 품질×비중 − 공매도·대차 감점). 비중은 합계 100%로 정규화하며 화면은 소수 첫째 자리로 표시합니다.", "KSTOCK 공개 점수·차트 근거 · 이 브라우저의 기본/사용자 비중", "각 구성요소의 공개 기준일. 브라우저 비중·최대 감점 변경은 즉시 반영합니다.", "차트·추세 미산출 시 합산도 미산출입니다. 감점 미산출 시 현재 합산에서 차감하지 않습니다. 합산 50점은 선택 비중과 감점의 결과이며 모든 구성요소의 중립을 뜻하지 않습니다. 매수·매도 추천이나 주문 설정이 아닙니다.");
export const CHART_STAGE_HELP = "패턴 기여 = 방향 × 구조 적합도 × 최근성 × (단계 배점 + 거래량 보강). 형성 후보는 단계 20, 삼각형·박스는 돌파 전 방향 미정으로 기여 0점입니다. 종가 돌파 확인은 단계 40 + 거래량 보강 0~10점, 돌파선 회귀·구조 유지는 단계 25 + 보강 0점입니다. 실패·목표 도달·만료 시 해당 근거의 기여가 종료됩니다.";
export const CHART_DATA_HELP = "차트 표시 범위·검색 기간과 별도로 완료된 일봉 120봉을 기준으로 계산합니다. 자료가 충분하고 근거가 없으면 중립 50점, 자료 부족 시 미산출입니다. 구조 적합도는 모양 조건의 충족 정도입니다.";

export const PUBLIC_SCORE_HELP_ENTRIES = [
  ["사용자 점수", TOTAL_SCORE_HELP], ["선행·후행", LEAD_LAG_SCORE_HELP], ["거래 품질", QUALITY_SCORE_HELP],
  ["차트 점수", CHART_SCORE_HELP], ["추세·가격 위치", TREND_SCORE_HELP],
  ["단계·최근성", `${CHART_STAGE_HELP}\n최근성: 인식일·돌파일 중 늦은 날부터 5거래일까지 유지하고 이후 줄여 20거래일에 0으로 만듭니다. ${CHART_DATA_HELP}`],
  ["공매도·대차 감점", SHORT_LOAN_PENALTY_HELP],
] as const;
