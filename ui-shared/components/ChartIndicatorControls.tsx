import { useRef, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";
import { INDICATOR_KINDS, INDICATOR_NAMES, validIndicatorConfig, type IndicatorKind, type IndicatorSettings } from "./chartIndicators";
import "./chartIndicators.css";

export function ChartIndicatorControls({ settings, onChange }: { settings: IndicatorSettings; onChange: (value: IndicatorSettings) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const [editing, setEditing] = useState<IndicatorKind>("bb");
  const [error, setError] = useState("");
  const current = settings[editing];
  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const next = { ...current, color: String(form.get("color")) };
    for (const field of ["period", "deviation", "fast", "slow", "signal"] as const) if (form.has(field)) next[field] = Number(form.get(field));
    if (!validIndicatorConfig(next)) { setError("기간을 확인해 주세요. MACD 단기는 장기보다 짧아야 합니다."); return; }
    onChange({ ...settings, [editing]: next });
    setError("");
    dialog.current?.close();
  }
  return <>
    <button ref={trigger} type="button" className="chart-color-picker-trigger chart-indicator-trigger" onClick={(event) => { dialog.current?.showModal(); const menu = event.currentTarget.closest("details"); if (menu) menu.open = false; }}>지표 추가</button>
    {typeof document === "undefined" ? null : createPortal(<dialog ref={dialog} className="chart-indicator-dialog" aria-label="차트 지표" onClose={() => trigger.current?.closest("details")?.querySelector("summary")?.focus()} onClick={(event) => { if (event.target === event.currentTarget) dialog.current?.close(); }}>
      <div className="chart-indicator-dialog-body">
        <header><strong>차트 지표</strong><button type="button" aria-label="지표 설정 닫기" onClick={() => dialog.current?.close()}>×</button></header>
        <div className="chart-indicator-list">
          {INDICATOR_KINDS.map((key) => <div key={key} className={editing === key ? "is-editing" : ""}>
            <button type="button" aria-pressed={editing === key} onClick={() => { setEditing(key); setError(""); }}><strong>{INDICATOR_NAMES[key]}</strong><small>{key === "bb" ? "가격 차트" : "아래 보조창"}</small></button>
            {settings[key].added ? <>
              <button type="button" aria-label={`${INDICATOR_NAMES[key]} ${settings[key].visible ? "숨김" : "표시"}`} onClick={() => onChange({ ...settings, [key]: { ...settings[key], visible: !settings[key].visible } })}>{settings[key].visible ? "숨김" : "표시"}</button>
              <button type="button" aria-label={`${INDICATOR_NAMES[key]} 제거`} onClick={() => onChange({ ...settings, [key]: { ...settings[key], added: false } })}>제거</button>
            </> : <button type="button" aria-label={`${INDICATOR_NAMES[key]} 추가`} onClick={() => { onChange({ ...settings, [key]: { ...settings[key], added: true, visible: true } }); setEditing(key); }}>추가</button>}
          </div>)}
        </div>
        <form key={`${editing}-${current.period}-${current.deviation}-${current.fast}-${current.slow}-${current.signal}-${current.color}`} onSubmit={apply}>
          <strong>{INDICATOR_NAMES[editing]} 설정</strong>
          <div className="chart-indicator-fields">
            {editing === "macd" ? <>
              <label>단기<input name="fast" type="number" min="2" max="199" step="1" required defaultValue={current.fast} /></label>
              <label>장기<input name="slow" type="number" min="3" max="200" step="1" required defaultValue={current.slow} /></label>
              <label>신호<input name="signal" type="number" min="1" max="100" step="1" required defaultValue={current.signal} /></label>
            </> : <label>기간<input name="period" type="number" min="2" max="200" step="1" required defaultValue={current.period} /></label>}
            {editing === "bb" || editing === "bbw" ? <label>표준편차 배수<input name="deviation" type="number" min="0.1" max="5" step="0.1" required defaultValue={current.deviation} /></label> : null}
            <label>색상<input name="color" type="color" defaultValue={current.color} /></label>
          </div>
          {error ? <p role="alert">{error}</p> : null}
          <button type="submit">설정 적용</button>
        </form>
      </div>
    </dialog>, document.body)}
  </>;
}
