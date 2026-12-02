// jimbo-ui pending: https://github.com/ryanjpeterson/jimbo-ui/pull/15
// ConditionGroup read-only (no ×), `meta` after a chip's text and nested `rows`: the kit's ConditionGroup
// (forms.tsx) with those three; everything else as released in 0.18.2. Removed by the update that brings the PR.
import { Fragment, type ReactNode } from "react";
import { XIcon } from "lucide-react";
import { cn } from "@/lib/cn";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export type ConditionKind = "all" | "any" | "not";

const CONDITION_DOT: Record<ConditionKind, string> = { all: "dot-primary", any: "dot-support", not: "dot-highlight" };
const CONDITION_TITLE: Record<ConditionKind, string> = { all: "All of", any: "Any of", not: "Except" };

export interface ConditionChip {
  id: string;
  /** What the condition says ("Size: large", "Made after 2020"). */
  label: ReactNode;
  /** Makes the chip's text a button that opens the condition to change it. */
  onEdit?: () => void;
  /** Its × removes it. Leave out (with `removeLabel`) where the rule is only shown, not changed: no ×. */
  onRemove?: () => void;
  /** The × button's name for screen readers ("Remove Size: large"). */
  removeLabel?: string;
  /** A short fact after the text: how many things it matches (a link to them), or whether it holds ("met"). */
  meta?: ReactNode;
  /** A group of conditions inside the rule ("Any of: A, B" within "All of"): its own rows, drawn under this
   *  chip's row, indented, to any depth. The chip's `label` names the group. */
  rows?: ConditionRow[];
}

export interface ConditionRow {
  kind: ConditionKind;
  /** The row's label; "All of", "Any of" or "Except" by default. */
  title?: string;
  chips: ConditionChip[];
}

/**
 * A rule's conditions (a filter, a saved search, an automation) as rows of
 * chips, one row per way they join: "All of", "Any of", "Except". Each row's
 * label has a dot in its colour, so the row reads by its words as well as
 * its colour. A chip's text edits it (`onEdit`), its × removes it. Rows with
 * no chips aren't drawn, and nothing is when every row is empty — show your
 * own empty line or the control that adds the first condition.
 *
 * Read-only (a rule shown, not changed — a preview, why something matched):
 * leave out `onRemove` and there's no ×. `meta` puts a short fact after a
 * chip's text (its count as a link to what it matches, "met" or "not met").
 * A chip with `rows` is a group: its rows are drawn under the row it sits
 * in, indented, so groups nest inside groups.
 *
 * Data-agnostic: the page says what each chip is and does, and keeps the
 * rule (in the URL where it's a view, N1). Adding a condition is the
 * page's own control (a `Menu`, a `Popover` or a `Sheet` of fields).
 */
export function ConditionGroup({ rows, className }: { rows: ConditionRow[]; className?: string }) {
  const shown = rows.filter((r) => r.chips.length);
  if (!shown.length) return null;
  return (
    <div className={cn("space-y-2", className)}>
      {shown.map((r, i) => {
        const title = r.title ?? CONDITION_TITLE[r.kind];
        return (
          <div key={`${r.kind}-${i}`} role="group" aria-label={title} className="flex min-w-0 flex-wrap items-center gap-2">
            <p aria-hidden="true" className="eyebrow flex w-full items-center gap-1.5 sm:w-20 sm:shrink-0">
              <span className={cn(CONDITION_DOT[r.kind], "size-2 shrink-0")} />{title}
            </p>
            {r.chips.map((c) => (
              <Fragment key={c.id}>
                <Badge data-slot="condition-chip" variant="secondary" className={cn("max-w-full gap-0 py-0 pl-1", c.onRemove ? "pr-0" : "pr-1")}>
                  {c.onEdit
                    ? <Button size="sm" variant="ghost" className="min-w-0 max-w-full px-2" onClick={c.onEdit}>
                        <span className="min-w-0 truncate">{c.label}</span>
                      </Button>
                    : <span data-slot="condition-label" className="min-w-0 truncate px-2">{c.label}</span>}
                  {c.meta != null && <span data-slot="condition-meta" className="shrink-0 pr-2 font-normal text-subtle-foreground">{c.meta}</span>}
                  {c.onRemove && <Button size="icon" variant="ghost" aria-label={c.removeLabel} onClick={c.onRemove}><XIcon /></Button>}
                </Badge>
                {c.rows && c.rows.some((x) => x.chips.length > 0) && (
                  <ConditionGroup rows={c.rows} className="w-full border-l-2 border-border pl-3 sm:ml-[5.5rem]" />
                )}
              </Fragment>
            ))}
          </div>
        );
      })}
    </div>
  );
}
