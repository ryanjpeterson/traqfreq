import { Link } from 'react-router-dom';
import { BarChart, CodeBlock, KeyValue, List, Page, RankedList, Section, StatGrid, StatTile } from '@/components/ui/kit';
import { NumLink } from '@/components/NumLink';
import { TagLink } from '@/components/TagLink';
import { Accordion } from '@/components/ui/data';
import { ModuleHead } from '@/components/ModuleHead';
import { t, tf, tMaybe, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { albumHref, artistHref, trackHref } from '@/app/entities';
import { libraryNum } from '@/app/numbers';
import { fmt1, valueLabel } from '@/app/library';
import { count, dayLabel, fmt, localTime, monthLabel, sourceName } from '@/app/history';
import { numApi, numModule, type NumberAnswer, type NumberLine } from '@/app/numbers';
import { styleHref, tagHref } from '@/app/tags';
import { NotFound } from './NotFound';
import { Group, Note, Onward, Pad, Problem, Waiting } from './blocks';
import { TrackItems, trackArt, useTrackLayout } from './TrackItems';

/** A period param in words: 2024 → "2024", 2024-03 → "March 2024", 2024-03-05 → "5 Mar 2024". */
export function periodWords(p: string): string {
  return p.length === 10 ? dayLabel(p) : p.length === 7 ? monthLabel(p) : p;
}

/** The params of a number in words, for its heading: "2024 · Plex · Slowdive". */
function paramWords(a: NumberAnswer): string[] {
  const p = a.params;
  const out: string[] = [];
  if (p.period != null) out.push(periodWords(String(p.period)));
  if (p.year != null) out.push(String(p.year));
  if (p.source != null) out.push(sourceName(String(p.source)));
  if (a.name) out.push(a.name);
  else for (const k of ['artist', 'artist_tag', 'album', 'song'] as const) if (p[k] != null) out.push(String(p[k]));
  if (p.matched === true) out.push(t('rows.matchedYes'));
  if (p.matched === false) out.push(t('rows.matchedNo'));
  if (p.hour != null) out.push(tf('rows.title.hour', { h: String(p.hour).padStart(2, '0') }));
  if (p.weekday != null) out.push(t(`wrapped.weekday.${p.weekday}` as StringKey));
  if (p.of != null) out.push(tf('history.sources.dupOf', { source: sourceName(String(p.of)) }));
  if (p.gap != null) out.push(tf('px.param.gap', { gap: String(p.gap) }));
  if (p.import != null) out.push(tf('px.param.import', { n: String(p.import) }));
  if (a.module === 'T' || a.module === 'S') return [...out, ...tsWords(a)];
  if (a.module === 'D') return [...out, ...dWords(a)];
  if (a.module !== 'L') return out;
  // LIBRARY (TX2): the tracks' filters, a playlist's line and which number, a server's copies.
  for (const k of ['codec', 'container', 'bitrate'] as const) if (p[k] != null) out.push(valueLabel(String(p[k])));
  if (p.decade != null) out.push(tf('px.param.decade', { d: String(p.decade) }));
  if (!a.name) {
    if (p.artist != null && a.id !== 'library.listens') out.push(tf('px.param.artist', { n: String(p.artist) }));
    if (p.track != null) out.push(tf('px.param.track', { n: String(p.track) }));
    if (p.album != null) out.push(tf('px.param.album', { n: String(p.album) }));
    if (p.album_key != null) out.push(tf('px.param.album', { n: String(p.album_key) }));
    if (p.artist_key != null) out.push(tf('px.param.artist', { n: String(p.artist_key) }));
  }
  if (p.song === true) out.push(t('px.param.song'));
  if (p.ref != null) out.push(String(p.ref));
  if (p.line != null) out.push(tf('px.param.line', { l: String(p.line) }));
  if (p.which != null && p.which !== 'count') out.push(tMaybe(`px.param.which.${p.which}`) ?? String(p.which));
  if (p.server != null) out.push(String(p.server));
  if (p.missing === true) out.push(t('px.param.missing'));
  return out;
}

/** TAGS' and SETUP's params in words (TX3): the tag, list or table by its name; each other param by its value's
 *  words where it has them ("under it", "matched"), else the value itself (a server, a tier, a job). */
const TS_PARAMS = ['set', 'show', 'broad', 'group', 'value', 'issue', 'has_file', 'versions', 'server', 'tier', 'reason',
  'side', 'job', 'failed', 'table', 'gate', 'matches', 'song', 'file', 'rating_key', 'artist_key', 'album_key', 'decade'] as const;
function tsWords(a: NumberAnswer): string[] {
  const p = a.params;
  const out: string[] = [];
  if (a.name) out.push(a.name);
  else if (p.tag != null) out.push(String(p.tag));
  for (const k of TS_PARAMS) {
    if (p[k] == null || (a.name && (k === 'table' || k === 'artist_key' || k === 'album_key'))) continue;
    if (k === 'decade') out.push(tf('px.param.decade', { d: String(p[k]) }));
    else if (k === 'rating_key') out.push(tf('px.param.track', { n: String(p[k]) }));
    else out.push(tMaybe(`px.param.${k}.${String(p[k])}`) ?? String(p[k]));
  }
  return out;
}

/** DISCOVER's params in words (T46): a list, a state, an event's kind, each by its words where it has them. */
const D_PARAMS = ['list', 'matched', 'checked', 'due', 'event', 'scale', 'kind', 'key', 'ongoing', 'style', 'state', 'origin', 'action'] as const;
function dWords(a: NumberAnswer): string[] {
  const p = a.params;
  return D_PARAMS.filter((k) => p[k] != null && !(a.name && k === 'style'))
    .map((k) => tMaybe(`px.param.${k}.${String(p[k])}`) ?? String(p[k]));
}

/** A value as its page shows it: hours and GB keep their one decimal. */
const valueText = (a: { unit: string; value: number }) => (a.unit === 'hour' || a.unit === 'gb' ? fmt1(a.value) : fmt(a.value));

const unitOf = (u: string, n: number) => tMaybe(`unit.${u}.${n === 1 ? 'one' : 'other'}`) ?? u;

/** PX: a number's own page (/<module>/n/<metric>?<params>): its value, how it's counted, its first rows and "All N
 *  rows" to its rows page, the rows over time and what's in them (each opening the same number narrowed), and the pages
 *  that show it. jimbo-ui only. */
export function NumberPage({ metric, query }: { metric: string; query: string }) {
  const load = useGet<NumberAnswer>(numApi(metric, query));
  const module = numModule(metric);
  if (load.state === 'failed' && (load.status === 404 || load.status === 400)) return <NotFound />;
  return (
    <Page>
      {load.state !== 'ok' && <ModuleHead module={module} screen={t('px.loadingTitle')} back />}
      {load.state === 'loading' && <Waiting text={t('px.loading')} />}
      {load.state === 'failed' && <Problem title={t('px.failed')} body={t('px.failedBody')} />}
      {load.state === 'ok' && <NumberBody a={load.data} />}
    </Page>
  );
}

function NumberBody({ a }: { a: NumberAnswer }) {
  const label = tMaybe(a.label) ?? a.id;
  // The part rules, without the one already shown as the rule.
  const parts = Object.entries(a.rules).filter(([, v]) => v !== a.rule);
  const words = paramWords(a);
  return (
    <>
      <ModuleHead module={a.module} screen={[label, ...words].join(' · ')} back lede={t('px.lede')} />
      <StatGrid>
        {/* The tile opens the rows; a number with no rows served (TX3) opens the page that shows it. */}
        <StatTile label={label} value={valueText(a)} accent="accent" sub={unitOf(a.unit, a.value)}
          to={a.rows ? a.rows.href : a.shown_on[0]} />
      </StatGrid>
      {!a.adds_up && a.rows && (
        <Problem title={t('px.differs')} body={tf('px.differsBody', { value: valueText(a), rows: valueText({ unit: a.unit, value: a.rows.sum ?? a.rows.total }) })} />
      )}

      <Section title={t('px.how')} flush>
        <Pad>
          <p className="break-words" data-px="rule">{a.rule}</p>
          <div data-px="rule"><Note>{a.source}</Note></div>
        </Pad>
        {parts.length > 0 && (
          <Group label={t('px.parts')}>
            <List bare>
              {parts.map(([k, v]) => (
                <KeyValue key={k} label={tMaybe(`px.rule.${k}`) ?? k}><span data-px="rule">{v}</span></KeyValue>
              ))}
            </List>
          </Group>
        )}
        <Accordion items={[{
          id: 'query', title: t('px.query'),
          content: <div data-px="rule"><CodeBlock code={`${a.query}${a.query_params.length ? `\n-- ${a.query_params.join(', ')}` : ''}`} label={t('px.copyQuery')} /></div>,
        }]} />
      </Section>

      {a.rows ? <RowsPart a={a} /> : (
        <Section title={t('px.rows')}><Note>{a.why ?? t('px.noRows')}</Note></Section>
      )}

      {a.periods && a.periods.length > 0 && (
        <Section title={t('px.overTime')}>
          {/* Each bar opens its number page; the chart's labels and its readout are its axis. */}
          <div data-px="axis">
            <BarChart title={t('px.overTime')} direction="vertical"
              items={a.periods.map((p) => ({ id: p.period, label: periodWords(p.period), value: p.value, to: p.href }))} />
          </div>
        </Section>
      )}

      {Object.entries(a.facets).filter(([, items]) => items.length > 0).map(([facet, items]) => (
        <Section key={facet} title={tMaybe(`px.facet.${facet}`) ?? facet} flush>
          <Group label={tMaybe(`px.facet.${facet}`) ?? facet}>
            {/* Each row is a link; its position is a rank. */}
            <div data-px="rank"><RankedList unit={unitOf(a.unit, 1)} items={items.map((x) => ({ id: x.key, name: x.name, count: x.value, href: x.href }))} /></div>
          </Group>
        </Section>
      ))}

      <Section title={t('px.elsewhere')} flush>
        <Group label={t('px.elsewhere')}>
          <List bare>
            {a.elsewhere.map((e) => (
              <KeyValue key={e.id} label={tMaybe(`px.metric.${e.id}`) ?? e.id} hint={e.differs}>
                <Link to={e.href} className="link-action underline underline-offset-4">{`${valueText({ unit: e.unit ?? 'play', value: e.value })} ${unitOf(e.unit ?? 'play', e.value)}`}</Link>
              </KeyValue>
            ))}
            {a.shown_on.map((p) => (
              <KeyValue key={p} label={t('px.shownOn')}>
                <Link to={p} className="link-action underline underline-offset-4">{tMaybe(`px.page.${p}`) ?? p}</Link>
              </KeyValue>
            ))}
          </List>
        </Group>
      </Section>
    </>
  );
}

function RowsPart({ a }: { a: NumberAnswer }) {
  const rows = a.rows!;
  const [layout, layoutSwitch] = useTrackLayout('number-rows');
  const tz = a.timezone ?? 'UTC';
  const lib = a.module === 'L';
  return (
    <Section title={t('px.rows')}
      action={rows.total > 0 ? <Onward to={rows.href} label={tf('px.allRows', { n: fmt(rows.total) })} /> : undefined}>
      <div className="space-y-3">
        {rows.first.length === 0 ? <p>{t('rows.none')}</p> : rows.lines ? <LineRows lines={rows.lines} /> : rows.kind === 'album' || rows.kind === 'artist' ? (
          <EntityRows a={a} />
        ) : (
          <>
            <div className="flex justify-end">{layoutSwitch}</div>
            <TrackItems layout={layout} items={rows.kind === 'track' ? rows.first.map((r, i) => {
              const x = r as unknown as LibTrack;
              return {
                key: String(x.rating_key ?? i), position: i + 1, title: x.title || t('rows.untitled'),
                subtitle: [x.artist || t('rows.unknown'), x.album].filter(Boolean).join(' · '),
                facts: x.plays != null ? count(x.plays, 'play') : x.year != null ? String(x.year) : undefined,
                imageUrl: trackArt(x.rating_key), to: x.rating_key != null ? trackHref(x.rating_key) : undefined, tileTo: rows.href,
              };
            }) : rows.first.map((r, i) => ({
              key: r.id ?? `${r.started_at}-${i}`, position: i + 1, title: r.title || t('rows.untitled'),
              subtitle: [r.artist || t('rows.unknown'), r.album, lib && (r as unknown as { source?: string }).source ? sourceName((r as unknown as { source: string }).source) : null].filter(Boolean).join(' · '),
              facts: r.started_at ? localTime(r.started_at, tz) : t('rows.noTime'),
              imageUrl: trackArt(r.rating_key), to: r.rating_key != null ? trackHref(r.rating_key) : undefined,
              tileTo: rows.href,
            }))} />
          </>
        )}
        {rows.total > rows.first.length && (
          <Note>{tf(rows.kind === 'listen' ? 'px.firstOf' : 'px.firstRows', { n: fmt(rows.first.length), total: fmt(rows.total) })}</Note>
        )}
      </div>
    </Section>
  );
}

/** A line's page by what it opens (TX3): an album's, artist's or track's page, or a tag's. */
function lineHref(l: NumberLine): string | undefined {
  if (l.key == null || !l.link) return undefined;
  if (l.link === 'album') return albumHref(Number(l.key));
  if (l.link === 'artist') return artistHref(Number(l.key));
  if (l.link === 'track') return trackHref(Number(l.key));
  if (l.link === 'tag') return tagHref(String(l.key));
  if (l.link === 'style') return styleHref(String(l.key));  // T48: an analyzer style (a style neighbour)
  return undefined;
}

/** TAGS' and SETUP's rows (TX3), one line each as the answer gives them: what it is (opening its page), a sub line,
 *  and the row's own fact. A row that opens nothing (a run, a stored row) is a label: its digits name it. */
export function LineRows({ lines }: { lines: NumberLine[] }) {
  return (
    <List bare>
      {lines.map((l, n) => {
        const to = lineHref(l);
        return (
          <KeyValue key={`${l.key ?? l.title}-${n}`}
            // A tag's line names its broad tag: a tag too, so it opens its page (TX5; ladder keys are lower-case names).
            hint={l.sub ? (l.link === 'tag' ? <TagLink k={l.sub.toLowerCase()} name={l.sub} />
              : <span data-px={to ? 'fact' : 'label'}>{l.sub}</span>) : undefined}
            label={<><span data-px="rank">{`${n + 1}. `}</span>{to
              ? <Link className="link-action" to={to}>{l.title}</Link>
              : <span data-px="label">{l.title}</span>}</>}>
            {l.fact ? <span data-px="fact">{tMaybe(`px.line.${l.fact}`) ?? l.fact}</span> : null}
          </KeyValue>
        );
      })}
    </List>
  );
}

type LibTrack = { rating_key: number | null; title: string | null; artist: string | null; album: string | null; plays?: number; year?: number | null };
type LibEntity = { key: number; name: string | null; artist: string | null; tracks: number; plays: number; year: number | null; rows: string };

/** LIBRARY's album and artist rows (TX2), as the list page shows them: each opens its page, its counts their numbers. */
function EntityRows({ a }: { a: NumberAnswer }) {
  const albums = a.rows!.kind === 'album';
  return (
    <List bare>
      {a.rows!.first.map((r, n) => {
        const i = r as unknown as LibEntity;
        return (
          <KeyValue key={i.key} hint={<span data-px="fact">{[albums && i.artist, i.year ? String(i.year) : t('entity.noYear')].filter(Boolean).join(' · ')}</span>}
            label={<><span data-px="rank">{`${n + 1}. `}</span><Link className="link-action" to={albums ? albumHref(i.key) : artistHref(i.key)}>{i.name || t('rows.untitled')}</Link></>}>
            <span className="inline-flex gap-3">
              <NumLink text={count(i.tracks, 'track')} to={i.tracks ? libraryNum('library.tracks', i.rows) : null} of={t('px.of')} />
              <NumLink text={count(i.plays, 'play')} to={i.plays ? libraryNum('library.plays', i.rows) : null} of={t('px.of')} />
            </span>
          </KeyValue>
        );
      })}
    </List>
  );
}
