import { HISTORY_LISTENS, LIBRARY_ALBUMS, LIBRARY_ARTISTS, LIBRARY_PLAYS, LIBRARY_TRACKS, MODULE_PATH } from './route';
import type { ModuleId } from './modules';
import type { ListenRow, RowsFilter } from './history';

/**
 * PX: every number opens its own page (docs/specs/px-every-number.md). A number's page is /<module>/n/<metric>?<params>,
 * where the params are the filters of its rows, by the names its rows endpoint takes. Pages never build these URLs by
 * hand: `numHref` does, and `rowsToNumber` maps a rows page's URL back to its number.
 */

export type NumParams = Record<string, string | number | boolean | undefined | null>;

export type NumberAnswer = {
  id: string; module: ModuleId; label: string; kind: string; unit: string; params: Record<string, string | number | boolean>; name: string | null;
  value: number; value_from: 'page' | 'rows'; adds_up: boolean;
  rule: string; query: string; query_params: (string | number)[]; rules: Record<string, string>; source: string;
  timezone?: string;
  /** The first rows, in the shape of the row kind's own rows endpoint (listen, track, album, artist). TX2: `sum` is
   *  the rows' sum for a number that adds a value up over them (plays, hours, GB), else null. */
  rows: null | { kind: string; api: string; href: string; total: number; sum?: number | null; first: ListenRow[] & Record<string, unknown>[] };
  why: string | null;
  periods: null | { period: string; value: number; href: string }[];
  facets: Record<string, { key: string; name: string; value: number; href: string }[]>;
  elsewhere: { id: string; value: number; unit?: string; href: string; differs: string }[];
  shown_on: string[];
};

/** A metric id's module path: "history.plays" → /history. */
function modulePath(metric: string): string {
  return `/${metric.split('.', 1)[0]}`;
}

/** The query string of a number's params, in the order given, empty values left out. */
export function numQuery(params: NumParams): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== '') q.set(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : '';
}

/** The API answer of a number page: its metric and the page's own query string. */
export const numApi = (metric: string, query: string) => `/api/numbers/${metric}${query}`;

/** A number's page: numHref('history.plays', { period: '2024' }) → /history/n/plays?period=2024. */
export function numHref(metric: string, params: NumParams = {}): string {
  const [, name] = metric.split('.', 2);
  return `${modulePath(metric)}/n/${name}${numQuery(params)}`;
}

/** The module a number page belongs to, by its id. */
export function numModule(metric: string): ModuleId {
  const path = modulePath(metric);
  return (Object.entries(MODULE_PATH).find(([, p]) => p === path)?.[0] ?? 'H') as ModuleId;
}

/** HISTORY: a listen status's metric. */
const LISTEN_METRIC: Record<string, string> = {
  play: 'history.plays', any: 'history.listens', too_short: 'history.too_short', repeat: 'history.repeats',
  duplicate: 'history.duplicates', covered: 'history.covered',
};

/** The rows page's own params that aren't a number's filters: its page, and the name shown in its heading. */
const NOT_FILTERS = new Set(['status', 'offset', 'limit']);

/** HISTORY: the number a set of listen filters counts (what RowsLink, the heatmap and the ranked lists open). The
 *  artist's, album's or song's `name` rides along for the heading, as on the rows page. */
export function historyNum(f: RowsFilter): string {
  const { status = 'play', offset: _o, name, ...rest } = f;
  return numHref(LISTEN_METRIC[status], { ...(rest as NumParams), name });
}

/** A rows page's URL back to its number page ("About this number"), or null when no number counts these rows. */
export function rowsToNumber(url: string): string | null {
  const [path, query = ''] = url.split('?', 2);
  if (path !== HISTORY_LISTENS) return libraryRowsToNumber(path, new URLSearchParams(query));
  const q = new URLSearchParams(query);
  const metric = LISTEN_METRIC[q.get('status') ?? 'play'];
  if (!metric) return null;
  const params: NumParams = {};
  q.forEach((v, k) => { if (!NOT_FILTERS.has(k)) params[k] = v; });
  return numHref(metric, params);
}

/** The rows pages' own params that are never a number's filters (TX2: their order too). */
const NOT_LIB_FILTERS = new Set(['offset', 'limit', 'sort']);

/** LIBRARY (TX2): a number over the tracks behind a rows query from an answer's `rows` map (codec=flac,
 *  album_key=201 …). `metric` says what is counted: the tracks (library.tracks), their plays (library.plays), Plex's
 *  plays (library.plex_plays) … The query's order is left out; `extra` (a `name` for the heading) rides along. */
export function libraryNum(metric: string, query = '', extra: NumParams = {}): string {
  const params: NumParams = {};
  new URLSearchParams(query).forEach((v, k) => { if (!NOT_LIB_FILTERS.has(k)) params[k] = v; });
  return numHref(metric, { ...params, ...extra });
}

/** LIBRARY (TX2): the listens behind an album's, artist's or track's history numbers (track=…, album=…, artist=…). */
export const listensNum = (query: string, extra: NumParams = {}) => libraryNum('library.listens', query, extra);

/** PLAYLISTS (TX2): a saved playlist's number: a line's matches or one condition's (`path`), what it got, its pool,
 *  what Never in mixes left out, every pick or every match (`which`). */
export function playlistNum(ref: string, line: string, which = 'count', path = ''): string {
  return numHref('library.playlist_tracks', { ref, line: line || undefined, path: path || undefined, which: which === 'count' ? undefined : which });
}

/** PLAYLISTS (TX2): a switch's copies (missing: only the stored tracks without one). */
export const copiesNum = (ref: string, server: string, missing?: boolean) =>
  numHref('library.playlist_copies', { ref, server, missing: missing === undefined ? undefined : String(missing) });

/** LIBRARY's rows pages back to their number (TX2). */
function libraryRowsToNumber(path: string, q: URLSearchParams): string | null {
  const params: NumParams = {};
  q.forEach((v, k) => { if (!NOT_LIB_FILTERS.has(k)) params[k] = v; });
  if (path === LIBRARY_TRACKS) {
    const sort = q.get('sort');
    const metric = sort === 'plex_plays' && q.get('played') === 'true' ? 'library.plex_plays' : 'library.tracks';
    return numHref(metric, params);
  }
  if (path === LIBRARY_ALBUMS) return numHref('library.albums', params);
  if (path === LIBRARY_ARTISTS) return numHref('library.artists', params);
  if (path === LIBRARY_PLAYS) return numHref('library.listens', params);
  if (path === '/library/playlists/rows' && q.has('ref')) return numHref('library.playlist_tracks', params);
  if (path === '/library/playlists/copies' && q.has('ref')) return numHref('library.playlist_copies', params);
  return null;
}
