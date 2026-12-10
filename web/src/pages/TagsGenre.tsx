import { Fragment, useState, type ReactNode } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { BarChart, Columns, LinkChips, Page, Section, ViewSwitch } from '@/components/ui/kit';
import { LineMap } from '@/components/LineMap';
import { ModuleHead } from '@/components/ModuleHead';
import { NumLink, Px } from '@/components/NumLink';
import { TagLink } from '@/components/TagLink';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf, tfParts, tMaybe, type StringKey } from '@/copy/t';
import { historyNum, numHref, tagAlbumsNum, tagArtistsNum, tagTracksNum } from '@/app/numbers';
import { useGet } from '@/app/api';
import { albumHref, artistHref, playsHref, trackHref } from '@/app/entities';
import { count, dayLabel, fmt, monthLabel } from '@/app/history';
import { wrappedHref } from '@/app/periods';
import { playlistHref } from '@/app/playlists';
import { MODULE_SECTION, badge } from '@/app/modules';
import {
  MAP_API, TAGS_MAP, albumsHref, artistsHref, listHref, params, proposalsHref,
  tagApi, tagHref, tagTracksApi, tagTracksHref,
  type GenreMapData, type MapLine, type Movement, type RelChip, type Station, type TagPageData, type TagTracksPage,
} from '@/app/tags';
import { Label, Line, Links, MoreToggle, Note, Onward, Pad, Rows, Waiting } from './blocks';
import { Failed, OffsetPager, tagsMark } from './Tags';
import { TrackItems, trackArt, useTrackLayout } from './TrackItems';

/** T23 on jimbo-ui (T31f): a page per tag, the genre map with its movements, the tracks behind a tag. The P4 gate
 *  card is `gates.tsx`'s, shared with SETUP. */

/** A number opening its rows (F1); PX (TX4): a zero opens its page too, which says it has no rows. */
function Num({ to, text, of }: { to: string; text: string; of?: string; n?: number }) {
  return <NumLink to={to} text={text} of={of} />;
}

// --- a tag's page -----------------------------------------------------------------------------------------

/** One tag (T23): where it sits, how it got its name, its numbers, plays and sound, and its movements. */
export function TagPage({ tagKey }: { tagKey: string }) {
  const load = useGet<TagPageData>(tagApi(tagKey));
  const d = load.state === 'ok' ? load.data : null;
  return (
    <Page>
      <ModuleHead module="T" screen={d ? d.name : t('tags.page.sub')} back
        actions={<NumLink to={TAGS_MAP} text={t('tags.map.back')} />} />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed why={t('tags.page.notFound')} />}
      {d && <TagBody d={d} />}
    </Page>
  );
}

function broadLine(d: TagPageData): string {
  if (d.junk) return tf('tags.page.junk', { rule: d.junk.label });
  if (!d.broad) return t('tags.page.alone');
  if (d.root) return t('tags.page.root');
  const r = d.broad_rule;
  if (r?.how === 'override') return tf('tags.page.override', { b: r.broad, m: r.match ?? '' });
  if (r?.how === 'family') return tf('tags.page.family', { b: r.broad, f: r.family ?? '', m: r.match ?? '' });
  return tf('tags.page.broad', { b: d.broad });
}

/** PX (TX5): a heading whose count's rows are listed on this page: the count opens them (an in-page anchor). */
function TfLink({ k, n, to }: { k: StringKey; n: string; to: string }) {
  return <>{tfParts<ReactNode>(k, { n: <NumLink text={n} to={to} /> }).map((x, i) => <Fragment key={i}>{x}</Fragment>)}</>;
}

function TagBody({ d }: { d: TagPageData }) {
  const n = d.numbers;
  const name = d.name;
  return (
    <>
      {d.junk && (
        <Section title={t('tags.page.junkLabel')} action={<StatusBadge state="off" label={d.junk.label} />}>
          {d.junk.why ? <p className="text-15" data-px="rule">{d.junk.why}</p> : <Note>{d.junk.label}</Note>}
        </Section>
      )}

      <Section title={t('tags.page.where')} flush>
        <Pad><p>{broadLine(d)}</p></Pad>
        {d.ladders.length > 0 && (
          <Pad>
            {/* PX: the count opens its rows, the ladders listed right below it. */}
            <Label><TfLink k="tags.page.ladders" n={count(d.ladders.length, 'ladder')} to={`${tagHref(d.key)}#ladders`} /></Label>
            <ul id="ladders" className="scroll-mt-24 space-y-2" aria-label={t('tags.page.laddersList')}>
              {d.ladders.map((path) => (
                <li key={path.map((x) => x.key).join('|')}>
                  <ol className="flex flex-wrap items-center gap-x-2 gap-y-1" aria-label={tf('tags.page.ladder', { s: path.map((x) => x.name).join(', ') })}>
                    {path.map((x, i) => (
                      <li key={x.key} className="flex items-center gap-2">
                        {i > 0 && <span aria-hidden="true" className="meta">›</span>}
                        {x.key === d.key ? <strong>{x.name}</strong> : <TagLink k={x.key} name={x.name} />}
                      </li>
                    ))}
                  </ol>
                </li>
              ))}
            </ul>
            {d.rung !== null && <Note><Px kind="rule">{`${tf('tags.why.rung', { n: d.rung })}. ${d.rules.ladders}.`}</Px></Note>}
          </Pad>
        )}
        {d.children.length > 0 && (
          <>
            <Pad><Label><TfLink k="tags.page.children" n={count(d.children.length, 'tag')} to={`${tagHref(d.key)}#below`} /></Label></Pad>
            <div id="below" className="scroll-mt-24" />
            <Rows label={t('tags.page.childrenList')}>
              {d.children.map((c) => (
                <Line key={c.key} label={<TagLink k={c.key} name={c.name} />} hint={c.parents > 1 ? t('tags.page.shared') : undefined}>
                  <Num to={albumsHref(c.key, c.children ? 'under' : 'carries')} n={c.under} text={count(c.under, 'album')} of={c.name} />
                </Line>
              ))}
            </Rows>
          </>
        )}
        {d.other_heads.length > 0 && <Pad><Note>{tf('tags.why.other', { s: d.other_heads.join(', ') })}</Note></Pad>}
      </Section>

      <Section title={t('tags.page.numbers')} flush>
        <Rows label={t('tags.page.numbers')}>
          <NumLine text={tf('tags.num.albums', { n: count(n.albums, 'album') })} rule={t('tags.page.rule.carries')} to={tagAlbumsNum(d.key)} n={n.albums} of={name} />
          {d.below > 0 && <NumLine text={tf('tags.num.under', { n: count(n.under, 'album') })} rule={t('tags.page.rule.under')} to={tagAlbumsNum(d.key, 'under')} n={n.under} of={name} />}
          {n.missing !== null && <NumLine text={tf('tags.num.missing', { n: count(n.missing, 'album') })} rule={t('tags.page.rule.missing')} to={tagAlbumsNum(d.key, 'missing')} n={n.missing} of={name} />}
          <NumLine text={tf('tags.num.artists', { n: count(n.artists, 'artist') })} rule={t('tags.page.rule.artists')} to={tagArtistsNum(d.key)} n={n.artists} of={name} />
          <NumLine text={tf('tags.page.tracks', { n: count(n.tracks, 'track') })} rule={d.rules.tracks} to={tagTracksNum(d.key)} n={n.tracks} of={name} />
          {n.plays !== null
            ? <NumLine text={tf('tags.page.plays', { n: count(n.plays, 'play') })} rule={d.rules.plays} to={tagTracksNum(d.key, true)} n={n.plays} of={name} />
            : <Line label={t('tags.page.noHistory')} />}
        </Rows>
      </Section>

      <div id="sound" className="scroll-mt-24">
      <Section title={t('tags.page.sound')} flush>
        <Rows label={t('tags.page.sound')}>
          <NumLine text={tf('tags.page.soundAlbums', { n: count(n.sound, 'album') })} rule={d.rules.sound} to={tagAlbumsNum(d.key, 'sound')} n={n.sound} of={name} />
        </Rows>
        {d.profile ? (
          <>
            <Pad><Label>{tf('tags.page.profile', { n: count(d.profile.plays ?? 0, 'play') })}</Label></Pad>
            <Rows label={t('tags.page.profileList')}>
              {Object.entries(d.profile).filter(([k]) => k !== 'plays').map(([k, v]) => (
                <Line key={k} label={tMaybe(`tags.profile.${k}`) ?? k}>
                  <span className="text-15 tabular-nums">{k === 'loudness_lufs' ? tf('unit.lufs', { n: v }) : String(v)}</span>
                </Line>
              ))}
            </Rows>
          </>
        ) : <Pad><p>{t('tags.page.noProfile')}</p></Pad>}
        <Pad><Note><Px kind="rule">{`${d.rules.profile}.`}</Px></Note></Pad>
      </Section>
      </div>

      <Section title={t('tags.page.name')} flush>
        {d.spellings.length === 0 ? <Pad><p>{t('tags.page.noSpellings')}</p></Pad> : (
          <Rows label={t('tags.page.name')}>
            {d.spellings.map((s, i) => (
              <Line key={s.raw} label={<span id={`spelling-${i}`} data-px="label" className="scroll-mt-24">{s.raw}</span>}
                hint={[s.same ? t('tags.page.asIs') : '', s.split ? t('tags.page.split') : '',
                  s.rules.length ? tf('tags.page.rules', { s: s.rules.map((r) => r.label).join(', ') }) : ''].filter(Boolean).join(' · ') || undefined} />
            ))}
          </Rows>
        )}
        <Pad>
          {d.issues.length > 0 && (
            <Links>
              {d.issues.map((i) => (
                <NumLink key={i.kind} to={proposalsHref('kind', i.kind)} text={tf('tags.page.issue', { k: tMaybe(`tags.page.issue.${i.kind}`) ?? i.kind })} />
              ))}
            </Links>
          )}
          <Note><Px kind="rule">{`${d.rules.spellings}.`}</Px></Note>
        </Pad>
      </Section>

      <Section title={t('tags.page.movements')} flush>
        {d.movements.length === 0 ? <Pad><p>{t('tags.page.noMovements')}</p></Pad>
          : d.movements.map((m) => <MovementBlock key={m.id} m={m} here={d.key} />)}
        <Pad><Note><Px kind="rule">{`${d.rules.movement}.`}</Px></Note></Pad>
      </Section>

      {d.related && <Related d={d} />}
    </>
  );
}

// --- TX4: a tag's related parts ----------------------------------------------------------------------------

const chips = (xs: RelChip[]) => xs.map((x) => ({ to: tagHref(x.key), label: x.name, sub: count(x.albums, 'album') }));

function ChipPart({ label, items }: { label: string; items: RelChip[] }) {
  if (items.length === 0) return null;
  return <div className="space-y-2"><Label>{label}</Label><LinkChips items={chips(items)} /></div>;
}

/** The tag's related items (TX4, spec "A tag's page"): neighbours on the ladder, its movements, the tags carried by the
 *  same albums, its artists, albums, playlists and periods, each with its rule. */
function Related({ d }: { d: TagPageData }) {
  const r = d.related;
  const nb = r.neighbours;
  const name = d.name;
  const p = r.periods;
  return (
    <>
      <h2 className="h-section">{t('tags.rel.title')}</h2>
      <Columns>
        <Section title={t('tags.rel.neighbours')}>
          <div className="space-y-3">
            <ChipPart label={t('tags.rel.parents')} items={nb.parents} />
            <ChipPart label={t('tags.rel.children')} items={nb.children} />
            <ChipPart label={t('tags.rel.siblings')} items={nb.siblings} />
            {nb.siblings_total > nb.siblings.length && nb.siblings_of && (
              <Onward to={tagHref(nb.siblings_of.key)} label={tf('tags.rel.allSiblings', { n: fmt(nb.siblings_total) })} of={nb.siblings_of.name} />
            )}
            {nb.parents.length + nb.children.length + nb.siblings.length === 0 && <p>{t('tags.rel.noNeighbours')}</p>}
            <Note><Px kind="rule">{`${d.rules.neighbours}.`}</Px></Note>
          </div>
        </Section>

        <Section title={t('tags.rel.movement')}>
          <div className="space-y-3">
            {r.movement.length === 0 ? <p>{t('tags.page.noMovements')}</p>
              : r.movement.map((m) => <ChipPart key={m.id} label={m.name} items={m.tags.filter((x) => x.in_use)} />)}
          </div>
        </Section>
      </Columns>

      <Section title={t('tags.rel.together')} flush>
        {r.together.length === 0 ? <Pad><p>{t('tags.rel.noTogether')}</p></Pad> : (
          <Rows label={t('tags.rel.together')}>
            {r.together.map((x) => (
              <Line key={x.key} label={<TagLink k={x.key} name={x.name} />}
                hint={<Px kind="fact">{tf('tags.rel.score', { s: x.score.toFixed(2) })}</Px>}>
                <NumLink to={tagAlbumsNum(d.key, 'carries', { also: x.key })} text={tf('tags.rel.togetherN', { n: count(x.shared, 'album') })} of={`${name}, ${x.name}`} />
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
                  <NumLink to={numHref('tags.plays', { tag: d.key, artist_key: a.artist_key, name: a.name })} text={count(a.plays, 'play')} of={`${a.name}, ${name}`} />
                </Line>
              ))}
            </Rows>
          )}
        </Section>
        <Section title={t('tags.rel.artistsAlbums')} flush>
          {r.artists.by_albums.length === 0 ? <Pad><p>{t('tags.rel.noAlbums')}</p></Pad> : (
            <Rows label={t('tags.rel.artistsAlbums')}>
              {r.artists.by_albums.map((a) => (
                <Line key={a.artist_key} label={<NumLink to={artistHref(a.artist_key)} text={a.name} />}>
                  <NumLink to={tagAlbumsNum(d.key, 'carries', { artist_key: a.artist_key, name: a.name })} text={count(a.albums, 'album')} of={`${a.name}, ${name}`} />
                </Line>
              ))}
            </Rows>
          )}
        </Section>
      </Columns>
      <Pad><Note><Px kind="rule">{`${d.rules.artists}.`}</Px></Note></Pad>

      <Section title={t('tags.rel.albums')} flush>
        {r.albums.length === 0 ? <Pad><p>{t('tags.rel.noPlays')}</p></Pad> : (
          <Rows label={t('tags.rel.albums')}>
            {r.albums.map((a) => (
              <Line key={a.album_key} label={<NumLink to={albumHref(a.album_key)} text={a.title} />} hint={a.artist}>
                <NumLink to={numHref('tags.plays', { tag: d.key, album_key: a.album_key, name: `${a.title} · ${a.artist}` })} text={count(a.plays, 'play')} of={`${a.title}, ${name}`} />
              </Line>
            ))}
          </Rows>
        )}
        <Pad><Note><Px kind="rule">{`${d.rules.albums}.`}</Px></Note></Pad>
      </Section>

      <Section title={t('tags.rel.playlists')} flush>
        {r.playlists.length === 0 ? <Pad><p>{t('tags.rel.noPlaylists')}</p></Pad> : (
          <Rows label={t('tags.rel.playlists')}>
            {r.playlists.map((x) => (
              <Line key={x.ref} label={<NumLink to={playlistHref(x.ref)} text={x.title} />} hint={t(`tags.rel.how.${x.how}` as StringKey)}>
                <NumLink to={playlistHref(x.ref)} text={tf('tags.rel.held', { n: fmt(x.held), all: count(x.live, 'track'), s: `${x.share}%` })} of={x.title} />
              </Line>
            ))}
          </Rows>
        )}
        <Pad><Note><Px kind="rule">{`${d.rules.playlists}.`}</Px></Note></Pad>
      </Section>

      <Section title={t('tags.rel.periods')}>
        <div className="space-y-3">
          {!p ? <p>{t('tags.page.noHistory')}</p> : p.years.length === 0 ? <p>{t('tags.rel.noPlays')}</p> : (
            <>
              <div data-px="axis"><BarChart title={t('tags.rel.periods')} direction="vertical" format={(n) => fmt(n)}
                items={p.years.map((y) => ({ id: String(y.year), label: String(y.year), value: y.plays, to: historyNum({ tag: d.key, period: String(y.year) }) }))} /></div>
              <Links>
                {p.first && <NumLink to={wrappedHref(p.first)} text={tf('tags.rel.first', { d: dayLabel(p.first) })} />}
                {p.busiest && <NumLink to={historyNum({ tag: d.key, period: p.busiest.month })} text={tf('tags.rel.busiest', { m: monthLabel(p.busiest.month), n: count(p.busiest.plays, 'play') })} of={name} />}
                {p.best && p.best.share != null && <NumLink to={historyNum({ period: String(p.best.year) })} text={tf('tags.rel.share', { s: `${p.best.share}%`, y: String(p.best.year) })} />}
              </Links>
            </>
          )}
          <Note><Px kind="rule">{`${d.rules.periods}.`}</Px></Note>
        </div>
      </Section>
    </>
  );
}

function NumLine({ text, rule, to, n, of }: { text: string; rule: string; to: string; n: number; of: string }) {
  return <Line label={<Num to={to} n={n} text={text} of={of} />} hint={<Px kind="rule">{rule}</Px>} />;
}

/** A movement across the lines: what it is, the broad tags it crosses, and its tags. */
function MovementBlock({ m, here, title = true }: { m: Movement; here?: string; title?: boolean }) {
  // PX (TX5): the movement's counts are its tags, listed right below (an in-page anchor).
  const at = `${useLocation().pathname}#mov-${m.id}`;
  return (
    <div className="divide-etched">
      <Pad>
        {title && <h3 className="text-17 font-semibold break-words">{m.name}</h3>}
        {m.about && <p data-px="label">{m.about}</p>}
        <Note>{tfParts<ReactNode>('tags.mov.across', { b: m.broads.join(', '), n: <NumLink text={fmt(m.in_use)} to={at} />, all: <NumLink text={count(m.tags.length, 'tag')} to={at} /> })
          .map((x, i) => <Fragment key={i}>{x}</Fragment>)}</Note>
      </Pad>
      <div id={`mov-${m.id}`} className="scroll-mt-24" />
      <Rows label={tf('tags.mov.tags', { m: m.name })}>
        {m.tags.map((x) => (
          <Line key={x.key}
            label={x.key === here ? <strong>{x.name}</strong> : x.in_use ? <TagLink k={x.key} name={x.name} /> : x.name}
            hint={[x.broad ? tf('tags.mov.line', { b: x.broad }) : t('tags.noBroad'), x.in_use ? '' : t('tags.mov.notInUse')].filter(Boolean).join(' · ')}>
            {x.in_use && <Num to={albumsHref(x.key)} n={x.albums} text={count(x.albums, 'album')} of={x.name} />}
          </Line>
        ))}
      </Rows>
    </div>
  );
}

// --- the tracks behind a tag's tracks and plays -------------------------------------------------------------

export function TagTrackRows({ query }: { query: string }) {
  const p = params(query);
  const tag = p.get('tag') ?? '';
  const sort = p.get('sort') === 'album' ? 'album' : 'plays';
  const offset = Number(p.get('offset') ?? 0) || 0;
  const load = useGet<TagTracksPage>(tagTracksApi(tag, sort, offset));
  const d = load.state === 'ok' ? load.data : null;
  const [layout, layoutSwitch] = useTrackLayout('tag-tracks');
  return (
    <Page>
      <ModuleHead module="T" screen={d ? tf('tags.tracksPage.title', { tag: d.tag.name }) : t('tags.tracksPage.sub')}
        back={{ to: tagHref(tag), label: d?.tag.name ?? t('tags.page.sub') }} />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed why={t('tags.page.notFound')} />}
      {d && (
        <>
          <nav aria-label={t('tags.tracksPage.sorts')}>
            <ViewSwitch current={tagTracksHref(d.tag.key, d.sort)}
              options={(['plays', 'album'] as const).map((s) => ({ to: tagTracksHref(d.tag.key, s), label: t(`tags.tracksPage.sort.${s}` as StringKey) }))} />
          </nav>
          <div className="space-y-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-15">{tfParts('tags.tracksPage.total', {
                n: <NumLink to={tagTracksNum(d.tag.key)} text={count(d.total, 'track')} />,
                p: <NumLink to={tagTracksNum(d.tag.key, true)} text={count(d.plays, 'play')} />,
              }).map((x, i) => <Fragment key={i}>{x}</Fragment>)}</p>
              {d.items.length > 0 && layoutSwitch}
            </div>
            <Note><Px kind="rule">{`${t('rows.rule')}: ${d.rule}. ${d.plays_rule}.`}</Px></Note>
            <div className="controls"><Onward to={tagTracksNum(d.tag.key)} label={t('px.about')} /></div>
          </div>
          {d.items.length === 0 ? <p>{t('tags.rows.none')}</p> : (
            <TrackItems layout={layout} items={d.items.map((r, i) => ({
              key: r.rating_key, position: d.offset + i + 1, title: r.title || t('rows.untitled'), to: trackHref(r.rating_key),
              subtitle: [r.artist || t('rows.unknown'), r.album].filter(Boolean).join(' · '), facts: count(r.plays, 'play'),
              imageUrl: trackArt(r.rating_key),
            }))} />
          )}
          {d.items.some((r) => r.plays > 0) && (
            <Links>
              {d.items.filter((r) => r.plays > 0).slice(0, 5).map((r) => (
                <NumLink key={r.rating_key} to={playsHref(`track=${r.rating_key}`)} text={tf('tags.tracksPage.listens', { t: r.title || t('rows.untitled'), n: count(r.plays, 'play') })} />
              ))}
            </Links>
          )}
          <OffsetPager total={d.total} limit={d.limit} offset={d.offset} href={(o) => tagTracksHref(d.tag.key, d.sort, o)} />
        </>
      )}
    </Page>
  );
}

// --- the genre map -----------------------------------------------------------------------------------------

const DRAWN_STOPS = 8; // stops drawn per line (the list below has every station)
const SHOWN = 8;       // first-rung stations shown before "Show all"

/** The genre map (T23): the whole ladder as lines, one per broad tag; the movements across them. */
export function GenreMap() {
  const load = useGet<GenreMapData>(MAP_API);
  return (
    <Page>
      <ModuleHead module="T" screen={t('tags.map.title')} back lede={t('tags.map.intro')} />
      {load.state === 'loading' && <Waiting text={t('tags.loading')} />}
      {load.state === 'failed' && <Failed />}
      {load.state === 'ok' && <MapBody m={load.data} />}
    </Page>
  );
}

function MapBody({ m }: { m: GenreMapData }) {
  const s = m.summary;
  const names = new Map(m.movements.map((x) => [x.id, x.name]));
  const summary = tf('tags.map.summary', {
    n: fmt(m.lines.length),
    lines: m.lines.map((l) => tf('tags.map.summaryLine', { name: l.name, albums: count(l.under, 'album'), tags: count(l.tags, 'tag') })).join('; ') || t('map.none'),
    alone: count(m.alone.length, 'tag'), movements: fmt(m.movements.length),
  });
  return (
    <>
      <Section title={t('tags.map.sumLabel')} flush>
        <Rows label={t('tags.map.sumLabel')}>
          <Line label={<Num to={listHref('roots')} n={s.lines} text={tf('tags.map.sum.lines', { n: fmt(s.lines) })} />} />
          <Line label={<Num to={listHref('tags')} n={s.tags} text={tf('tags.sum.tags', { n: count(s.tags, 'tag') })} />} />
          <Line label={<Num to={listHref('shared')} n={s.shared} text={tf('tags.sum.shared', { n: count(s.shared, 'tag') })} />} />
          <Line label={<Num to={listHref('alone')} n={s.alone} text={tf('tags.sum.alone', { n: count(s.alone, 'tag') })} />} />
          <Line label={<Link to="#gm-movements" reloadDocument className="link-action underline underline-offset-4">{tf('tags.map.sum.movements', { n: fmt(s.movements) })}</Link>} />
        </Rows>
      </Section>

      <Section title={t('tags.map.drawing')}>
        <div className="space-y-2">
          {/* The drawing and its spoken summary: the counts are on the cards below and in the summary above (PX: axis). */}
          <div data-px="axis"><LineMap drawing="genres" summary={summary} lines={m.lines.map((l) => ({
            id: l.key, name: l.name, on: l.under > 0, section: MODULE_SECTION.T, code: badge('T'),
            stops: l.stations.slice(0, DRAWN_STOPS).map((st) => st.movements.length > 0),
          }))} /></div>
          <Note><Px kind="rule">{`${m.rules.line}.`}</Px></Note>
        </div>
      </Section>

      <h2 className="h-section">{t('tags.map.lines')}</h2>
      <Columns>
        {m.lines.map((l) => <LineCard key={l.key} l={l} names={names} />)}
      </Columns>

      <div id="gm-movements" className="space-y-3">
        <h2 className="h-section">{t('tags.map.movements')}</h2>
        <Note><Px kind="rule">{`${m.rules.movement}.`}</Px></Note>
        {m.movements.length === 0 ? <p>{t('tags.map.noMovements')}</p> : (
          <Columns>
            {m.movements.map((x) => <Section key={x.id} title={x.name} flush><MovementBlock m={x} title={false} /></Section>)}
          </Columns>
        )}
      </div>

      {m.alone.length > 0 && <Alone alone={m.alone} />}
    </>
  );
}

function LineCard({ l, names }: { l: MapLine; names: Map<string, string> }) {
  const [all, setAll] = useState(false);
  const shown = all ? l.stations : l.stations.slice(0, SHOWN);
  return (
    <Section flush title={<span className="inline-flex min-w-0 items-center gap-2">{tagsMark()}<TagLink k={l.key} name={l.name} /></span>}
      action={l.under ? undefined : <StatusBadge state="off" label={t('tags.map.empty')} />}>
      <Pad>
        <Links>
          <Num to={albumsHref(l.key, 'under')} n={l.under} text={tf('tags.num.under', { n: count(l.under, 'album') })} of={l.name} />
          {l.missing !== null && <Num to={albumsHref(l.key, 'missing')} n={l.missing} text={tf('tags.num.missing', { n: count(l.missing, 'album') })} of={l.name} />}
        </Links>
        {l.stations.length === 0 ? <p>{t('tags.map.noStations')}</p> : (
          <ul className="space-y-2 border-l-4 border-section-3-mark pl-3" aria-label={tf('tags.map.stationsOf', { line: l.name })}>
            {shown.map((st) => <StationItem key={st.key} st={st} names={names} />)}
          </ul>
        )}
        {l.stations.length > SHOWN && (
          <div><MoreToggle open={all} onToggle={() => setAll(!all)} of={l.name} label={tf(all ? 'tags.map.fewer' : 'tags.map.all', { n: l.stations.length })} /></div>
        )}
      </Pad>
    </Section>
  );
}

function StationItem({ st, names }: { st: Station; names: Map<string, string> }) {
  const notes: string[] = [];
  if (st.also.length) notes.push(tf('tags.why.also', { p: st.also.join(', ') }));
  if (st.movements.length) notes.push(tf('tags.map.inMovement', { m: st.movements.map((id) => names.get(id) ?? id).join(', ') }));
  return (
    <li className="min-w-0 space-y-1" data-station={st.key} data-interchange={st.movements.length ? 'true' : undefined}>
      <p className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-15">
        <span aria-hidden="true" className={st.movements.length ? 'size-3 shrink-0 rounded-xs bg-foreground' : 'size-3 shrink-0 rounded-xs border-2 border-foreground'} />
        <TagLink k={st.key} name={st.name} />
        <Num to={albumsHref(st.key, st.stations.length ? 'under' : 'carries')} n={st.under} text={count(st.under, 'album')} of={st.name} />
      </p>
      {notes.length > 0 && <Note>{notes.join(' · ')}</Note>}
      {st.stations.length > 0 && (
        <ul className="space-y-2 pl-5" aria-label={tf('tags.belowOf', { tag: st.name })}>
          {st.stations.map((c) => <StationItem key={c.key} st={c} names={names} />)}
        </ul>
      )}
    </li>
  );
}

function Alone({ alone }: { alone: GenreMapData['alone'] }) {
  const [all, setAll] = useState(false);
  const shown = all ? alone : alone.slice(0, 12);
  return (
    <Section title={t('tags.alone')} flush>
      <Rows label={t('tags.alone')}>
        {shown.map((a) => (
          <Line key={a.key} label={<TagLink k={a.key} name={a.name} />}>
            <Num to={albumsHref(a.key)} n={a.albums} text={count(a.albums, 'album')} of={a.name} />
          </Line>
        ))}
      </Rows>
      {alone.length > 12 && (
        <Pad><div><MoreToggle open={all} onToggle={() => setAll(!all)} label={tf(all ? 'tags.map.fewer' : 'tags.map.all', { n: alone.length })} /></div></Pad>
      )}
    </Section>
  );
}
