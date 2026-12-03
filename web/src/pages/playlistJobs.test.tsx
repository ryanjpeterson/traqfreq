import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import { PlaylistJobsCard, PlaylistJobsGateCard } from './PlaylistJobs';
import { PLAYLIST_JOBS_API, PLAYLISTS_GATE_API } from '../app/playlistJobs';
import ANSWERS from './playlistJobs.answers.json';

// T39: cut-over 4's playlist jobs and gate cards (SETUP and PLAYLISTS), on traqfreq's own answers on the fixture with
// stand-in servers (scripts/playlist_jobs_answers.py): before the copy, and after a simulated week.
type Phase = { jobs: unknown; gate: unknown };
const A = ANSWERS as unknown as { before: Phase; after: Phase };

function api(p: Phase, gateStatus = 200) {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url === PLAYLIST_JOBS_API) return { ok: true, status: 200, json: async () => p.jobs };
    if (url === PLAYLISTS_GATE_API) return { ok: gateStatus === 200, status: gateStatus, json: async () => p.gate };
    return { ok: false, status: 503, json: async () => ({}) };
  }));
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('playlist jobs and cut-over 4\'s gate (T39)', () => {
  it('before the copy: jimbo-dj runs the jobs, the gate waits', async () => {
    api(A.before, 409);
    render(<><PlaylistJobsCard /><PlaylistJobsGateCard /></>);
    expect(await screen.findByText('jimbo-dj runs them')).toBeTruthy();
    expect(screen.getByText(/Until cut-over 4's copy jimbo-dj runs these jobs/)).toBeTruthy();
    const jobs = screen.getByRole('list', { name: 'Playlist jobs' });
    expect(within(jobs).getAllByRole('listitem')).toHaveLength(6);
    expect(within(jobs).getByText('Daily mix')).toBeTruthy();
    expect(within(jobs).getByText(/Every day at 06:00 \(SCHEDULE_DAILY_MIX\) · not run here yet/)).toBeTruthy();
    expect(await screen.findByText('The gate waits for cut-over 4\'s copy: nothing to check yet.')).toBeTruthy();
  });

  it('after a week: each job\'s last run and next time, and the gate\'s six checks passed', async () => {
    api(A.after);
    render(<><PlaylistJobsCard /><PlaylistJobsGateCard /></>);
    expect(await screen.findByText('traqfreq runs them')).toBeTruthy();
    const jobs = await screen.findByRole('list', { name: 'Playlist jobs' });
    expect(within(jobs).getByText(/last .*: Daily mix: 2 tracks .* Pushed 3\./)).toBeTruthy();
    expect(within(jobs).getByText(/Re-cluster the library: skipped: only 60% of the library is analysed/)).toBeTruthy();
    expect(within(jobs).getByText(/Every Sun at 04:00 \(SCHEDULE_RECLUSTER\) · next /)).toBeTruthy();
    const gate = await screen.findByRole('list', { name: 'Cut-over 4 gate' });
    expect(within(gate).getAllByRole('listitem')).toHaveLength(6);
    expect(within(gate).getByText('Daily mix: 7 of 7 days, fine')).toBeTruthy();
    expect(within(gate).getByText('Navidrome: 1 mixes on, 7 job pushes, 7 of 7 days, fine')).toBeTruthy();
    expect(within(gate).getByText(/pushes, 0 against their switch/)).toBeTruthy();
    expect(within(gate).getByText(/1 undone, 1 pushed again after/)).toBeTruthy();
    expect(screen.getAllByText('Passed').length).toBeGreaterThan(0);
  });
});
