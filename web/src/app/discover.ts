import { numHref, numQuery, type NumberLine, type NumParams } from './numbers';
import type { ListenRow } from './history';
import { post } from './api';

/**
 * T46, DISCOVER (docs/specs/p7-new-modules.md, "Built in T46"): new releases, the journey and a story per artist,
 * album, song and style. Every number opens its page: `discover.releases`, `discover.followed`, `discover.events`,
 * `discover.plays` (a story's listens, narrowed to a moment).
 */

/** What a story is about: one of these (a library artist by key, an artist only in the history by its normalised
 *  name, an album, a song by one of its copies, an analyzer style). */
export type StorySubject = { artist_key?: number; artist?: string; album_key?: number; track?: number; style?: string };

export type Release = {
  mbid: string; title: string; type: string | null; secondary: string[]; date: string; precision: 'day' | 'month';
  artist: string; artist_mbid: string; artist_plays: number; artist_rank: number; upcoming: boolean;
  album_key: number | null; list: 'out_now' | 'coming_up' | 'owned'; artist_norm: string; story: StorySubject;
  /** T47: its wishlist key (an album by its artist and title, normalised). */
  wish: string;
};

export type Releases = {
  out_now: Release[]; coming_up: Release[]; owned: Release[]; today: string; out_now_days: number; ahead_days: number;
  status: { followed: number; matched: number; checked: number; due: number; min_plays: number; enabled: boolean };
  rules: { releases: string; followed: string };
};

export type JourneyEvent = {
  id: string; event: 'phase' | 'first'; kind: 'artist' | 'album' | 'track' | 'family' | 'style'; scale: 'phase' | 'era' | null;
  key: string; name: string; sub: string | null; ordinal: number | null; start: string; end: string; plays: number;
  share: number | null; ongoing: boolean; title: string; blurb: string; span: string; of?: number;
  story: StorySubject | null;
};

export type Journey = {
  events: JourneyEvent[]; now: JourneyEvent[]; built_at: number | null; seconds: number | null;
  counts: { phases: number; eras: number; firsts: number; now: number };
  rules: { events: string; phase_plays: string };
};

export type DiscoverHome = {
  ready: { releases: boolean; journey: boolean }; releases: Releases | null; journey: Journey | null;
  /** T47: played not owned, missing tracks and the wishlist, counted; the wishlist's keys. */
  parts: DiscoverParts; wished: string[];
};

export type Moment = {
  id: string; type: string; date: string; label: string; title: string; body: string; plays: NumParams; value: number;
};

export type Story = {
  subject: { param: keyof StorySubject; value: string | number; kind: 'artist' | 'album' | 'track' | 'style'; name: string;
    sub: string | null; page: Record<string, string | number> | null };
  plays: number; first: string | null; last: string | null; today: string; timezone: string;
  moments: Moment[]; phases: JourneyEvent[]; rules: { plays: string; phase_plays: string };
};

export type DiscoverRows = {
  metric: string; params: NumParams; kind: string; unit: string; offset: number; limit: number; total: number;
  number: string; lines: NumberLine[] | null; items: (ListenRow & { source_name?: string })[] | null;
  timezone: string | null; name: string | null;
};

export const DISCOVER_API = '/api/discover';
export const STORY = '/discover/story';

/** A story's page: /discover/story?artist_key=302. */
export const storyHref = (s: StorySubject) => `${STORY}${numQuery(s as NumParams)}`;
export const storyApi = (query: string) => `/api/discover/story${query}`;

/** A story's plays (all of them, or a moment's): its number page. */
export const playsNum = (s: StorySubject | NumParams, extra: NumParams = {}) => numHref('discover.plays', { ...(s as NumParams), ...extra });

/** The rows page a DISCOVER number's "All N rows" opens: /discover/rows/<metric>?<params>. */
export const rowsApi = (metric: string, query: string) => `/api/discover/rows/${metric}${query}`;

// --- T47: played not owned, missing tracks, the wishlist ---------------------------------------------------------------

/** What a wish is: an artist, an album or a track, and the list it was added from. */
export type WishKind = 'artist' | 'album' | 'track';
export type WishOrigin = 'unowned' | 'gaps' | 'releases';
export type WishItem = { kind: WishKind; artist: string; title?: string | null; album?: string | null; mbid?: string | null; origin: WishOrigin };

/** An artist, album or song played and not owned (jimbo-dj's pages.missing), with its plays' params and wishlist key. */
export type Unowned = {
  kind: WishKind; key: string; name: string; artist: string | null; plays: number; artist_in_library: boolean;
  first?: number; last?: number; params: NumParams; wish: string;
};

export type UnownedPage = {
  artists: Unowned[]; albums: Unowned[]; tracks: Unowned[]; limit: number;
  totals: { artists: number; albums: number; tracks: number; plays: number }; rules: { unowned: string }; wished: string[];
};

export type AlbumState = 'gaps' | 'complete' | 'no_match' | 'not_found' | 'not_checked';

export type ReleaseTrack = {
  disc: number; position: number | null; number: string | null; title: string; recording: string | null;
  length_ms: number | null; owned_by: number | null; how: 'title' | 'position' | null;
};
export type Gap = ReleaseTrack & { album_key: number; album: string; artist: string; mbid: string; wish: string };

export type AlbumCheck = {
  album_key: number; album: string; artist: string; mbid: string | null; state: AlbumState; tracks_owned: number;
  tracks_release: number | null; missing: number; release_title: string | null; checked_at: number | null;
  tracks: ReleaseTrack[] | null; gaps: Gap[];
};

export type AlbumCounts = Record<AlbumState, number> & { albums: number; missing: number };

export type JobInfo = { id: string; label: string; when: string; owned: boolean; on: boolean; next: number | null;
  last: { started_at: number; ok: boolean; note: string } | null };

export type TracksPage = {
  albums: AlbumCheck[]; counts: AlbumCounts; rules: { albums: string; gaps: string; job: string }; job: JobInfo;
  musicbrainz: boolean; wished: string[];
};

export type Wish = {
  key: string; kind: WishKind; artist: string; title: string | null; album: string | null; mbid: string | null;
  origin: WishOrigin; listed: boolean; added_at: number; reason: string; changed_at: number;
};

export type WishChange = {
  id: number; at: number; key: string; action: 'add' | 'remove' | 'undo'; reason: string; undoes: number | null;
  undone_by: number | null; run_id: number | null; kind: WishKind | null; what: string;
};

export type WishlistPage = {
  items: Wish[]; total: number; kinds: Record<WishKind, number>; origins: Record<WishOrigin, number>;
  changes: WishChange[]; changes_total: number; actions: Record<'add' | 'remove' | 'undo', number>;
  rules: { wishlist: string; changes: string };
};

export type DiscoverParts = {
  unowned: UnownedPage['totals'] | null; albums: AlbumCounts; wishlist: number;
};

/** What a wishlist change answers: its note, for the toast. */
export type Noted = { note: string };

export const UNOWNED = '/discover/unowned';
export const TRACKS = '/discover/tracks';
export const WISHLIST = '/discover/wishlist';
export const WISHLIST_API = '/api/discover/wishlist';

/** T47: a wishlist change (add, remove, undo): POSTed with its reason; the answer's note goes in a toast. */
export const wishPost = (url: string, body: object) => post<Noted>(url, body);
