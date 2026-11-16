import { useEffect, useMemo, useState } from "react";
import {
  calculateBaseline, calculateScore, candidateDefinitions, cloneConfig, defaultConfig, patterns,
  type CandidateDefinition, type GroupId, type PreviewStock, type ScoreConfig, type ScoreResult,
} from "./scoreModel";
import { loadPreviewData } from "./previewData";

const groups: { id: GroupId; label: string; title: string }[] = [
  { id: "relation", label: "관계", title: "종목 간 관계" },
  { id: "chart", label: "차트", title: "차트 모양" },
  { id: "trend", label: "추세·가격", title: "추세와 가격 위치" },
  { id: "quality", label: "거래 품질", title: "거래 품질" },
  { id: "anomaly", label: "공매도·대차", title: "공매도·대차 감점" },
];
const numberText = (value: number | null | undefined, digits = 1) => value == null || !Number.isFinite(value) ? "미산출" : value.toFixed(digits);
const weightText = (value: number) => String(Math.round(value * 10) / 10);
const pageSize = 9;
type ScoredStock = { stock: PreviewStock; baseline: ScoreResult; result: ScoreResult };

function NumberField({ label, value, onChange, min = 0, max = 100, step = 1, unit = "", compact = false }: {
  label: string; value: number; onChange: (value: number) => void;
  min?: number; max?: number; step?: number; unit?: string; compact?: boolean;
}) {
  return <label className={compact ? "number-field compact-field" : "number-field"}>
    <span>{label}</span>
    <span className="number-control"><input type="number" aria-label={label} value={value} min={min} max={max} step={step}
      onChange={event => { const next = event.currentTarget.valueAsNumber; onChange(Number.isFinite(next) ? Math.max(min, Math.min(max, next)) : min); }} />
      {unit && <span className="field-unit" aria-hidden="true">{unit}</span>}
    </span>
  </label>;
}

function Calculation({ entry }: { entry: ScoredStock | undefined }) {
  if (!entry) return null;
  return <details className="calculation">
    <summary>선택 종목 계산 내역 <span>{entry.stock.name}</span></summary>
    <div className="calculation-body">
      <table className="calculation-table"><thead><tr><th>영역</th><th>영역 점수</th><th>비중</th><th>최종 반영</th></tr></thead>
        <tbody>{groups.filter(group => group.id !== "anomaly").map(group => {
          const id = group.id as Exclude<GroupId, "anomaly">;
          const result = entry.result.groups[id];
          return <tr key={id}><th>{group.label}</th><td>{numberText(result.score)}</td><td>{numberText(entry.result.normalizedWeights[id], 1)}%</td><td>{numberText(result.contribution)}점</td></tr>;
        })}<tr><th>공매도·대차</th><td colSpan={2}>감점</td><td>−{numberText(entry.result.penalty)}점</td></tr></tbody>
      </table>
      <div className="calculation-total"><span>100점으로 환산한 내 점수</span><strong>{numberText(entry.result.total)}{entry.result.total != null && "점"}</strong></div>
      {entry.result.reason && <p className="inline-note">{entry.result.reason}</p>}
      <details className="evidence-detail"><summary>반영 근거 보기</summary>{groups.map(group => <section key={group.id}>
        <h3>{group.label}</h3>{entry.result.groups[group.id].candidates.map(candidate => <p key={candidate.id}><strong>{candidate.label}</strong> {numberText(candidate.score)} · {candidate.reason}</p>)}
      </section>)}</details>
    </div>
  </details>;
}

function CandidateEditor({ group, config, onChange, entry }: {
  group: Exclude<GroupId, "chart">; config: ScoreConfig; onChange: (config: ScoreConfig) => void; entry?: ScoredStock;
}) {
  const definitions = candidateDefinitions[group];
  const selected = definitions.filter(candidate => config.enabled[candidate.id]);
  const [focused, setFocused] = useState("");
  const [showPicker, setShowPicker] = useState(false);
  const current = selected.find(candidate => candidate.id === focused) ?? selected[0];
  const currentResult = current && entry?.result.groups[group].candidates.find(candidate => candidate.id === current.id);
  const updateValue = (key: string, value: number) => onChange({ ...config, values: { ...config.values, [key]: value } });
  const toggle = (candidate: CandidateDefinition, enabled: boolean) => {
    onChange({ ...config, enabled: { ...config.enabled, [candidate.id]: enabled } });
    if (enabled) setFocused(candidate.id);
  };
  return <>
    <div className="editor-subhead"><span>반영 기준 {selected.length}개</span><button type="button" className="text-button" aria-expanded={showPicker} onClick={() => setShowPicker(!showPicker)}>{showPicker ? "후보 닫기" : "+ 후보 추가"}</button></div>
    {showPicker && <div className="candidate-picker">{definitions.map(candidate => <label key={candidate.id} className={!candidate.available ? "unavailable-candidate" : ""}>
      <input type="checkbox" disabled={!candidate.available} checked={Boolean(config.enabled[candidate.id])} onChange={event => toggle(candidate, event.currentTarget.checked)} />
      <span><strong>{candidate.label}</strong>{!candidate.available && <small>{candidate.unavailableReason ?? "현재 공개 자료에 없음"}</small>}</span>
    </label>)}</div>}
    <div className="selected-candidates">{selected.map(candidate => <div className={current?.id === candidate.id ? "candidate-row selected-candidate" : "candidate-row"} key={candidate.id}>
      <button className="candidate-name" type="button" aria-pressed={current?.id === candidate.id} onClick={() => setFocused(candidate.id)}>{candidate.label}</button>
      <label className="candidate-weight"><span className="sr-only">{candidate.label} 배점</span><input type="number" min={0} max={100} step={0.01} value={config.values[`weight.${candidate.id}`] ?? 0} onChange={event => updateValue(`weight.${candidate.id}`, Math.max(0, Math.min(100, Number(event.currentTarget.value) || 0)))} /><span aria-hidden="true">배점</span></label>
      <button type="button" className="remove-candidate" aria-label={`${candidate.label} 제외`} onClick={() => toggle(candidate, false)}>×</button>
    </div>)}</div>
    {!selected.length && <p className="empty-candidates">반영할 기준을 후보에서 선택하세요.</p>}
    {current && <div className="candidate-settings">
      {selected.length > 1 && <h3>{current.label}</h3>}
      {current.fields.map(field => <NumberField key={field.key} label={field.label} value={config.values[field.key] ?? field.min} min={field.min} max={field.max} step={field.step} unit={field.unit} onChange={value => updateValue(field.key, value)} />)}
      <p className="field-description">{current.description}</p>
      {currentResult?.reason.startsWith("설정 오류") && <p className="input-error" role="alert">{currentResult.reason}</p>}
      {currentResult && selected.length > 1 && <p className="observed-value">이 기준의 점수 {numberText(currentResult.score)}점</p>}
    </div>}
    {group === "anomaly" && config.maxPenalty === 0 && <p className="inline-note">최대 감점이 0점이면 점수에 반영하지 않습니다.</p>}
    {group === "anomaly" && config.maxPenalty > 0 && entry?.result.penalty === null && <p className="inline-note">공매도·대차 자료가 부족해 감점 전 점수를 표시합니다.</p>}
    {selected.length > 0 && <details className="formula-help"><summary>배점과 계산 기준 보기</summary>{selected.length > 1 && <p>선택한 기준의 배점 비율로 영역 점수를 계산합니다. 자료가 없는 기준은 계산 내역에 표시합니다.</p>}{currentResult && <p>{currentResult.reason}</p>}</details>}
  </>;
}

function ChartEditor({ config, onChange, entry }: { config: ScoreConfig; onChange: (config: ScoreConfig) => void; entry?: ScoredStock }) {
  const [pattern, setPattern] = useState("double_bottom");
  const [showPatterns, setShowPatterns] = useState(false);
  const stage = config.patternStages[pattern];
  const enabledCount = patterns.filter(item => config.patternEnabled[item.id]).length;
  const currentLabel = patterns.find(item => item.id === pattern)?.label;
  const updateStage = (key: "forming" | "confirmed" | "returned", value: number) => onChange({ ...config, patternStages: { ...config.patternStages, [pattern]: { ...stage, [key]: value } } });
  const evidence = entry?.stock.comparison?.evidence.filter(item => item.bucket === "pattern" && item.kind === pattern) ?? [];
  return <>
    <div className="editor-subhead"><span>반영 패턴 {enabledCount}개</span><button type="button" className="text-button" aria-expanded={showPatterns} onClick={() => setShowPatterns(!showPatterns)}>{showPatterns ? "선택 닫기" : "패턴 선택"}</button></div>
    {showPatterns && <div className="pattern-picker">{patterns.map(item => <label key={item.id}><input type="checkbox" checked={Boolean(config.patternEnabled[item.id])} onChange={event => onChange({ ...config, patternEnabled: { ...config.patternEnabled, [item.id]: event.currentTarget.checked } })} /><span>{item.label}</span></label>)}</div>}
    <label className="pattern-select"><span>배점 편집할 패턴</span><select value={pattern} onChange={event => setPattern(event.currentTarget.value)}>{patterns.map(item => <option value={item.id} key={item.id}>{item.label}{!config.patternEnabled[item.id] ? " · 반영 제외" : ""}</option>)}</select></label>
    <div className={!config.patternEnabled[pattern] ? "stage-fields excluded-pattern" : "stage-fields"}>
      <NumberField label="돌파 전 후보" value={stage.forming} unit="점" onChange={value => updateStage("forming", value)} />
      <NumberField label="종가 돌파 확인" value={stage.confirmed} unit="점" onChange={value => updateStage("confirmed", value)} />
      <NumberField label="돌파선 회귀" value={stage.returned} unit="점" onChange={value => updateStage("returned", value)} />
    </div>
    <div className="volume-setting"><NumberField label="거래량 보강 최대" value={config.volumeBonus} max={50} unit="점" onChange={volumeBonus => onChange({ ...config, volumeBonus })} /></div>
    <p className="field-description">패턴의 적합도와 최근성을 반영합니다. 하락 패턴은 감점으로 계산합니다.</p>
    <details className="formula-help"><summary>단계와 계산 기준 보기</summary><p>50점에서 시작해 상승·하락 패턴 중 가장 강한 근거를 각각 반영합니다. 위 배점에 적합도와 최근성을 곱하고 0~100점으로 제한합니다. 종료된 패턴은 반영하지 않습니다.</p><p>거래량 보강은 종가 돌파 확인 단계에서만 적용합니다. 돌파 거래량이 직전 평균의 2배 이상이면 설정한 최대치를 반영합니다.</p><p>돌파선 회귀는 돌파 이후 가격이 돌파선 부근으로 되돌아온 단계입니다.</p></details>
    <details className="formula-help"><summary>선택 종목의 {currentLabel} 근거 {evidence.length}건</summary>{evidence.length ? evidence.map(item => <p key={item.id}>{({ forming: "돌파 전 후보", confirmed: "종가 돌파 확인", returned: "돌파선 회귀" } as Record<string, string>)[item.phase] ?? item.phase} · 적합도 {numberText(item.quality == null ? null : item.quality * 100)}% · 최근성 {numberText(item.freshness * 100)}%</p>) : <p>현재 선택한 종목에서 이 패턴의 근거가 관측되지 않았습니다.</p>}</details>
  </>;
}

export function ScoreStudioApp() {
  const [stocks, setStocks] = useState<PreviewStock[]>([]);
  const [asOf, setAsOf] = useState("");
  const [warnings, setWarnings] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0);
  const [config, setConfig] = useState(() => cloneConfig(defaultConfig));
  const [applied, setApplied] = useState(() => cloneConfig(defaultConfig));
  const [status, setStatus] = useState("기본 기준으로 미리보기");
  const [activeGroup, setActiveGroup] = useState<GroupId>("chart");
  const [mode, setMode] = useState<"search" | "score">("score");
  const [query, setQuery] = useState("");
  const [onlyScored, setOnlyScored] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  const [sort, setSort] = useState<"mine" | "baseline">("mine");
  const [page, setPage] = useState(0);
  const [selectedCode, setSelectedCode] = useState("");
  useEffect(() => {
    let disposed = false;
    const controller = new AbortController();
    setLoading(true); setError("");
    loadPreviewData(controller.signal).then(data => {
      if (disposed) return;
      setStocks(data.stocks); setAsOf(data.asOf); setWarnings(data.warnings);
    }).catch(reason => { if (!disposed) setError(reason instanceof Error ? reason.message : "자료를 불러오지 못했습니다."); })
      .finally(() => { if (!disposed) setLoading(false); });
    return () => { disposed = true; controller.abort(); };
  }, [reload]);
  const baselines = useMemo(() => new Map(stocks.map(stock => [stock.code, calculateBaseline(stock)])), [stocks]);
  const activeConfig = mode === "score" ? config : applied;
  const scored = useMemo(() => stocks.map(stock => ({ stock, baseline: baselines.get(stock.code)!, result: calculateScore(stock, activeConfig) })), [stocks, baselines, activeConfig]);
  const filtered = useMemo(() => {
    const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return scored.filter(entry => (!onlyScored || entry.result.total != null) && words.every(word => `${entry.stock.name} ${entry.stock.code} ${entry.stock.industry}`.toLowerCase().includes(word)))
      .sort((a, b) => ((sort === "mine" ? b.result.total : b.baseline.total) ?? -1) - ((sort === "mine" ? a.result.total : a.baseline.total) ?? -1) || a.stock.code.localeCompare(b.stock.code));
  }, [scored, query, onlyScored, sort]);
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
  const safePage = Math.min(page, pageCount - 1);
  const visible = filtered.slice(safePage * pageSize, (safePage + 1) * pageSize);
  const entry = filtered.find(item => item.stock.code === selectedCode) ?? visible[0];
  useEffect(() => {
    if (!selectedCode && filtered[0]) setSelectedCode(filtered[0].stock.code);
  }, [filtered, selectedCode]);
  const dirty = JSON.stringify(config) !== JSON.stringify(applied);
  const currentGroup = groups.find(group => group.id === activeGroup)!;
  const currentGroupResult = entry?.result.groups[activeGroup];
  function edit(next: ScoreConfig) { setConfig(next); setStatus("변경 중 · 표에 바로 미리보기"); }
  return <div className="score-app">
    <header className="site-header"><a className="brand" href="/score-studio-preview.html" aria-label="K Stock 미리보기 처음으로"><span className="brand-symbol">K</span><span>Stock</span></a><span className="preview-label">디자인 미리보기 · 사이트 미적용</span></header>
    <div className="site-body">
      <nav className="navigation-rail" aria-label="서비스 메뉴"><div className="rail-item rail-active" aria-current="page"><span className="rail-symbol">S</span><span>종목검색</span></div><div className="rail-item"><span className="rail-symbol">선</span><span>선행·후행</span></div><div className="rail-item"><span className="rail-symbol">A</span><span>공매도</span></div><div className="rail-item"><span className="rail-symbol">I</span><span>산업군</span></div></nav>
      <main className="workspace">
        <div className="search-toolbar"><label className="search-input"><span className="sr-only">종목명, 코드, 산업군 검색</span><input type="search" placeholder="예: 심텍, 222800, 반도체" value={query} onChange={event => { setQuery(event.currentTarget.value); setPage(0); }} /></label><button className="filter-button" aria-expanded={showFilters} onClick={() => setShowFilters(!showFilters)}>검색 필터{onlyScored && " · 1"}</button><div className="workspace-tabs" role="tablist" aria-label="화면 선택"><button role="tab" aria-selected={mode === "search"} onClick={() => setMode("search")}>종목검색</button><button role="tab" aria-selected={mode === "score"} onClick={() => setMode("score")}>내 점수</button></div></div>
        {showFilters && <div className="search-filters"><label><input type="checkbox" checked={onlyScored} onChange={event => { setOnlyScored(event.currentTarget.checked); setPage(0); }} /> 점수 산출 종목만</label><button className="text-button" onClick={() => { setQuery(""); setOnlyScored(false); setPage(0); }}>초기화</button></div>}
        {mode === "score" && <div className="group-tabs" role="tablist" aria-label="점수 영역">{groups.map(group => <button key={group.id} role="tab" aria-selected={activeGroup === group.id} onClick={() => setActiveGroup(group.id)}>{group.label} <span>{group.id === "anomaly" ? `${config.maxPenalty}점` : `${weightText(entry?.result.normalizedWeights[group.id] ?? config.weights[group.id])}%`}</span></button>)}</div>}
        {mode === "search" && <div className="search-mode-note">{dirty ? "검색에는 미리보기에 적용한 기준을 사용합니다." : "현재 내 기준으로 검색하고 있습니다."}<button className="text-button" onClick={() => setMode("score")}>내 점수 기준 편집</button></div>}
        <div className={mode === "score" ? "studio-layout" : "studio-layout search-layout"}>
          <section className="results-region" aria-label="종목 점수 비교">
            <div className="result-meta"><span>{loading ? "종목 자료 불러오는 중" : `${filtered.length.toLocaleString()}개 종목`}</span><span>{asOf && `자료 기준 ${asOf.slice(0, 10)}`}</span></div>
            <div className="stock-table-scroll"><table className="stock-table"><thead><tr><th>종목</th>{mode === "search" && <th>현재가</th>}<th><button className={sort === "baseline" ? "sort-active" : ""} onClick={() => { setSort("baseline"); setPage(0); }}>기본 {sort === "baseline" && <span aria-hidden="true">▾</span>}</button></th><th><button className={sort === "mine" ? "sort-active" : ""} onClick={() => { setSort("mine"); setPage(0); }}>내 점수 {sort === "mine" && <span aria-hidden="true">▾</span>}</button></th></tr></thead>
              <tbody>{visible.map(item => <tr key={item.stock.code} className={entry?.stock.code === item.stock.code ? "selected-stock" : ""} aria-selected={entry?.stock.code === item.stock.code}><td><button className="stock-name" onClick={() => setSelectedCode(item.stock.code)}><strong>{item.stock.name}</strong><span>{item.stock.code} · {item.stock.industry}</span></button></td>{mode === "search" && <td>{item.stock.row.current_price?.toLocaleString() ?? "—"}</td>}<td>{numberText(item.baseline.total)}</td><td className={item.result.total == null ? "missing-score" : "my-score"}>{numberText(item.result.total)}</td></tr>)}</tbody>
            </table>
            {loading && <div className="loading-table" aria-label="자료 불러오는 중">{[0, 1, 2, 3, 4, 5].map(item => <div key={item} />)}</div>}
            {!loading && !visible.length && <div className="table-empty">{error ? <><p>{error}</p><button className="filter-button" onClick={() => setReload(reload + 1)}>다시 불러오기</button></> : <><p>검색 조건에 맞는 종목이 없습니다.</p><button className="text-button" onClick={() => { setQuery(""); setOnlyScored(false); }}>검색 초기화</button></>}</div>}
            </div>
            <div className="table-pagination"><span>{filtered.length ? `${safePage * pageSize + 1}–${Math.min((safePage + 1) * pageSize, filtered.length)}` : "0"} / {filtered.length.toLocaleString()}</span><div><button aria-label="이전 페이지" disabled={safePage === 0} onClick={() => setPage(safePage - 1)}>‹</button><span>{safePage + 1} / {pageCount}</span><button aria-label="다음 페이지" disabled={safePage >= pageCount - 1} onClick={() => setPage(safePage + 1)}>›</button></div></div>
            <Calculation entry={entry} />
            {warnings.length > 0 && <details className="data-warnings"><summary>자료 확인 사항 {warnings.length}건</summary>{warnings.map((warning, index) => <p key={index}>{warning}</p>)}</details>}
          </section>
          {mode === "score" && <aside className="score-editor" aria-label="내 점수 기준 편집">
            <div className="editor-heading"><h1>{currentGroup.title}</h1>{activeGroup === "anomaly" ? <NumberField label="최대 감점" value={config.maxPenalty} max={30} unit="점" compact onChange={maxPenalty => edit({ ...config, maxPenalty })} /> : <NumberField label="영역 비중" value={config.weights[activeGroup]} compact onChange={value => edit({ ...config, weights: { ...config.weights, [activeGroup]: value } })} />}</div>
            <div className="editor-content">{activeGroup === "chart" ? <ChartEditor config={config} onChange={edit} entry={entry} /> : <CandidateEditor key={activeGroup} group={activeGroup} config={config} onChange={edit} entry={entry} />}</div>
            <div className="editor-bottom"><div className="selected-contribution">{entry ? <><strong>{entry.stock.name}</strong><span>{currentGroup.label} {numberText(currentGroupResult?.score)}점 <span className="contribution-arrow">→</span> 최종 <b>{activeGroup === "anomaly" ? `−${numberText(entry.result.penalty)}` : numberText(currentGroupResult?.contribution)}점</b> 반영</span></> : <span>종목을 선택하면 반영 점수를 확인할 수 있습니다.</span>}</div>
              <div className="editor-actions"><span className="apply-status" role="status">{status}</span><div><button className="reset-button" onClick={() => { setConfig(cloneConfig(defaultConfig)); setStatus("기본값 복원 · 적용 전 미리보기"); }}>기본값 복원</button><button className="apply-button" disabled={!dirty} onClick={() => { setApplied(cloneConfig(config)); setStatus("이 미리보기에 적용됨"); }}>미리보기 적용</button></div></div>
            </div>
          </aside>}
        </div>
      </main>
      <aside className="ad-rail" aria-label="광고 영역">AD</aside>
    </div>
    <footer className="preview-footer">선택한 기준의 최대 배점을 100점으로 환산합니다. 공매도·대차는 별도 감점입니다.</footer>
  </div>;
}
