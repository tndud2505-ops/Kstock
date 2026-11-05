/** Short definitions shared by settings, search and stock detail.
 * Keep per-stock calculations and detailed criteria outside these hints. */
export const CHART_SCORE_HELP = "차트 패턴의 상승·하락 근거를 종합한 0~100점입니다. 50점은 중립이며 상승확률은 아닙니다.";
export const TREND_SCORE_HELP = "고점·저점이 높아지는지 낮아지는지, 지지선에서 반등하거나 저항선에서 밀렸는지를 평가합니다. 50점은 중립입니다.";
export const LEAD_LAG_SCORE_HELP = "같은 업종에서 먼저 움직이거나 뒤따르는 관계를 평가한 0~100점입니다. 유효한 선행·후행 점수 중 높은 하나를 반영하며 상승확률은 아닙니다.";
export const QUALITY_SCORE_HELP = "14일 변동폭(ATR)과 5일·20일 평균 거래량 비율을 평가한 0~100점입니다. 변동폭이 작고 거래량 비율이 1.2배에 가까울수록 높게 평가합니다.";
export const SHORT_LOAN_PENALTY_HELP = "공매도·대차 위험점수와 설정한 최대 감점에 따라 사용자 점수에서 차감합니다. 매도 신호가 아니며, 이 브라우저의 설정 변경은 실매매에 적용되지 않습니다.";
export const TOTAL_SCORE_HELP = "이 브라우저에서 선택한 비중으로 계산하며 기본 설정도 포함합니다. 차트 점수, 추세·가격 위치, 선행·후행, 거래 품질에 설정한 비중을 적용하고 공매도·대차 감점을 뺍니다. 차트·추세 점수가 미산출이면 사용자 점수도 미산출입니다. 사용자 점수의 50점은 중립 판정 기준이 아닙니다.";
export const CHART_STAGE_HELP = "모든 패턴 기여는 방향 × 구조 적합도 × 최근성 × (단계 배점 + 거래량 보강)입니다. 형성 후보는 단계 20이며 곧 돌파한다는 예측이 아닙니다. 삼각형·박스는 돌파 전 방향 미정으로 50점입니다. 종가 돌파 확인은 단계 40과 거래량 보강 0~10점, 돌파선 회귀·구조 유지는 단계 25와 보강 0점입니다. 실패·목표 도달·만료는 해당 근거의 기여를 종료합니다.";
export const CHART_DATA_HELP = "점수는 완료된 일봉 120봉 기준이며 화면의 표시 범위·검색 기간으로 바뀌지 않습니다. 충분한 자료에서 근거가 없으면 50점, 자료가 부족하면 미산출입니다. 구조 적합도는 모양 조건의 충족 정도이며 성공확률이 아닙니다.";
