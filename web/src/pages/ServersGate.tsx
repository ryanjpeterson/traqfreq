import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Section } from '@/components/ui/kit';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf, tMaybe } from '@/copy/t';
import { useGet } from '@/app/api';
import { fmt } from '@/app/history';
import {
  GATE_API, matchesHref, pairName, reasonName, serverName, tierIn,
  type GateOneToOne, type GateReasons, type ServersGate, type SpotAnswer, type SpotRow,
} from '@/app/servers';
import { Check, Note, Pad, Rows, Waiting } from './blocks';

const reasonsLine = (r: Record<string, number>) =>
  Object.entries(r).map(([k, n]) => `${reasonName(k)} ${fmt(n)}`).join(', ') || t('servers.none');

/** The P3 gate in one card on SETUP (T19; jimbo-ui from T31d): its three checks, each with its rows (W3). */
export function ServersGateCard() {
  const load = useGet<ServersGate>(GATE_API);
  const state = load.state === 'ok' ? <StatusBadge state={load.data.passed ? 'ready' : 'needs'} label={t(load.data.passed ? 'p3gate.passed' : 'p3gate.notPassed')} />
    : load.state === 'failed' ? <StatusBadge state="needs" label={t('p3gate.failed')} /> : undefined;
  return (
    <Section title={t('p3gate.card')} action={state} flush>
      {load.state === 'loading' && <Pad><Waiting text={t('p3gate.loading')} /></Pad>}
      {load.state === 'ok' && <GateBody g={load.data} />}
    </Section>
  );
}

const checkState = (passed: boolean) => ({ state: passed ? 'ready' as const : 'needs' as const, label: t(passed ? 'p3gate.check.passed' : 'p3gate.check.notPassed') });

function GateBody({ g }: { g: ServersGate }) {
  const [one, why, spot] = g.checks;
  return (
    <>
      <Pad><p>{tf('p3gate.summary', { n: fmt(g.copies) })}</p></Pad>
      <Rows label={t('p3gate.checks')}>
        <Check name={t('p3gate.one')} rule={one.rule} {...checkState(one.passed)}>
          {one.pairs.map((p) => <OneLine key={p.pair} p={p} />)}
        </Check>
        <Check name={t('p3gate.reasons')} rule={why.rule} {...checkState(why.passed)}>
          {why.pairs.map((p) => <ReasonLine key={p.pair} p={p} />)}
        </Check>
        <Check name={t('p3gate.spot')} rule={spot.rule} {...checkState(spot.passed)}>
          <Note>
            {tf('p3gate.spot.summary', {
              n: fmt(spot.sample), cases: fmt(spot.cases), random: fmt(spot.random), seed: String(spot.seed),
              failed: fmt(spot.failed),
              asked: Object.entries(spot.asked).map(([s, n]) => `${serverName(s)} ${fmt(n)}`).join(', '),
            })}
          </Note>
          {Object.keys(spot.problems).length > 0 && (
            <Note>
              {tf('p3gate.spot.problems', {
                p: Object.entries(spot.problems).map(([k, n]) => `${problemName(k)} ${fmt(n)}`).join(', '),
              })}
            </Note>
          )}
          <SpotRows rows={spot.rows} />
        </Check>
      </Rows>
      <Pad>
        {g.notes.map((n) => <p key={n}>{n}</p>)}
        <Note>{`${g.rules.passed} ${g.read_only}`}</Note>
      </Pad>
    </>
  );
}

function RowsLink({ q, what }: { q: string; what: string }) {
  return (
    <p><Link className="link-action" to={matchesHref(q)}>{t('p3gate.rows')}<span className="sr-only">{`, ${what}`}</span></Link></p>
  );
}

function OneLine({ p }: { p: GateOneToOne }) {
  const name = pairName(p.pair);
  let line: string;
  if (p.missing) line = tf('p3gate.one.missing', { p: name });
  else if (p.server) {
    line = tf('p3gate.one.server', {
      p: name, m: fmt(p.visible_matched ?? 0), n: fmt(p.visible ?? 0), all: fmt(p.matched ?? 0), hidden: fmt(p.hidden_paths ?? 0),
    });
    const f = Object.entries(p.failures ?? {}).filter(([, n]) => n > 0);
    if (f.length) line += ` ${tf('p3gate.one.failures', { f: f.map(([k, n]) => `${problemName(k)} ${fmt(n)}`).join(', ') })}`;
  } else line = tf('p3gate.one.between', { p: name, all: fmt(p.matched ?? 0), twice: fmt(p.failures?.item_twice ?? 0) });
  return (
    <>
      <Note>{`${p.passed ? '' : `${t('p3gate.check.notPassed')}: `}${line}`}</Note>
      {!p.missing && <RowsLink q={`server=${p.pair}`} what={name} />}
    </>
  );
}

function ReasonLine({ p }: { p: GateReasons }) {
  const name = pairName(p.pair);
  if (p.missing || !p.sides) return <Note>{tf('p3gate.one.missing', { p: name })}</Note>;
  const side = (s: 'left' | 'right') => {
    const x = p.sides![s];
    return tf('p3gate.reasons.side', {
      s: serverName(p[s]!), u: fmt(x.unmatched), r: reasonsLine(x.reasons), m: fmt(x.matched), n: fmt(x.total),
    });
  };
  return (
    <>
      <Note>{`${name}: ${side('left')}; ${side('right')}.${p.passed ? '' : ` ${t('p3gate.reasons.off')}`}`}</Note>
      <RowsLink q={`server=${p.pair}`} what={name} />
    </>
  );
}

const problemName = (k: string) => tMaybe(`p3gate.problem.${k}`) ?? reasonName(k);

function answerLine(s: string, a: SpotAnswer): string {
  const head = serverName(s);
  if (a.status === 'unmatched') return tf('p3gate.answer.unmatched', { s: head, r: reasonName(a.reason ?? '') });
  if (a.status === 'error') return tf('p3gate.answer.error', { s: head, m: a.message ?? '' });
  const how = a.tier ? ` (${tierIn(a.tier)})` : a.reason ? ` (${reasonName(a.reason)})` : '';
  if (a.status === 'ok') {
    return a.diff_ms != null ? tf('p3gate.answer.ok', { s: head, how, d: (a.diff_ms / 1000).toFixed(1) })
      : tf('p3gate.answer.okItem', { s: head, how });
  }
  return tf('p3gate.answer.differs', { s: head, how, p: (a.problems ?? []).map(problemName).join(', ') });
}

function rowTitle(r: SpotRow): string {
  if (r.kind === 'copy') return [r.artist, r.title].filter(Boolean).join(' – ') || tf('servers.rows.copy', { k: String(r.rating_key) });
  if (r.kind === 'item') return tf('p3gate.row.item', { s: serverName(r.server ?? ''), id: r.id ?? '' });
  return tf('p3gate.row.pair', { p: pairName(r.pair!) });
}

function SpotRows({ rows }: { rows: SpotRow[] }): ReactNode {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="ghost" size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>
        {tf(open ? 'p3gate.spot.hide' : 'p3gate.spot.show', { n: fmt(rows.length) })}
      </Button>
      {open && (
        <Rows label={t('p3gate.spot.rows')}>
          {rows.map((r, i) => (
            <Check key={`${r.kind}-${r.rating_key ?? r.id}-${i}`} name={rowTitle(r)}
              state={r.passed ? 'ready' : 'needs'} label={t(r.passed ? 'p3gate.row.ok' : 'p3gate.row.off')}
              rule={r.why.map((w) => (w === 'random' ? t('p3gate.why.random') : w)).join(' · ')}>
              {Object.entries(r.servers).map(([s, a]) => <Note key={s}>{answerLine(s, a!)}</Note>)}
            </Check>
          ))}
        </Rows>
      )}
    </>
  );
}
