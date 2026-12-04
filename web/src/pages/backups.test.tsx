import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { BACKUPS_API, BACKUPS_GATE_API, megabytes } from '../app/backups';
import { BackupsCard, BackupsGateCard } from './Backups';
import BACKUPS from './backups.answers.json';

// T44: traqfreq's backups on SETUP and cut-over 7's gate, on traqfreq's own answers on the fixture
// (scripts/backups_answers.py): before any copy, then after nine nights of backups and a restore on the laptop.
const B = BACKUPS as unknown as Record<'before' | 'after', Record<string, unknown>>;
type Sent = { method: string; url: string; body: Record<string, unknown> };

function api(reads: Record<string, unknown>, writes: Record<string, unknown> = {}) {
  const sent: Sent[] = [];
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    if (method !== 'GET') {
      sent.push({ method, url, body: JSON.parse(String(init?.body ?? '{}')) });
      if (!(`${method} ${url}` in writes)) throw new Error(`unexpected ${method} ${url}`);
      return { ok: true, status: 200, json: async () => writes[`${method} ${url}`] };
    }
    if (!(url in reads)) return { ok: false, status: 404, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => reads[url] };
  }));
  return sent;
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("traqfreq's backups (T44)", () => {
  it('before any copy: nothing to back up, Back up now waits, the gate names all four', async () => {
    api({ [BACKUPS_API]: B.before.backups, [BACKUPS_GATE_API]: B.before.gate });
    render(<MemoryRouter><BackupsCard /><BackupsGateCard /></MemoryRouter>);
    expect(await screen.findByText(/Nothing to back up yet: library.sqlite is made by the first cut-over's copy/)).toBeTruthy();
    expect(screen.getByText('No backup yet')).toBeTruthy();
    expect(screen.getAllByText('No backup kept yet.').length).toBeGreaterThan(0);
    await userEvent.type(screen.getByLabelText('Reason'), 'Trying it');
    expect((screen.getByRole('button', { name: 'Back up now' }) as HTMLButtonElement).disabled).toBe(true);
    const gate = await screen.findByRole('list', { name: 'Cut-over 7 gate' });
    expect(within(gate).getAllByText('Not passed')).toHaveLength(4);
    expect(within(gate).getByText('0 of 7 nights backed up well (Every day at 01:30). First backup 0 days ago: not a week yet.')).toBeTruthy();
    expect(within(gate).getByText('No restore on the laptop recorded yet.')).toBeTruthy();
  });

  it('after nine nights: each kept backup with its check, the restore, the gate passed', async () => {
    api({ [BACKUPS_API]: B.after.backups, [BACKUPS_GATE_API]: B.after.gate });
    render(<MemoryRouter><BackupsCard /><BackupsGateCard /></MemoryRouter>);
    const kept = await screen.findByRole('list', { name: 'Kept' });
    expect(within(kept).getAllByRole('listitem')).toHaveLength(9);
    expect(within(kept).getAllByText(/^Daily · /)).toHaveLength(7);
    expect(within(kept).getAllByText(/^Weekly · /)).toHaveLength(2);
    expect(within(kept).getAllByText('Checked')).toHaveLength(9);
    expect(within(kept).getAllByText(/library\.sqlite \d+ rows in 19 tables, checked/).length).toBe(9);
    expect(screen.getByText('Last backup checked')).toBeTruthy();
    expect(screen.getByText(/^Last run .*: Backed up 2026-11-16: /)).toBeTruthy();
    expect(screen.getByText(/^Last restore .*: Restore of 2026-11-16 on laptop: restore check ok; P1–P5 numbers equal/)).toBeTruthy();
    expect(screen.getByText(/deploy\/jimbo-backup/)).toBeTruthy();
    const gate = await screen.findByRole('list', { name: 'Cut-over 7 gate' });
    expect(within(gate).getAllByText('Passed')).toHaveLength(4);
    expect(within(gate).getByText('7 of 7 nights backed up well (Every day at 01:30).')).toBeTruthy();
    expect(within(gate).getByText('9 kept, the newest 2026-11-16.')).toBeTruthy();
    expect(within(gate).getByText('library.sqlite: integrity ok, sha256 the same, 0 counts differ.')).toBeTruthy();
    expect(within(gate).getByText('P3: equal')).toBeTruthy();
  });

  it('Back up now needs a reason and sends it as the backup job\'s Run now', async () => {
    const sent = api({ [BACKUPS_API]: B.after.backups },
      { 'POST /api/jobs/backup/run': { started: true, job: 'backup', reason: 'x', label: 'Back up', at: 1 } });
    render(<MemoryRouter><BackupsCard /></MemoryRouter>);
    const run = await screen.findByRole('button', { name: 'Back up now' }) as HTMLButtonElement;
    expect(run.disabled).toBe(true);
    await userEvent.type(screen.getByLabelText('Reason'), 'Before an upgrade');
    await userEvent.click(run);
    expect(sent).toEqual([{ method: 'POST', url: '/api/jobs/backup/run', body: { reason: 'Before an upgrade' } }]);
  });

  it('sizes in MB', () => {
    expect(megabytes(123_456)).toBe('0.1');
    expect(megabytes(1_234_567_890)).toBe('1,235');
  });
});
