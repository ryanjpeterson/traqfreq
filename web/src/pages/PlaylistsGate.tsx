import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Section } from '@/components/ui/kit';
import { StatusBadge } from '@/components/StatusBadge';
import { NumLink, Px } from '@/components/NumLink';
import { Parts } from './History';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import {
  PLAYLISTS_GATE_API, PLAYLISTS_PATH, count, junctionHref, playlistHref, sourceRowsHref,
  type GateFeature, type GateTree, type PlaylistList, type PlaylistsGate,
} from '@/app/playlists';
import { Check, Note, Pad, Rows, Waiting } from './blocks';

/** T28: the P5 gate card, "Same tracks as jimbo-dj", on LIBRARY and SETUP (jimbo-ui from T31d). traqfreq's side: the
 *  ten trees with what each picks now (every number opens its rows), the kinds of condition they use between them,
 *  and the saved list check 3 compares. jimbo-dj's side is asked only by scripts/p5_gate.py, so the card says how
 *  to run it. */
export function PlaylistsGateCard() {
  const load = useGet<PlaylistsGate>(PLAYLISTS_GATE_API);
  return (
    <Section title={t('p5gate.card')} flush
      action={load.state === 'failed' ? <StatusBadge state="needs" label={t('p5gate.failed')} /> : load.state === 'ok' ? <StatusBadge state="needs" label={t('p5gate.status')} /> : undefined}>
      {load.state === 'loading' && <Pad><Waiting text={t('p5gate.loading')} /></Pad>}
      {load.state === 'ok' && <GateBody g={load.data} />}
    </Section>
  );
}

const featureName = (f: GateFeature) => t(`p5gate.feature.${f}` as StringKey);
const CHECK_NAMES: Record<string, StringKey> = { lines: 'p5gate.check.lines', tracks: 'p5gate.check.tracks', saved: 'p5gate.check.saved' };

function GateBody({ g }: { g: PlaylistsGate }) {
  const cov = g.coverage;
  const trees = count(cov.trees, 'tree');
  return (
    <>
      <Pad><Note><Px kind="id">{`${t('p5gate.statusWhy')} ${g.script}`}</Px></Note></Pad>
      <Rows label={t('p5gate.checks')}>
        {g.checks.map((c) => (
          <div role="listitem" key={c.check} className="min-w-0 space-y-1 px-4 py-3">
            <p className="text-15 font-semibold" data-px="label">{t(CHECK_NAMES[c.check])}</p>
            <Note><Px kind="rule">{c.rule}</Px></Note>
          </div>
        ))}
        <Check name={cov.ok ? tf('p5gate.coverage', { n: trees }) : tf('p5gate.coverageMissing', { n: trees, list: cov.missing.map(featureName).join(', ') })}
          state={cov.ok ? 'ready' : 'needs'} label={t(cov.ok ? 'p5gate.coverageOk' : 'p5gate.coverageNot')} rule={cov.rule} />
      </Rows>
      <Pad><p className="eyebrow">{t('p5gate.trees')}</p></Pad>
      <Rows label={t('p5gate.trees')}>
        {g.trees.map((x) => <TreeRow key={x.i} x={x} />)}
      </Rows>
      <Pad>
        <p data-px="label"><Parts k="p5gate.saved" vars={{ n: <NumLink text={count(g.saved.count, 'playlist')} to={PLAYLISTS_PATH} /> }} />{' '}
          <Link className="link-action" to={PLAYLISTS_PATH}>{t('playlists.open')}</Link></p>
        <Note><Px kind="rule">{g.read_only}</Px></Note>
      </Pad>
    </>
  );
}

function TreeRow({ x }: { x: GateTree }) {
  const s = x.source;
  const href = s.kind === 'saved' ? playlistHref(s.slug ?? s.id) : junctionHref(x.query);
  const src = { tree: x.query };
  return (
    <div role="listitem" className="min-w-0 space-y-1 px-4 py-3">
      <p className="min-w-0 truncate"><Link className="link-action" to={href}>{s.name}</Link></p>
      {/* PX (TX5): a tree's lines are listed on its page. */}
      <Note>{t(s.kind === 'saved' ? 'p5gate.tree.saved' : 'p5gate.tree.fixed')}{x.lines && <>{' · '}<NumLink text={count(x.lines.length, 'line')} to={href} /></>}</Note>
      <Note>{tf('p5gate.tree.uses', { list: x.features.map(featureName).join(', ') })}</Note>
      {x.error && <Note>{tf('p5gate.tree.error', { why: x.error })}</Note>}
      {x.total !== undefined && x.picked !== undefined && (
        <p className="flex flex-wrap gap-x-4 gap-y-1">
          <NumLink to={sourceRowsHref(src, '', 'total')} text={tf('p5gate.tree.total', { n: count(x.total, 'track') })} of={s.name} />
          <NumLink to={sourceRowsHref(src, '', 'picked')} text={tf('p5gate.tree.picked', { n: count(x.picked, 'track') })} of={s.name} />
        </p>
      )}
    </div>
  );
}

/** LIBRARY's card for PLAYLISTS (T24): how many jimbo-dj saved, opening the playlists (old kit until T31f). */
export function PlaylistsCard() {
  const load = useGet<PlaylistList>('/api/playlists');
  if (load.state !== 'ok') return null;
  return (
    <Section title={t('playlists.card')}>
      <div className="space-y-3">
        <p className="text-15"><Parts k="playlists.cardBody" vars={{ n: <NumLink text={count(load.data.count, 'playlist')} to={PLAYLISTS_PATH} />, m: <NumLink text={String(load.data.with_lines)} to={PLAYLISTS_PATH} /> }} /></p>
        <Button asChild variant="secondary" size="sm"><Link to={PLAYLISTS_PATH}>{t('playlists.open')}</Link></Button>
      </div>
    </Section>
  );
}

