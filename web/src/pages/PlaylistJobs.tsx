import { Px } from '@/components/NumLink';
import { Section } from '@/components/ui/kit';
import { StatusBadge, type StatusState } from '@/components/StatusBadge';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { unixUtc } from '@/app/cutovers';
import {
  PLAYLIST_JOBS_API, PLAYLISTS_GATE_API,
  type C4Check, type C4Gate, type C4JobRow, type C4ServerRow, type Job, type JobsState,
} from '@/app/playlistJobs';
import { Check, Line, Note, Pad, Rows, Waiting } from './blocks';

const utc = (at: number | null | undefined) => unixUtc(at, t('time.utc'));
const n = (v: unknown) => (typeof v === 'number' ? v.toLocaleString('en') : String(v ?? '–'));

/** T39: cut-over 4's six playlist jobs (jimbo-dj's, on traqfreq's copy), on SETUP and PLAYLISTS, on jimbo-ui only:
 *  each with jimbo-dj's time, the next run and the last run's note. Read-only: a job is run by hand with
 *  traqfreq-cutover job, and undone from its run. Before the copy jimbo-dj still runs them. */
export function PlaylistJobsCard() {
  const load = useGet<JobsState>(PLAYLIST_JOBS_API);
  const s = load.state === 'ok' ? load.data : null;
  const [state, label]: [StatusState, StringKey] = !s ? ['off', 'c4.jobs.jimbodj']
    : !s.owned ? ['off', 'c4.jobs.jimbodj'] : s.enabled ? ['ready', 'c4.jobs.on'] : ['needs', 'c4.jobs.off'];
  return (
    <Section title={t('c4.jobs')} flush action={s ? <StatusBadge state={state} label={t(label)} /> : undefined}>
      {load.state === 'loading' && <Pad><Waiting text={t('c4.jobs.loading')} /></Pad>}
      {load.state === 'failed' && <Pad><p>{t('c4.jobs.failed')}</p></Pad>}
      {s && (
        <>
          <Pad><p data-px="label">{t(s.owned ? 'c4.jobs.body' : 'c4.jobs.notOwned')}</p></Pad>
          <Rows label={t('c4.jobs')}>
            {s.jobs.map((j) => <JobLine key={j.id} j={j} owned={s.owned} />)}
          </Rows>
          <Pad><Note><Px kind="rule">{tf('c4.jobs.source', { tz: s.tz })}</Px></Note></Pad>
        </>
      )}
    </Section>
  );
}

function JobLine({ j, owned }: { j: Job; owned: boolean }) {
  const hint = [tf('c4.jobs.when', { when: j.when, env: j.env }),
    owned && j.next ? tf('c4.jobs.next', { at: utc(j.next) }) : null,
    j.last ? tf('c4.jobs.last', { at: utc(j.last.started_at), note: j.last.note }) : t('c4.jobs.never')].filter(Boolean).join(' · ');
  return (
    // PX (TX5): a job's schedule is a setting (.env), its stamps dates.
    <Line label={t(`c4.job.${j.id}` as StringKey)} hint={<Px kind="setting">{hint}</Px>}>
      {j.last && <StatusBadge state={j.last.ok ? 'ready' : 'needs'} label={t(j.last.ok ? 'c4.jobs.ok' : 'c4.jobs.notOk')} />}
    </Line>
  );
}

// --- cut-over 4's gate ------------------------------------------------------------------------------------------
const gateState = (p: boolean | null): [StatusState, StringKey] =>
  p === null ? ['off', 'c4.gate.notChecked'] : p ? ['ready', 'c4.gate.passed'] : ['needs', 'c4.gate.notPassed'];

/** Cut-over 4's gate (GET /api/playlists/gate) on SETUP and PLAYLISTS: its six checks with what each found. 409 = before
 *  the copy. */
export function PlaylistJobsGateCard() {
  const load = useGet<C4Gate>(PLAYLISTS_GATE_API);
  const [state, label] = load.state === 'ok' ? gateState(load.data.passed) : ['off', 'c4.gate.notChecked'] as const;
  return (
    <Section title={<Px kind="label">{t('c4.gate')}</Px>} flush action={load.state === 'ok' ? <StatusBadge state={state} label={t(label)} /> : undefined}>
      {load.state === 'loading' && <Pad><Waiting text={t('c4.gate.loading')} /></Pad>}
      {load.state === 'failed' && <Pad><p data-px="label">{t(load.status === 409 ? 'c4.gate.waits' : 'c4.gate.failed')}</p></Pad>}
      {load.state === 'ok' && (
        <Rows label={t('c4.gate')}>
          {load.data.checks.map((c) => <GateLine key={c.id} c={c} />)}
        </Rows>
      )}
      <Pad><Note><Px kind="id">{t('c4.gate.source')}</Px></Note></Pad>
    </Section>
  );
}

function GateLine({ c }: { c: C4Check }) {
  const [state, label] = gateState(c.passed);
  const lines: string[] = [];
  const ok = (p: boolean) => t(p ? 'c4.gate.check.ok' : 'c4.gate.check.no');
  if (c.id === 'week') {
    if (typeof c.error === 'string' && c.error) lines.push(c.error);
    lines.push(tf('c4.gate.weekBody', { days: n(c.days) }));
    if (Array.isArray(c.moved) && c.moved.length) lines.push(tf('c4.gate.moved', { tables: c.moved.join(', '), n: n(c.missed) }));
  } else if (c.id === 'jobs') {
    for (const r of (c.rows as C4JobRow[]) ?? []) {
      lines.push(r.every === 'day'
        ? tf('c4.gate.jobDays', { job: t(`c4.job.${r.job}` as StringKey), n: n(r.ok_days.length), state: ok(r.passed) })
        : tf('c4.gate.jobWeek', { job: t(`c4.job.${r.job}` as StringKey), state: ok(r.passed) }));
    }
  } else if (c.id === 'servers') {
    for (const r of (c.rows as C4ServerRow[]) ?? []) {
      lines.push(r.used === false
        ? tf('c4.gate.serverUnused', { server: t(`c4.server.${r.server}` as StringKey) })
        : tf('c4.gate.server', { server: t(`c4.server.${r.server}` as StringKey), on: n(r.mixes_on), pushes: n(r.job_pushes), days: n(r.days.length), state: ok(r.passed) }));
    }
  } else if (c.id === 'switches') {
    lines.push(tf('c4.gate.switchesBody', { pushes: n(c.pushes), wrong: n(c.wrong) }));
  } else if (c.id === 'undo') {
    lines.push(tf('c4.gate.undoBody', { pushes: n(c.pushes), without: n(c.without_undo), undone: n(c.undone), redone: n(c.redone) }));
  } else if (c.id === 'p5') {
    lines.push(typeof c.note === 'string' ? c.note : t('c4.gate.p5Body'));
  }
  return (
    <Check name={t(`c4.gate.${c.id}` as StringKey)} state={state} label={t(label)} rule={t(`c4.gate.${c.id}.rule` as StringKey)}>
      {lines.map((l, k) => <Note key={k}>{l}</Note>)}
    </Check>
  );
}
