import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { RETIRE_API, RETIRE_GATE_API } from '../app/retire';
import { RetireCard } from './Retire';
import RETIRE from './retire.answers.json';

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
