import type { ComponentPropsWithoutRef, ElementType, ReactNode } from "react";

type WorkspaceSectionVariant = "default" | "strong";

type WorkspaceSectionProps<T extends ElementType> = {
  as?: T;
  children: ReactNode;
  className?: string;
  variant?: WorkspaceSectionVariant;
  ariaLabel?: string;
} & Omit<ComponentPropsWithoutRef<T>, "as" | "children" | "className" | "aria-label">;

function joinClassNames(...tokens: Array<string | false | null | undefined>) {
  return tokens.filter(Boolean).join(" ");
}

export function WorkspaceSection<T extends ElementType = "section">({
  as,
  children,
  className,
  variant = "default",
  ariaLabel,
  ...rest
}: WorkspaceSectionProps<T>) {
  const Tag = (as || "section") as ElementType;

  return (
    <Tag
      className={joinClassNames("toolbar-block", variant === "strong" && "toolbar-block-strong", className)}
      aria-label={ariaLabel}
      {...rest}
    >
      {children}
    </Tag>
  );
}
