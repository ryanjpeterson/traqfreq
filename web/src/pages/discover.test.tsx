import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import { Shell } from '../App';
import { parseRoute } from '../app/route';
import { playsNum, storyHref } from '../app/discover';
import ANSWERS from './numbers.answers.json';
import { findSection } from '../test/find';

// T46: DISCOVER on the fixture's answers with its caches (scripts/numbers_answers.py, build(discover=True)): invented
// rows, never real data.
const answers = ANSWERS as Record<string, unknown>;
const ALL = (answers['/api/modules'] as { modules: { id: string }[] }).modules;

function open(path: string, on: (id: string) => boolean = () => true) {
  const modules = { modules: ALL.map((m) => ({ ...m, on: on(m.id) })) };
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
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
