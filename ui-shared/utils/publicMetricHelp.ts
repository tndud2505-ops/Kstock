/** Shared meanings for the same observation on lists and stock detail.
 * Formula evidence: public_company_financials.py, rest_snapshot_application.py,
 * anomalySimulationSettings.ts, price_features.py and export_public_stock_disclosures.py.
 * Provider valuation ratios are observations, never reconstructed from DART reports. */
const meaning = (definition: string, formula: string, unit: string, source: string, asOf: string, caution: string) =>
  `정의: ${definition}\n계산: ${formula}\n단위: ${unit}\n출처: ${source}\n기준 시점: ${asOf}\n해석 주의: ${caution}`;
const flowSource = "키움증권 공매도·대차 관측 자료 · KSTOCK 공개 집계";
const flowDate = "표시된 공매도·대차 기준일. 관측일은 자료에 실제 기록된 거래일이며 달력일과 다릅니다.";
const companySource = "키움증권 기업 기본정보 제공값";
const companyDate = "기업 정보 수집 시각. PER·PBR·ROE의 재무 기준기간과 연결/별도 구분은 제공되지 않습니다.";
const financialSource = "OpenDART 다중회사 주요계정 · KSTOCK 공개 재무 자료";
const financialDate = "표시된 재무 기준 보고서와 결산일. 수집·갱신 시각은 실적의 기준기간이 아닙니다.";
export const PUBLIC_METRIC_HELP = {
  boxUpper: "최근 최대 40거래일 고가를 기준으로 정한 박스 상단입니다. 조건이 맞지 않으면 ‘박스권 미형성’, 가격 자료가 부족하면 ‘자료 부족’으로 표시합니다.",
  boxLower: "최근 최대 40거래일 저가를 기준으로 정한 박스 하단입니다. 조건이 맞지 않으면 ‘박스권 미형성’, 가격 자료가 부족하면 ‘자료 부족’으로 표시합니다.",
  per: meaning("주가를 주당순이익과 비교하는 주가수익비율입니다.", "일반 정의는 주가 ÷ 주당순이익(EPS). 화면은 제공된 PER을 그대로 쓰며 별도 재계산하지 않습니다. PER이 없고 ROE가 음수이면 ‘적자’, 그 밖의 결측은 미관측입니다.", "배", companySource, companyDate, "적자 표시는 음의 ROE를 이용한 표시 규칙입니다. 적자 PER을 0배로 바꾸거나 OpenDART 순이익으로 역산하지 않습니다."),
  pbr: meaning("주가를 주당순자산과 비교하는 주가순자산비율입니다.", "일반 정의는 주가 ÷ 주당순자산(BPS). 화면은 제공된 PBR을 그대로 표시합니다.", "배", companySource, companyDate, "낮은 값만으로 저평가라고 판단할 수 없습니다. 별도 재무 보고서와 기준이 같다고 가정하지 않습니다."),
  roe: meaning("자기자본에 대한 이익의 비율인 자기자본이익률입니다.", "일반 정의는 순이익 ÷ 자기자본 × 100. 화면은 제공된 ROE를 사용하며 자기자본 평균 방식·연환산 여부는 미제공입니다.", "%", companySource, companyDate, "음수는 제공값을 유지합니다. 화면의 OpenDART 보고서로 다시 계산한 값이 아닙니다."),
  marketCap: meaning("발행 주식의 시장가치입니다.", "원 단위 시가총액 제공값을 1억 또는 1조로 나눠 표시합니다.", "억 원·조 원", companySource, companyDate, "주가와 주식 수가 변하면 달라지며, 기업가치(EV)와 다릅니다."),
  atr: meaning("가격 갭을 포함한 14일 평균 변동폭을 종가에 대한 비율로 나타냅니다.", "TR = max(고가−저가, |고가−직전 종가|, |저가−직전 종가|). 최초 14개 TR의 평균 뒤 Wilder 평균 = (직전 평균 × 13 + 당일 TR) ÷ 14. 표시값 = 평균 TR ÷ 종가 × 100.", "%", "키움증권 일봉 · KSTOCK Wilder ATR(14)", "공개 가격 자료의 마지막 일봉. 차트에서 선택한 과거 봉이나 주·월봉과 별개입니다.", "방향·상승확률이 아닌 변동폭입니다. 정의가 확인되지 않거나 자료가 부족하면 미관측입니다."),
  volumeRatio: meaning("최근 거래량이 중기 평균에 비해 얼마나 많은지 비교합니다.", "최근 5거래일 평균 거래량 ÷ 최근 20거래일 평균 거래량.", "배", "키움증권 일봉 · KSTOCK 가격·거래량 집계", "공개 가격 자료의 마지막 일봉을 포함한 각 기간.", "당일 거래량 배율과 다릅니다. 분모가 없거나 유효하지 않으면 미관측이며 매수세 비율이 아닙니다."),
  averageVolume20: meaning("최근 20거래일의 하루 평균 거래량입니다.", "일봉 거래량의 최근 최대 20개 유효 관측값 산술평균.", "주/일", "키움증권 일봉 · KSTOCK 장기 연구 집계", "공개 가격 자료의 기준일까지.", "이력 부족 시 이용 가능한 관측으로 계산될 수 있습니다. 미관측은 실제 거래량 0주와 다릅니다."),
  averageTradeValue20: meaning("최근 20거래일의 하루 평균 거래대금입니다.", "동일한 가격 기준일까지 최근 20개 일봉 거래대금을 원 단위로 맞춘 뒤 합계 ÷ 20. 보완 계산에는 20개 값이 모두 필요합니다.", "억 원·조 원/일", "키움증권 일봉 · KSTOCK 공개 거래대금 집계", "해당 종목의 공개 가격 기준일. 기업 정보 수집일과 별개입니다.", "거래량×최종 종가로 추정하지 않습니다. 자료 부족·단위 미확인은 미관측으로 남깁니다."),
  volatility60: meaning("최근 일별 수익률의 변동을 연율로 환산한 값입니다.", "최근 최대 60개 일별 수익률(%)의 모집단 표준편차 × √252. 수익률 = (당일 종가 ÷ 전일 종가 − 1) × 100.", "%/년", "키움증권 일봉 · KSTOCK 장기 연구 집계", "공개 가격 자료의 기준일까지 최대 61개 종가.", "짧은 이력에서도 계산될 수 있습니다. 60일 누적 수익률이나 ATR과 다르며 미래 변동성 예측이 아닙니다."),
  drawdown6m: meaning("관측 구간에서 앞선 고점 대비 가장 크게 떨어진 비율입니다.", "최근 최대 126개 종가를 순서대로 보며 (종가 ÷ 그때까지의 최고 종가 − 1) × 100의 최솟값.", "%", "키움증권 일봉 · KSTOCK 장기 연구 집계", "공개 가격 자료의 기준일까지 최근 최대 126개 종가.", "종가 기준의 과거 낙폭이며 장중 최대 손실이나 앞으로의 손실 한도가 아닙니다. 짧은 이력에서는 관측 구간만 비교합니다."),
  riskScore: meaning("공매도 활동과 대차 변화를 환산한 KSTOCK 공매도·대차 위험점수입니다.", "각 위험값 = 100 × (관측값−시작값) ÷ (만점값−시작값), 0~100으로 제한. 기본 기준은 거래량·거래대금 비중 10~40%, 거래대금 배율 2~6배, 대차 5일 변화 10~50%. 일별·5일·20일 위험값을 기간 비중으로 합산하고, 거래대금 비중·배율을 근거 비중으로 합쳐 공매도 활동점수를 만듭니다. 대차 위험값에 공매도 활동점수 ÷ 100을 곱한 뒤, 공매도·대차 비중으로 최종 합산합니다.", "0~100점", `${flowSource} · 공개 점수 정책`, flowDate, "점수는 산출 당시 관측값 기준이며, 추가 보완된 거래대금 수치와 기준이 다를 수 있습니다. 실제 가중치는 공개 정책을 따릅니다. 사용자 감점 계산은 브라우저 설정을 사용하며 위험 범위 배율에 따라 만점 기준이 달라질 수 있습니다. 구형 자료는 거래대금 근거를 제외합니다. 미관측 근거는 해당 기여 없이 자료 충족도에 반영하고 당일 공매도 비중이 없으면 미산출입니다. 하락확률·공식 KRX 지정·매도 신호가 아닙니다."),
  recommendationPenalty: meaning("사용자 비교 점수에서 빼는 공매도·대차 감점입니다.", "현재 브라우저 설정으로 계산한 위험점수 ÷ 100 × 설정한 최대 감점. 최대 감점이 0점이면 차감하지 않습니다.", "점", "키움증권 공매도·대차 관측값 · KSTOCK 사용자 점수 설정", flowDate, "자료 부족이면 감점 미산출로 표시하고 현재 사용자 점수 합산에서 차감하지 않습니다. 미산출을 관측된 위험 0점으로 해석하지 마세요. 주문·매매 설정이 아닙니다."),
  shortTradeRatio: meaning("하루 전체 체결수량 중 공매도 체결수량의 비중입니다.", "공매도 체결수량 ÷ 전체 거래량 × 100. 키움의 당일 거래비중 제공값을 표시합니다.", "%", flowSource, flowDate, "남아 있는 공매도 잔고 비율이 아닙니다. 자료 없음·미관측은 관측된 0%와 다릅니다."),
  shortTradeRatio5d: meaning("하루별 공매도 거래량 비중의 최근 5관측일 평균입니다.", "기준일을 포함한 최근 5개 관측값의 합 ÷ 5. 5개가 모두 있어야 산출합니다.", "%", flowSource, flowDate, "5일 공매도 총수량 ÷ 5일 전체 거래량으로 구하는 통합비율과 다릅니다."),
  shortTradeRatio20d: meaning("하루별 공매도 거래량 비중의 최근 20관측일 평균입니다.", "기준일을 포함한 최근 20개 관측값의 합 ÷ 20. 20개가 모두 있어야 산출합니다.", "%", flowSource, flowDate, "20일 총수량으로 구하는 통합비율이 아니며 부족한 관측을 0으로 채우지 않습니다."),
  shortTradeValue: meaning("기준일 공매도로 체결된 금액의 합계입니다.", "키움 공매도 거래대금 제공값을 원 단위로 환산해 저장하고, 화면은 1억·1조 원 단위로 줄여 표시합니다.", "억 원·조 원 (원 단위 원자료)", flowSource, flowDate, "남아 있는 공매도 잔고 금액이 아닙니다. 표시 반올림은 원자료를 바꾸지 않습니다."),
  shortTradeValueRatio: meaning("하루 전체 거래대금 중 공매도 거래대금의 비중입니다.", "같은 기준일 공매도 거래대금(원) ÷ 전체 거래대금(원) × 100.", "%", flowSource, flowDate, "금액 비중이며 거래량 비중과 다릅니다. 같은 날 분모가 없거나 0이면 미관측입니다."),
  shortTradeValue40d: meaning("당일 공매도 거래대금이 직전 관측 평균의 몇 배인지 비교합니다.", "당일 공매도 거래대금 ÷ 직전 40개 관측일 공매도 거래대금의 산술평균. 평균에서 당일은 제외합니다.", "배", flowSource, flowDate, "직전 40개 값이 모두 있고 평균이 양수여야 산출합니다. KSTOCK 계산이며 공식 KRX 과열 지정 수치와 다를 수 있습니다."),
  shortAveragePrice: meaning("기준일 공매도 체결의 평균 가격입니다.", "키움증권 공매도 평균가 제공값을 표시합니다. 개념상 공매도 거래대금 ÷ 체결수량이며, 화면에서 반올림된 거래대금으로 다시 계산하지 않습니다.", "원/주", flowSource, flowDate, "현재 남은 공매도 포지션의 평단가나 손익분기점이 아닙니다."),
  loanChange5d: meaning("대차 계약 잔량의 5관측일 변화율입니다.", "(기준일 대차잔고 ÷ 5개 관측일 전 대차잔고 − 1) × 100.", "%", flowSource, flowDate, "이전 잔고가 없거나 0이면 미관측입니다. 실제 공매도 잔고나 예정 매도물량이 아닙니다."),
  loanBalance: meaning("빌린 뒤 아직 상환되지 않은 주식의 대차 계약 잔량입니다.", "키움증권 대차잔고 제공 수량을 표시합니다.", "주", flowSource, flowDate, "실제 공매도 순보유잔고와 다릅니다. 미관측은 0주가 아닙니다."),
  financialBasis: meaning("재무 수치가 속한 보고기간과 연결·별도 기준입니다.", "선택된 사업연도·보고서의 연결(CFS) 자료를 우선 사용하고 없으면 별도(OFS)를 사용합니다. 한 회사의 연결·별도 계정을 섞지 않습니다.", "연도·보고서·연결/별도", financialSource, financialDate, "가격 기반 PER/PBR/ROE와 재무 기준이 같다고 가정하지 마세요. 이용 가능한 과거 보고서가 유지될 수 있습니다."),
  financialIncome: meaning("매출액·영업이익·순이익은 선택 보고서의 손익 계정 금액입니다.", "누적금액 제공 시 이를 우선 사용하고 없으면 보고서의 당기금액을 사용합니다. 누적 여부는 해당 기업 자료로 표시하며 분기 차감이나 연환산을 하지 않습니다.", "억 원·조 원 (원 단위 원자료)", financialSource, financialDate, "누적 실적은 해당 분기만의 실적과 다릅니다. 누적 여부가 확인되지 않으면 누적이라고 단정하지 않으며 결측은 미관측입니다."),
  debtRatio: meaning("자기자본에 대한 부채의 비율입니다.", "같은 보고서·연결/별도 기준의 부채총계 ÷ 자본총계 × 100.", "%", financialSource, financialDate, "자본총계가 없거나 0 이하이면 미관측입니다. 부채총계 ÷ 자산총계와 다릅니다."),
  operatingMargin: meaning("매출에서 영업이익이 차지하는 비율입니다.", "같은 보고서·연결/별도 기준의 영업이익 ÷ 매출액 × 100.", "%", financialSource, financialDate, "매출이 없거나 0 이하이면 미관측입니다. 순이익률과 다르며 누적·당기 기준을 확인하세요."),
  industryBaseline: meaning("등락률과 비교 기준선의 차이를 구분합니다.", "등락률 = (기준일 종가 ÷ 기간 시작 종가 − 1) × 100. 산업·전체 후보 평균은 해당 기간 관측 종목의 단순 평균. 산업 페이지의 대비 그래프는 선택 기업을 켜면 산업 평균=0, 끄면 전체 후보 평균=0입니다. 상세 표의 종목−산업, 산업−전체 후보는 각각 이름에 적힌 두 수익률의 차이입니다.", "등락률 %, 차이 %p", "키움증권 일봉 · KSTOCK 공개 후보·산업 분류", "공개 가격 자료의 기준일. 5일·1개월·3개월·6개월·1년은 겹치는 관측 기간입니다.", "산업−전체 후보는 산업 상태 판단과 같은 방향입니다. 전체 후보 평균은 KOSPI·KOSDAQ 지수가 아닙니다. 그래프는 시간순 주가 경로가 아니며 결측을 0으로 연결하지 않습니다."),
  disclosureCategory: meaning("공시 제목의 단어로 공시 성격을 묶는 KSTOCK 분류입니다.", "사업·반기·분기보고서 → 정기공시, 대량보유·임원/주요주주·의결권대리 → 지분공시, 주요사항보고·판매/공급계약·자기주식·증자·합병·분할·영업정지 → 주요경영, 그 외 → 기타공시. 이 순서로 먼저 맞는 분류를 사용합니다.", "분류명 (수치 계산 없음)", "OpenDART 공시 목록·공식 원문 · KSTOCK 제목 분류", "각 공시 접수일. 실제 사건일이나 실적 기준일과 다를 수 있습니다.", "공식 투자판단 등급이나 호재·악재 판정이 아닙니다. 정정 여부와 내용을 DART 원문에서 확인하세요. 자료 미제공과 최근 공시 없음은 다릅니다."),
} as const;

export const PUBLIC_COMPANY_HELP_ENTRIES = [
  ["시가총액", PUBLIC_METRIC_HELP.marketCap], ["PER · 적자 PER", PUBLIC_METRIC_HELP.per],
  ["PBR", PUBLIC_METRIC_HELP.pbr], ["ROE", PUBLIC_METRIC_HELP.roe],
] as const;
export const PUBLIC_FINANCIAL_HELP_ENTRIES = [
  ["재무 기준 · 연결/별도", PUBLIC_METRIC_HELP.financialBasis], ["매출액 · 영업이익 · 순이익", PUBLIC_METRIC_HELP.financialIncome],
  ["부채비율", PUBLIC_METRIC_HELP.debtRatio], ["영업이익률", PUBLIC_METRIC_HELP.operatingMargin],
] as const;
export const PUBLIC_SHORT_LOAN_HELP_ENTRIES = [
  ["KSTOCK 공매도·대차 위험점수", PUBLIC_METRIC_HELP.riskScore], ["공매도·대차 감점", PUBLIC_METRIC_HELP.recommendationPenalty],
  ["공매도 거래량 비중", PUBLIC_METRIC_HELP.shortTradeRatio], ["공매도 거래량 비중 · 5일 평균", PUBLIC_METRIC_HELP.shortTradeRatio5d],
  ["공매도 거래량 비중 · 20일 평균", PUBLIC_METRIC_HELP.shortTradeRatio20d], ["공매도 거래대금", PUBLIC_METRIC_HELP.shortTradeValue],
  ["공매도 거래대금 비중", PUBLIC_METRIC_HELP.shortTradeValueRatio], ["공매도 거래대금 · 직전 40일 평균 대비", PUBLIC_METRIC_HELP.shortTradeValue40d],
  ["공매도 평균 체결가", PUBLIC_METRIC_HELP.shortAveragePrice], ["대차잔고", PUBLIC_METRIC_HELP.loanBalance],
  ["대차잔고 5일 변화", PUBLIC_METRIC_HELP.loanChange5d],
] as const;
