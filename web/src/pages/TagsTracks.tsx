import { Fragment, useState, type ReactNode } from 'react';
import { Columns, List, Page, Section, ViewSwitch } from '@/components/ui/kit';
import { TrackRow } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { NumLink, Px } from '@/components/NumLink';
import { TagLink } from '@/components/TagLink';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf, tfParts, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { albumHref, trackHref } from '@/app/entities';
import { count as hcount, fmt } from '@/app/history';
import { count, tracksHref } from '@/app/library';
import {
  TRACKS_CHECK_API, TRACK_SOURCES, albumsHref, params, tagAlbumApi, tagAlbumHref, tagTrackApi, tagTrackHref,
  type SourceBlock, type SourceTag, type TagAlbumPage, type TagTrack, type TagTrackRow, type TrackSource, type TrackTag,
  type TracksCheck,
} from '@/app/tags';
import { Line, Links, MoreToggle, Note, Pad, Rows, Waiting } from './blocks';
import { Failed, tagsMark } from './Tags';
import { Tally } from './gates';

/** T21 on jimbo-ui (T31f): an album tagged track by track, a track's tags by source, and gate check 2 (every track
 *  against jimbo-dj). */

const rungOf = (x: { rung: number | null; broad: string | null; on_ladder: boolean }) =>
  !x.on_ladder ? t('tags.track.notLadder')
    : [x.rung !== null && tf('tags.why.rung', { n: x.rung }), x.broad ?? t('tags.noBroad')].filter(Boolean).join(' · ');

const pct = (v: number) => tf('unit.pct', { n: fmt(Math.round(v * 100)) });
const fromNames = (s: TrackSource[]) => s.map((x) => t(`tags.from.${x}` as StringKey)).join(', ');

/** A tag's name, opening its page (TX4) when it is on the ladder. */
function TagName({ x }: { x: { key: string; name: string; on_ladder: boolean } }) {
  if (!x.on_ladder) return <>{x.name}</>;
  return <TagLink k={x.key} name={x.name} />;
}

/** An analyzer style's name ("Rock---Black Metal" → "Black Metal"), as its style page keys it. */
export const styleName = (raw: string) => raw.split('---').pop() || raw;

/** Nodes joined with ", ". */
function joined(xs: ReactNode[]): ReactNode {
  return xs.map((x, i) => <Fragment key={i}>{i > 0 && ', '}{x}</Fragment>);
}

/** `trackRowWhy` with each tag and style a link to its page (TX4). */
function trackRowDetail(tr: TagTrackRow): ReactNode {
  const parts: ReactNode[] = [];
  parts.push(tr.differs.length
    ? tfParts('tags.album.differs', { s: joined(tr.differs.map((d) => <TagLink key={d.key} k={d.key} name={d.name} />)) })
    : t('tags.album.same'));
  parts.push(tr.styles.length
    ? tfParts('tags.album.styles', { s: joined(tr.styles.map((x) => (
      <Fragment key={x.raw}><TagLink kind="style" k={styleName(x.raw)} name={x.name} /> <Px kind="fact">{fmt(x.score ?? 0)}</Px></Fragment>))) })
    : t('tags.album.noStyles'));
  parts.push(tr.check.tags ? t('tags.track.checkOk') : tf('tags.track.checkDiffers', { s: tr.check.jimbodj_tags.join(', ') || t('tags.tracks.empty') }));
  return joinedBy(parts, ' · ');
}

function joinedBy(xs: ReactNode[], sep: string): ReactNode {
  return xs.map((x, i) => <Fragment key={i}>{i > 0 && sep}{Array.isArray(x) ? x.map((y, j) => <Fragment key={j}>{y}</Fragment>) : x}</Fragment>);
}

const why = { showLabel: t('kit.why.show'), hideLabel: t('kit.why.hide') };

// --- an album, track by track ------------------------------------------------------------------------------

/** Why a track's row reads as it does: what it carries beyond its album, the styles it keeps, jimbo-dj's rule. */
export function trackRowWhy(tr: TagTrackRow): string {
  const styles = tr.styles.length ? tf('tags.album.styles', { s: tr.styles.map((s) => `${s.name} ${fmt(s.score ?? 0)}`).join(', ') })
    : t('tags.album.noStyles');
  const rule = tr.check.tags ? t('tags.track.checkOk') : tf('tags.track.checkDiffers', { s: tr.check.jimbodj_tags.join(', ') || t('tags.tracks.empty') });
  return [tr.differs.length ? tf('tags.album.differs', { s: tr.differs.map((d) => d.name).join(', ') }) : t('tags.album.same'), styles, rule].join(' · ');
}

export function TagAlbum({ entityKey, query }: { entityKey: number; query: string }) {
  const load = useGet<TagAlbumPage>(tagAlbumApi(entityKey));
  const differsOnly = params(query).get('show') === 'differs';
  if (load.state === 'ok') return <AlbumBody a={load.data} differsOnly={differsOnly} />;
  return (
    <Page>
      <ModuleHead module="T" screen={t('tags.album.sub')} back />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed why={load.status === 404 ? t('tags.album.notFound') : undefined} />}
    </Page>
  );
}

function AlbumBody({ a, differsOnly }: { a: TagAlbumPage; differsOnly: boolean }) {
  const rows = differsOnly ? a.tracks.filter((x) => x.differs.length) : a.tracks;
  return (
    <Page>
      <ModuleHead module="T" screen={a.title || t('rows.untitled')} back
        lede={<Px kind="date">{[a.artist || t('rows.unknown'), a.year].filter(Boolean).join(' · ')}</Px>} />
      <Links><NumLink to={albumHref(a.album_key)} text={t('tags.album.toLibrary')} /></Links>
      <Columns>
        <Section title={t('tags.album.tags')}>
          <div className="space-y-2">
            <p className="text-15 break-words">{a.tags.length === 0 ? t('tags.album.tagsNone') : joined(a.tags.map((x) => <TagLink key={x.name} k={x.name} name={x.name} />))}</p>
            <Note>{t('tags.album.tagsNote')}</Note>
          </div>
        </Section>
        <Section title={t('tags.album.from')} flush>
          {a.from_tracks.length === 0 ? <Pad><p>{t('tags.album.fromNone')}</p></Pad> : (
            <Rows label={t('tags.album.from')}>
              {a.from_tracks.map((x) => (
                <Line key={x.key} label={<TagName x={x} />}
                  hint={<>
                    <span className="block" data-px="fact">{[tf('tags.album.fromLine', { tracks: pct(x.tracks), files: pct(x.files) }), rungOf(x)].join(' · ')}</span>
                    <span className="block">{[t(x.speaks ? 'tags.album.speaks' : 'tags.album.weak'), t(x.album ? 'tags.album.onAlbum' : 'tags.album.notOnAlbum')].join(' · ')}</span>
                  </>} />
              ))}
            </Rows>
          )}
          <Pad><Note><Px kind="rule">{`${t('rows.rule')}: ${a.rules.speaks}.`}</Px></Note></Pad>
        </Section>
      </Columns>
      <Section title={t('tags.album.tracks')} plain>
        <div className="space-y-3">
          <nav aria-label={t('tags.album.which')}>
            <ViewSwitch current={tagAlbumHref(a.album_key, differsOnly)} options={[
              { to: tagAlbumHref(a.album_key), label: tf('tags.album.all', { n: count(a.tracks.length, 'track') }) },
              { to: tagAlbumHref(a.album_key, true), label: tf('tags.album.differ', { n: count(a.differ, 'track') }) },
            ]} />
          </nav>
          {rows.length === 0 ? <p>{t(a.tracks.length ? 'tags.album.noDiffer' : 'tags.album.noTracks')}</p> : (
            <div data-px="rank"><List>
              {rows.map((tr, i) => (
                <TrackRow key={tr.rating_key} position={tr.track_no ?? i + 1} mark={tagsMark()} title={tr.title || t('rows.untitled')}
                  to={tagTrackHref(tr.rating_key)} subtitle={tr.tags.length ? joined(tr.tags.map((x) => <TagLink key={x.key} k={x.key} name={x.name} />)) : t('tags.album.noTags')}
                  detail={trackRowDetail(tr)} defaultOpen={tr.differs.length > 0} {...why} />
              ))}
            </List></div>
          )}
          <Note><Px kind="rule">{`${t('rows.rule')}: ${a.rules.tags}. ${a.rules.differs}.`}</Px></Note>
          {/* PX: the check's counts are the tracks listed above. */}
          <Note><Tally k="tags.album.check" vars={{ m: fmt(a.check.tags), n: count(a.check.tracks, 'track'), s: fmt(a.check.styles) }} to={tagAlbumHref(a.album_key)} /></Note>
        </div>
      </Section>
    </Page>
  );
}

// --- a track, by source ----------------------------------------------------------------------------------

export function TagTrack({ entityKey }: { entityKey: number }) {
  const load = useGet<TagTrack>(tagTrackApi(entityKey));
  if (load.state === 'ok') return <TrackBody d={load.data} />;
  return (
    <Page>
      <ModuleHead module="T" screen={t('tags.track.sub')} back />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed why={load.status === 404 ? t('tags.track.notFound') : undefined} />}
    </Page>
  );
}

function sourceLine(x: SourceTag, src: TrackSource): string {
  if (x.junk) return tf('tags.track.junk', { r: x.junk });
  const parts = [rungOf(x)];
  if (x.score !== undefined) parts.push(src === 'sound' ? tf('tags.track.score', { n: fmt(x.score) }) : hcount(x.score, 'vote'));
  if (src === 'sound') parts.push(t(x.kept ? 'tags.track.kept' : 'tags.track.dropped'));
  if (x.raw !== x.name && src !== 'sound') parts.push(`“${x.raw}”`);
  return parts.join(' · ');
}

function emptyLine(src: TrackSource, b: SourceBlock): string {
  if (src === 'file') return b.note ? t('tags.track.noFileTable') : b.error ? tf('tags.track.noFile', { e: b.error }) : b.read ? t('tags.track.none') : t('tags.track.notRead');
  if ((src === 'mb-release' || src === 'mb-artist') && !b.found) return t('tags.track.noMb');
  if (src === 'sound' && !b.analysed) return t('tags.track.notAnalysed');
  return t('tags.track.none');
}

function Source({ src, b, rule }: { src: TrackSource; b: SourceBlock; rule?: string }) {
  const label = t(`tags.source.${src}` as StringKey);
  return (
    <Section title={label} flush>
      {b.tags.length === 0 ? <Pad><p>{emptyLine(src, b)}</p></Pad> : (
        <Rows label={label}>
          {b.tags.map((x, i) => (
            <Line key={`${x.raw}-${x.key}-${i}`}
              label={x.junk ? <TagLink kind="spelling" k={x.raw} /> : src === 'sound' ? <TagLink kind="style" k={styleName(x.raw)} name={x.name} /> : <TagName x={x} />}
              hint={<Px kind="fact">{sourceLine(x, src)}</Px>} />
          ))}
        </Rows>
      )}
      {rule && <Pad><Note><Px kind="rule">{`${t('rows.rule')}: ${rule}.`}</Px></Note></Pad>}
    </Section>
  );
}

function TagLine({ x }: { x: TrackTag }) {
  return (
    <Line label={<TagName x={x} />}
      hint={<Px kind="fact">{[rungOf(x), x.sources.length ? tf('tags.track.from', { s: fromNames(x.sources) }) : ''].filter(Boolean).join(' · ')}</Px>}>
      {!x.album && <StatusBadge state="needs" label={t('tags.track.notOnAlbum')} />}
    </Line>
  );
}

function TrackBody({ d }: { d: TagTrack }) {
  return (
    <Page>
      <ModuleHead module="T" screen={d.title || t('rows.untitled')} back
        lede={[d.artist || t('rows.unknown'), d.album || t('rows.untitled')].join(' · ')} />
      <Links>
        <NumLink to={trackHref(d.rating_key)} text={t('tags.track.toLibrary')} />
        {d.album_key != null && <NumLink to={tagAlbumHref(d.album_key)} text={t('tags.track.toAlbum')} />}
      </Links>
      <Section title={t('tags.track.tags')} flush>
        {d.tags.length === 0 ? <Pad><p>{t('tags.track.tagsNone')}</p></Pad> : (
          <Rows label={t('tags.track.tags')}>{d.tags.map((x) => <TagLine key={x.key} x={x} />)}</Rows>
        )}
        <Pad>
          <div className="flex flex-wrap gap-2">
            <StatusBadge state={d.check.tags ? 'ready' : 'needs'}
              label={d.check.tags ? t('tags.track.checkOk') : tf('tags.track.checkDiffers', { s: d.check.jimbodj_tags.join(', ') || t('tags.tracks.empty') })} />
            <StatusBadge state={d.check.styles ? 'ready' : 'needs'}
              label={d.check.styles ? t('tags.track.stylesOk') : tf('tags.track.stylesDiffer', { s: d.check.jimbodj_styles.join(', ') || t('tags.tracks.empty') })} />
          </div>
          <Note><Px kind="rule">{`${t('rows.rule')}: ${d.rules.tags}.`}</Px></Note>
        </Pad>
      </Section>
      <h2 className="h-section">{t('tags.track.bySource')}</h2>
      <Columns>
        {TRACK_SOURCES.map((s) => <Source key={s} src={s} b={d.sources[s]} rule={d.rules[s]} />)}
      </Columns>
    </Page>
  );
}

// --- gate check 2 on TAGS ------------------------------------------------------------------------------------

const matchBadge = (ok: boolean) => <StatusBadge state={ok ? 'ready' : 'needs'} label={t(ok ? 'compare.match' : 'compare.differs')} />;

/** Every live track's tags and styles next to jimbo-dj's per-track rule and strict test (gate check 2). */
export function TracksCheckCard() {
  const load = useGet<TracksCheck>(TRACKS_CHECK_API);
  const [open, setOpen] = useState(false);
  if (load.state === 'loading') return <Section title={t('tags.tracks.label')}><Waiting text={t('tags.tracks.loading')} /></Section>;
  if (load.state === 'failed') return <Section title={t('tags.tracks.label')} action={<StatusBadge state="needs" label={t('tags.failed')} />}><p>{t('tags.failedWhy')}</p></Section>;
  const c = load.data;
  const items = [...c.tags.items, ...c.styles.items.filter((s) => !c.tags.items.some((x) => x.rating_key === s.rating_key))];
  const differ = c.tags.differ + c.styles.differ;
  const all = tracksHref('');
  return (
    <Section title={t('tags.tracks.label')} flush
      action={<StatusBadge state={c.passed ? 'ready' : 'needs'} label={t(c.passed ? 'compare.passed' : 'compare.notPassed')} />}>
      <Rows label={t('tags.tracks.label')}>
        <Line label={<NumLink to={all} text={tf('tags.tracks.tags', { m: fmt(c.tags.ok), n: count(c.tags.tracks, 'track') })} />} hint={<Px kind="rule">{c.tags.source}</Px>}>
          {matchBadge(c.tags.matches)}
        </Line>
        <Line label={<NumLink to={all} text={tf('tags.tracks.styles', { m: fmt(c.styles.ok), n: count(c.styles.tracks, 'track') })} />}
          hint={<Px kind="fact">{`${c.styles.source} · ${tf('tags.tracks.analysed', { n: fmt(c.styles.analysed), k: fmt(c.styles.kept) })}`}</Px>}>
          {matchBadge(c.styles.matches)}
        </Line>
      </Rows>
      <Pad>
        <Note><Px kind="rule">{`${t('rows.rule')}: ${c.rule}.`}</Px></Note>
        {differ > 0 && <div data-px="pager"><MoreToggle open={open} onToggle={() => setOpen(!open)} label={tf(open ? 'tags.tracks.hide' : 'tags.tracks.show', { n: items.length })} /></div>}
      </Pad>
      {differ > 0 && open && (
        <div role="list" aria-label={t('tags.tracks.differList')} className="divide-etched">
          {items.map((x, i) => (
            <div role="listitem" key={x.rating_key}>
              <TrackRow position={i + 1} mark={tagsMark()} title={x.title || t('rows.untitled')} to={tagTrackHref(x.rating_key)}
                subtitle={x.artist || t('rows.unknown')}
                detail={tf('tags.tracks.both', { a: x.traqfreq.join(', ') || t('tags.tracks.empty'), b: x.jimbodj.join(', ') || t('tags.tracks.empty') })} {...why} />
            </div>
          ))}
        </div>
      )}
    </Section>
  );
}
