import { normalizePublicLongTermBoard } from "../adapters/publicReadModels";
import type { PublicLongTermBoard, PublicLongTermTheme } from "../types/publicLongterm";
import { formatDateTime, formatInteger } from "../utils/formatters";
import { StatusBadge } from "./StatusBadge";

function toneForThemeStatus(status: string | null | undefined): "positive" | "warning" | "danger" | "muted" | "info" {
  if (status === "score_input_ready") return "positive";
  if (status === "official_but_not_ready") return "warning";
  if (status === "watch_only") return "info";
  return "muted";
}

export function LongTermThemeSummaryList({
  board,
  contextLabel,
  themeHrefBuilder,
  limit = 10,
}: {
  board: Partial<PublicLongTermBoard> | null | undefined;
  contextLabel: string;
  themeHrefBuilder?: (theme: PublicLongTermTheme) => string;
  limit?: number;
}) {
  const normalizedBoard = normalizePublicLongTermBoard(board);
  const visibleThemes = [...(normalizedBoard.themes || [])]
    .sort((left, right) => {
      const leftCount = left.candidate_count ?? Number.NEGATIVE_INFINITY;
      const rightCount = right.candidate_count ?? Number.NEGATIVE_INFINITY;
      return rightCount - leftCount;
    })
    .slice(0, Math.max(1, limit));

  return (
    <section className="shared-preview-block">
      <div className="shared-preview-header">
        <StatusBadge tone="info">{contextLabel}</StatusBadge>
        <span>{`Preview ${formatInteger(visibleThemes.length)}`}</span>
        <span>{`Total ${formatInteger(normalizedBoard.themes?.length ?? 0)}`}</span>
      </div>
      <div className="stack-list">
        {visibleThemes.map((theme) => (
          <div key={theme.theme_id} className="shared-preview-card">
            <div>
              {themeHrefBuilder ? (
                <a href={themeHrefBuilder(theme)}>
                  <strong>{theme.theme_name || theme.theme_id}</strong>
                </a>
              ) : (
                <strong>{theme.theme_name || theme.theme_id}</strong>
              )}
              <p>{theme.theme_id}</p>
              <div className="shared-inline-meta">
                {theme.status ? <StatusBadge tone={toneForThemeStatus(theme.status)}>{theme.status}</StatusBadge> : null}
                {theme.watch_only ? <span>watch-only</span> : null}
                {theme.last_updated_at ? <span>{formatDateTime(theme.last_updated_at)}</span> : null}
              </div>
              {theme.reason ? <p>{theme.reason}</p> : null}
            </div>
            <div className="shared-preview-score">
              <span>{`Candidates ${formatInteger(theme.candidate_count ?? 0)}`}</span>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
