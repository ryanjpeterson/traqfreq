import { Link, useNavigate } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import {
  Badge, BarChart, HeroSection, List, MediaCard, MediaGrid, Page, PillTabs, Section, StatGrid, StatTile, TrendChart,
} from '@/components/ui/kit';
import { KeyValue } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { count, dayLabel, fmt, rowsHref, sourceName, type RowsFilter } from '@/app/history';
import { historyNum } from '@/app/numbers';
import {
  RECAP_KINDS, recapLabel, topHref, wrappedHref, yearsHref,
  type Change, type Daily, type OnThisDay, type Recap, type RecapEntry, type RecapKind,
} from '@/app/periods';
import { Failed, hours } from './HistoryWrapped';
import { BySource, CacheNote, DayLink, Parts, RowsLink } from './History';
import { NumLink, Px } from '@/components/NumLink';
import type { ReactNode } from 'react';
import { Group, Line, Note, Pad, Rows, Waiting } from './blocks';

const DAY = /^\d{4}-\d{2}-\d{2}$/;
type TopKey = 'artists' | 'albums' | 'songs';
// Artists go by the artist tag (the track's own artist), as the recap counts them.
const FILTER: Record<TopKey, 'artist_tag' | 'album' | 'song'> = { artists: 'artist_tag', albums: 'album', songs: 'song' };

/** Years (T8; Wrapped-style from T36): a year, month, week or day of listening against the one before, its number
 *  ones and top twenties as cards, the period split up now and before; then every year, on this day and the highlights.
 *  The URL holds the choice (?kind=&at=). */
export function HistoryYears({ query = '' }: { query?: string }) {
  const q = new URLSearchParams(query);
  const kind = (RECAP_KINDS as string[]).includes(q.get('kind') ?? '') ? (q.get('kind') as RecapKind) : 'year';
  const at = DAY.test(q.get('at') ?? '') ? q.get('at') : null;
  const recap = useGet<Recap>(recapUrl(kind, at));
  const years = useGet<Daily>('/api/history/years');
  const navigate = useNavigate();
  return (
    <Page>
      <ModuleHead module="H" screen={t('years.title')} back
        actions={<Button asChild variant="secondary" size="sm"><Link to={topHref({})}>{t('years.top')}</Link></Button>} />
      <nav aria-label={t('recap.kinds')}>
        <PillTabs<RecapKind> value={kind} onChange={(k) => navigate(yearsHref(k, at))}
          options={RECAP_KINDS.map((k) => ({ value: k, label: t(`recap.kind.${k}` as StringKey) }))} />
      </nav>
      {recap.state === 'loading' && <Waiting text={t('history.loading')} />}
      {recap.state === 'failed' && <Failed />}
      {recap.state === 'ok' && <RecapBody r={recap.data} />}
      {years.state === 'ok' && <YearsBody d={years.data} />}
    </Page>
  );
}

/** "Up 40 % on 2025", "Down 12 % on October 2026 so far", "Same as …", "None in …". */
export function changeText(c: Change, before: string): string {
  if (c.before === 0) return c.now === 0 ? tf('recap.same', { before }) : tf('recap.none', { before });
  const pct = Math.round(((c.now - c.before) / c.before) * 100);
  if (pct === 0) return tf('recap.same', { before });
  return tf(pct > 0 ? 'recap.up' : 'recap.down', { pct: fmt(Math.abs(pct)), before });
}

/** PX (TX5): a change between two periods ("Up 40 % on 2025") opening the earlier period's number. */
function ChangeLink({ c, before, to }: { c: Change; before: string; to: string }) {
  return <NumLink text={changeText(c, before)} to={to} />;
}

const recapUrl = (kind: RecapKind, at: string | null) => `/api/history/period?${new URLSearchParams(at ? { kind, at } : { kind })}`;
/** The card's picture: an artist's photo (its top album's cover when Plex has none), else the album's cover. */
const art = (k: TopKey, e: RecapEntry) => {
  if (k === 'artists' && e.artist_key) return `/api/history/art/${e.artist_key}${e.album_key ? `?or=${e.album_key}` : ''}`;
  return e.album_key ? `/api/history/art/${e.album_key}` : null;
};

function RecapBody({ r }: { r: Recap }) {
  const label = recapLabel(r.kind, r.first, r.last);
  const before = recapLabel(r.kind, r.before.first, r.before.last) + (r.before.so_far ? t('recap.soFar') : '');
  const span: RowsFilter = { status: 'play', start: r.start, end: r.end - 1 };
  const spanNum = historyNum(span);
  const beforeNum = historyNum({ status: 'play', start: r.before.start, end: r.before.end - 1 });
  const n = r.numbers;
  const entryHref = (k: TopKey, e: RecapEntry) => historyNum({ ...span, [FILTER[k]]: e.key, name: e.name ?? undefined });
  const was = (e: RecapEntry) => (e.before
    ? tf('recap.was', { plays: count(e.before.plays, 'play'), before, rank: fmt(e.before.rank) })
    : tf('recap.fresh', { before }));
  const ones = (['artists', 'albums', 'songs'] as TopKey[]).filter((k) => r.top[k].length > 0);
  return (
    <>
      <HeroSection pullUp={false} align="center" tone="highlight"
        eyebrow={<Px kind="label">{tf(r.running ? 'recap.eyebrowRunning' : 'recap.eyebrow', { period: label })}</Px>}
        title={<NumLink text={count(n.plays.now, 'play')} to={spanNum} of={t('px.of')} />}
        actions={<>
          <Button asChild variant="secondary" size="sm"><Link to={yearsHref(r.kind, r.prev_at)}>{t('recap.earlier')}</Link></Button>
          {n.plays.now > 0 && <Button asChild size="sm"><Link to={rowsHref(span)}>{t('recap.rows')}</Link></Button>}
          {r.next_at && <Button asChild variant="secondary" size="sm"><Link to={yearsHref(r.kind, r.next_at)}>{t('recap.later')}</Link></Button>}
        </>}>
        <NumLink text={hours(n.hours.now)} to={spanNum} />{' · '}<ChangeLink c={n.plays} before={before} to={beforeNum} />
      </HeroSection>

      {n.plays.now === 0 ? (
        <Section title={<Px kind="label">{label}</Px>}><Pad><p data-px="label">{tf('recap.empty', { period: label })}</p></Pad></Section>
      ) : (
        <>
          <Section title={t('recap.numberOnes')}>
            <MediaGrid size="lg">
              {ones.map((k) => {
                const e = r.top[k][0];
                return (
                  <MediaCard key={k} to={entryHref(k, e)} name={e.name ?? t('recap.unknown')} imageUrl={art(k, e)} aspect="square"
                    badge={<Badge tone="accent">{t(`recap.one.${k}` as StringKey)}</Badge>}
                    sub={e.sub ?? undefined} meta={`${count(e.plays, 'play')} · ${was(e)}`} />
                );
              })}
            </MediaGrid>
          </Section>

          {/* PX (TX5): the hours, artists, albums, songs, new artists and days are over the period's plays: each opens the
              plays' number page (its facets and periods list them); a change is inside its tile's link. */}
          <Section title={<Px kind="label">{tf('recap.numbers', { before })}</Px>}>
            <StatGrid>
              <StatTile label={t('recap.stat.hours')} value={hours(n.hours.now)} accent="accent" sub={changeText(n.hours, before)} to={spanNum} />
              <StatTile label={t('recap.stat.artists')} value={fmt(n.artists.now)} sub={changeText(n.artists, before)} to={spanNum} />
              <StatTile label={t('recap.stat.albums')} value={fmt(n.albums.now)} sub={changeText(n.albums, before)} to={spanNum} />
              <StatTile label={t('recap.stat.songs')} value={fmt(n.songs.now)} sub={changeText(n.songs, before)} to={spanNum} />
              <StatTile label={t('recap.stat.new')} value={fmt(n.new_artists.now)} accent="highlight" sub={changeText(n.new_artists, before)} to={spanNum} />
              {r.kind !== 'day' && (
                <StatTile label={t('recap.stat.days')} value={fmt(n.days_played.now)} accent="support" sub={changeText(n.days_played, before)} to={spanNum} />
              )}
            </StatGrid>
          </Section>

          {(['artists', 'albums', 'songs'] as TopKey[]).map((k) => r.top[k].length > 0 && (
            <Section key={k} title={t(`recap.top.${k}` as StringKey)}>
              <Group label={t(`recap.top.${k}` as StringKey)}>
                <MediaGrid size="sm" columns={5}>
                  {r.top[k].map((e) => (
                    <MediaCard key={e.key} to={entryHref(k, e)} name={e.name ?? t('recap.unknown')} imageUrl={art(k, e)} aspect="square"
                      badge={<Badge tone={e.rank === 1 ? 'accent' : 'muted'}>{fmt(e.rank)}</Badge>}
                      sub={e.sub ?? undefined} meta={`${count(e.plays, 'play')} · ${was(e)}`} />
                  ))}
                </MediaGrid>
              </Group>
            </Section>
          ))}

          <Section title={<Px kind="label">{tf(`recap.parts.${r.kind}` as StringKey, { before })}</Px>}>
            <Pad>
              {/* PX (TX5): jimbo-ui's TrendChart takes no links (noted for jimbo-ui): its points are its axis; the period's
                  plays above and the parts' own pages carry the numbers. */}
              <div data-px="axis"><TrendChart title={tf(`recap.parts.${r.kind}` as StringKey, { before })} format={(v) => fmt(v)}
                labels={r.parts.map((p) => p.label)}
                series={[{ label, values: r.parts.map((p) => p.plays) }, { label: before, values: r.parts.map((p) => p.before) }]} /></div>
              {r.peak && <Note><Parts k="recap.peak" vars={{ part: <Px kind="axis">{r.peak.label}</Px>, plays: <NumLink text={count(r.peak.plays, 'play')} to={spanNum} /> }} /></Note>}
            </Pad>
          </Section>

          <Section title={t('recap.more')} flush>
            <List bare>
              <KeyValue label={t('recap.newNames')} hint={n.new_artists.now > r.new_artist_names.length ? <NumLink text={tf('recap.andMore', { n: fmt(n.new_artists.now - r.new_artist_names.length) })} to={spanNum} /> : undefined}>
                {r.new_artist_names.length ? r.new_artist_names.join(', ') : t('recap.noneNew')}
              </KeyValue>
              <KeyValue label={t('recap.sources')}>
                <BySource by={Object.fromEntries(r.sources.map((s) => [s.source, s.plays]))} filter={span} />
              </KeyValue>
            </List>
          </Section>
        </>
      )}
      <Pad><Note><Px kind="rule">{tf('recap.rule', { tz: r.timezone })}</Px></Note></Pad>
    </>
  );
}

function YearsBody({ d }: { d: Daily }) {
  const peak = d.years.reduce((a, y) => (y.plays > (a?.plays ?? -1) ? y : a), d.years[0]);
  const h = d.highlights;
  const latest = [...d.years].reverse();
  return (
    <>
      <Section title={t('years.list')} flush>
        <Pad>
          {/* PX (TX5): the years, plays and hours are all plays' number page (its periods are the years). */}
          <p className="text-15">
            <Parts k="years.summary" vars={{
              n: <NumLink text={fmt(d.years.length)} to={historyNum({ status: 'play' })} />,
              plays: <NumLink text={count(d.plays, 'play')} to={historyNum({ status: 'play' })} of={t('px.of')} />,
              hours: <NumLink text={hours(d.hours)} to={historyNum({ status: 'play' })} />,
              peak: peak ? <Parts k="years.peak" vars={{
                year: <Link className="link-action" to={wrappedHref(String(peak.year))}>{peak.year}</Link>,
                plays: <RowsLink n={peak.plays} unit="play" filter={{ status: 'play', year: peak.year }} />,
              }} /> : '',
            }} />
          </p>
          <div data-px="axis"><BarChart title={t('years.list')} format={(n) => fmt(n)} direction="vertical"
            items={d.years.map((y) => ({ id: String(y.year), label: String(y.year), value: y.plays, to: yearsHref('year', `${y.year}-01-01`) }))} /></div>
        </Pad>
        <Rows label={t('years.list')}>
          {latest.map((y) => (
            <Line key={y.year}
              label={<span className="flex gap-3"><Link className="link-action" to={yearsHref('year', `${y.year}-01-01`)}>{String(y.year)}</Link><Link className="link-action" to={wrappedHref(String(y.year))}>{t('years.wrapped')}<span className="sr-only">{`, ${y.year}`}</span></Link></span>}
              hint={<><NumLink text={hours(y.hours)} to={historyNum({ status: 'play', year: y.year })} />{' · '}<BySource by={y.by_source} filter={{ status: 'play', year: y.year }} /></>}>
              <RowsLink n={y.plays} unit="play" filter={{ status: 'play', year: y.year }} />
            </Line>
          ))}
        </Rows>
        <Pad><Note><Px kind="rule">{tf('years.rule', { tz: d.timezone })}</Px></Note></Pad>
      </Section>

      <Section title={<Px kind="date">{tf('years.otd', { date: dayLabel(d.today).replace(/ \d{4}$/, '') })}</Px>} flush>
        <OnThisDayList days={d.on_this_day} today={d.today} />
        <Pad><Note>{t('years.otd.rule')}</Note></Pad>
      </Section>

      {h && (
        <Section title={t('years.highlights')} flush>
          <Group label={t('years.highlights')}>
            <List bare>
              <KeyValue label={t('years.streak')}
                hint={h.streak.best_ended ? <Parts k="years.streak.best" vars={{ n: <Px kind="time">{count(h.streak.best, 'day')}</Px>, date: <DayLink day={h.streak.best_ended} /> }} /> : undefined}>
                {/* PX (TX5): a streak is a run's length. */}
                <Px kind="time">{count(h.streak.current, 'day')}</Px>
              </KeyValue>
              <KeyValue label={t('years.busiest')} hint={<Link className="link-action" to={wrappedHref(h.busiest_day.date)}>{dayLabel(h.busiest_day.date)}</Link>}>
                <RowsLink n={h.busiest_day.plays} unit="play" filter={{ status: 'play', period: h.busiest_day.date }} />
              </KeyValue>
              {/* PX (TX5): the average day and the share of days played are over every play: its number page, by period. */}
              <KeyValue label={t('years.average')} hint={<NumLink text={tf('years.daysPlayed', { pct: fmt(h.days_played_pct) })} to={historyNum({ status: 'play' })} />}>
                <NumLink text={`${fmt(h.average_day)} ${t('unit.perDay')}`} to={historyNum({ status: 'play' })} />
              </KeyValue>
              <KeyValue label={t('years.artistsHeard')}><NumLink text={count(h.artists_heard, 'artist')} to={topHref({})} /></KeyValue>
              {h.first_play && (
                <KeyValue label={t('years.first')} hint={[h.first_play.artist, h.first_play.title].filter(Boolean).join(' · ') || undefined}>
                  <Link className="link-action" to={wrappedHref(h.first_play.date)}>{dayLabel(h.first_play.date)}</Link>
                </KeyValue>
              )}
            </List>
          </Group>
          <Pad><Note><Px kind="rule">{t('years.highlights.rule')}</Px></Note></Pad>
        </Section>
      )}

      <CacheNote cache={d.cache} />
    </>
  );
}

/** Today's date in earlier years: plays that day and its top songs, each day opening its Wrapped. */
export function OnThisDayList({ days, today }: { days: OnThisDay[]; today: string }) {
  if (days.length === 0) return <Pad><p>{t('years.otd.none')}</p></Pad>;
  const md = today.slice(4);
  return (
    <Rows label={t('years.otd.list')}>
      {days.map((y) => {
        const day = `${y.year}${md}`;
        return (
          <Line key={y.year} label={<Link className="link-action" to={wrappedHref(day)}>{dayLabel(day)}</Link>}
            hint={y.top.map((s, i): ReactNode => <span key={i}>{i > 0 && '; '}{`${[s.artist, s.title].filter(Boolean).join(' · ')} (`}<RowsLink n={s.plays} unit="play" filter={{ status: 'play', period: day }} />)</span>)}>
            <RowsLink n={y.plays} unit="play" filter={{ status: 'play', period: day }} />
          </Line>
        );
      })}
    </Rows>
  );
}
