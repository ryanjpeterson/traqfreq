import { Navigate } from 'react-router-dom';
import { Columns, Page, Section } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { NumLink, Px } from '@/components/NumLink';
import { TagLink } from '@/components/TagLink';
import { StoryLink } from '@/components/StoryLink';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf, type StringKey } from '@/copy/t';
import { numHref, type NumParams } from '@/app/numbers';
import { useGet } from '@/app/api';
import { albumHref, artistHref, trackHref } from '@/app/entities';
import { count, fmt } from '@/app/history';
import {
  params, soundApi, spelledApi, spellingApi, tagHref,
  type SoundKind, type SoundTagPage, type Spelled, type SpellingPage,
} from '@/app/tags';
import { Line, Note, Pad, Rows, Waiting } from './blocks';
import { Failed, OffsetPager } from './Tags';
import { TrackItems, trackArt, useTrackLayout } from './TrackItems';

/** TX4: every kind of tag a page (docs/specs/px-every-number.md, "A tag's page"): an analyzer style's or mood's
 *  page (the tracks keeping it, its numbers, the genre a style names, kept together, artists and albums) and a Plex
 *  spelling's (a spelling that makes a tag opens that tag's page at its spellings; a junk one has its own). */

const NARROW = ['also', 'artist_key', 'album_key'] as const;

/** A style's or mood's page, /tags/style/<name> or /tags/mood/<name> (`also`, `artist_key`, `album_key` narrow its
 *  tracks as its numbers do, so a number's rows open here). */
export function SoundTag({ kind, name, query }: { kind: SoundKind; name: string; query: string }) {
  const p = params(query);
  const q = new URLSearchParams();
  for (const k of NARROW) if (p.get(k)) q.set(k, p.get(k)!);
  const offset = Number(p.get('offset') ?? 0) || 0;
  if (offset) q.set('offset', String(offset));
  const qs = q.toString() ? `?${q.toString()}` : '';
  const load = useGet<SoundTagPage>(soundApi(kind, name, qs));
  const d = load.state === 'ok' ? load.data : null;
  return (
    <Page>
      <ModuleHead module="T" screen={d ? d.tag.name : name} back lede={t(`tags.kind.${kind}` as StringKey)} />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed why={t(`tags.${kind}.notFound` as StringKey)} />}
      {d && <SoundBody d={d} kind={kind} narrow={Object.fromEntries(NARROW.filter((k) => p.get(k)).map((k) => [k, p.get(k)!]))} />}
    </Page>
  );
}

function SoundBody({ d, kind, narrow }: { d: SoundTagPage; kind: SoundKind; narrow: Record<string, string> }) {
  const name = d.tag.name;
  const base: NumParams = { [kind]: name };
  const [layout, layoutSwitch] = useTrackLayout(`tag-${kind}`);
  const here = (o: number) => {
    const q = new URLSearchParams({ ...narrow, ...(o ? { offset: String(o) } : {}) }).toString();
    return `/tags/${kind}/${encodeURIComponent(name)}${q ? `?${q}` : ''}`;
  };
  const r = d.related;
  return (
    <>
      {kind === 'style' && <StoryLink subject={{ style: name }} />}
      {d.genre && (
        <Section title={t('tags.style.genreLabel')}>
          <p className="text-15">
            {tf('tags.style.genre', { s: name })}{' '}
            <TagLink k={d.genre.key} name={d.genre.name} hash="sound" />
          </p>
        </Section>
      )}

      <Section title={t('tags.page.numbers')} flush>
        <Rows label={t('tags.page.numbers')}>
          <Line label={<NumLink to={numHref('tags.sound_tracks', { ...base, ...narrow })} text={count(d.numbers.tracks, 'track')} of={name} />} hint={<Px kind="rule">{d.rules.tracks}</Px>} />
          {d.numbers.plays !== null
            ? <Line label={<NumLink to={numHref('tags.sound_plays', { ...base, ...narrow })} text={count(d.numbers.plays, 'play')} of={name} />} hint={<Px kind="rule">{d.rules.plays}</Px>} />
            : <Line label={t('tags.page.noHistory')} />}
        </Rows>
        {(d.also || d.artist_key != null || d.album_key != null) && (
          <Pad><NumLink to={`/tags/${kind}/${encodeURIComponent(name)}`} text={tf('tags.kind.all', { s: name })} /></Pad>
        )}
      </Section>

      <Section title={t('tags.kind.tracks')} flush>
        <Pad><div className="flex flex-wrap items-center justify-between gap-2"><Note><Px kind="rule">{`${t('rows.rule')}: ${d.rules.tracks}.`}</Px></Note>{d.items.length > 0 && layoutSwitch}</div></Pad>
        {d.items.length === 0 ? <Pad><p>{t('tags.rows.none')}</p></Pad> : (
          <TrackItems layout={layout} items={d.items.map((x, i) => ({
            key: x.rating_key, position: d.offset + i + 1, title: x.title || t('rows.untitled'), to: trackHref(x.rating_key),
            subtitle: [x.artist || t('rows.unknown'), x.album].filter(Boolean).join(' · '), facts: count(x.plays, 'play'),
            imageUrl: trackArt(x.rating_key),
          }))} />
        )}
        <Pad><OffsetPager total={d.total} limit={d.limit} offset={d.offset} href={here} /></Pad>
      </Section>

      <h2 className="h-section">{t('tags.rel.title')}</h2>
      <Section title={t('tags.rel.togetherTracks')} flush>
        {r.together.length === 0 ? <Pad><p>{t('tags.rel.noTogether')}</p></Pad> : (
          <Rows label={t('tags.rel.togetherTracks')}>
            {r.together.map((x) => (
              <Line key={x.key} label={<TagLink kind={kind} k={x.name} />} hint={<Px kind="fact">{tf('tags.rel.score', { s: x.score.toFixed(2) })}</Px>}>
                <NumLink to={numHref('tags.sound_tracks', { ...base, also: x.name })} text={tf('tags.rel.togetherN', { n: count(x.shared, 'track') })} of={`${name}, ${x.name}`} />
              </Line>
            ))}
          </Rows>
        )}
        <Pad><Note><Px kind="rule">{`${d.rules.together}.`}</Px></Note></Pad>
      </Section>
      <Columns>
        <Section title={t('tags.rel.artistsPlays')} flush>
          {r.artists.by_plays.length === 0 ? <Pad><p>{t('tags.rel.noPlays')}</p></Pad> : (
            <Rows label={t('tags.rel.artistsPlays')}>
              {r.artists.by_plays.map((a) => (
                <Line key={a.artist_key} label={<NumLink to={artistHref(a.artist_key)} text={a.name} />}>
                  <NumLink to={numHref('tags.sound_plays', { ...base, artist_key: a.artist_key, name: a.name })} text={count(a.plays, 'play')} of={`${a.name}, ${name}`} />
                </Line>
              ))}
            </Rows>
          )}
        </Section>
        <Section title={t('tags.rel.albums')} flush>
          {r.albums.length === 0 ? <Pad><p>{t('tags.rel.noPlays')}</p></Pad> : (
            <Rows label={t('tags.rel.albums')}>
              {r.albums.map((a) => (
                <Line key={a.album_key} label={<NumLink to={albumHref(a.album_key)} text={a.title} />} hint={a.artist}>
                  <NumLink to={numHref('tags.sound_plays', { ...base, album_key: a.album_key, name: `${a.title} · ${a.artist}` })} text={count(a.plays, 'play')} of={`${a.title}, ${name}`} />
                </Line>
              ))}
            </Rows>
          )}
        </Section>
      </Columns>
      <Pad><Note><Px kind="rule">{`${d.rules.artists}. ${d.rules.albums}.`}</Px></Note></Pad>
    </>
  );
}

/** A Plex spelling's page, /tags/spelling/<raw>: one that makes a tag opens that tag's page at the spelling. */
export function SpellingTag({ raw }: { raw: string }) {
  const load = useGet<SpellingPage>(spellingApi(raw));
  const d = load.state === 'ok' ? load.data : null;
  if (d?.opens) return <Navigate replace to={`${tagHref(d.opens.key)}#spelling-${d.opens.spelling}`} />;
  return (
    <Page>
      <ModuleHead module="T" screen={raw} back lede={t('tags.kind.spelling')} />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed why={t('tags.spelling.notFound')} />}
      {d && <SpellingBody d={d} />}
    </Page>
  );
}

const OFS = ['albums', 'artists', 'tracks'] as const;

function SpellingBody({ d }: { d: SpellingPage }) {
  const n = d.numbers ?? { albums: 0, artists: 0, tracks: 0 };
  return (
    <>
      <Section title={t('tags.spelling.rule')} flush>
        {(d.junk ?? []).length === 0 ? <Pad><p>{t('tags.spelling.noTag')}</p></Pad> : (
          <Rows label={t('tags.spelling.rule')}>
            {(d.junk ?? []).map((j) => (
              <Line key={j.id} label={j.label} hint={j.why ? <Px kind="rule">{j.why}</Px> : undefined}><StatusBadge state="off" label={t('tags.spelling.dropped')} /></Line>
            ))}
          </Rows>
        )}
        <Pad><Note><Px kind="rule">{`${d.rules?.spellings ?? ''}.`}</Px></Note></Pad>
      </Section>
      <Section title={t('tags.page.numbers')} flush>
        <Rows label={t('tags.page.numbers')}>
          {OFS.map((of) => (
            <Line key={of} label={<NumLink to={numHref('tags.spelling', { raw: d.raw, of: of === 'albums' ? undefined : of })}
              text={count(n[of], of === 'albums' ? 'album' : of === 'artists' ? 'artist' : 'track')} of={d.raw} />} />
          ))}
        </Rows>
        <Pad><Note><Px kind="rule">{`${d.rules?.spelling ?? ''}.`}</Px></Note></Pad>
      </Section>
      {OFS.filter((of) => n[of] > 0).map((of) => <SpelledRows key={of} raw={d.raw} of={of} />)}
    </>
  );
}

function SpelledRows({ raw, of }: { raw: string; of: typeof OFS[number] }) {
  const load = useGet<Spelled>(spelledApi(raw, of));
  const d = load.state === 'ok' ? load.data : null;
  const title = t(`tags.spelling.${of}` as StringKey);
  return (
    <div id={of} className="scroll-mt-24">
      <Section title={title} flush>
        {load.state === 'loading' && <Pad><Waiting text={t('rows.loading')} /></Pad>}
        {d && (
          <Rows label={title}>
            {d.items.map((x) => (
              <Line key={x.album_key ?? x.artist_key ?? x.rating_key}
                label={of === 'albums' ? <NumLink to={albumHref(x.album_key!)} text={x.title || t('rows.untitled')} />
                  : of === 'artists' ? <NumLink to={artistHref(x.artist_key!)} text={x.name || t('rows.unknown')} />
                    : <NumLink to={trackHref(x.rating_key!)} text={x.title || t('rows.untitled')} />}
                hint={of === 'albums' ? x.artist ?? undefined : of === 'tracks' ? [x.artist, x.album].filter(Boolean).join(' · ') : undefined} />
            ))}
          </Rows>
        )}
        {d && d.total > d.items.length && (
          <Pad><NumLink to={numHref('tags.spelling', { raw, of: of === 'albums' ? undefined : of })} text={tf('tags.spelling.more', { n: fmt(d.total - d.items.length) })} /></Pad>
        )}
      </Section>
    </div>
  );
}
