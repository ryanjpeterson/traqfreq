/** T36: the analyzer on SETUP (P6 cut-over 3): GET /api/analysis/control, /status and /log; Start, Stop, the pause
 *  and the settings, each sent with a reason and logged in traqfreq's runs table; cut-over 3's gate
 *  (GET /api/analysis/gate). Before the copy the reads are jimbo-dj's and every change is refused (409). */
import { useEffect, useState } from 'react';
import { send, type Load } from './api';

export const ANALYSIS_CONTROL_API = '/api/analysis/control';
export const ANALYSIS_STATUS_API = '/api/analysis/status';
export const ANALYSIS_LOG_API = '/api/analysis/log';
export const ANALYSIS_GATE_API = '/api/analysis/gate';
/** How often the card reads again (the agent polls every 20 s). */
export const ANALYZER_REFRESH_MS = 20_000;

export type Priority = 'normal' | 'low' | 'background';
export const PRIORITIES: Priority[] = ['normal', 'low', 'background'];
export type AnalyzerSettings = {
  workers: number | null; priority: Priority; clap: boolean; nightly: boolean; start: string; stop: string;
};
export type Heartbeat = {
  run_id?: string; host?: string; state?: string; done?: number; total?: number; errors?: number; rate?: number | null;
  eta_seconds?: number | null; workers?: number; clap?: boolean; started_at?: number; at?: number; stopping?: boolean;
  paused?: boolean;
};
export type LastRun = {
  exit: number | null; ok: boolean; started_at: number | null; ended_at: number; reason: string | null;
  headline: string | null; meaning: string; tail: string[];
};
export type Pause = { paused: boolean; since: number | null; until: number | null };
export type PointAgent = { env: string; url: string; line: string; back: string; log: string };
export type Control = {
  settings: AnalyzerSettings;
  agent: { online: boolean; host: string | null; cpus: number | null; seen_at: number | null; running: boolean };
  start_requested: boolean; stop_requested: boolean; next_nightly: number | null;
  last_nightly: { window: string; at: number; started: boolean; note: string | null } | null;
  last_start: { reason: string; at: number } | null; last_run: LastRun | null; auto_workers: number;
  install: { dir: string | null; command: string }; pause: Pause; owner: 'traqfreq' | 'jimbo-dj';
  heartbeat: Heartbeat | null; point_agent: PointAgent;
};
export type Progress = {
  version: number; tracks: number; analysed: number; errors: number; remaining: number; pct: number; running: boolean;
  last_result_at: number | null; rate: number | null; eta_seconds: number | null;
};
export type Status = {
  tracks: number; analysed: number; errors: number; versions: Record<string, number>; avg_seconds_per_track: number | null;
  last_analyzed_at: number | null; recent_errors: { rating_key: number; artist: string; title: string; error: string }[];
  progress: Progress; owner: 'traqfreq' | 'jimbo-dj';
};
/** A batch of results: each track as [rating_key, status, version, version before, status before]. */
export type Batch = {
  id: number; at: number; saved: number; errors: number; host: string | null;
  tracks: [number, string, number, number | null, string | null][];
};
export type AnalyzerLog = { batches: Batch[] };

export type AnalyzerCheck = { id: 'week' | 'nights' | 'new_tracks' | 'numbers' | 'p5'; passed: boolean | null } & Record<string, unknown>;
export type AnalyzerGate = { cutover: string; copied_at: string; week: boolean; passed: boolean; checks: AnalyzerCheck[]; checked_at: string };

/** What the settings form changed, as PUT /api/analysis/settings takes it (only the keys that differ). */
export function changedSettings(before: AnalyzerSettings, after: AnalyzerSettings): Partial<AnalyzerSettings> {
  const out: Partial<AnalyzerSettings> = {};
  for (const k of Object.keys(after) as (keyof AnalyzerSettings)[]) {
    if (after[k] !== before[k]) (out as Record<string, unknown>)[k] = after[k];
  }
  return out;
}

/** The workers field: blank is automatic (null), else a whole number; undefined when it isn't one. */
export function parseWorkers(text: string): number | null | undefined {
  const s = text.trim();
  if (s === '') return null;
  return /^\d+$/.test(s) ? Number(s) : undefined;
}

export const startAnalysis = (reason: string) => send<Control>('POST', '/api/analysis/start', { reason });
export const stopAnalysis = (reason: string) => send<Control>('POST', '/api/analysis/stop', { reason });
export const pauseAnalysis = (paused: boolean, hours: number | null, reason: string) =>
  send<Pause>('PUT', '/api/analysis/pause', { paused, ...(hours ? { hours } : {}), reason });
export const saveSettings = (changes: Partial<AnalyzerSettings>, reason: string) =>
  send<Control>('PUT', '/api/analysis/settings', { ...changes, reason });

/** The newest answer, kept while the next read is on its way (undefined before the first, null if it failed). */
export function useSettled<T>(load: Load<T>): T | null | undefined {
  const [last, setLast] = useState<T | null | undefined>(undefined);
  useEffect(() => {
    if (load.state === 'ok') setLast(load.data);
    else if (load.state === 'failed') setLast((v) => (v === undefined ? null : v));
  }, [load]);
  return load.state === 'ok' ? load.data : last;
}

