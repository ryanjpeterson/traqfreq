import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { RETIRE_API, RETIRE_GATE_API } from '../app/retire';
import { RetireCard } from './Retire';
import RETIRE from './retire.answers.json';
import NUMBERS from './numbers.answers.json';
import STRINGS from '../copy/strings.json';
import { tRetired } from '../copy/t';
import { Setup } from './Setup';

// T75 (P8): "Retiring jimbo-dj" on SETUP, on traqfreq's own answers on the fixture (scripts/retire_answers.py): every
// cut-over copied but jimbo-dj changed today, then retired and read with TRAQFREQ_LEGACY_DB unset.
const R = RETIRE as unknown as Record<'before' | 'after', Record<'state' | 'gate', unknown>>;

function api(reads: Record<string, unknown>) {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (!(url in reads)) return { ok: false, status: 404, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => reads[url] };
  }));
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('retiring jimbo-dj (T75)', () => {
  it('before: still reading jimbo-dj, the P8 gate says what it waits for', async () => {
    api({ [RETIRE_API]: R.before.state, [RETIRE_GATE_API]: R.before.gate });
    render(<MemoryRouter><RetireCard /></MemoryRouter>);
    expect(await screen.findByText('Not retired')).toBeTruthy();
    expect(screen.getByText(/still reads jimbo-dj's database/)).toBeTruthy();
    expect(screen.getByText(/run traqfreq-cutover retire with a reason/)).toBeTruthy();
    const gate = await screen.findByRole('list', { name: 'P8 gate' });
    const owned = within(gate).getByText('Every cut-over owned').closest('[data-check]') as HTMLElement;
    expect(within(owned).getByText('Passed')).toBeTruthy();
    expect(within(owned).getByText('Plex scan and play log: owned')).toBeTruthy();
    const off = within(gate).getByText('jimbo-dj off for a week').closest('[data-check]') as HTMLElement;
    expect(within(off).getByText('Not passed')).toBeTruthy();
    expect(within(off).getByText(/days ago$/)).toBeTruthy();
    const gates = within(gate).getByText('Every gate passed').closest('[data-check]') as HTMLElement;
    expect(within(gates).getByText('Same tracks as jimbo-dj (scripts/p5_gate.py) (recorded by hand): Not passed')).toBeTruthy();
    expect(within(gates).getByText(/traqfreq-cutover gate-record p5/)).toBeTruthy();
    expect(screen.queryByText(/^Frozen at retirement/)).toBeNull();
  });

  it('before: P5 accepted without passing, with its reason', async () => {
    const gate = JSON.parse(JSON.stringify(R.before.gate)) as { checks: { id: string; rows?: Record<string, unknown>[] }[] };
    const p5 = gate.checks.find((c) => c.id === 'gates')!.rows!.find((r) => r.id === 'p5')!;
    Object.assign(p5, { passed: true, accepted: true, error: null,
      record: { id: 2, at: '2026-12-16T19:30:00Z', reason: "jimbo-dj's data frozen since 15 Dec", accepted: true } });
    api({ [RETIRE_API]: R.before.state, [RETIRE_GATE_API]: gate });
    render(<MemoryRouter><RetireCard /></MemoryRouter>);
    const list = await screen.findByRole('list', { name: 'P8 gate' });
    const gates = within(list).getByText('Every gate passed').closest('[data-check]') as HTMLElement;
    expect(within(gates).getByText('Same tracks as jimbo-dj (scripts/p5_gate.py) (recorded by hand): Accepted without passing')).toBeTruthy();
    expect(within(gates).getByText(/without its script passing: jimbo-dj's data frozen since 15 Dec$/)).toBeTruthy();
    expect(within(gates).queryByText(/traqfreq-cutover gate-record p5/)).toBeNull();
  });

  it('after: retired, the archive checks, the gate frozen as it was', async () => {
    api({ [RETIRE_API]: R.after.state, [RETIRE_GATE_API]: R.after.gate });
    render(<MemoryRouter><RetireCard /></MemoryRouter>);
    expect(await screen.findByText('Retired')).toBeTruthy();
    expect(screen.getByText(/reads only its own library.sqlite/)).toBeTruthy();
    expect(screen.getByText(/: jimbo-dj off for a week, every gate passed$/)).toBeTruthy();
    expect(screen.getByText(/^jimbo-dj's last database is kept in backups\/jimbodj-final-/)).toBeTruthy();
    expect(screen.getByText(/^The archive checks/)).toBeTruthy();
    expect(screen.queryByText(/TRAQFREQ_LEGACY_DB is still set/)).toBeNull();
    const gate = await screen.findByRole('list', { name: 'P8 gate' });
    expect(within(gate).getAllByText('Passed').length).toBe(4);
    expect(within(gate).getByText(/^Recorded .*: p5_gate.py exit 0/)).toBeTruthy();
    expect(screen.getByText(/^Frozen at retirement/)).toBeTruthy();
  });
});

function renderSetup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter><Setup modules={[]} /></MemoryRouter></QueryClientProvider>);
}

// T76 (P8): SETUP's database and scan cards worded for after: the same answers with ``retired`` true.
describe('SETUP after jimbo-dj is retired (T76)', () => {
  it('says it reads traqfreq\'s own file', async () => {
    const summary = (NUMBERS as Record<string, unknown>)['/api/legacy/summary'] as Record<string, unknown>;
    const activity = (NUMBERS as Record<string, unknown>)['/api/legacy/activity'] as Record<string, unknown>;
    api({ '/api/legacy/summary': { ...summary, retired: true }, '/api/legacy/activity': { ...activity, retired: true } });
    renderSetup();
    expect(await screen.findByText(/jimbo-dj is retired: traqfreq reads and writes only its own database/)).toBeTruthy();
    expect(screen.getByText("traqfreq's database")).toBeTruthy();
    expect(screen.getAllByText(/jimbo-dj's last stored count/).length).toBeGreaterThan(0);
    expect(screen.getByText(/set by traqfreq's Plex sync/)).toBeTruthy();
    expect(screen.queryByText(/set by jimbo-dj after each Plex sync/)).toBeNull();
  });

  it('before, the same answers say jimbo-dj', async () => {
    const summary = (NUMBERS as Record<string, unknown>)['/api/legacy/summary'] as Record<string, unknown>;
    api({ '/api/legacy/summary': { ...summary, retired: false } });
    renderSetup();
    expect(await screen.findByText('Legacy database')).toBeTruthy();
    expect(screen.getByText(/opens jimbo-dj's, read-only, for anything it hasn't taken over/)).toBeTruthy();
  });

  it('every after copy has its usual copy', () => {
    for (const k of Object.keys(STRINGS).filter((x) => x.endsWith('.retired') && !x.startsWith('retire.'))) {
      expect(k.slice(0, -'.retired'.length) in STRINGS, k).toBe(true);
    }
    expect(tRetired('setup.db', true)).toBe("traqfreq's database");
    expect(tRetired('setup.db', false)).toBe('Legacy database');
    expect(tRetired('setup.gates', true)).toBe(STRINGS['setup.gates']);
  });
});
