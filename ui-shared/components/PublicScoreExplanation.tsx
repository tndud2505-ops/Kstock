import type { ScoreExplanationRow } from "../utils/publicScoreExplanation";

export function ScoreExplanationRows({ rows }: { rows: ScoreExplanationRow[] }) {
  return <dl>{rows.map(row => <div key={row.label}><dt>{row.label}</dt><dd>{row.value}</dd></div>)}</dl>;
}

export function PublicScoreExplanation({ title, rows, detail }: { title: string; rows: ScoreExplanationRow[]; detail?: string }) {
  return <details className="public-score-explanation"><summary>{title}</summary>
    <ScoreExplanationRows rows={rows} />
    {detail && <details><summary>계산 기준</summary><p>{detail}</p></details>}
  </details>;
}
