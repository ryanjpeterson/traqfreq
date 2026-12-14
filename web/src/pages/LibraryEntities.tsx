import { Fragment, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { BarChart, Columns, List, Page, Pager, PillTabs, Section, StatTile } from '@/components/ui/kit';
import { KeyValue } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { NumLink, Px } from '@/components/NumLink';
import { TagLink } from '@/components/TagLink';
import { StoryLink } from '@/components/StoryLink';
import { libraryNum, listensNum, numHref, tagAlbumsNum } from '@/app/numbers';
import { wrappedHref } from '@/app/periods';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet, useModules, type Load } from '@/app/api';
import { tagAlbumHref, tagTrackHref } from '@/app/tags';
import { MODULE_PATH } from '@/app/route';
import { dayLabel, duration, fmt, localTime, sourceName } from '@/app/history';
import { count, fmt1 } from '@/app/library';
import {
  LIST_SORTS, albumHref, artistHref, kindLabel, listHref, parseListQuery, playsHref, trackHref,
  type Album, type Artist, type EntityList, type EntityTags, type ListKind, type ListSort, type PageTrack, type Plays, type Summary, type Track,
} from '@/app/entities';
import { TracksLink } from './Library';
import { LibraryTrackRow } from './LibraryRows';
import { TrackItems, trackArt, useTrackLayout } from './TrackItems';
import { OnServers } from './Servers';
import { Note, Onward, Pad, Problem, Waiting } from './blocks';
import { Parts } from './History';

/** LIBRARY's albums, artists, an album, an artist, a track and the listens behind their numbers (T11). On jimbo-ui
 *  from T31d. */

const day = (iso: string | null | undefined) => (iso ? dayLabel(iso.slice(0, 10)) : '');
/** A UTC instant's day in the listening time zone (a listen at 05:30 UTC on 1 Jan is 31 Dec in Denver). */
const dayIn = (iso: string, tz?: string) => dayLabel((tz ? localTime(iso, tz) : iso).slice(0, 10));
const rule = (text: string | undefined) => `${t('library.rule')}: ${text ?? ''}`;
const len = (ms: number | null | undefined) => (ms != null ? duration(Math.round(ms / 1000)) : t('entity.none'));
/** BackButton says "Back to …" itself: the page's name from a "Back to the track" string. */
const backTo = (key: StringKey) => t(key).replace(/^Back to /, '');

/** A number of listens that opens its number page (W3, PX: library.listens over /library/plays?…). */
function PlaysLink({ n, query, extra }: { n: number; query: string; extra?: Record<string, string | number | undefined> }) {
  // PX (TX5): a zero opens its page too.
  return <NumLink text={count(n, 'play')} to={listensNum(query, extra)} of={t('px.of')} />;
}

/** PX (TX5): a rule's text under a value. */
const ruleN = (r?: string) => <Px kind="rule">{rule(r)}</Px>;

function Loaded<T>({ load, notFound, children }: { load: Load<T>; notFound: StringKey; children: (data: T) => ReactNode }) {
  if (load.state === 'loading') return <Waiting text={t('library.loading')} />;
  if (load.state === 'failed') {
    return <Problem title={t(load.status === 404 ? 'entity.notFound' : 'library.failed')} body={t(load.status === 404 ? notFound : 'entity.failed')} />;
  }
  return <>{children(load.data)}</>;
}

/** Shares as bars with a one-line summary (L6); bars with a query open their listens. */
function ShareBars({ label, items, summary }: {
  label: string; summary: ReactNode; items: { key: string; name: string; n: number; query?: string; extra?: Record<string, string | number> }[];
}) {
  return (
    <div className="space-y-2">
      <p className="eyebrow">{label}</p>
      <p className="text-15">{summary}</p>
      <div data-px="axis"><BarChart title={label} format={(n) => n.toLocaleString('en')}
        items={items.map((i) => ({ id: i.key, label: i.name, value: i.n, to: i.query != null ? listensNum(i.query, i.extra) : undefined }))} /></div>
    </div>
  );
}

/** jimbo-dj's summarise for some tracks: plays by source and year, first and last, the newest listens. */
function Listens({ h, query, label, rules }: { h: Summary; query: string; label: string; rules: Record<string, string> }) {
  if (!h.plays) {
    return (
      <Section title={label}>
        <div className="space-y-2">
          <p>{t('entity.hist.none')}</p>
          <Note><Px kind="rule">{rule(rules.history ?? rules.song_history)}</Px></Note>
        </div>
      </Section>
    );
  }
  const sources = h.sources ?? [];
  const years = h.years ?? [];
  const topSource = [...sources].sort((a, b) => b.plays - a.plays)[0];
  const topYear = [...years].sort((a, b) => b.plays - a.plays)[0];
  return (
    <Section title={label} flush>
      <List bare>
        <KeyValue label={t('entity.hist.plays')} hint={h.first && h.last ? <Px kind="date">{tf('entity.hist.span', { first: dayIn(h.first, h.timezone), last: dayIn(h.last, h.timezone) })}</Px> : undefined}>
          <PlaysLink n={h.plays} query={query} />
        </KeyValue>
      </List>
      <Pad>
        <ShareBars
          label={t('entity.hist.sources')}
          summary={topSource ? <Parts k="entity.hist.sourcesSummary" vars={{
            n: <NumLink text={count(sources.length, 'source')} to={listensNum(query)} />, top: sourceName(topSource.source),
            m: <PlaysLink n={topSource.plays} query={query} extra={{ source: topSource.source }} />,
          }} /> : ''}
          items={sources.map((s) => ({ key: s.source, name: sourceName(s.source), n: s.plays, query, extra: { source: s.source } }))}
        />
        <ShareBars
          label={t('entity.hist.years')}
          summary={topYear ? <Parts k="entity.hist.yearsSummary" vars={{
            n: <NumLink text={count(years.length, 'year')} to={listensNum(query)} />,
            top: <Link className="link-action" to={wrappedHref(String(topYear.year))}>{topYear.year}</Link>,
            m: <PlaysLink n={topYear.plays} query={query} extra={{ year: topYear.year }} />,
          }} /> : ''}
          items={years.map((y) => ({ key: String(y.year), name: String(y.year), n: y.plays, query, extra: { year: y.year } }))}
        />
        {h.recent && h.recent.length > 0 && (
          <>
            <p className="eyebrow">{t('entity.hist.recent')}</p>
            <ul className="space-y-1" aria-label={t('entity.hist.recent')}>
              {h.recent.slice(0, 5).map((r, i) => (
                <li key={`${r.at}-${r.source}-${i}`} className="flex justify-between gap-3"><code data-px="time">{r.local}</code><span className="meta">{sourceName(r.source)}</span></li>
              ))}
            </ul>
          </>
        )}
        <Note><Px kind="rule">{`${rule(rules.history ?? rules.song_history)}. ${tf('entity.hist.zone', { tz: h.timezone ?? '' })}`}</Px></Note>
      </Pad>
    </Section>
  );
}

// --- Lists ---------------------------------------------------------------------------------------------

/** jimbo-dj's Library → Albums or Artists: tracks, plays, added and year, in four orders. */
export function LibraryList({ kind, query }: { kind: ListKind; query: string }) {
  const { sort, offset } = parseListQuery(query);
  const api = `/api/library/${kind}?sort=${sort}${offset ? `&offset=${offset}` : ''}`;
  const load = useGet<EntityList>(api);
  const navigate = useNavigate();
  return (
    <Page>
      <ModuleHead module="L" screen={t(`library.${kind}` as StringKey)} back />
      <nav aria-label={t('entity.list.sort')}>
        <PillTabs<ListSort> value={sort} onChange={(s) => navigate(listHref(kind, s))}
          options={LIST_SORTS.map((s) => ({ value: s, label: t(`entity.list.sort.${s}` as StringKey) }))} />
      </nav>
      <div className="controls"><Onward to={numHref(`library.${kind}`)} label={t('px.about')} /></div>
      <Loaded load={load} notFound="empty.L">{(l) => <ListBody l={l} />}</Loaded>
    </Page>
  );
}

function ListBody({ l }: { l: EntityList }) {
  const navigate = useNavigate();
  const a = l.total ? l.offset + 1 : 0;
  const b = l.offset + l.items.length;
  const unit = l.kind === 'albums' ? 'album' : 'artist';
  return (
    <>
      <p className="text-15" data-px="pager">{tf('library.rows.total', { n: count(l.total, unit), a: fmt(a), b: fmt(b), order: t(`entity.list.order.${l.sort}` as StringKey) })}</p>
      {l.items.length === 0 ? <p>{t('entity.list.none')}</p> : (
        <Section title={t(`library.${l.kind}` as StringKey)} flush>
          <List bare>
            {l.items.map((i, n) => {
              const href = l.kind === 'albums' ? albumHref(i.key) : artistHref(i.key);
              const sub = [l.kind === 'albums' && i.artist, i.year ? String(i.year) : t('entity.noYear'), i.added && tf('entity.list.added', { d: day(i.added) })]
                .filter(Boolean).join(' · ');
              return (
                <KeyValue key={i.key} hint={<Px kind="fact">{sub}</Px>} label={<><Px kind="rank">{`${l.offset + n + 1}. `}</Px><Link className="link-action" to={href}>{i.name || t('rows.untitled')}</Link></>}>
                  <span className="inline-flex gap-3">
                    <TracksLink text={count(i.tracks, 'track')} n={i.tracks} query={i.rows} />
                    <TracksLink text={count(i.plays, 'play')} n={i.plays} query={i.rows} metric="library.plays" />
                  </span>
                </KeyValue>
              );
            })}
          </List>
        </Section>
      )}
      <Pager page={Math.floor(l.offset / l.limit) + 1} totalPages={Math.ceil(l.total / l.limit)} total={l.total} pageSize={l.limit}
        onPage={(p) => navigate(listHref(l.kind, l.sort, (p - 1) * l.limit || undefined))} />
      <Section title={t('entity.rules')} flush>
        <List bare>
          {(['total', 'tracks', 'plays', 'added', 'year', `sort.${l.sort}`] as const).map((k) => (
            <KeyValue key={k} layout="stacked" label={t(`entity.rule.${k.startsWith('sort.') ? 'order' : k}` as StringKey)}>{l.rules[k]}</KeyValue>
          ))}
        </List>
      </Section>
    </>
  );
}

// --- Album ---------------------------------------------------------------------------------------------

export function LibraryAlbum({ entityKey }: { entityKey: number }) {
  const load = useGet<Album>('/api/library/album/' + entityKey);
  return (
    <Page>
      {load.state !== 'ok' && <ModuleHead module="L" screen={t('entity.album.sub')} back />}
      <Loaded load={load} notFound="entity.album.notFound">{(a) => <AlbumBody a={a} />}</Loaded>
    </Page>
  );
}

function AlbumBody({ a }: { a: Album }) {
  const info = a.album;
  const mb = info.musicbrainz;
  const discs = new Set(a.tracks.map((x) => x.disc ?? 1)).size;
  return (
    <>
      <ModuleHead module="L" screen={info.title || t('rows.untitled')} back
        lede={t('entity.album.sub')}
        actions={info.artist_key != null
          ? <Button asChild variant="secondary" size="sm"><Link to={artistHref(info.artist_key)}>{info.artist || t('rows.unknown')}</Link></Button>
          : undefined} />
      <TagsLine tags={a.tags} />
      <StoryLink subject={{ album_key: info.album_key }} />
      <Columns>
        <Section title={t('entity.album.facts')} flush>
          <List bare>
            <KeyValue label={t('entity.tracks')} hint={ruleN(a.rules.tracks)}>
              <TracksLink text={count(a.tracks.length, 'track')} n={a.tracks.length} query={a.rows.tracks} />
            </KeyValue>
            <KeyValue label={t('entity.plays')} hint={ruleN(a.rules.plays)}>
              <TracksLink text={count(a.plays, 'play')} n={a.plays} query={a.rows.tracks} metric="library.plays" />
            </KeyValue>
            <KeyValue label={t('entity.album.year')} hint={ruleN(a.rules.year)}>
              {info.year != null ? <Link className="link-action" to={wrappedHref(String(info.year))}>{info.year}</Link> : t('entity.none')}
            </KeyValue>
            <KeyValue label={t('entity.album.length')} hint={ruleN(a.rules.minutes)}><Px kind="fact">{tf('unit.min', { n: fmt(a.minutes) })}</Px></KeyValue>
            {info.plex_year != null && <KeyValue label={t('entity.album.plexYear')}><Px kind="fact">{info.plex_year}</Px></KeyValue>}
            {info.released && <KeyValue label={t('entity.album.released')}><Px kind="date">{day(info.released)}</Px></KeyValue>}
            {info.label && <KeyValue label={t('entity.album.label')}>{info.label}</KeyValue>}
          </List>
        </Section>
        <Section title={t('entity.mb')} flush>
          {mb ? (
            <List bare>
              {mb.first_release && <KeyValue label={t('entity.mb.first')}>{day(mb.first_release)}</KeyValue>}
              {mb.date && <KeyValue label={t('entity.mb.date')}>{day(mb.date)}</KeyValue>}
              {mb.type && <KeyValue label={t('entity.mb.type')}>{[mb.type, ...mb.secondary].join(', ')}</KeyValue>}
              {mb.country && <KeyValue label={t('entity.mb.country')}>{mb.country}</KeyValue>}
              {mb.labels.length > 0 && <KeyValue label={t('entity.mb.labels')}>{mb.labels.join(', ')}</KeyValue>}
            </List>
          ) : <Pad><p>{t('entity.mb.none')}</p></Pad>}
          <Pad><Note>{t('entity.mb.note')}</Note></Pad>
        </Section>
      </Columns>
      <Section title={t('entity.tracks')} action={<TagsLink href={tagAlbumHref(info.album_key)} label={t('entity.tagsAlbum')} />} flush>
        <List bare>
          {a.tracks.map((tr, i) => (
            <LibraryTrackRow key={tr.rating_key} position={tr.track_no ?? i + 1} title={tr.title || t('rows.untitled')}
              subtitle={[discs > 1 && tf('entity.disc', { n: tr.disc ?? 1 }), tr.track_artist && tr.track_artist !== tr.artist ? tr.track_artist : null]
                .filter(Boolean).join(' · ') || (tr.artist ?? t('rows.unknown'))}
              musicalKey={tr.camelot} bpm={tr.bpm} ratingKey={tr.rating_key} to={trackHref(tr.rating_key)} />
          ))}
        </List>
        <Pad><Note>{`${rule(a.rules.tracks)}. ${t('library.rows.plays')}: ${a.rules.plays}. ${tf('entity.versionsRule', { r: a.rules.versions })}`}</Note></Pad>
      </Section>
      <Listens h={a.history} query={a.rows.plays} label={t('entity.hist')} rules={a.rules} />
      <Note>{t('entity.notHere')}</Note>
    </>
  );
}

/** TX4: the "Tags" line: an album's tags, an artist's top tags by albums (each count opening its albums), a track's
 *  tags by jimbo-dj's per-track rule, each a link to its tag page; only while TAGS is on (L2). */
function TagsLine({ tags, artistKey, artistName }: { tags?: EntityTags; artistKey?: number; artistName?: string }) {
  const [modules] = useModules();
  if (!tags || !modules.find((m) => m.id === 'T')?.on) return null;
  return (
    <Section title={t('entity.tags')}>
      <div className="space-y-2">
        {tags.items.length === 0 ? <p>{t('entity.tagsNone')}</p> : (
          <p className="flex flex-wrap gap-x-4 gap-y-1 text-15">
            {tags.items.map((x) => (
              <span key={x.key} className="whitespace-nowrap">
                <TagLink k={x.key} name={x.name} />
                {x.albums != null && artistKey != null && <>{' '}<NumLink to={tagAlbumsNum(x.key, 'carries', { artist_key: artistKey, name: artistName })} text={`(${count(x.albums, 'album')})`} of={x.name} /></>}
              </span>
            ))}
          </p>
        )}
        <Note><Px kind="rule">{`${tags.rule}.`}</Px></Note>
      </div>
    </Section>
  );
}

/** T21: a link to TAGS' view of this album or track, only while TAGS is on (an off module leaves no trace, L2). */
function TagsLink({ href, label }: { href: string; label: string }) {
  const [modules] = useModules();
  if (!modules.find((m) => m.id === 'T')?.on) return null;
  return <Button asChild variant="secondary" size="sm"><Link to={href}>{label}</Link></Button>;
}

// --- Artist --------------------------------------------------------------------------------------------

export function LibraryArtist({ entityKey }: { entityKey: number }) {
  const load = useGet<Artist>('/api/library/artist/' + entityKey);
  return (
    <Page>
      {load.state !== 'ok' && <ModuleHead module="L" screen={t('entity.artist.sub')} back />}
      <Loaded load={load} notFound="entity.artist.notFound">{(a) => <ArtistBody a={a} />}</Loaded>
    </Page>
  );
}

function ArtistBody({ a }: { a: Artist }) {
  const own = a.albums.filter((x) => !x.appears_on).length;
  return (
    <>
      <ModuleHead module="L" screen={a.artist.name || t('rows.unknown')} back lede={t('entity.artist.sub')} />
      <TagsLine tags={a.tags} artistKey={a.artist.artist_key} artistName={a.artist.name ?? undefined} />
      <StoryLink subject={{ artist_key: a.artist.artist_key }} />
      <Section title={t('entity.artist.facts')} flush>
        <List bare>
          <KeyValue label={t('entity.tracks')} hint={ruleN(a.rules.tracks)}>
            <TracksLink text={count(a.tracks, 'track')} n={a.tracks} query={`artist=${a.artist.artist_key}`} extra={{ name: a.artist.name ?? '' }} />
          </KeyValue>
          <KeyValue label={t('entity.plays')} hint={ruleN(a.rules.plays)}>
            <TracksLink text={count(a.plays, 'play')} n={a.plays} query={`artist=${a.artist.artist_key}`} extra={{ name: a.artist.name ?? '' }} metric="library.plays" />
          </KeyValue>
        </List>
      </Section>
      <div id="albums" />
      <Section title={t('library.albums')} flush>
        {/* PX (TX5): its own albums open their number; those it appears on are the rows below, marked. */}
        <Pad><p><Parts k="entity.artist.albumsSummary" vars={{
          n: <NumLink text={count(own, 'album')} to={libraryNum('library.albums', `artist_key=${a.artist.artist_key}`)} />,
          on: <NumLink text={fmt(a.albums.length - own)} to={`${artistHref(a.artist.artist_key)}#albums`} />,
        }} /></p></Pad>
        <List bare>
          {a.albums.map((x) => (
            <KeyValue key={x.album_key} label={<Link className="link-action" to={albumHref(x.album_key)}>{x.title || t('rows.untitled')}</Link>}
              hint={<>{x.year != null ? <Link className="link-action" to={wrappedHref(String(x.year))}>{x.year}</Link> : t('entity.noYear')}{x.appears_on && ` · ${tf('entity.artist.appearsOn', { artist: x.artist ?? '' })}`}</>}>
              <span className="inline-flex gap-3">
                <TracksLink text={count(x.tracks, 'track')} n={x.tracks} query={`${x.rows}&artist=${a.artist.artist_key}`} />
                <TracksLink text={count(x.plays, 'play')} n={x.plays} query={`${x.rows}&artist=${a.artist.artist_key}`} metric="library.plays" />
              </span>
            </KeyValue>
          ))}
        </List>
        <Pad><Note><Px kind="rule">{rule(a.rules.albums)}</Px></Note></Pad>
      </Section>
      <Section title={t('entity.artist.top')} flush>
        {a.top_tracks.length === 0 ? <Pad><p>{t('entity.artist.topNone')}</p></Pad> : (
          <List bare>
            {a.top_tracks.map((tr, i) => (
              <LibraryTrackRow key={tr.rating_key} position={i + 1} title={tr.title || t('rows.untitled')} subtitle={tr.album ?? ''}
                musicalKey={tr.camelot} bpm={tr.bpm} ratingKey={tr.rating_key} to={trackHref(tr.rating_key)} />
            ))}
          </List>
        )}
        <Pad><Note><Px kind="rule">{rule(a.rules.top)}</Px></Note></Pad>
      </Section>
      <Listens h={a.history} query={a.rows.plays} label={t('entity.hist')} rules={a.rules} />
      <Note>{t('entity.artist.notHere')}</Note>
    </>
  );
}

// --- Track ---------------------------------------------------------------------------------------------

export function LibraryTrack({ entityKey }: { entityKey: number }) {
  const load = useGet<Track>('/api/library/track/' + entityKey);
  return (
    <Page>
      {load.state !== 'ok' && <ModuleHead module="L" screen={t('entity.track.sub')} back />}
      <Loaded load={load} notFound="entity.track.notFound">{(d) => <TrackBody d={d} />}</Loaded>
    </Page>
  );
}

const num = (v: unknown) => (typeof v === 'number' ? v : null);
const str = (v: unknown) => (typeof v === 'string' ? v : null);

function TrackBody({ d }: { d: Track }) {
  const tr = d.track;
  const f = d.features;
  const an = d.analysis;
  const kind = kindLabel(d.kind);
  const p = d.plays;
  const size = num(tr.file_size);
  const bitrate = num(tr.bitrate);
  const depth = num(tr.bit_depth);
  const rate = num(tr.sample_rate);
  const parts = num(tr.parts);
  const analysisLine = !an ? t('entity.analysis.none')
    : an.current ? tf('entity.analysis.current', { v: an.version })
      : an.status === 'error' ? tf('entity.analysis.error', { v: an.version, e: an.error ?? '' })
        : tf('entity.analysis.older', { s: an.status, v: an.version, cur: d.analyzer_version });
  return (
    <>
      <ModuleHead module="L" screen={tr.title || t('rows.untitled')} back
        lede={d.song.copies > 1 && kind ? `${t('entity.track.sub')} · ${kind}` : t('entity.track.sub')}
        actions={<>
          {tr.artist_key != null && <Button asChild variant="secondary" size="sm"><Link to={artistHref(tr.artist_key)}>{tr.track_artist || tr.artist || t('rows.unknown')}</Link></Button>}
          {tr.album_key != null && d.live && <Button asChild variant="secondary" size="sm"><Link to={albumHref(tr.album_key)}>{tr.album || t('rows.untitled')}</Link></Button>}
          {d.live && <TagsLink href={tagTrackHref(tr.rating_key)} label={t('entity.tagsTrack')} />}
        </>} />
      {!d.live && <div><StatusBadge state="off" label={tf('entity.track.removed', { d: day(tr.removed_at) })} /></div>}
      {d.live && <TagsLine tags={d.tags} />}
      <StoryLink subject={{ track: tr.rating_key }} />
      <Columns>
        <Section title={t('entity.plays')} flush>
          <Pad><StatTile label={t('entity.plays')} value={count(p.plays, 'play')} accent="accent" sub={rule(d.rules.plays)}
            to={numHref('library.plays', { track: tr.rating_key })} /></Pad>
          <List bare>
            <KeyValue label={t('entity.track.plex')} hint={t('entity.track.plexWhat')}>
              <NumLink text={count(p.plex, 'play')} to={numHref('library.plex_plays', { track: tr.rating_key })} of={t('px.of')} />
            </KeyValue>
            <KeyValue label={t('entity.track.history')} hint={ruleN(d.rules.history)}>
              <PlaysLink n={p.history} query={d.rows.plays} />
            </KeyValue>
            <KeyValue label={t('entity.track.last')}><Px kind="date">{p.last_played ? day(p.last_played) : t('entity.never')}</Px></KeyValue>
          </List>
        </Section>
        <Listens h={d.history} query={d.rows.plays} label={d.song.copies > 1 ? t('entity.hist.copy') : t('entity.hist')} rules={d.rules} />
        {d.song.copies > 1 && (
          <Section title={t('entity.song')} flush>
            <Pad><p>{tf('entity.song.what', { title: d.song.title, artist: d.song.artist, n: fmt(d.song.copies) })}</p></Pad>
            <List bare>
              {d.song.versions.map((v) => (
                <KeyValue key={v.rating_key} label={<Link className="link-action" to={trackHref(v.rating_key)}>{v.title || t('rows.untitled')}</Link>}
                  hint={<Px kind="fact">{[v.album, v.year, kindLabel(v.kind)].filter(Boolean).join(' · ')}</Px>}>
                  <NumLink text={count(v.plays, 'play')} to={v.plays ? libraryNum('library.plays', `track=${v.rating_key}`) : null} of={t('px.of')} />
                </KeyValue>
              ))}
              {d.song.history && (
                <KeyValue label={t('entity.song.plays')} hint={ruleN(d.rules.song_history)}>
                  <PlaysLink n={d.song.history.plays} query={d.rows.song ?? d.rows.plays} />
                </KeyValue>
              )}
            </List>
            <Pad><Note><Px kind="rule">{rule(d.rules.versions)}</Px></Note></Pad>
          </Section>
        )}
        {d.live && <OnServers rk={tr.rating_key} plexPlays={p.plex} />}
        <Section title={t('entity.file')} flush>
          {/* One track's own facts (PX: fact). */}
          <div data-px="fact"><List bare>
            <KeyValue label={t('entity.file.codec')}>{[str(tr.codec) ?? t('library.none'), str(tr.container) && tr.container !== tr.codec ? tf('library.why.in', { c: String(tr.container) }) : ''].filter(Boolean).join(' ')}</KeyValue>
            <KeyValue label={t('entity.file.bitrate')}>{bitrate != null ? tf('unit.kbps', { n: fmt(bitrate) }) : t('library.why.noBitrate')}</KeyValue>
            {depth != null && <KeyValue label={t('entity.file.depth')}>{tf('unit.bit', { n: depth })}</KeyValue>}
            {rate != null && <KeyValue label={t('entity.file.rate')}>{tf('unit.khz', { n: fmt1(rate / 1000) })}</KeyValue>}
            {num(tr.channels) != null && <KeyValue label={t('entity.file.channels')}>{fmt(num(tr.channels)!)}</KeyValue>}
            <KeyValue label={t('entity.file.size')}>{size != null ? tf('unit.mb', { n: fmt1(size / 1e6) }) : t('entity.none')}</KeyValue>
            <KeyValue label={t('entity.file.length')}>{len(num(tr.duration_ms))}</KeyValue>
            <KeyValue label={t('entity.file.parts')}>{fmt(parts ?? 1)}</KeyValue>
            <KeyValue layout="stacked" label={t('entity.file.plexPath')}><code className="break-all">{str(tr.plex_path) ?? t('entity.none')}</code></KeyValue>
            <KeyValue layout="stacked" label={t('entity.file.localPath')}><code className="break-all">{str(tr.local_path) ?? t('entity.file.unmapped')}</code></KeyValue>
            <KeyValue label={t('entity.file.sonic')}>{tr.sonic_version != null ? t('entity.yes') : t('entity.no')}</KeyValue>
            {num(tr.user_rating) != null && <KeyValue label={t('entity.file.rating')}>{fmt(num(tr.user_rating)!)}</KeyValue>}
            {str(tr.added_at) && <KeyValue label={t('entity.file.added')}>{day(str(tr.added_at))}</KeyValue>}
            {str(tr.updated_at) && <KeyValue label={t('entity.file.updated')}>{day(str(tr.updated_at))}</KeyValue>}
          </List></div>
        </Section>
        <Section title={t('entity.analysis')} flush>
          <Pad><p data-px="fact">{analysisLine}</p></Pad>
          {(f || an?.analyzed_at) && (
            <div data-px="fact"><List bare>
              {an?.analyzed_at && <KeyValue label={t('entity.analysis.at')}>{day(an.analyzed_at)}</KeyValue>}
              {f?.key && <KeyValue label={t('entity.feat.key')}>{`${f.key} ${f.scale ?? ''}`.trim()}</KeyValue>}
              {f?.camelot && <KeyValue label={t('entity.feat.camelot')}>{String(f.camelot)}</KeyValue>}
              {num(f?.bpm) != null && <KeyValue label={t('entity.feat.bpm')}>{fmt1(num(f?.bpm)!)}</KeyValue>}
              {num(f?.loudness_lufs) != null && <KeyValue label={t('entity.feat.loudness')}>{tf('unit.lufs', { n: fmt1(num(f?.loudness_lufs)!) })}</KeyValue>}
              {num(f?.danceability) != null && <KeyValue label={t('entity.feat.dance')}>{fmt1(num(f?.danceability)!)}</KeyValue>}
              {f && f.moods.length > 0 && <KeyValue label={t('entity.feat.moods')}>{f.moods.map((m, i) => <Fragment key={m}>{i > 0 && ', '}<TagLink kind="mood" k={m} /></Fragment>)}</KeyValue>}
            </List></div>
          )}
          <Pad>
            {f && an && !an.current && <Note>{tf('entity.feat.older', { v: an.version })}</Note>}
            <Note><Px kind="rule">{rule(d.rules.analysis)}</Px></Note>
          </Pad>
        </Section>
      </Columns>
      <Note>{t('entity.track.notHere')}</Note>
    </>
  );
}

// --- The listens behind a page's history numbers ------------------------------------------------------------

export function LibraryPlays({ query }: { query: string }) {
  const q = new URLSearchParams(query);
  const pick = (k: string) => (q.get(k) && /^\d+$/.test(q.get(k)!) ? Number(q.get(k)) : undefined);
  const track = pick('track');
  const album = pick('album');
  const artist = pick('artist');
  const source = q.get('source') ?? undefined;
  const year = pick('year');
  const song = q.get('song') === 'true';
  const offset = pick('offset') ?? 0;
  const base = new URLSearchParams();
  if (track != null) base.set('track', String(track));
  else if (album != null) base.set('album', String(album));
  else if (artist != null) base.set('artist', String(artist));
  if (song) base.set('song', 'true');
  const baseQ = base.toString();
  const api = `/api/library/plays?${playsHref(baseQ, { source, year, offset }).replace(/^[^?]*\?/, '')}`;
  const load = useGet<Plays>(api);
  const back = track != null ? trackHref(track) : album != null ? albumHref(album) : artist != null ? artistHref(artist) : MODULE_PATH.L;
  const what = track != null ? (song ? 'song' : 'track') : album != null ? 'album' : 'artist';
  const title = [
    what === 'artist' ? tf('entity.plays.title.artist', { name: load.state === 'ok' ? load.data.name ?? '' : '' }) : t(`entity.plays.title.${what}` as StringKey),
    source && sourceName(source),
    year != null && String(year),
  ].filter(Boolean).join(' · ');
  return (
    <Page>
      <ModuleHead module="L" screen={title} back={{ to: back, label: backTo(`entity.plays.back.${what === 'song' ? 'track' : what}` as StringKey) }} />
      <div className="controls"><Onward to={listensNum(baseQ, { source, year })} label={t('px.about')} /></div>
      <Loaded load={load} notFound="entity.plays.notFound">{(l) => <PlaysBody l={l} baseQ={baseQ} source={source} year={year} />}</Loaded>
    </Page>
  );
}

function PlaysBody({ l, baseQ, source, year }: { l: Plays; baseQ: string; source?: string; year?: number }) {
  const navigate = useNavigate();
  const [layout, layoutSwitch] = useTrackLayout('library-plays');
  const a = l.total ? l.offset + 1 : 0;
  const b = l.offset + l.rows.length;
  return (
    <>
      {l.sources.length > 1 && (
        <nav aria-label={t('entity.plays.sources')}>
          <PillTabs<string> value={source ?? ''} onChange={(s) => navigate(s ? playsHref(baseQ, { source: s }) : playsHref(baseQ))}
            options={[{ value: '', label: t('entity.plays.all') }, ...l.sources.map((s) => ({ value: s, label: sourceName(s) }))]} />
        </nav>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-15" data-px="pager">{tf('rows.total', { n: count(l.total, 'play'), a: fmt(a), b: fmt(b) })}</p>
        {l.rows.length > 0 && layoutSwitch}
      </div>
      <Note>{`${t('rows.rule')}: ${l.rule}. ${tf('entity.hist.zone', { tz: l.timezone })}`}</Note>
      {l.rows.length === 0 ? <p>{t('rows.none')}</p> : (
        <TrackItems layout={layout} items={l.rows.map((r, i) => ({
          key: `${r.started_at}-${r.source}-${i}`, position: l.offset + i + 1, title: r.title || t('rows.untitled'),
          subtitle: [r.artist || t('rows.unknown'), r.album].filter(Boolean).join(' · '),
          facts: r.started_at ? localTime(r.started_at, l.timezone) : t('rows.noTime'),
          imageUrl: trackArt(r.rating_key), to: r.rating_key != null ? trackHref(r.rating_key) : undefined,
          tileTo: playsHref(baseQ, { source, year }),
        }))} />
      )}
      <Pager page={Math.floor(l.offset / l.limit) + 1} totalPages={Math.ceil(l.total / l.limit)} total={l.total} pageSize={l.limit}
        onPage={(p) => navigate(playsHref(baseQ, { source, year, offset: (p - 1) * l.limit || undefined }))} />
    </>
  );
}
