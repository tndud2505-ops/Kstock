import { cloneElement, isValidElement, useId, useState, type ReactNode } from "react";

/** Shared disclosure rhythm for public mobile research lists. */
export function MobileResearchRow({
  name, code, value, valueLabel, secondary, status, children, action, chartLink, leadingAction, className = "",
}: {
  name: string;
  code?: string;
  value: ReactNode;
  valueLabel: string;
  secondary?: ReactNode;
  status?: ReactNode;
  children: ReactNode;
  action?: ReactNode;
  chartLink?: ReactNode;
  leadingAction?: ReactNode;
  className?: string;
}) {
  const [expanded, setExpanded] = useState(false);
  const bodyId = useId();
  const summary = <>
    <span className="mobile-research-identity">
      <span className="mobile-research-name"><strong>{name}</strong>{code ? <small>{code}</small> : null}</span>
      {secondary ? <span className="mobile-research-secondary">{secondary}</span> : null}
      {status ? <span className="mobile-research-status">{status}</span> : null}
    </span>
    <strong className="mobile-research-value" title={valueLabel}>{value}</strong>
    <span className="mobile-research-chevron" aria-hidden="true">›</span>
  </>;
  const body = <>
    {children}
    {action ? <div className="mobile-research-action">{action}</div> : null}
  </>;

  if (leadingAction) {
    return <div className={`mobile-research-row has-leading-action ${className}`} data-open={expanded || undefined}>
      <div className="mobile-research-leading-action">{leadingAction}</div>
      <button type="button" className="mobile-research-toggle" aria-expanded={expanded} aria-controls={bodyId} onClick={() => setExpanded(open => !open)}>{summary}</button>
      <div className="mobile-research-body" id={bodyId} hidden={!expanded}>{body}</div>
    </div>;
  }

  // The caller can return a div when this stock has no public detail page.
  if (isValidElement<{ className?: string; "aria-label"?: string; children?: ReactNode }>(chartLink) && chartLink.type !== "div") {
    return <div className={`mobile-research-row has-chart-link ${className}`} data-open={expanded || undefined}>
      <button type="button" className="mobile-research-toggle" aria-expanded={expanded} aria-controls={bodyId} onClick={() => setExpanded(open => !open)}>{summary}</button>
      {cloneElement(chartLink, {
        className: `${chartLink.props.className || ""} mobile-research-chart-link`,
        "aria-label": `${name} 상세 차트`,
        children: <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 4v16h16M8 14l4-5 4 3 4-7" /></svg>,
      })}
      <div className="mobile-research-body" id={bodyId} hidden={!expanded}>{body}</div>
    </div>;
  }

  return (
    <details className={`mobile-research-row ${className}`}>
      <summary>{summary}</summary>
      <div className="mobile-research-body">{body}</div>
    </details>
  );
}
