/** Short definitions shared by settings, search and stock detail.
 * Keep per-stock calculations and detailed criteria outside these hints. */
export const CHART_SCORE_HELP = "차트 패턴의 상승·하락 근거를 종합한 0~100점입니다. 50점은 중립입니다.";
export const TREND_SCORE_HELP = "고점·저점의 상승·하락과 지지선 반등·저항선 밀림을 종합한 0~100점입니다. 50점은 중립입니다.";
export const LEAD_LAG_SCORE_HELP = "같은 업종의 선행·후행 관계를 평가한 0~100점입니다. 유효한 선행·후행 점수 중 높은 하나를 반영하며, 관계 미확인·표본 부족은 중립 50점입니다.";
export const QUALITY_SCORE_HELP = "14일 ATR 비율과 5일÷20일 평균 거래량 비율의 가중 점수(0~100)입니다. ATR은 0% 초과·3% 미만에서 작을수록 높고 그 밖은 0점, 거래량은 1.2배에서 최고점입니다. 미관측 항목의 비중은 관측 항목에 재배분합니다.";
export const SHORT_LOAN_PENALTY_HELP = "공매도·대차 위험점수 ÷ 100 × 최대 감점을 사용자 점수에서 차감합니다. 최대 감점은 이 브라우저의 비교 점수 설정이며, 자료 부족 시 감점은 미산출입니다.";
export const TOTAL_SCORE_HELP = "이 브라우저의 기본·사용자 비중으로 차트, 추세·가격 위치, 선행·후행, 거래 품질을 가중 합산한 뒤 공매도·대차 감점을 빼며, 최저 0점입니다. 차트·추세 미산출 시 사용자 점수도 미산출입니다. 50점은 선택한 비중·감점을 반영한 합산값입니다.";
export const CHART_STAGE_HELP = "패턴 기여 = 방향 × 구조 적합도 × 최근성 × (단계 배점 + 거래량 보강). 형성 후보는 단계 20, 삼각형·박스는 돌파 전 방향 미정으로 기여 0점입니다. 종가 돌파 확인은 단계 40 + 거래량 보강 0~10점, 돌파선 회귀·구조 유지는 단계 25 + 보강 0점입니다. 실패·목표 도달·만료 시 해당 근거의 기여가 종료됩니다.";
export const CHART_DATA_HELP = "차트 표시 범위·검색 기간과 별도로 완료된 일봉 120봉을 기준으로 계산합니다. 자료가 충분하고 근거가 없으면 중립 50점, 자료 부족 시 미산출입니다. 구조 적합도는 모양 조건의 충족 정도입니다.";
