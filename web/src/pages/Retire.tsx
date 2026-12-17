import type { ReactNode } from 'react';
import { Section } from '@/components/ui/kit';
import { StatusBadge, type StatusState } from '@/components/StatusBadge';
import { Px } from '@/components/NumLink';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import {
  RETIRE_API, RETIRE_GATE_API,
  type P8Check, type P8Gate, type P8GateRow, type P8OwnedRow, type P8SwitchRow, type RetireState,
} from '@/app/retire';
import { Check, Note, Pad, Rows, Waiting } from './blocks';

const n = (v: unknown) => (typeof v === 'number' ? v.toLocaleString('en') : String(v ?? '–'));
const passState = (p: boolean): [StatusState, StringKey] => (p ? ['ready', 'retire.passed'] : ['needs', 'retire.notPassed']);

/** T75 (P8): retiring jimbo-dj on SETUP, read-only (jimbo-ui blocks only). Where traqfreq reads from, the retirement
 *  (when, why, jimbo-dj's final archive, the leftovers copied) or what it waits for: the P8 gate's four checks. Once
 *  retired the gate is frozen as it was. The step itself is `traqfreq-cutover retire --reason …` on the mini. */
export function RetireCard() {
  const st = useGet<RetireState>(RETIRE_API);
  const gate = useGet<P8Gate>(RETIRE_GATE_API);
  const retired = st.state === 'ok' && st.data.retired;
  const badge = st.state !== 'ok' ? undefined
    : retired ? <StatusBadge state="ready" label={t('retire.retired')} />
      : <StatusBadge state="off" label={t('retire.notRetired')} />;
  return (
    <Section title={<Px kind="label">{t('retire.card')}</Px>} flush action={badge}>
      {st.state === 'loading' && <Pad><Waiting text={t('retire.loading')} /></Pad>}
      {st.state === 'failed' && <Pad><p>{t('retire.failed')}</p></Pad>}
      {st.state === 'ok' && (
        <Pad>
          <div className="space-y-2">
            <p>{t(st.data.reads === 'traqfreq' ? 'retire.reads.traqfreq' : st.data.reads === 'jimbodj' ? 'retire.reads.jimbodj' : 'retire.reads.none')}</p>
            {retired && (
              <>
                <p><Px kind="date">{tf('retire.when', { at: st.data.at ?? '–', reason: st.data.reason ?? '–' })}</Px></p>
                {st.data.archive && (
                  <Note><Px kind="fact">{tf('retire.archive', {
                    folder: st.data.archive.folder, rows: n(st.data.archive.rows), tables: n(st.data.archive.tables),
                    sha: st.data.archive.sha256.slice(0, 12),
                  })}</Px></Note>
                )}
                {st.data.archive_check && (
                  <Note>{t(st.data.archive_check.ok ? 'retire.archive.ok' : 'retire.archive.bad')}</Note>
                )}
                {st.data.legacy_db_set && <Note>{t('retire.envLeft')}</Note>}
              </>
            )}
            {!retired && <Note>{t('retire.how')}</Note>}
          </div>
        </Pad>
      )}
      {gate.state === 'loading' && <Pad><Waiting text={t('retire.gate.loading')} /></Pad>}
      {gate.state === 'failed' && <Pad><p>{t('retire.gate.failed')}</p></Pad>}
      {gate.state === 'ok' && (
        <Rows label={t('retire.gate')}>
          {gate.data.checks.map((c) => <GateLine key={c.id} c={c} />)}
        </Rows>
      )}
      <Pad>
        {gate.state === 'ok' && gate.data.frozen && <Note><Px kind="date">{tf('retire.gate.frozen', { at: gate.data.frozen_at ?? '–' })}</Px></Note>}
        <Note><Px kind="id">{t('retire.source')}</Px></Note>
      </Pad>
    </Section>
  );
}

function GateLine({ c }: { c: P8Check }) {
  const [state, label] = passState(c.passed);
  const lines: ReactNode[] = [];
  if (typeof c.error === 'string' && c.error) lines.push(c.error);
  if (c.id === 'owned') {
    for (const r of (c.rows as P8OwnedRow[] | undefined) ?? []) lines.push(tf('retire.gate.ownedRow', { title: r.title, state: r.state.replace(/_/g, ' ') }));
  } else if (c.id === 'off') {
    if (c.changed_at) lines.push(<Px kind="date">{tf('retire.gate.offRow', { at: String(c.changed_at), days: n(c.days) })}</Px>);
    if (c.open) lines.push(t('retire.gate.open'));
  } else if (c.id === 'switch_off') {
    for (const r of (c.rows as P8SwitchRow[] | undefined) ?? []) {
      lines.push(r.error ? `${r.name}: ${r.error}` : <Px kind="fact">{tf(r.clean ? 'retire.gate.cleanRow' : 'retire.gate.dirtyRow', { name: r.name, missed: n(r.missed) })}</Px>);
    }
  } else if (c.id === 'gates') {
    for (const r of (c.rows as P8GateRow[] | undefined) ?? []) {
      const how = t(r.how === 'by_hand' ? 'retire.gate.byHand' : 'retire.gate.live');
      const st = r.accepted ? 'retire.accepted' : r.passed ? 'retire.passed' : 'retire.notPassed';
      lines.push(<Px kind="label">{tf('retire.gate.gateRow', { title: r.title, how, state: t(st) })}</Px>);
      if (!r.passed && r.error) lines.push(r.error);
      if (r.record) lines.push(<Px kind="date">{tf(r.accepted ? 'retire.gate.accepted' : 'retire.gate.recorded', { at: r.record.at, reason: r.record.reason })}</Px>);
    }
  }
  return (
    <Check name={t(`retire.gate.${c.id}` as StringKey)} state={state} label={t(label)} rule={t(`retire.gate.${c.id}.rule` as StringKey)}>
      {lines.map((l, k) => <Note key={k}>{l}</Note>)}
    </Check>
  );
}
