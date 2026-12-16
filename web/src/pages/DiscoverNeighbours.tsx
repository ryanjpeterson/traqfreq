import { Fragment, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Page, Section } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { NumLink, Px } from '@/components/NumLink';
import { StatusBadge, type StatusState } from '@/components/StatusBadge';
import { t, tf, tfParts, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { albumHref, artistHref, trackHref } from '@/app/entities';
import { count, dayLabel, fmt } from '@/app/history';
import { styleHref } from '@/app/tags';
import { numHref, type NumParams } from '@/app/numbers';
import {
  DISCOVER_GATE_API, neighboursApi, neighboursHref, playsNum, storyHref,
  type DAccounted, type DayPage, type DGate, type DGateCheck, type DSame, type DWeek, type NeighbourSeed,
  type NeighboursPage, type Reason, type RelatedArtist, type SoundArtist, type SoundStyle,
} from '@/app/discover';
import { Check, Line, Note, Onward, Pad, Problem, Rows, Waiting } from './blocks';

/**
 * T48, DISCOVER (D4; docs/specs/p7-new-modules.md, "Built in T48"): neighbours of an artist or a style (by sound:
 * jimbo-dj's Radio over the vectors index; by MusicBrainz relations, as cached), each saying why it's there; the album
 * of the day and the library dig (jimbo-dj's Home discovery); DISCOVER's gate. Every number opens its page (PX):
 * `discover.neighbours`, `discover.close`, `discover.day`, `discover.day_plays`, `discover.dig`, and a related
 * artist's plays (`discover.plays`).
 */

const seedParams = (s: NeighbourSeed) => s as NumParams;

function Parts({ k, vars }: { k: StringKey; vars: Record<string, ReactNode> }) {
  return <>{tfParts<ReactNode>(k, vars).map((x, i) => <Fragment key={i}>{x}</Fragment>)}</>;
}

// --- a seed's neighbours ------------------------------------------------------------------------------------------------

/** /discover/neighbours?artist_key=|style=: the seed's neighbours by sound and by MusicBrainz relations. */
export function NeighboursPageView({ query }: { query: string }) {
  const load = useGet<NeighboursPage>(neighboursApi(query));
  const d = load.state === 'ok' ? load.data : null;
  return (
    <Page>
      {!d && <ModuleHead module="D" screen={t('discover.nb.title')} back />}
      {load.state === 'loading' && <Waiting text={t('discover.nb.loading')} />}
      {load.state === 'failed' && <Problem title={t('discover.nb.notFound')} body={t('discover.nb.notFoundBody')} />}
      {d && <NeighboursBody d={d} />}
    </Page>
  );
}

function NeighboursBody({ d }: { d: NeighboursPage }) {
  const seed: NeighbourSeed = d.seed.kind === 'artist' ? { artist_key: Number(d.seed.value) } : { style: String(d.seed.value) };
  const home = d.seed.kind === 'artist' ? artistHref(Number(d.seed.value)) : styleHref(String(d.seed.value));
  return (
    <>
      <ModuleHead module="D" screen={d.seed.name} back lede={t(`discover.nb.lede.${d.seed.kind}` as StringKey)}
        actions={<>
          <Onward to={storyHref(seed)} label={t('discover.story.open')} />
          <Onward to={home} label={t(d.seed.kind === 'style' ? 'discover.story.inTags' : 'discover.story.inLibrary')} />
        </>} />
      <SoundPart d={d} seed={seed} />
      <RelationsPart d={d} seed={seed} />
    </>
  );
}

function SoundPart({ d, seed }: { d: NeighboursPage; seed: NeighbourSeed }) {
  const s = d.sound;
  return (
    <Section title={t('discover.nb.sound')} flush
      action={s.analysed ? <Onward to={numHref('discover.neighbours', { ...seedParams(seed), by: 'sound' })} label={t('px.about')} /> : undefined}>
      <Pad>
        {s.analysed ? (
          <p className="text-15">
            <Parts k="discover.nb.soundSummary" vars={{
              tracks: <NumLink text={count(s.tracks, 'track')} to={numHref('discover.close', seedParams(seed))} of={t('discover.nb.closest')} />,
              artists: <NumLink text={count(s.artists.length, 'artist')} to={numHref('discover.neighbours', { ...seedParams(seed), by: 'sound' })} of={t('discover.nb.sound')} />,
              styles: <NumLink text={count(s.styles.length, 'style')} to={numHref('discover.neighbours', { ...seedParams(seed), by: 'styles' })} of={t('discover.nb.styles')} />,
            }} />
          </p>
        ) : <p>{t('discover.nb.notAnalysed')}</p>}
        <div data-px="rule"><Note>{d.rules.sound}</Note></div>
      </Pad>
      {s.artists.length > 0 && (
        <Rows label={t('discover.nb.sound')}>
          {s.artists.map((a) => <SoundArtistLine key={a.artist_key} a={a} seed={seed} />)}
        </Rows>
      )}
      {s.styles.length > 0 && (
        <>
          <Pad><h3 className="h-section">{t('discover.nb.styles')}</h3></Pad>
          <Rows label={t('discover.nb.styles')}>
            {s.styles.map((x) => <SoundStyleLine key={x.style} x={x} seed={seed} />)}
          </Rows>
        </>
      )}
    </Section>
  );
}

/** An artist neighbour by sound: why it's there is how many of the closest tracks are theirs, and the closest one. */
function SoundArtistLine({ a, seed }: { a: SoundArtist; seed: NeighbourSeed }) {
  return (
    <Line label={<Link className="link-action" to={artistHref(a.artist_key)}>{a.name}</Link>}
      hint={<>
        <Parts k="discover.nb.closestIs" vars={{ title: <Link className="link-action" to={trackHref(a.closest.rating_key)}>{a.closest.title}</Link> }} />
        {' · '}<Link className="link-action" to={neighboursHref({ artist_key: a.artist_key })}>{t('discover.nb.theirs')}</Link>
      </>}>
      <NumLink text={tf('discover.nb.ofClosest', { n: count(a.tracks, 'track'), of: fmt(a.of) })}
        to={numHref('discover.close', { ...seedParams(seed), near_artist: a.artist_key })} of={tf('discover.nb.closeOf', { name: a.name })} />
    </Line>
  );
}

/** A style neighbour: some of the closest tracks keep it. */
function SoundStyleLine({ x, seed }: { x: SoundStyle; seed: NeighbourSeed }) {
  return (
    <Line label={<Link className="link-action" to={neighboursHref({ style: x.style })}>{x.style}</Link>}
      hint={<Link className="link-action" to={styleHref(x.style)}>{t('discover.nb.styleInTags')}</Link>}>
      <NumLink text={tf('discover.nb.ofClosestKeep', { n: count(x.tracks, 'track'), of: fmt(x.of) })}
        to={numHref('discover.close', { ...seedParams(seed), near_style: x.style })} of={tf('discover.nb.closeOf', { name: x.style })} />
    </Line>
  );
}

function RelationsPart({ d, seed }: { d: NeighboursPage; seed: NeighbourSeed }) {
  const r = d.relations;
  const why = !r.applies ? 'discover.nb.rel.style' : !r.mbid ? 'discover.nb.rel.noMbid' : !r.page && !r.related ? 'discover.nb.rel.notCached'
    : r.artists.length === 0 ? 'discover.nb.rel.none' : null;
  return (
    <Section title={t('discover.nb.relations')} flush
      action={r.artists.length > 0 ? <Onward to={numHref('discover.neighbours', { ...seedParams(seed), by: 'relations' })} label={t('px.about')} /> : undefined}>
      <Pad>
        {why ? <p>{t(why as StringKey)}</p> : (
          <p className="text-15">
            <Parts k="discover.nb.relSummary" vars={{
              n: <NumLink text={count(r.artists.length, 'artist')} to={numHref('discover.neighbours', { ...seedParams(seed), by: 'relations' })} of={t('discover.nb.relations')} />,
            }} />
          </p>
        )}
        <div data-px="rule"><Note>{d.rules.relations}</Note></div>
      </Pad>
      {r.artists.length > 0 && (
        <Rows label={t('discover.nb.relations')}>
          {r.artists.map((a) => <RelatedLine key={a.mbid ?? a.norm} a={a} />)}
        </Rows>
      )}
    </Section>
  );
}

const reasonText = (x: Reason) => (x.code === 'related' ? x.text ?? t('discover.nb.reason.related') : t(`discover.nb.reason.${x.code}` as StringKey));

/** A related artist: why MusicBrainz relates them, whether the library has them, and your plays of them. */
function RelatedLine({ a }: { a: RelatedArtist }) {
  const to = a.artist_key != null ? artistHref(a.artist_key) : a.story ? storyHref(a.story) : null;
  return (
    <Line label={to ? <Link className="link-action" to={to}>{a.name}</Link> : <span>{a.name}</span>}
      hint={<>
        {a.reasons.map(reasonText).join(' · ')}
        {' · '}{t(a.artist_key != null ? 'discover.nb.inLibrary' : 'discover.nb.notInLibrary')}
        {a.artist_key != null && <>{' · '}<Link className="link-action" to={neighboursHref({ artist_key: a.artist_key })}>{t('discover.nb.theirs')}</Link></>}
      </>}>
      {a.plays > 0 && a.story
        ? <NumLink text={count(a.plays, 'play')} to={playsNum(a.story)} of={tf('discover.artistPlays', { a: a.name })} />
        : <span className="meta">{t('discover.nb.notPlayed')}</span>}
    </Line>
  );
}

// --- on /discover: the album of the day, the dig, and the neighbours of the artist played most lately ------------------

/** jimbo-dj's Home discovery on DISCOVER: the album of the day and the newest library dig. */
export function DayPart({ d }: { d: DayPage }) {
  const a = d.album;
  const dig = d.dig;
  return (
    <Section title={t('discover.day.title')} flush>
      <Rows label={t('discover.day.title')}>
        {a ? (
          <Line label={<Link className="link-action" to={albumHref(a.album_key)}>{a.album}</Link>}
            hint={<>
              <Link className="link-action" to={artistHref(a.artist_key)}>{a.artist}</Link>
              {a.year != null && <>{' · '}<Px kind="date">{String(a.year)}</Px></>}
              <br />
              <Parts k="discover.day.like" vars={{
                title: <Link className="link-action" to={trackHref(a.like.rating_key)}>{a.like.title}</Link>, artist: a.like.artist,
              }} />
              {a.added && <>{' '}<Px kind="date">{tf('discover.day.added', { when: dayLabel(a.added) })}</Px></>}
            </>}>
            <span className="inline-flex flex-wrap items-center justify-end gap-2">
              <NumLink text={count(a.tracks, 'track')} to={numHref('discover.day')} of={t('discover.day.album')} />
              <NumLink text={count(a.plays, 'play')} to={numHref('discover.day_plays')} of={t('discover.day.album')} />
            </span>
          </Line>
        ) : (
          <Line label={t('discover.day.album')} hint={t(d.analysed ? 'discover.day.none' : 'discover.day.notAnalysed')} />
        )}
        {dig ? (
          <Line label={t('discover.dig.title')}
            hint={<>
              <Px kind="date">{dig.period}</Px>
              {dig.preview.length > 0 && <>{' · '}{dig.preview.map((x, i) => (
                <Fragment key={x.rating_key}>{i > 0 && ', '}<Link className="link-action" to={trackHref(x.rating_key)}>{x.title}</Link></Fragment>
              ))}</>}
            </>}>
            <NumLink text={count(dig.tracks, 'track')} to={numHref('discover.dig')} of={t('discover.dig.title')} />
          </Line>
        ) : <Line label={t('discover.dig.title')} hint={t('discover.dig.none')} />}
      </Rows>
      <Pad>
        <div data-px="rule"><Note>{d.rules.day}</Note></div>
        <div data-px="rule"><Note>{d.rules.dig}</Note></div>
      </Pad>
    </Section>
  );
}

/** The neighbours of the artist played most lately: their counts, and the closest few, each opening theirs. */
export function NeighboursTeaser({ n }: { n: NeighboursPage }) {
  const seed: NeighbourSeed = { artist_key: Number(n.seed.value) };
  const by = (b: string) => numHref('discover.neighbours', { artist_key: Number(n.seed.value), by: b });
  return (
    <Section title={tf('discover.nb.teaser', { name: n.seed.name })} flush
      action={<Onward to={neighboursHref(seed)} label={t('discover.nb.open')} of={n.seed.name} />}>
      <Pad>
        <p className="text-15">
          <Parts k="discover.nb.teaserBody" vars={{
            sound: <NumLink text={count(n.sound.artists.length, 'artist')} to={by('sound')} of={t('discover.nb.sound')} />,
            styles: <NumLink text={count(n.sound.styles.length, 'style')} to={by('styles')} of={t('discover.nb.styles')} />,
            rel: <NumLink text={count(n.relations.artists.length, 'artist')} to={by('relations')} of={t('discover.nb.relations')} />,
          }} />
        </p>
        {n.sound.artists.length > 0 && (
          <p className="meta">
            {n.sound.artists.slice(0, 5).map((a, i) => (
              <Fragment key={a.artist_key}>{i > 0 && ' · '}<Link className="link-action" to={neighboursHref({ artist_key: a.artist_key })}>{a.name}</Link></Fragment>
            ))}
          </p>
        )}
      </Pad>
    </Section>
  );
}

// --- DISCOVER's gate (on DISCOVER and SETUP) ---------------------------------------------------------------------------

const gateState = (p: boolean): [StatusState, StringKey] => (p ? ['ready', 'c6.gate.passed'] : ['needs', 'c6.gate.notPassed']);

/** DISCOVER's gate (GET /api/discover/gate): its three checks with what each found. */
export function DiscoverGateCard() {
  const load = useGet<DGate>(DISCOVER_GATE_API);
  const [state, label] = load.state === 'ok' ? gateState(load.data.passed) : ['off', 'c6.gate.notChecked'] as const;
  return (
    <Section title={<Px kind="label">{t('dgate.title')}</Px>} flush action={load.state === 'ok' ? <StatusBadge state={state} label={t(label)} /> : undefined}>
      {load.state === 'loading' && <Pad><Waiting text={t('dgate.loading')} /></Pad>}
      {load.state === 'failed' && <Pad><p>{t('c6.gate.failed')}</p></Pad>}
      {load.state === 'ok' && (
        <Rows label={t('dgate.title')}>
          {load.data.checks.map((c) => <GateLine key={c.id} c={c} />)}
        </Rows>
      )}
      <Pad><Note><Px kind="id">{t('dgate.source')}</Px></Note></Pad>
    </Section>
  );
}

function GateLine({ c }: { c: DGateCheck }) {
  const [state, label] = gateState(c.passed);
  const lines: ReactNode[] = [];
  if (c.id === 'same') {
    const s = c as DSame;
    if (!s.copied || !s.releases || !s.phases) lines.push(<Px kind="label">{t('dgate.notCopied')}</Px>);
    else {
      const r = s.releases;
      const p = s.phases;
      lines.push(<Px kind="fact">{tf('dgate.sameReleases', { day: dayLabel(s.day ?? ''), equal: fmt(r.equal), a: fmt(r.jimbodj), b: fmt(r.traqfreq) })}</Px>);
      for (const x of [...r.only_jimbodj, ...r.only_traqfreq]) {
        const ids = { jimbodj: x.ids?.jimbodj ?? '–', traqfreq: x.ids?.traqfreq ?? '–' };
        const key = x.why === 'artist_id' ? 'dgate.onlyArtistId' : x.why === 'followed' ? 'dgate.onlyFollowed'
          : x.explained ? 'dgate.onlyExplained' : x.ids ? 'dgate.onlyIds' : 'dgate.only';
        lines.push(tf(key, { title: x.title, artist: x.artist, ...ids }));
      }
      lines.push(<Px kind="fact">{tf('dgate.samePhases', { equal: fmt(p.equal), n: fmt(p.compared) })}</Px>);
      for (const x of p.differ) lines.push(tf('dgate.phaseDiffers', { title: x.title, fields: Object.keys(x.fields).join(', ') }));
      for (const x of p.missing) lines.push(tf('dgate.phaseMissing', { title: x.title }));
      for (const x of p.new) lines.push(tf('dgate.phaseNew', { title: x.title }));
    }
  } else if (c.id === 'week') {
    const w = c as DWeek;
    for (const r of w.rows) {
      if (r.passed === null) lines.push(tf('c6.gate.runsOff', { job: r.label, why: r.off?.env ? `${r.off.env_name}=off` : r.off?.reason ?? '–' }));
      else if (r.note) lines.push(`${r.label}: ${r.note}`);
      else {
        lines.push(<Px kind="fact">{tf('c6.gate.runsRow', { job: r.label, ran: fmt(r.ran ?? 0), due: fmt(r.due ?? 0) })
          + (r.week === false ? ` ${tf('c6.gate.runsWeek', { days: fmt(r.days ?? 0) })}` : '')}</Px>);
        for (const m of r.missing ?? []) lines.push(<Px kind="date">{tf('c6.gate.runsMissed', { job: r.label, at: m })}</Px>);
        for (const f of r.failed ?? []) lines.push(<Px kind="date">{tf('c6.gate.runsFailed', { job: r.label, at: f.at, note: f.note })}</Px>);
      }
    }
    const so = w.switch_off;
    if (!so) lines.push(<Px kind="label">{t('dgate.notCopied')}</Px>);
    else if (so.error) lines.push(so.error);
    else if (so.clean) lines.push(t('dgate.clean'));
    else for (const m of so.moved) lines.push(<Px kind="fact">{tf('dgate.moved', { table: m.table, a: fmt(m.copied), b: fmt(m.now) })}</Px>);
  } else if (c.id === 'accounted') {
    const a = c as DAccounted;
    lines.push(<Px kind="fact">{tf('dgate.numbers', { n: fmt(a.numbers.checked), bad: fmt(a.numbers.fails_n) })}</Px>);
    for (const f of a.numbers.fails) lines.push(`${f.number}: ${f.why}`);
    const w = a.wishlist;
    lines.push(<Parts k="dgate.wishlist" vars={{
      n: <NumLink text={count(w.changes, 'change')} to={numHref('discover.wishlist_changes')} of={t('px.metric.discover.wishlist_changes')} />,
      undos: <NumLink text={fmt(w.undos)} to={numHref('discover.wishlist_changes', { action: 'undo' })} of={t('px.metric.discover.wishlist_changes')} />,
      bad: <Px kind="fact">{fmt(w.bare_n + w.broken_n)}</Px>,
    }} />);
    for (const b of w.bare) lines.push(tf('dgate.bare', { what: b.what, missing: b.missing.join(', ') }));
    for (const b of w.broken) lines.push(tf('dgate.broken', { what: b.what }));
  }
  return (
    <Check name={t(`dgate.${c.id}` as StringKey)} state={state} label={t(label)} rule={t(`dgate.${c.id}.rule` as StringKey)}>
      {lines.map((l, k) => <Note key={k}>{l}</Note>)}
    </Check>
  );
}
