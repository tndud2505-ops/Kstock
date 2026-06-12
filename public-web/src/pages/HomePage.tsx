import { Link } from "react-router-dom";

type ToolItem = {
  title: string;
  subtitle: string;
  route: string;
  tag: string;
  icon: string;
  status?: "ready" | "preview" | "soon";
};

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
    title: "Account workspace",
    subtitle: "Saved public views and login-based preferences are planned later.",
    route: "/pricing",
    tag: "Planned",
    icon: "AC",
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
    <Link className={`tool-launcher-item${tool.status === "soon" ? " is-muted" : ""}`} to={tool.route}>
      <span className="tool-launcher-icon" aria-hidden="true">
        {tool.icon}
      </span>
      <strong>{tool.title}</strong>
    </Link>
  );
}

export function HomePage() {
  return (
    <div className="home-page">
      <section className="home-hero" aria-label="Public product overview">
        <div>
          <p className="eyebrow">Public stock research tools</p>
          <h2>Find candidates first, then review the score before paying for depth.</h2>
          <p className="page-copy">
            A read-only stock discovery site for scanner scores, long-term research queues, and symbol review. No account,
            broker, order, or autotrade controls are exposed here.
          </p>
          <div className="home-hero-actions">
            <Link className="primary-link-button" to="/scanner">
              Open scanner
            </Link>
            <Link className="secondary-link-button" to="/longterm">
              Long-term board
            </Link>
          </div>
        </div>
        <aside className="home-tool-launcher" aria-label="Stock discovery tools">
          <div className="tool-launcher-header">
            <div>
              <p className="eyebrow">Stock discovery tools</p>
              <strong>Choose a public tool</strong>
            </div>
            <Link to="/pricing">Login later</Link>
          </div>
          <div className="tool-launcher-block">
            <span>Most used Top3</span>
            <div className="tool-launcher-grid is-top">
              {TOP_TOOLS.map((tool) => (
                <ToolLauncherItem key={`top-${tool.title}`} tool={tool} />
              ))}
            </div>
          </div>
          <div className="tool-launcher-block">
            <span>All tools</span>
            <div className="tool-launcher-grid">
              {ALL_TOOLS.map((tool) => (
                <ToolLauncherItem key={`all-${tool.title}-${tool.tag}`} tool={tool} />
              ))}
            </div>
          </div>
        </aside>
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
