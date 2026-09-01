import { normalizePublicStockDetail } from "@shared/adapters/publicReadModels";
import type { PublicStockEventItem } from "@shared/types/publicStocks";
import { labelForEventSignalLevel, toneForEventSignalLevel } from "@shared/utils/eventSignals";
import { formatInteger } from "@shared/utils/formatters";
import { StatusBadge } from "@shared/components/StatusBadge";

const GENERIC_EVENT_TEXT = new Set([
  "event",
  "이벤트",
  "일반 이벤트",
  "일반적인 이벤트",
  "관련 이벤트 확인. 추가 확인 필요.",
  "없음",
  "-",
]);

type StockDetailInput = Parameters<typeof normalizePublicStockDetail>[0];

function toneForEventDirection(direction: string | null | undefined): "positive" | "warning" | "muted" {
  if (direction === "positive") return "positive";
  if (direction === "negative") return "warning";
  return "muted";
}

function labelForEventDirection(direction: string | null | undefined) {
  if (direction === "positive") return "호재";
  if (direction === "negative") return "리스크";
  return "중립";
}

function labelForEventSource(source: string | null | undefined) {
  if (source === "disclosure") return "공시";
  if (source === "news") return "뉴스";
  return null;
}

function formatEventTimestamp(value: string | null | undefined) {
  if (!value) return null;
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("ko-KR");
}

function meaningfulEventText(value: string | null | undefined) {
  const text = String(value || "").trim();
  if (!text || text === "--" || text.includes("�")) return null;
  if (text.length >= 4 && text.split("?").length - 1 >= Math.max(2, Math.floor(text.length / 4))) return null;
  return GENERIC_EVENT_TEXT.has(text.toLowerCase()) ? null : text;
}

function eventHeadline(item: PublicStockEventItem) {
  return meaningfulEventText(item.title) || meaningfulEventText(item.summary);
}

function eventViewModel(detailData: StockDetailInput) {
  const detail = normalizePublicStockDetail(detailData);
  const payload = detail?.event_payload || null;
  const groups = [
    { key: "direct", label: "직접 이벤트", items: payload?.direct_events || [] },
    { key: "sector", label: "섹터 이벤트", items: payload?.sector_events || [] },
    { key: "macro", label: "거시 이벤트", items: payload?.macro_events || [] },
  ].map((group) => ({ ...group, items: group.items.filter((item) => eventHeadline(item)) }));
  const summary = meaningfulEventText(detail?.last_event_summary);
  const catalysts = (detail?.top_catalysts || []).map(meaningfulEventText).filter((item): item is string => Boolean(item));
  const risks = (detail?.top_risks || []).map(meaningfulEventText).filter((item): item is string => Boolean(item));
  const count = groups.reduce((total, group) => total + group.items.length, 0);
  return { detail, groups, summary, catalysts, risks, count };
}

export function hasStockEventEvidence(detailData: StockDetailInput) {
  const model = eventViewModel(detailData);
  return Boolean(model.summary || model.catalysts.length || model.risks.length || model.count);
}

function EventGroupSection({ title, items }: { title: string; items: PublicStockEventItem[] }) {
  const visibleItems = items.flatMap((item) => {
    const headline = eventHeadline(item);
    return headline ? [{ item, headline }] : [];
  });
  if (!visibleItems.length) return null;

  return (
    <section className="stock-detail-event-group">
      <div className="stock-detail-event-group-head">
        <strong>{title}</strong>
        <span>{`${formatInteger(visibleItems.length)}건`}</span>
      </div>
      <div className="stock-detail-event-list">
        {visibleItems.slice(0, 4).map(({ item, headline }, index) => {
          const summary = meaningfulEventText(item.summary);
          const source = labelForEventSource(item.source);
          const publishedAt = formatEventTimestamp(item.published_at);
          return (
            <article key={`${title}-${headline}-${index}`} className="stock-detail-event-card">
              <div className="stock-detail-event-card-head">
                {item.direction ? <StatusBadge tone={toneForEventDirection(item.direction)}>{labelForEventDirection(item.direction)}</StatusBadge> : null}
                {item.signal_level ? <StatusBadge tone={toneForEventSignalLevel(item.signal_level)}>{labelForEventSignalLevel(item.signal_level)}</StatusBadge> : null}
                {source ? <span>{source}</span> : null}
                {publishedAt ? <span>{publishedAt}</span> : null}
              </div>
              <strong>{headline}</strong>
              {summary && summary !== headline ? <p>{summary}</p> : null}
            </article>
          );
        })}
      </div>
    </section>
  );
}

export function StockEventEvidence({
  detailData,
  variant,
}: {
  detailData: StockDetailInput;
  variant: "desktop" | "mobile";
}) {
  const { detail, groups, summary, catalysts, risks, count } = eventViewModel(detailData);
  if (!detail || (!summary && !catalysts.length && !risks.length && !count)) return null;

  return (
    <section className={variant === "desktop" ? "stock-detail-event-panel" : "stock-detail-mobile-evidence-section"}>
      <div className="stock-detail-event-head">
        <div className="cell-stack">
          <strong>뉴스 / 공시 근거</strong>
          {summary ? <p>{summary}</p> : null}
        </div>
        <div className="stock-detail-event-badges">
          {detail.event_direction ? <StatusBadge tone={toneForEventDirection(detail.event_direction)}>{labelForEventDirection(detail.event_direction)}</StatusBadge> : null}
          {detail.event_signal_level ? <StatusBadge tone={toneForEventSignalLevel(detail.event_signal_level)}>{labelForEventSignalLevel(detail.event_signal_level)}</StatusBadge> : null}
          {detail.event_updated_at ? <span className="stock-detail-event-time">{formatEventTimestamp(detail.event_updated_at)}</span> : null}
          {count ? <span className="stock-detail-event-time">{`분류 ${formatInteger(count)}건`}</span> : null}
        </div>
      </div>
      {catalysts.length || risks.length ? (
        <div className="stock-detail-event-chip-groups">
          {catalysts.length ? (
            <div className="stock-detail-event-chip-group">
              <strong>상승 촉매</strong>
              <div className="stock-detail-event-chip-list">
                {catalysts.map((item) => <span key={`catalyst-${item}`} className="stock-detail-event-chip is-positive">{item}</span>)}
              </div>
            </div>
          ) : null}
          {risks.length ? (
            <div className="stock-detail-event-chip-group">
              <strong>리스크</strong>
              <div className="stock-detail-event-chip-list">
                {risks.map((item) => <span key={`risk-${item}`} className="stock-detail-event-chip is-warning">{item}</span>)}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}
      <div className="stock-detail-event-grid">
        {groups.map((group) => <EventGroupSection key={`${variant}-${group.key}`} title={group.label} items={group.items} />)}
      </div>
    </section>
  );
}
