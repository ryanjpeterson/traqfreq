import { Link } from 'react-router-dom';

/**
 * A number that opens its rows (F1, W3): the number as an inline text action (jimbo-ui's `.link-action`), with what
 * it opens for screen readers (`of`). Without `to` (nothing behind it, e.g. zero) it's plain text.
 */
export function NumLink({ text, to, of }: { text: string; to?: string | null; of?: string }) {
  if (!to) return <span className="whitespace-nowrap">{text}</span>;
  return (
    <Link to={to} className="link-action whitespace-nowrap underline underline-offset-4">
      {text}
      {of && <span className="sr-only">{`, ${of}`}</span>}
    </Link>
  );
}
