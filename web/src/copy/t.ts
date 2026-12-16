import strings from './strings.json';

export type StringKey = keyof typeof strings;

/** All user-facing copy comes from strings.json (W1). */
export function t(key: StringKey): string {
  return strings[key];
}

/** A string with {name} slots filled in. */
export function tf(key: StringKey, vars: Record<string, string | number>): string {
  return t(key).replace(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m));
}

/** Copy for a key built at run time (e.g. `source.${x}`), or undefined when there is none. */
export function tMaybe(key: string): string | undefined {
  return (strings as Record<string, string>)[key];
}

/** PX (TX3): a string with {name} slots filled by nodes (a number as a link inside a sentence), as `tf` fills them
 *  with text. Returns the pieces in order; a slot with no value stays as written. */
export function tfParts<N>(key: StringKey, vars: Record<string, N | string>): (N | string)[] {
  const out: (N | string)[] = [];
  const re = /\{(\w+)\}/g;
  const s = t(key);
  let last = 0;
  for (let m = re.exec(s); m; m = re.exec(s)) {
    if (m.index > last) out.push(s.slice(last, m.index));
    out.push(m[1] in vars ? vars[m[1]] : m[0]);
    last = m.index + m[0].length;
  }
  if (last < s.length) out.push(s.slice(last));
  return out;
}

/** T76 (P8): the copy for after jimbo-dj's retirement (``<key>.retired``) when the answer says it's retired, else the
 *  usual copy. */
export function tRetired(key: StringKey, retired: boolean | undefined): string {
  return (retired && tMaybe(`${key}.retired`)) || t(key);
}
