import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Columns, List, Page, Section, StatGrid, StatTile } from '@/components/ui/kit';
import { Heatmap } from '@/components/ui/kit';
import { KeyValue } from '@/components/ui/kit';
import { RankedList } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { NumLink } from '@/components/NumLink';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { formatUtc } from '@/app/time';
import { HISTORY_COUNTED, HISTORY_IMPORTS, HISTORY_YEARS } from '@/app/route';
import { topHref, wrappedHref, type Compare } from '@/app/periods';
import { historyNum } from '@/app/numbers';
import {
  NOT_PLAYS, count, dayLabel, fmt, monthLabel, rowsHref, sourceName,
  type Heatmap as HeatData, type Overview, type RowsFilter, type SourceRow,
} from '@/app/history';
import { SetupEmpty } from './SetupEmpty';
import { GateCard } from './gates';
import { Group, Line, Note, Pad, Problem, Rows, Waiting } from './blocks';

type Unit = Parameters<typeof count>[1];

/** A number that opens its own page (F1, W3, PX): "1,234 plays", a link to /history/n/<metric> with its filters, which
 *  shows its rows and how it's counted. A zero opens it too: its page says why there's nothing. */
export function RowsLink({ n, unit, filter }: { n: number; unit: Unit; filter: RowsFilter }) {
  return <NumLink text={count(n, unit)} to={historyNum(filter)} of={t('px.of')} />;
}

/** The cache line under a HISTORY page (W3: where the numbers come from). */
export function CacheNote({ cache }: { cache?: { built_at: number; seconds: number } }) {
  if (!cache) return null;
  return <Note>{tf('history.cache', { at: formatUtc(new Date(cache.built_at * 1000).toISOString()), s: cache.seconds })}</Note>;
}

/** HISTORY's overview, read-only: plays, every listen counted once, a year of days, top artists, sources, years.
 *  On jimbo-ui from T31e. */
export function History() {
  const load = useGet<Overview>('/api/history/overview');
  return (
    <Page>
      <ModuleHead module="H" screen={t('history.sub')}
        actions={<Button asChild variant="secondary" size="sm"><Link to={HISTORY_IMPORTS}>{t('imports.open')}</Link></Button>} />
      {load.state === 'loading' && <Waiting text={t('history.loading')} />}
      {/* A 404 means jimbo-dj's database has no listens table: an empty state pointing to SETUP (D1). */}
      {load.state === 'failed' && (load.status === 404
        ? <SetupEmpty body={t('empty.H')} />
        : <Problem title={t('history.failed')} body={t('history.failedBody')} />)}
      {load.state === 'ok' && <OverviewBody o={load.data} />}
    </Page>
  );
}

function OverviewBody({ o }: { o: Overview }) {
  const gate = useGet<Compare>('/api/history/compare');
  const thisYear = String(new Date().getFullYear());
  const [heatYear, setHeatYear] = useState<number | null>(null);
  const heatRef = useRef<HTMLDivElement>(null);
  const jd = o.jimbodj;
  const compare = jd == null ? t('history.unstored') : jd.matches ? t('history.same') : tf('history.differs', { n: fmt(jd.plays) });
  const plays = rowsHref({ status: 'play' });
  const playsNum = historyNum({ status: 'play' });
  return (
    <>
      <Section plain title={t('history.head')}
        action={<Button asChild variant="secondary" size="sm"><Link to={plays}>{t('history.plays.show')}</Link></Button>}>
        <div className="space-y-3">
          <StatGrid>
            <StatTile label={t('history.plays')} value={o.plays} accent="accent" to={playsNum} />
            <StatTile label={t('history.once.listens')} value={o.listens} to={historyNum({ status: 'any' })} />
            <StatTile label={t('years.artistsHeard')} value={o.artists_heard} accent="support" to={o.artists_heard ? topHref({}) : undefined} />
          </StatGrid>
          <div className="space-y-1">
            <Note>{`${t('history.plays')} · ${t('history.plays.rule')} ${compare}`}</Note>
            <Note>{`${t('history.once.listens')} · ${t('history.once.listens.rule')}`}</Note>
            <Note>{`${t('years.artistsHeard')} · ${tf('history.top.rule', { n: fmt(o.artists_heard) })}`}</Note>
          </div>
        </div>
      </Section>

      <Columns>
        <Section title={t('history.once')} flush>
          <Group label={t('history.once')}>
            <List bare>
              <KeyValue label={t('history.once.listens')} hint={t('history.once.listens.rule')}>
                <RowsLink n={o.listens} unit="listen" filter={{ status: 'any' }} />
              </KeyValue>
              {(['play', ...NOT_PLAYS] as const).filter((k) => k !== 'covered' || (o.not_plays.covered ?? 0) > 0).map((k) => (
                <KeyValue key={k} label={t(`history.once.${k}` as StringKey)} hint={t(`history.once.${k}.rule` as StringKey)}>
                  <RowsLink n={k === 'play' ? o.plays : o.not_plays[k]} unit="listen" filter={{ status: k }} />
                </KeyValue>
              ))}
            </List>
          </Group>
          <Pad>
            <Button asChild variant="secondary" size="sm"><Link to={HISTORY_COUNTED}>{t('history.once.why')}</Link></Button>
            {o.adds_up ? <Note>{t('history.addsUp')}</Note> : (
              <div className="space-y-1">
                <StatusBadge state="needs" label={t('history.addsUpNot')} />
                <p>{t('history.addsUpNotBody')}</p>
              </div>
            )}
          </Pad>
        </Section>

        <Section title={t('history.matched')} flush>
          <Pad>
            <p className="h-section">{tf('history.matched.value', { pct: o.matched.pct.toFixed(1) })}</p>
            <Note>{t('history.matched.rule')}</Note>
          </Pad>
          <Group label={t('history.matched')}>
            <List bare>
              <KeyValue label={t('history.matched')}>
                <RowsLink n={o.matched.plays} unit="play" filter={{ status: 'play', matched: true }} />
              </KeyValue>
              <KeyValue label={t('history.matched.unmatched')}>
                <RowsLink n={o.plays - o.matched.plays} unit="play" filter={{ status: 'play', matched: false }} />
              </KeyValue>
            </List>
          </Group>
          {o.songs.heard != null && (
            <Pad>
              <p>{tf('history.songs', { heard: fmt(o.songs.heard), matched: fmt(o.songs.matched ?? 0) })}</p>
              <Note>{t('history.songs.rule')}</Note>
            </Pad>
          )}
        </Section>
      </Columns>

      <Columns>
        <Section title={t('history.periods')}>
          <div className="space-y-3">
            <p>{t('history.periods.body')}</p>
            <div className="controls">
              <Button asChild variant="secondary" size="sm"><Link to={HISTORY_YEARS}>{t('history.periods.years')}</Link></Button>
              <Button asChild variant="secondary" size="sm"><Link to={wrappedHref(thisYear)}>{tf('history.periods.wrapped', { year: thisYear })}</Link></Button>
              <Button asChild variant="secondary" size="sm"><Link to={topHref({})}>{t('history.periods.top')}</Link></Button>
            </div>
          </div>
        </Section>
        <GateCard load={gate} />
      </Columns>

      <div ref={heatRef} tabIndex={-1} className="outline-hidden">
        <HeatSection year={heatYear} setYear={setHeatYear} years={o.years.map((y) => y.year)} />
      </div>

      <Section title={t('history.top')} flush>
        <Group label={t('history.top')}>
          <RankedList unit={t('unit.play.one')} items={o.top_artists.map((a) => ({
            id: a.key, name: a.name, count: a.plays, href: historyNum({ status: 'play', artist: a.key, name: a.name }),
          }))} />
        </Group>
        <Pad>
          <Note>
            {[tf('history.top.rule', { n: fmt(o.artists_heard) }),
              jd?.top_artists_match === true ? t('history.top.matches') : jd?.top_artists_match === false ? t('history.top.differs') : '']
              .filter(Boolean).join(' ')}
          </Note>
        </Pad>
      </Section>

      <Section plain title={t('history.sources')}>
        <div className="space-y-3">
          <Columns>
            {o.sources.map((s) => <SourceCard key={s.source} s={s} />)}
          </Columns>
          <Note>{t('history.sources.rule')}</Note>
        </div>
      </Section>

      <Section title={t('history.years')} flush>
        <Rows label={t('history.years')}>
          {[...o.years].reverse().map((y) => (
            <Line key={y.year} label={<Link to={wrappedHref(String(y.year))} className="link-action underline underline-offset-4">{y.year}</Link>}
              hint={Object.entries(y.by_source).map(([s, n]) => `${sourceName(s)} ${fmt(n)}`).join(' · ')}>
              <Button asChild variant="ghost" size="sm">
                <Link to={wrappedHref(String(y.year))}>{t('history.years.wrapped')}<span className="sr-only">{` ${y.year}`}</span></Link>
              </Button>
              <Button variant="ghost" size="sm" onClick={() => { setHeatYear(y.year); heatRef.current?.focus(); heatRef.current?.scrollIntoView?.(); }}>
                {t('history.years.days')}<span className="sr-only">{` ${y.year}`}</span>
              </Button>
              <RowsLink n={y.plays} unit="play" filter={{ status: 'play', year: y.year }} />
            </Line>
          ))}
        </Rows>
        <Pad><Note>{tf('history.years.rule', { tz: o.timezone })}</Note></Pad>
      </Section>

      <CacheNote cache={o.cache} />
    </>
  );
}

function SourceCard({ s }: { s: SourceRow }) {
  const dups = Object.entries(s.duplicate_of);
  return (
    <Section title={s.name} flush>
      {s.first && s.last && <Pad><Note>{tf('history.sources.span', { first: dayLabel(s.first.slice(0, 10)), last: dayLabel(s.last.slice(0, 10)) })}</Note></Pad>}
      <Group label={s.name}>
        <List bare>
          <KeyValue label={t('history.once.listens')}>
            <RowsLink n={s.listens} unit="listen" filter={{ status: 'any', source: s.source }} />
          </KeyValue>
          {(['play', 'too_short', 'repeat'] as const).map((k) => (
            <KeyValue key={k} label={t(`history.once.${k}` as StringKey)}>
              <RowsLink n={s[k]} unit="listen" filter={{ status: k, source: s.source }} />
            </KeyValue>
          ))}
          <KeyValue label={t('history.once.duplicate')}
            hint={dups.length > 0 ? dups.map(([of, n]) => `${tf('history.sources.dupOf', { source: sourceName(of) })} ${fmt(n)}`).join(' · ') : undefined}>
            <RowsLink n={s.duplicate} unit="listen" filter={{ status: 'duplicate', source: s.source }} />
          </KeyValue>
          {s.covered > 0 && (
            <KeyValue label={t('history.once.covered')} hint={t('history.once.covered.rule')}>
              <RowsLink n={s.covered} unit="listen" filter={{ status: 'covered', source: s.source }} />
            </KeyValue>
          )}
        </List>
      </Group>
    </Section>
  );
}

/** A heatmap level's range in words: "No plays", "1–3 plays a day", or "–" when no day has it. */
function levelLabel(lv: { level: number; min: number; max: number }): string {
  if (lv.level === 0) return t('history.heat.level0');
  if (lv.min > lv.max) return '–';
  return `${lv.min === lv.max ? fmt(lv.min) : `${fmt(lv.min)}–${fmt(lv.max)}`} ${t('unit.perDay')}`;
}

/** The year heatmap (F5): the kit's Heatmap with the server's levels and their legend, a screen-reader summary,
 *  year stepping, and its list view by month (L6). */
function HeatSection({ year, setYear, years }: { year: number | null; setYear: (y: number | null) => void; years: number[] }) {
  const url = year == null ? '/api/history/heatmap' : `/api/history/heatmap?year=${year}`;
  const load = useGet<HeatData>(url);
  const thisYear = new Date().getFullYear();
  const first = Math.min(...years, thisYear);
  return (
    <>
      <Section title={t('history.heat')}>
        <div className="space-y-3">
          <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
            <h3 className="h-section">{year == null ? t('history.heat.recent') : String(year)}</h3>
            <div className="controls">
              <Button variant="secondary" size="sm" disabled={(year ?? thisYear) - 1 < first} onClick={() => setYear(year == null ? thisYear - 1 : year - 1)}>
                {t('history.heat.earlier')}
              </Button>
              <Button variant="secondary" size="sm" disabled={year == null} onClick={() => setYear(year != null && year + 1 < thisYear ? year + 1 : null)}>
                {year != null && year + 1 < thisYear ? t('history.heat.later') : t('history.heat.toRecent')}
              </Button>
            </div>
          </div>
          {load.state === 'loading' && <Waiting text={t('history.loading')} />}
          {load.state === 'failed' && <StatusBadge state="needs" label={t('history.failed')} />}
          {load.state === 'ok' && <HeatBody h={load.data} />}
        </div>
      </Section>
      {load.state === 'ok' && <MonthList h={load.data} />}
    </>
  );
}

function HeatBody({ h }: { h: HeatData }) {
  const summary = h.first && h.last ? tf('history.heat.summary', {
    from: dayLabel(h.first), to: dayLabel(h.last), plays: fmt(h.plays), lit: fmt(h.days_played), days: fmt(h.days),
    busiest: h.busiest ? tf('history.heat.busiest', { date: dayLabel(h.busiest.date), n: fmt(h.busiest.plays) }) : t('history.heat.none'),
  }) : t('history.heat.none');
  // Levels 1-3 end at the server's three cut points (history.py _levels), so the shades match its levels.
  const cut = (i: number) => h.levels[i + 1]?.max ?? 0;
  const labels = h.levels.map(levelLabel);
  return (
    <>
      <p className="sr-only">{summary}</p>
      <Heatmap title={t('history.heat')} unit={t('unit.play.other')} trim={false}
        days={h.cells.map((c) => ({ date: c.date, value: c.plays }))}
        to={(date) => historyNum({ status: 'play', period: date })}
        steps={[cut(0), cut(1), cut(2)]}
        keyLabels={[labels[0] ?? '', labels[1] ?? '', labels[2] ?? '', labels[3] ?? '', labels[4] ?? '']} />
      <Note>
        {`${tf('history.heat.month', { plays: count(h.plays, 'play'), lit: fmt(h.days_played), days: fmt(h.days) })}. ${tf('history.heat.rule', { tz: h.timezone })}`}
      </Note>
    </>
  );
}

function MonthList({ h }: { h: HeatData }) {
  return (
    <Section title={t('history.heat.list')} flush>
      <Group label={t('history.heat.list')}>
        <List bare>
          {[...h.months].reverse().map((m) => (
            <KeyValue key={m.month} label={<Link to={wrappedHref(m.month)} className="link-action underline underline-offset-4">{monthLabel(m.month)}</Link>}
              hint={[tf('history.heat.month', { plays: count(m.plays, 'play'), lit: fmt(m.days_played), days: fmt(m.days) }),
                m.busiest && tf('history.heat.monthBusiest', { date: dayLabel(m.busiest.date), n: count(m.busiest.plays, 'play') })]
                .filter(Boolean).join(', ')}>
              <RowsLink n={m.plays} unit="play" filter={{ status: 'play', period: m.month }} />
            </KeyValue>
          ))}
        </List>
      </Group>
    </Section>
  );
}
