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
import { NumLink, Px } from '@/components/NumLink';
import { copiesNumOf, matchesNum } from '@/app/numbers';
import { Parts } from './History';
import { Fragment } from 'react';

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
      <Pad><p><Parts k="p3gate.summary" vars={{ n: <NumLink text={fmt(g.copies)} to={copiesNumOf('setup.copies')} /> }} /></p></Pad>
      <Rows label={t('p3gate.checks')}>
        <Check name={t('p3gate.one')} rule={one.rule} {...checkState(one.passed)}>
          {one.pairs.map((p) => <OneLine key={p.pair} p={p} />)}
        </Check>
        <Check name={t('p3gate.reasons')} rule={why.rule} {...checkState(why.passed)}>
          {why.pairs.map((p) => <ReasonLine key={p.pair} p={p} />)}
        </Check>
        <Check name={t('p3gate.spot')} rule={spot.rule} {...checkState(spot.passed)}>
          {/* PX (TX5): the spot check's own run: its sample, seed and answers are facts of that run (its rows below). */}
          <Note>
            <Px kind="fact">{tf('p3gate.spot.summary', {
              n: fmt(spot.sample), cases: fmt(spot.cases), random: fmt(spot.random), seed: String(spot.seed),
              failed: fmt(spot.failed),
              asked: Object.entries(spot.asked).map(([s, n]) => `${serverName(s)} ${fmt(n)}`).join(', '),
            })}</Px>
          </Note>
          {Object.keys(spot.problems).length > 0 && (
            <Note>
              <Px kind="fact">{tf('p3gate.spot.problems', {
                p: Object.entries(spot.problems).map(([k, n]) => `${problemName(k)} ${fmt(n)}`).join(', '),
              })}</Px>
            </Note>
          )}
          <SpotRows rows={spot.rows} />
        </Check>
      </Rows>
      <Pad>
        {g.notes.map((n) => <p key={n} data-px="rule">{n}</p>)}
        <Note><Px kind="rule">{`${g.rules.passed} ${g.read_only}`}</Px></Note>
      </Pad>
    </>
  );
}

function RowsLink({ q, what }: { q: string; what: string }) {
  return (
    <p><Link className="link-action" to={matchesHref(q)}>{t('p3gate.rows')}<span className="sr-only">{`, ${what}`}</span></Link></p>
  );
}

/** PX (TX5): a pair's matched copies open their number (side=both); the rest of a pair's counts open its rows. */
function OneLine({ p }: { p: GateOneToOne }) {
  const name = pairName(p.pair);
  const rows = matchesHref(`server=${p.pair}`);
  const all = <NumLink text={fmt(p.matched ?? 0)} to={matchesNum(`server=${p.pair}&side=both`)} />;
  let line: ReactNode;
  if (p.missing) line = tf('p3gate.one.missing', { p: name });
  else if (p.server) {
    const f = Object.entries(p.failures ?? {}).filter(([, n]) => n > 0);
    line = <>
      <Parts k="p3gate.one.server" vars={{
        p: name, m: <NumLink text={fmt(p.visible_matched ?? 0)} to={rows} />, n: <NumLink text={fmt(p.visible ?? 0)} to={rows} />,
        all, hidden: <NumLink text={fmt(p.hidden_paths ?? 0)} to={rows} />,
      }} />
      {f.length > 0 && <>{' '}<Parts k="p3gate.one.failures" vars={{ f: <>{f.map(([k, n], i) => <Fragment key={k}>{i > 0 && ', '}{`${problemName(k)} `}<NumLink text={fmt(n)} to={rows} /></Fragment>)}</> }} /></>}
    </>;
  } else line = <Parts k="p3gate.one.between" vars={{ p: name, all, twice: <NumLink text={fmt(p.failures?.item_twice ?? 0)} to={rows} /> }} />;
  return (
    <>
      <Note>{p.passed ? '' : `${t('p3gate.check.notPassed')}: `}{line}</Note>
      {!p.missing && <RowsLink q={`server=${p.pair}`} what={name} />}
    </>
  );
}

function ReasonLine({ p }: { p: GateReasons }) {
  const name = pairName(p.pair);
  if (p.missing || !p.sides) return <Note>{tf('p3gate.one.missing', { p: name })}</Note>;
  // PX (TX5): each side's unmatched copies, by reason, open their number (side=left|right, reason=…); its matched
  // and total open the pair's rows.
  const side = (s: 'left' | 'right') => {
    const x = p.sides![s];
    const q = `server=${p.pair}&side=${s}`;
    const reasons = Object.entries(x.reasons);
    return <Parts k="p3gate.reasons.side" vars={{
      s: serverName(p[s]!), u: <NumLink text={fmt(x.unmatched)} to={matchesNum(q)} />,
      r: reasons.length ? <>{reasons.map(([k, n], i) => <Fragment key={k}>{i > 0 && ', '}{`${reasonName(k)} `}<NumLink text={fmt(n)} to={matchesNum(`${q}&reason=${k}`)} /></Fragment>)}</> : t('servers.none'),
      m: <NumLink text={fmt(x.matched)} to={matchesNum(`server=${p.pair}&side=both`)} />, n: <NumLink text={fmt(x.total)} to={matchesHref(`server=${p.pair}`)} />,
    }} />;
  };
  return (
    <>
      <Note>{`${name}: `}{side('left')}{'; '}{side('right')}{`.${p.passed ? '' : ` ${t('p3gate.reasons.off')}`}`}</Note>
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
        <Px kind="pager">{tf(open ? 'p3gate.spot.hide' : 'p3gate.spot.show', { n: fmt(rows.length) })}</Px>
      </Button>
      {open && (
        <Rows label={t('p3gate.spot.rows')}>
          {rows.map((r, i) => (
            <Check key={`${r.kind}-${r.rating_key ?? r.id}-${i}`} name={rowTitle(r)}
              state={r.passed ? 'ready' : 'needs'} label={t(r.passed ? 'p3gate.row.ok' : 'p3gate.row.off')}
              rule={r.why.map((w) => (w === 'random' ? t('p3gate.why.random') : w)).join(' · ')}>
              {Object.entries(r.servers).map(([s, a]) => <Note key={s}><Px kind="fact">{answerLine(s, a!)}</Px></Note>)}
            </Check>
          ))}
        </Rows>
      )}
    </>
  );
}
