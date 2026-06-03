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
              <StatusBadge tone="muted">진단 보기</StatusBadge>
              <StatusBadge tone={diagnosticsWarningsCount ? "warning" : "muted"}>
                {diagnosticsWarningsCount ? `추가 경고 ${formatInteger(diagnosticsWarningsCount)}건` : "추가 경고 없음"}
              </StatusBadge>
              <span>포트폴리오, 시나리오, 확장 준비 흐름을 함께 점검합니다.</span>
              <span>{diagnosticsPreview}</span>
            </div>

            <button className="soft-button" type="button" onClick={onToggleDiagnostics}>
              {showDiagnostics
                ? "진단 접기"
                : diagnosticsWarningsCount
                  ? `진단 열기 (${formatInteger(diagnosticsWarningsCount)})`
                  : "진단 열기"}
            </button>

            {showDiagnostics ? diagnosticsContent : null}
          </section>
        </>
      ) : null}
    </div>
  );
}
