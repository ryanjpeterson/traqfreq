import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Shell } from '../App';
import { FIX_BATCHES_API, fixPlanApi } from '../app/tagFix';
import type { Inbox } from '../app/tags';
import FIX from './tagFix.answers.json';
import ANSWERS from './proposals.answers.json';
import LADDER from './tags.answers.json';

// T40: Fix in Plex on TAGS' proposals inbox, on traqfreq's own answers on the fixture with a stand-in Plex
// (scripts/tag_fix_answers.py): the preview before cut-over 5's copy, then after it the preview of every kind, the
// apply with its reason and digest, the batch, and its undo.
const A = { ...LADDER, ...ANSWERS } as Record<string, unknown>;
const F = FIX as unknown as Record<string, Record<string, unknown>>;
const INBOX = A['/api/tags/proposals'] as Inbox;
const OWNED_INBOX = { ...INBOX, fix_in_plex: { ...INBOX.fix_in_plex, where: 'traqfreq', owned: true } };
const ALL = ['broad', 'spelling', 'case', 'split', 'junk'];
const mods = { modules: ['L', 'H', 'T', 'D', 'M', 'F', 'S'].map((id) => ({ id, on: ['L', 'S', 'T'].includes(id), core: id === 'L' || id === 'S' })) };
type Sent = { method: string; url: string; body: Record<string, unknown> };

function api(reads: () => Record<string, unknown>, writes: Record<string, unknown> = {}, onWrite: (url: string) => void = () => undefined) {
  const sent: Sent[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    if (method !== 'GET') {
      sent.push({ method, url, body: JSON.parse(String(init?.body ?? '{}')) });
      if (!(`${method} ${url}` in writes)) throw new Error(`unexpected ${method} ${url}`);
      onWrite(url);
      return { ok: true, status: 200, json: async () => writes[`${method} ${url}`] };
    }
    const answers: Record<string, unknown> = { '/api/modules': mods, ...reads() };
    if (!(url in answers)) return { ok: false, status: 404, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => answers[url] };
  }));
  return sent;
}

beforeEach(() => { window.scrollTo = vi.fn() as unknown as typeof window.scrollTo; });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('Fix in Plex (T40)', () => {
  it('before the copy: the preview works, Apply waits and says why, no batches', async () => {
    const sent = api(() => ({ ...A, [fixPlanApi(['broad'])]: F.plan_before, [FIX_BATCHES_API]: F.batches_before }));
    window.history.replaceState(null, '', '/tags/proposals');
    render(<Shell />);
    await userEvent.click(await screen.findByRole('button', { name: 'Preview' }));
    expect(await screen.findByText('Apply would change 2 albums:')).toBeTruthy();
    expect(screen.getByText("Applying waits for cut-over 5's copy (traqfreq-cutover copy tags).")).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Apply to 2 albums' }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByRole('list', { name: 'Batches' })).toBeNull();
    expect(sent).toEqual([]);
  });

  it('after the copy: previews every kind, applies with the reason and digest, then undoes the batch', async () => {
    let step = 0;
    const plan = F.plan_all as { digest: string };
    const batch = (F.applied as { batch: string }).batch;
    const sent = api(() => ({
      ...A, '/api/tags/proposals': OWNED_INBOX,
      [fixPlanApi(ALL)]: step === 0 ? F.plan_all : F.plan_all_after,
      [FIX_BATCHES_API]: [F.batches_empty, F.batches_after, F.batches_undone][step],
    }), { 'POST /api/tags/fix/apply': F.applied, [`POST /api/tags/fix/batches/${batch}/undo`]: F.undone },
    () => { step += 1; });
    window.history.replaceState(null, '', '/tags/proposals');
    render(<Shell />);
    expect(await screen.findByText('traqfreq applies it')).toBeTruthy();
    expect(await screen.findByText('No batches yet.')).toBeTruthy();
    for (const k of ['Non-standard spelling', 'Odd casing', 'Several genres in one tag', 'Not a genre']) {
      await userEvent.click(screen.getByRole('switch', { name: new RegExp(k) }));
    }
    await userEvent.click(screen.getByRole('button', { name: 'Preview' }));
    const list = within(await screen.findByRole('list', { name: 'Apply would change 2 albums:' }));
    expect(list.getByText('The Paper Lanterns – Low Tide Radio')).toBeTruthy();
    expect(list.getByText('Death-Doom Metal, doom metal → Death-Doom Metal, Doom Metal, Metal')).toBeTruthy();
    expect(list.getByText('Ada Vey – Quiet Engines')).toBeTruthy();
    const apply = screen.getByRole('button', { name: 'Apply to 2 albums' });
    expect((apply as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText('Type a reason above to apply.')).toBeTruthy();
    await userEvent.type(screen.getByLabelText('Reason for the next change'), 'Broad tags for the map');
    await userEvent.click(apply);
    expect(sent[0]).toEqual({ method: 'POST', url: '/api/tags/fix/apply', body: { kinds: ALL, digest: plan.digest, reason: 'Broad tags for the map', files: false } });
    expect((await screen.findAllByText('Changed 2 albums in Plex, locked.')).length).toBeGreaterThan(0);
    expect(await screen.findByText('Nothing to fix for these kinds.')).toBeTruthy();
    const batches = within(await screen.findByRole('list', { name: 'Batches' }));
    expect(batches.getByText(/^2 albums: missing its broad tag/)).toBeTruthy();
    expect(batches.getByText(/by traqfreq · Broad tags for the map/)).toBeTruthy();
    await userEvent.click(batches.getByRole('button', { name: 'Undo' }));
    expect(sent[1]).toEqual({ method: 'POST', url: `/api/tags/fix/batches/${batch}/undo`, body: { reason: 'Broad tags for the map' } });
    expect((await screen.findAllByText('Put 2 albums back as they were.')).length).toBeGreaterThan(0);
    const after = within(await screen.findByRole('list', { name: 'Batches' }));
    expect(await after.findByText(/ · undone$/)).toBeTruthy();
    expect(after.queryByRole('button', { name: 'Undo' })).toBeNull();
  });
});
