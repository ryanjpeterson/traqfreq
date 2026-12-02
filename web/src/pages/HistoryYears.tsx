import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { BarChart, List, Page, Section } from '@/components/ui/kit';
import { KeyValue } from '@/components/jimbo-pending/KeyValue';
import { ModuleHead } from '@/components/ModuleHead';
import { t, tf } from '@/copy/t';
import { useGet } from '@/app/api';
import { count, dayLabel, fmt, rowsHref, sourceName } from '@/app/history';
import { topHref, wrappedHref, type Daily, type OnThisDay } from '@/app/periods';
import { Failed, hours } from './HistoryWrapped';
import { CacheNote, RowsLink } from './History';
import { Group, Line, Note, Pad, Rows, Waiting } from './blocks';

/** Years (T8): every year's plays and hours, on this day in earlier years, and the overview's highlights.
 *  On jimbo-ui from T31e. */
export function HistoryYears() {
  const load = useGet<Daily>('/api/history/years');
  return (
    <Page>
      <ModuleHead module="H" screen={t('years.title')} back
        actions={<Button asChild variant="secondary" size="sm"><Link to={topHref({})}>{t('years.top')}</Link></Button>} />
      {load.state === 'loading' && <Waiting text={t('history.loading')} />}
      {load.state === 'failed' && <Failed />}
      {load.state === 'ok' && <YearsBody d={load.data} />}
    </Page>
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
          <p className="text-15">
            {tf('years.summary', {
              n: fmt(d.years.length), plays: count(d.plays, 'play'), hours: hours(d.hours),
              peak: peak ? tf('years.peak', { year: peak.year, plays: count(peak.plays, 'play') }) : '',
            })}
          </p>
          <BarChart title={t('years.list')} format={(n) => fmt(n)}
            items={latest.map((y) => ({ id: String(y.year), label: String(y.year), value: y.plays, to: y.plays ? rowsHref({ status: 'play', year: y.year }) : undefined }))} />
        </Pad>
        <Rows label={t('years.list')}>
          {latest.map((y) => (
            <Line key={y.year}
              label={<Link className="link-action" to={wrappedHref(String(y.year))}>{String(y.year)}<span className="sr-only">{`, ${t('years.wrapped')}`}</span></Link>}
              hint={[hours(y.hours), Object.entries(y.by_source).map(([s, n]) => `${sourceName(s)} ${fmt(n)}`).join(' · ')].join(' · ')}>
              <RowsLink n={y.plays} unit="play" filter={{ status: 'play', year: y.year }} />
            </Line>
          ))}
        </Rows>
        <Pad><Note>{tf('years.rule', { tz: d.timezone })}</Note></Pad>
      </Section>

      <Section title={tf('years.otd', { date: dayLabel(d.today).replace(/ \d{4}$/, '') })} flush>
        <OnThisDayList days={d.on_this_day} today={d.today} />
        <Pad><Note>{t('years.otd.rule')}</Note></Pad>
      </Section>

      {h && (
        <Section title={t('years.highlights')} flush>
          <Group label={t('years.highlights')}>
            <List bare>
              <KeyValue label={t('years.streak')}
                hint={h.streak.best_ended ? tf('years.streak.best', { n: count(h.streak.best, 'day'), date: dayLabel(h.streak.best_ended) }) : undefined}>
                {count(h.streak.current, 'day')}
              </KeyValue>
              <KeyValue label={t('years.busiest')} hint={<Link className="link-action" to={wrappedHref(h.busiest_day.date)}>{dayLabel(h.busiest_day.date)}</Link>}>
                <RowsLink n={h.busiest_day.plays} unit="play" filter={{ status: 'play', period: h.busiest_day.date }} />
              </KeyValue>
              <KeyValue label={t('years.average')} hint={tf('years.daysPlayed', { pct: fmt(h.days_played_pct) })}>
                {`${fmt(h.average_day)} ${t('unit.perDay')}`}
              </KeyValue>
              <KeyValue label={t('years.artistsHeard')}>{count(h.artists_heard, 'artist')}</KeyValue>
              {h.first_play && (
                <KeyValue label={t('years.first')} hint={[h.first_play.artist, h.first_play.title].filter(Boolean).join(' · ') || undefined}>
                  <Link className="link-action" to={wrappedHref(h.first_play.date)}>{dayLabel(h.first_play.date)}</Link>
                </KeyValue>
              )}
            </List>
          </Group>
          <Pad><Note>{t('years.highlights.rule')}</Note></Pad>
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
            hint={y.top.map((s) => `${[s.artist, s.title].filter(Boolean).join(' · ')} (${count(s.plays, 'play')})`).join('; ')}>
            <RowsLink n={y.plays} unit="play" filter={{ status: 'play', period: day }} />
          </Line>
        );
      })}
    </Rows>
  );
}
