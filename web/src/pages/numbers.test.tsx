import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import { Shell } from '../App';
import { parseRoute } from '../app/route';
import { historyNum, libraryNum, numHref, playlistNum, rowsToNumber } from '../app/numbers';
import ANSWERS from './numbers.answers.json';
import { barLabels, findSection } from '../test/find';

// The fixture's answers (scripts/numbers_answers.py): invented rows, never real data.
const answers = ANSWERS as Record<string, unknown>;
const MODULES = { modules: (answers['/api/modules'] as { modules: { id: string }[] }).modules.map((m) => ({ ...m, on: true })) };

function open(path: string) {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    const data = url === '/api/modules' ? MODULES : answers[url];
    return data === undefined ? { ok: false, status: 404, json: async () => ({}) } : { ok: true, status: 200, json: async () => data };
  }));
  window.history.replaceState(null, '', path);
  return render(<Shell />);
}

beforeEach(() => { window.scrollTo = vi.fn() as unknown as typeof window.scrollTo; });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('PX number pages (TX1)', () => {
  it('builds and parses number URLs; a rows page maps back to its number', () => {
    expect(numHref('history.plays', { period: '2024', source: undefined })).toBe('/history/n/plays?period=2024');
    expect(numHref('history.plays')).toBe('/history/n/plays');
    expect(parseRoute('/history/n/plays')).toEqual({ page: 'module', module: 'H', sub: 'number', ref: 'history.plays' });
    expect(parseRoute('/library/n/tracks').page).toBe('module');
    expect(parseRoute('/history/n/').page).toBe('notFound');
    expect(historyNum({ status: 'duplicate', source: 'plex', offset: 50 })).toBe('/history/n/duplicates?source=plex');
    expect(historyNum({ status: 'any' })).toBe('/history/n/listens');
    expect(rowsToNumber('/history/listens?status=repeat&source=plex&offset=50')).toBe('/history/n/repeats?source=plex');
    expect(rowsToNumber('/history/listens?status=play&artist=a&name=A')).toBe('/history/n/plays?artist=a&name=A');
    // TX2: LIBRARY's rows pages map back too; their order isn't a filter.
    expect(rowsToNumber('/library/tracks?codec=flac&sort=plays&offset=50')).toBe('/library/n/tracks?codec=flac');
    expect(rowsToNumber('/library/tracks?played=true&sort=plex_plays')).toBe('/library/n/plex_plays?played=true');
    expect(rowsToNumber('/library/plays?album=201&source=plex')).toBe('/library/n/listens?album=201&source=plex');
    expect(rowsToNumber('/library/albums?sort=name')).toBe('/library/n/albums');
    expect(rowsToNumber('/library/playlists/rows?ref=x&line=a&which=got')).toBe('/library/n/playlist_tracks?ref=x&line=a&which=got');
    expect(rowsToNumber('/library/junction/rows?b=x')).toBeNull();
    expect(libraryNum('library.plays', 'artist_key=301&heard=true&sort=plays', { name: 'K' })).toBe('/library/n/plays?artist_key=301&heard=true&name=K');
    expect(playlistNum('night-lines', '', 'picked')).toBe('/library/n/playlist_tracks?ref=night-lines&which=picked');
  });

  it('shows the value, how it is counted, the first rows, the rows over time and what is in them', async () => {
    open('/history/n/plays');
    const a = answers['/api/numbers/history.plays'] as {
      value: number; rule: string; rows: { href: string; total: number }; periods: { href: string }[];
      facets: Record<string, { href: string }[]>;
    };
    expect(await screen.findByRole('heading', { level: 1, name: 'Plays' })).toBeTruthy();
    // The value is the one link to all its rows.
    expect(screen.getAllByRole('link').some((l) => l.getAttribute('href') === a.rows.href)).toBe(true);
    const how = await findSection("How it's counted");
    expect(within(how).getByText(a.rule)).toBeTruthy();
    expect(within(how).getByText('Show the query')).toBeTruthy();
    const rows = await findSection('The rows');
    expect(within(rows).getByRole('link', { name: `All ${a.rows.total} rows` }).getAttribute('href')).toBe(a.rows.href);
    const time = await findSection('Over time');
    // A bar per period (the chart's list view, L6); a column opens its number page (the readout's link).
    expect(barLabels(time)).toEqual(['2025', '2026']);
    expect([...time.querySelectorAll('a')].map((l) => l.getAttribute('href')).every((h) => a.periods.some((p) => p.href === h))).toBe(true);
    const artists = await findSection('Artists in these rows');
    expect([...artists.querySelectorAll('a')].map((l) => l.getAttribute('href'))).toEqual(a.facets.artist.map((x) => x.href));
    const elsewhere = await findSection('Elsewhere');
    expect(within(elsewhere).getByRole('link', { name: 'HISTORY' }).getAttribute('href')).toBe('/history');
  });

  it('names its params in the heading', async () => {
    open('/history/n/plays?period=2026');
    expect(await screen.findByRole('heading', { level: 1, name: 'Plays · 2026' })).toBeTruthy();
  });

  it('is Not found for a number that is not in the registry', async () => {
    open('/history/n/nothing');
    expect(await screen.findByRole('heading', { level: 1, name: 'No such page' })).toBeTruthy();
  });

  it('opens from the rows page: About this number', async () => {
    open('/history/listens?status=play');
    expect((await screen.findByRole('link', { name: 'About this number' })).getAttribute('href')).toBe('/history/n/plays');
  });
});
