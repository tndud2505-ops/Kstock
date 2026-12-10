import { useEffect, useRef } from "react";

const KEY = "kstock:scanner-return-position:v1";
const PANELS = "details.scanner-advanced-panel";
/** Local navigation convenience only. The URL remains the filter source of truth. */
export function useScannerReturnPosition(url: string, ready: boolean) {
  const restored = useRef("");
  useEffect(() => {
    const save = () => {
      const table = document.querySelector<HTMLElement>(".scanner-data-table-shell");
      try { sessionStorage.setItem(KEY, JSON.stringify({ url, top: window.scrollY, left: window.scrollX,
        tableTop: table?.scrollTop || 0, tableLeft: table?.scrollLeft || 0, tableViewportTop: table?.getBoundingClientRect().top,
        panels: [...document.querySelectorAll<HTMLDetailsElement>(PANELS)].map((panel) => panel.open),
        chartTab: document.querySelector('[role="tablist"][aria-label="차트 분석 범주"] [aria-selected="true"]')?.id,
        chartFamily: document.querySelector('.classic-pattern-panel [aria-label="차트 패턴 종류"] > button[aria-pressed="true"]')?.getAttribute("aria-label"),
      })); } catch { /* private mode / quota */ }
    };
    const onClick = (event: MouseEvent) => {
      const target = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>('a[href^="/stocks/"]') : null;
      if (target) save();
    };
    document.addEventListener("click", onClick, true);
    window.addEventListener("pagehide", save);
    return () => { document.removeEventListener("click", onClick, true); window.removeEventListener("pagehide", save); };
  }, [url]);
  useEffect(() => {
    if (!ready || restored.current === url) return;
    let saved: { url?: string; top?: number; left?: number; tableTop?: number; tableLeft?: number; tableViewportTop?: number;
      panels?: boolean[]; chartTab?: string; chartFamily?: string };
    try { saved = JSON.parse(sessionStorage.getItem(KEY) || "null"); } catch { return; }
    if (!saved || saved.url !== url) return;
    const finite = (value: unknown) => typeof value === "number" && Number.isFinite(value) ? Math.max(0, value) : 0;
    document.querySelectorAll<HTMLDetailsElement>(PANELS).forEach((panel, index) => {
      if (typeof saved.panels?.[index] === "boolean") panel.open = saved.panels[index];
    });
    const tab = document.querySelector<HTMLButtonElement>(`.classic-pattern-panel [role="tab"][id="${["chart-analysis-tab-patterns", "chart-analysis-tab-facts", "chart-analysis-tab-setups"].includes(saved.chartTab || "") ? saved.chartTab : ""}"]`);
    tab?.click();
    let secondFrame = 0;
    const frame = requestAnimationFrame(() => {
      // These buttons browse explanations only; neither changes search filters.
      [...document.querySelectorAll<HTMLButtonElement>('.classic-pattern-panel [aria-label="차트 패턴 종류"] > button')]
        .find((button) => button.getAttribute("aria-label") === saved.chartFamily)?.click();
      secondFrame = requestAnimationFrame(() => {
      const table = document.querySelector<HTMLElement>(".scanner-data-table-shell");
      if (table) { table.scrollTop = finite(saved.tableTop); table.scrollLeft = finite(saved.tableLeft); }
      const target = table && typeof saved.tableViewportTop === "number" && Number.isFinite(saved.tableViewportTop)
        ? window.scrollY + table.getBoundingClientRect().top - saved.tableViewportTop : finite(saved.top);
      window.scrollTo(finite(saved.left), Math.max(0, target));
      restored.current = url;
      });
    });
    return () => { cancelAnimationFrame(frame); cancelAnimationFrame(secondFrame); };
  }, [url, ready]);
}
