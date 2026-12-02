// jimbo-ui pending: https://github.com/ryanjpeterson/jimbo-ui/pull/13
// TrackRow: a numbered row in a list (a position, an optional mark, title and subtitle, trailing facts) whose
// detail opens and closes in place. Built from the foundation Button and tokens. Removed by the update that
// brings the PR.
import { useId, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";

/**
 * One item of a numbered list — a track in a playlist, a step, a ranked entry — as a row: its position, an
 * optional `mark` (a `SectionMark`, a status dot), the title (a link with `to`) and a subtitle, short trailing
 * `facts` (on phones they move under the subtitle), and a `detail` that opens and closes in place below the
 * row (why it's here, its notes). Put several in a `List`.
 */
export function TrackRow({ position, mark, title, to, subtitle, facts, detail, showLabel = "Details", hideLabel = "Hide", defaultOpen = false }: {
  position: number;
  mark?: ReactNode;
  title: string;
  /** Makes the title a link. */
  to?: string;
  subtitle?: ReactNode;
  /** A few short facts, after the title on wider screens and under the subtitle on phones. */
  facts?: ReactNode;
  /** What opens below the row. */
  detail?: ReactNode;
  showLabel?: string;
  hideLabel?: string;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  return (
    <div data-slot="track-row" className="px-4 py-3">
      <div className="flex min-h-[52px] items-center gap-3">
        <span className="w-7 shrink-0 text-right font-display text-lg tabular-nums text-subtle-foreground">{position}</span>
        {mark}
        <div className="min-w-0 flex-1">
          {to
            ? <Link to={to} className="block truncate text-15 font-semibold text-foreground transition-colors hover:text-primary sm:text-base">{title}</Link>
            : <p className="truncate text-15 font-semibold text-foreground sm:text-base">{title}</p>}
          {subtitle && <p className="mt-0.5 truncate text-sm text-muted-foreground">{subtitle}</p>}
          {facts && <p className="mt-0.5 truncate text-sm font-semibold tabular-nums text-muted-foreground sm:hidden">{facts}</p>}
        </div>
        {facts && <span className="hidden shrink-0 whitespace-nowrap text-sm font-semibold tabular-nums text-muted-foreground sm:block">{facts}</span>}
        {detail != null && (
          <Button variant="ghost" size="sm" aria-expanded={open} aria-controls={`${id}-detail`} onClick={() => setOpen((o) => !o)}>
            {open ? hideLabel : showLabel}
          </Button>
        )}
      </div>
      {detail != null && (
        <div id={`${id}-detail`} hidden={!open} className="mt-2 break-words pl-10 text-sm text-muted-foreground">{detail}</div>
      )}
    </div>
  );
}
