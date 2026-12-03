import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Shell } from '../App';
import { playlistApi, playlistLogApi, pushPreviewApi } from '../app/playlists';
import ANSWERS from './playlistPush.answers.json';

// T38: pushing from a playlist's page, on traqfreq's own answers on the fixture with stand-in servers
// (scripts/playlist_push_answers.py): Night lines' Navidrome preview and push, its Plex preview, and a refusal.
type Step = { page: unknown; log: unknown };
const A = ANSWERS as unknown as Record<string, unknown> & { switched: Step; after: Step };
const SLUG = A._slug as string;
const mods = { modules: ['L', 'H', 'T', 'D', 'M', 'F', 'S'].map((id) => ({ id, on: id === 'L' || id === 'S', core: id === 'L' || id === 'S' })) };
type Sent = { method: string; url: string; body: Record<string, unknown> };

function api(reads: () => Record<string, unknown>, writes: Record<string, { status: number; body: unknown }> = {},
             onWrite: () => void = () => undefined) {
  const sent: Sent[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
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
  }));
  return sent;
}

const reads = (s: Step) => () => ({
  [playlistApi(SLUG)]: s.page, [playlistLogApi(SLUG)]: s.log,
  [pushPreviewApi(SLUG, 'navidrome')]: A.preview_navidrome, [pushPreviewApi(SLUG, 'plex')]: A.preview_plex,
});

beforeEach(() => { window.scrollTo = vi.fn() as unknown as typeof window.scrollTo; });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('pushing a playlist (T38)', () => {
  it('previews Navidrome: what it makes, the missing track with its reason, then pushes with the digest', async () => {
    let step: Step = A.switched;
    const sent = api(() => reads(step)(),
      { [`POST /api/playlists/${SLUG}/servers/navidrome/push`]: { status: 200, body: A.pushed } },
      () => { step = A.after; });
    window.history.replaceState(null, '', `/library/playlists/${SLUG}`);
    render(<Shell />);
    await userEvent.click(await screen.findByRole('button', { name: 'Preview, Navidrome' }));
    expect(await screen.findByText('Makes it on Navidrome with 3 tracks.')).toBeTruthy();
    expect(screen.getByText('1 missing there')).toBeTruthy();
    expect(screen.getByText('Ada Vey – Coil · path hidden')).toBeTruthy();
    const push = screen.getByRole('button', { name: 'Push to Navidrome' });
    expect((push as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText('Type a reason above to push.')).toBeTruthy();
    await userEvent.type(screen.getByLabelText('Reason for the next change'), 'For NaviBeat on the run');
    await userEvent.click(push);
    const digest = (A.preview_navidrome as { digest: string }).digest;
    expect(sent).toEqual([{ method: 'POST', url: `/api/playlists/${SLUG}/servers/navidrome/push`,
                            body: { digest, reason: 'For NaviBeat on the run' } }]);
    expect((await screen.findAllByText('Made on Navidrome with 3 tracks')).length).toBeGreaterThan(0);
    const changes = await screen.findByRole('list', { name: 'Changes' });
    expect(within(changes).getByText('Made on Navidrome')).toBeTruthy();
  });

  it('previews Plex: jimbo-dj\'s playlist replaced in place', async () => {
    api(reads(A.switched));
    window.history.replaceState(null, '', `/library/playlists/${SLUG}`);
    render(<Shell />);
    await userEvent.click(await screen.findByRole('button', { name: 'Preview, Plex' }));
    expect(await screen.findByText('Replaces the 3 entries on Plex with 4 tracks, in place.')).toBeTruthy();
    expect(screen.getByText('3 on the server now')).toBeTruthy();
  });

  it('a playlist traqfreq didn\'t make is named and there is no Push', async () => {
    api(() => ({ ...reads(A.switched)(), [pushPreviewApi(SLUG, 'navidrome')]: A.preview_refused }));
    window.history.replaceState(null, '', `/library/playlists/${SLUG}`);
    render(<Shell />);
    await userEvent.click(await screen.findByRole('button', { name: 'Preview, Navidrome' }));
    expect(await screen.findByText("Can't push")).toBeTruthy();
    expect(screen.getByText((A.preview_refused as { read_error: string }).read_error)).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Push to Navidrome' })).toBeNull();
  });
});
