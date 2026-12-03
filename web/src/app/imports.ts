/** T34: HISTORY's imports page (P6 cut-over 2): GET /api/imports, the inbox, imports, undo and redo, the listening time
 *  zone, and cut-over 2's gate (GET /api/imports/gate). Every change is sent with a reason and logged in traqfreq's
 *  runs table. */
import { send, type Posted } from './api';

export const IMPORTS_API = '/api/imports';
export const IMPORTS_GATE_API = '/api/imports/gate';
export const IMPORTS_TZ_API = '/api/imports/timezone';

export type UploadSource = 'spotify' | 'applemusic' | 'lastfm';
export type ApiSource = 'listenbrainz' | 'lastfm_api';
export const UPLOAD_SOURCES: UploadSource[] = ['spotify', 'applemusic', 'lastfm'];
export const API_SOURCES: ApiSource[] = ['listenbrainz', 'lastfm_api'];
/** jimbo-dj's limit per file (512 MB). */
export const MAX_BYTES = 512_000_000;

export type ImportState = 'done' | 'undone' | 'redone';
export type ImportRow = {
  id: number; source: string; label: string; at: number; rows: number | null; added: number | null; note: string | null;
  state: ImportState; state_at?: number; state_reason?: string; listens: number; aside: number;
  can_undo: boolean; can_redo: boolean; why_not?: string;
};
export type Waiting = { name: string; bytes: number };
export type TimeZone = {
  current: string | null; default: string; effective: string; choices: Record<string, string>;
  last: { at: number; reason: string; note: string; before: string | null; after: string | null } | null;
};
export type Imports = {
  owned: boolean; imports: ImportRow[]; total: number; waiting: Record<UploadSource, Waiting[]>; sources: Record<UploadSource, string>;
  api_sources: Record<ApiSource, { label: string; set_up: boolean }>; time_zone: TimeZone;
};
/** What a step answers: its note, and for an upload the files it read. */
export type Step = { ok: true; job: string; run: number; note: string; files?: string[]; added?: number };

export type GateCheck = { id: 'week' | 'uploads' | 'listenbrainz' | 'counted_once' | 'undo_redo'; passed: boolean | null } & Record<string, unknown>;
export type ImportsGate = { cutover: string; copied_at: string | null; week: boolean; passed: boolean; checks: GateCheck[]; checked_at: string };

export const fileApi = (source: UploadSource, name: string) => `${IMPORTS_API}/files/${source}/${encodeURIComponent(name)}`;

export const storeFile = (source: UploadSource, file: File) => send<{ stored: string; bytes: number }>('PUT', fileApi(source, file.name), file);
export const clearFiles = (source: UploadSource) => send<{ cleared: number }>('DELETE', `${IMPORTS_API}/files/${source}`);
export const runImport = (source: UploadSource | ApiSource, reason: string) => send<Step>('POST', `${IMPORTS_API}/${source}`, { reason });
export const undoImport = (id: number, reason: string) => send<Step>('POST', `${IMPORTS_API}/${id}/undo`, { reason });
export const redoImport = (id: number, reason: string) => send<Step>('POST', `${IMPORTS_API}/${id}/redo`, { reason });
export const setTimeZone = (timezone: string, reason: string) => send<Step>('PUT', IMPORTS_TZ_API, { timezone, reason });

/** The server's own words for a refused (409) or failed (422) step; the status alone when it sent none. */
export function failure(r: Posted<unknown>, fallback: string): string {
  return r.ok ? '' : (r.message ?? (r.status ? `${fallback} (${r.status})` : fallback));
}
