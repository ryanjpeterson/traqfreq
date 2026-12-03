import { useNavigate } from 'react-router-dom';
import { List, Page, Pager, SectionMark } from '@/components/ui/kit';
import { TrackRow } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { MODULE_SECTION, badge } from '@/app/modules';
import {
  count, dayLabel, duration, fmt, localTime, monthLabel, rowsHref, sourceName,
  type ListenRow, type ListenStatus, type Listens, type RowsFilter,
} from '@/app/history';
import { Note, Problem, Waiting } from './blocks';

type Props = { query: string };

const STATUSES: ListenStatus[] = ['play', 'too_short', 'repeat', 'duplicate'];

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

/** Why a listen is (or isn't) a play, in one line (B3's "why it's here", for rows behind a number). */
function why(r: ListenRow, tz: string): string {
  const parts = [sourceName(r.source)];
  if (r.started_at) parts.push(`${localTime(r.started_at, tz)} ${tz}`);
  if (r.ms_played != null) {
    const s = Math.round(r.ms_played / 1000);
    parts.push(tf('rows.why.played', { min: Math.floor(s / 60), s: s % 60 }));
  } else {
    parts.push(t('rows.why.noLength'));
  }
  parts.push(r.rating_key != null ? tf('rows.why.track', { rk: r.rating_key }) : t('rows.why.noTrack'));
  if (r.dup_of && r.dup_of === r.source) parts.push(t('rows.why.repeat'));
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
  const a = l.total ? l.offset + 1 : 0;
  const b = l.offset + l.rows.length;
  return (
    <>
      <div className="space-y-1">
        <p className="text-15">{tf('rows.total', { n: count(l.total, 'listen'), a: fmt(a), b: fmt(b) })}</p>
        <Note>{`${t('rows.rule')}: ${l.rule}${l.params.length ? ` [${l.params.join(', ')}]` : ''}`}</Note>
      </div>
      {l.rows.length === 0 ? <p>{t('rows.none')}</p> : (
        <List>
          {l.rows.map((r, i) => (
            <TrackRow key={r.id} position={l.offset + i + 1}
              mark={<SectionMark section={MODULE_SECTION.H} code={badge('H')} size="sm" />}
              title={r.title || t('rows.untitled')}
              subtitle={[r.artist || t('rows.unknown'), r.album].filter(Boolean).join(' · ')}
              detail={why(r, l.timezone)} showLabel={t('kit.why.show')} hideLabel={t('kit.why.hide')} />
          ))}
        </List>
      )}
      <Pager page={Math.floor(l.offset / l.limit) + 1} totalPages={Math.ceil(l.total / l.limit)} total={l.total} pageSize={l.limit}
        onPage={(p) => navigate(rowsHref({ ...f, offset: (p - 1) * l.limit }))} />
    </>
  );
}
