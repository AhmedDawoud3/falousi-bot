import clsx from "clsx";

export const PIE_COLORS = [
  "var(--cat-1)",
  "var(--cat-2)",
  "var(--cat-3)",
  "var(--cat-4)",
  "var(--cat-5)",
  "var(--cat-6)",
  "var(--cat-7)",
  "var(--cat-8)",
];

export function ModePills({ items, value, onChange }) {
  return (
    <div className="inline-flex flex-wrap items-center gap-0.5 p-0.5 bg-raised border border-border rounded-control">
      {items.map((item) => {
        const active = item.value === value;
        return (
          <button
            key={String(item.value)}
            type="button"
            onClick={() => onChange(item.value)}
            className={clsx(
              "h-6 px-2 rounded-[4px] text-xs font-medium whitespace-nowrap transition-colors pressable cursor-pointer",
              active
                ? "bg-surface text-ink border border-border"
                : "text-muted hover:text-ink border border-transparent",
            )}
          >
            {item.label}
          </button>
        );
      })}
    </div>
  );
}

export function ToggleChip({ active, onClick, children }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={clsx(
        "h-6 px-2 rounded-control border text-xs font-medium whitespace-nowrap transition-colors pressable cursor-pointer",
        active
          ? "bg-brand-soft text-brand-ink border-brand/30"
          : "bg-surface text-muted border-border hover:text-ink",
      )}
    >
      {children}
    </button>
  );
}

export function findCategoryNode(nodes, path) {
  for (const node of nodes || []) {
    if ((node.category || node.key) === path) return node;
    const hit = findCategoryNode(node.children, path);
    if (hit) return hit;
  }
  return null;
}
