import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/kit';
import { StatusBadge, type StatusState } from '@/components/StatusBadge';

/**
 * T31d: small layout pieces the jimbo-ui pages share, made only of jimbo-ui's type classes and tokens (no new
 * component): text inside a flush Section, a note under a number (W3), loading and failure states, and a gate's
 * check with its state.
 */

/** Text, notes and links inside a `Section flush`, padded like the rows around them. */
export function Pad({ children }: { children: ReactNode }) {
  return <div className="min-w-0 space-y-2 px-4 py-3 text-15 break-words">{children}</div>;
}

/** A source or rule line (W3): small and muted. */
export function Note({ children }: { children: ReactNode }) {
  return <p className="meta break-words">{children}</p>;
}

/** Waiting for an answer. */
export function Waiting({ text }: { text: string }) {
  return <p className="meta" role="status">{text}</p>;
}

/** Something couldn't be read: the state in words (F4) and why. */
export function Problem({ title, body }: { title: string; body?: ReactNode }) {
  return <EmptyState tone="error" title={title} body={body} />;
}

/** A label above a group of rows inside a Section. */
export function Label({ children, id }: { children: ReactNode; id?: string }) {
  return <p id={id} className="eyebrow">{children}</p>;
}

/** Checks (or other items) as a named list, divided like the kit's List rows (inside a `Section flush`). */
export function Rows({ label, children }: { label: string; children: ReactNode }) {
  return <div role="list" aria-label={label} className="divide-etched">{children}</div>;
}

/** One of a gate's checks: its name and state in words, its rule, then what it found (lines, links, rows). */
export function Check({ name, state, label, rule, children }: {
  name: string; state: StatusState; label: string; rule?: string; children?: ReactNode;
}) {
  return (
    <div role="listitem" className="min-w-0 space-y-1.5 px-4 py-3" data-check={name}>
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
        {/* PX (TX3): a check's name ("1. Ladders") is a label, its rule a rule's text. */}
        <p className="min-w-0 text-15 font-semibold break-words" data-px="label">{name}</p>
        <StatusBadge state={state} label={label} />
      </div>
      {rule && <div data-px="rule"><Note>{rule}</Note></div>}
      {children}
    </div>
  );
}

/** Rows (a kit `List`, settings, a log) named for screen readers, so each can be found by its name. */
export function Group({ label, children }: { label: string; children: ReactNode }) {
  return <div role="group" aria-label={label}>{children}</div>;
}

/** T31e: a row in a named list (`Rows`) with its own links or buttons at the end, which wrap under it on phones. */
export function Line({ label, hint, children }: { label: ReactNode; hint?: ReactNode; children?: ReactNode }) {
  return (
    <div role="listitem" className="flex min-h-14 min-w-0 flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3">
      <div className="min-w-0 flex-1 basis-48">
        <p className="text-15 font-semibold break-words">{label}</p>
        {hint && <p className="meta break-words">{hint}</p>}
      </div>
      {children && <div className="controls shrink-0">{children}</div>}
    </div>
  );
}

/** T31f: a toggle that shows or hides more rows in place (a ladder's rungs, a check's rows); `of` names what it opens
 *  for screen readers. */
export function MoreToggle({ open, onToggle, label, of }: { open: boolean; onToggle: () => void; label: string; of?: string }) {
  return (
    <Button variant="ghost" size="sm" aria-expanded={open} onClick={onToggle}>
      {label}{of && <span className="sr-only">{`, ${of}`}</span>}
    </Button>
  );
}

/** T31f: a line of links (a row's numbers, each opening its rows), wrapping on phones. */
export function Links({ children }: { children: ReactNode }) {
  return <p className="flex min-w-0 flex-wrap gap-x-4 gap-y-1 text-15">{children}</p>;
}

/** T31f: a block's one link onward (to a page of its own), as a secondary button. */
export function Onward({ to, label, of }: { to: string; label: string; of?: string }) {
  return (
    <Button asChild variant="secondary" size="sm">
      <Link to={to}>{label}{of && <span className="sr-only">{`, ${of}`}</span>}</Link>
    </Button>
  );
}
