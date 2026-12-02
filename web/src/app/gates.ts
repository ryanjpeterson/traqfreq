import { tf } from '../copy/t';
import { count, fmt } from './history';
import type { Compare } from './periods';

/** What a compare gate's card needs: the P1 gate (HISTORY) and the P2 gate (LIBRARY, T12) answer alike. */
export type GateSummary = Pick<Compare, 'stored' | 'matching' | 'fields' | 'matching_fields' | 'differ' | 'explained' | 'passed'>;

/** "12 stored rows, 11 match; 40 fields, 39 match …" */
export function summary(c: GateSummary): string {
  return tf('compare.summary', {
    rows: count(c.stored, 'row'), matching: fmt(c.matching), fields: count(c.fields, 'field'), mf: fmt(c.matching_fields),
    stale: c.differ ? tf('compare.staleNote', { differ: fmt(c.differ), explained: fmt(c.explained) }) : '',
  });
}
