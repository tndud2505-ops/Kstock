import type { ReactNode } from "react";

function joinClassNames(...tokens: Array<string | false | null | undefined>) {
  return tokens.filter(Boolean).join(" ");
}

export function WorkspaceSectionHeader({
  copy,
  actions,
  className,
  copyClassName,
  actionsClassName,
}: {
  copy: ReactNode;
  actions?: ReactNode;
  className?: string;
  copyClassName?: string;
  actionsClassName?: string;
}) {
  return (
    <div className={joinClassNames("toolbar-block-head", "toolbar-block-head-compact", className)}>
      <div className={copyClassName}>{copy}</div>
      {actions ? <div className={actionsClassName}>{actions}</div> : null}
    </div>
  );
}
