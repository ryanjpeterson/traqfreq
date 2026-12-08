import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';

/** PX: what a digit that isn't a metric is (docs/specs/px-every-number.md, "What counts as a number"). The crawl
 *  accepts a digit only inside a link or under an element carrying one of these as `data-px`. */
export type PxKind = 'date' | 'time' | 'rank' | 'pager' | 'version' | 'setting' | 'id' | 'fact' | 'label' | 'config' | 'axis'
  /** TX1: a rule's text, as the API gives it ("counted = 1", "under 30 s"): words about a number, not one. */
  | 'rule';

/** Text with digits that isn't a number (a day, a rank, a version …), marked with its kind for the crawl. */
export function Px({ kind, children }: { kind: PxKind; children: ReactNode }) {
  return <span data-px={kind}>{children}</span>;
}

/**
 * A number that opens its rows (F1, W3): the number as an inline text action (jimbo-ui's `.link-action`), with what
 * it opens for screen readers (`of`). Without `to` (nothing behind it, e.g. zero) it's plain text; PX: `px` then
 * says what kind of digit it is when it isn't a metric.
 */
export function NumLink({ text, to, of, px }: { text: string; to?: string | null; of?: string; px?: PxKind }) {
  // A number and its unit stay on one line; a longer text (a sentence, a playlist's name) wraps, so it never runs
  // out of its card on a phone (F14, found on the dev data in T31f).
  const wrap = text.length > 24 ? 'break-words' : 'whitespace-nowrap';
  if (!to) return <span className={wrap} data-px={px}>{text}</span>;
  return (
    <Link to={to} className={`link-action underline underline-offset-4 ${wrap}`}>
      {text}
      {of && <span className="sr-only">{`, ${of}`}</span>}
    </Link>
  );
}
