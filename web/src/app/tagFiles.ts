/** T41, P6 cut-over 5: the file_tags read and cut-over 5's gate, as GET /api/tags/files and /api/tags/gate answer them. */
import type { FilesState } from './tagFix';

export const TAG_FILES_API = '/api/tags/files';
export const TAGS_GATE_C5_API = '/api/tags/gate';

export type FileTagsRun = { id: number; job: string; started_at: number; seconds: number; ok: boolean; note: string;
  reason: string; undo: string; counts: Record<string, number> };
export type FileTagsState = {
  owned: boolean; enabled: boolean; started: boolean; env: string; label: string; when: string; when_env: string; tz: string;
  next: number | null; runs: FileTagsRun[]; status: { read: number; failed: number; last: number | null } | null;
  files: FilesState; rule: Record<string, string>; undo: string;
};

export type C5CheckId = 'week' | 'file_tags' | 'batch' | 'p4';
export type C5Check = { id: C5CheckId; passed: boolean | null } & Record<string, unknown>;
export type C5Gate = { cutover: string; copied_at: string; week: boolean; passed: boolean; checks: C5Check[]; checked_at: string };
export type C5BatchRow = { batch: string; albums: number; files: number; same: boolean; passed: boolean };
