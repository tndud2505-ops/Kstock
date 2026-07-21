import type { ReactNode } from "react";
import { Panel } from "./Panel";
import { SCREEN_GUIDES } from "./ManualOverview";

export function PageGuidePanel({
  guideId,
  panelTitle = "이 화면은 이렇게 봅니다",
  renderLink,
}: {
  guideId: string;
  panelTitle?: string;
  renderLink: (props: { to: string; className: string; children: ReactNode }) => ReactNode;
}) {
  const guide = SCREEN_GUIDES.find((item) => item.id === guideId);

  if (!guide) return null;

  return (
    <Panel title={panelTitle} className="manual-inline-guide-panel">
      <div className="manual-detail">
        <div className="manual-detail-main">
          <div className="manual-detail-head">
            <span>{`${guide.badge}. ${guide.label}`}</span>
            <h3>{guide.label}</h3>
            <p>{guide.summary}</p>
          </div>

          <dl className="manual-read-list">
            <div>
              <dt>언제 보는지</dt>
              <dd>{guide.read.when}</dd>
            </div>
            <div>
              <dt>먼저 볼 것</dt>
              <dd>{guide.read.first}</dd>
            </div>
            <div>
              <dt>바로 할 일</dt>
              <dd>{guide.read.action}</dd>
            </div>
            <div>
              <dt>다음 화면</dt>
              <dd>{guide.read.next}</dd>
            </div>
          </dl>
        </div>

        <aside className="manual-preview">
          <img src={guide.previewSrc} alt={guide.previewAlt} loading="lazy" />
          <figcaption>{guide.label} 화면 예시</figcaption>

          <div className="manual-example-strip">
            <strong>예시 흐름</strong>
            <div>
              {guide.example.map((item) => (
                <span key={item}>{item}</span>
              ))}
            </div>
          </div>

          <div className="manual-question-list">
            <strong>이 화면에서 바로 물어볼 것</strong>
            <ul>
              {guide.questions.map((question) => (
                <li key={question}>{question}</li>
              ))}
            </ul>
          </div>

          <div className="manual-detail-actions">
            {renderLink({
              to: guide.nextLink.to,
              className: "manual-detail-link is-secondary",
              children: guide.nextLink.label,
            })}
          </div>
        </aside>
      </div>
    </Panel>
  );
}
