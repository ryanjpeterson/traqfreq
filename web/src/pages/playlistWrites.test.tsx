import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Shell } from '../App';
import { junctionApi, playlistApi, playlistLogApi, reachApi, treeQuery } from '../app/playlists';
import ANSWERS from './playlistWrites.answers.json';

// T37: PLAYLISTS' writes on traqfreq's own answers on the fixture (scripts/playlist_writes_answers.py): the daily mix's
// switches before and after cut-over 4's copy, a switch turned on, the Junction's Save, and a save refused.
type Step = { page: unknown; log: unknown };
const A = ANSWERS as unknown as Record<string, unknown> & { before: Step; owned: Step; after: Step };
const TREE = A._tree as string;
const SLUG = A._slug as string;
const mods = { modules: ['L', 'H', 'T', 'D', 'M', 'F', 'S'].map((id) => ({ id, on: id === 'L' || id === 'S', core: id === 'L' || id === 'S' })) };

type Sent = { method: string; url: string; body: Record<string, unknown> };

/** GETs answer from ``reads`` (which a write can swap); writes answer from ``writes`` by "METHOD url". */
function api(reads: () => Record<string, unknown>, writes: Record<string, { status: number; body: unknown }> = {},
             onWrite: () => void = () => undefined) {
  const sent: Sent[] = [];
  const f = vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    if (method !== 'GET') {
      sent.push({ method, url, body: JSON.parse(String(init?.body ?? '{}')) });
      const w = writes[`${method} ${url}`];
      if (!w) throw new Error(`unexpected ${method} ${url}`);
      if (w.status === 200) onWrite();
      return { ok: w.status === 200, status: w.status, json: async () => w.body };
    }
    const answers: Record<string, unknown> = { '/api/modules': mods, ...reads() };
    if (!(url in answers)) return { ok: false, status: 503, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => answers[url] };
  });
  vi.stubGlobal('fetch', f);
  return sent;
}

const pageReads = (s: Step) => ({ [playlistApi(SLUG)]: s.page, [playlistLogApi(SLUG)]: s.log });

beforeEach(() => { window.scrollTo = vi.fn() as unknown as typeof window.scrollTo; });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('a playlist\'s switches (T37)', () => {
  it('before cut-over 4 the switches are jimbo-dj\'s, read-only', async () => {
    api(() => pageReads(A.before));
    window.history.replaceState(null, '', `/library/playlists/${SLUG}`);
    render(<Shell />);
    expect(await screen.findByText('Where it goes')).toBeTruthy();
    expect(screen.queryByRole('switch')).toBeNull();
    expect(screen.queryByLabelText('Reason for the next change')).toBeNull();
  });

  it('after the copy: three switches, off until a reason is typed; turning one on sends it and reads again', async () => {
    let step: Step = A.owned;
    const sent = api(() => pageReads(step),
      { [`PUT /api/playlists/${SLUG}/servers/navidrome`]: { status: 200, body: A.switched } },
      () => { step = A.after; });
    window.history.replaceState(null, '', `/library/playlists/${SLUG}`);
    render(<Shell />);
    const switches = await screen.findAllByRole('switch');
    expect(switches).toHaveLength(3);
    expect(switches.every((s) => (s as HTMLButtonElement).disabled)).toBe(true);
    expect(screen.getByText('Taken over from jimbo-dj', { exact: false })).toBeTruthy();
    expect(await screen.findByText('No changes in traqfreq yet.')).toBeTruthy();
    await userEvent.type(screen.getByLabelText('Reason for the next change'), 'For NaviBeat on the run');
    const navidrome = screen.getAllByRole('switch')[2];
    expect((navidrome as HTMLButtonElement).disabled).toBe(false);
    await userEvent.click(navidrome);
    expect(sent).toEqual([{ method: 'PUT', url: `/api/playlists/${SLUG}/servers/navidrome`,
                            body: { on: true, reason: 'For NaviBeat on the run' } }]);
    expect((await screen.findAllByText('Navidrome switched on')).length).toBeGreaterThan(0);
    await waitFor(() => expect(screen.getAllByRole('switch')[2].getAttribute('aria-checked')).toBe('true'));
    expect(await screen.findByRole('button', { name: 'Undo' })).toBeTruthy();
  });

  it('an undo sends the entry and the reason', async () => {
    const entry = (A.after.log as { entries: { id: number }[] }).entries[0].id;
    const sent = api(() => pageReads(A.after),
      { [`POST /api/playlists/log/${entry}/undo`]: { status: 200, body: { action: 'undone', log_id: entry + 1, undid: entry } } });
    window.history.replaceState(null, '', `/library/playlists/${SLUG}`);
    render(<Shell />);
    const undo = await screen.findByRole('button', { name: 'Undo' });
    expect((undo as HTMLButtonElement).disabled).toBe(true);
    await userEvent.type(screen.getByLabelText('Reason for the next change'), 'Not yet');
    await userEvent.click(undo);
    expect(sent).toEqual([{ method: 'POST', url: `/api/playlists/log/${entry}/undo`, body: { reason: 'Not yet' } }]);
  });
});

describe('saving from the Junction (T37)', () => {
  const reads = (owned: boolean) => () => ({
    [junctionApi(TREE)]: A.junction, [reachApi(TREE)]: A.reach,
    '/api/playlists/log?limit=1': owned ? A.log_owned : A.log_before,
  });

  it('saves the tree with a name and the reason, then links to the playlist', async () => {
    const sent = api(reads(true), { 'POST /api/junction/save': { status: 200, body: A.saved } });
    window.history.replaceState(null, '', `/library/junction?${TREE}`);
    render(<Shell />);
    const name = await screen.findByLabelText('Name');
    const save = screen.getByRole('button', { name: 'Save' });
    expect((save as HTMLButtonElement).disabled).toBe(true);
    await userEvent.clear(name);
    await userEvent.type(name, 'Teens');
    await userEvent.type(screen.getByLabelText('Reason for the next change'), 'Two decades');
    await userEvent.click(save);
    expect(sent).toHaveLength(1);
    expect(sent[0].body).toMatchObject({ query: treeQuery(TREE), name: 'Teens', reason: 'Two decades' });
    expect((await screen.findAllByText('Saved 🧭 Teens, 5 tracks')).length).toBeGreaterThan(0);
    expect(screen.getByRole('link', { name: /Open the playlist/ }).getAttribute('href')).toBe('/library/playlists/teens');
  });

  it('before the copy it says so, and a refusal shows the server\'s words', async () => {
    api(reads(false), { 'POST /api/junction/save': { status: 409, body: A.save_refused } });
    window.history.replaceState(null, '', `/library/junction?${TREE}`);
    render(<Shell />);
    expect(await screen.findByText(/saving here is refused until cut-over 4's copy/)).toBeTruthy();
    await userEvent.type(screen.getByLabelText('Reason for the next change'), 'Too early');
    await userEvent.click(screen.getByRole('button', { name: 'Save' }));
    const detail = (A.save_refused as { detail: string }).detail;
    expect((await screen.findAllByText(detail)).length).toBeGreaterThan(0);
  });

  it('a length outside 5 to 200 keeps Save off', async () => {
    api(reads(true));
    window.history.replaceState(null, '', `/library/junction?${TREE}`);
    render(<Shell />);
    await userEvent.type(await screen.findByLabelText('Reason for the next change'), 'x');
    await userEvent.type(screen.getByLabelText(/Tracks/), '3');
    expect((screen.getByRole('button', { name: 'Save' }) as HTMLButtonElement).disabled).toBe(true);
  });
});
