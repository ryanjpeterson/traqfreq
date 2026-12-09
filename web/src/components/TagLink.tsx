import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { moodHref, spellingHref, styleHref, tagHref } from '@/app/tags';

/** PX (TX4): the four kinds of tag, each with its page (docs/specs/px-every-number.md, "A tag's page"). */
export type TagKind = 'genre' | 'style' | 'mood' | 'spelling';

export function tagKindHref(kind: TagKind, key: string): string {
  if (kind === 'style') return styleHref(key);
  if (kind === 'mood') return moodHref(key);
  if (kind === 'spelling') return spellingHref(key);
  return tagHref(key);
}

/**
 * A tag that opens its page (TX4), as `NumLink` is for a number: jimbo-ui's inline `.link-action` with the tag's
 * kind as `data-tag`, so the crawl knows it. `k` is the tag's key (a genre's ladder key, a style's or mood's name,
 * a spelling as Plex spells it); the text is `name` or the children. No styles of its own.
 */
export function TagLink({ kind = 'genre', k, name, children, hash }: {
  kind?: TagKind; k: string; name?: string; children?: ReactNode; hash?: string;
}) {
  const text = children ?? name ?? k;
  const wrap = typeof text === 'string' && text.length > 24 ? 'break-words' : 'whitespace-nowrap';
  return (
    <Link to={`${tagKindHref(kind, k)}${hash ? `#${hash}` : ''}`} data-tag={kind}
      className={`link-action underline underline-offset-4 ${wrap}`}>
      {text}
    </Link>
  );
}
