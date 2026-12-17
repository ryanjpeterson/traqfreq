/** T39, P6 cut-over 4: the six playlist jobs and cut-over 4's gate, as the API answers them. */
export const PLAYLIST_JOBS_API = '/api/playlists/jobs';
export const PLAYLISTS_GATE_API = '/api/playlists/gate';

export type JobId = 'daily_mix' | 'weekly_mix' | 'dig_mix' | 'this_day' | 'refresh' | 'recluster';
export type JobRun = { id: number; job: string; started_at: number; seconds: number; ok: boolean; note: string; reason: string; undo: string };
export type Job = { id: JobId; label: string; when: string; env: string; next: number | null; last: JobRun | null };
export type JobsState = { owned: boolean; enabled: boolean; started: boolean; tz: string; env: string; jobs: Job[] };

export type C4CheckId = 'week' | 'jobs' | 'servers' | 'switches' | 'undo' | 'p5';
export type C4Check = { id: C4CheckId; passed: boolean | null } & Record<string, unknown>;
export type C4Gate = { cutover: string; copied_at: string; week: boolean; passed: boolean; checks: C4Check[]; checked_at: string };
export type C4JobRow = { job: JobId; label: string; every: 'day' | 'week'; ok_days: string[]; missing: string[]; passed: boolean };
export type C4ServerRow = { server: 'plex' | 'jellyfin' | 'navidrome'; mixes_on: number; used?: boolean; job_pushes: number; days: string[]; missing: string[]; passed: boolean };
