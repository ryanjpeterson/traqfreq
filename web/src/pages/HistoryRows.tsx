import { useNavigate } from 'react-router-dom';
import { Page, Pager } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { trackHref } from '@/app/entities';
import {
  count, dayLabel, duration, fmt, localTime, monthLabel, rowsHref, sourceName,
  type ListenRow, type ListenStatus, type Listens, type RowsFilter,
} from '@/app/history';
import { rowsToNumber } from '@/app/numbers';
import { Note, Onward, Problem, Waiting } from './blocks';
import { NumLink, Px } from '@/components/NumLink';
import { Parts } from './History';
import { TrackItems, thumbWhy, trackArt, useTrackLayout } from './TrackItems';

type Props = { query: string };

const STATUSES: ListenStatus[] = ['play', 'too_short', 'repeat', 'duplicate', 'covered', 'any'];

/** The filters in /history/listens?…, kept to the ones the API knows. */
export function parseFilter(query: string): RowsFilter {
  const q = new URLSearchParams(query);
  const s = q.get('status') as ListenStatus | null;
  const num = (k: string) => (q.get(k) && /^\d+$/.test(q.get(k)!) ? Number(q.get(k)) : undefined);
  const m = q.get('matched');
  return {
    status: s && STATUSES.includes(s) ? s : 'play',
    source: q.get('source') || undefined,
    year: num('year'),
    period: q.get('period') || undefined,
    artist: q.get('artist') || undefined,
    artist_tag: q.get('artist_tag') || undefined,
    matched: m === 'true' ? true : m === 'false' ? false : undefined,
    offset: num('offset'),
    of: q.get('of') || undefined,
    gap: (q.get('gap') && /^(\d+-\d+|none)$/.test(q.get('gap')!) ? q.get('gap')! : undefined),
    start: num('start'),
    end: num('end'),
    song: q.get('song') || undefined,
    album: q.get('album') || undefined,
    hour: num('hour'),
    weekday: num('weekday'),
    import: num('import'),
    tag: q.get('tag') || undefined,
    name: ((q.get('artist') || q.get('artist_tag') || q.get('song') || q.get('album')) && q.get('name')) || undefined,
  };
}

/** "61-120" → "1 min 1 s to 2 min". */
function gapLabel(gap: string): string {
  const [a, b] = gap.split('-').map(Number);
  return tf('rows.title.span', { a: duration(a), b: duration(b) });
}

/** A span's ends (UTC epoch seconds) as UTC times; the rows show local times. */
const spanTime = (sec: number) => `${new Date(sec * 1000).toISOString().slice(0, 19).replace('T', ' ')} UTC`;

function periodLabel(p: string): string {
  return p.length === 10 ? dayLabel(p) : p.length === 7 ? monthLabel(p) : p;
}

/** Why a listen isn't a play (T7's counted once), for the repeat, duplicate and too-short lists only: how long it
 *  played, what it repeats or duplicates and how far apart. A play needs no why: its row shows its time. */
function notPlayWhy(r: ListenRow, tz: string): string {
  const parts: string[] = [sourceName(r.source)];
  if (r.ms_played != null) {
    const s = Math.round(r.ms_played / 1000);
    parts.push(tf('rows.why.played', { min: Math.floor(s / 60), s: s % 60 }));
  } else {
    parts.push(t('rows.why.noLength'));
  }
  if (r.dup_of === 'covered') parts.push(t('rows.why.covered'));
  else if (r.dup_of && r.dup_of === r.source) parts.push(t('rows.why.repeat'));
  else if (r.dup_of) parts.push(tf('rows.why.dupOf', { source: sourceName(r.dup_of) }));
  if (r.of === null) parts.push(t('rows.why.ofNone'));
  else if (r.of) {
    const vars = {
      source: sourceName(r.of.source), at: r.of.started_at ? `${localTime(r.of.started_at, tz)} ${tz}` : '',
      gap: duration(r.of.gap_s), w: duration(r.of.window_s),
    };
    parts.push(tf(r.dup_of === r.source ? 'rows.why.ofRepeat' : 'rows.why.ofDuplicate', vars));
    if (!r.of.play) parts.push(t('rows.why.ofNotPlay'));
  }
  return parts.join(' · ');
}

/** The listens behind a HISTORY number, newest first, 50 a page, with the rule that selected them (W3, F7).
 *  On jimbo-ui from T31e. */
export function HistoryRows({ query }: Props) {
  const f = parseFilter(query);
  const api = `/api/history/listens${rowsHref({ ...f, name: undefined }).replace(/^[^?]*/, '')}`;
  const load = useGet<Listens>(api);
  const title = [
    t(`rows.title.${f.status}` as StringKey),
    f.source && sourceName(f.source),
    f.year != null && String(f.year),
    f.period && periodLabel(f.period),
    f.name,
    f.hour != null && tf('rows.title.hour', { h: String(f.hour).padStart(2, '0') }),
    f.weekday != null && t(`wrapped.weekday.${f.weekday}` as StringKey),
    f.import != null && tf('px.param.import', { n: String(f.import) }),
    f.tag && tf('px.param.tag', { t: f.tag }),
    f.matched === true && t('rows.matchedYes'),
    f.matched === false && t('rows.matchedNo'),
    f.of && f.of !== f.source && tf('history.sources.dupOf', { source: sourceName(f.of) }),
    f.gap && (f.gap === 'none' ? t('rows.title.noGap') : tf('rows.title.gap', { gap: gapLabel(f.gap) })),
    f.start != null && f.end != null && tf('rows.title.span', { a: spanTime(f.start), b: spanTime(f.end) }),
  ].filter(Boolean).join(' · ');
  return (
    <Page>
      <ModuleHead module="H" screen={title} back />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Problem title={t('history.failed')} body={t('rows.failed')} />}
      {load.state === 'ok' && <RowsBody l={load.data} f={f} />}
    </Page>
  );
}

function RowsBody({ l, f }: { l: Listens; f: RowsFilter }) {
  const navigate = useNavigate();
  const [layout, layoutSwitch] = useTrackLayout('history-listens');
  const a = l.total ? l.offset + 1 : 0;
  const b = l.offset + l.rows.length;
  const about = rowsToNumber(rowsHref({ ...f, offset: undefined }));
  return (
    <>
      {about && <div className="controls"><Onward to={about} label={t('px.about')} /></div>}
      <div className="space-y-1">
        <div className="flex flex-wrap items-center justify-between gap-2">
          {/* PX (TX5): the total opens its number page; the rows shown are the pager's. */}
          <p className="text-15"><Parts k="rows.total" vars={{ n: <NumLink text={count(l.total, 'listen')} to={about} />, a: <Px kind="pager">{fmt(a)}</Px>, b: <Px kind="pager">{fmt(b)}</Px> }} /></p>
          {l.rows.length > 0 && layoutSwitch}
        </div>
        <Note><Px kind="rule">{`${t('rows.rule')}: ${l.rule}${l.params.length ? ` [${l.params.join(', ')}]` : ''}`}</Px></Note>
      </div>
      {l.rows.length === 0 ? <p>{t('rows.none')}</p> : (
        <TrackItems layout={layout} items={l.rows.map((r: ListenRow, i) => ({
          key: r.id, position: l.offset + i + 1, title: r.title || t('rows.untitled'),
          subtitle: [r.artist || t('rows.unknown'), r.album].filter(Boolean).join(' · '),
          facts: r.started_at ? localTime(r.started_at, l.timezone) : t('rows.noTime'),
          imageUrl: trackArt(r.rating_key), to: r.rating_key != null ? trackHref(r.rating_key) : undefined,
          tileTo: rowsHref({ ...f, matched: false, offset: undefined }),
          ...(f.status && f.status !== 'play' && f.status !== 'any'
            ? { detail: notPlayWhy(r, l.timezone), ...thumbWhy } : {}),
        }))} />
      )}
      <Pager page={Math.floor(l.offset / l.limit) + 1} totalPages={Math.ceil(l.total / l.limit)} total={l.total} pageSize={l.limit}
        onPage={(p) => navigate(rowsHref({ ...f, offset: (p - 1) * l.limit }))} />
    </>
  );
}
