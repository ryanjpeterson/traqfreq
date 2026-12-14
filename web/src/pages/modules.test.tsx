import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { MODULES_CHANGED, type ModuleSwitch } from '../app/api';
import { ModulesCard } from './Modules';

// T45: SETUP's modules card. DISCOVER has a switch (off by default), switched with a reason and logged; the others
// say they're on or off, as TRAQFREQ_MODULES sets them. Answers as GET /api/modules gives them on the fixture.
const MODS: ModuleSwitch[] = (['L', 'H', 'T', 'D', 'M', 'F', 'S'] as const).map((id) => ({
  id, on: id === 'L' || id === 'S', core: id === 'L' || id === 'S', switchable: id === 'D', env: false, set_at: null,
  set_reason: null,
}));

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("SETUP's modules (T45)", () => {
  it("switches DISCOVER on with a reason and tells the app to read the switches again", async () => {
    const sent: { url: string; body: unknown }[] = [];
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      sent.push({ url, body: JSON.parse(String(init?.body ?? '{}')) });
      return { ok: true, status: 200, json: async () => ({ module: 'D', on: true, was: false, note: 'DISCOVER: switched on.' }) };
    }));
    const changed = vi.fn();
    window.addEventListener(MODULES_CHANGED, changed);
    render(<MemoryRouter><ModulesCard modules={MODS} /></MemoryRouter>);
    const list = screen.getByRole('group', { name: 'Modules' });
    expect(within(list).getAllByRole('switch')).toHaveLength(1); // only DISCOVER has one
    const sw = within(list).getByRole('switch', { name: 'DISCOVER on' }) as HTMLButtonElement;
    expect(sw.getAttribute('aria-checked')).toBe('false');
    expect(sw.disabled).toBe(true); // no reason yet
    expect(within(list).getByText("From TRAQFREQ_MODULES until it's switched here")).toBeTruthy();
    await userEvent.type(screen.getByLabelText('Reason'), 'Trying DISCOVER');
    await userEvent.click(sw);
    expect(sent).toEqual([{ url: '/api/modules/D', body: { on: true, reason: 'Trying DISCOVER' } }]);
    expect(changed).toHaveBeenCalledTimes(1);
    window.removeEventListener(MODULES_CHANGED, changed);
  });

  it('says when and why a switch was set', () => {
    const set = MODS.map((m) => (m.id === 'D' ? { ...m, on: true, set_at: 1793844000, set_reason: 'Trying DISCOVER' } : m));
    render(<MemoryRouter><ModulesCard modules={set} /></MemoryRouter>);
    expect(screen.getByText(/^Switched 2026-11-05 .*: Trying DISCOVER$/)).toBeTruthy();
  });
});
