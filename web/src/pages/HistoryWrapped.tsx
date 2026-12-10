import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { BarChart, Columns, LinkChips, List, Page, Section, StatGrid, StatTile } from '@/components/ui/kit';
import { KeyValue } from '@/components/ui/kit';
import { RankedList } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { NumLink, Px } from '@/components/NumLink';
import { t, tf } from '@/copy/t';
import { useGet } from '@/app/api';
import { count, dayLabel, fmt, rowsHref, type RowsFilter } from '@/app/history';
import { historyNum } from '@/app/numbers';
import {
  neighbours, partLabel, partPeriod, periodName, topHref, weekdayName, wrappedHref,
  type Part, type Wrapped,
} from '@/app/periods';
import { CacheNote, DayLink, Parts, RowsLink } from './History';
import { Group, Note, Pad, Problem, Waiting } from './blocks';

export const hours = (h: number) => tf('unit.hour', { n: fmt(h) });

/** HISTORY couldn't read jimbo-dj's listens: the state in words and why. */
export function Failed() {
  return <Problem title={t('history.failed')} body={t('history.failedBody')} />;
}

type Bar = { id: string; label: string; value: number; to?: string };

/** The busiest part of a chart, for its one-line summary: "Busiest: Nov, 5 plays." */
function busiest(parts: Bar[]): ReactNode {
  const top = parts.reduce<Bar | null>((a, p) => (p.value > (a?.value ?? 0) ? p : a), null);
  // PX (TX5): the busiest part's name is the chart's label (an hour, a month, a weekday), its plays its bar's number.
  return top ? <Parts k="wrapped.busiest" vars={{ name: <Px kind="axis">{top.label}</Px>, n: <NumLink text={count(top.value, 'play')} to={top.to} /> }} /> : t('wrapped.nothing');
}

/** A short run (months, days, hours, weekdays) as columns (F5): each opens its rows; the one-line summary above,
 *  the chart's table for screen readers below (L6). */
function Run({ title, items, children }: { title: string; items: Bar[]; children?: ReactNode }) {
  return (
    <Section title={title}>
      <div className="space-y-3">
        <p className="text-15">{busiest(items)}</p>
        {/* PX (TX5): every column opens its number (a zero too); its labels and screen-reader table are its axis. */}
        <div data-px="axis"><BarChart title={title} direction="vertical" items={items} format={(n) => fmt(n)} /></div>
        {children}
      </div>
    </Section>
  );
}

/** PX (TX5): "The top 4 of 12 artists": the top N is a list's name (a label), the whole opens the plays' number
 *  page, whose facets list them. */
function TopOf({ n, of, unit, to }: { n: number; of: number; unit: 'artist' | 'song'; to: string }) {
  return <Parts k="wrapped.top.summary" vars={{ n: <Px kind="label">{count(n, unit)}</Px>, of: <NumLink text={count(of, unit)} to={to} /> }} />;
}

const thisYear = () => String(new Date().getFullYear());

/** Wrapped (T8) for a year, a month or a day: the same numbers as jimbo-dj's Wrapped, each opening its rows.
 *  On jimbo-ui from T31e. */
export function HistoryWrapped({ query }: { query: string }) {
  const asked = new URLSearchParams(query).get('period') || thisYear();
  const period = /^\d{4}(-\d{2}(-\d{2})?)?$/.test(asked) ? asked : thisYear();
  const url = `/api/history/wrapped?period=${period}`;
  const load = useGet<Wrapped>(url);
  const n = neighbours(period);
  return (
    <Page>
      <ModuleHead module="H" screen={tf('wrapped.title', { period: periodName(period) })} back
        actions={(
          <>
            <Button asChild variant="secondary" size="sm"><Link to={wrappedHref(n.prev)}>{t('wrapped.prev')}</Link></Button>
            <Button asChild variant="secondary" size="sm"><Link to={wrappedHref(n.next)}>{t('wrapped.next')}</Link></Button>
            {n.up && <Button asChild variant="ghost" size="sm"><Link to={wrappedHref(n.up)}>{tf('wrapped.up', { period: periodName(n.up) })}</Link></Button>}
          </>
        )} />
      {load.state === 'loading' && <Waiting text={t('history.loading')} />}
      {load.state === 'failed' && <Failed />}
      {load.state === 'ok' && <WrappedBody w={load.data} />}
    </Page>
  );
}

function WrappedBody({ w }: { w: Wrapped }) {
  const p = w.period;
  const base: RowsFilter = { status: 'play', period: p };
  if (!w.plays) {
    return (
      <Section>
        <div className="space-y-1">
          <p>{tf('wrapped.none', { period: periodName(p) })}</p>
          <Note><Px kind="rule">{tf('wrapped.rule', { tz: w.timezone })}</Px></Note>
        </div>
      </Section>
    );
  }
  const isDay = w.day != null;
  const parts: (Bar & { sub?: string })[] = (w.by_part ?? []).map((x: Part) => {
    const sub = partPeriod(p, x.part ?? 0);
    const filter = isDay ? { ...base, hour: x.part } : { ...base, period: sub ?? p };
    return { id: `p${x.part}`, label: partLabel(p, x), value: x.value, to: historyNum(filter), sub: !isDay && sub && x.value ? sub : undefined };
  });
  const hoursOfDay: Bar[] = (w.hours_of_day ?? []).map((x, i) => ({
    id: `h${i}`, label: tf('rows.title.hour', { h: x.label }), value: x.value, to: historyNum({ ...base, hour: i }),
  }));
  const weekdays: Bar[] = (w.weekdays ?? []).map((x, i) => ({
    id: `w${i}`, label: weekdayName(i), value: x.value, to: historyNum({ ...base, weekday: i }),
  }));
  const top = p.length <= 7 ? topHref({ period: p }) : null;
  const partsTitle = t(isDay ? 'wrapped.byHour' : w.month ? 'wrapped.byDay' : 'wrapped.byMonth');
  const drill = parts.filter((x) => x.sub);
  return (
    <>
      <Section plain title={t('wrapped.totals')}>
        <div className="space-y-3">
          <StatGrid>
            <StatTile label={t('history.plays')} value={w.plays} accent="accent" to={historyNum(base)} />
            {/* PX (TX5): the hours are the plays' lengths, the artists and songs the plays' artists and songs: each opens
                the plays' number page, whose facets list them. */}
            <StatTile label={t('wrapped.hours')} value={hours(w.hours ?? 0)} accent="support" to={historyNum(base)} />
            <StatTile label={t('wrapped.artists')} value={w.artists ?? 0} to={historyNum(base)} />
            <StatTile label={t('wrapped.songs')} value={w.songs ?? 0} to={historyNum(base)} />
          </StatGrid>
          <div className="space-y-1">
            <Note><Px kind="rule">{tf('wrapped.rule', { tz: w.timezone })}</Px></Note>
            <Note><Px kind="rule">{`${t('wrapped.hours')} · ${t('wrapped.hours.rule')}`}</Px></Note>
          </div>
        </div>
      </Section>

      <Columns>
        <Section title={t('wrapped.more')} flush>
          <Group label={t('wrapped.more')}>
            <List bare>
              <KeyValue label={t('history.plays')}><RowsLink n={w.plays} unit="play" filter={base} /></KeyValue>
              <KeyValue label={t('wrapped.new')} hint={(w.new_artist_names ?? []).join(', ') || undefined}><NumLink text={count(w.new_artists ?? 0, 'artist')} to={historyNum(base)} /></KeyValue>
              <KeyValue label={t('history.matched')} hint={<Px kind="rule">{t('history.matched.rule')}</Px>}>
                <NumLink text={tf('history.matched.value', { pct: (w.in_library_pct ?? 0).toFixed(1) })} to={historyNum({ ...base, matched: true })} of={t('history.rows')} />
              </KeyValue>
              {w.busiest_day && !isDay && (
                <KeyValue label={t('years.busiest')} hint={<DayLink day={w.busiest_day.date} />}>
                  <RowsLink n={w.busiest_day.plays} unit="play" filter={{ status: 'play', period: w.busiest_day.date }} />
                </KeyValue>
              )}
            </List>
          </Group>
        </Section>

        <Section title={t('history.sources')} flush>
          <Group label={t('history.sources')}>
            <List bare>
              {(w.sources ?? []).map((s) => (
                <KeyValue key={s.source} label={s.name}><RowsLink n={s.plays} unit="play" filter={{ ...base, source: s.source }} /></KeyValue>
              ))}
            </List>
          </Group>
        </Section>
      </Columns>

      <Section title={t('history.top')} flush>
        <Pad><p className="text-15"><TopOf n={w.top_artists?.length ?? 0} of={w.artists ?? 0} unit="artist" to={historyNum(base)} /></p></Pad>
        <Group label={t('history.top')}>
          <RankedList unit={t('unit.play.one')} items={(w.top_artists ?? []).map((a) => ({
            id: a.key, name: a.name, count: a.plays, href: historyNum({ ...base, artist: a.key, name: a.name }) }))} />
        </Group>
      </Section>
      <Columns>
        <Section title={t('wrapped.topSongs')} flush>
          <Pad><p className="text-15"><TopOf n={w.top_songs?.length ?? 0} of={w.songs ?? 0} unit="song" to={historyNum(base)} /></p></Pad>
          <Group label={t('wrapped.topSongs')}>
            <RankedList unit={t('unit.play.one')} items={(w.top_songs ?? []).map((s) => ({
              id: s.key, name: s.title, sub: s.artist, count: s.plays, href: historyNum({ ...base, song: s.key, name: s.title }) }))} />
          </Group>
        </Section>
        <Section title={t('wrapped.topAlbums')} flush>
          <Pad><p className="text-15"><Px kind="label">{tf('wrapped.albums.summary', { n: count(w.top_albums?.length ?? 0, 'album') })}</Px></p></Pad>
          <Group label={t('wrapped.topAlbums')}>
            <RankedList unit={t('unit.play.one')} items={(w.top_albums ?? []).map((a) => ({
              id: a.key, name: a.album, sub: a.artist, count: a.plays, href: historyNum({ ...base, album: a.key, name: a.album }) }))} />
          </Group>
        </Section>
      </Columns>
      {top && (
        <div><Button asChild variant="secondary" size="sm"><Link to={top}>{tf('wrapped.allTop', { period: periodName(p) })}</Link></Button></div>
      )}

      <Run title={partsTitle} items={parts}>
        {drill.length > 0 && (
          <div className="space-y-2">
            <p className="eyebrow">{t(w.month ? 'wrapped.open.days' : 'wrapped.open.months')}</p>
            <LinkChips items={drill.map((x) => ({ to: wrappedHref(x.sub!), label: x.label }))} />
          </div>
        )}
      </Run>
      {!isDay && (
        <Columns>
          <Run title={t('wrapped.hoursOfDay')} items={hoursOfDay} />
          <Run title={t('wrapped.weekdays')} items={weekdays} />
        </Columns>
      )}

      {w.every_play && (
        <Section title={t('wrapped.every')} flush
          action={<Button asChild variant="secondary" size="sm"><Link to={rowsHref(base)}>{t('history.plays.show')}</Link></Button>}>
          <Group label={t('wrapped.every')}>
            <List bare>
              {w.every_play.map((e, i) => (
                <KeyValue key={i} label={<><Px kind="date">{e.time}</Px>{` ${[e.artist, e.title].filter(Boolean).join(' · ')}`}</>}
                  hint={[e.album, e.source].filter(Boolean).join(' · ') || undefined}>
                  {/* PX (TX5): one play's own length. */}
                  <Px kind="fact">{tf('unit.min', { n: fmt(e.minutes) })}</Px>
                </KeyValue>
              ))}
            </List>
          </Group>
        </Section>
      )}

      <Note><Px kind="label">{tf('wrapped.notInP1', { what: Object.values(w.not_in_p1).join('; ') })}</Px></Note>
      <CacheNote cache={w.cache} />
    </>
  );
}
