import { useMemo, useState, type CSSProperties } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { fetchScannerSnapshot } from "../api/signalsApi";
import { RESEARCH_POSTS } from "../content/researchPosts";
import type { PublicSignalRow } from "@shared/types/publicSignals";
import { formatDateTime, formatInteger, formatNumber } from "@shared/utils/formatters";

type ToolItem = {
  title: string;
  subtitle: string;
  route: string;
  tag: string;
  icon: string;
  status?: "ready" | "preview" | "soon";
};
type PulseMode = "score" | "gap";

const TOP_TOOLS: ToolItem[] = [
  {
    title: "Recommendation scanner",
    subtitle: "Ranked symbols, quick filters, group pulse, and setup pulse.",
    route: "/scanner",
    tag: "Top tool",
    icon: "RS",
    status: "ready",
  },
  {
    title: "Long-term analyzer",
    subtitle: "Research queue, theme map, industry focus, and evidence review.",
    route: "/longterm",
    tag: "Research",
    icon: "LT",
    status: "ready",
  },
  {
    title: "Stock detail review",
    subtitle: "Chart zoom, peer context, public reasons, and long-term links.",
    route: "/stocks/073110",
    tag: "Symbol",
    icon: "SD",
    status: "preview",
  },
];

const ALL_TOOLS: ToolItem[] = [
  ...TOP_TOOLS,
  {
    title: "Research insights",
    subtitle: "Public articles explaining scores, long-term review, and boundaries.",
    route: "/insights",
    tag: "Reading",
    icon: "IN",
    status: "ready",
  },
  {
    title: "Methodology",
    subtitle: "How the public score and review workflow are framed.",
    route: "/methodology",
    tag: "Trust",
    icon: "MT",
    status: "ready",
  },
  {
    title: "Pro depth",
    subtitle: "Free preview now, deeper board depth when the workflow fits.",
    route: "/pricing",
    tag: "Upgrade",
    icon: "PR",
    status: "preview",
  },
  {
    title: "Saved views",
    subtitle: "Public watch views and preference presets are planned later.",
    route: "/pricing",
    tag: "Planned",
    icon: "SV",
    status: "soon",
  },
  {
    title: "API-backed freshness",
    subtitle: "Cloudflare Pages reads cached public data or the read-only API.",
    route: "/about",
    tag: "Status",
    icon: "API",
    status: "ready",
  },
];
const HOME_RESEARCH_POSTS = RESEARCH_POSTS.slice(0, 3);

function statusLabel(status: ToolItem["status"]) {
  if (status === "soon") return "Coming soon";
  if (status === "preview") return "Preview";
  return "Ready";
}

function ToolCard({ tool, compact = false }: { tool: ToolItem; compact?: boolean }) {
  return (
    <Link className={`tool-card${compact ? " is-compact" : ""}${tool.status === "soon" ? " is-muted" : ""}`} to={tool.route}>
      <span className="tool-card-badge">{tool.tag}</span>
      <strong>{tool.title}</strong>
      <p>{tool.subtitle}</p>
      <span className="tool-card-status">{statusLabel(tool.status)}</span>
    </Link>
  );
}

function ToolLauncherItem({ tool }: { tool: ToolItem }) {
  return (
    <Link
      aria-label={`${tool.title} - ${statusLabel(tool.status)}`}
      className={`tool-launcher-item is-${tool.status ?? "ready"}`}
      title={tool.subtitle}
      to={tool.route}
    >
      <span className="tool-launcher-icon" aria-hidden="true">
        {tool.icon}
      </span>
      <strong>{tool.title}</strong>
      <small>{statusLabel(tool.status)}</small>
    </Link>
  );
}

function sortPulseRows(rows: PublicSignalRow[], mode: PulseMode = "score") {
  return [...rows].sort((left, right) => {
    if (mode === "gap") {
      const gapDelta = (right.gap20 ?? Number.NEGATIVE_INFINITY) - (left.gap20 ?? Number.NEGATIVE_INFINITY);
      if (gapDelta !== 0) return gapDelta;
    }
    const scoreDelta = (right.total_score ?? Number.NEGATIVE_INFINITY) - (left.total_score ?? Number.NEGATIVE_INFINITY);
    if (scoreDelta !== 0) return scoreDelta;
    const rsDelta = (right.rs_score ?? Number.NEGATIVE_INFINITY) - (left.rs_score ?? Number.NEGATIVE_INFINITY);
    if (rsDelta !== 0) return rsDelta;
    return left.code.localeCompare(right.code);
  });
}

function averageScore(rows: PublicSignalRow[]) {
  const validScores = rows.map((row) => row.total_score).filter((value): value is number => value !== null && value !== undefined);
  if (!validScores.length) return null;
  const total = validScores.reduce((sum, value) => sum + value, 0);
  return total / validScores.length;
}

function formatSignedPercent(value?: number | null) {
  if (value === null || value === undefined || Number.isNaN(value)) return "--";
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${formatNumber(value, 1)}%`;
}

function signalStateLabel(value?: string | null) {
  if (value === "BULLISH_CANDIDATE") return "Bullish";
  if (value === "BEARISH_WATCH") return "Watch";
  if (value === "BREAKDOWN") return "Breakdown";
  if (value === "NEUTRAL") return "Neutral";
  return value || "Signal";
}

function pulseToneClass(row: PublicSignalRow) {
  if ((row.gap20 ?? 0) > 0) return " is-positive";
  if ((row.gap20 ?? 0) < 0) return " is-negative";
  return "";
}

function pulseMeterStyle(row: PublicSignalRow): CSSProperties {
  const score = row.total_score ?? 0;
  const scoreWidth = Math.max(0, Math.min(100, score));
  return { "--score-width": `${scoreWidth}%` } as CSSProperties;
}

function scoreSparklinePoints(rows: PublicSignalRow[]) {
  const scores = rows
    .slice(0, 7)
    .map((row) => row.total_score)
    .filter((value): value is number => value !== null && value !== undefined && !Number.isNaN(value));
  if (scores.length < 2) return "";
  const min = Math.min(...scores);
  const max = Math.max(...scores);
  const range = max - min || 1;
  return scores
    .map((score, index) => {
      const x = (index / Math.max(1, scores.length - 1)) * 100;
      const y = 34 - ((score - min) / range) * 28;
      return `${formatNumber(x, 1)},${formatNumber(y, 1)}`;
    })
    .join(" ");
}

export function HomePage() {
  const [pulseMode, setPulseMode] = useState<PulseMode>("score");
  const scannerQuery = useQuery({
    queryKey: ["public", "home", "scanner-pulse"],
    queryFn: fetchScannerSnapshot,
  });
  const pulseRows = useMemo(() => sortPulseRows(scannerQuery.data?.rows ?? [], pulseMode).slice(0, 8), [pulseMode, scannerQuery.data?.rows]);
  const snapshot = scannerQuery.data?.snapshot ?? null;
  const bullishCount = snapshot?.signal_counts?.BULLISH_CANDIDATE ?? null;
  const bearishCount = snapshot?.signal_counts?.BEARISH_WATCH ?? null;
  const topAverageScore = useMemo(() => averageScore(pulseRows.slice(0, 5)), [pulseRows]);
  const sparklinePoints = useMemo(() => scoreSparklinePoints(pulseRows), [pulseRows]);
  const updatedAt = snapshot?.snapshot_updated_at ?? snapshot?.scanned_at ?? null;

  return (
    <div className="home-page">
      <section className="home-hero" aria-label="Public product overview">
        <div>
          <p className="eyebrow">Public stock research tools</p>
          <h2>Scan stocks before paying for depth.</h2>
          <p className="page-copy">
            Compare public scores, long-term queues, and charts. Research only: no account, order, or autotrade controls.
          </p>
          <div className="home-live-strip" aria-label="Live scanner overview">
            <div>
              <span>Scanned</span>
              <strong>{formatInteger(snapshot?.total_scanned ?? scannerQuery.data?.rows?.length ?? null)}</strong>
            </div>
            <div>
              <span>Bullish</span>
              <strong>{formatInteger(bullishCount)}</strong>
            </div>
            <div>
              <span>Bearish watch</span>
              <strong>{formatInteger(bearishCount)}</strong>
            </div>
            <div>
              <span>Top avg score</span>
              <strong>{formatNumber(topAverageScore, 1)}</strong>
            </div>
            <div>
              <span>Updated</span>
              <strong>{formatDateTime(updatedAt)}</strong>
            </div>
          </div>
          {sparklinePoints ? (
            <div className="home-score-sparkline" aria-label="Top public score curve">
              <div>
                <span>Top score curve</span>
                <strong>Score-only scanner shape</strong>
              </div>
              <svg viewBox="0 0 100 40" role="img" aria-label="Top scanner scores by rank">
                <polyline points={sparklinePoints} />
              </svg>
            </div>
          ) : null}
          <div className="home-hero-actions">
            <Link className="primary-link-button" to="/scanner">
              Open scanner
            </Link>
            <Link className="secondary-link-button" to="/longterm">
              Long-term board
            </Link>
          </div>
          <div className="home-hero-pulse" aria-label="Public scanner pulse">
            <div className="home-hero-pulse-header">
              <div>
                <span>Public pulse</span>
                <div className="home-pulse-tabs" aria-label="Public pulse sort">
                  <button className={pulseMode === "score" ? "is-active" : ""} onClick={() => setPulseMode("score")} type="button">
                    Score rank
                  </button>
                  <button className={pulseMode === "gap" ? "is-active" : ""} onClick={() => setPulseMode("gap")} type="button">
                    Gap20
                  </button>
                </div>
              </div>
              <Link to="/scanner">Full scanner</Link>
            </div>
            <div className="home-pulse-track">
              {pulseRows.length ? (
                pulseRows.slice(0, 5).map((row, index) => (
                  <Link className={`home-pulse-item${pulseToneClass(row)}`} key={row.code} to={`/stocks/${row.code}`}>
                    <span className="home-pulse-rank">{`#${index + 1}`}</span>
                    <span className="home-pulse-avatar" aria-hidden="true">
                      {(row.name || row.code).slice(0, 2)}
                    </span>
                    <strong>{row.name || row.code}</strong>
                    <span className="home-pulse-code">{row.code}</span>
                    <span className="home-pulse-move">{`Gap20 ${formatSignedPercent(row.gap20)}`}</span>
                    <span className="home-pulse-scores">
                      <span>{`Score ${formatNumber(row.total_score, 1)}`}</span>
                      <span>{`RS ${formatNumber(row.rs_score, 1)}`}</span>
                    </span>
                    <span className="home-pulse-meter" style={pulseMeterStyle(row)} aria-hidden="true">
                      <span />
                    </span>
                    <small>{signalStateLabel(row.signal_state)}</small>
                  </Link>
                ))
              ) : (
                <div className="home-pulse-empty">
                  <strong>Scanner pulse loading</strong>
                  <span>{scannerQuery.isError ? "Public preview is retrying." : "Open the scanner for the latest public preview."}</span>
                </div>
              )}
            </div>
          </div>
        </div>
        <aside className="home-tool-launcher" aria-label="Stock discovery tools">
          <div className="tool-launcher-header">
            <span className="tool-launcher-mark" aria-hidden="true">
              RS
            </span>
            <div>
              <p className="eyebrow">Stock discovery tools</p>
              <strong>Public discovery tools</strong>
            </div>
            <Link aria-label="Open public scanner search" className="tool-launcher-search" to="/scanner">
              Search
            </Link>
          </div>
          <div className="tool-launcher-block">
            <span className="tool-launcher-section-label">Most used Top3</span>
            <div className="tool-launcher-grid is-top">
              {TOP_TOOLS.map((tool) => (
                <ToolLauncherItem key={`top-${tool.title}`} tool={tool} />
              ))}
            </div>
          </div>
          <div className="tool-launcher-block">
            <span className="tool-launcher-section-label">All tools</span>
            <div className="tool-launcher-grid">
              {ALL_TOOLS.map((tool) => (
                <ToolLauncherItem key={`all-${tool.title}-${tool.tag}`} tool={tool} />
              ))}
            </div>
          </div>
        </aside>
      </section>

      <section className="home-research-notes" aria-label="Research notes">
        <div className="section-heading-row">
          <div>
            <p className="eyebrow">Research notes</p>
            <h3>What to read before using the score</h3>
          </div>
          <Link to="/insights">All insights</Link>
        </div>
        <div className="home-note-list">
          {HOME_RESEARCH_POSTS.map((post) => (
            <Link className="home-note-row" key={post.slug} to={`/insights/${post.slug}`}>
              <span>{post.label}</span>
              <strong>{post.title}</strong>
              <small>{`${post.updatedAt} | ${post.readTime}`}</small>
            </Link>
          ))}
        </div>
      </section>

      <section className="home-tool-section" aria-label="Most used tools">
        <div className="section-heading-row">
          <div>
            <p className="eyebrow">Most used tools</p>
            <h3>Top 3 public workflows</h3>
          </div>
          <Link to="/pricing">Unlock deeper views</Link>
        </div>
        <div className="top-tool-grid">
          {TOP_TOOLS.map((tool) => (
            <ToolCard key={tool.title} tool={tool} />
          ))}
        </div>
      </section>

      <section className="home-tool-section" aria-label="All public tools">
        <div className="section-heading-row">
          <div>
            <p className="eyebrow">All tools</p>
            <h3>Choose the next review path</h3>
          </div>
          <Link to="/insights">Read score guides</Link>
        </div>
        <div className="all-tool-grid">
          {ALL_TOOLS.map((tool) => (
            <ToolCard key={`${tool.title}-${tool.tag}`} tool={tool} compact />
          ))}
        </div>
      </section>

      <section className="home-boundary-strip" aria-label="Read-only boundary">
        <div>
          <span>Public site boundary</span>
          <strong>Research and scoring only</strong>
        </div>
        <p>Every tool on this Pages site is for review. Trading, account data, gateway control, and automation stay off the public web.</p>
        <Link to="/disclaimer">Read disclaimer</Link>
      </section>
    </div>
  );
}
