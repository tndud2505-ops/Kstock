export function ContactPage() {
  return (
    <div className="page-grid">
      <section className="page-intro">
        <div>
          <p className="eyebrow">Contact</p>
          <h2>Reach the KIWOM Signals operator</h2>
          <p className="page-copy">
            For product access, data correction requests, policy questions, or public-site feedback, contact the operator by email. Do not send brokerage credentials or account documents.
          </p>
        </div>
        <div className="contact-panel">
          <span>Email</span>
          <a href="mailto:support@allrightsoftware.com">support@allrightsoftware.com</a>
        </div>
      </section>

      <section className="page-split-grid">
        <section className="info-band">
          <p className="eyebrow">Good topics</p>
          <h3>Product and data feedback</h3>
          <p>Use email for Pro access questions, broken page reports, stale public data, or requests to clarify scanner and long-term research fields.</p>
        </section>
        <section className="info-band">
          <p className="eyebrow">Do not send</p>
          <h3>Private trading information</h3>
          <p>Do not send account numbers, passwords, broker login details, order instructions, or personal financial documents through this contact channel.</p>
        </section>
      </section>
    </div>
  );
}
