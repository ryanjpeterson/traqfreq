import { Link } from 'react-router-dom';

/**
 * A number that opens its rows (F1, W3): the number as an inline text action (jimbo-ui's `.link-action`), with what
 * it opens for screen readers (`of`). Without `to` (nothing behind it, e.g. zero) it's plain text.
 */
export function NumLink({ text, to, of }: { text: string; to?: string | null; of?: string }) {
  // A number and its unit stay on one line; a longer text (a sentence, a playlist's name) wraps, so it never runs
  // out of its card on a phone (F14, found on the dev data in T31f).
  const wrap = text.length > 24 ? 'break-words' : 'whitespace-nowrap';
  if (!to) return <span className={wrap}>{text}</span>;
  return (
    <Link to={to} className={`link-action underline underline-offset-4 ${wrap}`}>
      {text}
      {of && <span className="sr-only">{`, ${of}`}</span>}
    </Link>
  );
}
