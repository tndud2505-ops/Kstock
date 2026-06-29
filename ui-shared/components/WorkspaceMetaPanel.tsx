import type { AriaRole, HTMLAttributes, ReactNode } from "react";

type WorkspaceMetaTone = "positive" | "warning" | "danger" | "muted" | "info";

function joinClassNames(...tokens: Array<string | false | null | undefined>) {
  return tokens.filter(Boolean).join(" ");
}

export function WorkspaceMetaPanel({
  children,
  tone,
  className,
  role,
  ariaLabel,
  ariaLive,
}: {
  children: ReactNode;
  tone?: WorkspaceMetaTone;
  className?: string;
  role?: AriaRole;
  ariaLabel?: string;
  ariaLive?: HTMLAttributes<HTMLDivElement>["aria-live"];
}) {
  return (
    <div
      className={joinClassNames("toolbar-meta", "toolbar-meta-panel", tone && `is-${tone}`, className)}
      role={role}
      aria-label={ariaLabel}
      aria-live={ariaLive}
    >
      {children}
    </div>
  );
}
