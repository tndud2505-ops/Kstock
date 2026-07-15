import type { PropsWithChildren, ReactNode } from "react";

export function Panel({
  title,
  eyebrow,
  actions,
  hideHeader = false,
  children,
  className = "",
}: PropsWithChildren<{
  title: string;
  eyebrow?: string;
  actions?: ReactNode;
  hideHeader?: boolean;
  className?: string;
}>) {
  return (
    <section className={`panel-card ${className}`.trim()}>
      {hideHeader ? null : (
        <header className="panel-card-head">
          <div>
            {eyebrow ? <p className="eyebrow">{eyebrow}</p> : null}
            <h2>{title}</h2>
          </div>
          {actions}
        </header>
      )}
      {children}
    </section>
  );
}
