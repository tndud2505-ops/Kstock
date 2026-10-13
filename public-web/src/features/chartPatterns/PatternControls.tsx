import { useState } from "react";
import { PublicInfoHint } from "./ConditionInfoHint";
import {
  DEFAULT_PATTERN_OPTIONS, PATTERN_GROUPS, PATTERN_LABELS, displayPatternDate, isStructureKind,
  patternStageLabel, SETUP_LABELS, hasChartSelection, type PatternKind, type PatternObservation, type PatternOptions,
} from "./patternPresentation";
import type { PatternScanProgress } from "./usePatternScan";
import { PATTERN_EXPLANATIONS, SETUP_DETAILS } from "./patternExplanations";
import { CHART_STAGE_HELP, CHART_DATA_HELP } from "@shared/utils/publicChartScoreHelp";
import { EVIDENCE_REGISTRY } from "./evidenceRegistry";
import "./patterns.css";

/** Original schematic paths; never rendered as observed stock prices. */
export function PatternSchematic({ kind, compact = false }: { kind: PatternKind; compact?: boolean }) {
  const mirror = ["resistance", "downtrend", "double_top", "head_shoulders", "descending_triangle", "bear_flag", "bear_pennant"].includes(kind);
  let price = "M10 20 L48 82 L93 36 L140 80 L186 25 L210 12";
  let guides = ["M32 36 H204"];
  if (["support", "resistance", "range"].includes(kind)) {
    price = "M10 28 L45 78 L80 24 L115 78 L150 26 L185 77 L210 67";
    guides = ["M14 78 H212", "M14 24 H212"];
  } else if (["uptrend", "downtrend"].includes(kind)) {
    price = "M10 86 L43 63 L70 76 L102 43 L128 58 L167 21 L191 39 L213 14";
    guides = ["M10 93 L210 31", "M28 73 L208 6"];
  } else if (kind.includes("head_shoulders")) {
    price = "M10 12 L40 60 L70 30 L106 85 L142 32 L173 60 L202 15 L216 9";
    guides = ["M28 28 L213 35"];
  } else if (kind.includes("triangle")) {
    price = kind === "symmetrical_triangle"
      ? "M12 18 L53 84 L91 36 L124 67 L154 46 L178 57 L199 26 L214 18"
      : "M12 25 L50 84 L89 25 L124 65 L155 25 L183 44 L202 13 L216 9";
    guides = kind === "symmetrical_triangle" ? ["M12 18 L192 58", "M53 84 L192 49"] : ["M12 25 H204", "M50 84 L204 32"];
  } else if (kind.includes("flag") || kind.includes("pennant")) {
    const pennant = kind.includes("pennant");
    price = pennant ? "M10 87 L65 17 L94 60 L119 27 L143 49 L167 36 L188 44 L211 12"
      : "M10 87 L65 20 L94 53 L119 31 L143 64 L169 42 L190 74 L214 24";
    guides = pennant ? ["M65 17 L194 43", "M94 60 L194 39"] : ["M65 20 L198 49", "M94 53 L198 78"];
  }
  return <svg className={`pattern-schematic${compact ? " is-compact" : ""}`} viewBox="0 0 224 100" role="img" aria-label={`${PATTERN_LABELS[kind]} 학습용 개념도. 실제 종목 데이터가 아닙니다.`}>
    <title>{PATTERN_LABELS[kind]} · 학습용 개념도</title>
    <g transform={mirror ? "translate(0 100) scale(1 -1)" : undefined}>
      {guides.map((d) => <path key={d} d={d} className="pattern-schematic-guide" />)}
      <path d={price} className="pattern-schematic-price" />
    </g>
  </svg>;
}

export function PatternHelp({ kind = "double_bottom" }: { kind?: PatternKind }) {
  return <details className="pattern-help">
    <summary>그림으로 이해하기 · 판정 기준과 자료</summary>
    <div className="pattern-help-body">
      <figure><PatternSchematic kind={kind} /><figcaption>학습용 개념도 · 실선: 가격 흐름 / 점선: 경계<br />실제 종목 차트와 구분해서 보세요.</figcaption></figure>
      <div><strong>{PATTERN_LABELS[kind]}</strong><p>{PATTERN_EXPLANATIONS[kind]}</p>
        <p>공개 일봉의 실제 고가·저가·종가로 미리 계산한 결과입니다. 일반 극점은 오른쪽 3봉, 깃발·페넌트는 2봉을 기다린 뒤 인식하므로 늦게 표시될 수 있습니다.</p>
        <p>완료된 일봉 종가가 경계를 넘어야 돌파·이탈 확인입니다. 돌파선 회귀와 모양별 구조 실패는 구분합니다. 거래량 선택 조건은 돌파일 ÷ 직전 20봉 평균 ≥ 1.5배이며, 점수 보강은 1~2배 구간에서 0~10점입니다.</p>
        <p>{CHART_STAGE_HELP}</p><p>{CHART_DATA_HELP}</p>
        <div className="pattern-source-links">
          <a href="https://www.fidelity.com/bin-public/060_www_fidelity_com/documents/learning-center/Idenitfying-Chart-Patterns.pdf" target="_blank" rel="noreferrer">Fidelity 공식 그림 자료 · PDF 18~28, 39쪽 ↗</a>
          <a href={EVIDENCE_REGISTRY[kind]?.source} target="_blank" rel="noreferrer">모양·판정 의미의 출처 ↗</a>
        </div>
      </div>
    </div>
  </details>;
}

export function PatternFilterPanel({ options, onChange, legacyName, onClearLegacy, embedded = false, comparison = false }: {
  options: PatternOptions; onChange: (options: PatternOptions) => void;
  legacyName?: string; onClearLegacy?: () => void; embedded?: boolean; comparison?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"setups" | "facts" | "patterns">(
    options.kind ? isStructureKind(options.kind) ? "facts" : "patterns" : options.facts.length || embedded ? "facts" : "setups");
  const group = PATTERN_GROUPS.find((entry) => options.kind && entry.kinds.includes(options.kind));
  const structure = isStructureKind(options.kind);
  const count = options.setups.length + options.facts.length + Number(Boolean(options.kind)) + Number(Boolean(legacyName));
  const groups = PATTERN_GROUPS.map((entry) => ({ ...entry, label: entry.kinds.includes("range") ? "박스권" : entry.label,
    kinds: entry.kinds.filter((kind) => !isStructureKind(kind)) })).filter((entry) => entry.kinds.length);
  return <details className={`scanner-advanced-panel classic-pattern-panel${embedded ? " is-embedded" : ""}`} open={embedded || open} onToggle={(event) => { if (!embedded) setOpen(event.currentTarget.open); }}>
    <summary hidden={embedded}><span className="scanner-section-summary-title">차트로 찾기</span><span className="scanner-section-value">{count ? `${count}개 조건` : "제한 없음"}
    </span></summary>
    <div className="classic-pattern-body">
      <div className="chart-analysis-tabs" role="tablist" aria-label="차트 분석 범주" onKeyDown={(event) => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        const tabs = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
        const current = tabs.indexOf(document.activeElement as HTMLButtonElement);
        const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : (current + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
        event.preventDefault(); tabs[next].focus(); tabs[next].click();
      }}>
        {(["setups", "facts", "patterns"] as const).filter(value => !embedded || value !== "setups").map((value) => <button key={value} id={`chart-analysis-tab-${value}`} role="tab" type="button"
          aria-selected={tab === value} aria-controls={`chart-analysis-${value}`} tabIndex={tab === value ? 0 : -1}
          onClick={() => setTab(value)}>{{ setups: "검색 조합", facts: "추세·위치", patterns: "패턴 구조" }[value]}</button>)}
      </div>
      {tab === "setups" && <section id="chart-analysis-setups" role="tabpanel" aria-labelledby="chart-analysis-tab-setups">
        <div className="chart-setup-grid">{Object.entries(SETUP_LABELS).map(([key, label]) => <div key={key} className={`chart-setup-option${options.setups.includes(key) ? " is-selected" : ""}`}>
          <button type="button" aria-pressed={options.setups.includes(key)}
          onClick={() => onChange({ ...options, setups: options.setups.includes(key) ? options.setups.filter((v) => v !== key) : [...options.setups, key] })}>
            <strong>{label}</strong></button>
          <PublicInfoHint label={label} detail={SETUP_DETAILS[key]} focusable={false}>
            <button type="button" className="chart-setup-help" data-public-info-trigger="true" aria-label={`${label} 도움말`}>?</button>
          </PublicInfoHint>
        </div>)}</div>
      </section>}
      {tab === "facts" && <section id="chart-analysis-facts" role="tabpanel" aria-labelledby="chart-analysis-tab-facts">
        <div className="pattern-family-grid" aria-label="추세와 가격 위치">{(Object.keys(PATTERN_LABELS) as PatternKind[]).filter(isStructureKind).map((kind) => {
          const selected = options.facts.includes(kind) || options.kind === kind;
          return <PublicInfoHint key={kind} label={PATTERN_LABELS[kind]} detail={PATTERN_EXPLANATIONS[kind]} focusable={false}><button type="button" aria-label={`${PATTERN_LABELS[kind]}. ${PATTERN_EXPLANATIONS[kind]}`} aria-pressed={selected} className={selected ? "is-selected" : ""}
            onClick={() => onChange({ ...options, kind: options.kind === kind ? "" : options.kind,
              facts: selected ? options.facts.filter((value) => value !== kind) : [...options.facts, kind] })}>
            <PatternSchematic kind={kind} compact /><strong>{PATTERN_LABELS[kind]}</strong></button></PublicInfoHint>;
        })}</div>
      </section>}
      {tab === "patterns" && <section id="chart-analysis-patterns" role="tabpanel" aria-labelledby="chart-analysis-tab-patterns">
      <div className="pattern-family-grid" aria-label="차트 패턴 종류">
        {groups.map((entry) => <PublicInfoHint key={entry.label} label={entry.label} detail={PATTERN_EXPLANATIONS[entry.kinds[0]]} focusable={false}><button type="button" aria-label={entry.label} aria-description={PATTERN_EXPLANATIONS[entry.kinds[0]]} className={options.kind && entry.kinds.includes(options.kind) ? "is-selected" : ""} aria-pressed={Boolean(options.kind && entry.kinds.includes(options.kind))}
          onClick={() => onChange({ ...options, kind: entry.kinds[0], volume: false })}>
          <PatternSchematic kind={entry.kinds[0]} compact /><strong>{entry.label}</strong>
        </button></PublicInfoHint>)}
      </div>
      {group && !structure && <div className="pattern-subtypes" aria-label="세부 패턴">
        {group.kinds.filter((kind) => !isStructureKind(kind)).map((kind) => <button key={kind} type="button" className={kind === options.kind ? "is-selected" : ""} aria-pressed={kind === options.kind}
          onClick={() => onChange({ ...options, kind, volume: isStructureKind(kind) ? false : options.volume })}>{PATTERN_LABELS[kind]}</button>)}
        <button type="button" className="pattern-clear" onClick={() => onChange({ ...options, kind: "", volume: false })}>패턴 구조만 해제 ×</button>
      </div>}
      </section>}
      {(options.kind || options.facts.length > 0) && <div className="pattern-option-row">
        <label>{comparison ? "점수·모양 관측 범위" : "패턴·극점 분석 범위"}<select aria-label="패턴 분석 범위" disabled={comparison} value={comparison ? 120 : options.lookback} onChange={(event) => onChange({ ...options, lookback: Number(event.target.value) as PatternOptions["lookback"] })}>
          <option value="60">일봉 60거래일</option><option value="120">일봉 120거래일 · 기본</option><option value="240">일봉 240거래일 · 자료 보유 시</option>
        </select></label>
        <label>최근 확인<select aria-label="패턴 최근 확인" value={options.recent} disabled={!options.kind || structure} onChange={(event) => onChange({ ...options, recent: Number(event.target.value) as PatternOptions["recent"] })}>
          <option value="5">최근 5봉</option><option value="10">최근 10봉 · 기본</option><option value="20">최근 20봉</option>
        </select></label>
        <label>진행 상태<select aria-label="패턴 진행 상태" value={options.stage} disabled={!options.kind || structure} onChange={(event) => onChange({ ...options, stage: event.target.value as PatternOptions["stage"], volume: false })}>
          <option value="active">{comparison ? "후보 + 돌파 확인 + 구조 유지" : "후보 + 돌파 확인"}</option><option value="forming">돌파 전 후보만</option><option value="confirmed">종가 돌파·이탈 확인만</option>
          {comparison ? <><option value="returned">돌파선 회귀 · 구조 유지</option><option value="failed">구조 실패</option><option value="reached">목표 도달</option><option value="expired">만료</option></> : <option value="invalidated">무효 사례 복습</option>}
        </select></label>
        <label className="pattern-volume"><input type="checkbox" checked={options.volume && !structure} disabled={!options.kind || structure} onChange={(event) => onChange({ ...options, volume: event.target.checked, stage: event.target.checked ? "confirmed" : options.stage })} />돌파일 거래량 ≥ 1.5배</label>
      </div>}
      {legacyName && <p className="chart-legacy-selection">이전 링크의 검색 조건: <strong>{legacyName}</strong><button type="button" onClick={onClearLegacy}>이전 조건 해제</button></p>}
      <button type="button" className="pattern-clear" onClick={() => { onChange({ ...DEFAULT_PATTERN_OPTIONS }); onClearLegacy?.(); }}>차트 조건 제한 없음</button>
    </div>
  </details>;
}

export function PatternProgress({ scan }: { scan: PatternScanProgress }) {
  return <section className="pattern-progress" aria-label="사전 분석 현황" data-ready={scan.ready} data-running={scan.running}>
    <div role="status" aria-live="polite"><span>{scan.running ? "사전 분석 불러오는 중" : scan.ready ? `저장 분석 ${scan.total.toLocaleString()}종목 기준` : "사전 분석 자료 확인 필요"}</span>
      {scan.firstDate && <PublicInfoHint label="차트 검색의 일봉 기준일" focusable={false}
        detail="분석 대상 종목들이 보유한 마지막 일봉의 가장 이른 날짜와 가장 늦은 날짜입니다. 검색 결과 종목만의 날짜 범위는 아닙니다. 상단 ‘최근 자료’는 여러 공개 자료 중 가장 최근 기준일이므로 이 날짜와 다를 수 있습니다. 각 종목의 정확한 일봉 날짜는 상세 차트에서 확인할 수 있습니다.">
        <button type="button" className="pattern-date-help" data-public-info-trigger="true" aria-label="차트 검색의 일봉 기준일 도움말">
          종목별 일봉 {displayPatternDate(scan.firstDate)}{scan.lastDate !== scan.firstDate ? ` ~ ${displayPatternDate(scan.lastDate)}` : ""} · 실시간 아님 <span aria-hidden="true">ⓘ</span>
        </button>
      </PublicInfoHint>}
    </div>
    {scan.message && <p role="alert">{scan.message}</p>}
    {(scan.insufficient > 0 || scan.invalid > 0 || scan.errors > 0) && <p>봉 수 부족 {scan.insufficient.toLocaleString()} · 일봉 오류 {scan.invalid.toLocaleString()} · 불러오기 실패 {scan.errors.toLocaleString()}</p>}
    {scan.stale > 0 && <p className="pattern-stale">{scan.stale.toLocaleString()}종목은 10일 넘은 과거 자료입니다. 현재 시장 신호가 아닙니다.</p>}
    {!scan.running && (!scan.ready || scan.errors > 0) && <button type="button" onClick={scan.resume}>사전 분석 다시 불러오기</button>}
  </section>;
}

export function PatternResult({ match, cautions = [] }: { match: PatternObservation; cautions?: string[] }) {
  return <span className="pattern-result" data-pattern-kind={match.kind}>
    <strong>{PATTERN_LABELS[match.kind]}</strong><span>{patternStageLabel(match)}</span>
    <small>일봉 {displayPatternDate(match.asOf)} 기준</small>
    {cautions.includes("EXTENDED") && <small className="chart-analysis-caution">주의: 이평선 이격 큼</small>}
    {cautions.includes("VOLATILITY_EXPANSION") && <small className="chart-analysis-caution">주의: 변동성 큼</small>}
  </span>;
}

export function ChartSetupResult({ setups, legacy, cautions = [] }: { setups: string[]; legacy: string; cautions?: string[] }) {
  return <span className="pattern-result"><strong>{setups.map((setup) => SETUP_LABELS[setup]).filter(Boolean).join(" · ") || "기본 조건 미해당"}</strong>
    <small>기존 점수 기준: {legacy}</small>
    {cautions.includes("EXTENDED") && <small className="chart-analysis-caution">주의: 이평선 이격 큼</small>}
  </span>;
}
