import { Link, useNavigate } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Page, Pager, PillTabs } from '@/components/ui/kit';
import { TrackRow as Row } from '@/components/jimbo-pending/TrackRow';
import { ModuleHead } from '@/components/ModuleHead';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { albumHref, artistHref, trackHref } from '@/app/entities';
import { dayLabel, fmt, sourceName } from '@/app/history';
import {
  SORTS, count, parseTrackFilter, trackQuery, tracksHref, valueLabel,
  type TrackFilter, type TrackRow, type TrackSort, type Tracks,
} from '@/app/library';
import { Note, Onward, Problem, Waiting } from './blocks';
import { rowsToNumber } from '@/app/numbers';
import { TrackItems, trackArt, useTrackLayout } from './TrackItems';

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
    f.artist != null && (f.name ?? tf('px.param.artist', { n: f.artist })),
    f.track != null && tf('px.param.track', { n: f.track }),
    f.decade != null && tf('px.param.decade', { d: f.decade }),
    f.facet && f.value != null && tf('library.rows.facet', { facet: t(`library.facet.${f.facet}` as StringKey), v: valueLabel(f.value) }),
  ].filter(Boolean).join(' · ');
}

const day = (iso: string) => dayLabel(iso.slice(0, 10));

/** The tracks behind a LIBRARY number, 50 a page, with the rule that selected them (W3). On jimbo-ui from T31d. */
export function LibraryRows({ query }: { query: string }) {
  const f = parseTrackFilter(query);
  const qs = trackQuery({ ...f, name: undefined });
  const api = qs ? `/api/library/tracks?${qs}` : '/api/library/tracks';
  const load = useGet<Tracks>(api);
  const navigate = useNavigate();
  const about = rowsToNumber(tracksHref(trackQuery({ ...f, offset: undefined })));
  return (
    <Page>
      <ModuleHead module="L" screen={filterTitle(f)} back />
      <div className="controls">
        {about && <Onward to={about} label={t('px.about')} />}
        {(f.artist_key ?? f.artist) != null && <Button asChild variant="secondary" size="sm"><Link to={artistHref((f.artist_key ?? f.artist)!)}>{t('entity.rows.artist')}</Link></Button>}
        {f.album_key != null && <Button asChild variant="secondary" size="sm"><Link to={albumHref(f.album_key)}>{t('entity.rows.album')}</Link></Button>}
      </div>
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

/** A LIBRARY track's facts at the end of its row: its key and BPM. */
export const trackFacts = (musicalKey?: string | null, bpm?: number | null) =>
  [musicalKey, bpm != null ? `${Math.round(bpm)} ${t('kit.bpm')}` : null].filter(Boolean).join(' · ') || undefined;

/** A LIBRARY track as a numbered row: its cover, title, artist · album, and its key and BPM (or the listen's time). */
export function LibraryTrackRow({ position, title, subtitle, musicalKey, bpm, ratingKey, facts, to }: {
  position: number; title: string; subtitle: string; musicalKey?: string | null; bpm?: number | null;
  ratingKey: number | null; facts?: string; to?: string;
}) {
  // PX: a row's position and facts are its own (rank, fact), as TrackItems marks them.
  return <div data-px="fact" className="contents"><Row position={position} title={title} to={to} subtitle={subtitle} imageUrl={trackArt(ratingKey)}
    facts={facts ?? trackFacts(musicalKey, bpm)} /></div>;
}

function RowsBody({ l, f }: { l: Tracks; f: TrackFilter }) {
  const navigate = useNavigate();
  const [layout, layoutSwitch] = useTrackLayout('library-tracks');
  const a = l.total ? l.offset + 1 : 0;
  const b = l.offset + l.rows.length;
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-15" data-px="pager">{tf('library.rows.total', { n: count(l.total, 'track'), a: fmt(a), b: fmt(b), order: t(`library.rows.order.${l.sort}` as StringKey) })}</p>
        {l.rows.length > 0 && layoutSwitch}
      </div>
      <Note>{`${t('rows.rule')}: ${l.rule}${l.params.length ? ` [${l.params.join(', ')}]` : ''}. ${t('library.rows.plays')}: ${l.plays_rule}. ${t('library.rows.code')}`}</Note>
      {l.rows.length === 0 ? <p>{t('library.rows.none')}</p> : (
        <TrackItems layout={layout} items={l.rows.map((r: TrackRow, i) => ({
          key: r.rating_key, position: l.offset + i + 1, title: r.title || t('rows.untitled'),
          subtitle: [r.track_artist || r.artist || t('rows.unknown'), r.album].filter(Boolean).join(' · '),
          facts: trackFacts(r.camelot, r.bpm), imageUrl: trackArt(r.rating_key), to: trackHref(r.rating_key),
        }))} />
      )}
      <Pager page={Math.floor(l.offset / l.limit) + 1} totalPages={Math.ceil(l.total / l.limit)} total={l.total} pageSize={l.limit}
        onPage={(p) => navigate(tracksHref(trackQuery({ ...f, offset: (p - 1) * l.limit || undefined })))} />
    </>
  );
}
