import { useQuery } from "@tanstack/react-query";
import { useState, type ComponentProps, type ReactNode } from "react";
import type { PublicStockDetail, PublicStockCandle, PublicStockIndustryPerformance, PublicStockDisclosurePayload } from "@shared/types/publicStocks";
import { PublicScoreExplanation } from "@shared/components/PublicScoreExplanation";
import { totalExplanation, leadLagExplanation, qualityExplanation, penaltyExplanation, LEAD_LAG_FORMULA } from "@shared/utils/publicScoreExplanation";
import { effectivePublicScore, type PublicParameterSettings } from "@shared/utils/publicParameterSettings";
import { formatNumber, formatInteger } from "@shared/utils/formatters";
import { formatPublicIndustryLabel } from "@shared/utils/publicLabels";
import { boxLevelText } from "@shared/utils/publicBoxObservation";
import { rsiReading } from "@shared/components/chartIndicators";
import { DART_DISCLOSURE_SEARCH_URL, disclosureDateKey, formatDisclosureDate, officialDisclosureUrl } from "@shared/utils/publicDisclosures";
import { fetchCompanyFundamentals } from "../../api/companyFundamentals";
import { formatCompanyMarketCap, formatCompanyMeasurement, formatCompanyObservationTime } from "../../components/CompanyFacts";
import { ComparisonEvidenceDetails } from "./ComparisonEvidenceDetails";
import { comparisonStateLabel } from "./comparisonScoreView";
import { usePanelDisplayOptions } from "./PanelDisplayOptions";
import { displayPatternDate } from "./patternPresentation";
import { DetailValues as Pairs, DetailDisclosure } from "./DetailPanelPrimitives";

type Risk = { score: unknown; penalty: number | null; ratio: unknown; ratio5: unknown; ratio20: unknown; value: unknown; valueRatio: unknown; value40: unknown; average: unknown; loanChange: unknown; loanBalance: unknown; date?: string | null };
const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const measurement = (value: unknown, digits = 2, suffix = "") => finite(value) ? `${formatNumber(value, digits)}${suffix}` : "—";
// Keep a tiny nonzero ATR visibly nonzero instead of rounding it to 0.00%.
const atrText = (value: unknown) => finite(value) && value > 0 && value < 0.005 ? "0.01% 미만" : measurement(value, 2, "%");
const signed = (value: unknown, suffix = "%") => finite(value) ? `${value > 0 ? "+" : ""}${formatNumber(value, 2)}${suffix}` : "—";
const money = (value: unknown) => finite(value) ? `${formatInteger(value)}원` : "—";
const penaltyText = (value: number | null) => value === null ? "—" : `${value > 0 ? "−" : ""}${formatNumber(value, 1)}점`;
// Direction color for signed changes only; plain magnitudes (ATR, ROE, ratios) stay ink-colored.
const direction = (value: unknown) => finite(value) && value !== 0 ? (value > 0 ? "is-up" : "is-down") : undefined;
const INDUSTRY_PERIOD_LABELS = { "12m": "1년", "6m": "6개월", "3m": "3개월", "1m": "1개월", "5d": "5일" };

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
  const options = [{ id: "score", label: "점수" }, { id: "industry", label: "산업" }, { id: "chart", label: "차트 상태" }, { id: "risk", label: "공매도" }, { id: "disclosures", label: "공시" }];
  const sections: Record<string, string> = { score: "score", industry: "industry", chart: "chart", risk: "short", disclosures: "filing" };
  const fundamentals = useQuery({ queryKey: ["public", "company-fundamentals"], queryFn: ({ signal }) => fetchCompanyFundamentals({ signal }), staleTime: 5 * 60 * 1000, retry: false });
  const company = fundamentals.data?.stocks[code];
  const availableCompany = company?.code === code && company.status !== "unavailable" ? company : null;
  const companyValue = (value: number | null | undefined, unit = "") => finite(value) ? formatCompanyMeasurement(value, unit) : "—";
  const qualityAvailability = { available: detail?.total_score != null, reason: '공개 점수 미산출' };
  const score = scores?.totalScore ?? null;
  const tone = score === null ? "is-muted" : score >= 70 ? "is-positive" : score < 50 ? "is-warning" : "is-neutral";
  const filingRows = [...(disclosures?.disclosures || [])].filter(item => item.title?.trim()).sort((a, b) => disclosureDateKey(b.received_at).localeCompare(disclosureDateKey(a.received_at))).slice(0, 8);
  return <div className="stock-info-panel">
    <div className="stock-info-display-row"><div role="group" aria-label="정보 항목 표시">{options.map(option => <button key={option.id} type="button" aria-pressed={!display.hidden.includes(option.id)} aria-controls={`c2-section-${sections[option.id]}`} onClick={() => display.toggle(option.id)}>{option.label}</button>)}</div></div>
    {mobile && <div className="stock-mobile-info-source"><strong>{name}</strong><span>{code} · {displayPatternDate(latest?.date)} 종가</span></div>}
    <section id="c2-section-score" hidden={display.hidden.includes("score")} className="stock-info-group stock-full-chart-section-score">
      <div className="stock-info-heading"><h2>{parameterSettings.customActive.score || parameterSettings.customActive.anomaly ? "사용자 비교점수" : "현재 비교 점수"}</h2><strong className={`stock-full-chart-score-value ${tone}`}>{measurement(score, 1)}</strong></div>
      <Pairs items={[{ label: "선행·후행", value: measurement(scores?.leadLagScore, 1) }, { label: "차트 점수", value: measurement(scores?.chartTypeScore, 1) }, { label: "추세·가격 위치", value: measurement(scores?.trendStructureScore, 1) }, { label: "거래 품질", value: qualityAvailability.available ? measurement(scores?.qualityScore, 1) : "—" }]} />
      <DetailDisclosure title="점수 근거">
        {scores && detail && <><PublicScoreExplanation title="종합점수 계산" rows={totalExplanation(scores, parameterSettings, qualityAvailability)} /><PublicScoreExplanation title="선행·후행 점수 근거" rows={leadLagExplanation(detail)} detail={LEAD_LAG_FORMULA} /><PublicScoreExplanation title="거래 품질 점수 근거" rows={qualityExplanation(detail, parameterSettings.qualityWeights, qualityAvailability)} detail="ATR은 0%보다 크고 3%보다 작을 때 (1 − ATR ÷ 3) × 100점입니다. 거래량은 평소의 1.2배에서 100점이며 0.5~3배 밖은 0점입니다. 미관측 항목은 제외하고 관측된 항목에 비중을 재배분합니다." /><PublicScoreExplanation title="공매도·대차 감점 근거" rows={penaltyExplanation(detail, parameterSettings)} /></>}
        {parameterSettings.scoreBasis === "comparison" && <ComparisonEvidenceDetails comparison={comparison} />}
      </DetailDisclosure>
    </section>
    <section id="c2-section-industry" hidden={display.hidden.includes("industry")} className="stock-info-group stock-full-chart-section-industry">
      <div className="stock-info-heading"><h2>{industry ? formatPublicIndustryLabel(industry.industry_label || industry.group_key) : "산업"}</h2><span className="stock-info-industry-state">{industryState || "—"}</span></div>
      {industryPeriods.length ? <>
        <div className="stock-info-return-mode" role="group" aria-label="산업군 표 표시 방식">
          <button type="button" aria-pressed={industryMode === "absolute"} onClick={() => setIndustryMode("absolute")}>등락률 (%)</button>
          <button type="button" aria-pressed={industryMode === "relative"} onClick={() => setIndustryMode("relative")}>산업 대비 (%p)</button>
        </div>
        <div className="stock-info-period-scroll"><table className="stock-info-period-table" aria-label="기간별 산업군 수익률 비교"><thead><tr><th scope="col">기간</th><th scope="col">종목</th><th scope="col">산업 평균</th><th scope="col">전체 후보 평균</th></tr></thead><tbody>{industryPeriods.map(period => {
          const relative = industryMode === "relative";
          const unit = relative ? "%p" : "%";
          const baseline = period.industry_return_pct;
          const stock = relative ? period.excess_return_pct : period.stock_return_pct;
          const sector = relative ? (finite(baseline) ? 0 : null) : baseline;
          const market = relative ? (finite(period.market_return_pct) && finite(baseline) ? period.market_return_pct - baseline : null) : period.market_return_pct;
          return <tr key={period.key}><th scope="row">{period.label}</th>{[stock, sector, market].map((value, index) => <td key={index} className={direction(value)}>{signed(value, unit)}</td>)}</tr>;
        })}</tbody></table></div>
      </> : <p className="stock-info-meta" role="status">산업군 비교 자료가 없습니다.</p>}
      <p className="stock-info-company-label">기업 정보</p><Pairs items={[{ label: "시가총액", value: finite(availableCompany?.market_cap_krw) ? formatCompanyMarketCap(availableCompany.market_cap_krw) : "—" }, { label: "PER", value: companyValue(availableCompany?.per, "배") }, { label: "PBR", value: companyValue(availableCompany?.pbr, "배") }, { label: "ROE", value: companyValue(availableCompany?.roe, "%") }]} />
      <p className="stock-info-meta">출처 키움증권 · 수집 {company?.collected_at ? formatCompanyObservationTime(company.collected_at) : "—"}{company?.status === "stale" ? " · 자료 지연" : ""}</p>
      <div className="stock-info-industry-foot">{industry && <a href={`/longterm/${encodeURIComponent(industry.group_key)}?stock=${encodeURIComponent(code)}`}>산업군 전체 보기 →</a>}
      <DetailDisclosure title="산업">
        <p>{industry?.candidate_count ?? "—"}종목{industry?.sub_industry_label ? ` · 세부 업종 ${industry.sub_industry_label}` : ""}</p>
        <p>PER·PBR·ROE는 공개 자료 기준이며, 재무 기준기간과 연결·별도 기준은 제공되지 않습니다. 등락률은 각 기간의 실제 수익률(%)이며, 산업 대비는 각 수익률에서 같은 산업군 평균을 뺀 차이(%p)입니다. 전체 후보 평균은 시장 지수가 아닙니다.</p>
      </DetailDisclosure></div>
    </section>
    <section id="c2-section-chart" hidden={display.hidden.includes("chart")} className="stock-info-group stock-full-chart-section-chart">
      <div className="stock-info-heading"><h2>차트 상태</h2><span className="stock-info-meta">{displayPatternDate(latest?.date)}</span></div><Pairs items={[{ label: "차트 특징", value: characteristics, text: true }, { label: "RSI(14)", value: measurement(latestRsi) }, { label: "20일선과 거리", value: signed(detail?.gap20), tone: direction(detail?.gap20) }, { label: "14일 ATR", value: atrText(detail?.atr_definition === "wilder_true_range_14_v1" ? detail.atr : null) }]} />
      <DetailDisclosure title="차트 상태"><Pairs items={[
        { label: "기여 상태", value: comparisonStateLabel(comparison), wide: true, text: true }, { label: "기존 보조 신호", value: ({ BULLISH_CANDIDATE: "상승 신호 우세", NEUTRAL: "관망", BEARISH_WATCH: "하락 주의", BREAKDOWN: "지지 이탈", READ_ONLY: "읽기 전용" } as Record<string, string>)[detail?.signal_state || ""] || "—", wide: true, text: true }, { label: "RSI(14) 구간", value: finite(latestRsi) ? `${rsiReading(latestRsi)} · ${displayPatternDate(rsiDate)}` : "자료 부족", wide: true, text: true },
        { label: "시가", value: money(latest?.open) }, { label: "고가", value: money(latest?.high) }, { label: "저가", value: money(latest?.low) }, { label: "거래량", value: finite(latest?.volume) ? `${formatInteger(latest.volume)}주` : "—" },
        { label: "5일·20일 평균 거래량 비율", value: measurement(detail?.vol_ratio, 2, "배"), wide: true }, { label: "60일선과 거리", value: signed(detail?.gap60), wide: true, tone: direction(detail?.gap60) }, { label: "40거래일 박스 상단", value: boxLevelText(detail?.box_upper, detail?.box_status), wide: true, text: true }, { label: "40거래일 박스 하단", value: boxLevelText(detail?.box_lower, detail?.box_status), wide: true, text: true }, { label: foreignAverage ? `외국인 ${foreignAverage.key.replace("d", "일")} 매수 평균가` : "외국인 20일 매수 평균가", value: money(foreignAverage?.value), wide: true },
      ]} /><p>RSI는 0~100 지표입니다. ATR은 갭을 포함한 14일 평균 진폭의 종가 대비 비율이며 방향을 뜻하지 않습니다. 외국인 매수 평균가는 실제 보유 평단가가 아닙니다.</p></DetailDisclosure>
    </section>
    <section id="c2-section-short" hidden={display.hidden.includes("risk")} className="stock-info-group stock-full-chart-section-risk">
      <div className="stock-info-heading"><h2>공매도·대차</h2><span className="stock-info-meta">{displayPatternDate(risk.date)}</span></div><Pairs items={[{ label: "공매도 거래량 비중", value: measurement(risk.ratio, 2, "%") }, { label: "대차잔고 5일 변화", value: signed(risk.loanChange), tone: direction(risk.loanChange) }]} />
      <DetailDisclosure title="공매도"><Pairs items={[{ label: "KSTOCK 위험점수", value: measurement(risk.score, 1) }, { label: "추천 감점", value: penaltyText(risk.penalty) }, { label: "5일 평균 공매도 비중", value: measurement(risk.ratio5, 2, "%") }, { label: "20일 평균 공매도 비중", value: measurement(risk.ratio20, 2, "%") }, { label: "공매도 거래대금", value: money(risk.value), wide: true }, { label: "공매도 거래대금 비중", value: measurement(risk.valueRatio, 2, "%"), wide: true }, { label: "직전 40관측일 대비", value: measurement(risk.value40, 2, "배"), wide: true }, { label: "공매도 평균 체결가", value: money(risk.average), wide: true }, { label: "대차잔고", value: finite(risk.loanBalance) ? `${formatInteger(risk.loanBalance)}주` : "—", wide: true }]} /><p>공매도 비중은 거래량 기준입니다. 대차잔고는 공매도 잔고와 다르며, 미관측 값은 0으로 바꾸지 않습니다.</p></DetailDisclosure>
    </section>
    <section id="c2-section-filing" hidden={display.hidden.includes("disclosures")} className="stock-info-group stock-full-chart-section-disclosures" aria-label="최근 공시">
      <div className="stock-info-heading"><h2>공시</h2><a href={DART_DISCLOSURE_SEARCH_URL} target="_blank" rel="noreferrer">DART 검색 ↗</a></div>
      {filingRows[0] && <p className="stock-info-latest-filing">{filingRows[0].title}</p>}
      <DetailDisclosure title="공시">{filingRows.length ? <ul className="stock-info-filings">{filingRows.map((item, index) => <li key={item.receipt_no || index}><span>{formatDisclosureDate(item.received_at)}</span>{officialDisclosureUrl(item.source_url) ? <a href={officialDisclosureUrl(item.source_url)!} target="_blank" rel="noreferrer">{item.title}</a> : <span>{item.title}</span>}</li>)}</ul> : <p>{disclosures === undefined ? "공시 자료 불러오는 중…" : disclosures === null ? "공시 자료를 제공하지 않습니다. DART에서 확인하세요." : "최근 공시 없음"}</p>}</DetailDisclosure>
    </section>
  </div>;
}
