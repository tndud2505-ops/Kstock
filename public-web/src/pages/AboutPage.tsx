import { Link } from "react-router-dom";

export function AboutPage() {
  return (
    <div className="page-grid">
      <section className="page-intro">
        <div>
          <p className="eyebrow">About</p>
          <h2>A public research surface for Korean-stock screening</h2>
          <p className="page-copy">
            KIWOM Signals is the public, read-only layer of a larger local research project. The public site focuses on scanner scores, long-term research queues, and transparent methodology.
          </p>
        </div>
        <div className="hero-stats" aria-label="About summary">
          <div>
            <span>Universe</span>
            <strong>2,000+</strong>
          </div>
          <div>
            <span>Product</span>
            <strong>Read-only</strong>
          </div>
          <div>
            <span>Pages</span>
            <strong>Static</strong>
          </div>
          <div>
            <span>API</span>
            <strong>Public</strong>
          </div>
        </div>
      </section>

      <section className="page-split-grid">
        <section className="info-band">
          <p className="eyebrow">What it does</p>
          <h3>Ranks research candidates</h3>
          <p>The site helps visitors inspect ranked symbols, compare long-term themes, and open chart-backed stock detail pages.</p>
        </section>
        <section className="info-band">
          <p className="eyebrow">What it avoids</p>
          <h3>No operator controls</h3>
          <p>Private account, order, broker-session, and automation functions remain outside the public website and are not linked from this product.</p>
        </section>
      </section>

      <section className="info-band">
        <p className="eyebrow">Contact</p>
        <h3>Questions, corrections, and access requests</h3>
        <p>Use the contact page for product questions, data correction requests, and Pro access discussions.</p>
        <Link className="secondary-link-button inline-action" to="/contact">
          Contact KIWOM Signals
        </Link>
      </section>
    </div>
  );
}
