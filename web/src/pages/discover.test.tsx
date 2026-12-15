import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { Shell } from '../App';
import { parseRoute } from '../app/route';
import { playsNum, storyHref } from '../app/discover';
import ANSWERS from './numbers.answers.json';
import { findSection, section } from '../test/find';

// T46: DISCOVER on the fixture's answers with its caches (scripts/numbers_answers.py, build(discover=True)): invented
// rows, never real data.
const answers = ANSWERS as Record<string, unknown>;
const ALL = (answers['/api/modules'] as { modules: { id: string }[] }).modules;

const posts: { url: string; body: Record<string, unknown> }[] = [];

function open(path: string, on: (id: string) => boolean = () => true) {
  const modules = { modules: ALL.map((m) => ({ ...m, on: on(m.id) })) };
  posts.length = 0;
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') {  // T47: a wishlist change, answered as the API does
      posts.push({ url, body: JSON.parse(String(init.body)) });
      return { ok: true, status: 200, json: async () => ({ ok: true, note: 'Changed.' }) };
    }
    const data = url === '/api/modules' ? modules : answers[url];
    return data === undefined ? { ok: false, status: 404, json: async () => ({}) } : { ok: true, status: 200, json: async () => data };
  }));
  window.history.replaceState(null, '', path);
  return render(<Shell />);
}

const hrefs = (el: HTMLElement) => within(el).queryAllByRole('link').map((a) => a.getAttribute('href'));

beforeEach(() => { window.scrollTo = vi.fn() as unknown as typeof window.scrollTo; });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('DISCOVER (T46)', () => {
  it('routes a story, a rows page and a number page to DISCOVER', () => {
    expect(parseRoute('/discover/story?artist_key=302')).toEqual({ page: 'module', module: 'D', sub: 'story' });
    expect(parseRoute('/discover/rows/plays')).toEqual({ page: 'module', module: 'D', sub: 'rows', ref: 'discover.plays' });
    expect(parseRoute('/discover/n/events')).toEqual({ page: 'module', module: 'D', sub: 'number', ref: 'discover.events' });
    expect(storyHref({ style: 'Dark Ambient' })).toBe('/discover/story?style=Dark+Ambient');
    expect(playsNum({ artist_key: 302 }, { period: '2026' })).toBe('/discover/n/plays?artist_key=302&period=2026');
  });

  it('lists new releases out now, coming soon and owned, each with its artist and its plays', async () => {
    open('/discover');
    const out = await findSection('Out now');
    expect(within(out).getByText('Night Ferry')).toBeTruthy();
    expect(within(out).getByRole('link', { name: 'The Paper Lanterns' }).getAttribute('href')).toBe('/library/artist/302');
    expect(hrefs(out)).toContain('/discover/n/plays?artist=paperlanterns');
    const owned = await findSection('Already in your library');
    expect(within(owned).getByRole('link', { name: 'Low Tide Radio (Deluxe Edition)' }).getAttribute('href')).toBe('/library/album/202');
    expect(within(await findSection('Coming soon')).getByText('Spring Tide')).toBeTruthy();
    expect(hrefs(document.body)).toEqual(expect.arrayContaining([
      '/discover/n/releases?list=out_now', '/discover/n/followed', '/discover/n/followed?due=true']));
  });

  it('shows the journey: each event opens its story, a genre family its events', async () => {
    open('/discover');
    const j = await findSection('The journey');
    expect(within(j).getByRole('link', { name: 'Your first Low Tide Radio binge' }).getAttribute('href')).toBe('/discover/story?album_key=202');
    expect(within(j).getByRole('link', { name: 'We are living in the Dark Ambient Years' }).getAttribute('href')).toBe('/discover/story?style=Dark+Ambient');
    expect(within(j).getByRole('link', { name: 'Your first big rock phase' }).getAttribute('href')).toBe('/discover/n/events?kind=family&key=Rock');
    expect(hrefs(document.body)).toEqual(expect.arrayContaining(['/discover/n/events?event=phase', '/discover/n/events?scale=era']));
  });

  it("tells a story: every moment opens its own plays", async () => {
    open('/discover/story?artist_key=302');
    expect(await screen.findByRole('heading', { level: 1, name: 'The Paper Lanterns' })).toBeTruthy();
    const moments = await findSection('Moments');
    const streak = within(moments).getByRole('link', { name: '3 days in a row' }).getAttribute('href')!;
    // A streak's days are a span (start and end; the answers file keeps its keys sorted).
    expect(streak).toMatch(/^\/discover\/n\/plays\?artist_key=302&(start=\d+&end=\d+|end=\d+&start=\d+)$/);
    expect(hrefs(document.body)).toContain('/library/artist/302');
    expect(within(await findSection('Phases and firsts')).getByRole('link', { name: 'Your first Low Tide Radio binge' })).toBeTruthy();
  });

  it("links LIBRARY's and TAGS' pages to the story only while DISCOVER is on", async () => {
    open('/library/artist/301');
    expect((await screen.findByRole('link', { name: 'Its story' })).getAttribute('href')).toBe('/discover/story?artist_key=301');
    cleanup();
    open('/tags/style/Dark%20Ambient');
    expect((await screen.findByRole('link', { name: 'Its story' })).getAttribute('href')).toBe('/discover/story?style=Dark+Ambient');
    cleanup();
    open('/library/artist/301', (id) => id !== 'D');
    expect(await screen.findByRole('heading', { level: 1, name: 'Kollektiv Nord' })).toBeTruthy();
    expect(screen.queryByRole('link', { name: 'Its story' })).toBeNull();
  });

  it('lists every row behind a number, and DISCOVER off is no page at all', async () => {
    open('/discover/rows/events');
    expect(await screen.findByRole('link', { name: 'Your first Low Tide Radio binge' })).toBeTruthy();
    cleanup();
    open('/discover', (id) => id !== 'D');
    expect(await screen.findByText('No such page')).toBeTruthy();
  });
});

// T47: played not owned, missing tracks and the wishlist, on the same answers (scripts/numbers_answers.py: the release
// track lists loaded, three adds, a remove and its undo).
describe('DISCOVER parts (T47)', () => {
  it('routes the three pages and counts each part on /discover, every count a number page', async () => {
    expect(parseRoute('/discover/unowned')).toEqual({ page: 'module', module: 'D', sub: 'unowned' });
    expect(parseRoute('/discover/tracks')).toEqual({ page: 'module', module: 'D', sub: 'tracks' });
    expect(parseRoute('/discover/wishlist')).toEqual({ page: 'module', module: 'D', sub: 'wishlist' });
    open('/discover');
    const next = await findSection('Where to go next');
    expect(hrefs(next)).toEqual(expect.arrayContaining([
      '/discover/unowned', '/discover/tracks', '/discover/wishlist', '/discover/n/unowned?kind=artist',
      '/discover/n/unowned_plays', '/discover/n/gaps', '/discover/n/albums?state=gaps', '/discover/n/wishlist']));
    expect(within(next).getByRole('link', { name: /^2 tracks/ }).getAttribute('href')).toBe('/discover/n/gaps');
  });

  it('adds a new release to the wishlist only with a reason; one already on it says so', async () => {
    open('/discover');
    const out = await findSection('Out now');
    expect(within(out).getByText('On the wishlist')).toBeTruthy();  // Night Ferry: added, removed, undone
    const soon = await findSection('Coming soon');
    const add = within(soon).getByRole('button', { name: 'Add Spring Tide by The Paper Lanterns to the wishlist' });
    expect((add as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('Reason for adding'), { target: { value: 'Next spring' } });
    fireEvent.click(add);
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toEqual({ url: '/api/discover/wishlist', body: {
      kind: 'album', artist: 'The Paper Lanterns', title: 'Spring Tide', mbid: '00000000-0000-4000-9000-000000000403',
      origin: 'releases', reason: 'Next spring' } });
  });

  it("lists what you played and don't own, each with its plays and the way onto the wishlist", async () => {
    open('/discover/unowned');
    expect(await screen.findByRole('heading', { level: 1, name: 'Played, not owned' })).toBeTruthy();
    const artists = await findSection('Artists');
    expect(within(artists).getByRole('link', { name: 'Marram Grass' }).getAttribute('href')).toBe('/discover/story?artist=marramgrass');
    expect(hrefs(artists)).toContain('/discover/n/unowned_plays?artist=marramgrass');
    const albums = section('Albums');
    expect(within(albums).getByText('On the wishlist')).toBeTruthy();  // Shore Lines
    expect(hrefs(albums)).toContain('/discover/n/unowned_plays?album=adavey%7Cliveatthehall');
    expect(within(albums).getByText('artist in your library', { exact: false })).toBeTruthy();
    fireEvent.change(screen.getByLabelText('Reason for adding'), { target: { value: 'Heard it live' } });
    fireEvent.click(within(albums).getByRole('button', { name: 'Add Live at the Hall by Ada Vey to the wishlist' }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0].body).toEqual({ kind: 'album', artist: 'Ada Vey', title: 'Live at the Hall', origin: 'unowned',
      reason: 'Heard it live' });
  });

  it('checks each album against its release: the missing tracks, and the albums with no match say so', async () => {
    open('/discover/tracks');
    const low = await findSection('Low Tide Radio');
    expect(within(low).getByRole('link', { name: /^2 tracks of 4 missing/ }).getAttribute('href')).toBe('/discover/n/gaps?album_key=202');
    expect(within(low).getByText('Paper Boats')).toBeTruthy();
    expect(within(low).getByText('On the wishlist')).toBeTruthy();
    expect(within(low).getByRole('button', { name: 'Add Lighthouse (Reprise) by The Paper Lanterns to the wishlist' })).toBeTruthy();
    const unchecked = section('Not checked');
    expect(within(unchecked).getAllByText('No MusicBrainz match').length).toBeGreaterThan(0);  // Ringbahn: no release ID (T48: Tidal Atlas too)
    expect(within(unchecked).getByText('Not in MusicBrainz')).toBeTruthy();  // Quiet Engines: MusicBrainz has none
    expect(hrefs(document.body)).toEqual(expect.arrayContaining(['/discover/n/albums?state=no_match', '/discover/n/albums?state=not_found']));
  });

  it('shows the wishlist and every change; removing and undoing need a reason', async () => {
    open('/discover/wishlist');
    const on = await findSection('On the wishlist');
    expect(within(on).getByRole('link', { name: 'Shore Lines by Marram Grass' })).toBeTruthy();
    const changes = section('Changes');
    expect(within(changes).getByText('#5 undid #4: Night Ferry by The Paper Lanterns')).toBeTruthy();
    expect(within(changes).getByText('undone by #5')).toBeTruthy();
    const undo = within(changes).getByRole('button', { name: 'Undo change #5' }) as HTMLButtonElement;
    expect(undo.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('Reason for removing or undoing'), { target: { value: 'Got it' } });
    fireEvent.click(within(on).getByRole('button', { name: 'Remove Shore Lines by Marram Grass from the wishlist' }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toEqual({ url: '/api/discover/wishlist/remove', body: { key: 'album:marramgrass|shorelines', reason: 'Got it' } });
    fireEvent.click(undo);
    await waitFor(() => expect(posts).toHaveLength(2));
    expect(posts[1]).toEqual({ url: '/api/discover/wishlist/undo/5', body: { reason: 'Got it' } });
  });
});

describe('DISCOVER: neighbours, today and the gate (T48)', () => {
  it('routes the neighbours page', () => {
    expect(parseRoute('/discover/neighbours?artist_key=302')).toEqual({ page: 'module', module: 'D', sub: 'neighbours' });
  });

  it("lists an artist's neighbours by sound and by MusicBrainz, each with why and where it opens", async () => {
    open('/discover/neighbours?artist_key=302');
    const rel = await findSection('By MusicBrainz');
    expect(within(rel).getByRole('link', { name: 'Ada Vey' }).getAttribute('href')).toBe('/library/artist/303');
    expect(within(rel).getByRole('link', { name: 'Marram Grass' }).getAttribute('href')).toBe('/discover/story?artist=marramgrass');
    expect(within(rel).getAllByText(/A member/).length).toBeGreaterThan(0);
    expect(within(rel).getAllByText(/Also on Harbour House/).length).toBeGreaterThan(0);
    const sound = await findSection('By sound');
    expect(hrefs(sound).some((h) => h?.startsWith('/discover/n/neighbours?artist_key=302'))).toBe(true);
  });

  it("a style's neighbours say MusicBrainz relates artists, not styles", async () => {
    open('/discover/neighbours?style=Dark+Ambient');
    expect(within(await findSection('By MusicBrainz')).getByText('MusicBrainz relates artists, not styles.')).toBeTruthy();
  });

  it('shows the album of the day and the dig on /discover, and DISCOVER gate with its three checks', async () => {
    open('/discover');
    const today = await findSection('Today');
    expect(within(today).getByRole('link', { name: 'Tidal Atlas' }).getAttribute('href')).toBe('/library/album/206');
    expect(hrefs(today)).toContain('/discover/n/day_plays');
    await screen.findByText('A week of jobs');
    const gate = screen.getByText('The same as jimbo-dj on the copy day').closest('section') as HTMLElement;
    expect(within(gate).getByText('Every number and wishlist change accounted for')).toBeTruthy();
    expect(within(gate).getAllByText("Cut-over 8 hasn't copied DISCOVER's caches yet.").length).toBeGreaterThan(0);
  });
});
