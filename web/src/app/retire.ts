/** T75 (P8): jimbo-dj's retirement (docs/specs/p8-retire-jimbodj.md). The step itself is `traqfreq-cutover retire`;
 *  SETUP shows the state and the P8 gate, read-only. */
export const RETIRE_API = '/api/retire';
export const RETIRE_GATE_API = '/api/retire/gate';

export type RetireArchive = {
  folder: string; path: string; bytes: number; sha256: string; tables: number; rows: number; integrity: string;
  source_changed_at: string | null;
};
export type RetireState = {
  retired: boolean; reads: 'traqfreq' | 'jimbodj' | null; legacy_db_set: boolean; legacy_db_present: boolean;
  at?: string; reason?: string; archive?: RetireArchive | null; archive_check?: { ok: boolean; error?: string };
  leftovers?: Record<string, { jimbodj: number; traqfreq: number }>;
  records: Record<string, { at: string; passed: boolean; accepted?: boolean; reason: string }>;
};
export type P8Check = { id: 'owned' | 'off' | 'switch_off' | 'gates'; passed: boolean } & Record<string, unknown>;
export type P8OwnedRow = { name: string; title: string; state: string };
export type P8SwitchRow = { name: string; clean: boolean; missed: number | null; error: string | null };
export type P8GateRow = {
  id: string; title: string; how: 'live' | 'by_hand'; passed: boolean; accepted?: boolean; error?: string | null;
  record?: { at: string; reason: string; accepted?: boolean } | null;
};
export type P8Gate = {
  passed: boolean; checks: P8Check[]; checked_at: string; frozen: boolean; frozen_at?: string;
  retired: { at: string; reason: string } | null; leftovers?: Record<string, number>;
};
