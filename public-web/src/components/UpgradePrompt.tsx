import { Link } from "react-router-dom";

export function UpgradePrompt({
  title,
  description,
  bullets,
  compact = false,
}: {
  title: string;
  description: string;
  bullets: string[];
  compact?: boolean;
}) {
  return (
    <section className={`upgrade-prompt${compact ? " is-compact" : ""}`}>
      <div className="upgrade-copy">
        <p className="eyebrow">Pro access</p>
        <h3>{title}</h3>
        <p>{description}</p>
      </div>
      <div className="upgrade-actions">
        <ul className="feature-checklist">
          {bullets.map((bullet) => (
            <li key={bullet}>{bullet}</li>
          ))}
        </ul>
        <div className="upgrade-links">
          <Link className="primary-link-button" to="/pricing">
            Upgrade
          </Link>
          <Link className="secondary-link-button" to="/pricing">
            Compare plans
          </Link>
        </div>
      </div>
    </section>
  );
}
