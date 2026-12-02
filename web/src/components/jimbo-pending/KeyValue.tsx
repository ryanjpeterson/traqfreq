// jimbo-ui pending: https://github.com/ryanjpeterson/jimbo-ui/pull/13
// KeyValue with `hint`: a line under the label (where the value comes from, its rule). The kit's KeyValue
// plus one optional prop; everything else as released in 0.18.2. Removed by the update that brings the PR.
import type { ReactNode } from "react";

/**
 * A read-only label and its value: `inline` (label left, value right — settings, a job's details)
 * or `stacked` (a small label above — a detail page's facts). Put several in a `List` or `Section flush`.
 * `hint`: a line or two under the label, muted — where the value comes from, or the rule behind it.
 */
export function KeyValue({ label, hint, children, layout = "inline" }: {
  label: ReactNode;
  /** A line or two under the label: the value's source or rule. */
  hint?: ReactNode;
  children: ReactNode;
  layout?: "inline" | "stacked";
}) {
  return layout === "inline" ? (
    <div className="flex min-h-[56px] items-center justify-between gap-4 px-4 py-3">
      <span className="min-w-0 flex-1">
        <span className="block truncate text-15 font-semibold text-foreground">{label}</span>
        {hint && <span className="line-clamp-2 block break-words text-sm text-muted-foreground">{hint}</span>}
      </span>
      <span className="min-w-0 max-w-[65%] shrink-0 truncate whitespace-nowrap text-right text-sm text-muted-foreground">{children}</span>
    </div>
  ) : (
    <div className="px-4 py-3">
      <p className="truncate text-xs font-semibold text-subtle-foreground">{label}</p>
      <div className="mt-0.5 line-clamp-3 break-words text-15 text-foreground">{children}</div>
      {hint && <p className="mt-0.5 line-clamp-2 break-words text-sm text-muted-foreground">{hint}</p>}
    </div>
  );
}
