import { PRICING_PLANS } from "../config/monetization";

export function PricingPage() {
  return (
    <div className="page-grid">
      <section className="page-intro">
        <div>
          <p className="eyebrow">Pricing</p>
          <h2>Start free, unlock deeper research when the workflow clicks</h2>
          <p className="page-copy">The public product stays read-only. Free keeps the preview useful, and Pro is for fuller board depth, filtering, and longer-form review flow.</p>
        </div>
        <div className="hero-stats" aria-label="Pricing summary">
          <div>
            <span>Products</span>
            <strong>2</strong>
          </div>
          <div>
            <span>Free plan</span>
            <strong>Preview</strong>
          </div>
          <div>
            <span>Pro plan</span>
            <strong>Full depth</strong>
          </div>
          <div>
            <span>Boundary</span>
            <strong>Read-only</strong>
          </div>
        </div>
      </section>

      <section className="pricing-grid">
        {PRICING_PLANS.map((plan) => (
          <article key={plan.name} className={`pricing-card${plan.name === "Pro" ? " is-featured" : ""}`}>
            <div className="pricing-card-copy">
              <p className="eyebrow">{plan.name === "Pro" ? "Most complete" : "Entry access"}</p>
              <h3>{plan.name}</h3>
              <div className="price-line">
                <strong>{plan.price}</strong>
                <span>{plan.cadence}</span>
              </div>
              <p>{plan.description}</p>
            </div>
            <ul className="feature-checklist">
              {plan.features.map((feature) => (
                <li key={feature}>{feature}</li>
              ))}
            </ul>
          </article>
        ))}
      </section>

      <section className="page-split-grid">
        <section className="info-band">
          <p className="eyebrow">What stays public</p>
          <h3>Useful preview first</h3>
          <p>The scanner, long-term board preview, and stock detail pages remain visible so visitors can inspect the product before deciding to pay.</p>
        </section>
        <section className="info-band">
          <p className="eyebrow">What never appears here</p>
          <h3>No trading controls</h3>
          <p>This site does not expose account data, broker controls, order buttons, or private automation actions. It stays on the research side of the boundary.</p>
        </section>
      </section>
    </div>
  );
}
