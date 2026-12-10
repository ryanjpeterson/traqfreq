import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { List, Section } from '@/components/ui/kit';
import { StatusBadge } from '@/components/StatusBadge';
import { Fragment, type ReactNode } from 'react';
import { TagLink } from '@/components/TagLink';
import { NumLink } from '@/components/NumLink';
import { comparedNum } from '@/app/numbers';
import { t, tf, tfParts, tMaybe, type StringKey } from '@/copy/t';
import { useGet, type Load } from '@/app/api';
import { HISTORY_COMPARE } from '@/app/route';
import { count, fmt } from '@/app/history';
import { summary, type GateSummary } from '@/app/gates';
import {
  TAGS_GATE_API, TAGS_PATH, TAGS_PROPOSALS, tagHref,
  type GateAudit, type GateLadder, type GateTracks, type TagsGate,
} from '@/app/tags';
import { Check, Note, Pad, Waiting } from './blocks';

/**
 * T31d: the gate cards on jimbo-ui, for SETUP (and LIBRARY's P2 and P5). P1 (HISTORY) and P2 (LIBRARY) are one
 * card: how many of jimbo-dj's stored numbers match, opening the compare page (F12). P4 (TAGS) is its three
 * checks. HISTORY's and TAGS' own pages keep their old-kit cards until T31e/T31f.
 */

/** A compare gate in one card: passed or not, in words (F4), the summary, and the compare page. */
export function GateCard({ load, label = t('compare.card'), href = HISTORY_COMPARE, gate = 'history' }: {
  load: Load<GateSummary>; label?: string; href?: string; gate?: 'history' | 'library';
}) {
  const state = load.state === 'ok' ? <StatusBadge state={load.data.passed ? 'ready' : 'needs'} label={t(load.data.passed ? 'compare.passed' : 'compare.notPassed')} />
    : load.state === 'failed' ? <StatusBadge state="needs" label={t('history.failed')} /> : undefined;
  return (
    <Section title={label} action={state}>
      <div className="space-y-3">
        {load.state === 'loading' && <Waiting text={t('compare.loading')} />}
        {load.state === 'ok' && <p className="text-15"><SummaryLinks c={load.data} gate={gate} href={href} /></p>}
        <Button asChild variant="secondary" size="sm"><Link to={href}>{t('compare.open')}<span className="sr-only">{`, ${label}`}</span></Link></Button>
      </div>
    </Section>
  );
}

/** PX (TX3): the summary with its stored rows and the matching ones opening their number pages. TX5: the fields
 *  (each stored row's compared fields) open the compare page, which lists them; the differing rows their number. */
export function SummaryLinks({ c, gate, href = HISTORY_COMPARE }: { c: GateSummary; gate: 'history' | 'library'; href?: string }) {
  return (
    <>
      {tfParts('compare.summary', {
        rows: <NumLink text={count(c.stored, 'row')} to={comparedNum(gate)} />,
        matching: <NumLink text={fmt(c.matching)} to={comparedNum(gate, true)} />,
        fields: <NumLink text={count(c.fields, 'field')} to={href} />, mf: <NumLink text={fmt(c.matching_fields)} to={href} />,
        stale: c.differ ? <>{tfParts('compare.staleNote', {
          differ: <NumLink text={fmt(c.differ)} to={comparedNum(gate, false)} />,
          explained: <NumLink text={fmt(c.explained)} to={href} />,
        }).map((x, i) => <Fragment key={i}>{x}</Fragment>)}</> : '',
      }).map((x, i) => <Fragment key={i}>{x}</Fragment>)}
    </>
  );
}

/** The P4 gate (T23), "Same genres as jimbo-dj": the ladder, the tracks and the audit, each opening its page. */
export function TagsGateCard() {
  const load = useGet<TagsGate>(TAGS_GATE_API);
  const state = load.state === 'ok' ? <StatusBadge state={load.data.passed ? 'ready' : 'needs'} label={t(load.data.passed ? 'p3gate.passed' : 'p3gate.notPassed')} />
    : load.state === 'failed' ? <StatusBadge state="needs" label={t('p4gate.failed')} /> : undefined;
  return (
    <Section title={t('p4gate.card')} action={state} flush>
      {load.state === 'loading' && <Pad><Waiting text={t('p4gate.loading')} /></Pad>}
      {load.state === 'ok' && <TagsGateBody g={load.data} />}
    </Section>
  );
}

function Open({ to, what }: { to: string; what: string }) {
  return <p><Link className="link-action" to={to}>{t('p3gate.rows')}<span className="sr-only">{`, ${what}`}</span></Link></p>;
}

const checkState = (passed: boolean) => ({ state: passed ? 'ready' as const : 'needs' as const, label: t(passed ? 'p3gate.check.passed' : 'p3gate.check.notPassed') });

function TagsGateBody({ g }: { g: TagsGate }) {
  const [lad, trk, aud] = g.checks;
  return (
    <>
      <List bare>
        <Check name={t('p4gate.ladder')} rule={lad.rule} {...checkState(lad.passed)}><LadderLines c={lad} /><Open to={TAGS_PATH} what={t('p4gate.ladder')} /></Check>
        <Check name={t('p4gate.tracks')} rule={trk.rule} {...checkState(trk.passed)}><TrackLines c={trk} /><Open to={TAGS_PATH} what={t('p4gate.tracks')} /></Check>
        <Check name={t('p4gate.audit')} rule={aud.rule} {...checkState(aud.passed)}><AuditLines c={aud} /><Open to={TAGS_PROPOSALS} what={t('p4gate.audit')} /></Check>
      </List>
      <Pad><Note>{`${g.rules.passed} ${g.read_only}`}</Note></Pad>
    </>
  );
}


/** PX (TX5): a gate check's tally ("3 of 3 broad tags match"): each count opens the page the check looks at (`to`),
 *  where its rows are listed, as the check's "Show the rows" link does. */
export function Tally({ k, vars, to }: { k: StringKey; vars: Record<string, string>; to: string }) {
  const out: Record<string, ReactNode> = {};
  for (const [name, v] of Object.entries(vars)) out[name] = /^\d/.test(v) ? <NumLink text={v} to={to} /> : v;
  return <>{tfParts<ReactNode>(k, out).map((x, i) => <Fragment key={i}>{x}</Fragment>)}</>;
}

function LadderLines({ c }: { c: GateLadder }) {
  return (
    <>
      <Note>{<Tally k="p4gate.ladder.rules" vars={{ m: fmt(c.rules.ok), n: count(c.rules.broad, 'broadTag') }} to={TAGS_PATH} />}</Note>
      <Note>{<Tally k="p4gate.ladder.ends" vars={{ m: fmt(c.ends.ok), n: count(c.ends.tags, 'ladder') }} to={TAGS_PATH} />}</Note>
      <Note>{c.stored
        ? <Tally k="p4gate.ladder.stored" vars={{ m: fmt(c.stored.ok), n: count(c.stored.broad, 'broadTag'), f: t(c.stored.fresh ? 'compare.fresh' : 'compare.stale') }} to={TAGS_PATH} />
        : t('p4gate.noStored')}</Note>
    </>
  );
}

function TrackLines({ c }: { c: GateTracks }) {
  return (
    <>
      <Note>{<Tally k="p4gate.tracks.tags" vars={{ m: fmt(c.tags.ok), n: count(c.tags.tracks, 'track') }} to={TAGS_PATH} />}</Note>
      <Note>{<Tally k="p4gate.tracks.styles" vars={{ m: fmt(c.styles.ok), n: count(c.styles.tracks, 'track'), a: fmt(c.styles.analysed) }} to={TAGS_PATH} />}</Note>
    </>
  );
}

function AuditLines({ c }: { c: GateAudit }) {
  if (!c.stored || !c.tags) return <Note>{t('p4gate.noStored')}</Note>;
  return (
    <>
      <Note>{<Tally k="p4gate.audit.tags" vars={{ m: fmt(c.tags.ok), n: count(c.tags.tags, 'tag'), f: t(c.fresh ? 'compare.fresh' : 'compare.stale') }} to={TAGS_PROPOSALS} />}</Note>
      <Note>{<Tally k="p4gate.audit.rest" vars={{
        i: fmt(c.issues?.ok ?? 0), ni: fmt(c.issues?.kinds ?? 0), f: fmt(c.fixes?.ok ?? 0), nf: fmt(c.fixes?.items ?? 0),
        s: fmt(c.suggestions?.ok ?? 0), ns: fmt(c.suggestions?.items ?? 0),
      }} to={TAGS_PROPOSALS} />}</Note>
      {c.tags.differing.length > 0 && (
        <ul className="space-y-1" aria-label={t('p4gate.audit.differing')}>
          {c.tags.differing.map((d) => (
            <li key={d.key} className="min-w-0 break-words">
              <TagLink k={d.key} name={d.name} />
              <span className="meta" aria-hidden="true">{' · '}</span>
              <span className="meta">{`${Object.entries(d.fields).map(([f, [a, b]]) =>
                (typeof a === 'number' && typeof b === 'number'
                  ? tf('p4gate.audit.field', { f: tMaybe(`p4gate.field.${f}`) ?? f, a: fmt(a), b: fmt(b) })
                  : tf('p4gate.audit.fieldOther', { f: tMaybe(`p4gate.field.${f}`) ?? f }))).join('; ')}`}</span>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
