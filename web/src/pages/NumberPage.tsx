import { Link } from 'react-router-dom';
import { BarChart, CodeBlock, KeyValue, List, Page, RankedList, Section, StatGrid, StatTile } from '@/components/ui/kit';
import { Accordion } from '@/components/ui/data';
import { ModuleHead } from '@/components/ModuleHead';
import { t, tf, tMaybe, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { trackHref } from '@/app/entities';
import { count, dayLabel, fmt, localTime, monthLabel, sourceName } from '@/app/history';
import { numApi, numModule, type NumberAnswer } from '@/app/numbers';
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
  return out;
}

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
        <StatTile label={label} value={fmt(a.value)} accent="accent" sub={unitOf(a.unit, a.value)}
          to={a.rows && a.rows.total > 0 ? a.rows.href : undefined} />
      </StatGrid>
      {!a.adds_up && a.rows && (
        <Problem title={t('px.differs')} body={tf('px.differsBody', { value: fmt(a.value), rows: fmt(a.rows.total) })} />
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
                <Link to={e.href} className="link-action underline underline-offset-4">{count(e.value, 'play')}</Link>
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
  return (
    <Section title={t('px.rows')}
      action={rows.total > 0 ? <Onward to={rows.href} label={tf('px.allRows', { n: fmt(rows.total) })} /> : undefined}>
      <div className="space-y-3">
        {rows.first.length === 0 ? <p>{t('rows.none')}</p> : (
          <>
            <div className="flex justify-end">{layoutSwitch}</div>
            <TrackItems layout={layout} items={rows.first.map((r, i) => ({
              key: r.id, position: i + 1, title: r.title || t('rows.untitled'),
              subtitle: [r.artist || t('rows.unknown'), r.album].filter(Boolean).join(' · '),
              facts: r.started_at ? localTime(r.started_at, tz) : t('rows.noTime'),
              imageUrl: trackArt(r.rating_key), to: r.rating_key != null ? trackHref(r.rating_key) : undefined,
              tileTo: rows.href,
            }))} />
          </>
        )}
        {rows.total > rows.first.length && <Note>{tf('px.firstOf', { n: fmt(rows.first.length), total: fmt(rows.total) })}</Note>}
      </div>
    </Section>
  );
}
