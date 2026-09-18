import { useState } from "react";
import {
  DEFAULT_PATTERN_OPTIONS, PATTERN_GROUPS, PATTERN_LABELS, displayPatternDate, isStructureKind,
  patternStageLabel, SETUP_LABELS, hasChartSelection, type PatternKind, type PatternObservation, type PatternOptions,
} from "./patternPresentation";
import type { PatternScanProgress } from "./usePatternScan";
import "./patterns.css";

const EXPLANATIONS: Record<PatternKind, string> = {
  support: "가격이 비슷한 구간에서 반복해서 반등한 흔적입니다. 지지대가 있어도 아래로 깨질 수 있습니다.",
  resistance: "가격이 비슷한 구간에서 반복해서 막힌 흔적입니다. 저항대가 있어도 위로 뚫릴 수 있습니다.",
  range: "고점과 저점이 두 수평 경계 안에서 오갑니다. 경계 바깥 종가와 그 뒤 되돌림을 구분합니다.",
  uptrend: "고점도 높아지고 저점도 높아지는 구조입니다. 종가 기울기 하나만 양수인 경우와 다릅니다.",
  downtrend: "고점도 낮아지고 저점도 낮아지는 구조입니다. 이후에도 하락한다는 예측은 아닙니다.",
  double_bottom: "하락 뒤 두 번 비슷한 바닥을 만들고 반등합니다. 가운데 고점인 목선을 종가로 넘어야 돌파 확인입니다.",
  double_top: "상승 뒤 두 번 비슷한 고점을 만듭니다. 가운데 저점인 목선 아래로 종가가 내려가야 이탈 확인입니다.",
  head_shoulders: "왼쪽 어깨 → 더 높은 머리 → 오른쪽 어깨입니다. 두 중간 저점을 이은 목선 아래 종가를 확인합니다.",
  inverse_head_shoulders: "왼쪽 어깨 → 더 낮은 머리 → 오른쪽 어깨입니다. 두 중간 고점을 이은 목선 위 종가를 확인합니다.",
  ascending_triangle: "윗 경계는 거의 수평이고 저점은 높아집니다. 이름과 달리 아래로 이탈할 수도 있으므로 실제 방향을 확인합니다.",
  descending_triangle: "아랫 경계는 거의 수평이고 고점은 낮아집니다. 위로 돌파할 수도 있으므로 방향을 미리 확정하지 않습니다.",
  symmetrical_triangle: "고점은 낮아지고 저점은 높아집니다. 점점 좁아지는 두 경계 중 어느 쪽으로 종가가 나오는지 봅니다.",
  bull_flag: "강한 상승 직후 두 평행선 안에서 짧게 조정합니다. 급등이라는 앞부분이 없는 작은 채널은 깃발로 분류하지 않습니다.",
  bear_flag: "강한 하락 직후 두 평행선 안에서 짧게 반등·조정합니다. 하방 재이탈과 반대 방향 무효를 구분합니다.",
  bull_pennant: "강한 상승 직후 짧은 삼각형으로 조정합니다. 큰 움직임 앞부분, 조정 기간, 수렴을 함께 봅니다.",
  bear_pennant: "강한 하락 직후 짧은 삼각형으로 조정합니다. 작은 삼각형 모양만으로 지속형이라 판단하지 않습니다.",
};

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
      <div><strong>{PATTERN_LABELS[kind]}</strong><p>{EXPLANATIONS[kind]}</p>
        <p>공개 일봉의 실제 고가·저가·종가로 미리 계산한 결과입니다. 일반 극점은 오른쪽 3봉, 깃발·페넌트는 2봉을 기다린 뒤 인식하므로 늦게 표시될 수 있습니다.</p>
        <p>종가가 경계를 0.5% 넘으면 돌파·이탈로 분류합니다. 돌파 당일 경계값을 기준으로 반대로 0.5% 돌아오거나 지속형의 반대 경계를 먼저 넘으면 무효입니다. 거래량 선택 조건은 돌파일 ÷ 직전 20봉 평균 ≥ 1.5배입니다.</p>
        <p>기본 120거래일 안에서 최근 10봉 내 인식·상태변화를 찾습니다. 날짜는 종목별 마지막 공개 일봉 기준이며, 현재 시세·수익 확률·매수 추천이 아닙니다. 허용오차는 KSTOCK 자체 실험 규칙입니다.</p>
        <div className="pattern-source-links">
          <a href="https://www.fidelity.com/bin-public/060_www_fidelity_com/documents/learning-center/Idenitfying-Chart-Patterns.pdf" target="_blank" rel="noreferrer">Fidelity 공식 그림 자료 · PDF 18~28, 39쪽 ↗</a>
          <a href="https://kr.tradingview.com/support/solutions/43000690666/" target="_blank" rel="noreferrer">TradingView 공식 설명 · 목선과 극점 확인 ↗</a>
        </div>
      </div>
    </div>
  </details>;
}

const SETUP_DETAILS: Record<string, string> = {
  TIGHT_BASE: "20일선 -2~+3%, 20일 최고 종가 대비 조정 3~12%, 종가 기울기 20일 >0.02·60일 ≥0, ATR <1.8%를 함께 검사합니다. 깃발 모양은 필수가 아닙니다.",
  BREAKOUT_READY: "20일 최고 종가 대비 조정 0~4%, 종가 기울기 20·60일 ≥0, 20일선 거리 ≥-1%, 평균 거래량 5일/20일 ≥0.9 조건입니다. 실제 경계 돌파와 다릅니다.",
  EARLY_TURN: "이평선 혼조, 종가 기울기 20일 >0.03·60일 ≥0, 20일선 -2.5~+4%, 60일선 ≥-3%, 저점 대비 반등 ≥5%, ATR <3% 조건입니다. W 모양은 필수가 아닙니다.",
  UP_CHANNEL: "종가 회귀 기울기 20일 >0.03·60일 >0.01, 20일선 -1.5~+8%, ATR <3.8% 조건입니다. 고점·저점 상승과는 별도로 확인합니다.",
};

export function PatternFilterPanel({ options, onChange, legacyName, onClearLegacy }: {
  options: PatternOptions; onChange: (options: PatternOptions) => void;
  legacyName?: string; onClearLegacy?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"setups" | "facts" | "patterns">(
    options.kind ? isStructureKind(options.kind) ? "facts" : "patterns" : options.facts.length ? "facts" : "setups");
  const group = PATTERN_GROUPS.find((entry) => options.kind && entry.kinds.includes(options.kind));
  const structure = isStructureKind(options.kind);
  const count = options.setups.length + options.facts.length + Number(Boolean(options.kind)) + Number(Boolean(legacyName));
  const groups = PATTERN_GROUPS.map((entry) => ({ ...entry, label: entry.kinds.includes("range") ? "박스권" : entry.label,
    kinds: entry.kinds.filter((kind) => !isStructureKind(kind)) })).filter((entry) => entry.kinds.length);
  return <details className="scanner-advanced-panel classic-pattern-panel" open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary><span className="scanner-section-summary-title">차트로 찾기 <small>조건 조합 · 추세·위치 · 패턴</small></span><span className="scanner-section-value">{count ? `${count}개 조건` : "제한 없음"}</span></summary>
    <div className="classic-pattern-body">
      <div className="chart-analysis-tabs" role="tablist" aria-label="차트 분석 범주" onKeyDown={(event) => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        const tabs = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
        const current = tabs.indexOf(document.activeElement as HTMLButtonElement);
        const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : (current + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
        event.preventDefault(); tabs[next].focus(); tabs[next].click();
      }}>
        {(["setups", "facts", "patterns"] as const).map((value, i) => <button key={value} id={`chart-analysis-tab-${value}`} role="tab" type="button"
          aria-selected={tab === value} aria-controls={`chart-analysis-${value}`} tabIndex={tab === value ? 0 : -1}
          onClick={() => setTab(value)}>{["검색 조합", "추세·위치", "패턴 구조"][i]}</button>)}
      </div>
      <p className="pattern-note">탭을 바꿔도 선택은 유지됩니다. 선택한 조건을 모두 만족하는 종목을 찾습니다.</p>
      {tab === "setups" && <section id="chart-analysis-setups" role="tabpanel" aria-labelledby="chart-analysis-tab-setups">
        <p>기존 차트유형의 수치 조건입니다. 대표 이름 하나에 가려졌던 다른 조건도 함께 검색합니다.</p>
        <div className="chart-setup-grid">{Object.entries(SETUP_LABELS).map(([key, label]) => <button type="button" key={key}
          aria-pressed={options.setups.includes(key)} className={options.setups.includes(key) ? "is-selected" : ""}
          onClick={() => onChange({ ...options, setups: options.setups.includes(key) ? options.setups.filter((v) => v !== key) : [...options.setups, key] })}>
          <strong>{label}</strong><span>{SETUP_DETAILS[key]}</span></button>)}</div>
        <p className="pattern-note">기존 빠른 검색은 여기에 이평선 교차·정배열 등 조건을 더한 별도 조합일 수 있습니다. 점수는 기존 대표분류 기준을 유지합니다.</p>
      </section>}
      {tab === "facts" && <section id="chart-analysis-facts" role="tabpanel" aria-labelledby="chart-analysis-tab-facts">
        <p>실제 고점·저점의 진행과 지지·저항 근처 위치입니다. 과열 여부는 별도의 주의 정보로 함께 봅니다.</p>
        <div className="pattern-family-grid" aria-label="추세와 가격 위치">{(["uptrend", "downtrend", "support", "resistance"] as PatternKind[]).map((kind) => {
          const selected = options.facts.includes(kind) || options.kind === kind;
          return <button type="button" key={kind} aria-pressed={selected} className={selected ? "is-selected" : ""}
            onClick={() => onChange({ ...options, kind: options.kind === kind ? "" : options.kind,
              facts: selected ? options.facts.filter((value) => value !== kind) : [...options.facts, kind] })}>
            <PatternSchematic kind={kind} compact /><strong>{PATTERN_LABELS[kind]}</strong></button>;
        })}</div>
      </section>}
      {tab === "patterns" && <section id="chart-analysis-patterns" role="tabpanel" aria-labelledby="chart-analysis-tab-patterns">
      <p>가격 구조와 진행 상태를 따로 확인합니다. 패턴이 있다고 매수 조건이 충족되는 것은 아닙니다. <span className="pattern-experimental">실험</span></p>
      <div className="pattern-family-grid" aria-label="차트 패턴 종류">
        {groups.map((entry) => <button key={entry.label} type="button" aria-label={entry.label} className={options.kind && entry.kinds.includes(options.kind) ? "is-selected" : ""} aria-pressed={Boolean(options.kind && entry.kinds.includes(options.kind))}
          onClick={() => onChange({ ...options, kind: entry.kinds[0], volume: false })}>
          <PatternSchematic kind={entry.kinds[0]} compact /><strong>{entry.label}</strong>
        </button>)}
      </div>
      {group && !structure && <div className="pattern-subtypes" aria-label="세부 패턴">
        {group.kinds.filter((kind) => !isStructureKind(kind)).map((kind) => <button key={kind} type="button" className={kind === options.kind ? "is-selected" : ""} aria-pressed={kind === options.kind}
          onClick={() => onChange({ ...options, kind, volume: isStructureKind(kind) ? false : options.volume })}>{PATTERN_LABELS[kind]}</button>)}
        <button type="button" className="pattern-clear" onClick={() => onChange({ ...options, kind: "", volume: false })}>패턴 구조만 해제 ×</button>
      </div>}
      </section>}
      {(options.kind || options.facts.length > 0) && <div className="pattern-option-row">
        <label>패턴·극점 분석 범위<select aria-label="패턴 분석 범위" value={options.lookback} onChange={(event) => onChange({ ...options, lookback: Number(event.target.value) as PatternOptions["lookback"] })}>
          <option value="60">일봉 60거래일</option><option value="120">일봉 120거래일 · 기본</option><option value="240">일봉 240거래일 · 자료 보유 시</option>
        </select></label>
        <label>최근 확인<select aria-label="패턴 최근 확인" value={options.recent} disabled={!options.kind || structure} onChange={(event) => onChange({ ...options, recent: Number(event.target.value) as PatternOptions["recent"] })}>
          <option value="5">최근 5봉</option><option value="10">최근 10봉 · 기본</option><option value="20">최근 20봉</option>
        </select></label>
        <label>진행 상태<select aria-label="패턴 진행 상태" value={options.stage} disabled={!options.kind || structure} onChange={(event) => onChange({ ...options, stage: event.target.value as PatternOptions["stage"], volume: false })}>
          <option value="active">후보 + 돌파 확인</option><option value="forming">돌파 전 후보만</option><option value="confirmed">종가 돌파·이탈 확인만</option><option value="invalidated">무효 사례 복습</option>
        </select></label>
        <label className="pattern-volume"><input type="checkbox" checked={options.volume && !structure} disabled={!options.kind || structure} onChange={(event) => onChange({ ...options, volume: event.target.checked, stage: event.target.checked ? "confirmed" : options.stage })} />돌파일 거래량 ≥ 1.5배</label>
      </div>}
      {options.kind && <p className="pattern-description"><strong>{PATTERN_LABELS[options.kind]}:</strong> {EXPLANATIONS[options.kind]}</p>}
      {legacyName && <p className="chart-legacy-selection">이전 링크의 대표분류: <strong>{legacyName}</strong> · 기존 우선순위를 그대로 적용합니다. <button type="button" onClick={onClearLegacy}>기존 분류 해제</button></p>}
      <p className="pattern-note">서버 사전 계산 결과 · 점수·자동매매 변경 없음 · 분석 범위를 바꿔도 검색 조합의 기존 20·60일 수치 기준은 바뀌지 않습니다.</p>
      <button type="button" className="pattern-clear" onClick={() => { onChange({ ...DEFAULT_PATTERN_OPTIONS }); onClearLegacy?.(); }}>차트 조건 제한 없음</button>
      {(tab !== "setups" || options.kind || options.facts.length > 0) && <PatternHelp kind={options.kind || options.facts[0] || "double_bottom"} />}
    </div>
  </details>;
}

export function PatternProgress({ scan, matchCount }: { scan: PatternScanProgress; matchCount: number }) {
  return <section className="pattern-progress" aria-label="사전 분석 현황">
    <div role="status" aria-live="polite"><strong>{scan.running ? "사전 분석 불러오는 중" : scan.ready ? "저장된 분석 적용" : "사전 분석 자료 확인 필요"}</strong>
      {scan.ready && <span>{scan.total.toLocaleString()}종목 중 일치 {matchCount.toLocaleString()}종목</span>}</div>
    {scan.message && <p role="alert">{scan.message}</p>}
    <p>분석 가능 {scan.usable.toLocaleString()} · 봉 수 부족 {scan.insufficient.toLocaleString()} · 일봉 오류 {scan.invalid.toLocaleString()} · 불러오기 실패 {scan.errors.toLocaleString()}
      {scan.running ? " · 요약을 모두 읽은 후 검색 결과를 표시합니다." : ""}</p>
    {scan.firstDate && <p className={scan.stale ? "pattern-stale" : ""}>종목별 일봉 기준: {displayPatternDate(scan.firstDate)}{scan.lastDate !== scan.firstDate ? ` ~ ${displayPatternDate(scan.lastDate)}` : ""}
      {scan.stale > 0 ? ` · ${scan.stale.toLocaleString()}종목은 10일 넘은 과거 자료입니다. 현재 시장 신호가 아닙니다.` : " · 실시간 아님"}</p>}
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
