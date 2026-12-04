/** T40–T41 (P6 cut-over 5): Fix in Plex for albums' genre fields and, with Files too (MUSIC_MOUNT_MODE=rw), the files'
 *  genre tags, as GET /api/tags/fix/plan and /api/tags/fix/batches answer it, and the two writes (apply, undo), each with
 *  a reason. */
import { send } from './api';
import type { Change, IssueKind } from './tags';

export type FixKind = Exclude<IssueKind, 'niche' | 'untagged'>;
export type FixFile = { rating_key: number; title: string | null; path: string; before: string[] | null;
  after: string[] | null; read_at: number | null; error: string | null };
export type FixItem = { album_key: number; title: string | null; artist: string | null; year: number | null;
  before: string[]; after: string[]; changes: Change[]; files?: FixFile[] };
export type FilesState = { mode: string; env: string; writable: boolean; why: string | null;
  read?: { read: number; failed: number; last: number | null } };
export type FixPlan = {
  kinds: FixKind[]; fixable: { kind: FixKind; label: string; albums: number }[]; albums: number; items: FixItem[];
  digest: string | null; owned: boolean; set_up: string[]; albums_asked: number[] | null; too_many: boolean;
  max_albums: number; files: FilesState; files_note: string | null; files_asked: boolean; file_count: number;
  files_unread: number; rule: Record<string, string>; can_apply: boolean;
};
export type Applied = { batch: string | null; applied: number; skipped: { album_key: number; title: string | null; why: string }[];
  failed: { album_key: number; title: string | null; why: string }[]; note: string; undo: string | null; files: number;
  files_error: string | null };
export type Undone = { batch: string; undone: number; files: number; failed: { album_key: number; title: string | null; why: string }[] };
export type BatchAlbum = { album_key: number; title: string | null; artist: string | null; before: string[]; after: string[];
  undone_at: number | null };
export type Batch = {
  batch: string; applied_at: number; albums: number; undone: number; kinds: FixKind[]; items: BatchAlbum[]; files: number;
  files_undone: number; by: 'traqfreq' | 'jimbo-dj'; reason: string | null; standing: number; files_standing: number; undo: string | null;
  log: { id: number; at: number; action: 'apply' | 'undo'; reason: string; run_id: number | null }[];
};
export type Batches = { owned: boolean; batches: Batch[]; rule: Record<string, string> };

export const FIX_BATCHES_API = '/api/tags/fix/batches';
export const fixPlanApi = (kinds: string[], files = false) =>
  `/api/tags/fix/plan?kinds=${encodeURIComponent(kinds.join(','))}${files ? '&files=1' : ''}`;
export const applyFix = (kinds: string[], digest: string, reason: string, files = false) =>
  send<Applied>('POST', '/api/tags/fix/apply', { kinds, digest, reason, files });
export const undoBatch = (batch: string, reason: string) =>
  send<Undone>('POST', `/api/tags/fix/batches/${encodeURIComponent(batch)}/undo`, { reason });
