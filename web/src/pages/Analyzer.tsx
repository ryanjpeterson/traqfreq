import { Px } from '@/components/NumLink';
import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { CodeBlock, KeyValue, List, Section, SelectField, SwitchRow } from '@/components/ui/kit';
import { TextField } from '@/components/ui/forms';
import { JobTile, toast, type JobState } from '@/components/ui/feedback';
import { StatusBadge, type StatusState } from '@/components/StatusBadge';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet, type Posted } from '@/app/api';
import { unixUtc } from '@/app/cutovers';
import { failure } from '@/app/imports';
import {
  ANALYSIS_CONTROL_API, ANALYSIS_GATE_API, ANALYSIS_LOG_API, ANALYSIS_STATUS_API, ANALYZER_REFRESH_MS, PRIORITIES,
  changedSettings, parseWorkers, useSettled, pauseAnalysis, saveSettings, startAnalysis, stopAnalysis,
  type AnalyzerCheck, type AnalyzerGate, type AnalyzerLog, type AnalyzerSettings, type Control, type Priority, type Status,
} from '@/app/analyzer';
import { Check, Group, Line, Note, Pad, Rows, Waiting } from './blocks';

/** T36: the analyzer on SETUP (P6 cut-over 3), on jimbo-ui only. Its progress (jimbo-dj's numbers and the analyzer's
 *  newest heartbeat), the agent, the nightly window, the last run; Start, Stop, the pause and the settings, each with
 *  the reason typed in the card and logged in traqfreq's runs table; how the native agent is pointed here; the newest
 *  batches of results. Reads again every 20 s. Before cut-over 3's copy everything shown is jimbo-dj's and the
 *  controls are off (the server refuses them too). */
export function AnalyzerCard() {
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const id = window.setInterval(() => setReload((n) => n + 1), ANALYZER_REFRESH_MS);
    return () => window.clearInterval(id);
  }, []);
  const control = useSettled(useGet<Control>(ANALYSIS_CONTROL_API, reload));
  const status = useSettled(useGet<Status>(ANALYSIS_STATUS_API, reload));
  const log = useSettled(useGet<AnalyzerLog>(ANALYSIS_LOG_API, reload));
  const owned = control?.owner === 'traqfreq';
  return (
    <Section title={t('analyzer.card')} flush
      action={control ? <StatusBadge state={owned ? 'ready' : 'off'} label={t(owned ? 'analyzer.owner.traqfreq' : 'analyzer.owner.jimbodj')} /> : undefined}>
      {control === undefined && <Pad><Waiting text={t('analyzer.loading')} /></Pad>}
      {control === null && <Pad><p>{t('analyzer.failed')}</p></Pad>}
      {control && (
        <>
          {!owned && <Pad><p data-px="label">{t('analyzer.notOwned')}</p></Pad>}
          {status && <ProgressTile c={control} s={status} />}
          <AgentPart c={control} />
          <Controls c={control} owned={owned} done={() => setReload((n) => n + 1)} />
          <PointAgentPart c={control} />
          {log && <LogPart log={log} />}
        </>
      )}
      <Pad><Note><Px kind="rule">{t('analyzer.source')}</Px></Note></Pad>
    </Section>
  );
}

const utc = (at: number | null | undefined) => unixUtc(at, t('time.utc'));
const n = (v: unknown) => (typeof v === 'number' ? v.toLocaleString('en') : String(v ?? '–'));
const minutes = (sec: number) => (sec < 90 ? tf('unit.sec', { n: Math.round(sec) }) : tf('analyzer.min', { n: Math.round(sec / 60) }));

function ProgressTile({ c, s }: { c: Control; s: Status }) {
  const p = s.progress;
  const hb = c.agent.running ? c.heartbeat : null;
  const done = p.analysed + p.errors;
  const state: JobState = c.pause.paused ? 'paused' : c.agent.running ? 'running' : p.remaining === 0 ? 'done' : 'queued';
  const label: StringKey = c.pause.paused ? 'analyzer.state.paused' : c.agent.running ? (c.stop_requested ? 'analyzer.state.stopping' : 'analyzer.state.running')
    : c.start_requested ? 'analyzer.state.starting' : p.remaining === 0 ? 'analyzer.state.done' : 'analyzer.state.idle';
  const facts = [
    { label: t('analyzer.fact.remaining'), value: n(p.remaining) },
    { label: t('analyzer.fact.errors'), value: n(p.errors) },
    ...(hb?.rate ? [{ label: t('analyzer.fact.rate'), value: tf('analyzer.rate', { n: hb.rate.toFixed(2) }) }] : []),
    ...(hb?.eta_seconds ? [{ label: t('analyzer.fact.eta'), value: minutes(hb.eta_seconds) }] : []),
    ...(hb?.workers ? [{ label: t('analyzer.fact.workers'), value: n(hb.workers) }] : []),
    { label: t('analyzer.fact.last'), value: p.last_result_at ? utc(p.last_result_at) : t('analyzer.never') },
  ];
  const countText = tf('analyzer.count', { done: n(done), total: n(p.tracks) });
  // Not running, the tile shows no bar or count (jimbo-ui's JobTile), so the count leads its note.
  const note = hb ? tf('analyzer.run.now', { done: n(hb.done), total: n(hb.total), host: hb.host ?? '–' })
    : `${countText}. ${c.last_run ? tf('analyzer.run.last', { at: utc(c.last_run.ended_at), meaning: c.last_run.meaning }) : t('analyzer.run.noneYet')}`;
  return (
    // PX (TX5): the analyzer's progress is the job's own live state (its version, counts, rate): that job's facts. Its
    // results' numbers are LIBRARY's (Analysis, with their rows).
    <div className="border-b border-border" data-px="fact">
      <JobTile title={tf('analyzer.progress', { v: p.version })} state={state} stateLabel={t(label)} value={done} max={Math.max(p.tracks, 1)}
        count={countText} note={note} facts={facts} />
    </div>
  );
}

function AgentPart({ c }: { c: Control }) {
  const s = c.settings;
  const lr = c.last_run;
  return (
    <Group label={t('analyzer.agent.group')}>
      <List bare>
        <KeyValue label={t('analyzer.agent')}
          hint={<Px kind="date">{c.agent.seen_at ? tf('analyzer.agent.seen', { host: c.agent.host ?? '–', at: utc(c.agent.seen_at) }) : t('analyzer.agent.never')}</Px>}>
          <StatusBadge state={c.agent.online ? 'ready' : 'needs'} label={t(c.agent.online ? 'analyzer.agent.online' : 'analyzer.agent.offline')} />
        </KeyValue>
        <KeyValue label={t('analyzer.nightly')}
          hint={<Px kind="setting">{s.nightly ? [tf('analyzer.nightly.window', { start: s.start, stop: s.stop || t('analyzer.nightly.noStop') }),
            c.next_nightly && tf('analyzer.nightly.next', { at: utc(c.next_nightly) })].filter(Boolean).join(' · ') : t('analyzer.nightly.offWhy')}</Px>}>
          <StatusBadge state={s.nightly ? 'ready' : 'off'} label={t(s.nightly ? 'status.on' : 'status.off')} />
        </KeyValue>
        <KeyValue label={t('analyzer.pause')}
          hint={c.pause.paused ? <Px kind="date">{c.pause.until ? tf('analyzer.pause.until', { at: utc(c.pause.until) }) : t('analyzer.pause.untilResumed')}</Px> : undefined}>
          <StatusBadge state={c.pause.paused ? 'needs' : 'off'} label={t(c.pause.paused ? 'analyzer.pause.on' : 'analyzer.pause.off')} />
        </KeyValue>
        <KeyValue label={t('analyzer.lastRun')}
          hint={lr ? <Px kind="fact">{[tf('analyzer.lastRun.when', { at: utc(lr.ended_at), reason: lr.reason ?? '–' }), lr.headline].filter(Boolean).join(' · ')}</Px> : undefined}>
          {lr ? <StatusBadge state={lr.ok ? 'ready' : 'needs'} label={lr.meaning} /> : t('analyzer.run.none')}
        </KeyValue>
      </List>
    </Group>
  );
}

type Said = { ok: boolean; text: string } | null;

function Controls({ c, owned, done }: { c: Control; owned: boolean; done: () => void }) {
  const [reason, setReason] = useState('');
  const [hours, setHours] = useState('');
  const [busy, setBusy] = useState<string | null>(null);
  const [said, setSaid] = useState<Said>(null);
  const why = reason.trim();
  const ready = owned && why !== '' && busy === null;
  const hoursN = hours.trim() === '' ? null : Number(hours);
  const hoursBad = hoursN !== null && !(hoursN > 0);

  const act = async (key: string, okText: string, step: () => Promise<Posted<unknown>>) => {
    setBusy(key);
    const r = await step();
    setBusy(null);
    if (r.ok) {
      setSaid({ ok: true, text: okText });
      toast({ title: okText });
    } else {
      const text = failure(r, t('analyzer.refusedBody'));
      setSaid({ ok: false, text });
      toast({ title: t('analyzer.refused'), body: text, tone: 'error' });
    }
    done();
    return r.ok;
  };

  return (
    <div className="space-y-4 border-t border-border px-4 py-4">
      <p className="eyebrow">{t('analyzer.controls')}</p>
      <TextField label={t('analyzer.reason.label')} value={reason} onChange={setReason} hint={t('analyzer.reason.hint')} disabled={!owned} />
      {said && (
        <div role="status" className="flex min-w-0 flex-wrap items-center gap-2">
          <StatusBadge state={said.ok ? 'ready' : 'needs'} label={t(said.ok ? 'analyzer.said.done' : 'analyzer.said.refused')} />
          <p className="min-w-0 break-words">{said.text}</p>
        </div>
      )}
      {!c.pause.paused && (
        <TextField label={t('analyzer.hours.label')} value={hours} onChange={setHours} inputMode="decimal" optional
          hint={t('analyzer.hours.hint')} error={hoursBad ? t('analyzer.hours.bad') : undefined} disabled={!owned} />
      )}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={!ready} loading={busy === 'start'}
          onClick={() => act('start', t('analyzer.started'), () => startAnalysis(why))}>{t('analyzer.start')}</Button>
        <Button size="sm" variant="secondary" disabled={!ready || !(c.agent.running || c.start_requested)} loading={busy === 'stop'}
          onClick={() => act('stop', t('analyzer.stopped'), () => stopAnalysis(why))}>{t('analyzer.stop')}</Button>
        {c.pause.paused ? (
          <Button size="sm" variant="secondary" disabled={!ready} loading={busy === 'resume'}
            onClick={() => act('resume', t('analyzer.resumed'), () => pauseAnalysis(false, null, why))}>{t('analyzer.resume')}</Button>
        ) : (
          <Button size="sm" variant="secondary" disabled={!ready || hoursBad} loading={busy === 'pause'}
            onClick={() => act('pause', t('analyzer.paused'), () => pauseAnalysis(true, hoursN, why))}>{t('analyzer.pauseNow')}</Button>
        )}
      </div>
      <SettingsForm key={JSON.stringify(c.settings)} s={c.settings} auto={c.auto_workers} owned={owned} ready={ready} busy={busy}
        save={(changes) => act('settings', t('analyzer.saved'), () => saveSettings(changes, why))} />
    </div>
  );
}

function SettingsForm({ s, auto, owned, ready, busy, save }: {
  s: AnalyzerSettings; auto: number; owned: boolean; ready: boolean; busy: string | null;
  save: (changes: Partial<AnalyzerSettings>) => Promise<boolean>;
}) {
  const [workers, setWorkers] = useState(s.workers == null ? '' : String(s.workers));
  const [priority, setPriority] = useState<Priority>(s.priority);
  const [clap, setClap] = useState(s.clap);
  const [nightly, setNightly] = useState(s.nightly);
  const [start, setStart] = useState(s.start);
  const [stop, setStop] = useState(s.stop);
  const w = parseWorkers(workers);
  const workersBad = w === undefined || (w !== null && (w < 1 || w > 64));
  const changes = workersBad ? {} : changedSettings(s, { workers: w ?? null, priority, clap, nightly, start, stop });
  const dirty = Object.keys(changes).length > 0;
  return (
    <div role="group" aria-label={t('analyzer.settings')} className="space-y-3 border-t border-border pt-4">
      <p className="eyebrow">{t('analyzer.settings')}</p>
      <TextField label={t('analyzer.workers')} value={workers} onChange={setWorkers} inputMode="numeric" optional disabled={!owned}
        hint={<Px kind="setting">{tf('analyzer.workers.hint', { n: auto })}</Px>} error={workersBad ? t('analyzer.workers.bad') : undefined} />
      <div className="space-y-1.5">
        <p className="text-15 font-semibold">{t('analyzer.priority')}</p>
        <SelectField label={t('analyzer.priority')} value={priority} onChange={setPriority}
          options={PRIORITIES.map((p) => ({ value: p, label: t(`analyzer.priority.${p}` as StringKey) }))} />
        <Note>{t(`analyzer.priority.${priority}.hint` as StringKey)}</Note>
      </div>
      <div className="-mx-4">
        <SwitchRow label={t('analyzer.clap')} hint={t('analyzer.clap.hint')} checked={clap} onChange={setClap} disabled={!owned} />
        <SwitchRow label={t('analyzer.nightlyRun')} hint={t('analyzer.nightlyRun.hint')} checked={nightly} onChange={setNightly} disabled={!owned} />
      </div>
      <div className="flex flex-wrap gap-3">
        <TextField label={t('analyzer.start.at')} type="time" value={start} onChange={setStart} disabled={!owned || !nightly} className="min-w-0 flex-1 basis-36" />
        <TextField label={t('analyzer.stop.at')} type="time" value={stop} onChange={setStop} optional disabled={!owned || !nightly}
          hint={t('analyzer.stop.hint')} className="min-w-0 flex-1 basis-36" />
      </div>
      <Button size="sm" disabled={!ready || !dirty} loading={busy === 'settings'} onClick={() => save(changes)}>
        {dirty ? tf('analyzer.save', { n: Object.keys(changes).length }) : t('analyzer.saveNone')}
      </Button>
    </div>
  );
}

function PointAgentPart({ c }: { c: Control }) {
  const p = c.point_agent;
  return (
    <div className="space-y-3 border-t border-border px-4 py-4">
      <p className="eyebrow">{t('analyzer.point')}</p>
      <p className="text-15" data-px="setting">{tf('analyzer.point.line', { env: p.env })}</p>
      <div data-px="setting"><CodeBlock code={p.line} label={t('analyzer.point.copyLine')} /></div>
      <p className="text-15">{t('analyzer.point.install')}</p>
      <CodeBlock code={c.install.command} label={t('analyzer.point.copyInstall')} />
      {/* PX (TX5): an address and its port. */}
      <Note><Px kind="id">{tf('analyzer.point.check', { log: p.log, url: p.url })}</Px></Note>
      <Note><Px kind="id">{tf('analyzer.point.back', { url: p.back })}</Px></Note>
    </div>
  );
}

function LogPart({ log }: { log: AnalyzerLog }) {
  return (
    <div className="border-t border-border">
      <Pad><p className="eyebrow">{t('analyzer.log')}</p>{log.batches.length === 0 && <p>{t('analyzer.log.none')}</p>}</Pad>
      {log.batches.length > 0 && (
        <Rows label={t('analyzer.log')}>
          {log.batches.map((b) => (
            <Line key={b.id} label={<Px kind="date">{tf('analyzer.log.batch', { id: b.id, at: utc(b.at) })}</Px>}
              hint={<Px kind="fact">{[tf('analyzer.log.counts', { saved: n(b.saved), errors: n(b.errors) }), b.host,
                tf('analyzer.log.tracks', { keys: b.tracks.map((x) => x[0]).join(', ') })].filter(Boolean).join(' · ')}</Px>} />
          ))}
        </Rows>
      )}
    </div>
  );
}

// --- cut-over 3's gate ------------------------------------------------------------------------------------------
const gateState = (p: boolean | null): [StatusState, StringKey] =>
  p === null ? ['off', 'analyzer.gate.notChecked'] : p ? ['ready', 'analyzer.gate.passed'] : ['needs', 'analyzer.gate.notPassed'];

/** Cut-over 3's gate (GET /api/analysis/gate) on SETUP: its five checks with what each found. 409 = before the copy. */
export function AnalyzerGateCard() {
  const load = useGet<AnalyzerGate>(ANALYSIS_GATE_API);
  const [state, label] = load.state === 'ok' ? gateState(load.data.passed) : ['off', 'analyzer.gate.notChecked'] as const;
  return (
    <Section title={<Px kind="label">{t('analyzer.gate')}</Px>} flush action={load.state === 'ok' ? <StatusBadge state={state} label={t(label)} /> : undefined}>
      {load.state === 'loading' && <Pad><Waiting text={t('analyzer.gate.loading')} /></Pad>}
      {load.state === 'failed' && <Pad><p data-px="label">{t(load.status === 409 ? 'analyzer.gate.waits' : 'analyzer.gate.failed')}</p></Pad>}
      {load.state === 'ok' && (
        <Rows label={t('analyzer.gate')}>
          {load.data.checks.map((c) => <GateLine key={c.id} c={c} />)}
        </Rows>
      )}
      <Pad><Note><Px kind="id">{t('analyzer.gate.source')}</Px></Note></Pad>
    </Section>
  );
}

function GateLine({ c }: { c: AnalyzerCheck }) {
  const [state, label] = gateState(c.passed);
  const lines: string[] = [];
  if (c.id === 'week') {
    if (typeof c.error === 'string' && c.error) lines.push(c.error);
    lines.push(tf('analyzer.gate.weekBody', { days: n(c.days) }));
    if (Array.isArray(c.moved) && c.moved.length) lines.push(tf('analyzer.gate.moved', { tables: c.moved.join(', '), n: n(c.missed) }));
  } else if (c.id === 'nights') {
    for (const r of (c.rows as { night: string; passed: boolean; note: string }[]) ?? []) {
      lines.push(tf('analyzer.gate.night', { night: r.night, state: t(r.passed ? 'analyzer.gate.check.ok' : 'analyzer.gate.check.no'), note: r.note }));
    }
  } else if (c.id === 'new_tracks') {
    lines.push(tf('analyzer.gate.new', { n: n(c.new), analysed: n(c.analysed), errors: n(c.errors), waiting: n(c.waiting), v: n(c.version) }));
    for (const w of (c.waiting_examples as { rating_key: number; artist: string; title: string }[]) ?? []) {
      lines.push(`${w.artist} – ${w.title} (${w.rating_key})`);
    }
  } else if (c.id === 'numbers') {
    const at = (c.at_copy ?? {}) as Record<string, unknown>;
    const now = (c.now ?? {}) as Record<string, unknown>;
    lines.push(tf('analyzer.gate.numbersBody', { a: n(at.analysed), an: n(now.analysed), e: n(at.errors), en: n(now.errors), v: String(at.versions ?? '–'), vn: String(now.versions ?? '–') }));
    lines.push(tf('analyzer.gate.explained', { changed: n(c.changed), logged: n(c.logged_tracks), unexplained: n(c.unexplained), gone: n(c.gone) }));
  } else if (c.id === 'p5') {
    lines.push(typeof c.note === 'string' ? c.note : t('analyzer.gate.p5Body'));
  }
  return (
    <Check name={t(`analyzer.gate.${c.id}` as StringKey)} state={state} label={t(label)} rule={t(`analyzer.gate.${c.id}.rule` as StringKey)}>
      {lines.map((l, k) => <Note key={k}>{l}</Note>)}
    </Check>
  );
}
