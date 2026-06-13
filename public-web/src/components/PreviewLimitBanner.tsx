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
        <p>{`${totalCount}개 중 ${visibleCount}개가 표시됩니다. 나머지 ${hiddenCount}개는 Pro에서 이어서 볼 수 있습니다.`}</p>
      </div>
      <span className="preview-limit-pill">{`${hiddenCount}개 더보기`}</span>
    </section>
  );
}
