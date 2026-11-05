import type { ReactNode } from "react";
import { PublicInfoHint } from "@shared/components/PublicInfoHint";

export function DetailHelp({ title, children }: { title: string; children: ReactNode }) {
  return <PublicInfoHint label={title} detail={<div className="detail-help-content">{children}</div>} activation="click" focusable={false}>
    <button type="button" className="detail-help-link" aria-label={`${title} 설명`} title="용어·상세 설명" data-public-info-trigger="true">
      <svg width="14" height="17" viewBox="0 0 16 20" fill="none" aria-hidden="true"><path d="M3 2.5h10v15l-5-3.25-5 3.25z" stroke="currentColor" strokeWidth="1.25" strokeLinejoin="round" /></svg>
    </button>
  </PublicInfoHint>;
}
