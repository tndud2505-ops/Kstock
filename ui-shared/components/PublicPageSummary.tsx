import { createContext, useContext, type ReactNode } from "react";
import { createPortal } from "react-dom";

export const PublicPageSummaryTarget = createContext<HTMLElement | null>(null);

// The active page owns its summary, so navigation unmounts stale metadata.
export function PublicPageSummary({ children }: { children: ReactNode }) {
  const target = useContext(PublicPageSummaryTarget);
  return target ? createPortal(children, target) : <>{children}</>;
}
