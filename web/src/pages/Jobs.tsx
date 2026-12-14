import { useState, type ReactNode } from 'react';
import { Button } from '@/components/ui/button';
import { Page, Pager, Section, SelectField, SwitchRow } from '@/components/ui/kit';
import { Switch } from '@/components/ui/switch';
import { TextField } from '@/components/ui/forms';
import { toast } from '@/components/ui/feedback';
import { ModuleHead } from '@/components/ModuleHead';
import { StatusBadge, type StatusState } from '@/components/StatusBadge';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet, type Posted } from '@/app/api';
import { unixUtc } from '@/app/cutovers';
import { failure } from '@/app/imports';
import { count } from '@/app/history';
import { runsNum } from '@/app/numbers';
import { NumLink, Px } from '@/components/NumLink';
import {
  JOBS_API, JOBS_GATE_API, SETUP_LOG, runJob, runsUrl, switchJob,
  type C6Check, type C6Gate, type C6JobRow, type C6OwnedRow, type JobsState, type RunsLog, type SchedJob,
} from '@/app/jobs';
import { jobName, RunRow } from './Cutovers';
import { Check, Label, Line, Note, Onward, Pad, Rows, Waiting } from './blocks';
import { Parts } from './History';

const utc = (at: number | null | undefined) => unixUtc(at, t('time.utc'));
const n = (v: unknown) => (typeof v === 'number' ? v.toLocaleString('en') : String(v ?? '–'));

/** T42 (P6 cut-over 6): traqfreq's one scheduler on SETUP, on jimbo-ui only (TextField, Switch, Button, toast, blocks).
 *  Each job it runs at jimbo-dj's time, with its next and last run, switched on or off and Run now, each with a reason
 *  (logged); the jobs named for P7; jimbo-dj's own scheduler as its database shows it; onward to the log page. */
export function JobsCard() {
  const [reload, setReload] = useState(0);
  const load = useGet<JobsState>(JOBS_API, reload);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState<string | null>(null);
  const s = load.state === 'ok' ? load.data : null;
  const why = reason.trim();
  const [state, label]: [StatusState, StringKey] = !s ? ['off', 'c6.jobs.off']
    : s.scheduler.enabled ? ['ready', 'c6.jobs.on'] : ['needs', 'c6.jobs.off'];

  const act = async <T,>(key: string, okText: (r: T) => string, step: () => Promise<Posted<T>>) => {
    setBusy(key);
    const r = await step();
    setBusy(null);
    if (r.ok) toast({ title: okText(r.data) });
    else toast({ title: t('c6.jobs.refused'), body: failure(r, t('c6.jobs.refusedBody')), tone: 'error' });
    setReload((x) => x + 1);
  };

  return (
    <Section title={t('c6.jobs')} flush action={s ? <StatusBadge state={state} label={t(label)} /> : undefined}>
      {load.state === 'loading' && <Pad><Waiting text={t('c6.jobs.loading')} /></Pad>}
      {load.state === 'failed' && <Pad><p>{t('c6.jobs.failed')}</p></Pad>}
      {s && (
        <>
          <Pad>
            <p>{t(s.scheduler.enabled ? 'c6.jobs.body' : 'c6.jobs.bodyOff')}</p>
            {s.scheduler.running && (
              <p role="status">{tf('c6.jobs.running', { job: s.scheduler.running.label, at: utc(s.scheduler.running.since) })}</p>
            )}
            <TextField label={t('c6.jobs.reason')} value={reason} onChange={setReason} hint={t('c6.jobs.reasonHint')} />
          </Pad>
          <Rows label={t('c6.jobs')}>
            {s.jobs.map((j) => (
              <JobLine key={j.id} j={j} ticking={s.scheduler.enabled} canAct={Boolean(why) && busy === null && !s.scheduler.running}
                onSwitch={(on) => act(`switch-${j.id}`, (r: { note: string }) => r.note, () => switchJob(j.id, on, why))}
                onRun={() => act(`run-${j.id}`, () => tf('c6.jobs.started', { job: j.label }), () => runJob(j.id, why))} />
            ))}
          </Rows>
          {s.p7.length > 0 && (  /* T45: none left (DISCOVER took over releases, journey and stats) */
            <>
              <Pad><Label><Px kind="label">{t('c6.p7')}</Px></Label><Note><Px kind="label">{t('c6.p7.body')}</Px></Note></Pad>
              <Rows label={t('c6.p7')}>
                {s.p7.map((p) => <Line key={p.id} label={p.label} hint={<Px kind="setting">{`${p.when} · ${p.why}`}</Px>}><Px kind="label"><StatusBadge state="off" label={t('c6.p7.badge')} /></Px></Line>)}
              </Rows>
            </>
          )}
          <JimbodjLine s={s} />
          <Pad>
            <div><Onward to={SETUP_LOG} label={t('c6.log.open')} /></div>
            <Note><Px kind="rule">{tf('c6.jobs.source', { tz: s.scheduler.tz, env: s.scheduler.env })}</Px></Note>
          </Pad>
        </>
      )}
    </Section>
  );
}

function JobLine({ j, ticking, canAct, onSwitch, onRun }: {
  j: SchedJob; ticking: boolean; canAct: boolean; onSwitch: (on: boolean) => void; onRun: () => void;
}) {
  const hint = [
    tf('c6.jobs.when', { when: j.when, env: j.when_env }),
    !j.owned ? (j.cutover ? tf('c6.jobs.waits', { cutover: j.cutover }) : t('c7.waits')) : null,
    !j.env_on ? tf('c6.jobs.envOff', { env: j.env }) : null,
    !j.enabled && j.set_reason ? tf('c6.jobs.offWhy', { why: j.set_reason, at: utc(j.set_at) }) : null,
    ticking && j.on && j.next ? tf('c6.jobs.next', { at: utc(j.next) }) : null,
    j.last ? tf('c6.jobs.last', { at: utc(j.last.started_at), note: j.last.note }) : t('c6.jobs.never'),
  ].filter(Boolean).join(' · ');
  return (
    <Line label={j.label} hint={<Px kind="setting">{hint}</Px>}>
      {j.running ? <StatusBadge state="ready" label={t('c6.jobs.runningBadge')} />
        : j.last && <StatusBadge state={j.last.ok ? 'ready' : 'needs'} label={t(j.last.ok ? 'c6.jobs.ok' : 'c6.jobs.notOk')} />}
      <Switch checked={j.enabled} onCheckedChange={onSwitch} disabled={!canAct || !j.env_on}
        aria-label={tf('c6.jobs.switch', { job: j.label })} />
      <Button size="sm" variant="secondary" disabled={!canAct || !j.owned} onClick={onRun}>
        {t('c6.jobs.run')}<span className="sr-only">{`, ${j.label}`}</span>
      </Button>
    </Line>
  );
}

/** jimbo-dj's scheduler as its database shows it: the newest job it ran, so a job it still runs shows here. */
function JimbodjLine({ s }: { s: JobsState }) {
  const jd = s.jimbodj;
  const newest = jd.jobs.filter((j) => j.last_at).sort((a, b) => (b.last_at ?? 0) - (a.last_at ?? 0))[0];
  const recent = jd.newest != null && Date.now() / 1000 - jd.newest < 7 * 86400;
  return (
    <>
      <Pad><Label>{t('c6.jimbodj')}</Label></Pad>
      <Rows label={t('c6.jimbodj')}>
        <Line label={!jd.read ? t('c6.jimbodj.unread') : newest ? tf('c6.jimbodj.newest', { job: newest.label, at: utc(newest.last_at) }) : t('c6.jimbodj.none')}
          hint={jd.error ?? tf('c6.jimbodj.hint', { env: jd.env })}>
          {jd.read && <StatusBadge state={recent ? 'needs' : 'ready'} label={t(recent ? 'c6.jimbodj.recent' : 'c6.jimbodj.quiet')} />}
        </Line>
      </Rows>
    </>
  );
}

// --- cut-over 6's gate ------------------------------------------------------------------------------------------
const gateState = (p: boolean | null): [StatusState, StringKey] =>
  p === null ? ['off', 'c6.gate.notChecked'] : p ? ['ready', 'c6.gate.passed'] : ['needs', 'c6.gate.notPassed'];

/** Cut-over 6's gate (GET /api/jobs/gate) on SETUP: its four checks with what each found. */
export function JobsGateCard() {
  const load = useGet<C6Gate>(JOBS_GATE_API);
  const [state, label] = load.state === 'ok' ? gateState(load.data.passed) : ['off', 'c6.gate.notChecked'] as const;
  return (
    <Section title={<Px kind="label">{t('c6.gate')}</Px>} flush action={load.state === 'ok' ? <StatusBadge state={state} label={t(label)} /> : undefined}>
      {load.state === 'loading' && <Pad><Waiting text={t('c6.gate.loading')} /></Pad>}
      {load.state === 'failed' && <Pad><p>{t('c6.gate.failed')}</p></Pad>}
      {load.state === 'ok' && (
        <Rows label={t('c6.gate')}>
          {load.data.checks.map((c) => <GateLine key={c.id} c={c} />)}
        </Rows>
      )}
      <Pad><Note><Px kind="id">{t('c6.gate.source')}</Px></Note></Pad>
    </Section>
  );
}

function GateLine({ c }: { c: C6Check }) {
  const [state, label] = gateState(c.passed);
  const lines: ReactNode[] = [];
  if (typeof c.error === 'string' && c.error) lines.push(c.error);
  if (c.id === 'jimbodj') {
    const newest = c.newest as { label: string; at: string } | null;
    lines.push(newest ? tf('c6.gate.jimbodjNewest', { job: newest.label, at: newest.at, days: n(c.days) }) : t('c6.gate.jimbodjNone'));
    for (const r of (c.recent as { label: string; at: string }[] | undefined) ?? []) lines.push(tf('c6.gate.jimbodjRecent', { job: r.label, at: r.at }));
  } else if (c.id === 'owned') {
    for (const r of (c.rows as C6OwnedRow[] | undefined) ?? []) {
      lines.push(tf('c6.gate.ownedRow', { cutover: r.cutover, state: t(r.passed ? 'c6.gate.owned.yes' : 'c6.gate.owned.no'), jobs: r.jobs.join(', ') }));
    }
  } else if (c.id === 'runs') {
    for (const r of (c.rows as C6JobRow[] | undefined) ?? []) {
      if (r.passed === null) lines.push(tf('c6.gate.runsOff', { job: r.label, why: r.off?.env ? `${r.off.env_name}=off` : r.off?.reason ?? '–' }));
      else if (r.note) lines.push(`${r.label}: ${r.note}`);
      else {
        lines.push(tf('c6.gate.runsRow', { job: r.label, ran: n(r.ran), due: n(r.due) })
          + (r.week === false ? ` ${tf('c6.gate.runsWeek', { days: n(r.days) })}` : ''));
        for (const m of r.missing ?? []) lines.push(tf('c6.gate.runsMissed', { job: r.label, at: m }));
        for (const f of r.failed ?? []) lines.push(tf('c6.gate.runsFailed', { job: r.label, at: f.at, note: f.note }));
      }
    }
  } else if (c.id === 'log') {
    // PX (TX5): the week's runs open the log's number (its facets are the jobs).
    lines.push(<Parts k="c6.gate.logBody" vars={{ runs: <NumLink text={n(c.runs)} to={runsNum()} />, jobs: <NumLink text={n(c.jobs)} to={runsNum()} /> }} />);
    for (const b of (c.bare as { run: number; job: string; missing: string[] }[] | undefined) ?? []) {
      lines.push(tf('c6.gate.logBare', { run: n(b.run), job: jobName(b.job), missing: b.missing.join(', ') }));
    }
  }
  return (
    <Check name={t(`c6.gate.${c.id}` as StringKey)} state={state} label={t(label)} rule={t(`c6.gate.${c.id}.rule` as StringKey)}>
      {lines.map((l, k) => <Note key={k}>{l}</Note>)}
    </Check>
  );
}

// --- the log page ------------------------------------------------------------------------------------------------
const PAGE = 50;
const ALL = '_all';

/** SETUP → Log (T42): every run in traqfreq's log, newest first, each with its reason and how to undo it; one job's or
 *  only the runs that didn't end well; a page at a time. Read-only: an undo is made where the change was (its undo
 *  says where). */
export function SetupLog({ query = '' }: { query?: string }) {
  // PX (TX3): the job and "failed only" start from the URL (/setup/log?job=…&failed=true), so a number page's rows open
  // the same runs.
  const q = new URLSearchParams(query);
  const [job, setJob] = useState(q.get('job') || ALL);
  const [failed, setFailed] = useState(q.get('failed') === 'true');
  const [offset, setOffset] = useState(0);
  const load = useGet<RunsLog>(runsUrl(offset, PAGE, job === ALL ? '' : job, failed));
  const log = load.state === 'ok' ? load.data : null;
  const options = [{ value: ALL, label: t('log.allJobs') },
    ...(log?.jobs ?? []).map((j) => ({ value: j.job, label: tf('log.jobOption', { job: jobName(j.job), n: n(j.runs) }) }))];
  return (
    <Page>
      <ModuleHead module="S" screen={t('log.title')} back={{ to: '/setup', label: t('log.back') }} lede={t('log.lede')} />
      <Section title={t('log.runs')} flush
        action={log ? <NumLink text={count(log.total, 'run')} to={runsNum(job === ALL ? undefined : job, failed)} /> : undefined}>
        <Pad>
          <SelectField label={t('log.job')} value={job} options={options} onChange={(v) => { setJob(v); setOffset(0); }} />
        </Pad>
        <SwitchRow label={t('log.failedOnly')} hint={t('log.failedOnlyHint')} checked={failed}
          onChange={(v) => { setFailed(v); setOffset(0); }} />
        {load.state === 'loading' && <Pad><Waiting text={t('log.loading')} /></Pad>}
        {load.state === 'failed' && <Pad><p>{t('log.failed')}</p></Pad>}
        {log && (
          <>
            {log.runs.length === 0 && <Pad><p>{t(log.total === 0 && !failed && job === ALL ? 'log.none' : 'log.noneHere')}</p></Pad>}
            <Rows label={t('log.runs')}>
              {log.runs.map((r) => <RunRow key={r.id} r={r} />)}
            </Rows>
            {log.total > PAGE && (
              <Pad>
                <Pager page={Math.floor(log.offset / log.limit) + 1} totalPages={Math.ceil(log.total / log.limit)} total={log.total}
                  pageSize={log.limit} onPage={(p) => setOffset((p - 1) * log.limit)} />
              </Pad>
            )}
          </>
        )}
        <Pad><Note>{t('log.source')}</Note></Pad>
        <Pad><Onward to={runsNum(job === ALL ? undefined : job, failed)} label={t('px.about')} /></Pad>
      </Section>
    </Page>
  );
}
