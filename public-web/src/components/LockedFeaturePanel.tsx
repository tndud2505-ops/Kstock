export function LockedFeaturePanel({
  title,
  description,
  features,
}: {
  title: string;
  description: string;
  features: string[];
}) {
  return (
    <section className="locked-feature-panel">
      <div className="locked-feature-copy">
        <p className="eyebrow">Locked in preview</p>
        <h3>{title}</h3>
        <p>{description}</p>
      </div>
      <ul className="muted-list">
        {features.map((feature) => (
          <li key={feature}>{feature}</li>
        ))}
      </ul>
    </section>
  );
}
