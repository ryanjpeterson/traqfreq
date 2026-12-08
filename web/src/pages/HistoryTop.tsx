import { Link, useNavigate } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { List, Page, Pager, PillTabs, SectionMark } from '@/components/ui/kit';
import { TrackRow } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { MODULE_SECTION, badge } from '@/app/modules';
import { count, fmt, rowsHref, type RowsFilter } from '@/app/history';
import { historyNum } from '@/app/numbers';
import {
  TOP_KINDS, TOP_PERIODS, TOP_SORTS, periodFilter, periodName, topHref, wrappedHref,
  type TopKind, type TopPage, type TopSort,
} from '@/app/periods';
import { Failed } from './HistoryWrapped';
import { CacheNote } from './History';
import { Group, Note, Waiting } from './blocks';

const PERIOD = /^(all|30d|12m|\d{4}(-\d{2})?)$/;

/** Top (T8): artists, songs or albums for a period (all, 30 days, 12 months, a year, a month), by plays or minutes.
 *  On jimbo-ui from T31e: the choices are PillTabs (the URL holds them), the ranks numbered rows opening their rows. */
export function HistoryTop({ query }: { query: string }) {
  const q = new URLSearchParams(query);
  const period = PERIOD.test(q.get('period') ?? '') ? q.get('period')! : 'all';
  const kind = (TOP_KINDS as string[]).includes(q.get('kind') ?? '') ? (q.get('kind') as TopKind) : 'artists';
  const sort = (TOP_SORTS as string[]).includes(q.get('sort') ?? '') ? (q.get('sort') as TopSort) : 'plays';
  const page = Math.max(1, Number(q.get('page')) || 1);
  const url = `/api/history/top?period=${period}&kind=${kind}&sort=${sort}&page=${page}`;
  const load = useGet<TopPage>(url);
  const navigate = useNavigate();
  const year = String(new Date().getFullYear());
  const periods = [...TOP_PERIODS, year, String(Number(year) - 1)];
  if (!periods.includes(period)) periods.push(period);
  return (
    <Page>
      <ModuleHead module="H" screen={tf('top.title', { kind: t(`top.kind.${kind}` as StringKey), period: periodName(period) })} back />
      <nav aria-label={t('top.periods')}>
        <PillTabs<string> value={period} onChange={(p) => navigate(topHref({ period: p, kind, sort }))}
          options={periods.map((p) => ({ value: p, label: periodName(p) }))} />
      </nav>
      <nav aria-label={t('top.kinds')}>
        <PillTabs<TopKind> value={kind} onChange={(k) => navigate(topHref({ period, kind: k, sort }))}
          options={TOP_KINDS.map((k) => ({ value: k, label: t(`top.kind.${k}` as StringKey) }))} />
      </nav>
      <nav aria-label={t('top.sorts')}>
        <PillTabs<TopSort> value={sort} onChange={(s) => navigate(topHref({ period, kind, sort: s }))}
          options={TOP_SORTS.map((s) => ({ value: s, label: t(`top.sort.${s}` as StringKey) }))} />
      </nav>
      {load.state === 'loading' && <Waiting text={t('history.loading')} />}
      {load.state === 'failed' && <Failed />}
      {load.state === 'ok' && <TopBody p={load.data} />}
    </Page>
  );
}

function TopBody({ p }: { p: TopPage }) {
  const navigate = useNavigate();
  const base: RowsFilter = { status: 'play', ...periodFilter(p.period, p.start, p.end) };
  const keyOf: Record<TopKind, 'artist' | 'song' | 'album'> = { artists: 'artist', songs: 'song', albums: 'album' };
  const unit = p.kind === 'artists' ? 'artist' : p.kind === 'songs' ? 'song' : 'album';
  const wrapped = /^\d{4}(-\d{2})?$/.test(p.period) ? wrappedHref(p.period) : null;
  return (
    <>
      <div className="space-y-1">
        <p className="text-15">
          {tf('top.summary', { n: count(p.total, unit), plays: count(p.plays, 'play'), a: fmt(p.items[0]?.rank ?? 0), b: fmt(p.items.at(-1)?.rank ?? 0) })}
        </p>
        <Note>{p.sort === 'minutes' ? t('top.byMinutes') : t('top.byPlays')}</Note>
      </div>
      {p.items.length === 0 ? <p>{t('top.none')}</p> : (
        <Group label={t(`top.kind.${p.kind}` as StringKey)}>
          <List>
            {p.items.map((it) => (
              <TrackRow key={it.key} position={it.rank} title={it.name ?? t('rows.untitled')}
                mark={<SectionMark section={MODULE_SECTION.H} code={badge('H')} size="sm" />}
                to={historyNum({ ...base, [keyOf[p.kind]]: it.key, name: it.name ?? undefined })}
                subtitle={[it.sub, tf('unit.min', { n: fmt(it.minutes) }), !it.in_library && t('top.notInLibrary')].filter(Boolean).join(' · ')}
                facts={count(it.plays, 'play')} />
            ))}
          </List>
        </Group>
      )}
      <Pager page={p.page} totalPages={p.pages} total={p.total} pageSize={p.per}
        onPage={(n) => navigate(topHref({ period: p.period, kind: p.kind, sort: p.sort, page: n }))} />
      {wrapped && <div><Button asChild variant="secondary" size="sm"><Link to={wrapped}>{tf('top.wrapped', { period: periodName(p.period) })}</Link></Button></div>}
      <Note>{[tf('top.rule', { tz: p.timezone }), tf('wrapped.notInP1', { what: Object.values(p.not_in_p1).join('; ') })].join(' ')}</Note>
      <CacheNote cache={p.cache} />
    </>
  );
}
