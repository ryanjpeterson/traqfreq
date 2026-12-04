import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Shell } from '../App';
import { FIX_BATCHES_API, fixPlanApi } from '../app/tagFix';
import { TAG_FILES_API, TAGS_GATE_C5_API } from '../app/tagFiles';
import type { Inbox } from '../app/tags';
import { TagFilesCard, TagsFixGateCard } from './TagFiles';
import FILES from './tagFiles.answers.json';
import ANSWERS from './proposals.answers.json';
import LADDER from './tags.answers.json';

// T41: Fix in Plex with the files too, the file_tags read and cut-over 5's gate, on traqfreq's own answers on the fixture
// with a stand-in Plex and tiny FLAC files made for it (scripts/tag_files_answers.py).
const A = { ...LADDER, ...ANSWERS } as Record<string, unknown>;
const F = FILES as unknown as Record<string, Record<string, unknown>>;
const INBOX = A['/api/tags/proposals'] as Inbox;
const OWNED_INBOX = { ...INBOX, fix_in_plex: { ...INBOX.fix_in_plex, where: 'traqfreq', owned: true } };
const ALL = ['broad', 'spelling', 'case', 'split', 'junk'];
const mods = { modules: ['L', 'H', 'T', 'D', 'M', 'F', 'S'].map((id) => ({ id, on: ['L', 'S', 'T'].includes(id), core: id === 'L' || id === 'S' })) };
type Sent = { method: string; url: string; body: Record<string, unknown> };
type Answer = { status: number; body: unknown };

function api(reads: () => Record<string, unknown | Answer>, writes: Record<string, unknown> = {}, onWrite: () => void = () => undefined) {
  const sent: Sent[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    if (method !== 'GET') {
      sent.push({ method, url, body: JSON.parse(String(init?.body ?? '{}')) });
      if (!(`${method} ${url}` in writes)) throw new Error(`unexpected ${method} ${url}`);
      onWrite();
      return { ok: true, status: 200, json: async () => writes[`${method} ${url}`] };
    }
    const answers: Record<string, unknown> = { '/api/modules': mods, ...reads() };
    if (!(url in answers)) return { ok: false, status: 404, json: async () => ({}) };
    const a = answers[url] as Answer;
    if (a && typeof a === 'object' && 'status' in a && 'body' in a) return { ok: a.status === 200, status: a.status, json: async () => a.body };
    return { ok: true, status: 200, json: async () => answers[url] };
  }));
  return sent;
}

async function previewEveryKind(files: boolean) {
  for (const k of ['Non-standard spelling', 'Odd casing', 'Several genres in one tag', 'Not a genre']) {
    await userEvent.click(screen.getByRole('switch', { name: new RegExp(k) }));
  }
  if (files) await userEvent.click(screen.getByRole('switch', { name: /Files too/ }));
  await userEvent.click(screen.getByRole('button', { name: 'Preview' }));
}

beforeEach(() => { window.scrollTo = vi.fn() as unknown as typeof window.scrollTo; });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('the file_tags read and cut-over 5\'s gate (T41)', () => {
  it('before the copy: jimbo-dj reads the files, the gate waits', async () => {
    const before = F.before as { files: unknown };
    api(() => ({ [TAG_FILES_API]: before.files, [TAGS_GATE_C5_API]: { status: 409, body: {} } }));
    render(<><TagFilesCard /><TagsFixGateCard /></>);
    expect(await screen.findByText('jimbo-dj reads them')).toBeTruthy();
    expect(screen.getByText(/Until cut-over 5's copy \(traqfreq-cutover copy tags\) jimbo-dj's file_tags job/)).toBeTruthy();
    expect(screen.getByText('Not run here yet.')).toBeTruthy();
    expect(screen.getByText('Music mounted: ro')).toBeTruthy();
    expect(await screen.findByText('The gate waits for cut-over 5\'s copy: nothing to check yet.')).toBeTruthy();
  });

  it('after a week: the read each night, and the gate\'s four checks passed', async () => {
    const after = F.after as { files: unknown; gate: unknown };
    api(() => ({ [TAG_FILES_API]: after.files, [TAGS_GATE_C5_API]: after.gate }));
    render(<><TagFilesCard /><TagsFixGateCard /></>);
    expect(await screen.findByText('traqfreq reads them')).toBeTruthy();
    const card = await screen.findByRole('list', { name: "Files' genre tags (file_tags)" });
    expect(within(card).getByText(/Every day at 02:45 \(SCHEDULE_FILE_TAGS\) · TRAQFREQ_FILE_TAGS · next /)).toBeTruthy();
    expect(within(card).getByText(/^5 files read, 0 couldn't be read, last read /)).toBeTruthy();
    const runs = screen.getByRole('list', { name: 'Last runs' });
    expect(within(runs).getAllByRole('listitem')).toHaveLength(4);
    expect(within(runs).getAllByText(/Scheduled: Read the files' genre tags \(Every day at 02:45\)/).length).toBe(4);
    const gate = await screen.findByRole('list', { name: 'Cut-over 5 gate' });
    expect(within(gate).getAllByRole('listitem')).toHaveLength(4);
    expect(within(gate).getByText('7 of 7 days.')).toBeTruthy();
    expect(within(gate).getByText(/^Batch \w+: 2 albums, 3 files; Plex and the files as before$/)).toBeTruthy();
    expect(within(gate).getByText('All three checks pass.')).toBeTruthy();
    expect(screen.getAllByText('Passed').length).toBe(5);
  });
});

describe('Fix in Plex with the files too (T41)', () => {
  it('on a read-only mount: the files are previewed, Apply waits and says why', async () => {
    const sent = api(() => ({ ...A, '/api/tags/proposals': OWNED_INBOX, [fixPlanApi(ALL, true)]: F.plan_ro,
      [FIX_BATCHES_API]: F.batches_empty }));
    window.history.replaceState(null, '', '/tags/proposals');
    render(<Shell />);
    expect(await screen.findByText('traqfreq applies it')).toBeTruthy();
    await previewEveryKind(true);
    const list = within(await screen.findByRole('list', { name: 'Apply would change 2 albums:' }));
    expect(list.getByText('103.flac: Doom Metal → Doom Metal, Metal')).toBeTruthy();
    expect(list.getByText('105.flac: Lo-Fi Hip Hop → Lo-Fi Hip Hop, Hip Hop')).toBeTruthy();
    expect(screen.getByText('Files too: 3 files will get a new genre tag.')).toBeTruthy();
    expect(screen.getByText(/^Files can't be written now: the music folders are mounted read-only \(MUSIC_MOUNT_MODE=ro\)/)).toBeTruthy();
    await userEvent.type(screen.getByLabelText('Reason for the next change'), 'x');
    expect((screen.getByRole('button', { name: 'Apply to 2 albums' }) as HTMLButtonElement).disabled).toBe(true);
    expect(sent).toEqual([]);
  }, 20000);

  it('read and write: applies to Plex and the files with the reason, then undoes both', async () => {
    let step = 0;
    const plan = F.plan_rw as { digest: string };
    const batch = (F.applied as { batch: string }).batch;
    const sent = api(() => ({
      ...A, '/api/tags/proposals': OWNED_INBOX,
      [fixPlanApi(ALL, true)]: step === 0 ? F.plan_rw : F.plan_rw_after,
      [FIX_BATCHES_API]: [F.batches_empty, F.batches_after, F.batches_undone][step],
    }), { 'POST /api/tags/fix/apply': F.applied, [`POST /api/tags/fix/batches/${batch}/undo`]: F.undone },
    () => { step += 1; });
    window.history.replaceState(null, '', '/tags/proposals');
    render(<Shell />);
    expect(await screen.findByText('No batches yet.')).toBeTruthy();
    await previewEveryKind(true);
    expect(await screen.findByText('104.flac: Doom Metal, Drone → Doom Metal, Drone, Metal')).toBeTruthy();
    await userEvent.type(screen.getByLabelText('Reason for the next change'), 'Broad tags, in Plex and the files');
    await userEvent.click(screen.getByRole('button', { name: 'Apply to 2 albums' }));
    expect(sent[0]).toEqual({ method: 'POST', url: '/api/tags/fix/apply',
      body: { kinds: ALL, digest: plan.digest, reason: 'Broad tags, in Plex and the files', files: true } });
    expect((await screen.findAllByText('Changed 2 albums in Plex, locked. 3 files changed.')).length).toBeGreaterThan(0);
    const batches = within(await screen.findByRole('list', { name: 'Batches' }));
    expect(batches.getByText(/by traqfreq · Broad tags, in Plex and the files · .* · files too: 3 files$/)).toBeTruthy();
    await userEvent.click(batches.getByRole('button', { name: 'Undo' }));
    expect(sent[1]).toEqual({ method: 'POST', url: `/api/tags/fix/batches/${batch}/undo`, body: { reason: 'Broad tags, in Plex and the files' } });
    expect((await screen.findAllByText('Put 2 albums and 3 files back as they were.')).length).toBeGreaterThan(0);
    const after = within(await screen.findByRole('list', { name: 'Batches' }));
    expect(await after.findByText(/files too: 3 files · undone$/)).toBeTruthy();
    expect(after.queryByRole('button', { name: 'Undo' })).toBeNull();
  }, 20000);
});
