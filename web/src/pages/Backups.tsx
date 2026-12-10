import { Px } from '@/components/NumLink';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Section } from '@/components/ui/kit';
import { TextField } from '@/components/ui/forms';
import { toast } from '@/components/ui/feedback';
import { StatusBadge, type StatusState } from '@/components/StatusBadge';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { unixUtc } from '@/app/cutovers';
import { failure } from '@/app/imports';
import { runJob } from '@/app/jobs';
import {
  BACKUPS_API, BACKUPS_GATE_API, BACKUP_JOB, megabytes,
  type Backup, type Backups, type C7Check, type C7Gate, type C7RestoreGate,
} from '@/app/backups';
import { Check, Label, Line, Note, Pad, Rows, Waiting } from './blocks';

const utc = (at: number | null | undefined) => unixUtc(at, t('time.utc'));
const n = (v: unknown) => (typeof v === 'number' ? v.toLocaleString('en') : String(v ?? '–'));

/** T44 (P6 cut-over 7): traqfreq's nightly backups on SETUP, on jimbo-ui only (TextField, Button, toast, blocks). When
 *  the backup runs and what it keeps, Back up now with a reason (the scheduler's Run now), each kept backup with its
 *  check, the newest restore on the laptop, and where jimbo-backup takes them. */
export function BackupsCard() {
  const [reload, setReload] = useState(0);
  const load = useGet<Backups>(BACKUPS_API, reload);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const b = load.state === 'ok' ? load.data : null;
  const why = reason.trim();
  const [state, label]: [StatusState, StringKey] = !b?.latest ? ['off', 'c7.none']
    : b.latest.ok ? ['ready', 'c7.ok'] : ['needs', 'c7.notOk'];

  const backUp = async () => {
    setBusy(true);
    const r = await runJob(BACKUP_JOB, why);
    setBusy(false);
    if (r.ok) toast({ title: t('c7.started') });
    else toast({ title: t('c6.jobs.refused'), body: failure(r, t('c6.jobs.refusedBody')), tone: 'error' });
    setReload((x) => x + 1);
  };

  return (
    <Section title={t('c7.title')} flush action={b ? <StatusBadge state={state} label={t(label)} /> : undefined}>
      {load.state === 'loading' && <Pad><Waiting text={t('c7.loading')} /></Pad>}
      {load.state === 'failed' && <Pad><p>{t('c7.failed')}</p></Pad>}
      {b && (
        <>
          <Pad>
            <p data-px="setting">{tf('c7.body', { when: b.job.when, daily: n(b.keep.daily), weekly: n(b.keep.weekly) })}</p>
            {!b.ready && <p>{t('c7.notReady')}</p>}
            {b.latest && <Note><Px kind="date">{tf('c7.latest', { at: utc(b.latest.at), note: b.latest.note })}</Px></Note>}
            {b.job.on && b.job.next && <Note><Px kind="date">{tf('c6.jobs.next', { at: utc(b.job.next) })}</Px></Note>}
            {!b.job.env_on && <Note>{tf('c6.jobs.envOff', { env: b.job.env })}</Note>}
            <TextField label={t('c6.jobs.reason')} value={reason} onChange={setReason} hint={t('c7.reasonHint')} />
            <div>
              <Button size="sm" variant="secondary" disabled={!why || busy || !b.ready || b.job.running} onClick={backUp}>
                {t('c7.run')}
              </Button>
            </div>
          </Pad>
          <Pad><Label>{t('c7.kept')}</Label></Pad>
          {b.backups.length === 0 ? <Pad><p>{t('c7.keptNone')}</p></Pad> : (
            <Rows label={t('c7.kept')}>
              {b.backups.map((k) => <BackupLine key={k.id} k={k} />)}
            </Rows>
          )}
          <Pad>
            <Label>{t('c7.restore')}</Label>
            <p>{b.restore ? tf('c7.restoreLast', { at: utc(b.restore.started_at), note: b.restore.note }) : t('c7.restoreNone')}</p>
            <Note><Px kind="id">{t('c7.restoreHow')}</Px></Note>
            <Note>{t('c7.hook')}</Note>
            <Note>{t('c7.source')}</Note>
          </Pad>
        </>
      )}
    </Section>
  );
}

function BackupLine({ k }: { k: Backup }) {
  const files = Object.entries(k.files).map(([name, f]) => (f.missing ? tf('c7.fileMissing', { name })
    : tf(f.ok ? 'c7.fileOk' : 'c7.fileBad', { name, rows: n(f.rows), tables: n(f.tables) })));
  const hint = [t(k.kept === 'weekly' ? 'c7.weekly' : 'c7.daily'), tf('unit.mb', { n: megabytes(k.bytes) }), utc(k.at), ...files]
    .join(' · ');
  return (
    // PX (TX5): a backup's size, stamp and its files' rows and tables are that backup's own facts (its rows are in the
    // backup file, not served).
    <Line label={<Px kind="id">{k.id}</Px>} hint={<Px kind="fact">{hint}</Px>}>
      <StatusBadge state={k.ok ? 'ready' : 'needs'} label={t(k.ok ? 'c7.checked' : 'c7.notChecked')} />
    </Line>
  );
}

// --- cut-over 7's gate ------------------------------------------------------------------------------------------
const gateState = (p: boolean): [StatusState, StringKey] => (p ? ['ready', 'c6.gate.passed'] : ['needs', 'c6.gate.notPassed']);

/** Cut-over 7's gate (GET /api/backups/gate) on SETUP: its four checks with what each found. */
export function BackupsGateCard() {
  const load = useGet<C7Gate>(BACKUPS_GATE_API);
  const [state, label] = load.state === 'ok' ? gateState(load.data.passed) : ['off', 'c6.gate.notChecked'] as const;
  return (
    <Section title={<Px kind="label">{t('c7.gate')}</Px>} flush action={load.state === 'ok' ? <StatusBadge state={state} label={t(label)} /> : undefined}>
      {load.state === 'loading' && <Pad><Waiting text={t('c7.gate.loading')} /></Pad>}
      {load.state === 'failed' && <Pad><p>{t('c6.gate.failed')}</p></Pad>}
      {load.state === 'ok' && (
        <Rows label={t('c7.gate')}>
          {load.data.checks.map((c) => <GateLine key={c.id} c={c} />)}
        </Rows>
      )}
      <Pad><Note><Px kind="id">{t('c7.gate.source')}</Px></Note></Pad>
    </Section>
  );
}

function GateLine({ c }: { c: C7Check }) {
  const [state, label] = gateState(c.passed);
  const lines: string[] = [];
  if (typeof c.error === 'string' && c.error) lines.push(c.error);
  if (c.id === 'week') {
    if (typeof c.note === 'string') lines.push(c.note);
    else {
      lines.push(tf('c7.gate.weekRow', { ran: n(c.ran), due: n(c.due), when: String(c.when) })
        + (c.week === false ? ` ${tf('c7.gate.weekShort', { days: n(c.days) })}` : ''));
      for (const m of (c.missing as string[] | undefined) ?? []) lines.push(tf('c7.gate.weekMissed', { at: m }));
      for (const f of (c.failed as { at: string; note: string }[] | undefined) ?? []) lines.push(tf('c7.gate.weekFailed', { at: f.at, note: f.note }));
    }
  } else if (c.id === 'kept') {
    const rows = (c.rows as unknown[] | undefined) ?? [];
    lines.push(c.newest ? tf('c7.gate.keptRow', { n: n(rows.length), newest: String(c.newest) }) : t('c7.keptNone'));
    if (c.newest && !c.fresh) lines.push(tf('c7.gate.keptStale', { due: String(c.due ?? '–') }));
    for (const id of (c.bad as string[] | undefined) ?? []) lines.push(tf('c7.gate.keptBad', { id }));
    for (const id of (c.extra as string[] | undefined) ?? []) lines.push(tf('c7.gate.keptExtra', { id }));
  } else if (c.id === 'check') {
    if (!c.backup) lines.push(t('c7.keptNone'));
    for (const [name, f] of Object.entries((c.files as Record<string, { missing?: boolean; integrity?: unknown; sha256_same?: boolean; differ?: Record<string, unknown> }> | undefined) ?? {})) {
      lines.push(f.missing ? tf('c7.fileMissing', { name }) : tf('c7.gate.checkRow', {
        name, integrity: f.integrity === 'ok' ? 'ok' : String(f.integrity),
        sha: t(f.sha256_same ? 'c7.gate.same' : 'c7.gate.differs'), differ: n(Object.keys(f.differ ?? {}).length),
      }));
    }
  } else if (c.id === 'restore') {
    const r = c.newest as { at: string; note: string; gates: Record<string, C7RestoreGate> } | null;
    if (!r) lines.push(t('c7.restoreNone'));
    else {
      lines.push(`${r.at}: ${r.note}`);
      for (const [g, v] of Object.entries(r.gates)) {
        lines.push(`${g}: ${v.equal ? t('c7.gate.equal') : v.error ?? tf('c7.gate.differN', { n: n(v.differ_n) })}`);
      }
    }
  }
  return (
    <Check name={t(`c7.gate.${c.id}` as StringKey)} state={state} label={t(label)} rule={t(`c7.gate.${c.id}.rule` as StringKey)}>
      {lines.map((l, k) => <Note key={k}>{l}</Note>)}
    </Check>
  );
}
