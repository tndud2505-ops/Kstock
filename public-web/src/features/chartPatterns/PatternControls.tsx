import { useState } from "react";
import { formatPublicDataDateTime } from "../../api/publicDataMeta";
import { PublicInfoHint } from "./ConditionInfoHint";
import {
  DEFAULT_PATTERN_OPTIONS, PATTERN_GROUPS, PATTERN_LABELS, displayPatternDate, isStructureKind,
  patternStageLabel, SETUP_LABELS, hasChartSelection, patternColor, type PatternKind, type PatternObservation, type PatternOptions,
} from "./patternPresentation";
import type { PatternScanProgress } from "./usePatternScan";
import { PATTERN_EXPLANATIONS, SETUP_DETAILS } from "./patternExplanations";
import { CHART_STAGE_HELP, CHART_DATA_HELP } from "@shared/utils/publicChartScoreHelp";
import { EVIDENCE_REGISTRY } from "./evidenceRegistry";
import "./patterns.css";

/** Original schematic paths; never rendered as observed stock prices. */
export function PatternSchematic({ kind, compact = false, roleReversal = false }: { kind: PatternKind; compact?: boolean; roleReversal?: boolean }) {
  if (roleReversal && (kind === "support" || kind === "resistance")) {
    const support = kind === "support", y = (v: number) => support ? v : 116 - v;
    return <svg className="pattern-schematic is-structural" viewBox="0 0 224 116" role="img" aria-label={`${support ? "저항에서 지지" : "지지에서 저항"} 전환 개념도. 돌파·이탈 뒤 재접촉과 반응을 확인하는 예시이며 실제 종목 데이터가 아닙니다.`}>
      <g transform={support ? undefined : "translate(0 116) scale(1 -1)"}>
        <path d="M10 88 L40 58 L67 88 L92 58 L110 82 L133 30 L166 58 L206 20" className="pattern-schematic-price is-structural" />
        <path d="M40 58 H92" className="pattern-schematic-guide is-observed" style={{ stroke: patternColor(kind) }} />
        <path d="M92 58 H214" className="pattern-schematic-guide is-extension" style={{ stroke: patternColor(kind) }} />
        {[40, 92, 166].map(x => <circle key={x} cx={x} cy="58" r="3" fill={patternColor(kind)} />)}
      </g>
      <text x="64" y={y(58) + (support ? -10 : 17)} textAnchor="middle" className="pattern-schematic-label">기존 {support ? "저항" : "지지"}</text>
      <text x="132" y={y(30) + (support ? -10 : 17)} textAnchor="middle" className="pattern-schematic-label">{support ? "돌파" : "이탈"}</text>
      <text x="166" y={y(58) + (support ? 17 : -10)} textAnchor="middle" className="pattern-schematic-label">재접촉</text>
      <text x="204" y={y(20) + (support ? -10 : 17)} textAnchor="middle" className="pattern-schematic-label">{support ? "반등" : "반락"}</text>
    </svg>;
  }
  if (isStructureKind(kind)) {
    const level = kind === "support" || kind === "resistance";
    const mirror = kind === "support" || kind === "downtrend";
    const points = level ? [[45, 28], [115, 26]] : [[43, 63], [70, 76], [102, 43], [128, 58], [167, 21], [191, 39]];
    const y = (value: number) => mirror ? 100 - value : value;
    const guides = level ? ["M45 27 H115"] : ["M102 43 L167 21", "M128 58 L191 39"];
    const extensions = level ? ["M115 27 H212"] : ["M167 21 L212 5.77", "M191 39 L212 32.67"];
    const price = level ? "M10 82 L45 28 L78 72 L115 26 L153 74 L184 39 L212 33"
      : "M10 86 L43 63 L70 76 L102 43 L128 58 L167 21 L191 39 L213 32";
    return <svg className={`pattern-schematic is-structural${compact ? " is-compact" : ""}`} viewBox="0 0 224 116" role="img"
      aria-label={`${PATTERN_LABELS[kind]} 개념도. 색상 실선은 ${level ? "두 극점 가격의 평균" : "최근 같은 종류 극점 두 개를 이은 선"}, 색상 점선은 연장 구간입니다. 실제 종목 데이터가 아닙니다.`}>
      <title>{PATTERN_LABELS[kind]} · 개념도</title>
      <g transform={mirror ? "translate(0 100) scale(1 -1)" : undefined}>
        <path d={price} className="pattern-schematic-price is-structural" />
        {guides.map(d => <path key={d} d={d} className="pattern-schematic-guide is-observed" style={{ stroke: patternColor(kind) }} />)}
        {extensions.map(d => <path key={d} d={d} className="pattern-schematic-guide is-extension" style={{ stroke: patternColor(kind) }} />)}
        {points.map(([x, value]) => <circle key={x} cx={x} cy={value} r="3" fill={patternColor(kind)} />)}
      </g>
      {!compact && points.map(([x, value], i) => {
        const high = level ? kind === "resistance" : mirror ? i % 2 === 1 : i % 2 === 0;
        return <text key={x} x={x} y={y(value) + (high ? -8 : 14)} textAnchor="middle" className="pattern-schematic-label">{high ? "고가" : "저가"}{level ? i + 1 : Math.floor(i / 2) + 1}</text>;
      })}
      {!compact && level && <text x="72" y={y(27) + (mirror ? -9 : 17)} textAnchor="middle" className="pattern-schematic-label" fill={patternColor(kind)}>두 {kind === "resistance" ? "고가" : "저가"}의 평균</text>}
    </svg>;
  }
  const mirror = ["double_top", "head_shoulders", "descending_triangle", "bear_flag", "bear_pennant"].includes(kind);
  let price = "M10 20 L48 82 L93 36 L140 80 L186 25 L210 12";
  let guides = ["M93 36 H140"], extensions = ["M140 36 H204"];
  let labels = [{ x: 48, y: 82, text: mirror ? "고점 1" : "저점 1", offset: 14 }, { x: 140, y: 80, text: mirror ? "고점 2" : "저점 2", offset: 14 }, { x: 96, y: 36, text: "목선", offset: -9 }];
  if (kind === "range") {
    price = "M10 28 L45 78 L80 24 L115 78 L150 26 L185 77 L210 67";
    guides = ["M45 78 H185", "M80 25 H150"];
    extensions = ["M185 78 H212", "M150 25 H212"];
    labels = [{ x: 116, y: 25, text: "상단", offset: -9 }, { x: 116, y: 78, text: "하단", offset: 14 }];
  } else if (kind.includes("head_shoulders")) {
    price = "M10 12 L40 60 L70 30 L106 85 L142 32 L173 60 L202 15 L216 9";
    guides = ["M70 30 L142 32"];
    extensions = ["M142 32 L213 33.97"];
    labels = [{ x: 40, y: 60, text: "어깨", offset: 14 }, { x: 106, y: 85, text: "머리", offset: 14 }, { x: 173, y: 60, text: "어깨", offset: 14 }, { x: 106, y: 31, text: "목선", offset: -9 }];
  } else if (kind.includes("triangle")) {
    price = kind === "symmetrical_triangle"
      ? "M12 18 L53 84 L91 36 L124 67 L154 46 L178 57 L199 26 L214 18"
      : "M12 25 L50 84 L89 25 L124 65 L155 25 L183 44 L202 13 L216 9";
    guides = kind === "symmetrical_triangle" ? ["M12 18 L154 46", "M53 84 L178 57"] : ["M12 25 H155", "M50 84 L183 44"];
    extensions = kind === "symmetrical_triangle" ? ["M154 46 L192 53.49", "M178 57 L192 53.98"] : ["M155 25 H204", "M183 44 L204 37.68"];
    labels = [{ x: 113, y: kind === "symmetrical_triangle" ? 37.9 : 25, text: kind === "symmetrical_triangle" ? "낮아지는 고점" : "수평 경계", offset: -10 }, { x: 112, y: 69.1, text: mirror ? "낮아지는 고점" : "높아지는 저점", offset: 16 }];
  } else if (kind.includes("flag") || kind.includes("pennant")) {
    const pennant = kind.includes("pennant");
    price = pennant ? "M10 87 L65 17 L94 60 L119 27 L143 49 L167 36 L188 44 L211 12"
      : "M10 87 L65 20 L94 53 L119 31 L143 64 L169 42 L190 74 L214 24";
    guides = pennant ? ["M65 17 L167 36", "M94 60 L188 44"] : ["M65 20 L169 42", "M94 53 L190 74"];
    extensions = pennant ? ["M167 36 L194 41.03", "M188 44 L194 42.98"] : ["M169 42 L198 48.13", "M190 74 L198 75.75"];
    labels = [{ x: 30, y: 60, text: mirror ? "급락" : "급등", offset: -15 }, { x: 145, y: pennant ? 70 : 88, text: pennant ? "좁아지는 조정" : "평행한 조정", offset: 14 }];
  }
  return <svg className={`pattern-schematic${compact ? " is-compact" : ""}`} viewBox="0 0 224 116" role="img" aria-label={`${PATTERN_LABELS[kind]} 개념도. 회색은 가격 흐름, 색상 실선은 기준 구간, 점선은 연장 구간입니다. 실제 종목 데이터가 아닙니다.`}>
    <title>{PATTERN_LABELS[kind]} · 개념도</title>
    <g transform={mirror ? "translate(0 100) scale(1 -1)" : undefined}>
      <path d={price} className="pattern-schematic-price is-structural" />
      {guides.map(d => <path key={d} d={d} className="pattern-schematic-guide is-observed" style={{ stroke: patternColor(kind) }} />)}
      {extensions.map(d => <path key={d} d={d} className="pattern-schematic-guide is-extension" style={{ stroke: patternColor(kind) }} />)}
    </g>
    {!compact && labels.map(({ x, y, text, offset }) => <text key={text + x} x={x} y={Math.max(10, Math.min(108, (mirror ? 100 - y : y) + (mirror ? -offset : offset)))} textAnchor="middle" className="pattern-schematic-label">{text}</text>)}
  </svg>;
}

export function PatternHelp({ kind = "double_bottom" }: { kind?: PatternKind }) {
  const structure = isStructureKind(kind);
  return <details className="pattern-help">
    <summary>그림으로 이해하기 · 판정 기준과 자료</summary>
    <div className="pattern-help-body">
      <figure><PatternSchematic kind={kind} /><figcaption>개념도 · 회색: 가격 흐름 / 색상 실선: 근거 구간 / 색상 점선: 연장 구간<br />실제 종목 데이터가 아닙니다.</figcaption></figure>
      <div><strong>{PATTERN_LABELS[kind]}</strong><p>{PATTERN_EXPLANATIONS[kind]}</p>
        <p>공개 일봉의 실제 고가·저가·종가로 미리 계산한 결과입니다. 일반 극점은 오른쪽 3봉, 깃발·페넌트는 2봉을 기다린 뒤 인식하므로 늦게 표시될 수 있습니다.</p>
        {structure ? <p>추세는 확정 고점·저점의 흐름, 지지·저항은 접촉 이후 다른 봉의 반응을 평가합니다. 가까운 것만으로 가점하지 않습니다.</p> : <><p>완료된 일봉 종가가 경계를 넘어야 돌파·이탈 확인입니다. 돌파선 회귀와 모양별 구조 실패는 구분합니다. 거래량 선택 조건은 돌파일 ÷ 직전 20봉 평균 ≥ 1.5배이며, 점수 보강은 1~2배 구간에서 0~10점입니다.</p><p>{CHART_STAGE_HELP}</p></>}
        <p>{CHART_DATA_HELP}</p>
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
        {(structure || options.facts.length > 0) && <p className="pattern-structure-basis">추세·위치: 극점은 이후 3봉으로 확정 · 마지막 근거 확정 후 20봉 이내</p>}
        {options.kind && !structure && <><label>최근 확인<select aria-label="패턴 최근 확인" value={options.recent} onChange={(event) => onChange({ ...options, recent: Number(event.target.value) as PatternOptions["recent"] })}>
          <option value="5">최근 5봉</option><option value="10">최근 10봉 · 기본</option><option value="20">최근 20봉</option>
        </select></label>
        <label>진행 상태<select aria-label="패턴 진행 상태" value={options.stage} onChange={(event) => onChange({ ...options, stage: event.target.value as PatternOptions["stage"], volume: false })}>
          <option value="active">{comparison ? "후보 + 돌파 확인 + 구조 유지" : "후보 + 돌파 확인"}</option><option value="forming">돌파 전 후보만</option><option value="confirmed">종가 돌파·이탈 확인만</option>
          {comparison ? <><option value="returned">돌파선 회귀 · 구조 유지</option><option value="failed">구조 실패</option><option value="reached">목표 도달</option><option value="expired">만료</option></> : <option value="invalidated">무효 사례 복습</option>}
        </select></label>
        <label className="pattern-volume"><input type="checkbox" checked={options.volume} onChange={(event) => onChange({ ...options, volume: event.target.checked, stage: event.target.checked ? "confirmed" : options.stage })} />돌파일 거래량 ≥ 1.5배</label></>}
      </div>}
      {legacyName && <p className="chart-legacy-selection">이전 링크의 검색 조건: <strong>{legacyName}</strong><button type="button" onClick={onClearLegacy}>이전 조건 해제</button></p>}
      <button type="button" className="pattern-clear" onClick={() => { onChange({ ...DEFAULT_PATTERN_OPTIONS }); onClearLegacy?.(); }}>차트 조건 제한 없음</button>
    </div>
  </details>;
}

export function PatternProgress({ scan, updatedAt, historyMissing = 0 }: { scan: PatternScanProgress; updatedAt?: string | null; historyMissing?: number }) {
  const firstDate = displayPatternDate(scan.firstDate), lastDate = displayPatternDate(scan.lastDate);
  const shortDate = (date: string) => firstDate.slice(0, 4) === lastDate.slice(0, 4) ? date.slice(5) : date;
  const dateRange = scan.firstDate && scan.lastDate
    ? `${shortDate(firstDate)}${scan.firstDate !== scan.lastDate ? `–${shortDate(lastDate)}` : ""}` : "";
  const status = scan.running ? "불러오는 중" : !scan.ready || scan.message ? "자료 확인 필요"
    : scan.future > 0 ? "기준일 확인 필요"
    : !dateRange || !scan.expectedSession || scan.latestLag === null ? "최신성 확인 필요"
    : scan.stale > 0 ? `${scan.stale.toLocaleString()}종목 자료 지연`
    : scan.invalid > 0 || scan.insufficient > 0 || scan.errors > 0 || historyMissing > 0 ? "일부 자료 누락" : "";
  const details = <div className="pattern-data-details">
    <p>종목별 마지막 일봉 {scan.firstDate ? firstDate : "확인 불가"}{scan.lastDate && scan.lastDate !== scan.firstDate ? ` ~ ${lastDate}` : ""}. 실시간 시세가 아닙니다.</p>
    <p>{scan.expectedSession ? `최신 완료 거래일 ${displayPatternDate(scan.expectedSession)}` : "거래일 달력 확인 불가 · 최신성 확인 필요"}
      {scan.latestLag !== null && scan.latestLag > 0 ? ` · 가장 최근 일봉도 ${scan.latestLag}거래일 지연` : ""}
      {scan.stale > 0 ? ` · ${scan.stale.toLocaleString()}종목 자료 지연` : ""}
      {scan.future > 0 ? ` · ${scan.future.toLocaleString()}종목 기준일 확인 필요` : ""}</p>
    {updatedAt && <p>자료 갱신 {formatPublicDataDateTime(updatedAt)} (한국시간). 가격 기준일과 다릅니다.</p>}
    {(scan.insufficient > 0 || scan.invalid > 0 || scan.errors > 0 || historyMissing > 0) && <p>{[
      scan.insufficient > 0 && `봉 수 부족 ${scan.insufficient.toLocaleString()}`,
      scan.invalid > 0 && `일봉 오류 ${scan.invalid.toLocaleString()}`,
      scan.errors > 0 && `불러오기 실패 ${scan.errors.toLocaleString()}`,
      historyMissing > 0 && `선택 기간 자료 부족 ${historyMissing.toLocaleString()}종목`,
    ].filter(Boolean).join(" · ")}</p>}
    {scan.message && <p>{scan.message}</p>}
  </div>;
  return <section className="pattern-progress" aria-label="사전 분석 현황" data-ready={scan.ready} data-running={scan.running}>
    <div role="status" aria-live="polite">
      <PublicInfoHint label="일봉 기준일과 자료 상태" focusable={false} detail={details}>
        <button type="button" className="pattern-date-help" data-public-info-trigger="true" aria-label="일봉 기준일과 자료 상태 자세히 보기">
          {dateRange && <span>일봉 {dateRange}</span>}
          {status && <span className={scan.running ? undefined : "pattern-stale"}>{dateRange ? " · " : ""}{status}</span>} <span aria-hidden="true">ⓘ</span>
        </button>
      </PublicInfoHint>
    </div>
    {!scan.running && (!scan.ready || scan.errors > 0) && <button type="button" onClick={scan.resume}>다시 불러오기</button>}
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
