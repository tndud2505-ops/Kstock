import { useQuery } from "@tanstack/react-query";
import { useState, type ComponentProps, type ReactNode } from "react";
import type { PublicStockDetail, PublicStockCandle, PublicStockIndustryPerformance, PublicStockDisclosureItem, PublicStockDisclosurePayload } from "@shared/types/publicStocks";
import { PublicScoreExplanation } from "@shared/components/PublicScoreExplanation";
import { StockIndustryReturnChart, industryReturnLabels, industryReturnValues } from "@shared/components/StockIndustryPerformance";
import { totalExplanation, leadLagExplanation, qualityExplanation, penaltyExplanation } from "@shared/utils/publicScoreExplanation";
import { PUBLIC_METRIC_HELP, PUBLIC_COMPANY_HELP_ENTRIES, PUBLIC_FINANCIAL_HELP_ENTRIES, PUBLIC_SHORT_LOAN_HELP_ENTRIES } from "@shared/utils/publicMetricHelp";
import { PUBLIC_SCORE_HELP_ENTRIES, LEAD_LAG_SCORE_HELP, QUALITY_SCORE_HELP, SHORT_LOAN_PENALTY_HELP } from "@shared/utils/publicChartScoreHelp";
import { effectivePublicScore, type PublicParameterSettings } from "@shared/utils/publicParameterSettings";
import { formatNumber, formatInteger } from "@shared/utils/formatters";
import { formatPublicIndustryLabel } from "@shared/utils/publicLabels";
import { boxLevelText } from "@shared/utils/publicBoxObservation";
import { rsiReading } from "@shared/components/chartIndicators";
import { DART_DISCLOSURE_SEARCH_URL, disclosureDateKey, formatDisclosureDate, officialDisclosureUrl } from "@shared/utils/publicDisclosures";
import { fetchCompanyFinancials } from "../../api/companyFinancials";
import { getCompanyFinancialValues } from "../../components/companyFinancialValues";
import { fetchCompanyFundamentals } from "../../api/companyFundamentals";
import { formatCompanyMarketCap, formatCompanyMeasurement, formatCompanyPer, formatCompanyObservationTime } from "../../components/CompanyFacts";
import { ComparisonEvidenceDetails } from "./ComparisonEvidenceDetails";
import { usePanelDisplayOptions } from "./PanelDisplayOptions";
import { displayPatternDate } from "./patternPresentation";
import { DetailValues as Pairs, DetailDisclosure } from "./DetailPanelPrimitives";
import { DetailHelp, MetricHelpEntries } from "./DetailHelp";
import { DetachableInfoSection } from "./DetachableInfoSection";

type Risk = { score: unknown; penalty: number | null; ratio: unknown; ratio5: unknown; ratio20: unknown; value: unknown; valueRatio: unknown; value40: unknown; average: unknown; loanChange: unknown; loanBalance: unknown; date?: string | null };
const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const measurement = (value: unknown, digits = 2, suffix = "") => finite(value) ? `${formatNumber(value, digits)}${suffix}` : "—";
// Keep a tiny nonzero ATR visibly nonzero instead of rounding it to 0.00%.
const atrText = (value: unknown) => finite(value) && value > 0 && value < 0.005 ? "0.01% 미만" : measurement(value, 2, "%");
const signed = (value: unknown, suffix = "%") => finite(value) ? `${value > 0 ? "+" : ""}${formatCompanyMeasurement(value, suffix, 1)}` : "—";
const money = (value: unknown) => finite(value) ? `${formatInteger(value)}원` : "—";
const penaltyText = (value: number | null) => value === null ? "—" : `${value > 0 ? "−" : ""}${formatNumber(value, 1)}점`;
// Direction color for signed changes only; plain magnitudes (ATR, ROE, ratios) stay ink-colored.
const direction = (value: unknown) => finite(value) && value !== 0 ? (value > 0 ? "is-up" : "is-down") : undefined;
const price = (value: unknown) => finite(value) ? formatInteger(value) : "—";
// One reading per segment; a narrow panel wraps between segments, never inside one.
function Segments({ items }: { items: Array<{ label?: string; value: ReactNode; tone?: string }> }) {
  return <>{items.map((item, index) => <span key={index} className="stock-info-segment">
    {index ? <span className="stock-info-segment-label"> · </span> : null}
    {item.label && <span className="stock-info-segment-label">{item.label} </span>}<span className={item.tone}>{item.value}</span>
  </span>)}</>;
}
const INDUSTRY_PERIOD_LABELS = { "12m": "1년", "6m": "6개월", "3m": "3개월", "1m": "1개월", "5d": "5일" };
function FilingTitle({ filing }: { filing: PublicStockDisclosureItem }) {
  const url = officialDisclosureUrl(filing.source_url);
  return url ? <a href={url} target="_blank" rel="noreferrer">{filing.title} <span aria-hidden="true">↗</span></a> : <span>{filing.title}</span>;
}

function ShortLoanReadings({ risk, shortMissing }: { risk: Risk; shortMissing: boolean }) {
  const shortValue = (text: string) => shortMissing ? "자료 없음" : text;
  const ratios = [
    { label: "당일", value: risk.ratio },
    { label: "5일 평균", value: risk.ratio5 },
    { label: "20일 평균", value: risk.ratio20 },
  ];
  const ratioScale = Math.max(0, ...ratios.map(({ value }) => finite(value) ? value : 0));
  const difference = !shortMissing && finite(risk.ratio) && finite(risk.ratio5) ? risk.ratio - risk.ratio5 : null;
  const comparison = difference !== null && Math.abs(difference) >= .005
    ? `5일 평균보다 ${formatNumber(Math.abs(difference), 2)}%p ${difference < 0 ? "낮음" : "높음"}` : null;

  return <div className="stock-info-short-readings">
    <div className="stock-info-short-group">
      <h3>공매도 거래량 비중</h3>
      <dl className="stock-info-short-ratios">
        {ratios.map(({ label, value }) => {
          const fill = !shortMissing && finite(value) && value > 0 && ratioScale > 0 ? value / ratioScale * 100 : 0;
          return <div key={label}>
            <dt>{label}</dt>
            <dd>
              <span className="stock-info-short-track" aria-hidden="true"><i style={{ width: `${fill}%` }} /></span>
              <strong>{shortValue(measurement(value, 2, "%"))}</strong>
            </dd>
          </div>;
        })}
      </dl>
      {comparison && <p className="stock-info-short-comparison">{comparison}</p>}
    </div>
    <div className="stock-info-short-group">
      <h3>대차잔고</h3>
      <Pairs items={[
        { label: "5일 변화", value: signed(risk.loanChange) },
        { label: "잔고", value: finite(risk.loanBalance) ? `${formatInteger(risk.loanBalance)}주` : "—" },
      ]} />
    </div>
    <div className="stock-info-short-group">
      <h3>공매도 거래·체결</h3>
      <Pairs items={[
        { label: "공매도 거래대금", value: shortValue(finite(risk.value) ? formatCompanyMarketCap(risk.value) : "—") },
        { label: "공매도 거래대금 비중", value: shortValue(measurement(risk.valueRatio, 2, "%")) },
        { label: "거래대금 · 직전 40일 평균 대비", value: shortValue(measurement(risk.value40, 2, "배")) },
        { label: "공매도 평균 체결가", value: shortValue(money(risk.average)) },
      ]} />
    </div>
    <div className="stock-info-short-group">
      <h3>점수</h3>
      <Pairs items={[
        { label: "KSTOCK 위험점수", value: measurement(risk.score, 1, "점"), wide: true },
      ]} />
    </div>
  </div>;
}

function ScoreEvidence({ title, rows, help }: { title: string; rows: ComponentProps<typeof PublicScoreExplanation>["rows"]; help?: ReactNode }) {
  return <div className="stock-info-score-evidence"><PublicScoreExplanation title={title} rows={rows} />{help && <DetailHelp title={title}>{help}</DetailHelp>}</div>;
}

export function StockInfoPanel({ code, name, detail, scores, parameterSettings, comparison, characteristics, latest, latestRsi, rsiDate, industry, industryState, foreignAverage, risk, disclosures, mobile }: {
  code: string; name: string; detail: PublicStockDetail | null; scores: ReturnType<typeof effectivePublicScore> | null;
  parameterSettings: PublicParameterSettings; comparison: ComponentProps<typeof ComparisonEvidenceDetails>["comparison"];
  characteristics: ReactNode; latest?: PublicStockCandle; latestRsi?: number | null; rsiDate?: string;
  industryState?: string; industry?: PublicStockIndustryPerformance | null; foreignAverage: { key: string; value: number } | null;
  risk: Risk; disclosures?: PublicStockDisclosurePayload | null; mobile: boolean;
}) {
  const display = usePanelDisplayOptions("info");
  const [industryMode, setIndustryMode] = useState<"absolute" | "relative">("absolute");
  const industryPeriods = Object.entries(INDUSTRY_PERIOD_LABELS).flatMap(([key, label]) => {
    const period = industry?.periods.find(item => item.key === key);
    return period ? [{ ...period, label }] : [];
  });
  // Keep the existing preference identities so earlier choices survive the redesign.
  const options = [{ id: "score", label: "사용자 점수" }, { id: "industry", label: "산업군" }, { id: "chart", label: "차트 상태" }, { id: "risk", label: "공매도" }, { id: "disclosures", label: "공시" }];
  const sections: Record<string, string> = { score: "score", industry: "industry", chart: "chart", risk: "short", disclosures: "filing" };
  const fundamentals = useQuery({ queryKey: ["public", "company-fundamentals"], queryFn: ({ signal }) => fetchCompanyFundamentals({ signal }), staleTime: 5 * 60 * 1000, retry: false });
  const financials = useQuery({ queryKey: ["public", "company-financials"], queryFn: ({ signal }) => fetchCompanyFinancials({ signal }), staleTime: 5 * 60 * 1000, retry: false });
  const financial = getCompanyFinancialValues(code, financials.data);
  const financialItem = financials.data?.stocks[code];
  const observedFinancial = financialItem?.code === code && financialItem.status === "observed" ? financialItem : null;
  const company = fundamentals.data?.stocks[code];
  const availableCompany = company?.code === code && company.status !== "unavailable" ? company : null;
  const companyValue = (value: number | null | undefined, unit = "") => finite(value) ? formatCompanyMeasurement(value, unit) : "—";
  const qualityAvailability = { available: detail?.total_score != null, reason: '공개 점수 미산출' };
  const score = scores?.totalScore ?? null;
  const filingRows = [...(disclosures?.disclosures || [])].filter(item => item.title?.trim()).sort((a, b) => disclosureDateKey(b.received_at).localeCompare(disclosureDateKey(a.received_at))).slice(0, 8);
  const priceDateLabel = displayPatternDate(latest?.date);
  const rsiDateLabel = displayPatternDate(rsiDate);
  const rsiValue = finite(latestRsi) ? `${measurement(latestRsi, 1)} · ${rsiReading(latestRsi)}${rsiDate && rsiDateLabel !== priceDateLabel ? ` · ${rsiDateLabel}` : ""}` : "—";
  const candleLabel = `${/^\d{4}\.\d{2}\.\d{2}$/.test(priceDateLabel) ? priceDateLabel.slice(5) : "최근"} 일봉`;
  const boxLower = boxLevelText(detail?.box_lower, detail?.box_status), boxUpper = boxLevelText(detail?.box_upper, detail?.box_status);
  const boxRange = finite(detail?.box_lower) && finite(detail?.box_upper) && detail.box_lower > 0 && detail.box_upper > 0
    ? `${price(detail.box_lower)} ~ ${boxUpper}` : boxLower;
  return <div className="stock-info-panel">
    <div className="stock-info-display-row"><div role="group" aria-label="정보 항목 표시">{options.map(option => <button key={option.id} type="button" aria-pressed={!display.hidden.includes(option.id)} aria-controls={`c2-section-${sections[option.id]}`} onClick={() => display.toggle(option.id)}>{option.label}</button>)}</div></div>
    {mobile && <div className="stock-mobile-info-source"><strong>{name}</strong><span>{code} · {displayPatternDate(latest?.date)} {latest?.volume === 0 ? "기준가 · 거래 없음" : "종가"}</span></div>}
    <DetachableInfoSection id="c2-section-score" hidden={display.hidden.includes("score")} className="stock-full-chart-section-score" title="사용자 점수"
      heading={<><strong className="stock-info-total-score">{measurement(score, 1)}<small>점</small></strong><DetailHelp title="사용자 점수"><MetricHelpEntries entries={PUBLIC_SCORE_HELP_ENTRIES} /></DetailHelp></>}>
      <Pairs items={[{ label: "선행·후행", value: measurement(scores?.leadLagScore, 1) }, { label: "거래 품질", value: qualityAvailability.available ? measurement(scores?.qualityScore, 1) : "—" }, { label: "공매도·대차 감점", value: penaltyText(scores?.anomalyPenalty ?? null), wide: true }, { label: "차트 점수", value: measurement(scores?.chartTypeScore, 1) }, { label: "추세·가격 위치", value: measurement(scores?.trendStructureScore, 1) }]} />
      <DetailDisclosure title="점수 근거">
        {scores && detail && <>
          <ScoreEvidence title="선행·후행 점수 근거" rows={leadLagExplanation(detail)} help={<p>{LEAD_LAG_SCORE_HELP}</p>} />
          <ScoreEvidence title="거래 품질 점수 근거" rows={qualityExplanation(detail, parameterSettings.qualityWeights, qualityAvailability)} help={<p>{QUALITY_SCORE_HELP}</p>} />
          <ScoreEvidence title="공매도·대차 감점 근거" rows={penaltyExplanation(detail, parameterSettings)} help={<p>{SHORT_LOAN_PENALTY_HELP}</p>} />
        </>}
        {parameterSettings.scoreBasis === "comparison" ? <><ComparisonEvidenceDetails comparison={comparison} bucket="pattern" /><ComparisonEvidenceDetails comparison={comparison} bucket="trend" /></> : <><ScoreEvidence title="차트 점수 근거" rows={[{ label: "현재 점수", value: measurement(scores?.chartTypeScore, 1) }]} /><ScoreEvidence title="추세·가격 위치 점수 근거" rows={[{ label: "현재 점수", value: measurement(scores?.trendStructureScore, 1) }]} /></>}
        {scores && <ScoreEvidence title="사용자 점수 합산" rows={totalExplanation(scores, parameterSettings, qualityAvailability)} />}
      </DetailDisclosure>
    </DetachableInfoSection>
    <DetachableInfoSection id="c2-section-industry" hidden={display.hidden.includes("industry")} className="stock-full-chart-section-industry" title={industry ? `산업군(${formatPublicIndustryLabel(industry.industry_label || industry.group_key)})` : "산업군"}
      heading={<><span className="stock-info-industry-state">{industryState || "—"}</span><DetailHelp title="산업군·기업 정보"><MetricHelpEntries entries={[["산업 대비 기준선", PUBLIC_METRIC_HELP.industryBaseline], ...PUBLIC_COMPANY_HELP_ENTRIES, ...PUBLIC_FINANCIAL_HELP_ENTRIES]} /><p>기업 정보 수집: {formatCompanyObservationTime(availableCompany?.collected_at)}</p><p>현재 재무 기준: {financial.period} · 결산일 {observedFinancial?.period_end || "미관측"} · {observedFinancial ? observedFinancial.cumulative_income ? "누적 손익" : "당기금액 · 누적 여부 미확인" : "미관측"}<br />재무 자료 갱신: {formatCompanyObservationTime(financials.data?.updated_at)}</p></DetailHelp></>}>
      {industryPeriods.length ? <>
        <div className="stock-info-return-mode" role="group" aria-label="산업군 표 표시 방식">
          <button type="button" aria-pressed={industryMode === "absolute"} onClick={() => setIndustryMode("absolute")}>등락률 (%)</button>
          <button type="button" aria-pressed={industryMode === "relative"} onClick={() => setIndustryMode("relative")}>산업 대비 (%p)</button>
        </div>
        <StockIndustryReturnChart periods={industryPeriods} mode={industryMode} />
        <div className="stock-info-period-scroll"><table className="stock-info-period-table" aria-label="기간별 산업군 수익률 비교"><thead><tr><th scope="col">기간</th>{industryReturnLabels(industryMode).map(label => <th scope="col" key={label}>{label}</th>)}</tr></thead><tbody>{industryPeriods.map(period => {
          const relative = industryMode === "relative";
          const unit = relative ? "%p" : "%";
          return <tr key={period.key}><th scope="row">{period.label}</th>{industryReturnValues(period, industryMode).map((value, index) => <td key={index} className={direction(value)}>{signed(value, unit)}</td>)}</tr>;
        })}</tbody></table></div>
      </> : <p className="stock-info-meta" role="status">산업군 비교 자료가 없습니다.</p>}
      <p className="stock-info-company-label">기업 정보</p><Pairs items={[{ label: "시가총액", value: finite(availableCompany?.market_cap_krw) ? formatCompanyMarketCap(availableCompany.market_cap_krw) : "—" }, { label: "PER", value: formatCompanyPer(availableCompany?.per, availableCompany?.roe, "—") }, { label: "PBR", value: companyValue(availableCompany?.pbr, "배") }, { label: "ROE", value: companyValue(availableCompany?.roe, "%") }, ...[{ label: "매출액", value: financial.revenue }, { label: "영업이익", value: financial.operatingIncome }, { label: "순이익", value: financial.netIncome }, { label: "부채비율", value: financial.debtRatio }, { label: "영업이익률", value: financial.operatingMargin }].map(item => ({ ...item, tone: item.value === "미관측" ? "is-unavailable" : undefined }))]} />
      <p className={`stock-info-meta${financial.period === "미관측" ? " is-unavailable" : ""}`}>재무 기준 {financial.period}</p>
      {company?.status === "stale" && <p className="stock-info-meta" role="status">기업 정보 지연</p>}
      <div className="stock-info-industry-foot">{industry && <a href={`/longterm/${encodeURIComponent(industry.group_key)}?stock=${encodeURIComponent(code)}`}>산업군 전체 보기 →</a>}
      </div>
    </DetachableInfoSection>
    <DetachableInfoSection id="c2-section-chart" hidden={display.hidden.includes("chart")} className="stock-full-chart-section-chart" title="차트 상태"
      heading={<><span className="stock-info-meta">{priceDateLabel} · 일봉 기준</span><DetailHelp title="차트 지표"><MetricHelpEntries entries={[["14일 ATR", PUBLIC_METRIC_HELP.atr], ["거래량 배율", PUBLIC_METRIC_HELP.volumeRatio]]} /><p>RSI(14)는 최근 종가의 상승폭과 하락폭을 비교한 0~100 지표입니다. 30 미만은 과매도, 70 초과는 과매수 참고 구간이며 그 사이는 중립으로 표시합니다.</p><p>이동평균 거리: (종가 − 이동평균) ÷ 이동평균. +는 선 위, −는 선 아래입니다.</p><p>일봉 값은 표시한 날짜의 마감 일봉입니다.</p><p>40일 추정 범위: 최근 40거래일 저가의 18백분위 ~ 고가의 82백분위. 외국인 매수 평균가: 관측 기간 매수대금 ÷ 매수수량(원/주). 실제 보유 평단가가 아닙니다.</p></DetailHelp></>}>
      <Pairs items={[
        { label: "차트 특징", value: characteristics, text: true, wide: true },
        { label: "RSI(14)", value: rsiValue, text: true, wide: true },
        { label: "이동평균 거리", value: <Segments items={[{ label: "20일", value: signed(detail?.gap20), tone: direction(detail?.gap20) }, { label: "60일", value: signed(detail?.gap60), tone: direction(detail?.gap60) }]} />, text: true, wide: true },
        { label: "변동성", value: <Segments items={[{ label: "14일 ATR", value: atrText(detail?.atr_definition === "wilder_true_range_14_v1" ? detail.atr : null) }, { label: "거래량 5일/20일", value: measurement(detail?.vol_ratio, 2, "배") }]} />, text: true, wide: true },
        { label: candleLabel, value: <Segments items={[{ label: "시", value: price(latest?.open) }, { label: "고", value: price(latest?.high) }, { label: "저", value: price(latest?.low) }, { value: finite(latest?.volume) ? `${formatInteger(latest.volume)}주` : "—" }]} />, text: true, wide: true },
        { label: "40일 추정 범위", value: boxRange, text: true, wide: true },
        { label: foreignAverage ? `외국인 ${foreignAverage.key.replace("d", "일")} 매수 평균가` : "외국인 20일 매수 평균가", value: money(foreignAverage?.value), wide: true },
      ]} />
    </DetachableInfoSection>
    <DetachableInfoSection id="c2-section-short" hidden={display.hidden.includes("risk")} className="stock-full-chart-section-risk" title="공매도·대차"
      heading={<><span className="stock-info-meta">{displayPatternDate(risk.date)}</span><DetailHelp title="공매도·대차"><p>—는 미관측입니다.</p><MetricHelpEntries entries={PUBLIC_SHORT_LOAN_HELP_ENTRIES} /></DetailHelp></>}>
      <ShortLoanReadings risk={risk} shortMissing={detail?.short_component_status === "missing"} />
    </DetachableInfoSection>
    <DetachableInfoSection id="c2-section-filing" hidden={display.hidden.includes("disclosures")} className="stock-full-chart-section-disclosures" title="공시"
      heading={<><a href={DART_DISCLOSURE_SEARCH_URL} target="_blank" rel="noreferrer">DART 검색 ↗</a><DetailHelp title="공시 분류"><MetricHelpEntries entries={[["공시 분류", PUBLIC_METRIC_HELP.disclosureCategory]]} /></DetailHelp></>}>
      {filingRows[0] && <p className="stock-info-latest-filing"><FilingTitle filing={filingRows[0]} /></p>}
      <DetailDisclosure title="공시">{filingRows.length ? <ul className="stock-info-filings">{filingRows.map((item, index) => <li key={item.receipt_no || index}><span>{formatDisclosureDate(item.received_at)} · {item.category || "분류 미제공"}</span><FilingTitle filing={item} /></li>)}</ul> : <p>{disclosures === undefined ? "공시 자료 불러오는 중…" : disclosures === null ? "공시 자료를 제공하지 않습니다. DART에서 확인하세요." : "최근 공시 없음"}</p>}</DetailDisclosure>
    </DetachableInfoSection>
  </div>;
}
