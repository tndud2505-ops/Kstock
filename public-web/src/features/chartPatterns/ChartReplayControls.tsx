import { useEffect, useRef, useState, type KeyboardEvent } from "react";

export const REPLAY_SPEEDS = [0.5, 1, 2] as const;
export const REPLAY_STEPS = [1, 5, 20] as const;

/** Compact replay group: play/pause, step, speed·bars menu and exit. */
export function ChartReplayControls({ playing, speed, bars, onPlayingChange, onSpeedChange, onBarsChange, onStep, onExit }: {
  playing: boolean; speed: number; bars: number;
  onPlayingChange: (playing: boolean) => void; onSpeedChange: (speed: number) => void; onBarsChange: (bars: number) => void;
  onStep: () => void; onExit: () => void;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const anchor = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!menuOpen) return;
    const close = (event: PointerEvent) => { if (!anchor.current?.contains(event.target as Node)) setMenuOpen(false); };
    const escape = (event: globalThis.KeyboardEvent) => { if (event.key === "Escape") { event.preventDefault(); setMenuOpen(false); trigger.current?.focus(); } };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("pointerdown", close); document.removeEventListener("keydown", escape); };
  }, [menuOpen]);
  const arrows = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
    const buttons = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>("button"));
    const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
    if (index < 0) return;
    event.preventDefault();
    const next = buttons[(index + (["ArrowRight", "ArrowDown"].includes(event.key) ? 1 : -1) + buttons.length) % buttons.length];
    next.focus(); next.click();
  };
  const choices = <T extends number>(values: readonly T[], current: number, label: (value: T) => string, aria: (value: T) => string, pick: (value: T) => void) =>
    <div className="chart-replay-choices" role="radiogroup" onKeyDown={arrows}>
      {values.map(value => <button key={value} type="button" role="radio" aria-checked={value === current} aria-label={aria(value)} tabIndex={value === current ? 0 : -1} onClick={() => pick(value)}>{label(value)}</button>)}
    </div>;
  return <div className="chart-replay" ref={anchor} onPointerDown={event => event.stopPropagation()} onPointerUp={event => event.stopPropagation()}>
    <div className="chart-replay-controls" role="group" aria-label="차트 재생">
      <button type="button" className="chart-replay-toggle" aria-label={playing ? "일시정지" : "재생"} title={playing ? "일시정지" : "재생"} onClick={() => { setMenuOpen(false); onPlayingChange(!playing); }}>
        {playing ? <svg aria-hidden="true" viewBox="0 0 16 16" className="is-filled"><rect x="4" y="3" width="3" height="10" /><rect x="9" y="3" width="3" height="10" /></svg>
          : <svg aria-hidden="true" viewBox="0 0 16 16" className="is-filled"><path d="M5 2.5 13 8 5 13.5Z" /></svg>}
      </button>
      <button type="button" aria-label={`${bars}봉 앞으로`} title={`${bars}봉 앞으로`} onClick={() => { setMenuOpen(false); onStep(); }}>
        <svg aria-hidden="true" viewBox="0 0 16 16"><path d="m3 3 7 5-7 5Z" /><path d="M13 3v10" /></svg>
      </button>
      <button type="button" ref={trigger} className="chart-replay-settings" aria-label={`재생 설정, 속도 ${speed}배, ${bars}봉씩 이동`} aria-expanded={menuOpen} aria-controls="chart-replay-menu"
        onClick={() => { if (!menuOpen) onPlayingChange(false); setMenuOpen(open => !open); }}>
        <span>{speed}× · {bars}봉</span><svg aria-hidden="true" viewBox="0 0 10 6" className="chart-replay-chevron"><path d="m1 1 4 4 4-4" /></svg>
      </button>
      <button type="button" aria-label="재생 끝내기" title="재생 끝내기" onClick={onExit}>
        <svg aria-hidden="true" viewBox="0 0 16 16"><path d="m4 4 8 8M12 4l-8 8" /></svg>
      </button>
    </div>
    {menuOpen ? <div id="chart-replay-menu" className="chart-replay-menu" role="dialog" aria-label="재생 설정">
      <div className="chart-replay-row"><span>속도</span>{choices(REPLAY_SPEEDS, speed, value => `${value}×`, value => `속도 ${value}배`, onSpeedChange)}</div>
      <div className="chart-replay-row"><span>이동 봉 수</span>{choices(REPLAY_STEPS, bars, value => `${value}봉`, value => `${value}봉씩 이동`, onBarsChange)}</div>
    </div> : null}
  </div>;
}
