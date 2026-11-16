import type { ReactNode } from "react";

/** Shared disclosure rhythm for public mobile research lists. */
export function MobileResearchRow({
  name, code, value, valueLabel, secondary, status, children, action, className = "", onOpenChange,
}: {
  name: string;
  code?: string;
  value: ReactNode;
  valueLabel: string;
  secondary?: ReactNode;
  status?: ReactNode;
  children: ReactNode;
  action?: ReactNode;
  className?: string;
  onOpenChange?: (open: boolean) => void;
}) {
  return (
    <details className={`mobile-research-row ${className}`} onToggle={event => onOpenChange?.(event.currentTarget.open)}>
      <summary>
        <span className="mobile-research-identity">
          <span className="mobile-research-name"><strong>{name}</strong>{code ? <small>{code}</small> : null}</span>
          {secondary ? <span className="mobile-research-secondary">{secondary}</span> : null}
          {status ? <span className="mobile-research-status">{status}</span> : null}
        </span>
        <strong className="mobile-research-value" title={valueLabel}>{value}</strong>
        <span className="mobile-research-chevron" aria-hidden="true">›</span>
      </summary>
      <div className="mobile-research-body">
        {children}
        {action ? <div className="mobile-research-action">{action}</div> : null}
      </div>
    </details>
  );
}
