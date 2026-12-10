import { Px } from '@/components/NumLink';
import { Section } from '@/components/ui/kit';
import { StatusBadge, type StatusState } from '@/components/StatusBadge';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { unixUtc } from '@/app/cutovers';
import { count } from '@/app/history';
import {
  TAG_FILES_API, TAGS_GATE_C5_API,
  type C5BatchRow, type C5Check, type C5Gate, type FileTagsRun, type FileTagsState,
} from '@/app/tagFiles';
import { Check, Line, Note, Pad, Rows, Waiting } from './blocks';

const utc = (at: number | null | undefined) => unixUtc(at, t('time.utc'));
const n = (v: unknown) => (typeof v === 'number' ? v.toLocaleString('en') : String(v ?? '–'));

/** T41: cut-over 5's file_tags read (jimbo-dj's job, on traqfreq's copy) on SETUP and TAGS, on jimbo-ui only: its time,
 *  the next run, what traqfreq's file_tags holds, how the music is mounted, and the last runs. Read-only: a run now is
 *  traqfreq-cutover file-tags. Before the copy jimbo-dj still reads the files. */
export function TagFilesCard() {
  const load = useGet<FileTagsState>(TAG_FILES_API);
  const s = load.state === 'ok' ? load.data : null;
  const [state, label]: [StatusState, StringKey] = !s || !s.owned ? ['off', 'c5.files.jimbodj']
    : s.enabled ? ['ready', 'c5.files.on'] : ['needs', 'c5.files.off'];
  return (
    <Section title={t('c5.files')} flush action={s ? <StatusBadge state={state} label={t(label)} /> : undefined}>
      {load.state === 'loading' && <Pad><Waiting text={t('c5.files.loading')} /></Pad>}
      {load.state === 'failed' && <Pad><p>{t('c5.files.failed')}</p></Pad>}
      {s && (
        <>
          <Pad><p data-px="label">{t(s.owned ? 'c5.files.body' : 'c5.files.notOwned')}</p></Pad>
          <Rows label={t('c5.files')}>
            <Line label={s.label} hint={<Px kind="setting">{[tf('c5.files.when', { when: s.when, env: s.when_env }),
              s.owned && s.next ? tf('c5.files.next', { at: utc(s.next) }) : null].filter(Boolean).join(' · ')}</Px>} />
            {s.status && (
              <Line label={<Px kind="fact">{tf('c5.files.held', { read: count(s.status.read, 'file'), failed: n(s.status.failed),
                at: s.status.last ? utc(s.status.last) : '–' })}</Px>} />
            )}
            <Line label={tf('c5.files.mount', { mode: s.files.mode })}
              hint={t(s.files.mode === 'rw' ? 'c5.files.mountRw' : 'c5.files.mountRo')} />
          </Rows>
          <Rows label={t('c5.files.runs')}>
            {s.runs.length === 0 && <Pad><Note>{t('c5.files.never')}</Note></Pad>}
            {s.runs.slice(0, 4).map((r) => <RunLine key={r.id} r={r} />)}
          </Rows>
          <Pad><Note><Px kind="rule">{tf('c5.files.source', { tz: s.tz })}</Px></Note></Pad>
        </>
      )}
    </Section>
  );
}

function RunLine({ r }: { r: FileTagsRun }) {
  return (
    // PX (TX5): a run's stamp, and its counts: that run's own facts (each run is a row of the log, setup.runs).
    <Line label={<Px kind="date">{utc(r.started_at)}</Px>} hint={<Px kind="fact">{[r.note, r.reason].filter(Boolean).join(' · ')}</Px>}>
      <StatusBadge state={r.ok ? 'ready' : 'needs'} label={t(r.ok ? 'c5.files.ok' : 'c5.files.notOk')} />
    </Line>
  );
}

// --- cut-over 5's gate ------------------------------------------------------------------------------------------
const gateState = (p: boolean | null): [StatusState, StringKey] =>
  p === null ? ['off', 'c5.gate.notChecked'] : p ? ['ready', 'c5.gate.passed'] : ['needs', 'c5.gate.notPassed'];

/** Cut-over 5's gate (GET /api/tags/gate) on SETUP and TAGS: its four checks with what each found. 409 = before the
 *  copy. */
export function TagsFixGateCard() {
  const load = useGet<C5Gate>(TAGS_GATE_C5_API);
  const [state, label] = load.state === 'ok' ? gateState(load.data.passed) : ['off', 'c5.gate.notChecked'] as const;
  return (
    <Section title={<Px kind="label">{t('c5.gate')}</Px>} flush action={load.state === 'ok' ? <StatusBadge state={state} label={t(label)} /> : undefined}>
      {load.state === 'loading' && <Pad><Waiting text={t('c5.gate.loading')} /></Pad>}
      {load.state === 'failed' && <Pad><p data-px="label">{t(load.status === 409 ? 'c5.gate.waits' : 'c5.gate.failed')}</p></Pad>}
      {load.state === 'ok' && (
        <Rows label={t('c5.gate')}>
          {load.data.checks.map((c) => <GateLine key={c.id} c={c} />)}
        </Rows>
      )}
      <Pad><Note><Px kind="id">{t('c5.gate.source')}</Px></Note></Pad>
    </Section>
  );
}

function GateLine({ c }: { c: C5Check }) {
  const [state, label] = gateState(c.passed);
  const lines: string[] = [];
  if (c.id === 'week') {
    if (typeof c.error === 'string' && c.error) lines.push(c.error);
    lines.push(tf('c5.gate.weekBody', { days: n(c.days) }));
    if (Array.isArray(c.moved) && c.moved.length) lines.push(tf('c5.gate.moved', { tables: c.moved.join(', '), n: n(c.missed) }));
  } else if (c.id === 'file_tags') {
    lines.push(tf('c5.gate.readsBody', { n: n((c.ok_days as string[] | undefined)?.length ?? 0) }));
    if (Array.isArray(c.missing) && c.missing.length) lines.push(tf('c5.gate.missing', { days: c.missing.join(', ') }));
    for (const f of (c.failed as { day: string; note: string }[] | undefined) ?? []) lines.push(`${f.day}: ${f.note}`);
  } else if (c.id === 'batch') {
    lines.push(tf('c5.gate.batchBody', { applied: n(c.applied), undone: n(c.undone), files: n(c.with_files), standing: n(c.not_undone) }));
    for (const r of (c.rows as C5BatchRow[] | undefined) ?? []) {
      lines.push(tf('c5.gate.batchRow', { batch: r.batch, albums: count(r.albums ?? 0, 'album'), files: count(r.files ?? 0, 'file'),
        same: t(r.same ? 'c5.gate.same' : 'c5.gate.notSame') }));
    }
  } else if (c.id === 'p4') {
    if (typeof c.note === 'string') lines.push(c.note);
    else if (Array.isArray(c.failed) && c.failed.length) lines.push(tf('c5.gate.p4Failed', { checks: c.failed.join(', ') }));
    else lines.push(t('c5.gate.p4Ok'));
  }
  return (
    <Check name={t(`c5.gate.${c.id}` as StringKey)} state={state} label={t(label)} rule={t(`c5.gate.${c.id}.rule` as StringKey)}>
      {lines.map((l, k) => <Note key={k}>{l}</Note>)}
    </Check>
  );
}
