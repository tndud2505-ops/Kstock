import { Link, Navigate, useParams } from "react-router-dom";
import { RESEARCH_POSTS } from "../content/researchPosts";

export function InsightPostPage() {
  const { slug } = useParams();
  const post = RESEARCH_POSTS.find((item) => item.slug === slug);

  if (!post) {
    return <Navigate to="/insights" replace />;
  }

  return (
    <article className="article-detail">
      <nav className="breadcrumb" aria-label="Breadcrumb">
        <Link to="/insights">Insights</Link>
        <span>{post.label}</span>
      </nav>

      <header className="article-detail-header">
        <p className="eyebrow">{post.label}</p>
        <h2>{post.title}</h2>
        <p>{post.summary}</p>
        <div className="article-meta">
          <span>Updated {post.updatedAt}</span>
          <span>{post.readTime}</span>
          <span>Research only</span>
        </div>
      </header>

      <section className="article-body" aria-label="Research note">
        {post.body.map((paragraph) => (
          <p key={paragraph}>{paragraph}</p>
        ))}
      </section>

      <section className="page-split-grid">
        <section className="info-band">
          <p className="eyebrow">Review checklist</p>
          <h3>Before relying on this note</h3>
          <ul className="muted-list">
            {post.reviewChecklist.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </section>
        <section className="info-band">
          <p className="eyebrow">Related public routes</p>
          <h3>Continue the research path</h3>
          <div className="related-link-stack">
            {post.relatedRoutes.map((route) => (
              <Link className="secondary-link-button" key={route.path} to={route.path}>
                {route.label}
              </Link>
            ))}
          </div>
        </section>
      </section>

      <section className="trust-note">
        <strong>Research only</strong>
        <span>This article is informational content for self-directed review. It does not submit brokerage instructions, connect accounts, or provide personalized financial advice.</span>
      </section>
    </article>
  );
}
