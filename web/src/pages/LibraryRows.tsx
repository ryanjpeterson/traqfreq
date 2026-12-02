import { Link, useNavigate } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { List, Page, Pager, PillTabs, SectionMark } from '@/components/ui/kit';
import { TrackRow as Row } from '@/components/jimbo-pending/TrackRow';
import { ModuleHead } from '@/components/ModuleHead';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { MODULE_SECTION, badge } from '@/app/modules';
import { albumHref, artistHref, trackHref } from '@/app/entities';
import { dayLabel, duration, fmt, sourceName } from '@/app/history';
import {
  SORTS, count, fmt1, parseTrackFilter, trackQuery, tracksHref, valueLabel,
  type TrackFilter, type TrackRow, type TrackSort, type Tracks,
} from '@/app/library';
import { Note, Problem, Waiting } from './blocks';

const yesNo = (v: boolean | undefined, yes: StringKey, no: StringKey) => (v === true ? t(yes) : v === false ? t(no) : false);

/** The heading for a filter: "Tracks · codec flac · played". */
export function filterTitle(f: TrackFilter): string {
  return [
    t(f.removed ? 'library.rows.removed' : 'library.rows.tracks'),
    f.codec != null && tf('library.rows.codec', { v: valueLabel(f.codec) }),
    f.container != null && tf('library.rows.container', { v: valueLabel(f.container) }),
    f.bitrate && tf('library.rows.bitrate', { v: f.bitrate }),
    yesNo(f.played, 'library.rows.played', 'library.rows.unplayed'),
    yesNo(f.heard, 'library.rows.heard', 'library.rows.unheard'),
    f.source && tf('library.rows.source', { s: sourceName(f.source) }),
    yesNo(f.rated, 'library.rows.rated', 'library.rows.unrated'),
    yesNo(f.sonic, 'library.rows.sonic', 'library.rows.noSonic'),
    f.analysis && t(`library.rows.analysis.${f.analysis}` as StringKey),
    yesNo(f.mapped, 'library.rows.mapped', 'library.rows.unmapped'),
    yesNo(f.multi_part, 'library.rows.multiPart', 'library.rows.onePart'),
    f.artist_key != null && (f.name ?? tf('library.rows.artistKey', { k: f.artist_key })),
    f.album_key != null && tf('library.rows.albumKey', { k: f.album_key }),
    f.facet && f.value != null && tf('library.rows.facet', { facet: t(`library.facet.${f.facet}` as StringKey), v: valueLabel(f.value) }),
  ].filter(Boolean).join(' · ');
}

const day = (iso: string) => dayLabel(iso.slice(0, 10));

/** Why a track is in these rows, in one line (B3): its file facts, its analysis and its plays (plays_of). */
export function trackWhy(r: TrackRow): string {
  const file = [r.codec ?? t('library.none'), r.container && r.container !== r.codec ? tf('library.why.in', { c: r.container }) : '']
    .filter(Boolean).join(' ');
  const parts = [file];
  parts.push(r.bitrate != null ? tf('unit.kbps', { n: fmt(r.bitrate) }) : t('library.why.noBitrate'));
  if (r.file_size != null) parts.push(tf('unit.mb', { n: fmt1(r.file_size / 1e6) }));
  if (r.duration_ms != null) parts.push(duration(Math.round(r.duration_ms / 1000)));
  if (r.parts != null && r.parts > 1) parts.push(tf('library.why.parts', { n: r.parts }));
  parts.push(r.local_path ? tf('library.why.mapped', { p: r.local_path }) : tf('library.why.unmapped', { p: r.plex_path ?? '' }));
  parts.push(r.sonic_version != null ? t('library.why.sonic') : t('library.why.noSonic'));
  parts.push(r.analysis_status == null ? t('library.why.notAnalysed')
    : tf(`library.why.analysis.${r.analysis_status === 'ok' ? 'ok' : r.analysis_status === 'error' ? 'error' : 'other'}` as StringKey,
      { v: r.analysis_version ?? '' }));
  parts.push(tf('library.why.plays', { n: count(r.plays, 'play'), plex: fmt(r.view_count ?? 0), history: fmt(r.history_plays) }));
  if (r.last_played) parts.push(tf('library.why.last', { d: day(r.last_played) }));
  if (r.user_rating != null) parts.push(tf('library.why.rating', { n: r.user_rating }));
  if (r.added_at) parts.push(tf('library.why.added', { d: day(r.added_at) }));
  if (r.removed_at) parts.push(tf('library.why.removedAt', { d: day(r.removed_at) }));
  return parts.join(' · ');
}

/** The tracks behind a LIBRARY number, 50 a page, with the rule that selected them (W3). On jimbo-ui from T31d. */
export function LibraryRows({ query }: { query: string }) {
  const f = parseTrackFilter(query);
  const qs = trackQuery({ ...f, name: undefined });
  const api = qs ? `/api/library/tracks?${qs}` : '/api/library/tracks';
  const load = useGet<Tracks>(api);
  const navigate = useNavigate();
  return (
    <Page>
      <ModuleHead module="L" screen={filterTitle(f)} back />
      {(f.artist_key != null || f.album_key != null) && (
        <div className="controls">
          {f.artist_key != null && <Button asChild variant="secondary" size="sm"><Link to={artistHref(f.artist_key)}>{t('entity.rows.artist')}</Link></Button>}
          {f.album_key != null && <Button asChild variant="secondary" size="sm"><Link to={albumHref(f.album_key)}>{t('entity.rows.album')}</Link></Button>}
        </div>
      )}
      <nav aria-label={t('library.rows.sort')}>
        <PillTabs<TrackSort> value={f.sort ?? 'artist'} onChange={(s) => navigate(tracksHref(trackQuery({ ...f, sort: s, offset: undefined })))}
          options={SORTS.map((s) => ({ value: s, label: t(`library.rows.sort.${s}` as StringKey) }))} />
      </nav>
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Problem title={t('library.failed')} body={t('library.rows.failed')} />}
      {load.state === 'ok' && <RowsBody l={load.data} f={f} />}
    </Page>
  );
}

/** A LIBRARY track as a numbered row: its line, title, artist · album, key and BPM, and why it's here (B3). */
export function LibraryTrackRow({ position, title, subtitle, musicalKey, bpm, why, to }: {
  position: number; title: string; subtitle: string; musicalKey?: string | null; bpm?: number | null; why: string; to?: string;
}) {
  const facts = [musicalKey, bpm != null ? `${Math.round(bpm)} ${t('kit.bpm')}` : null].filter(Boolean).join(' · ');
  return (
    <Row position={position} title={title} to={to} subtitle={subtitle} facts={facts || undefined} detail={why}
      mark={<SectionMark section={MODULE_SECTION.L} code={badge('L')} size="sm" />}
      showLabel={t('kit.why.show')} hideLabel={t('kit.why.hide')} />
  );
}

function RowsBody({ l, f }: { l: Tracks; f: TrackFilter }) {
  const navigate = useNavigate();
  const a = l.total ? l.offset + 1 : 0;
  const b = l.offset + l.rows.length;
  return (
    <>
      <p className="text-15">{tf('library.rows.total', { n: count(l.total, 'track'), a: fmt(a), b: fmt(b), order: t(`library.rows.order.${l.sort}` as StringKey) })}</p>
      <Note>{`${t('rows.rule')}: ${l.rule}${l.params.length ? ` [${l.params.join(', ')}]` : ''}. ${t('library.rows.plays')}: ${l.plays_rule}. ${t('library.rows.code')}`}</Note>
      {l.rows.length === 0 ? <p>{t('library.rows.none')}</p> : (
        <List>
          {l.rows.map((r, i) => (
            <LibraryTrackRow key={r.rating_key} position={l.offset + i + 1} title={r.title || t('rows.untitled')}
              subtitle={[r.track_artist || r.artist || t('rows.unknown'), r.album].filter(Boolean).join(' · ')}
              musicalKey={r.camelot} bpm={r.bpm} why={trackWhy(r)} to={trackHref(r.rating_key)} />
          ))}
        </List>
      )}
      <Pager page={Math.floor(l.offset / l.limit) + 1} totalPages={Math.ceil(l.total / l.limit)} total={l.total} pageSize={l.limit}
        onPage={(p) => navigate(tracksHref(trackQuery({ ...f, offset: (p - 1) * l.limit || undefined })))} />
    </>
  );
}
