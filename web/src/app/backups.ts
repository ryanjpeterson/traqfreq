/** T44, P6 cut-over 7: traqfreq's nightly backups and cut-over 7's gate, as GET /api/backups and /api/backups/gate
 *  answer them. Back up now is the scheduler's Run now for the backup job (with a reason). */
import type { Run } from './cutovers';
import type { SchedJob } from './jobs';

export const BACKUPS_API = '/api/backups';
export const BACKUPS_GATE_API = '/api/backups/gate';
export const BACKUP_JOB = 'backup';

export type BackupFile = {
  ok: boolean; missing?: boolean; integrity?: 'ok' | string[]; tables?: number; rows?: number;
  differ?: Record<string, { live: number | null; backup: number | null }>; bytes?: number; sha256?: string;
};
export type Backup = { id: string; at: number | null; ok: boolean; kept: 'daily' | 'weekly' | null; bytes: number;
  files: Record<string, BackupFile> };
export type Backups = {
  dir: string; keep: { daily: number; weekly: number }; files: string[]; backups: Backup[];
  latest: { id: string; at: number; ok: boolean; note: string; run_id: number } | null;
  restore: Run | null; ready: boolean; job: SchedJob;
};

export type C7CheckId = 'week' | 'kept' | 'check' | 'restore';
export type C7Check = { id: C7CheckId; passed: boolean } & Record<string, unknown>;
export type C7Gate = { passed: boolean; week: boolean; checks: C7Check[]; checked_at: string; tz: string;
  gates: Record<string, string> };
export type C7RestoreGate = { equal: boolean; differ_n: number; error: string | null };

/** Bytes as MB (one decimal under 10 MB). */
export function megabytes(bytes: number): string {
  const mb = bytes / 1e6;
  return mb < 10 ? mb.toFixed(1) : Math.round(mb).toLocaleString('en');
}
