import type { ReactNode } from "react";

function joinClassNames(...tokens: Array<string | false | null | undefined>) {
  return tokens.filter(Boolean).join(" ");
}

type WorkspaceTabItem<Key extends string> = {
  key: Key;
  label: ReactNode;
  count?: number | ReactNode;
};

export function WorkspaceTabBar<Key extends string>({
  items,
  activeKey,
  onSelect,
  ariaLabel,
  className,
  compact = false,
  hideZeroCounts = false,
}: {
  items: Array<WorkspaceTabItem<Key>>;
  activeKey: Key;
  onSelect: (key: Key) => void;
  ariaLabel?: string;
  className?: string;
  compact?: boolean;
  hideZeroCounts?: boolean;
}) {
  return (
    <div className={joinClassNames("tab-row", compact && "compact", className)} aria-label={ariaLabel}>
      {items.map((item) => {
        const showCount =
          item.count !== undefined &&
          item.count !== null &&
          (!hideZeroCounts || typeof item.count !== "number" || item.count !== 0);

        return (
          <button
            key={item.key}
            type="button"
            className={`tab-button${activeKey === item.key ? " active" : ""}`}
            onClick={() => onSelect(item.key)}
          >
            {item.label}
            {showCount ? (
              <>
                {" "}
                <span className="tab-button-meta">{item.count}</span>
              </>
            ) : null}
          </button>
        );
      })}
    </div>
  );
}
