import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { METRIC_FAMILIES, SCORE_FIELD_OPTIONS } from "./searchConditionDefinitions";
import type { ConditionBuilderTab } from "./searchConditionDrafts";

export type ConditionItem = { value: string; label: string; group: string };
export const CONDITION_ITEMS: Record<ConditionBuilderTab, ConditionItem[]> = {
  general: [...METRIC_FAMILIES, { value: "line", label: "현재가·이평선 위·아래", group: "선 관계" }],
  events: [...METRIC_FAMILIES,
    { value: "cross", label: "현재가·이평선 교차", group: "교차·연속 이벤트" },
    { value: "rebound", label: "하락 후 반등", group: "교차·연속 이벤트" },
    { value: "breakout", label: "돌파 후 재이탈", group: "교차·연속 이벤트" },
    { value: "recross", label: "교차 후 역교차", group: "교차·연속 이벤트" }],
  score: SCORE_FIELD_OPTIONS.map((item) => ({ ...item, group: "점수" })),
};
const TABS = [{ key: "general", label: "일반" }, { key: "events", label: "이벤트" }, { key: "score", label: "점수" }] as const;

export function SearchConditionPicker({ tab, onTabChange, selected, counts, onSelect }: {
  tab: ConditionBuilderTab; onTabChange: (tab: ConditionBuilderTab) => void;
  selected: Record<ConditionBuilderTab, string>; counts: Record<ConditionBuilderTab, number>;
  onSelect: (tab: ConditionBuilderTab, item: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [placement, setPlacement] = useState({ above: false, height: 560 });
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const id = useId();
  const label = TABS.find((item) => item.key === tab)!.label;
  const selectedLabel = CONDITION_ITEMS[tab].find((item) => item.value === selected[tab])?.label ?? "항목 선택";
  const compactLabel = selected[tab] === "atr" ? "ATR" : selectedLabel;
  const items = CONDITION_ITEMS[tab].filter((item) => `${item.label} ${item.group}`.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
  const close = (restoreFocus = false) => { setOpen(false); if (restoreFocus) trigger.current?.focus(); };
  useEffect(() => { setOpen(false); setQuery(""); }, [tab]);
  useLayoutEffect(() => {
    if (!open) return;
    const position = () => {
      const rect = root.current?.getBoundingClientRect();
      if (!rect) return;
      const below = window.innerHeight - rect.bottom - 20;
      const above = below < 240 && rect.top > below;
      setPlacement({ above, height: Math.max(160, Math.min(560, above ? rect.top - 20 : below)) });
    };
    position();
    window.addEventListener("resize", position);
    window.addEventListener("scroll", position, true);
    return () => { window.removeEventListener("resize", position); window.removeEventListener("scroll", position, true); };
  }, [open]);
  useEffect(() => {
    if (!open) return;
    search.current?.focus();
    const dismiss = (event: Event) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("focusin", dismiss);
    return () => { document.removeEventListener("pointerdown", dismiss); document.removeEventListener("focusin", dismiss); };
  }, [open]);
  return <div className="search-condition-heading" ref={root} onKeyDown={(event) => {
    if (open && event.key === "Escape") { event.preventDefault(); event.stopPropagation(); close(true); }
  }}>
    <div className="search-condition-tabs" data-tab={tab}>
    <div className="search-condition-tablist" role="tablist" aria-label="조건 종류" onKeyDown={(event) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      const tabs = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
      const current = tabs.indexOf(document.activeElement as HTMLButtonElement);
      if (current < 0) return;
      const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1
        : (current + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
      event.preventDefault(); tabs[next].focus(); tabs[next].click();
    }}>
      {TABS.map((item, index) => <div key={item.key} role="presentation" style={{ gridColumn: index + 1, gridRow: 1 }} className={`search-condition-tab${tab === item.key ? " is-active" : ""}`}>
        <button type="button" role="tab" id={`scanner-tab-${item.key}`} tabIndex={tab === item.key ? 0 : -1}
          aria-selected={tab === item.key} aria-controls={`scanner-${item.key}-builder`} onClick={() => { close(); onTabChange(item.key); }}>
          {item.label}{counts[item.key] > 0 && <small aria-label={`${counts[item.key]}개 적용`}>{counts[item.key]}</small>}
        </button>
      </div>)}
    </div>
        <button type="button" ref={trigger} className="search-item-trigger" title={selectedLabel}
          style={{ gridColumn: TABS.findIndex((item) => item.key === tab) + 1, gridRow: 1 }}
          aria-label={`${label} 항목 선택: ${selectedLabel}`} aria-haspopup="dialog" aria-expanded={open} aria-controls={open ? id : undefined}
          onClick={() => { setQuery(""); setOpen(!open); }} onKeyDown={(event) => {
            if (event.key === "ArrowDown") { event.preventDefault(); setQuery(""); setOpen(true); }
          }}><span>({compactLabel})</span><span aria-hidden="true">⌄</span></button>
    </div>
    {open && <div id={id} role="dialog" aria-label={`${label} 항목 선택`} className="search-item-picker" data-tab={tab}
      data-above={placement.above} style={{ "--picker-height": `${placement.height}px` } as React.CSSProperties} onKeyDown={(event) => {
      const options = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>(".search-item-groups button"));
      const current = options.indexOf(document.activeElement as HTMLButtonElement);
      if (!options.length || !["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
      if (current < 0 && (event.target !== search.current || event.key === "Home" || event.key === "End")) return;
      event.preventDefault();
      const next = event.key === "Home" ? 0 : event.key === "End" ? options.length - 1
        : current < 0 ? (event.key === "ArrowDown" ? 0 : options.length - 1)
        : (current + (event.key === "ArrowDown" ? 1 : -1) + options.length) % options.length;
      options[next].focus();
    }}>
      <div className="search-item-picker-heading"><strong>{label} 항목 선택</strong><button type="button" onClick={() => close(true)} aria-label="항목 선택 닫기">×</button></div>
      <input ref={search} type="search" aria-label="항목 검색" placeholder="항목 검색" value={query} onChange={(event) => setQuery(event.target.value)} />
      <div className="search-item-groups">
        {[...new Set(items.map((item) => item.group))].map((group) => <section key={group} aria-label={group}>
          <h3>{group}</h3>
          {items.filter((item) => item.group === group).map((item) => <button type="button" key={item.value}
            className={selected[tab] === item.value ? "is-selected" : ""} aria-pressed={selected[tab] === item.value}
            onClick={() => { if (selected[tab] !== item.value) onSelect(tab, item.value); close(true); }}>
            <span>{item.label}</span>{selected[tab] === item.value && <span aria-hidden="true">✓</span>}
          </button>)}
        </section>)}
      </div>
      {items.length === 0 && <p role="status">일치하는 항목이 없습니다.</p>}
    </div>}
  </div>;
}
