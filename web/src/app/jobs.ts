/** T42, P6 cut-over 6: traqfreq's scheduler, the log page and cut-over 6's gate, as GET /api/jobs, /api/runs and
 *  /api/jobs/gate answer them; a job switched on or off and Run now, each with a reason. */
import { post, type Posted } from './api';
import type { Run } from './cutovers';

export const JOBS_API = '/api/jobs';
export const JOBS_GATE_API = '/api/jobs/gate';
export const RUNS_API = '/api/runs';
/** SETUP's log page: every run in traqfreq's log with its reason and undo. */
export const SETUP_LOG = '/setup/log';

export type SchedJob = {
  id: string; label: string; when: string; when_env: string; cutover: string | null; owned: boolean; env: string; env_on: boolean;
  enabled: boolean; on: boolean; set_at: number | null; set_reason: string | null; last_scheduled: number | null;
  next: number | null; logs: string; last: Run | null; running: boolean;
};
export type P7Job = { id: string; label: string; when: string; why: string };
export type JimbodjJob = { id: string; label: string; enabled: boolean; last_at: number | null; last_ok: boolean | null;
  last_note: string | null; owner: 'traqfreq' | 'p7' };
export type JobsState = {
  scheduler: { enabled: boolean; started: boolean; env: string; tz: string; every: number;
    running: { job: string; label: string; since: number; reason: string } | null };
  jobs: SchedJob[];
  p7: P7Job[];
  jimbodj: { env: string; read: boolean; jobs: JimbodjJob[]; newest: number | null; error: string | null };
};

export type RunsLog = { runs: Run[]; jobs: { job: string; runs: number; failed: number }[]; total: number; offset: number;
  limit: number; job: string | null; failed: boolean };

export type C6CheckId = 'jimbodj' | 'owned' | 'runs' | 'log';
export type C6Check = { id: C6CheckId; passed: boolean | null } & Record<string, unknown>;
export type C6Gate = { passed: boolean; week: boolean; checks: C6Check[]; checked_at: string; tz: string };
export type C6JobRow = {
  job: string; label: string; when: string; on: boolean; passed: boolean | null; due?: number; ran?: number; days?: number;
  week?: boolean; missing?: string[]; missing_n?: number; failed?: { at: string; run: number; note: string }[]; note?: string;
  off?: { env: boolean; env_name: string; at: string | null; reason: string | null };
};
export type C6OwnedRow = { cutover: string; state: string; copied_at: string | null; jobs: string[]; passed: boolean };

export type Switched = { job: string; enabled: boolean; was: boolean; run_id: number; note: string };
export type Started = { started: boolean; job: string; reason: string; label: string; at: number };

export function switchJob(job: string, enabled: boolean, reason: string): Promise<Posted<Switched>> {
  return post<Switched>(`${JOBS_API}/${encodeURIComponent(job)}`, { enabled, reason });
}

export function runJob(job: string, reason: string): Promise<Posted<Started>> {
  return post<Started>(`${JOBS_API}/${encodeURIComponent(job)}/run`, { reason });
}

/** The log page's query: page size, offset, one job or every one, only the runs that didn't end well. */
export function runsUrl(offset: number, limit: number, job: string, failed: boolean): string {
  const q = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (job) q.set('job', job);
  if (failed) q.set('failed', 'true');
  return `${RUNS_API}?${q.toString()}`;
}
