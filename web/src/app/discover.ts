import { numHref, numQuery, type NumberLine, type NumParams } from './numbers';
import type { ListenRow } from './history';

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

export type DiscoverHome = { ready: { releases: boolean; journey: boolean }; releases: Releases | null; journey: Journey | null };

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
