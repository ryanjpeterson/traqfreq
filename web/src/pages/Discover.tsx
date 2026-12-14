import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Columns, KeyValue, List, Page, Section, StatGrid, StatTile } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { NumLink, Px } from '@/components/NumLink';
import { t, tf, tMaybe, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { albumHref, artistHref, trackHref } from '@/app/entities';
import { count, dayLabel, fmt, localTime } from '@/app/history';
import { numHref, numQuery, type NumParams } from '@/app/numbers';
import {
  DISCOVER_API, neighboursHref, playsNum, rowsApi, storyApi, storyHref,
  type DiscoverHome, type DiscoverRows, type Journey, type JourneyEvent, type Release, type Releases, type Story,
  type StorySubject,
} from '@/app/discover';
import { Line, Note, Onward, Pad, Problem, Rows, Waiting } from './blocks';
import { LineRows } from './NumberPage';
import { OffsetPager } from './Tags';
import { TrackItems, trackArt, useTrackLayout } from './TrackItems';
import { PartsPart } from './DiscoverParts';
import { DayPart, DiscoverGateCard, NeighboursTeaser } from './DiscoverNeighbours';
import { WishButton, useWish, type Wishes } from '@/components/WishButton';

/**
 * T46, DISCOVER (D4; docs/specs/p7-new-modules.md, "Built in T46"): new releases from the artists you play (out now,
 * coming soon, already yours), the journey (phases, eras, firsts) and a story per artist, album, song and style. Read
 * only; shown only while DISCOVER is switched on (App's Frame). Every number opens its page (PX): the counts their
 * number pages, a release's plays the artist's plays, a moment its own plays; a phase's plays and share are its own
 * row's values (`fact`).
 */

const LISTS = ['out_now', 'coming_up', 'owned'] as const;
const LIST_ID: Record<(typeof LISTS)[number], string> = { out_now: 'out-now', coming_up: 'coming-soon', owned: 'owned' };

/** A day as the page shows it (a release date to the month or the day). */
function when(date: string, precision: 'day' | 'month' = 'day'): string {
  if (precision === 'month' || date.length === 7) {
    const [y, m] = date.split('-').map(Number);
    return new Intl.DateTimeFormat('en-GB', { month: 'short', year: 'numeric', timeZone: 'UTC' }).format(Date.UTC(y, m - 1, 1));
  }
  return dayLabel(date.slice(0, 10));
}

/** Where a story's subject lives outside DISCOVER: its LIBRARY page, or TAGS' style page. */
function homeOf(s: StorySubject): string | null {
  if (s.artist_key != null) return artistHref(s.artist_key);
  if (s.album_key != null) return albumHref(s.album_key);
  if (s.track != null) return trackHref(s.track);
  if (s.style != null) return `/tags/style/${encodeURIComponent(s.style)}`;
  return null;
}

/** DISCOVER's own page, /discover. */
export function Discover() {
  const [reload, setReload] = useState(0);
  const load = useGet<DiscoverHome>(DISCOVER_API, reload);
  const d = load.state === 'ok' ? load.data : null;
  // T47: a new release can go on the wishlist, with a reason (logged, undone on the wishlist's page)
  const wishes = useWish(d?.wished ?? [], () => setReload((n) => n + 1));
  return (
    <Page>
      <ModuleHead module="D" lede={t('discover.lede')} />
      {load.state === 'loading' && !d && <Waiting text={t('discover.loading')} />}
      {load.state === 'failed' && <Problem title={t('discover.failed')} body={t('discover.failedBody')} />}
      {d && (
        <>
          <DayPart d={d.day} />
          {d.neighbours && <NeighboursTeaser n={d.neighbours} />}
          <PartsPart p={d.parts} />
          {d.releases ? <ReleasesPart r={d.releases} wishes={wishes} /> : (
            <Section title={t('discover.releases.title')}><Note>{t('discover.releases.notReady')}</Note></Section>
          )}
          {d.journey ? <JourneyPart j={d.journey} /> : (
            <Section title={t('discover.journey.title')}><Note>{t('discover.journey.notReady')}</Note></Section>
          )}
          <DiscoverGateCard />
        </>
      )}
    </Page>
  );
}

function ReleasesPart({ r, wishes }: { r: Releases; wishes: Wishes }) {
  const st = r.status;
  return (
    <>
      <StatGrid>
        {LISTS.map((k) => (
          <StatTile key={k} label={t(`discover.list.${k}` as StringKey)} value={fmt(r[k].length)} accent={k === 'out_now' ? 'accent' : 'muted'}
            sub={tMaybe(`unit.release.${r[k].length === 1 ? 'one' : 'other'}`)} to={numHref('discover.releases', { list: k })} />
        ))}
        <StatTile label={t('discover.followed')} value={fmt(st.followed)} sub={tMaybe(`unit.artist.${st.followed === 1 ? 'one' : 'other'}`)}
          to={numHref('discover.followed')} />
      </StatGrid>
      <Section title={t('discover.releases.title')} flush>
        <Pad>
          <p className="text-15">
            <NumLink text={count(st.matched, 'artist')} to={numHref('discover.followed', { matched: true })} of={t('discover.matched')} />{' '}
            {t('discover.matched')}{' · '}
            <NumLink text={count(st.checked, 'artist')} to={numHref('discover.followed', { checked: true })} of={t('discover.checked')} />{' '}
            {t('discover.checked')}{' · '}
            <NumLink text={count(st.due, 'artist')} to={numHref('discover.followed', { due: true })} of={t('discover.due')} />{' '}
            {t('discover.due')}
          </p>
          {!st.enabled && <Note>{t('discover.mbOff')}</Note>}
          <div data-px="rule"><Note>{r.rules.releases}</Note></div>
          <div data-px="rule"><Note>{r.rules.followed}</Note></div>
          {wishes.field}
        </Pad>
      </Section>
      <Columns>
        {LISTS.map((k) => (
          <div key={k} id={LIST_ID[k]}>
            <Section title={t(`discover.list.${k}` as StringKey)} flush
              action={r[k].length > 0 ? <Onward to={numHref('discover.releases', { list: k })} label={t('px.about')} /> : undefined}>
              {r[k].length === 0 ? <Pad><p>{t(`discover.list.${k}.none` as StringKey)}</p></Pad> : (
                <Rows label={t(`discover.list.${k}` as StringKey)}>
                  {r[k].map((x) => <ReleaseLine key={x.mbid} x={x} wishes={k === 'owned' ? null : wishes} />)}
                </Rows>
              )}
            </Section>
          </div>
        ))}
      </Columns>
    </>
  );
}

/** A release: its title (its album's page once it's in the library), its artist (the library's page, else the
 *  artist's story), its date and kind, and the artist's plays (the reason it ranks where it does). */
function ReleaseLine({ x, wishes }: { x: Release; wishes: Wishes | null }) {
  const artistTo = x.story.artist_key != null ? artistHref(x.story.artist_key) : storyHref(x.story);
  return (
    <Line
      label={x.album_key != null ? <Link className="link-action" to={albumHref(x.album_key)}>{x.title}</Link> : <span data-px="label">{x.title}</span>}
      hint={<>
        <Link className="link-action" to={artistTo}>{x.artist}</Link>{' · '}
        <Px kind="date">{when(x.date, x.precision)}</Px>
        {x.type && <>{' · '}{[x.type, ...x.secondary].join(', ')}</>}
      </>}>
      <span className="inline-flex flex-wrap items-center justify-end gap-2">
        <NumLink text={count(x.artist_plays, 'play')} to={playsNum({ artist: x.artist_norm })} of={tf('discover.artistPlays', { a: x.artist })} />
        {wishes && <WishButton wishes={wishes} wish={x.wish} name={tf('discover.wish.by', { title: x.title, artist: x.artist })}
          item={{ kind: 'album', artist: x.artist, title: x.title, mbid: x.mbid, origin: 'releases' }} />}
      </span>
    </Line>
  );
}

function JourneyPart({ j }: { j: Journey }) {
  const c = j.counts;
  const tiles: [string, number, NumParams][] = [
    ['phases', c.phases, { event: 'phase' }], ['eras', c.eras, { scale: 'era' }], ['firsts', c.firsts, { event: 'first' }],
    ['now', c.now, { ongoing: true }],
  ];
  return (
    <>
      <StatGrid>
        {tiles.map(([k, n, p]) => (
          <StatTile key={k} label={t(`discover.journey.${k}` as StringKey)} value={fmt(n)} accent={k === 'now' ? 'accent' : 'muted'}
            sub={tMaybe(`unit.event.${n === 1 ? 'one' : 'other'}`)} to={numHref('discover.events', p)} />
        ))}
      </StatGrid>
      <Section title={t('discover.journey.title')} flush
        action={j.events.length > 0 ? <Onward to={numHref('discover.events')} label={t('px.about')} /> : undefined}>
        <Pad>
          <div data-px="rule"><Note>{j.rules.events}</Note></div>
          <div data-px="rule"><Note>{j.rules.phase_plays}</Note></div>
        </Pad>
        {j.events.length === 0 ? <Pad><p>{t('discover.journey.none')}</p></Pad> : <Events events={j.events} label={t('discover.journey.title')} />}
      </Section>
    </>
  );
}

/** The journey's events (or one story's phases and firsts): each opens the story it is about (a genre family has
 *  none: it opens its events), its span is dates, its blurb its own row's values, and "2 of 3" the thing's phases. */
export function Events({ events, label }: { events: JourneyEvent[]; label: string }) {
  return (
    <Rows label={label}>
      {events.map((e) => {
        const to = e.story ? storyHref(e.story) : numHref('discover.events', { kind: e.kind, key: e.key });
        const kind = e.event === 'first' ? 'first' : e.scale ?? 'phase';
        return (
          <Line key={e.id}
            label={<Link className="link-action" to={to}>{e.title}</Link>}
            hint={<>
              <Px kind="date">{e.span}</Px>{' · '}{t(`discover.event.${kind}` as StringKey)}{e.ongoing && <>{' · '}{t('discover.event.ongoing')}</>}
              <br /><Px kind="fact">{e.blurb}</Px>
            </>}>
            {e.event === 'phase' && e.ordinal != null && e.of != null && (
              <NumLink text={tf('discover.event.of', { n: fmt(e.ordinal), of: fmt(e.of) })}
                to={numHref('discover.events', { event: 'phase', kind: e.kind, key: e.key })} of={t('discover.event.ofWhat')} />
            )}
          </Line>
        );
      })}
    </Rows>
  );
}

// --- a story -----------------------------------------------------------------------------------------------------

/** A story, /discover/story?<one subject>: its plays, its moments (each opening its plays) and its phases. */
export function StoryPage({ query }: { query: string }) {
  const load = useGet<Story>(storyApi(query));
  const d = load.state === 'ok' ? load.data : null;
  return (
    <Page>
      {!d && <ModuleHead module="D" screen={t('discover.story.title')} back />}
      {load.state === 'loading' && <Waiting text={t('discover.story.loading')} />}
      {load.state === 'failed' && <Problem title={t('discover.story.notFound')} body={t('discover.story.notFoundBody')} />}
      {d && <StoryBody d={d} />}
    </Page>
  );
}

function StoryBody({ d }: { d: Story }) {
  const s = d.subject;
  const subject = { [s.param]: s.value } as StorySubject;
  const home = homeOf(subject);
  const lede = tf(`discover.story.of.${s.kind}` as StringKey, { sub: s.sub ?? '' });
  // T48: an artist's (a library one) or a style's story opens its neighbours
  const near = s.param === 'artist_key' ? { artist_key: Number(s.value) } : s.param === 'style' ? { style: String(s.value) } : null;
  return (
    <>
      <ModuleHead module="D" screen={s.name || t('rows.untitled')} back lede={lede}
        actions={home || near ? <>
          {near && <Onward to={neighboursHref(near)} label={t('discover.story.neighbours')} />}
          {home && <Onward to={home} label={t(s.kind === 'style' ? 'discover.story.inTags' : 'discover.story.inLibrary')} />}
        </> : undefined} />
      <StatGrid>
        <StatTile label={t('discover.story.plays')} value={fmt(d.plays)} accent="accent" sub={tMaybe(`unit.play.${d.plays === 1 ? 'one' : 'other'}`)}
          to={playsNum(subject)} />
      </StatGrid>
      <Section title={t('discover.story.facts')} flush>
        <List bare>
          <KeyValue label={t('discover.story.first')}>{d.first ? <Px kind="date">{dayLabel(d.first)}</Px> : t('entity.none')}</KeyValue>
          <KeyValue label={t('discover.story.last')}>{d.last ? <Px kind="date">{dayLabel(d.last)}</Px> : t('entity.none')}</KeyValue>
        </List>
        <Pad><div data-px="rule"><Note>{d.rules.plays}</Note></div></Pad>
      </Section>
      <Section title={t('discover.story.moments')} flush>
        {d.moments.length === 0 ? <Pad><p>{t('discover.story.noMoments')}</p></Pad> : (
          <Rows label={t('discover.story.moments')}>
            {d.moments.map((m) => {
              const to = playsNum(m.plays);
              return (
                <Line key={m.id}
                  label={<Link className="link-action" to={to}>{m.title}</Link>}
                  hint={<><Px kind="date">{dayLabel(m.date)}</Px>{' · '}{m.label}<br /><Link className="link-action" to={to}>{m.body}</Link></>}>
                  <NumLink text={count(m.value, 'play')} to={to} of={m.label} />
                </Line>
              );
            })}
          </Rows>
        )}
      </Section>
      <Section title={t('discover.story.phases')} flush>
        {d.phases.length === 0 ? <Pad><p>{t('discover.story.noPhases')}</p></Pad> : (
          <>
            <Pad><div data-px="rule"><Note>{d.rules.phase_plays}</Note></div></Pad>
            <Events events={d.phases} label={t('discover.story.phases')} />
          </>
        )}
      </Section>
    </>
  );
}

// --- the rows behind a DISCOVER number --------------------------------------------------------------------------------

const PER = 100;

/** /discover/rows/<metric>?<params>: every row a DISCOVER number counts, a page at a time ("All N rows"). */
export function DiscoverRowsPage({ metric, query }: { metric: string; query: string }) {
  const p = new URLSearchParams(query);
  const offset = Number(p.get('offset') ?? 0) || 0;
  p.delete('offset');
  const rest = Object.fromEntries(p.entries());
  const api = rowsApi(metric.split('.', 2)[1], numQuery({ ...rest, offset: offset || undefined, limit: PER }));
  const load = useGet<DiscoverRows>(api);
  const d = load.state === 'ok' ? load.data : null;
  const label = tMaybe(`px.metric.${metric}`) ?? metric;
  const [layout, layoutSwitch] = useTrackLayout('discover-rows');
  const here = (o: number) => `/discover/rows/${metric.split('.', 2)[1]}${numQuery({ ...rest, offset: o || undefined })}`;
  return (
    <Page>
      <ModuleHead module="D" screen={d?.name ? `${label} · ${d.name}` : label} back />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Problem title={t('discover.rows.failed')} body={t('discover.rows.failedBody')} />}
      {d && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-15" data-px="pager">
              {tf('discover.rows.total', { n: count(d.total, d.unit === 'play' ? 'play' : 'row'), a: fmt(d.total ? d.offset + 1 : 0), b: fmt(Math.min(d.total, d.offset + d.limit)) })}
            </p>
            {d.items && d.items.length > 0 && layoutSwitch}
          </div>
          <div className="controls"><Onward to={d.number} label={t('px.about')} /></div>
          {d.lines && (d.lines.length ? <Section title={label} flush><LineRows lines={d.lines} /></Section> : <p>{t('rows.none')}</p>)}
          {d.items && (d.items.length === 0 ? <p>{t('rows.none')}</p> : (
            <TrackItems layout={layout} items={d.items.map((r, i) => ({
              key: `${r.started_at}-${i}`, position: d.offset + i + 1, title: r.title || t('rows.untitled'),
              subtitle: [r.artist || t('rows.unknown'), r.album, r.source_name].filter(Boolean).join(' · '),
              facts: r.started_at ? localTime(r.started_at, d.timezone ?? 'UTC') : t('rows.noTime'),
              imageUrl: trackArt(r.rating_key), to: r.rating_key != null ? trackHref(r.rating_key) : undefined,
            }))} />
          ))}
          {d.total > d.limit && <div data-px="pager"><OffsetPager total={d.total} limit={d.limit} offset={d.offset} href={here} /></div>}
        </>
      )}
    </Page>
  );
}
