import { Link } from "react-router-dom";
import { RESEARCH_POSTS } from "../content/researchPosts";

export function InsightsPage() {
  return (
    <div className="page-grid">
      <section className="page-intro">
        <div>
          <p className="eyebrow">Insights board</p>
          <h2>Research notes for the scanner and long-term analyzer</h2>
          <p className="page-copy">
            A public, read-only board for product notes, score interpretation, and research process updates. It is operator-published editorial content, not a trading room or visitor-submission forum.
          </p>
        </div>
        <div className="hero-stats" aria-label="Insights summary">
          <div>
            <span>Posts</span>
            <strong>{RESEARCH_POSTS.length}</strong>
          </div>
          <div>
            <span>Focus</span>
            <strong>Research</strong>
          </div>
          <div>
            <span>Access</span>
            <strong>Public</strong>
          </div>
          <div>
            <span>Trading</span>
            <strong>None</strong>
          </div>
        </div>
      </section>

      <section className="article-list" aria-label="Research posts">
        {RESEARCH_POSTS.map((post) => (
          <article className="article-row" key={post.slug}>
            <div>
              <p className="eyebrow">{post.label}</p>
              <h3>{post.title}</h3>
              <p>{post.summary}</p>
              <div className="article-meta">
                <span>Updated {post.updatedAt}</span>
                <span>{post.readTime}</span>
              </div>
              <Link className="secondary-link-button inline-action" to={`/insights/${post.slug}`}>
                Read research note
              </Link>
            </div>
            <ul className="muted-list">
              {post.sections.map((section) => (
                <li key={section}>{section}</li>
              ))}
            </ul>
          </article>
        ))}
      </section>

      <section className="page-split-grid">
        <section className="info-band">
          <p className="eyebrow">Method</p>
          <h3>Scores need context</h3>
          <p>Use the board with methodology notes, chart checks, and evidence quality. A high score alone is not a complete decision.</p>
          <Link className="secondary-link-button inline-action" to="/methodology">
            Read methodology
          </Link>
        </section>
        <section className="info-band">
          <p className="eyebrow">Boundary</p>
          <h3>Research only</h3>
          <p>Public pages show scanner and research information only. They do not expose account data, orders, broker sessions, or private automation controls.</p>
          <Link className="secondary-link-button inline-action" to="/disclaimer">
            View disclaimer
          </Link>
        </section>
      </section>
    </div>
  );
}
