import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Columns, List, Page, Section, SelectField } from '@/components/ui/kit';
import { KeyValue } from '@/components/ui/kit';
import { FileDrop, TextField, fileSize } from '@/components/ui/forms';
import { toast } from '@/components/ui/feedback';
import { ModuleHead } from '@/components/ModuleHead';
import { StatusBadge, type StatusState } from '@/components/StatusBadge';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet, type Posted } from '@/app/api';
import { NumLink, Px } from '@/components/NumLink';
import { historyNum } from '@/app/numbers';
import { unixUtc } from '@/app/cutovers';
import { HISTORY_IMPORTS } from '@/app/route';
import {
  API_SOURCES, IMPORTS_API, IMPORTS_GATE_API, MAX_BYTES, UPLOAD_SOURCES, clearFiles, failure, redoImport, runImport,
  setTimeZone, storeFile, undoImport,
  type ApiSource, type GateCheck, type ImportRow, type Imports, type ImportsGate, type Step, type TimeZone, type UploadSource,
} from '@/app/imports';
import { Check, Group, Line, Note, Onward, Pad, Problem, Rows, Waiting } from './blocks';

/** T34: HISTORY's imports page (P6 cut-over 2), on jimbo-ui only. Uploads (Spotify, Apple Music, Last.fm exports) go
 *  to the inbox and are imported on request; ListenBrainz and Last.fm's API read from the newest listen on; every
 *  import can be undone and redone; the listening time zone; cut-over 2's gate. Every change carries the reason typed
 *  at the top and is logged in traqfreq's runs table; a refusal (409) or failure (422) shows the server's own words. */
export function HistoryImports() {
  const [reload, setReload] = useState(0);
  const load = useGet<Imports>(IMPORTS_API, reload);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState<string | null>(null);
  const [said, setSaid] = useState<{ ok: boolean; text: string } | null>(null);

  /** Run one step with the reason; say what happened in the server's words, then read the page again. */
  const act = async (key: string, step: () => Promise<Posted<Step | object>>) => {
    setBusy(key);
    const r = await step();
    setBusy(null);
    if (r.ok) {
      const note = 'note' in r.data ? String((r.data as Step).note) : t('imports.done');
      setSaid({ ok: true, text: note });
      toast({ title: note });
    } else {
      const text = failure(r, t('imports.failed'));
      setSaid({ ok: false, text });
      toast({ title: t('imports.refused'), body: text, tone: 'error' });
    }
    setReload((n) => n + 1);
    return r.ok;
  };

  return (
    <Page>
      <ModuleHead module="H" screen={t('imports.title')} back lede={t('imports.lede')} />
      {load.state === 'loading' && <Waiting text={t('imports.loading')} />}
      {load.state === 'failed' && <Problem title={t('imports.loadFailed')} body={t('imports.loadFailedBody')} />}
      {load.state === 'ok' && (
        <Body d={load.data} reason={reason} setReason={setReason} busy={busy} act={act} said={said} />
      )}
    </Page>
  );
}

type Act = (key: string, step: () => Promise<Posted<Step | object>>) => Promise<boolean>;
type BodyProps = {
  d: Imports; reason: string; setReason: (v: string) => void; busy: string | null; act: Act;
  said: { ok: boolean; text: string } | null;
};

function Body({ d, reason, setReason, busy, act, said }: BodyProps) {
  const why = reason.trim();
  const ready = d.owned && why !== '' && busy === null;
  return (
    <>
      {!d.owned && (
        <Section title={<Px kind="label">{t('imports.notOwned')}</Px>}>
          <p>{t('imports.notOwnedBody')}</p>
        </Section>
      )}
      <Section plain title={t('imports.reason')}>
        <div className="space-y-2">
          <TextField label={t('imports.reason.label')} value={reason} onChange={setReason} hint={t('imports.reason.hint')}
            disabled={!d.owned} />
          {said && (
            <div role="status" className="flex min-w-0 flex-wrap items-center gap-2">
              <StatusBadge state={said.ok ? 'ready' : 'needs'} label={t(said.ok ? 'imports.said.done' : 'imports.said.refused')} />
              <p className="min-w-0 break-words">{said.text}</p>
            </div>
          )}
        </div>
      </Section>
      <Columns>
        <Section title={t('imports.upload')} flush>
          <div className="divide-etched">
            {UPLOAD_SOURCES.map((s) => <UploadPart key={s} source={s} d={d} why={why} ready={ready} busy={busy} act={act} />)}
          </div>
          <Pad><Note><Px kind="rule">{t('imports.upload.source')}</Px></Note></Pad>
        </Section>
        <div className="flex min-w-0 flex-col gap-6">
          <Section title={t('imports.api')} flush>
            <Rows label={t('imports.api')}>
              {API_SOURCES.map((s) => <ApiLine key={s} source={s} d={d} why={why} ready={ready} busy={busy} act={act} />)}
            </Rows>
            <Pad><Note><Px kind="rule">{t('imports.api.source')}</Px></Note></Pad>
          </Section>
          <TimeZonePart tz={d.time_zone} owned={d.owned} why={why} ready={ready} busy={busy} act={act} />
        </div>
      </Columns>
      {/* PX (TX5): the imports' count opens their list, right here (each import's listens open its number). */}
      <div id="imports-list"><Section title={<>{t('imports.list')} <NumLink text={d.total.toLocaleString("en")} to={`${HISTORY_IMPORTS}#imports-list`} /></>} flush>
        {d.imports.length === 0 ? <Pad><p>{t('imports.list.none')}</p></Pad> : (
          <Rows label={t('imports.list')}>
            {d.imports.map((i) => <ImportLine key={i.id} i={i} why={why} ready={ready} busy={busy} act={act} />)}
          </Rows>
        )}
        <Pad>
          {d.total > d.imports.length && <Note><Px kind="pager">{tf('imports.list.newest', { n: d.imports.length, total: d.total.toLocaleString('en') })}</Px></Note>}
          <Note><Px kind="rule">{t('imports.list.source')}</Px></Note>
        </Pad>
      </Section></div>
      <ImportsGateCard />
    </>
  );
}

type PartProps = { d: Imports; why: string; ready: boolean; busy: string | null; act: Act };

function UploadPart({ source, d, why, ready, busy, act }: PartProps & { source: UploadSource }) {
  const [files, setFiles] = useState<File[]>([]);
  const waiting = d.waiting[source] ?? [];
  const label = d.sources[source];
  const put = async () => {
    for (const f of files) {
      if (!(await act(`put-${source}`, () => storeFile(source, f)))) return;
    }
    setFiles([]);
  };
  return (
    <div role="group" aria-label={label} className="min-w-0 space-y-3 px-4 py-4">
      <p className="text-15 font-semibold">{label}</p>
      <FileDrop label={tf('imports.upload.pick', { source: label })} files={files} onChange={setFiles} multiple
        accept=".json,.csv" maxSize={MAX_BYTES} hint={<Px kind="setting">{t(`imports.upload.hint.${source}` as StringKey)}</Px>} />
      {waiting.length > 0 && (
        <Group label={tf('imports.upload.waiting', { source: label })}>
          <p className="eyebrow">{t('imports.upload.inbox')}</p>
          <List bare>
            {waiting.map((w) => <KeyValue key={w.name} label={<code className="break-all">{w.name}</code>}>{fileSize(w.bytes)}</KeyValue>)}
          </List>
        </Group>
      )}
      <div className="flex flex-wrap gap-2">
        {files.length > 0 && (
          <Button variant="secondary" size="sm" disabled={!d.owned || busy !== null} loading={busy === `put-${source}`} onClick={put}>
            {tf('imports.upload.put', { n: files.length })}
          </Button>
        )}
        <Button size="sm" disabled={!ready || waiting.length === 0} loading={busy === `run-${source}`}
          onClick={() => act(`run-${source}`, () => runImport(source, why))}>
          {waiting.length ? tf('imports.upload.run', { n: waiting.length }) : t('imports.upload.nothing')}
        </Button>
        {waiting.length > 0 && (
          <Button variant="ghost" size="sm" disabled={busy !== null} loading={busy === `clear-${source}`}
            onClick={() => act(`clear-${source}`, () => clearFiles(source))}>
            {t('imports.upload.clear')}
          </Button>
        )}
      </div>
    </div>
  );
}

function ApiLine({ source, d, why, ready, busy, act }: PartProps & { source: ApiSource }) {
  const a = d.api_sources[source];
  return (
    <Line label={t(`imports.api.${source}` as StringKey)}
      hint={<Px kind="rule">{a.set_up ? t(`imports.api.${source}.on` as StringKey) : t(`imports.api.${source}.off` as StringKey)}</Px>}>
      <StatusBadge state={a.set_up ? 'ready' : 'off'} label={t(a.set_up ? 'imports.api.setUp' : 'imports.api.notSetUp')} />
      <Button size="sm" disabled={!ready || !a.set_up} loading={busy === `run-${source}`}
        onClick={() => act(`run-${source}`, () => runImport(source, why))}>
        {t('imports.api.run')}<span className="sr-only">{`, ${a.label}`}</span>
      </Button>
    </Line>
  );
}

const DEFAULT = 'default';

function TimeZonePart({ tz, owned, why, ready, busy, act }: { tz: TimeZone; owned: boolean } & Omit<PartProps, 'd'>) {
  const [pick, setPick] = useState(tz.current ?? DEFAULT);
  const options = [{ value: DEFAULT, label: tf('imports.tz.default', { tz: tz.default }) },
    ...Object.entries(tz.choices).map(([value, name]) => ({ value, label: `${name} · ${value}` }))];
  if (tz.current && !(tz.current in tz.choices)) options.push({ value: tz.current, label: tz.current });
  const back = tz.last ? (tz.last.before ?? DEFAULT) : null;
  return (
    <Section title={t('imports.tz')}>
      <div className="space-y-3">
        <p>{tf('imports.tz.now', { tz: tz.effective })}</p>
        <SelectField label={t('imports.tz.pick')} value={pick} onChange={setPick} options={options} />
        <div className="flex flex-wrap gap-2">
          <Button size="sm" disabled={!ready || pick === (tz.current ?? DEFAULT)} loading={busy === 'tz'}
            onClick={() => act('tz', () => setTimeZone(pick === DEFAULT ? '' : pick, why))}>
            {t('imports.tz.set')}
          </Button>
          {tz.last && back !== (tz.current ?? DEFAULT) && (
            <Button variant="secondary" size="sm" disabled={!ready} loading={busy === 'tz-back'}
              onClick={() => act('tz-back', () => setTimeZone(back === DEFAULT ? '' : back!, why)).then(() => setPick(back!))}>
              {tf('imports.tz.back', { tz: tz.last.before ?? tf('imports.tz.default', { tz: tz.default }) })}
            </Button>
          )}
        </div>
        {tz.last && <Note><Px kind="date">{tf('imports.tz.last', { note: tz.last.note, at: unixUtc(tz.last.at, t('time.utc')), reason: tz.last.reason })}</Px></Note>}
        {/* PX (TX5): "until cut-over 1": a phase's name. */}
        <Note><Px kind="label">{owned ? t('imports.tz.rule') : t('imports.tz.notOwned')}</Px></Note>
      </div>
    </Section>
  );
}

const STATE: Record<ImportRow['state'], StatusState> = { done: 'ready', redone: 'ready', undone: 'off' };

function ImportLine({ i, why, ready, busy, act }: { i: ImportRow } & Omit<PartProps, 'd'>) {
  const facts = [
    unixUtc(i.at, t('time.utc')),
    i.rows != null && tf('imports.list.rows', { n: i.rows.toLocaleString('en') }),
    i.added != null && tf('imports.list.added', { n: i.added.toLocaleString('en') }),
    i.state === 'undone' && tf('imports.list.aside', { n: i.aside.toLocaleString('en') }),
    i.state_reason && tf('imports.list.why', { reason: i.state_reason }),
    i.why_not && tf('imports.list.whyNot', { why: i.why_not }),
  ].filter(Boolean).join(' · ');
  const name = tf('imports.list.name', { source: i.label, id: i.id });
  return (
    <Line label={name} hint={facts}>
      {/* PX: the listens this import recorded open their number page (history.listens?import=…). */}
      {i.state !== 'undone' && i.listens > 0 && (
        <NumLink text={tf('imports.list.listens', { n: i.listens.toLocaleString('en') })}
          to={historyNum({ status: 'any', import: i.id })} of={t('px.of')} />
      )}
      <StatusBadge state={STATE[i.state]} label={t(`imports.state.${i.state}` as StringKey)} />
      {i.can_undo && (
        <Button variant="secondary" size="sm" disabled={!ready} loading={busy === `undo-${i.id}`}
          onClick={() => act(`undo-${i.id}`, () => undoImport(i.id, why))}>
          {t('imports.undo')}<span className="sr-only">{`, ${name}`}</span>
        </Button>
      )}
      {i.can_redo && (
        <Button size="sm" disabled={!ready} loading={busy === `redo-${i.id}`}
          onClick={() => act(`redo-${i.id}`, () => redoImport(i.id, why))}>
          {t('imports.redo')}<span className="sr-only">{`, ${name}`}</span>
        </Button>
      )}
    </Line>
  );
}

// --- cut-over 2's gate ------------------------------------------------------------------------------------------
const gateState = (p: boolean | null): [StatusState, StringKey] =>
  p === null ? ['off', 'imports.gate.notChecked'] : p ? ['ready', 'imports.gate.passed'] : ['needs', 'imports.gate.notPassed'];

/** Cut-over 2's gate (GET /api/imports/gate): on the imports page and on SETUP. 409 = before the copy. */
export function ImportsGateCard() {
  const load = useGet<ImportsGate>(IMPORTS_GATE_API);
  const [state, label] = load.state === 'ok' ? gateState(load.data.passed) : ['off', 'imports.gate.notChecked'] as const;
  return (
    <Section title={<Px kind="label">{t('imports.gate')}</Px>} flush action={load.state === 'ok' ? <StatusBadge state={state} label={t(label)} /> : undefined}>
      {load.state === 'loading' && <Pad><Waiting text={t('imports.gate.loading')} /></Pad>}
      {load.state === 'failed' && <Pad><p data-px="label">{t(load.status === 409 ? 'imports.gate.waits' : 'imports.gate.failed')}</p></Pad>}
      {load.state === 'ok' && (
        <Rows label={t('imports.gate')}>
          {load.data.checks.map((c) => <GateLine key={c.id} c={c} />)}
        </Rows>
      )}
      <Pad><Note><Px kind="id">{t('imports.gate.source')}</Px></Note></Pad>
    </Section>
  );
}

const n = (v: unknown) => (typeof v === 'number' ? v.toLocaleString('en') : String(v ?? '–'));

function GateLine({ c }: { c: GateCheck }) {
  const [state, label] = gateState(c.passed);
  const lines: string[] = [];
  if (typeof c.error === 'string') lines.push(c.error);
  else if (c.id === 'week') {
    lines.push(tf('imports.gate.weekBody', { days: n(c.days), first: String(c.first_import ?? t('imports.gate.none')) }));
    if (Array.isArray(c.moved) && c.moved.length) lines.push(tf('imports.gate.moved', { tables: c.moved.join(', '), n: n(c.missed) }));
  } else if (c.id === 'uploads') {
    for (const r of (c.rows as Record<string, unknown>[]) ?? []) {
      const fc = r.file_check as Record<string, number> | null | undefined;
      lines.push(fc ? tf('imports.gate.upload', { source: String(r.label), file: n(fc.rows), rows: n(r.rows), missing: n(fc.missing), added: n(r.added), recorded: n(r.recorded) })
        : `${String(r.label)}: ${String(r.note ?? '')}`);
    }
  } else if (c.id === 'listenbrainz') {
    lines.push(typeof c.note === 'string' ? c.note
      : tf('imports.gate.lb', { theirs: n(c.listenbrainz), ours: n(c.traqfreq), later: n(c.after_last_import) }));
  } else if (c.id === 'counted_once') {
    lines.push(tf('imports.gate.twice', { n: n(c.twice), recorded: n(c.recorded_twice) }));
  } else if (c.id === 'undo_redo') {
    lines.push(tf('imports.gate.live', { n: n(Array.isArray(c.live) ? c.live.length : 0) }));
  }
  return (
    <Check name={t(`imports.gate.${c.id}` as StringKey)} state={state} label={t(label)} rule={t(`imports.gate.${c.id}.rule` as StringKey)}>
      {lines.map((l, k) => <Note key={k}>{l}</Note>)}
    </Check>
  );
}

// --- SETUP's card -----------------------------------------------------------------------------------------------
/** T34: the imports on SETUP: how many, what's waiting, the time zone, the gate's state, and the way to the page. */
export function ImportsCard() {
  const load = useGet<Imports>(IMPORTS_API);
  const gate = useGet<ImportsGate>(IMPORTS_GATE_API);
  return (
    <Section title={t('imports.card')} flush action={<Onward to={HISTORY_IMPORTS} label={t('imports.card.open')} />}>
      {load.state === 'loading' && <Pad><Waiting text={t('imports.loading')} /></Pad>}
      {load.state === 'failed' && <Pad><p>{t('imports.loadFailed')}</p></Pad>}
      {load.state === 'ok' && (
        <Group label={t('imports.card')}>
          <List bare>
            <KeyValue label={t('imports.card.owned')}>
              <StatusBadge state={load.data.owned ? 'ready' : 'off'} label={t(load.data.owned ? 'imports.card.ownedYes' : 'imports.card.ownedNo')} />
            </KeyValue>
            <KeyValue label={t('imports.list')}><NumLink text={load.data.total.toLocaleString('en')} to={`${HISTORY_IMPORTS}#imports-list`} /></KeyValue>
            <KeyValue label={t('imports.upload.inbox')}>
              <NumLink text={Object.values(load.data.waiting).reduce((a, w) => a + w.length, 0).toLocaleString('en')} to={HISTORY_IMPORTS} />
            </KeyValue>
            <KeyValue label={t('imports.tz')}>{load.data.time_zone.effective}</KeyValue>
            <KeyValue label={<Px kind="label">{t('imports.gate')}</Px>}>
              {gate.state === 'ok'
                ? <StatusBadge state={gateState(gate.data.passed)[0]} label={t(gateState(gate.data.passed)[1])} />
                : <Px kind="label">{t(gate.state === 'failed' && gate.status === 409 ? 'imports.gate.waitsShort' : 'imports.gate.notChecked')}</Px>}
            </KeyValue>
          </List>
        </Group>
      )}
      <Pad><Note><Px kind="rule">{t('imports.card.source')}</Px></Note></Pad>
    </Section>
  );
}
