import { useEffect, useRef, useState } from "react";

export const REPLAY_SPEEDS = [0.5, 1, 2] as const;
export const REPLAY_STEPS = [1, 5, 20] as const;

/** One replay block: play/pause, one-line speed·bars choice and exit. */
export function ChartReplayControls({ playing, speed, bars, onPlayingChange, onSpeedChange, onBarsChange, onExit }: {
  playing: boolean; speed: number; bars: number;
  onPlayingChange: (playing: boolean) => void; onSpeedChange: (speed: number) => void; onBarsChange: (bars: number) => void;
  onExit: () => void;
}) {
  const [open, setOpen] = useState(false);
  const block = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: PointerEvent) => { if (!block.current?.contains(event.target as Node)) setOpen(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") { event.preventDefault(); setOpen(false); trigger.current?.focus(); } };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("pointerdown", close); document.removeEventListener("keydown", escape); };
  }, [open]);
  const option = (selected: boolean, label: string, aria: string, pick: () => void) =>
    <button type="button" role="radio" aria-checked={selected} aria-label={aria} onClick={pick}>{label}</button>;
  return <div className="chart-replay" ref={block} role="group" aria-label="차트 재생" onPointerDown={event => event.stopPropagation()} onPointerUp={event => event.stopPropagation()}>
    <button type="button" className="chart-replay-toggle" aria-label={playing ? "일시정지" : "재생"} title={playing ? "일시정지" : "재생"} onClick={() => onPlayingChange(!playing)}>
      {playing ? <svg aria-hidden="true" viewBox="0 0 16 16"><rect x="4" y="3" width="3" height="10" /><rect x="9" y="3" width="3" height="10" /></svg>
        : <svg aria-hidden="true" viewBox="0 0 16 16"><path d="M5 2.5 13 8 5 13.5Z" /></svg>}
    </button>
    {open ? <div className="chart-replay-options">
      <span role="radiogroup" aria-label="재생 속도">{REPLAY_SPEEDS.map(value => <span key={value}>{option(value === speed, `${value}×`, `속도 ${value}배`, () => onSpeedChange(value))}</span>)}</span>
      <span role="radiogroup" aria-label="한 번에 넘길 봉 수">{REPLAY_STEPS.map(value => <span key={value}>{option(value === bars, `${value}봉`, `${value}봉씩 이동`, () => onBarsChange(value))}</span>)}</span>
    </div> : null}
    <button type="button" ref={trigger} className="chart-replay-settings" aria-expanded={open} aria-label={`재생 설정, 속도 ${speed}배, ${bars}봉씩 이동`} title="속도·넘길 봉 수" onClick={() => setOpen(value => !value)}>
      {open ? null : <span>{speed}× · {bars}봉</span>}
      <svg aria-hidden="true" viewBox="0 0 10 6"><path d={open ? "m9 1-4 4-4-4" : "m1 1 4 4 4-4"} transform={open ? "rotate(90 5 3)" : undefined} /></svg>
    </button>
    <button type="button" className="chart-replay-exit" aria-label="재생 끝내기" title="재생 끝내기" onClick={onExit}>
      <svg aria-hidden="true" viewBox="0 0 16 16"><path d="m4 4 8 8M12 4l-8 8" /></svg>
    </button>
  </div>;
}
