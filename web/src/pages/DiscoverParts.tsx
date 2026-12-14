import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { TextField } from '@/components/ui/forms';
import { toast } from '@/components/ui/feedback';
import { Columns, Page, Section, StatGrid, StatTile } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { NumLink, Px } from '@/components/NumLink';
import { StatusBadge } from '@/components/StatusBadge';
import { WishButton, useWish, type Wishes } from '@/components/WishButton';
import { t, tf, tMaybe, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { albumHref } from '@/app/entities';
import { count, fmt } from '@/app/history';
import { numHref } from '@/app/numbers';
import { unixUtc } from '@/app/cutovers';
import { failure } from '@/app/imports';
import {
  TRACKS, UNOWNED, WISHLIST, WISHLIST_API, storyHref, wishPost,
  type AlbumCheck, type AlbumState, type DiscoverParts, type TracksPage, type Unowned, type UnownedPage, type WishChange,
  type WishlistPage,
} from '@/app/discover';
import { Line, Note, Onward, Pad, Problem, Rows, Waiting } from './blocks';

/**
 * T47, DISCOVER (D4; docs/specs/p7-new-modules.md, "Built in T47"): played not owned (jimbo-dj's pages.missing,
 * vendored), missing tracks (each owned album against its MusicBrainz release's track list) and the wishlist
 * (traqfreq's own table; every add, remove and undo logged with its reason and undone, B1). Every number opens its page
 * (PX): `discover.unowned`, `discover.unowned_plays`, `discover.albums`, `discover.gaps`, `discover.wishlist`,
 * `discover.wishlist_changes`.
 */

const KINDS = ['artist', 'album', 'track'] as const;
const PART: Record<(typeof KINDS)[number], 'artists' | 'albums' | 'tracks'> = { artist: 'artists', album: 'albums', track: 'tracks' };
const UNIT = { artist: 'artist', album: 'album', track: 'song' } as const;

/** /discover's part for the three: their counts, each a number page, and the way to each page. */
export function PartsPart({ p }: { p: DiscoverParts }) {
  const u = p.unowned;
  const a = p.albums;
  return (
    <Section title={t('discover.parts.title')} flush>
      <Rows label={t('discover.parts.title')}>
        <Line label={<Link className="link-action" to={UNOWNED}>{t('discover.unowned.title')}</Link>}
          hint={u ? <>
            <NumLink text={count(u.artists, 'artist')} to={numHref('discover.unowned', { kind: 'artist' })} of={t('discover.unowned.artists')} />{' · '}
            <NumLink text={count(u.albums, 'album')} to={numHref('discover.unowned', { kind: 'album' })} of={t('discover.unowned.albums')} />{' · '}
            <NumLink text={count(u.tracks, 'song')} to={numHref('discover.unowned', { kind: 'track' })} of={t('discover.unowned.tracks')} />
          </> : t('discover.unowned.notReady')}>
          {u && <NumLink text={count(u.plays, 'play')} to={numHref('discover.unowned_plays')} of={t('discover.unowned.title')} />}
        </Line>
        <Line label={<Link className="link-action" to={TRACKS}>{t('discover.tracks.title')}</Link>}
          hint={<>
            <NumLink text={tf('discover.tracks.withGaps', { n: count(a.gaps, 'album') })} to={numHref('discover.albums', { state: 'gaps' })} of={t('discover.tracks.state.gaps')} />{' · '}
            <NumLink text={tf('discover.tracks.noMatchN', { n: count(a.no_match + a.not_found, 'album') })} to={numHref('discover.albums', { state: 'no_match' })} of={t('discover.tracks.state.no_match')} />
          </>}>
          <NumLink text={count(a.missing, 'track')} to={numHref('discover.gaps')} of={t('discover.tracks.missing')} />
        </Line>
        <Line label={<Link className="link-action" to={WISHLIST}>{t('discover.wishlist.title')}</Link>} hint={t('discover.wishlist.lede')}>
          <NumLink text={count(p.wishlist, 'entry')} to={numHref('discover.wishlist')} of={t('discover.wishlist.title')} />
        </Line>
      </Rows>
    </Section>
  );
}

// --- played not owned ---------------------------------------------------------------------------------------------------

/** /discover/unowned: what you've played and don't own, the most played 100 of each, each addable to the wishlist. */
export function UnownedPageView() {
  const [reload, setReload] = useState(0);
  const load = useGet<UnownedPage>('/api/discover/unowned', reload);
  const d = load.state === 'ok' ? load.data : null;
  const wishes = useWish(d?.wished ?? [], () => setReload((n) => n + 1));
  return (
    <Page>
      <ModuleHead module="D" screen={t('discover.unowned.title')} back lede={t('discover.unowned.lede')} />
      {load.state === 'loading' && !d && <Waiting text={t('discover.unowned.loading')} />}
      {load.state === 'failed' && <Problem title={t('discover.unowned.failed')} body={t('discover.failedBody')} />}
      {d && (
        <>
          <StatGrid>
            {KINDS.map((k) => (
              <StatTile key={k} label={t(`discover.unowned.${PART[k]}` as StringKey)} value={fmt(d.totals[PART[k]])}
                sub={tMaybe(`unit.${UNIT[k]}.${d.totals[PART[k]] === 1 ? 'one' : 'other'}`)} to={numHref('discover.unowned', { kind: k })} />
            ))}
            <StatTile label={t('discover.unowned.plays')} value={fmt(d.totals.plays)} accent="accent"
              sub={tMaybe(`unit.play.${d.totals.plays === 1 ? 'one' : 'other'}`)} to={numHref('discover.unowned_plays')} />
          </StatGrid>
          <Section title={t('discover.wish.title')} flush>
            <Pad>{wishes.field}<div data-px="rule"><Note>{d.rules.unowned}</Note></div></Pad>
          </Section>
          <Columns count={3}>
            {KINDS.map((k) => {
              const items = d[PART[k]];
              const total = d.totals[PART[k]];
              return (
                <Section key={k} title={t(`discover.unowned.${PART[k]}` as StringKey)} flush
                  action={total > 0 ? <Onward to={numHref('discover.unowned', { kind: k })} label={t('px.about')} /> : undefined}>
                  {items.length === 0 ? <Pad><p>{t(`discover.unowned.${PART[k]}.none` as StringKey)}</p></Pad> : (
                    <Rows label={t(`discover.unowned.${PART[k]}` as StringKey)}>
                      {items.map((x) => <UnownedLine key={x.key} x={x} wishes={wishes} />)}
                    </Rows>
                  )}
                  {total > items.length && (
                    <Pad><NumLink text={tf('discover.unowned.more', { n: fmt(total - items.length) })}
                      to={numHref('discover.unowned', { kind: k })} of={t(`discover.unowned.${PART[k]}` as StringKey)} /></Pad>
                  )}
                </Section>
              );
            })}
          </Columns>
        </>
      )}
    </Page>
  );
}

/** An artist, album or song not owned: its name (an artist's story; an album or song: its artist's), its plays. */
function UnownedLine({ x, wishes }: { x: Unowned; wishes: Wishes }) {
  const artistNorm = x.kind === 'artist' ? x.key : x.key.split('|', 1)[0];
  const story = storyHref({ artist: artistNorm });
  const item = x.kind === 'artist'
    ? { kind: x.kind, artist: x.name, origin: 'unowned' as const }
    : { kind: x.kind, artist: x.artist ?? '', title: x.name, origin: 'unowned' as const };
  const name = x.kind === 'artist' ? x.name : tf('discover.wish.by', { title: x.name, artist: x.artist ?? '' });
  return (
    <Line
      label={x.kind === 'artist' ? <Link className="link-action" to={story}>{x.name}</Link> : <span data-px="label">{x.name}</span>}
      hint={x.kind === 'artist' ? undefined : <>
        <Link className="link-action" to={story}>{x.artist}</Link>
        {x.artist_in_library && <>{' · '}{t('discover.unowned.artistOwned')}</>}
      </>}>
      <span className="inline-flex flex-wrap items-center justify-end gap-2">
        <NumLink text={count(x.plays, 'play')} to={numHref('discover.unowned_plays', x.params)} of={tf('discover.unowned.playsOf', { name: x.name })} />
        <WishButton wishes={wishes} wish={x.wish} item={item} name={name} />
      </span>
    </Line>
  );
}

// --- missing tracks -------------------------------------------------------------------------------------------------------

const STATES: AlbumState[] = ['gaps', 'not_checked', 'no_match', 'not_found', 'complete'];

/** "3:41" from milliseconds. */
function length(ms: number | null): string | null {
  if (!ms) return null;
  const s = Math.round(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

/** /discover/tracks: every owned album against its MusicBrainz release, the missing tracks each addable to the wishlist. */
export function TracksPageView() {
  const [reload, setReload] = useState(0);
  const load = useGet<TracksPage>('/api/discover/tracks', reload);
  const d = load.state === 'ok' ? load.data : null;
  const wishes = useWish(d?.wished ?? [], () => setReload((n) => n + 1));
  return (
    <Page>
      <ModuleHead module="D" screen={t('discover.tracks.title')} back lede={t('discover.tracks.lede')} />
      {load.state === 'loading' && !d && <Waiting text={t('discover.tracks.loading')} />}
      {load.state === 'failed' && <Problem title={t('discover.tracks.failed')} body={t('discover.failedBody')} />}
      {d && <TracksBody d={d} wishes={wishes} />}
    </Page>
  );
}

function TracksBody({ d, wishes }: { d: TracksPage; wishes: Wishes }) {
  const c = d.counts;
  const gaps = d.albums.filter((a) => a.state === 'gaps');
  const others = d.albums.filter((a) => a.state !== 'gaps' && a.state !== 'complete');
  const job = d.job;
  return (
    <>
      <StatGrid>
        <StatTile label={t('discover.tracks.missing')} value={fmt(c.missing)} accent="accent"
          sub={tMaybe(`unit.track.${c.missing === 1 ? 'one' : 'other'}`)} to={numHref('discover.gaps')} />
        {STATES.map((s) => (
          <StatTile key={s} label={t(`discover.tracks.state.${s}` as StringKey)} value={fmt(c[s])}
            sub={tMaybe(`unit.album.${c[s] === 1 ? 'one' : 'other'}`)} to={numHref('discover.albums', { state: s })} />
        ))}
      </StatGrid>
      <Section title={t('discover.tracks.how')} flush>
        <Pad>
          <p className="text-15">
            <span data-px="setting">{tf('discover.tracks.job', { label: job.label, when: job.when })}</span>
            {job.last && <>{' · '}<Px kind="date">{tf('discover.tracks.lastRun', { at: unixUtc(job.last.started_at, t('time.utc')), note: job.last.note })}</Px></>}
          </p>
          {!job.owned && <div data-px="label"><Note>{t('discover.tracks.notOwned')}</Note></div>}
          {!d.musicbrainz && <Note>{t('discover.mbOff')}</Note>}
          <div data-px="rule"><Note>{d.rules.albums}</Note></div>
          <div data-px="rule"><Note>{d.rules.gaps}</Note></div>
          <div data-px="rule"><Note>{d.rules.job}</Note></div>
          {wishes.field}
        </Pad>
      </Section>
      {gaps.length === 0 ? <Section title={t('discover.tracks.state.gaps')}><Pad><p>{t('discover.tracks.noGaps')}</p></Pad></Section>
        : gaps.map((a) => <GapAlbum key={a.album_key} a={a} wishes={wishes} />)}
      {others.length > 0 && (
        <Section title={t('discover.tracks.unchecked')} flush
          action={<Onward to={numHref('discover.albums', { state: 'no_match' })} label={t('px.about')} />}>
          <Rows label={t('discover.tracks.unchecked')}>
            {others.map((a) => (
              <Line key={a.album_key} label={<Link className="link-action" to={albumHref(a.album_key)}>{a.album}</Link>}
                hint={<span data-px="label">{a.artist}</span>}>
                <StatusBadge state={a.state === 'not_checked' ? 'needs' : 'off'} label={t(`discover.tracks.state.${a.state}` as StringKey)} />
              </Line>
            ))}
          </Rows>
        </Section>
      )}
    </>
  );
}

/** An album with tracks missing: what it has, what its release has, and each missing track. */
function GapAlbum({ a, wishes }: { a: AlbumCheck; wishes: Wishes }) {
  return (
    <Section title={a.album} flush
      action={<NumLink text={tf('discover.tracks.ofRelease', { n: count(a.missing, 'track'), of: fmt(a.tracks_release ?? 0) })}
        to={numHref('discover.gaps', { album_key: a.album_key })} of={tf('discover.tracks.missingOn', { album: a.album })} />}>
      <Pad>
        <p className="text-15">
          <Link className="link-action" to={albumHref(a.album_key)}>{tf('discover.tracks.inLibrary', { artist: a.artist })}</Link>
          {a.release_title && a.release_title !== a.album && <>{' · '}<span data-px="label">{tf('discover.tracks.release', { title: a.release_title })}</span></>}
        </p>
      </Pad>
      <Rows label={tf('discover.tracks.missingOn', { album: a.album })}>
        {a.gaps.map((g) => (
          <Line key={`${g.disc}-${g.position}`} label={<span data-px="label">{g.title}</span>}
            hint={<Px kind="fact">{[tf('discover.tracks.position', { disc: g.disc, n: g.number ?? String(g.position ?? '') }), length(g.length_ms)].filter(Boolean).join(' · ')}</Px>}>
            <WishButton wishes={wishes} wish={g.wish} name={tf('discover.wish.by', { title: g.title, artist: g.artist })}
              item={{ kind: 'track', artist: g.artist, title: g.title, album: g.album, mbid: g.recording, origin: 'gaps' }} />
          </Line>
        ))}
      </Rows>
    </Section>
  );
}

// --- the wishlist ---------------------------------------------------------------------------------------------------------

/** /discover/wishlist: what's on it, and every change with its reason and its undo. */
export function WishlistPageView() {
  const [reload, setReload] = useState(0);
  const load = useGet<WishlistPage>(WISHLIST_API, reload);
  const d = load.state === 'ok' ? load.data : null;
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const why = reason.trim();
  const send = async (url: string, body: object, what: string) => {
    setBusy(true);
    const r = await wishPost(url, { ...body, reason: why });
    setBusy(false);
    if (r.ok) {
      toast({ title: r.data.note });
      setReload((n) => n + 1);
    } else toast({ title: tf('discover.wish.refused', { name: what }), body: failure(r, t('discover.wish.refusedBody')), tone: 'error' });
  };
  return (
    <Page>
      <ModuleHead module="D" screen={t('discover.wishlist.title')} back lede={t('discover.wishlist.lede')} />
      {load.state === 'loading' && !d && <Waiting text={t('discover.wishlist.loading')} />}
      {load.state === 'failed' && <Problem title={t('discover.wishlist.failed')} body={t('discover.failedBody')} />}
      {d && (
        <>
          <StatGrid>
            <StatTile label={t('discover.wishlist.on')} value={fmt(d.total)} accent="accent"
              sub={tMaybe(`unit.entry.${d.total === 1 ? 'one' : 'other'}`)} to={numHref('discover.wishlist')} />
            {KINDS.map((k) => (
              <StatTile key={k} label={t(`discover.wishlist.kind.${k}` as StringKey)} value={fmt(d.kinds[k])}
                sub={tMaybe(`unit.${UNIT[k]}.${d.kinds[k] === 1 ? 'one' : 'other'}`)} to={numHref('discover.wishlist', { kind: k })} />
            ))}
          </StatGrid>
          <Section title={t('discover.wish.title')} flush>
            <Pad>
              <TextField label={t('discover.wishlist.reason')} value={reason} onChange={setReason} hint={t('discover.wishlist.reasonHint')} />
              <div data-px="rule"><Note>{d.rules.wishlist}</Note></div>
              <p className="text-15">
                {t('discover.wishlist.addFrom')}{' '}
                <Link className="link-action" to={UNOWNED}>{t('discover.unowned.title')}</Link>{' · '}
                <Link className="link-action" to={TRACKS}>{t('discover.tracks.title')}</Link>{' · '}
                <Link className="link-action" to="/discover#out-now">{t('discover.releases.title')}</Link>
              </p>
            </Pad>
          </Section>
          <Section title={t('discover.wishlist.on')} flush
            action={d.total > 0 ? <Onward to={numHref('discover.wishlist')} label={t('px.about')} /> : undefined}>
            {d.items.length === 0 ? <Pad><p>{t('discover.wishlist.empty')}</p></Pad> : (
              <Rows label={t('discover.wishlist.on')}>
                {d.items.map((w) => {
                  const name = w.kind === 'artist' ? w.artist : tf('discover.wish.by', { title: w.title ?? '', artist: w.artist });
                  return (
                    <Line key={w.key} label={<Link className="link-action" to={storyHref({ artist: w.key.split(':', 2)[1].split('|', 1)[0] })}>{name}</Link>}
                      hint={<>
                        {t(`discover.wishlist.kind.${w.kind}` as StringKey)}{' · '}
                        <Link className="link-action" to={numHref('discover.wishlist', { origin: w.origin })}>{t(`discover.wishlist.origin.${w.origin}` as StringKey)}</Link>{' · '}
                        <Px kind="date">{unixUtc(w.added_at, t('time.utc'))}</Px><br /><Px kind="label">{w.reason}</Px>
                      </>}>
                      <Button variant="secondary" size="sm" disabled={!why || busy}
                        onClick={() => send(`${WISHLIST_API}/remove`, { key: w.key }, name)} aria-label={tf('discover.wishlist.removeName', { name })}>
                        {t('discover.wishlist.remove')}
                      </Button>
                    </Line>
                  );
                })}
              </Rows>
            )}
          </Section>
          <Section title={t('discover.wishlist.changes')} flush
            action={d.changes_total > 0 ? <NumLink text={count(d.changes_total, 'change')} to={numHref('discover.wishlist_changes')} of={t('discover.wishlist.changes')} /> : undefined}>
            <Pad><div data-px="rule"><Note>{d.rules.changes}</Note></div></Pad>
            {d.changes.length === 0 ? <Pad><p>{t('discover.wishlist.noChanges')}</p></Pad> : (
              <Rows label={t('discover.wishlist.changes')}>
                {d.changes.map((c) => <ChangeLine key={c.id} c={c} busy={busy} why={why}
                  undo={() => send(`${WISHLIST_API}/undo/${c.id}`, {}, tf('discover.wishlist.change', { id: c.id }))} />)}
              </Rows>
            )}
          </Section>
        </>
      )}
    </Page>
  );
}

/** One change: what it did, when and why; Undo, unless it was undone already. */
function ChangeLine({ c, busy, why, undo }: { c: WishChange; busy: boolean; why: string; undo: () => void }) {
  return (
    <Line
      label={<span data-px="id">{tf(`discover.wishlist.action.${c.action}` as StringKey, { id: c.id, what: c.what, of: c.undoes ?? '' })}</span>}
      hint={<><Px kind="date">{unixUtc(c.at, t('time.utc'))}</Px><br /><Px kind="label">{c.reason}</Px></>}>
      {c.undone_by ? <Px kind="id">{tf('discover.wishlist.undoneBy', { id: c.undone_by })}</Px> : (
        <Button variant="secondary" size="sm" disabled={!why || busy} onClick={undo}
          aria-label={tf('discover.wishlist.undoName', { id: c.id })}>{t('discover.wishlist.undo')}</Button>
      )}
    </Line>
  );
}
