export function PreviewLimitBanner({
  visibleCount,
  totalCount,
  label,
}: {
  visibleCount: number;
  totalCount: number;
  label: string;
}) {
  const hiddenCount = Math.max(totalCount - visibleCount, 0);

  if (hiddenCount <= 0) {
    return null;
  }

  return (
    <section className="preview-limit-banner">
      <div>
        <strong>{label}</strong>
        <p>{`Free preview shows ${visibleCount} of ${totalCount}. Upgrade unlocks the remaining ${hiddenCount}.`}</p>
      </div>
      <span className="preview-limit-pill">{`${hiddenCount} locked`}</span>
    </section>
  );
}
