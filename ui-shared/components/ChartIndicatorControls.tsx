import { useId, useState, type FormEvent, type ReactNode } from "react";
import { INDICATOR_KINDS, INDICATOR_NAMES, validIndicatorConfig, type IndicatorConfig, type IndicatorKind, type IndicatorSettings } from "./chartIndicators";
import "./chartIndicators.css";

type LegacyIndicator = {
  key: string; label: string; active: boolean; color?: string; swatchClassName: string;
  onToggle: () => void; onColorChange?: (value: string) => void;
};
const HELP: Record<IndicatorKind, { summary: string; detail: string; aliases: string }> = {
  adx: { summary: "추세의 강도와 상승·하락 방향", detail: "ADX는 추세 강도, +DI·−DI는 방향입니다. +DI가 −DI보다 높으면 상승 방향, 반대면 하락 방향이 우세합니다. ADX 상승은 가격 상승을 뜻하지 않으며, 20·25는 매매 신호가 아닌 강도 참고선입니다.", aliases: "DMI 방향성 추세강도 디엠아이 에이디엑스" },
  volume: { summary: "하루 동안 거래된 주식 수", detail: "일봉별 거래량을 가격 차트 아래에 막대로 표시합니다. 끄면 가격 차트가 그 공간까지 넓어집니다.", aliases: "volume 거래수량" },
  bb: { summary: "평균 가격을 둘러싼 변동 범위", detail: "이동평균 위아래에 표준편차만큼 띄운 밴드입니다. 폭이 넓을수록 가격 변동이 크며, 배수를 높이면 밴드가 더 넓어집니다.", aliases: "BB Bollinger Bands 볼린저밴드 변동성" },
  rsi: { summary: "최근 상승·하락의 상대적인 강도", detail: "상승 폭과 하락 폭을 비교한 0~100 값입니다. 30·70은 낮고 높은 구간의 참고선이며, 강한 추세에서는 그 구간에 오래 머물 수 있습니다.", aliases: "상대강도지수 모멘텀" },
  macd: { summary: "두 이동평균의 차이로 보는 추세 변화", detail: "단기 EMA에서 장기 EMA를 뺀 선과 그 값의 평균인 신호선을 표시합니다. 막대는 MACD와 신호선의 차이입니다. 단위는 원입니다. 검색은 일봉 12·26·9 고정이며 검색 결과의 날짜를 열면 이 기준으로 표시합니다.", aliases: "이동평균 수렴 확산 모멘텀 추세" },
  bbw: { summary: "볼린저 밴드가 좁아지고 넓어지는 정도", detail: "밴드 전체 폭을 중심 이동평균으로 나눈 백분율입니다. 값이 작으면 변동 범위가 좁고, 크면 넓습니다. 상승·하락 방향을 나타내지는 않습니다. 검색은 일봉 20개·2배 고정이며 검색 결과의 날짜를 열면 이 기준으로 표시합니다.", aliases: "Bollinger BandWidth 볼린저밴드폭 변동성" },
};
function legacyHelp(item: LegacyIndicator, candleLabel: string) {
  const period = /^ma(\d+)$/.exec(item.key)?.[1];
  if (period) return { summary: `${period}개 ${candleLabel} 평균 종가`, detail: `최근 ${period}개 ${candleLabel} 종가의 단순평균입니다. 기간이 짧을수록 최근 가격에 빠르게 반응하고, 길수록 완만하게 움직입니다.`, aliases: "이동평균 SMA 추세" };
  if (item.key === "foreignAvg") return { summary: "외국인 매수의 기간별 추정 평균가", detail: "공개 수급 자료로 추정한 기간 매수평균가입니다. 실제 보유자의 취득 원가와는 다를 수 있습니다.", aliases: "수급 외국인 평균단가" };
  return { summary: item.key === "boxUpper" ? "가격 박스의 위쪽 기준선" : "가격 박스의 아래쪽 기준선", detail: "종목의 박스 구간을 가격 위에 표시합니다. 볼린저 밴드나 돈치안 채널과는 계산 기준이 다릅니다.", aliases: "박스 구간 범위" };
}
function IndicatorSettingsForm({ kind, config, onApply }: { kind: IndicatorKind; config: IndicatorConfig; onApply: (config: IndicatorConfig) => void }) {
  const [message, setMessage] = useState("");
  const [invalid, setInvalid] = useState(false);
  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const next = { ...config, color: String(form.get("color")) };
    for (const field of ["period", "deviation", "fast", "slow", "signal"] as const) if (form.has(field)) next[field] = Number(form.get(field));
    if (!validIndicatorConfig(next)) { setInvalid(true); setMessage("MACD 단기는 장기보다 짧아야 합니다."); return; }
    onApply(next);
    setInvalid(false);
    setMessage("적용됨");
  }
  return <form onSubmit={apply} onChange={() => setMessage("")}>
    <div className="chart-indicator-fields">
      {kind === "macd" ? <>
        <label>단기<input name="fast" type="number" min="2" max="199" step="1" required defaultValue={config.fast} /></label>
        <label>장기<input name="slow" type="number" min="3" max="200" step="1" required defaultValue={config.slow} /></label>
        <label>신호<input name="signal" type="number" min="1" max="100" step="1" required defaultValue={config.signal} /></label>
      </> : <label>{kind === "adx" ? "DI 기간 (봉)" : "기간 (봉)"}<input name="period" type="number" min="2" max="200" step="1" required defaultValue={config.period} /></label>}
      {kind === "bb" || kind === "bbw" ? <label>표준편차 배수<input name="deviation" type="number" min="0.1" max="5" step="0.1" required defaultValue={config.deviation} /></label> : null}
      {kind === "adx" ? <label>ADX 평균 기간 (봉)<input name="signal" type="number" min="1" max="100" step="1" required defaultValue={config.signal} /></label> : null}
      <label>색상<input name="color" type="color" defaultValue={config.color} /></label>
    </div>
    <div className="chart-indicator-apply"><button type="submit">설정 적용</button>{message ? <span role={invalid ? "alert" : "status"}>{message}</span> : null}</div>
  </form>;
}
export function ChartIndicatorControls({ settings, onChange, legacyItems, candleLabel = "일봉" }: {
  candleLabel?: string; settings: IndicatorSettings; onChange: (value: IndicatorSettings) => void; legacyItems: LegacyIndicator[];
}) {
  const id = useId();
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState<string | null>(null);
  const normalize = (value: string) => value.toLocaleLowerCase().replace(/\s+/g, "");
  const legacyOptions = legacyItems.map((item) => ({ ...item, ...legacyHelp(item, candleLabel), location: "가격 위", controls: item.onColorChange ? <label className="chart-indicator-legacy-color">색상<input type="color" value={item.color} aria-label={`${item.label} 색상 선택`} onChange={(event) => item.onColorChange?.(event.target.value)} /></label> : null }));
  const options: Array<{ key: string; label: string; summary: string; detail: string; aliases: string; location: string; active: boolean; color?: string; swatchClassName?: string; onToggle: () => void; controls: ReactNode }> = [
    ...legacyOptions.filter((item) => item.key.startsWith("ma")),
    ...INDICATOR_KINDS.map((kind) => ({
      key: kind, label: INDICATOR_NAMES[kind], ...HELP[kind], location: kind === "bb" ? "가격 위" : "아래 보조창",
      active: settings[kind].added && settings[kind].visible, color: kind === "volume" ? undefined : settings[kind].color,
      onToggle: () => onChange({ ...settings, [kind]: { ...settings[kind], added: true, visible: !(settings[kind].added && settings[kind].visible) } }),
      controls: kind === "volume" ? null : <IndicatorSettingsForm kind={kind} config={settings[kind]} onApply={(config) => onChange({ ...settings, [kind]: config })} />,
    })),
    ...legacyOptions.filter((item) => !item.key.startsWith("ma")),
  ];
  const filtered = options.filter((item) => normalize(`${item.label} ${item.summary} ${item.aliases}`).includes(normalize(query)));
  return <div className="chart-indicator-catalog">
    <div className="chart-indicator-search">
      <input type="search" aria-label="지표 검색" placeholder="지표 검색 · 이름이나 용도" value={query} onChange={(event) => setQuery(event.target.value)} />
      {query ? <button type="button" aria-label="지표 검색 지우기" onClick={() => setQuery("")}>×</button> : null}
    </div>
    <div className="chart-indicator-results" aria-label="지표 목록">
      {filtered.length ? filtered.map((item) => <div className="chart-indicator-option" key={item.key}>
        <div className="chart-indicator-option-row">
          <button type="button" className="chart-indicator-toggle" aria-label={item.label} aria-pressed={item.active} onClick={item.onToggle}>
            <span className="chart-indicator-check" aria-hidden="true">{item.active ? "✓" : ""}</span>
            <span className="chart-indicator-copy"><strong><i className={item.swatchClassName} style={item.color ? { background: item.color } : undefined} />{item.label}</strong><small>{item.summary}</small></span>
          </button>
          <button type="button" className="chart-indicator-expand" aria-label={`${item.label} 설명·설정`} aria-expanded={expanded === item.key} aria-controls={`${id}-${item.key}`} onClick={() => setExpanded(expanded === item.key ? null : item.key)}>설명·설정 <span aria-hidden="true">{expanded === item.key ? "⌃" : "⌄"}</span></button>
        </div>
        {expanded === item.key ? <div className="chart-indicator-detail" id={`${id}-${item.key}`}>
          <span className="chart-indicator-location">{item.location} · {candleLabel} 기준</span><p>{item.detail}</p>
          {item.key === "adx" ? <details className="chart-indicator-calculation">
            <summary>계산 방식</summary>
            <p>DI 기간은 고가·저가의 움직임을 비교하는 봉 수이고, ADX 평균 기간은 방향 차이로 구한 강도를 고르게 만드는 봉 수입니다. Wilder 방식으로 계산하며 기본 14·14는 첫 ADX에 28개 봉이 필요합니다. 차트 확인용으로 종목 검색·점수에는 반영하지 않습니다.</p>
          </details> : null}
          {item.controls}
        </div> : null}
      </div>) : <p className="chart-indicator-empty-search" role="status">일치하는 지표가 없습니다.</p>}
    </div>
  </div>;
}
