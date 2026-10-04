import { useEffect, useRef, useState } from "react";

export function usePanelDisplayOptions(panel: string) {
  const key = `kstock.panel-display.${panel}`;
  const [hidden, setHidden] = useState<string[]>(() => {
    try {
      const value: unknown = JSON.parse(localStorage.getItem(key) || "[]");
      return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
    } catch { return []; }
  });
  const toggle = (id: string) => setHidden(previous => {
    const next = previous.includes(id) ? previous.filter(item => item !== id) : [...previous, id];
    try { localStorage.setItem(key, JSON.stringify(next)); } catch { /* Session state still works. */ }
    return next;
  });
  return { hidden, toggle };
}

export function PanelDisplayOptions({ options, hidden, toggle }: {
  options: { id: string; label: string }[];
  hidden: string[];
  toggle: (id: string) => void;
}) {
  const ref = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const close = (event: PointerEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) ref.current.open = false;
    };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, []);
  return <div className="panel-display-toolbar">
    <span>표시 항목</span>
    <details ref={ref} className="panel-display-options" onKeyDown={event => {
      if (event.key === "Escape" && event.currentTarget.open) {
        event.stopPropagation(); event.currentTarget.open = false;
        event.currentTarget.querySelector("summary")?.focus();
      }
    }}>
      <summary aria-label="표시 항목 설정"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h7m4 0h5M4 12h2m4 0h10M4 18h10m4 0h2"/><circle cx="13" cy="6" r="2"/><circle cx="8" cy="12" r="2"/><circle cx="16" cy="18" r="2"/></svg></summary>
      <div className="panel-display-menu">
        {options.map(option => <label key={option.id}><span>{option.label}</span><input type="checkbox" role="switch" aria-label={`${option.label} 내용 표시`} checked={!hidden.includes(option.id)} onChange={() => toggle(option.id)} /></label>)}
      </div>
    </details>
    {options.length > 0 && options.every(option => hidden.includes(option.id)) ? <p className="panel-display-empty">표시할 항목을 선택하세요.</p> : null}
  </div>;
}
