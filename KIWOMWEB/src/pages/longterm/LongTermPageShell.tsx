import type { CSSProperties, ReactNode } from "react";
import { StatusBadge } from "../../components/common/StatusBadge";
import type { LongTermBoard } from "../../types/longterm";
import { LONGTERM_TABS, type LongTermTabKey } from "./longtermLabels";
import { clampPercent, formatInteger } from "./longtermFormatters";

type LongTermPageShellProps = {
  activeTab: LongTermTabKey;
  board?: LongTermBoard;
  diagnosticsPreview: string;
  diagnosticsWarningsCount: number;
  diagnosticsContent: ReactNode;
  errors?: ReactNode;
  header: ReactNode;
  mainContent: ReactNode;
  onTabChange: (tab: LongTermTabKey) => void;
  onToggleDiagnostics: () => void;
  showDiagnostics: boolean;
  summary?: ReactNode;
  tabCounts: Record<LongTermTabKey, number>;
};

export function LongTermPageShell({
  activeTab,
  board,
  diagnosticsPreview,
  diagnosticsWarningsCount,
  diagnosticsContent,
  errors,
  header,
  mainContent,
  onTabChange,
  onToggleDiagnostics,
  showDiagnostics,
  summary,
  tabCounts,
}: LongTermPageShellProps) {
  const shellStyle = {
    "--longterm-top-score": `${clampPercent(board?.candidates[0]?.longterm_score)}%`,
  } as CSSProperties;

  return (
    <div className="longterm-workspace" style={shellStyle}>
      {header}
      {errors}
      {board ? (
        <>
          {summary}
          <nav className="tab-row longterm-tabs" aria-label="장기 리서치 탭">
            {LONGTERM_TABS.map((tab) => (
              <button
                key={tab.key}
                type="button"
                className={`tab-button${activeTab === tab.key ? " active" : ""}`}
                onClick={() => onTabChange(tab.key)}
              >
                {tab.label}
                <span>{tabCounts[tab.key]}</span>
              </button>
            ))}
          </nav>

          {mainContent}

          <section className="longterm-tab-panel">
            <div className="longterm-policy-line">
              <StatusBadge tone="muted">분리 점검</StatusBadge>
              <StatusBadge tone={diagnosticsWarningsCount ? "warning" : "muted"}>
                {diagnosticsWarningsCount ? `추가 경고 ${formatInteger(diagnosticsWarningsCount)}건` : "추가 경고 없음"}
              </StatusBadge>
              <span>메인 운영 판단과 분리된 점검 영역입니다. 필요할 때만 열어 보세요.</span>
              <span>{diagnosticsPreview}</span>
            </div>

            <button className="soft-button" type="button" onClick={onToggleDiagnostics}>
              {showDiagnostics
                ? "점검 영역 접기"
                : diagnosticsWarningsCount
                  ? `점검 영역 열기 (${formatInteger(diagnosticsWarningsCount)})`
                  : "점검 영역 열기"}
            </button>

            {showDiagnostics ? diagnosticsContent : null}
          </section>
        </>
      ) : null}
    </div>
  );
}
