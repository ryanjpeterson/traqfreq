import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Shell } from '../App';
import { CORE_ONLY } from '../app/api';
import { parseRoute } from '../app/route';
import { failure, fileApi } from '../app/imports';
import ANSWERS from './imports.answers.json';

// T34: HISTORY's imports page and SETUP's imports card, on GET /api/imports and /api/imports/gate from the fixture
// (invented rows; scripts/imports_answers.py): before the copy, with a file waiting, and after a Spotify upload, a
// ListenBrainz import, the upload undone and the time zone set. Steps answer as the server does (409 with its words).
const A = ANSWERS as Record<string, any>;  // eslint-disable-line @typescript-eslint/no-explicit-any
const MODULES = { modules: CORE_ONLY.map((m) => ({ ...m, on: m.core || m.id === 'H' })) };
type Call = { url: string; method: string; body: unknown };

function api(answers: Record<string, unknown>, steps: Record<string, { status: number; body: unknown }> = {}) {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    const body = typeof init?.body === 'string' ? JSON.parse(init.body) : init?.body;
    calls.push({ url, method, body });
    const step = steps[`${method} ${url}`];
    if (step) return { ok: step.status < 400, status: step.status, json: async () => step.body };
    const a = answers[url];
    if (a && typeof a === 'object' && 'detail' in (a as object)) return { ok: false, status: 409, json: async () => a };
    if (a === undefined) return { ok: false, status: 503, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => a };
  }));
  return calls;
}

function open(path: string) {
  window.history.replaceState(null, '', path);
  return render(<Shell />);
}

const section = async (title: string | RegExp) => within((await screen.findByRole('heading', { name: title })).closest('section') as HTMLElement);

beforeEach(() => { window.scrollTo = vi.fn() as unknown as typeof window.scrollTo; });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('helpers', () => {
  it('routes, file paths and the server\'s words', () => {
    expect(parseRoute('/history/imports')).toEqual({ page: 'module', module: 'H', sub: 'imports' });
    expect(fileApi('lastfm', 'my export (1).csv')).toBe('/api/imports/files/lastfm/my%20export%20(1).csv');
    expect(failure({ ok: false, status: 409, message: 'an import is already running' }, 'It didn\'t work')).toBe('an import is already running');
    expect(failure({ ok: false, status: 422, message: null }, 'It didn\'t work')).toBe('It didn\'t work (422)');
    expect(failure({ ok: false, status: 0, message: null }, 'It didn\'t work')).toBe('It didn\'t work');
  });
});

describe('the imports page', () => {
  it('before the copy: waits for cut-over 1, nothing can change, the gate waits', async () => {
    api({ '/api/modules': MODULES, '/api/imports': A.before, '/api/imports/gate': A.gate_before });
    open('/history/imports');
    expect(await screen.findByText('Waiting for cut-over 1')).toBeTruthy();
    expect((screen.getByLabelText('Reason for the next change') as HTMLInputElement).disabled).toBe(true);
    expect(screen.getByText('No imports yet.')).toBeTruthy();
    expect(screen.getByText('jimbo-dj keeps this setting until cut-over 1.')).toBeTruthy();
    expect(screen.getByText('Hours, days and each year in review are read in America/Denver.')).toBeTruthy();
    expect(await screen.findByText('The gate waits for cut-over 1\'s copy: nothing to check yet.')).toBeTruthy();
    for (const b of screen.getAllByRole('button', { name: /^Import new listens/ })) expect((b as HTMLButtonElement).disabled).toBe(true);
  });

  it('every import with its state, undo and redo with a reason, and why not', async () => {
    const calls = api({ '/api/modules': MODULES, '/api/imports': A.after, '/api/imports/gate': A.gate },
      { 'POST /api/imports/4/redo': { status: 200, body: { ok: true, job: 'import_redo', run: 9, note: 'Import 4 (Spotify) redone: 2 listens back' } },
        'POST /api/imports/5/undo': { status: 409, body: { detail: 'an import is already running' } } });
    open('/history/imports');
    const list = await section(/^Every import/);
    expect(list.getByText('ListenBrainz · import 5')).toBeTruthy();
    expect(list.getByText(/2026-11-09 05:00 UTC · 3 rows read · 2 added · 2 listens set aside · why: Wrong account/)).toBeTruthy();
    expect(list.getByText('Undone')).toBeTruthy();
    expect(list.getAllByText(/no undo: made before traqfreq kept a record of its listens/).length).toBe(2);
    expect(list.getByText(/no undo: added no listens/)).toBeTruthy();
    const redo = list.getByRole('button', { name: 'Redo, Spotify · import 4' }) as HTMLButtonElement;
    expect(redo.disabled).toBe(true);  // no reason yet
    await userEvent.type(screen.getByLabelText('Reason for the next change'), 'Right account after all');
    expect(redo.disabled).toBe(false);
    await userEvent.click(redo);
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.url === '/api/imports/4/redo')).toBe(true));
    expect(calls.find((c) => c.url === '/api/imports/4/redo')!.body).toEqual({ reason: 'Right account after all' });
    expect(await screen.findAllByText('Import 4 (Spotify) redone: 2 listens back')).toBeTruthy();
    // A refusal shows the server's own words.
    await userEvent.click(list.getByRole('button', { name: 'Undo, ListenBrainz · import 5' }));
    expect(await screen.findAllByText('an import is already running')).toBeTruthy();
    expect(screen.getAllByText('Not done').length).toBeGreaterThan(0);
    // The page read the imports again after each step.
    expect(calls.filter((c) => c.url === '/api/imports' && c.method === 'GET').length).toBeGreaterThanOrEqual(3);
  });

  it('uploads go to the inbox, then import with the reason; clear empties it', async () => {
    const calls = api({ '/api/modules': MODULES, '/api/imports': A.waiting, '/api/imports/gate': A.gate },
      { 'PUT /api/imports/files/lastfm/scrobbles.csv': { status: 200, body: { stored: 'scrobbles.csv', bytes: 9 } },
        'POST /api/imports/spotify': { status: 200, body: { ok: true, job: 'spotify_upload', run: 2, note: '2 new listens of 3 read', files: [] } },
        'DELETE /api/imports/files/spotify': { status: 200, body: { cleared: 1 } } });
    open('/history/imports');
    const up = await section('Upload an export');
    const spotify = within(up.getByRole('group', { name: 'Spotify' }));
    expect(spotify.getByText('Streaming_History_Audio_2026.json')).toBeTruthy();
    const lastfm = within(up.getByRole('group', { name: 'Last.fm' }));
    const input = lastfm.getByLabelText('Last.fm export files') as HTMLInputElement;
    fireEvent.change(input, { target: { files: [new File(['uts,artist'], 'scrobbles.csv', { type: 'text/csv' })] } });
    await userEvent.click(await lastfm.findByRole('button', { name: 'Put 1 in the inbox' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true));
    const put = calls.find((c) => c.method === 'PUT')!;
    expect(put.url).toBe('/api/imports/files/lastfm/scrobbles.csv');
    expect(put.body).toBeInstanceOf(File);
    await userEvent.type(screen.getByLabelText('Reason for the next change'), 'My Spotify export');
    await userEvent.click(spotify.getByRole('button', { name: 'Import 1 waiting' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.url === '/api/imports/spotify')).toBe(true));
    expect(calls.find((c) => c.url === '/api/imports/spotify')!.body).toEqual({ reason: 'My Spotify export' });
    await userEvent.click(spotify.getByRole('button', { name: 'Clear the inbox' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'DELETE' && c.url === '/api/imports/files/spotify')).toBe(true));
  });

  it('API imports and the listening time zone, set back with a reason', async () => {
    const calls = api({ '/api/modules': MODULES, '/api/imports': A.after, '/api/imports/gate': A.gate },
      { 'POST /api/imports/listenbrainz': { status: 200, body: { ok: true, job: 'listenbrainz_import', run: 7, note: '1 new listens of 1 read' } },
        'PUT /api/imports/timezone': { status: 200, body: { ok: true, job: 'listen_tz', run: 8, note: 'Listening time zone America/New_York → default (America/Denver)' } } });
    open('/history/imports');
    const apis = await section('From an API');
    expect(apis.getAllByText('Set up').length).toBe(2);
    expect(apis.getByText(/Counted once with Last.fm, which wins/)).toBeTruthy();
    const tz = await section('Listening time zone');
    expect(tz.getByText('Hours, days and each year in review are read in America/New_York.')).toBeTruthy();
    expect(tz.getByText(/Last change: Listening time zone default \(America\/Denver\) → America\/New_York · 2026-11-09 05:00 UTC · why: Moved east/)).toBeTruthy();
    await userEvent.type(screen.getByLabelText('Reason for the next change'), 'Back west');
    await userEvent.click(apis.getByRole('button', { name: 'Import new listens, ListenBrainz' }));
    await waitFor(() => expect(calls.some((c) => c.url === '/api/imports/listenbrainz')).toBe(true));
    await userEvent.click(tz.getByRole('button', { name: 'Set back to Default · America/Denver' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT' && c.url === '/api/imports/timezone')).toBe(true));
    expect(calls.find((c) => c.url === '/api/imports/timezone')!.body).toEqual({ timezone: '', reason: 'Back west' });
    expect(document.body.textContent).not.toContain('invented-listenbrainz-token');
  });

  it('the gate: each check in words, with what it found', async () => {
    api({ '/api/modules': MODULES, '/api/imports': A.after, '/api/imports/gate': A.gate });
    open('/history/imports');
    const gate = await section('Cut-over 2 gate');
    expect(await gate.findByText('Each upload against its files')).toBeTruthy();
    expect(gate.getByText('Spotify: not uploaded yet')).toBeTruthy();
    expect(gate.getByText('ListenBrainz 1, traqfreq 1 (0 after the last import)')).toBeTruthy();
    expect(gate.getByText('Counted twice 0, listens under two imports 0')).toBeTruthy();
    expect(gate.getByText(/First upload 2026-11-09T05:00:00\+00:00, 0 days ago/)).toBeTruthy();
    expect(gate.getAllByText('Not passed').length).toBeGreaterThan(0);
    expect(gate.getByText('Not checked')).toBeTruthy();
    expect(gate.getByText('Undone or redone on live data: 1')).toBeTruthy();
  });

  it('HISTORY links to it', async () => {
    api({ '/api/modules': MODULES });
    open('/history');
    expect((await screen.findByRole('link', { name: 'Imports' })).getAttribute('href')).toBe('/history/imports');
  });
});

describe('SETUP', () => {
  it('shows the imports card and the gate when HISTORY is on', async () => {
    api({ '/api/modules': MODULES, '/api/imports': A.after, '/api/imports/gate': A.gate });
    open('/setup');
    const card = await section('Imports');
    expect(await card.findByText('traqfreq')).toBeTruthy();
    expect(card.getByText('America/New_York')).toBeTruthy();
    expect(card.getByRole('link', { name: 'Open imports' }).getAttribute('href')).toBe('/history/imports');
    expect(await screen.findByRole('heading', { name: 'Cut-over 2 gate' })).toBeTruthy();
  });

  it('hides them when HISTORY is off', async () => {
    api({ '/api/modules': { modules: CORE_ONLY } });
    open('/setup');
    expect(await screen.findByText('Cut-overs')).toBeTruthy();
    expect(screen.queryByRole('heading', { name: 'Imports' })).toBeNull();
  });
});
