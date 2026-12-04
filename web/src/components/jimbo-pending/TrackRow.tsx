// jimbo-ui pending: https://github.com/ryanjpeterson/jimbo-ui/pull/16
// Pending jimbo-ui: TrackRow with a cover thumb (`imageUrl`). jimbo-ui 0.18.3's TrackRow has a `mark` but no picture;
// this is that TrackRow unchanged plus the thumb, drawn like EntityRow's (square, rounded; a failed or missing picture
// falls back to the bare flat circle with initials). Remove once jimbo-ui releases it (jimbo-ui.json components.pending).
import { useId, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/lib/cn";
import { Button } from "@/components/ui/button";
import { initials, useImageOrFallback } from "@/components/ui/kit";

/**
 * One item of a numbered list — a track in a playlist, a listen — as a row: its position, an optional cover thumb
 * (`imageUrl`) or `mark`, the title (a link with `to`) and a subtitle, short trailing `facts` (on phones they move
 * under the subtitle), and an optional `detail` that opens and closes in place below the row. Put several in a `List`.
 */
export function TrackRow({ position, mark, imageUrl, title, to, subtitle, facts, detail, showLabel = "Details", hideLabel = "Hide", defaultOpen = false }: {
  position: number;
  mark?: ReactNode;
  /** A cover thumb before the title; with none (or one that fails to load), a flat circle with the title's initials. */
  imageUrl?: string | null;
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
  const shown = useImageOrFallback(imageUrl);
  const thumb = imageUrl === undefined ? null : shown.src ? (
    <div className="h-11 w-11 shrink-0 overflow-hidden rounded-lg bg-muted">
      <img src={shown.src} alt="" loading="lazy" onError={shown.onError} className="h-full w-full object-cover" />
    </div>
  ) : (
    <div aria-hidden="true" className="dot-support flex h-11 w-11 shrink-0 items-center justify-center font-display text-sm text-support-foreground">{initials(title)}</div>
  );
  return (
    <div data-slot="track-row" className="px-4 py-3">
      <div className="flex min-h-[52px] items-center gap-3">
        <span className="w-7 shrink-0 text-right font-display text-lg tabular-nums text-subtle-foreground">{position}</span>
        {thumb}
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
        <div id={`${id}-detail`} hidden={!open} className={cn("mt-2 break-words text-sm text-muted-foreground", imageUrl === undefined ? "pl-10" : "pl-24")}>{detail}</div>
      )}
    </div>
  );
}
