import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { KeyValue, List, Page, Pager, Section, SectionMark, ViewSwitch } from '@/components/ui/kit';
import { TrackRow } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { TagLink } from '@/components/TagLink';
import { NumLink } from '@/components/NumLink';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { albumHref, artistHref } from '@/app/entities';
import { count, fmt } from '@/app/history';
import { MODULE_SECTION, badge } from '@/app/modules';
import { tagAlbumsNum, tagArtistsNum, tagListNum } from '@/app/numbers';
import {
  LADDER_API, TAGS_MAP, TAGS_PROPOSALS, TAG_SETS, tagHref, TAG_SHOWS, albumsApi, albumsHref, artistsApi, artistsHref, listHref, params, shown,
  type CheckRow, type Ladder, type TagAlbums, type TagArtists, type TagNode, type TagSet, type TagShow,
} from '@/app/tags';
import { Tally, TagsGateCard } from './gates';
import { Parts } from './History';
import { Px } from '@/components/NumLink';
import { libraryNum } from '@/app/numbers';
import { TracksCheckCard } from './TagsTracks';
import { Line, Links, MoreToggle, Note, Onward, Pad, Problem, Rows, Waiting } from './blocks';

/** T20 on jimbo-ui (T31f): the ladder, the tags behind its summary, the albums and artists behind a tag's numbers. */

/** Can't read the tags: the state in words (F4) and why. */
export function Failed({ why }: { why?: string }) {
  return <Problem title={t('tags.failed')} body={why ?? t('tags.failedWhy')} />;
}

/** TAGS' mark, for its numbered rows. */
/** The TAGS mark: its code (T3) is the module's name, not a number (PX: a label). */
export const tagsMark = () => <span data-px="label"><SectionMark section={MODULE_SECTION.T} code={badge('T')} size="sm" /></span>;

/** A broad tag's ladder key from its name (TX5: the list names it as a link). */
const broadKey = (l: Ladder, name: string) => Object.values(l.nodes).find((x) => x.name === name)?.key ?? name.toLowerCase();

const names = (l: Ladder, keys: string[]) => keys.map((k) => l.nodes[k]?.name ?? k).join(', ');

/** Why a tag sits where it does, in one line (B3): its parents and the rule, its spellings, its notes. */
export function tagWhy(l: Ladder, n: TagNode): string {
  const parts: string[] = [];
  if (n.root) parts.push(n.in_use ? t('tags.why.root') : t('tags.why.rootUnused'));
  else if (!n.broad) parts.push(t('tags.why.alone'));
  else if (n.parents.length === 1 && l.nodes[n.parents[0]]?.root) parts.push(tf('tags.why.broad', { p: names(l, n.parents) }));
  else parts.push(tf(n.parents.length > 1 ? 'tags.why.heads' : 'tags.why.head', { p: names(l, n.parents) }));
  if (n.rung !== null) parts.push(tf('tags.why.rung', { n: n.rung }));
  if (n.variants.length > 1) parts.push(tf('tags.why.spellings', { s: n.variants.join(', ') }));
  if (n.other_heads.length) parts.push(tf('tags.why.other', { s: n.other_heads.join(', ') }));
  if (n.niche) parts.push(t('tags.why.niche'));
  return parts.join(' · ');
}

/** A tag's numbers, each opening its rows (F1). */
function Numbers({ n }: { n: TagNode }) {
  return (
    <Links>
      <NumLink to={tagAlbumsNum(n.key)} text={tf('tags.num.albums', { n: count(n.albums, 'album') })} of={n.name} />
      {n.below > 0 && <NumLink to={tagAlbumsNum(n.key, 'under')} text={tf('tags.num.under', { n: count(n.under, 'album') })} of={n.name} />}
      {n.root && n.missing !== null && <NumLink to={tagAlbumsNum(n.key, 'missing')} text={tf('tags.num.missing', { n: count(n.missing, 'album') })} of={n.name} />}
      <NumLink to={tagArtistsNum(n.key)} text={tf('tags.num.artists', { n: count(n.artists, 'artist') })} of={n.name} />
    </Links>
  );
}

/** One tag on the ladder, with the rungs below it behind a toggle. Shared children show under each parent. */
function Rung({ l, k, from }: { l: Ladder; k: string; from?: string }) {
  const n = l.nodes[k];
  const [open, setOpen] = useState(false);
  const also = from ? n.parents.filter((p) => p !== from) : [];
  return (
    <div role="listitem" className="min-w-0 space-y-1.5 py-3 pl-4" data-tag={n.key}>
      <div className="min-w-0 space-y-1 pr-4">
        <p className="text-15 font-semibold break-words"><TagLink k={n.key} name={n.name} /></p>
        {/* The tag's rung and spellings are its own facts (PX). */}
        <div data-px="fact"><Note>{`${tagWhy(l, n)}${also.length > 0 ? ` · ${tf('tags.why.also', { p: names(l, also) })}` : ''}`}</Note></div>
        <Numbers n={n} />
        {n.children.length > 0 && (
          // The toggle shows the rungs below, the rows of its count (PX: a pager).
          <span data-px="pager"><MoreToggle open={open} onToggle={() => setOpen(!open)} of={n.name}
            label={tf(open ? 'tags.hideBelow' : 'tags.showBelow', { n: n.children.length })} /></span>
        )}
      </div>
      {open && (
        <Rows label={tf('tags.belowOf', { tag: n.name })}>
          {n.children.map((c) => <Rung key={c} l={l} k={c} from={k} />)}
        </Rows>
      )}
    </div>
  );
}

function family(f: CheckRow['ladder']): string {
  return f ? tf('tags.check.family', { albums: count(f.albums, 'album'), tagged: fmt(f.tagged), missing: fmt(f.missing ?? 0),
    children: count(f.children.length, 'tag') }) : t('tags.check.absent');
}

const matchBadge = (ok: boolean) => <StatusBadge state={ok ? 'ready' : 'needs'} label={t(ok ? 'compare.match' : 'compare.differs')} />;

function CheckRows({ rows, label }: { rows: CheckRow[]; label: string }) {
  return (
    <Rows label={label}>
      {rows.map((r) => (
        <Line key={r.key} label={<NumLink to={albumsHref(r.key, 'under')} text={r.tag} />}
          hint={<><span className="block">{tf('tags.check.ours', { v: family(r.ladder) })}</span><span className="block">{tf('tags.check.theirs', { v: family(r.jimbodj) })}</span></>}>
          {matchBadge(r.matches)}
        </Line>
      ))}
    </Rows>
  );
}

/** The ladder next to jimbo-dj's families: its rules run here, and its own stored run (gate check 1). */
export function LadderCheckCard({ l }: { l: Ladder }) {
  const c = l.check;
  const [open, setOpen] = useState(false);
  const ok = (rows: CheckRow[]) => rows.filter((r) => r.matches).length;
  return (
    <Section title={t('tags.check.label')} flush
      action={<StatusBadge state={c.passed ? 'ready' : 'needs'} label={t(c.passed ? 'compare.passed' : 'compare.notPassed')} />}>
      <Rows label={t('tags.check.label')}>
        <Line label={<Tally k="tags.check.rules" vars={{ m: fmt(ok(c.rules.rows)), n: count(c.rules.rows.length, 'broadTag') }} to={tagListNum('roots')} />} hint={<Px kind="rule">{c.rules.source}</Px>}>
          {matchBadge(c.rules.matches)}
        </Line>
        <Line label={<Tally k="tags.check.ends" vars={{ m: fmt(c.ends.ok), n: count(c.ends.tags, 'ladder') }} to={tagListNum('tags')} />} hint={<Px kind="rule">{c.ends.rule}</Px>}>
          {matchBadge(c.ends.matches)}
        </Line>
        {c.stored ? (
          <Line label={<Tally k="tags.check.stored" vars={{ m: fmt(ok(c.stored.rows)), n: count(c.stored.rows.length, 'broadTag') }} to={tagListNum('roots')} />}
            hint={<Px kind="rule">{`${c.stored.source} · ${t(c.stored.fresh ? 'compare.fresh' : 'compare.stale')}`}</Px>}>
            <StatusBadge state={c.stored.matches ? 'ready' : c.stored.fresh ? 'needs' : 'off'}
              label={t(c.stored.matches ? 'compare.match' : c.stored.fresh ? 'compare.differs' : 'compare.differsStale')} />
          </Line>
        ) : <Line label={t('tags.check.noStored')} />}
      </Rows>
      <Pad>
        <div data-px="pager"><MoreToggle open={open} onToggle={() => setOpen(!open)} label={tf(open ? 'tags.check.hide' : 'tags.check.show', { n: c.rules.rows.length })} /></div>
      </Pad>
      {open && <CheckRows rows={c.rules.rows} label={t('tags.check.rulesList')} />}
      {open && c.stored && <CheckRows rows={c.stored.rows} label={t('tags.check.storedList')} />}
    </Section>
  );
}

const SUMMARY: Record<TagShow, (s: Ladder['summary']) => string> = {
  tags: (s) => tf('tags.sum.tags', { n: count(s.tags, 'tag') }),
  roots: (s) => tf('tags.sum.roots', { n: count(s.roots, 'broadTag') }),
  deepest: (s) => tf('tags.sum.deepest', { n: fmt(s.deepest) }),
  shared: (s) => tf('tags.sum.shared', { n: count(s.shared, 'tag') }),
  alone: (s) => tf('tags.sum.alone', { n: count(s.alone, 'tag') }),
};

/** TAGS (T20): every genre tag in use on its rungs, broad to specific, with jimbo-dj's rules. */
export function Tags() {
  const load = useGet<Ladder>(LADDER_API);
  return (
    <Page>
      <ModuleHead module="T" screen={t('tags.sub')} lede={t('tags.intro')} />
      {load.state === 'loading' && <Waiting text={t('tags.loading')} />}
      {load.state === 'failed' && <Failed />}
      {load.state === 'ok' && <LadderBody l={load.data} />}
    </Page>
  );
}

function LadderBody({ l }: { l: Ladder }) {
  const s = l.summary;
  return (
    <>
      <Section title={t('tags.sum.label')} flush>
        <Rows label={t('tags.sum.label')}>
          {/* Each count opens its number page; the deepest rung is a rung, not a count, so it opens its tags. */}
          {TAG_SHOWS.map((k) => <Line key={k} label={<NumLink to={k === 'deepest' ? listHref(k) : tagListNum(k)} text={SUMMARY[k](s)} />} />)}
        </Rows>
        <Pad><Note><Parts k="tags.sum.note" vars={{ albums: <NumLink to={libraryNum('library.albums')} text={count(s.albums, 'album')} />,
          artists: <NumLink to={libraryNum('library.artists')} text={count(s.artists, 'artist')} />,
          junk: <Px kind="rule">{count(s.junk, 'tag')}</Px> }} /></Note></Pad>
      </Section>
      <TagsGateCard />
      <Section title={t('tags.map.card.label')}>
        <div className="space-y-3">
          <p className="text-15">{t('tags.map.card.body')}</p>
          <Onward to={TAGS_MAP} label={t('tags.map.open')} />
        </div>
      </Section>
      <LadderCheckCard l={l} />
      <TracksCheckCard />
      <Section title={t('tags.prop.card.label')}>
        <div className="space-y-3">
          <p className="text-15">{t('tags.prop.card.body')}</p>
          <Onward to={TAGS_PROPOSALS} label={t('tags.prop.card.open')} />
        </div>
      </Section>
      <Section title={t('tags.ladder')} flush>
        <Pad><Note><Px kind="rule">{`${t('tags.rule.parent')}: ${l.rules.parent}.`}</Px></Note></Pad>
        {l.roots.length === 0 ? <Pad><p>{t('tags.none')}</p></Pad> : (
          <Rows label={t('tags.ladder')}>{l.roots.map((k) => <Rung key={k} l={l} k={k} />)}</Rows>
        )}
      </Section>
      {l.alone.length > 0 && (
        <Section title={t('tags.alone')} flush>
          <Pad><Note><Px kind="rule">{`${l.rules.alone}.`}</Px></Note></Pad>
          <Rows label={t('tags.alone')}>{l.alone.map((k) => <Rung key={k} l={l} k={k} />)}</Rows>
        </Section>
      )}
    </>
  );
}

/** The rows total (opening its number page, PX) and the rule that selected them (W3). */
function RowsRule({ total, unit, rule, about }: { total: number; unit: 'album' | 'artist'; rule: string; about: string | null }) {
  return (
    <div className="space-y-1">
      <p className="text-15"><NumLink to={about} text={tf('tags.rows.total', { n: count(total, unit) })} /></p>
      <Note>{`${t('rows.rule')}: ${rule}.`}</Note>
    </div>
  );
}

/** The tags behind a summary number. */
export function TagList({ query }: { query: string }) {
  const raw = params(query).get('show');
  const show: TagShow = TAG_SHOWS.includes(raw as TagShow) ? (raw as TagShow) : 'tags';
  const load = useGet<Ladder>(LADDER_API);
  return (
    <Page>
      <ModuleHead module="T" screen={load.state === 'ok' ? SUMMARY[show](load.data.summary) : t('tags.list.sub')} back />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed />}
      {load.state === 'ok' && (
        <>
          <Note>{`${t('rows.rule')}: ${t(`tags.list.rule.${show}` as StringKey)}.`}</Note>
          {show !== 'deepest' && <div className="controls"><Onward to={tagListNum(show)} label={t('px.about')} /></div>}
          {/* PX (TX3): each tag opens its page and its albums their number; its rank and its rung are its own facts. */}
          <List bare>
            {shown(load.data, show).map((n, i) => (
              <KeyValue key={n.key}
                label={<><span data-px="rank">{`${i + 1}. `}</span><TagLink k={n.key} name={n.name} /></>}
                hint={<><span className="block">{n.broad ? <TagLink k={broadKey(load.data, n.broad)} name={n.broad} /> : t('tags.noBroad')}</span><span className="block" data-px="fact">{tagWhy(load.data, n)}</span></>}>
                <NumLink to={tagAlbumsNum(n.key, 'under')} text={count(n.under, 'album')} of={n.name} />
              </KeyValue>
            ))}
          </List>
        </>
      )}
    </Page>
  );
}

/** The kit's Pager over a rows page that pages by offset. */
export function OffsetPager({ total, limit, offset, href }: { total: number; limit: number; offset: number; href: (o: number) => string }) {
  const navigate = useNavigate();
  return (
    <Pager page={Math.floor(offset / limit) + 1} totalPages={Math.ceil(total / limit)} total={total} pageSize={limit}
      onPage={(p) => navigate(href((p - 1) * limit))} />
  );
}

/** The albums behind a tag's number: carrying it, under it, or missing it (a broad tag). */
export function TagAlbumRows({ query }: { query: string }) {
  const p = params(query);
  const tag = p.get('tag') ?? '';
  const set = (TAG_SETS.includes(p.get('set') as TagSet) ? p.get('set') : 'carries') as TagSet;
  const offset = Number(p.get('offset') ?? 0) || 0;
  const load = useGet<TagAlbums>(albumsApi(tag, set, offset));
  const d = load.state === 'ok' ? load.data : null;
  return (
    <Page>
      <ModuleHead module="T" screen={d ? tf(`tags.albums.${set}` as StringKey, { tag: d.tag.name }) : t('tags.albums.sub')} back />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed />}
      {d && (
        <>
          <nav aria-label={t('tags.albums.sets')} className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <ViewSwitch current={albumsHref(d.tag.key, set)}
              options={TAG_SETS.filter((s) => s !== 'missing' || d.tag.root).map((s) => ({ to: albumsHref(d.tag.key, s), label: t(`tags.set.${s}` as StringKey) }))} />
            <NumLink to={artistsHref(d.tag.key)} text={t('tags.set.artists')} of={d.tag.name} />
            <NumLink to={tagHref(d.tag.key)} text={t('tags.page.open')} of={d.tag.name} />
          </nav>
          <RowsRule total={d.total} unit="album" rule={d.rule} about={tagAlbumsNum(d.tag.key, set)} />
          <div className="controls"><Onward to={tagAlbumsNum(d.tag.key, set)} label={t('px.about')} /></div>
          {d.items.length === 0 ? <p>{t('tags.rows.none')}</p> : (
            <List>
              {d.items.map((a, i) => (
                <TrackRow key={a.album_key} position={d.offset + i + 1} mark={tagsMark()} title={a.title || t('rows.untitled')} to={albumHref(a.album_key)}
                  subtitle={[a.artist || t('rows.unknown'), a.year].filter(Boolean).join(' · ')}
                  detail={[a.tags.length ? tf('tags.rows.albumTags', { s: a.tags.join(', ') }) : t('tags.rows.noTags'),
                    a.carries ? tf('tags.rows.carries', { tag: d.tag.name }) : '',
                    a.via.length ? tf('tags.rows.via', { s: a.via.join(', ') }) : ''].filter(Boolean).join(' · ')}
                  showLabel={t('kit.why.show')} hideLabel={t('kit.why.hide')} />
              ))}
            </List>
          )}
          <OffsetPager total={d.total} limit={d.limit} offset={d.offset} href={(o) => albumsHref(d.tag.key, set, o)} />
        </>
      )}
    </Page>
  );
}

/** The artists whose Plex artist genres name a tag. */
export function TagArtistRows({ query }: { query: string }) {
  const p = params(query);
  const tag = p.get('tag') ?? '';
  const offset = Number(p.get('offset') ?? 0) || 0;
  const load = useGet<TagArtists>(artistsApi(tag, offset));
  const d = load.state === 'ok' ? load.data : null;
  return (
    <Page>
      <ModuleHead module="T" screen={d ? tf('tags.artists.title', { tag: d.tag.name }) : t('tags.artists.sub')} back />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed />}
      {d && (
        <>
          <Links><NumLink to={albumsHref(d.tag.key)} text={t('tags.artists.toAlbums')} /></Links>
          <RowsRule total={d.total} unit="artist" rule={d.rule} about={tagArtistsNum(d.tag.key)} />
          <div className="controls"><Onward to={tagArtistsNum(d.tag.key)} label={t('px.about')} /></div>
          {d.items.length === 0 ? <p>{t('tags.rows.none')}</p> : (
            <List>
              {d.items.map((a, i) => (
                <TrackRow key={a.artist_key} position={d.offset + i + 1} mark={tagsMark()} title={a.name || t('rows.unknown')} to={artistHref(a.artist_key)}
                  subtitle={count(a.albums, 'album')}
                  detail={a.tags.length ? tf('tags.rows.artistTags', { s: a.tags.join(', ') }) : t('tags.rows.noTags')}
                  showLabel={t('kit.why.show')} hideLabel={t('kit.why.hide')} />
              ))}
            </List>
          )}
          <OffsetPager total={d.total} limit={d.limit} offset={d.offset} href={(o) => artistsHref(d.tag.key, o)} />
        </>
      )}
    </Page>
  );
}
