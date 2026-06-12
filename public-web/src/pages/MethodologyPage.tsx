import { Link } from "react-router-dom";

const METHOD_STEPS = [
  {
    title: "Collect",
    copy: "Public snapshots are prepared from cached scanner and long-term research outputs so the web app can render quickly on Cloudflare Pages.",
  },
  {
    title: "Score",
    copy: "Scores combine signal state, rank context, freshness, and research evidence into a review priority. They are not personalized advice.",
  },
  {
    title: "Compare",
    copy: "Tables, charts, industry groups, and theme summaries help users compare candidates before doing their own review.",
  },
  {
    title: "Separate",
    copy: "The public product stays disconnected from account, order, broker-session, and private automation functions.",
  },
];

export function MethodologyPage() {
  return (
    <div className="page-grid">
      <section className="page-intro">
        <div>
          <p className="eyebrow">Methodology</p>
          <h2>How KIWOM Signals presents scores without turning them into execution instructions</h2>
          <p className="page-copy">
            The public methodology is intentionally conservative: rank the research queue, expose enough context to challenge the score, and keep execution outside the public service.
          </p>
        </div>
        <div className="trust-note">
          <strong>Not financial advice</strong>
          <span>Scores are informational research signals for self-directed review.</span>
        </div>
      </section>

      <section className="process-strip" aria-label="Methodology steps">
        {METHOD_STEPS.map((step, index) => (
          <article key={step.title} className="process-step">
            <span>{String(index + 1).padStart(2, "0")}</span>
            <h3>{step.title}</h3>
            <p>{step.copy}</p>
          </article>
        ))}
      </section>

      <section className="page-split-grid">
        <section className="info-band">
          <p className="eyebrow">Scanner</p>
          <h3>Recommendation search is a ranking tool</h3>
          <p>The scanner makes many symbols easier to review by showing score, state, trend, and reason fields in one place. It does not submit brokerage instructions or promise outcomes.</p>
        </section>
        <section className="info-band">
          <p className="eyebrow">Long-term</p>
          <h3>Long-term analysis is a research queue</h3>
          <p>The long-term analyzer groups candidates by industry and theme so users can compare context, evidence, and coverage before making their own decisions.</p>
        </section>
      </section>

      <section className="info-band">
        <p className="eyebrow">Upgrade boundary</p>
        <h3>Paid access adds depth, not trading authority</h3>
        <p>Pro access is planned for fuller board depth, richer filters, and expanded research context. It does not add account login, broker order routing, or automated trading from the public site.</p>
        <Link className="secondary-link-button inline-action" to="/pricing">
          Compare plans
        </Link>
      </section>
    </div>
  );
}
