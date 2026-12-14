import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import { Shell } from '../App';
import { CORE_ONLY } from '../app/api';
import { rowText, unixUtc } from '../app/cutovers';
import ANSWERS from './cutovers.answers.json';

// T30: GET /api/cutovers on the fixture (invented rows), from scripts/cutovers_answers.py: before the copy; after the
// copy and one sync from the Plex stand-in ("clean"); and after a write on jimbo-dj's side ("moved"). T31: the sync is
// the nightly chain (sync, Last.fm and Plex history, MusicBrainz), with stand-ins for Last.fm and MusicBrainz.
const A = ANSWERS as Record<string, any>;  // eslint-disable-line @typescript-eslint/no-explicit-any

function api(cutovers: unknown) {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url === '/api/modules') return { ok: true, status: 200, json: async () => ({ modules: CORE_ONLY }) };
    if (url === '/api/cutovers' && cutovers) return { ok: true, status: 200, json: async () => cutovers };
    return { ok: false, status: 503, json: async () => ({}) };
  }));
}

function open() {
  window.history.replaceState(null, '', '/setup');
  return render(<Shell />);
}

const card = async () => {
  const label = await screen.findByText('Cut-overs');
  return within(label.closest('section') as HTMLElement);
};

/** One cut-over's row (a Check), by its title. */
const row = (title: string) => document.querySelector(`[data-check="${title}"]`) as HTMLElement;

beforeEach(() => { window.scrollTo = vi.fn() as unknown as typeof window.scrollTo; });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('helpers', () => {
  it('formats unix seconds and rows as they are', () => {
    expect(unixUtc(1794200400, 'UTC')).toBe('2026-11-09 05:00 UTC');
    expect(unixUtc('1793844000', 'UTC')).toBe('2026-11-05 02:00 UTC');
    expect(unixUtc(null, 'UTC')).toBe('');
    expect(rowText({ id: 10, source: 'lastfm', album: null })).toBe('id 10 · source lastfm · album –');
  });
});

describe('the cut-overs card on SETUP', () => {
  it('before the copy: not copied, no check, no runs, the watcher off, the token never shown', async () => {
    api(A.before);
    open();
    const c = await card();
    expect(await c.findByText('Plex scan and play log')).toBeTruthy();
    const plex = within(row('Plex scan and play log'));
    expect(plex.getByText('Not copied')).toBeTruthy();
    expect(plex.getByText(/jimbo-dj still writes these tables/)).toBeTruthy();
    // T35: cut-over 3, the analyzer, is registered: its tables, not copied yet
    const an = within(row('Analyzer'));
    expect(an.getByText('Not copied')).toBeTruthy();
    expect(an.getByText('analysis, features, embeddings, retagged')).toBeTruthy();
    expect(c.queryByText('Switch-off check')).toBeNull();
    expect(c.getByText('Nothing has run in traqfreq yet.')).toBeTruthy();
    expect(c.getByText('Off unless TRAQFREQ_WATCH=on.')).toBeTruthy();
    expect(c.getByText('http://plex.test:32400')).toBeTruthy();
    const sync = within(c.getByRole('group', { name: 'Plex sync' }));
    expect(sync.getByText('Set')).toBeTruthy();
    expect(document.body.textContent).not.toContain('invented-plex-token');
    // T31: the nightly run, Last.fm (the key only as Set) and MusicBrainz waiting for the cut-over
    expect(c.getByText(/^Every day at 02:00 \(America\/Denver\): sync, then the play log and MusicBrainz · next 2026-11-09 09:00 UTC$/)).toBeTruthy();
    const log = within(c.getByRole('group', { name: 'Play log' }));
    expect(log.getByText('invented-user')).toBeTruthy();
    // T33: ListenBrainz's user, and its token only as Set (the Last.fm key is the other Set)
    expect(log.getByText('invented lb')).toBeTruthy();
    expect(log.getAllByText('Set')).toHaveLength(2);
    expect(log.getByText('ListenBrainz token')).toBeTruthy();
    expect(log.getByText('Looks up once traqfreq owns the cut-over.')).toBeTruthy();
    expect(c.getByText(/Set with TRAQFREQ_LASTFM_USER, TRAQFREQ_LASTFM_API_KEY, TRAQFREQ_LISTENBRAINZ_USER, TRAQFREQ_LISTENBRAINZ_TOKEN, TRAQFREQ_MUSICBRAINZ$/)).toBeTruthy();
    expect(document.body.textContent).not.toContain('invented-lastfm-key');
    expect(document.body.textContent).not.toContain('invented-listenbrainz-token');
  });

  it('after the copy and a sync: traqfreq writes, nothing missed, the run with its reason and undo', async () => {
    api(A.clean);
    open();
    const c = await card();
    expect(await c.findByText('traqfreq writes')).toBeTruthy();
    expect(within(row('Analyzer')).getByText('Not copied')).toBeTruthy();  // T35: plex's copy, not the analyzer's
    expect(c.getByText('Nothing missed')).toBeTruthy();
    const runs = within(c.getByRole('list', { name: 'Runs' }));
    // newest first: MusicBrainz, Plex plays, ListenBrainz (T33), the one recount of C1b (the sync reads Last.fm no more), the sync
    expect(runs.getAllByText('Done')).toHaveLength(5);
    expect(runs.getAllByRole('listitem').map((li) => li.dataset.check?.split(' · ')[0]))
      .toEqual(['MusicBrainz', 'Plex plays', 'ListenBrainz import', 'Plays recounted', 'Plex sync']);
    expect(runs.getByText(/^5 tracks read from Plex, 1 no longer there/)).toBeTruthy();
    expect(runs.getAllByText(/^Why: Nightly \(02:00\) · Undo: Nothing to undo: a sync only mirrors Plex/)).toHaveLength(1);
    expect(runs.getByText(/^2 new listens of 4 read/)).toBeTruthy(); // Plex's plays
    expect(runs.getByText(/Undo: Import 5 added listens ids 11–12: traqfreq-cutover undo 5 --reason … sets them aside/)).toBeTruthy();
    // T33: the ListenBrainz listen of the play another source has is kept, not counted again
    expect(runs.getByText(/^1 new listens of 1 read \(2 listens in all are another play's duplicate\)/)).toBeTruthy();
    expect(runs.getByText(/^Every listen counted again in the order Plex, Spotify, Apple Music, Last\.fm, ListenBrainz/)).toBeTruthy();
    expect(runs.getByText('1 found, 0 not on MusicBrainz, 0 failed')).toBeTruthy();
    expect(within(c.getByRole('group', { name: 'Play log' })).getByText('0 left to look up')).toBeTruthy();
  });

  it('T32: names uploads, undos and redos in the runs', async () => {
    const run = (id: number, job: string, note: string) => ({ ...A.clean.runs[0], id, job, note });
    api({ ...A.clean, runs: [run(9, 'import_redo', 'Import 6 (Spotify) redone: 2 listens back'),
      run(8, 'import_undo', 'Import 6 (Spotify) undone: 2 listens set aside'),
      run(7, 'applemusic_upload', '2 new listens of 2 read'), run(6, 'lastfm_upload', '1 new listens of 1 read'),
      run(5, 'spotify_upload', '2 new listens of 3 read'), ...A.clean.runs] });
    open();
    const c = await card();
    const runs = within(await c.findByRole('list', { name: 'Runs' }));
    expect(runs.getAllByRole('listitem').map((li) => li.dataset.check?.split(' · ')[0]).slice(0, 5))
      .toEqual(['Import redone', 'Import undone', 'Apple Music upload', 'Last.fm upload', 'Spotify upload']);
    expect(runs.getByText('Import 6 (Spotify) undone: 2 listens set aside')).toBeTruthy();
  });

  it('T35: names the analyzer\'s runs', async () => {
    const run = (id: number, job: string, note: string) => ({ ...A.clean.runs[0], id, job, note });
    api({ ...A.clean, runs: [run(15, 'analysis_nightly', 'Nightly window 2026-11-06T02:30:00-07:00: nothing to analyse.'),
      run(14, 'analysis_run', 'The analyzer finished. Stored 2 results and 1 errors in 1 batches (analysis_log).'),
      run(13, 'analysis_stop', 'Told the analyzer to stop after the tracks it\'s on.'),
      run(12, 'analysis_pause', 'Resumed the analysis.'), run(11, 'analysis_settings', 'Changed workers.'),
      run(10, 'analysis_start', 'Asked the agent to start a run now.'), ...A.clean.runs] });
    open();
    const c = await card();
    const runs = within(await c.findByRole('list', { name: 'Runs' }));
    expect(runs.getAllByRole('listitem').map((li) => li.dataset.check?.split(' · ')[0]).slice(0, 6))
      .toEqual(["Analyzer's nightly window", 'Analyzer run', 'Analyzer stopped', 'Analysis paused or resumed', 'Analyzer settings', 'Analyzer started']);
    expect(runs.getByText(/Stored 2 results and 1 errors/)).toBeTruthy();
  });

  it('after jimbo-dj wrote: names the new rows and the moved marks', async () => {
    api(A.moved);
    open();
    const c = await card();
    expect(await c.findByText('jimbo-dj wrote after the copy')).toBeTruthy();
    expect(c.getByText(/traqfreq has missed 1 new rows/)).toBeTruthy();
    const check = within(c.getByRole('list', { name: 'Switch-off check' }));
    expect(check.getAllByRole('listitem').map((li) => li.querySelector('strong')?.textContent))
      .toEqual(['listens', 'last_sync', 'max_listen_id']);
    expect(check.getByText('9 rows at the copy, 10 now · 1 new (id > … 9)')).toBeTruthy();
    expect(check.getByText('id 10 · source lastfm · started_at 1794200000 · artist Ada Vey · title Coil')).toBeTruthy();
    expect(check.getByText('1793844000 at the copy, 1794200200 now')).toBeTruthy();
  });

  it('says so when the cut-overs can\'t be read', async () => {
    api(null);
    open();
    expect(await screen.findByText('Can\'t read the cut-overs')).toBeTruthy();
  });
});
