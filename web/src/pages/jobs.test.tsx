import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { Shell } from '../App';
import { parseRoute } from '../app/route';
import { JOBS_API, JOBS_GATE_API, runsUrl, type RunsLog } from '../app/jobs';
import { JobsCard, JobsGateCard } from './Jobs';
import JOBS from './jobs.answers.json';

// T42: traqfreq's scheduler on SETUP, the log page and cut-over 6's gate, on traqfreq's own answers on the fixture
// (scripts/jobs_answers.py): before any copy, then after a simulated week with Re-cluster switched off.
const J = JOBS as unknown as Record<'before' | 'after', Record<string, unknown>>;
const mods = { modules: ['L', 'H', 'T', 'D', 'M', 'F', 'S'].map((id) => ({ id, on: ['L', 'S'].includes(id), core: id === 'L' || id === 'S' })) };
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
    const answers: Record<string, unknown> = { '/api/modules': mods, ...reads };
    if (!(url in answers)) return { ok: false, status: 404, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => answers[url] };
  }));
  return sent;
}

function open(path: string) {
  window.history.replaceState(null, '', path);
  return render(<Shell />);
}

beforeEach(() => { window.scrollTo = vi.fn() as unknown as typeof window.scrollTo; });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("traqfreq's scheduler (T42)", () => {
  it('before any copy: every job waits for its cut-over, the gate names what waits', async () => {
    api({ [JOBS_API]: J.before.jobs, [JOBS_GATE_API]: J.before.gate });
    render(<MemoryRouter><JobsCard /><JobsGateCard /></MemoryRouter>);
    const list = await screen.findByRole('list', { name: 'Scheduled jobs' });
    expect(within(list).getAllByRole('listitem')).toHaveLength(13); // T44: the backup after jimbo-dj's; T45: DISCOVER's three; T47: release_tracks
    expect(within(list).getAllByText(/Waits for the discover cut-over/)).toHaveLength(4);
    expect(within(list).getAllByText(/Waits for the playlists cut-over: jimbo-dj still runs it/)).toHaveLength(6);
    expect(within(list).getByText(/Every day at 02:00 \(TRAQFREQ_NIGHTLY\) · Waits for the plex cut-over/)).toBeTruthy();
    expect(screen.getByText('Scheduler off')).toBeTruthy(); // a Settings made in code: TRAQFREQ_SCHEDULER off
    expect(within(list).queryByText(/ · Next /)).toBeNull(); // nothing runs at its time while it's off
    for (const b of within(list).getAllByRole('button', { name: /Run now/ })) expect((b as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByRole('list', { name: "Still jimbo-dj's, until P7" })).toBeNull(); // T45: none left
    expect(within(list).getByText('Check for new releases')).toBeTruthy();
    expect(screen.getByText('No job run recorded in jimbo-dj')).toBeTruthy();
    const gate = await screen.findByRole('list', { name: 'Cut-over 6 gate' });
    expect(within(gate).getAllByRole('listitem')).toHaveLength(4);
    expect(within(gate).getByText('playlists: not owned (daily_mix, weekly_mix, recluster, dig_mix, this_day, refresh)')).toBeTruthy();
  });

  it('after a week: next and last runs, Re-cluster off with its reason, the gate passed', async () => {
    const after = J.after.jobs as { scheduler: Record<string, unknown> };
    // The answers come from a Settings made in code (scheduler off); on the mini it's on, and each job shows its next run.
    api({ [JOBS_API]: { ...after, scheduler: { ...after.scheduler, enabled: true } }, [JOBS_GATE_API]: J.after.gate });
    render(<MemoryRouter><JobsCard /><JobsGateCard /></MemoryRouter>);
    const list = await screen.findByRole('list', { name: 'Scheduled jobs' });
    expect(within(list).getByText(/Switched off .*: Not enough of the library analysed yet/)).toBeTruthy();
    expect(within(list).getAllByText(/ · Next \d{4}-\d\d-\d\d /).length).toBe(7);
    expect(screen.getByText('Scheduler on')).toBeTruthy();
    expect((within(list).getByRole('switch', { name: 'Re-cluster the library on' }) as HTMLButtonElement).getAttribute('aria-checked')).toBe('false');
    expect(screen.getByText(/^Its newest job: Rebuild the stats, /)).toBeTruthy();
    expect(screen.getByText('Quiet for a week')).toBeTruthy();
    const gate = await screen.findByRole('list', { name: 'Cut-over 6 gate' });
    expect(within(gate).getAllByText('Passed')).toHaveLength(4);
    expect(within(gate).getByText('Sync the library from Plex: 7 of 7 due times ran well.')).toBeTruthy();
    expect(within(gate).getByText(/^Re-cluster the library: off \(Not enough of the library analysed yet\)\.$/)).toBeTruthy();
  });

  it('a switch and Run now each need a reason, and send it', async () => {
    const sent = api({ [JOBS_API]: J.after.jobs }, {
      'POST /api/jobs/daily_mix': { job: 'daily_mix', enabled: false, was: true, run_id: 50, note: 'Daily mix: switched off.' },
      'POST /api/jobs/file_tags/run': { started: true, job: 'file_tags', reason: 'x', label: "Read the files' genre tags", at: 1 },
    });
    render(<MemoryRouter><JobsCard /></MemoryRouter>);
    const list = await screen.findByRole('list', { name: 'Scheduled jobs' });
    const sw = within(list).getByRole('switch', { name: 'Daily mix on' }) as HTMLButtonElement;
    expect(sw.disabled).toBe(true);
    await userEvent.type(screen.getByLabelText('Reason'), 'Testing the switch');
    expect(sw.disabled).toBe(false);
    await userEvent.click(sw);
    await userEvent.click(within(list).getByRole('button', { name: /Run now, Read the files' genre tags/ }));
    expect(sent).toEqual([
      { method: 'POST', url: '/api/jobs/daily_mix', body: { enabled: false, reason: 'Testing the switch' } },
      { method: 'POST', url: '/api/jobs/file_tags/run', body: { reason: 'Testing the switch' } },
    ]);
  });
});

describe('the log page (T42)', () => {
  it('is SETUP → Log', () => {
    expect(parseRoute('/setup/log')).toEqual({ page: 'module', module: 'S', sub: 'log' });
  });

  it('shows every run with its reason and undo, one job or only the ones not done', async () => {
    const runs = J.after.runs as RunsLog;
    api({ [runsUrl(0, 50, '', false)]: runs, [runsUrl(0, 50, '', true)]: J.after.failed });
    open('/setup/log');
    const list = await screen.findByRole('list', { name: 'Runs' });
    expect(within(list).getAllByRole('listitem')).toHaveLength(runs.runs.length);
    expect(screen.getByText(`${runs.total} runs`)).toBeTruthy(); // count(n, "run")
    expect(within(list).getByText(/^Why: Not enough of the library analysed yet · Undo: Switch it on again/)).toBeTruthy();
    expect(within(list).getAllByText(/^Job switched · /)).toHaveLength(1);
    await userEvent.click(screen.getByRole('switch', { name: /Only the ones not done/ }));
    expect(await screen.findByText(/Jellyfin refused the push/)).toBeTruthy();
    expect(within(screen.getByRole('list', { name: 'Runs' })).getAllByRole('listitem')).toHaveLength(1);
  });

  it('pages through a long log', async () => {
    const runs = J.after.runs as RunsLog;
    const long = { ...runs, total: 120, limit: 50 };
    api({ [runsUrl(0, 50, '', false)]: long, [runsUrl(50, 50, '', false)]: { ...long, offset: 50, runs: runs.runs.slice(0, 2) } });
    open('/setup/log');
    await screen.findByRole('list', { name: 'Runs' });
    await userEvent.click(screen.getByRole('button', { name: /next/i }));
    expect(await screen.findByText(/^Page 2/)).toBeTruthy();
    expect(within(screen.getByRole('list', { name: 'Runs' })).getAllByRole('listitem')).toHaveLength(2);
  });
});
