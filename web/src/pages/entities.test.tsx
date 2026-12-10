import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Shell } from '../App';
import { CORE_ONLY } from '../app/api';
import { parseRoute } from '../app/route';
import { listHref, parseListQuery, playsHref } from '../app/entities';
import ANSWERS from './entities.answers.json';
import { barLabels, chart, findSection, listRows, rowTitle, section, trackRows, whole } from '../test/find';

// The API's answers on the fixture (invented rows), generated from traqfreq itself.
const A = ANSWERS as Record<string, any>;  // eslint-disable-line @typescript-eslint/no-explicit-any
const MODULES = { modules: CORE_ONLY };

function api(answers: Record<string, unknown>) {
  const f = vi.fn(async (url: string) => {
    if (answers[url] === 404) return { ok: false, status: 404, json: async () => ({}) };
    if (!(url in answers)) return { ok: false, status: 503, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => answers[url] };
  });
  vi.stubGlobal('fetch', f);
  return f;
}

function open(path: string) {
  window.history.replaceState(null, '', path);
  return render(<Shell />);
}

beforeEach(() => { window.scrollTo = vi.fn() as unknown as typeof window.scrollTo; });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('routes', () => {
  it('routes the lists, the pages and the listens to LIBRARY', () => {
    expect(parseRoute('/library/albums')).toEqual({ page: 'module', module: 'L', sub: 'albums' });
    expect(parseRoute('/library/artists?sort=name')).toEqual({ page: 'module', module: 'L', sub: 'artists' });
    expect(parseRoute('/library/album/202')).toEqual({ page: 'module', module: 'L', sub: 'album', key: 202 });
    expect(parseRoute('/library/artist/302/')).toEqual({ page: 'module', module: 'L', sub: 'artist', key: 302 });
    expect(parseRoute('/library/track/101')).toEqual({ page: 'module', module: 'L', sub: 'track', key: 101 });
    expect(parseRoute('/library/plays?album=202')).toEqual({ page: 'module', module: 'L', sub: 'plays' });
    expect(parseRoute('/library/track/abc')).toEqual({ page: 'notFound' });
  });
  it('writes list and listens addresses', () => {
    expect(listHref('albums')).toBe('/library/albums');
    expect(listHref('artists', 'name', 50)).toBe('/library/artists?sort=name&offset=50');
    expect(parseListQuery('?sort=year&offset=x')).toEqual({ sort: 'year', offset: 0 });
    expect(parseListQuery('?sort=colour')).toEqual({ sort: 'plays', offset: 0 });
    expect(playsHref('album=202', { source: 'plex', offset: 0 })).toBe('/library/plays?album=202&source=plex');
  });
});

describe('album and artist lists', () => {
  it('lists albums with tracks and plays, each opening its rows and its page (W3)', async () => {
    api({ '/api/modules': MODULES, '/api/library/albums?sort=plays': A['/api/library/albums?sort=plays'] });
    open('/library/albums');
    const list = await findSection('Albums');
    const items = listRows(list);
    expect(items).toHaveLength(3);
    expect(within(items[0]).getByRole('link', { name: 'Ringbahn' }).getAttribute('href')).toBe('/library/album/201');
    expect(within(items[0]).getByRole('link', { name: '2 tracks, about this number' }).getAttribute('href')).toBe('/library/n/tracks?album_key=201');
    expect(within(items[0]).getByRole('link', { name: '4 plays, about this number' }).getAttribute('href'))
      .toBe('/library/n/plays?album_key=201');
    expect(screen.getByRole('link', { name: 'About this number' }).getAttribute('href')).toBe('/library/n/albums');
    expect(items[0].textContent).toContain('Kollektiv Nord · 2019 · added 1 Mar 2025');
    expect(screen.getByText('3 albums in all, most plays first. Showing 1 to 3.')).toBeTruthy();
    const sort = screen.getByRole('navigation', { name: 'Order' });
    expect(within(sort).getByRole('button', { name: 'Most plays' }).getAttribute('aria-pressed')).toBe('true');
    const rules = section('Rules');
    expect(rules.textContent).toContain('SUM(plays_of) over its live tracks');
    expect(rules.textContent).toContain('plays, most first');
    await userEvent.click(within(sort).getByRole('button', { name: 'By name' }));
    expect(window.location.pathname + window.location.search).toBe('/library/albums?sort=name');
  });

  it('sorts artists by name and opens an artist page on click, without a page load', async () => {
    const f = api({
      '/api/modules': MODULES, '/api/library/artists?sort=name': A['/api/library/artists?sort=name'],
      '/api/library/artist/302': A['/api/library/artist/302'],
    });
    open('/library/artists?sort=name');
    const list = await findSection('Artists');
    expect(listRows(list).map((row) => row.querySelector('a')!.textContent))
      .toEqual(['Ada Vey', 'Kollektiv Nord', 'The Paper Lanterns']);
    expect(screen.getByRole('button', { name: 'By name' }).getAttribute('aria-pressed')).toBe('true');
    await userEvent.click(within(list).getByRole('link', { name: 'The Paper Lanterns' }));
    expect(window.location.pathname).toBe('/library/artist/302');
    expect(await screen.findByRole('heading', { name: 'The Paper Lanterns' })).toBeTruthy();
    expect(f).toHaveBeenCalledWith('/api/library/artist/302');
  });
});

describe('album page', () => {
  const answers = { '/api/modules': MODULES, '/api/library/album/202': A['/api/library/album/202'] };
  it('lists tracks in disc and track order, each title opening its track page', async () => {
    api(answers);
    open('/library/album/202');
    expect(await screen.findByRole('heading', { name: 'Low Tide Radio' })).toBeTruthy();
    const rows = trackRows();
    expect(rows.map(rowTitle)).toEqual(['Static Gulls', 'Harbour Lights']);
    expect(rows[0].textContent).toContain('disc 1');
    expect(rows[1].textContent).toContain('disc 2');
    expect(screen.getByRole('link', { name: 'Harbour Lights' }).getAttribute('href')).toBe('/library/track/103');
    expect(rows[1].textContent).toContain('5B');
    expect(screen.getByRole('link', { name: 'The Paper Lanterns' }).getAttribute('href')).toBe('/library/artist/302');
  });
  it("gives jimbo-dj's year with its rule, Plex's year beside it, and MusicBrainz as cached", async () => {
    api(answers);
    open('/library/album/202');
    const facts = await findSection('The album');
    expect(within(facts).getByText('2020')).toBeTruthy();
    expect(within(facts).getByText('2021')).toBeTruthy();
    expect(facts.textContent).toContain("MusicBrainz's first release year");
    expect(within(facts).getByRole('link', { name: '3 plays, about this number' }).getAttribute('href')).toBe('/library/n/plays?album_key=202');
    expect(within(facts).getByRole('link', { name: '2020' }).getAttribute('href')).toBe('/history/wrapped?period=2020');
    expect(within(facts).getByText('8 min')).toBeTruthy();
    const mb = section('MusicBrainz');
    expect(within(mb).getByText('1 Oct 2020')).toBeTruthy();
    expect(screen.getByText(/album art \(jimbo-dj fetches it from Plex\)/)).toBeTruthy();
  });
  it('shows its listens by source and year as bars with a summary (L6), each opening its number', async () => {
    api(answers);
    open('/library/album/202');
    const card = await findSection('Listens');
    expect(within(card).getAllByRole('link', { name: '2 plays, about this number' }).map((a) => a.getAttribute('href'))).toContain('/library/n/listens?album=202');
    expect(within(card).getByText(whole('2 sources; most from Plex, 1 play.'))).toBeTruthy();
    const sources = chart(card, 'By source');
    expect(barLabels(sources)).toHaveLength(2);
    expect(within(sources).getAllByRole('link')[1].getAttribute('href')).toBe('/library/n/listens?album=202&source=spotify');
    expect(within(chart(card, 'By year')).getAllByRole('link')[0].getAttribute('href')).toBe('/library/n/listens?album=202&year=2026');
    expect(within(card).getByText(whole('1 year; most in 2026, 2 plays.'))).toBeTruthy();
    expect(within(card).getByText(whole('first 1 Nov 2026, last 2 Nov 2026'))).toBeTruthy();  // in America/Denver
  });
  it('says when there is no such album', async () => {
    api({ '/api/modules': MODULES, '/api/library/album/204': 404 });
    open('/library/album/204');
    expect(await screen.findByText(/No live album has this key/)).toBeTruthy();
  });
});

describe('artist page', () => {
  it('shows tracks, plays, albums and top songs, each with its rule', async () => {
    api({ '/api/modules': MODULES, '/api/library/artist/302': A['/api/library/artist/302'] });
    open('/library/artist/302');
    const facts = await findSection('The artist');
    expect(within(facts).getByRole('link', { name: '2 tracks, about this number' }).getAttribute('href'))
      .toBe('/library/n/tracks?artist=302&name=The+Paper+Lanterns');
    expect(within(facts).getByRole('link', { name: '3 plays, about this number' }).getAttribute('href'))
      .toBe('/library/n/plays?artist=302&name=The+Paper+Lanterns');
    const albums = section('Albums');
    expect(within(albums).getByRole('link', { name: 'Low Tide Radio' }).getAttribute('href')).toBe('/library/album/202');
    expect(screen.getByText(whole('1 album of its own, and on 0 of other people\'s.'))).toBeTruthy();
    expect(trackRows(section('Top songs')).map(rowTitle)).toEqual(['Static Gulls', 'Harbour Lights']);
    expect(screen.getByText(/every copy's plays_of added up/)).toBeTruthy();
    expect(screen.getAllByRole('link', { name: '2 plays, about this number' }).map((a) => a.getAttribute('href'))).toContain('/library/n/listens?artist=302');
  });
});

describe('track page', () => {
  const answers = { '/api/modules': MODULES, '/api/library/track/101': A['/api/library/track/101'] };
  it('shows plays_of with Plex and history beside it, file facts and analysis', async () => {
    api(answers);
    open('/library/track/101');
    expect(await screen.findByRole('heading', { name: 'Westkreuz' })).toBeTruthy();
    const plays = section('Plays');
    expect(within(plays).getAllByText('3 plays')).toHaveLength(2);  // plays_of, and Plex's
    expect(within(plays).getByRole('link', { name: '3 plays, about this number' }).getAttribute('href')).toBe('/library/n/plex_plays?track=101');
    expect(within(plays).getAllByRole('link', { name: '1 play, about this number' })[0].getAttribute('href')).toBe('/library/n/listens?track=101');
    const file = section('File');
    expect(within(file).getByText('1,011 kbps')).toBeTruthy();
    expect(within(file).getByText('39.4 MB')).toBeTruthy();
    expect(within(file).getByText('/srv/music/Kollektiv Nord/Ringbahn/01 Westkreuz.flac')).toBeTruthy();
    expect(screen.getByText('Analysed at version 2, the current one.')).toBeTruthy();
    const an = section("Analysis (jimbo-dj's analyzer)");
    expect(within(an).getByText('A minor')).toBeTruthy();
    expect(within(an).getByText('-7.1 LUFS')).toBeTruthy();
    // TX4: each mood opens its tag page.
    expect(within(an).getByRole('link', { name: 'party' }).getAttribute('href')).toBe('/tags/mood/party');
    expect(within(an).getByRole('link', { name: 'happy' }).getAttribute('data-tag')).toBe('mood');
    expect(screen.queryByText('Other copies of this song')).toBeNull();
    expect(screen.getByRole('link', { name: 'Ringbahn' }).getAttribute('href')).toBe('/library/album/201');
  });
  it("lists the song's other copies, and says a removed track is removed", async () => {
    const t = A['/api/library/track/101'];
    const copy = {
      ...t, kind: 'live', live: false, track: { ...t.track, rating_key: 107, title: 'Westkreuz (Live)', removed_at: '2026-11-05T02:00:00Z' },
      song: { ...t.song, copies: 2, history: { ...t.history, plays: 2 },
        versions: [{ rating_key: 101, title: 'Westkreuz', album: 'Ringbahn', album_key: 201, artist: 'Kollektiv Nord', year: 2019, kind: null, plays: 3 }] },
      rows: { plays: 'track=107', song: 'track=107&song=true' },
    };
    api({ '/api/modules': MODULES, '/api/library/track/107': copy });
    open('/library/track/107');
    const song = await findSection('Other copies of this song');
    expect(within(song).getByRole('link', { name: 'Westkreuz' }).getAttribute('href')).toBe('/library/track/101');
    expect(song.textContent).toContain('Ringbahn · 2019 · original');
    expect(within(song).getByRole('link', { name: '2 plays, about this number' }).getAttribute('href')).toBe('/library/n/listens?track=107&song=true');
    expect(within(song).getByRole('link', { name: '3 plays, about this number' }).getAttribute('href')).toBe('/library/n/plays?track=101');
    expect(screen.getByText('Track · live')).toBeTruthy();
    expect(screen.getByText(/Removed 5 Nov 2026/)).toBeTruthy();
  });
});

describe('listens page', () => {
  it("lists an artist's listens with the rule, sources to pick from and track links", async () => {
    api({ '/api/modules': MODULES, '/api/library/plays?artist=302': A['/api/library/plays?artist=302'] });
    open('/library/plays?artist=302');
    expect(await screen.findByRole('heading', { name: 'Listens of The Paper Lanterns' })).toBeTruthy();
    expect(screen.getByText('2 plays in all, newest first. Showing 1 to 2.')).toBeTruthy();
    expect(screen.getByText(/match key starts with its normalised name/)).toBeTruthy();
    expect(screen.getByRole('button', { name: 'All sources' }).getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByRole('link', { name: 'Static Gulls (Remastered 2024)' }).getAttribute('href')).toBe('/library/track/104');
    expect(screen.getByRole('link', { name: 'Back to the artist' }).getAttribute('href')).toBe('/library/artist/302');
    await userEvent.click(screen.getByRole('button', { name: 'Spotify' }));
    expect(window.location.pathname + window.location.search).toBe('/library/plays?artist=302&source=spotify');
  });
});

describe('links from T10', () => {
  it("each track row's title opens its track page; an artist's rows open its page", async () => {
    const row = A['/api/library/track/101'].track;
    api({
      '/api/modules': MODULES,
      '/api/library/tracks?artist_key=301': {
        filters: {}, sort: 'artist', total: 1, limit: 50, offset: 0, rule: 'tracks WHERE removed_at IS NULL', params: [],
        plays_rule: 'plays_of', rows: [{ ...row, analysis_status: 'ok', analysis_version: 2, camelot: '8A', bpm: 128, plays: 3, history_plays: 1, last_played: null }],
      },
    });
    open('/library/tracks?artist_key=301&name=Kollektiv+Nord');
    expect((await screen.findByRole('link', { name: 'Westkreuz' })).getAttribute('href')).toBe('/library/track/101');
    expect(screen.getByRole('link', { name: 'Artist page' }).getAttribute('href')).toBe('/library/artist/301');
  });
});
