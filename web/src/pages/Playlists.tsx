import { Fragment, useState, type ReactNode } from 'react';
import { useLocation } from 'react-router-dom';
import { Columns, List, Page, Section, SectionMark } from '@/components/ui/kit';
import { ProgressBar, Stepper } from '@/components/ui/feedback';
import { ConditionGroup, type ConditionChip, type ConditionRow } from '@/components/ui/forms';
import { TrackRow } from '@/components/jimbo-pending/TrackRow';
import { JunctionDrawing } from '@/components/JunctionDrawing';
import { ModuleHead } from '@/components/ModuleHead';
import { NumLink, Px } from '@/components/NumLink';
import { Parts } from './History';
import { TagLink, type TagKind } from '@/components/TagLink';
import { copiesNum, numHref, playlistNum } from '@/app/numbers';
import { StatusBadge, type StatusState } from '@/components/StatusBadge';
import { t, tf, tfParts, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { MODULE_SECTION, badge } from '@/app/modules';
import { trackHref } from '@/app/entities';
import { formatUtc } from '@/app/time';
import {
  JUNCTION_PATH, PLAYLISTS_PATH, copiesApi, count, junctionApi, junctionHref, kindName, playlistApi,
  playlistHref, reachApi, reachRowsApi, reachRowsHref, rowsApi, serverName, sourceRowsHref, treeQuery,
  type Condition, type Copies, type CopyRows, type Group, type Line as LineData, type LineRows, type Lines, type Node,
  type PlaylistList, type PlaylistPage, type PlaylistRow, type Reach, type ReachLine, type ReachRows as ReachRowsData,
  type Picked, type ReachTag, type Source, type Stop, type Switch, type TrackRow as TrackRowData, type Transition, type Which,
} from '@/app/playlists';
import { AskBox } from './JunctionAsk';
import { SaveCard, SwitchControls } from './PlaylistWrites';
import { PlaylistJobsCard, PlaylistJobsGateCard } from './PlaylistJobs';
import { Line, Note, Onward, Pad, Problem, Rows, Waiting } from './blocks';
import { TrackItems, thumbWhy, trackArt, useTrackLayout } from './TrackItems';

/** T24: PLAYLISTS (P5), the Junction preview: jimbo-dj's saved playlists, their three switches and their lines,
 *  read-only. Every count opens its rows (W3). T25: what the lines pick now (the Junction: its drawing, list view and
 *  read-only levers), any tree at /library/junction?b=…, and how many tracks have a copy on each switch's server.
 *  T26: rooted to roaming, how far each line could reach if it followed its tag (a read-only slider, a preview).
 *  T27: the picked tracks in jimbo-dj's flow order, each saying why it is there: its line's conditions met or not,
 *  and its transition from the track before (B3). On jimbo-ui from T31f. */

export function Failed({ why }: { why?: string }) {
  return <Problem title={t('playlists.failed')} body={why ?? t('playlists.failedWhy')} />;
}

/** LIBRARY's mark, for PLAYLISTS' numbered rows. */
/** A count with nothing behind it is plain text; any other opens its rows (F1). */
/** PX (TX2): a saved playlist's number opens its number page; a tree in the URL (the Junction) still opens its rows. */
const numOrRows = (src: Source, line: string, which: Which = 'count', path = '') =>
  ('ref' in src ? playlistNum(src.ref, line, which, path) : sourceRowsHref(src, line, which, path));

// PX (TX5): a zero opens its page too. `n` stays for the callers' sake.
const Count = ({ n, to, text, of }: { n: number; to: string; text?: string; of?: string }) =>
  <NumLink to={to} text={text ?? count(n, 'track')} of={of} />;

// --- the switches -------------------------------------------------------------------------------------------

function switchState(s: Switch): { state: StatusState; label: string } {
  if (s.from === 'P6') return { state: 'off', label: t('playlists.switch.p6') };
  if (s.on && s.error) return { state: 'needs', label: t('playlists.switch.error') };
  return s.on ? { state: 'ready', label: t('playlists.switch.on') } : { state: 'off', label: t('playlists.switch.off') };
}

/** A switch's copies in words: "3 of 4 tracks", or that the server has no snapshot yet. */
function copiesText(c: Copies): string {
  return c.snapshot ? tf('playlists.copies.of', { n: c.count, of: count(c.of, 'track') }) : t('playlists.copies.noSnapshot');
}

/** The three switches in one line (the list): each server with its state in words (F4) and its copies (T25). */
function SwitchLine({ switches, slug }: { switches: Switch[]; slug: string }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      {switches.map((s) => (
        <span key={s.server} className="inline-flex flex-wrap items-center gap-2">
          <Px kind="label"><StatusBadge state={switchState(s).state} label={tf('playlists.switch.summary', { name: serverName(s.server), state: switchState(s).label })} /></Px>
          {s.copies && s.copies.snapshot && (
            <NumLink to={copiesNum(slug, s.server, false)} text={copiesText(s.copies)} of={tf('playlists.copies.on', { name: serverName(s.server) })} />
          )}
        </span>
      ))}
    </div>
  );
}

const reasonName = (r: string) => t(`playlists.reason.${r}` as StringKey) ?? r;

/** One switch's copies on the playlist's page: how many have a copy (their rows) and which don't, and why. */
function CopiesLine({ s, slug }: { s: Switch; slug: string }) {
  const c = s.copies;
  if (!c) return null;
  if (!c.snapshot) return <span className="block">{t('playlists.copies.noSnapshotWhy')}</span>;
  const why = Object.entries(c.reasons).map(([r, n]) => `${reasonName(r)} ${n}`).join(', ');
  const on = tf('playlists.copies.on', { name: serverName(s.server) });
  return (
    <span className="flex flex-wrap gap-x-4">
      <NumLink to={copiesNum(slug, s.server, false)} text={tf('playlists.copies.have', { n: c.count, of: count(c.of, 'track') })} of={on} />
      {c.missing > 0 && <NumLink to={copiesNum(slug, s.server, true)} text={tf('playlists.copies.missing', { n: count(c.missing, 'track'), why })} of={on} />}
    </span>
  );
}

/** The three switches with where each comes from (a playlist's page). */
function SwitchCard({ switches, slug }: { switches: Switch[]; slug: string }) {
  return (
    <Section title={t('playlists.switches')} flush>
      <Rows label={t('playlists.switches')}>
        {switches.map((s) => {
          const st = switchState(s);
          const sub = s.from === 'P6' ? s.rule
            : [t('playlists.switch.jimbodj'), s.pushed_at ? tf('playlists.switch.pushed', { at: formatUtc(new Date(s.pushed_at * 1000).toISOString()) })
              : t('playlists.switch.notPushed'), s.error].filter(Boolean).join(' · ');
          return (
            <Line key={s.server} label={serverName(s.server)} hint={<><span className="block" data-px="date">{sub}</span><CopiesLine s={s} slug={slug} /></>}>
              <Px kind="label"><StatusBadge state={st.state} label={st.label} /></Px>
            </Line>
          );
        })}
      </Rows>
      <Pad>
        <Note><Px kind="label">{t('playlists.switchesNote')}</Px></Note>
        {switches.some((s) => s.copies) && <Note><Px kind="rule">{t('playlists.copies.note')}</Px></Note>}
      </Pad>
    </Section>
  );
}

// --- the list -----------------------------------------------------------------------------------------------

export function Playlists() {
  const load = useGet<PlaylistList>('/api/playlists');
  return (
    <Page>
      <ModuleHead module="L" screen={t('playlists.title')} back lede={<Px kind="label">{t('playlists.intro')}</Px>}
        actions={<Onward to={JUNCTION_PATH} label={t('ask.openAsk')} />} />
      {load.state === 'loading' && <Waiting text={t('playlists.loading')} />}
      {load.state === 'failed' && <Failed why={load.status === 404 ? t('playlists.none') : undefined} />}
      {load.state === 'ok' && <ListBody p={load.data} />}
    </Page>
  );
}

function ListBody({ p }: { p: PlaylistList }) {
  const head = [
    { k: 'count', label: t('playlists.saved'), text: count(p.count, 'playlist') },
    { k: 'with_lines', label: t('playlists.withLines'), text: count(p.with_lines, 'playlist') },
    { k: 'on', label: t('playlists.onPlex'), text: count(p.on.plex, 'playlist') },
    { k: 'stale', label: t('playlists.stale'), text: count(p.stale, 'playlist') },
  ];
  return (
    <>
      <div id="saved" /><Section flush>
        <Rows label={t('playlists.saved')}>
          {head.map((h) => (
            <Line key={h.k} label={h.label} hint={<Px kind="rule">{`${t('playlists.rule')}: ${p.rules[h.k] ?? ''}`}</Px>}>
              {/* PX (TX5): the saved playlists are the rows below, on this page. */}
              <span className="text-15 font-semibold tabular-nums"><NumLink text={h.text} to={`${PLAYLISTS_PATH}#saved`} /></span>
            </Line>
          ))}
        </Rows>
      </Section>
      {p.kinds.map((k) => (
        <Section key={k.kind} title={<>{`${kindName(k.kind)} · `}<NumLink text={count(k.count, 'playlist')} to={`${PLAYLISTS_PATH}#kind-${k.kind}`} /></>} flush>
          <div id={`kind-${k.kind}`}><Rows label={kindName(k.kind)}>
            {k.rows.map((r) => <ListRow key={r.id} r={r} />)}
          </Rows></div>
        </Section>
      ))}
      <PlaylistJobsCard />
      <PlaylistJobsGateCard />
    </>
  );
}

function ListRow({ r }: { r: PlaylistRow }) {
  // PX (TX5): its stored tracks and lines open its page, where they're listed.
  const href = playlistHref(r.slug);
  const sub = <>
    <Parts k="playlists.tracksIn" vars={{ n: <NumLink text={count(r.tracks, 'track')} to={href} /> }} />
    {' · '}{r.lines ? <NumLink text={count(r.lines, 'line')} to={href} /> : t('playlists.noLines')}
    {r.stale && ` · ${t('playlists.staleNote')}`}
  </>;
  return (
    <div role="listitem" className="min-w-0 space-y-1.5 px-4 py-3">
      <p className="text-15 font-semibold break-words"><NumLink to={playlistHref(r.slug)} text={r.name} /></p>
      <Note>{sub}</Note>
      <SwitchLine switches={r.switches} slug={r.slug} />
    </div>
  );
}

// --- one playlist -------------------------------------------------------------------------------------------

const toPlaylists = { to: PLAYLISTS_PATH, label: t('playlists.backLabel') };

export function Playlist({ slug }: { slug: string }) {
  const [reload, setReload] = useState(0);
  const load = useGet<PlaylistPage>(playlistApi(slug), reload);
  if (load.state === 'ok') return <PlaylistBody p={load.data} done={() => setReload((n) => n + 1)} />;
  return (
    <Page>
      <ModuleHead module="L" screen={t('playlists.sub')} back={toPlaylists} />
      {load.state === 'loading' && <Waiting text={t('playlists.loading')} />}
      {load.state === 'failed' && <Failed why={load.status === 404 ? t('playlists.notFound') : undefined} />}
    </Page>
  );
}

const madeBy = (m: string | null) => t(`playlists.madeBy.${m && ['rules', 'filter', 'mix', 'cluster', 'radio'].includes(m) ? m : 'other'}` as StringKey);

function PlaylistBody({ p, done }: { p: PlaylistPage; done: () => void }) {
  const r = p.playlist;
  return (
    <Page>
      <ModuleHead module="L" screen={r.name} back={toPlaylists}
        lede={[kindName(r.kind), `${t('playlists.from')}: ${madeBy(r.made_by)}`, r.stale && t('playlists.staleNote')].filter(Boolean).join(' · ')}
        actions={p.lines ? <Onward to={junctionHref(p.lines.query)} label={t('junction.open')} /> : undefined} />
      {/* PX (TX5): jimbo-dj's own description of the playlist, a fact of it. */}
      {r.summary && <p className="text-15" data-px="fact">{r.summary}</p>}
      {r.switches.some((s) => s.settable)
        ? <SwitchControls switches={r.switches} slug={r.slug} done={done} />
        : <SwitchCard switches={r.switches} slug={r.slug} />}
      {p.lines_error && <Problem title={tf('playlists.linesError', { e: p.lines_error })} />}
      {p.lines && <JunctionView l={p.lines} src={{ ref: r.slug }} />}
      {p.lines && <ReachView tree={p.lines.query} slug={r.slug} />}
      {p.lines && <LinesView l={p.lines} src={{ ref: r.slug }} />}
      <Stored p={p} />
    </Page>
  );
}

function LinesView({ l, src }: { l: Lines; src: Source }) {
  return (
    <div className="space-y-3">
      <h2 className="h-section" id="lines">{t('playlists.lines')}</h2>
      <p className="text-15"><Parts k="playlists.linesSummary" vars={{
        lines: <NumLink text={count(l.lines.length, 'line')} to={`#lines`} />,
        n: <Px kind="setting">{l.n}</Px>,
        total: <NumLink text={count(l.total, 'track')} to={numOrRows(src, '', 'total')} />,
        library: <NumLink text={count(l.library, 'track')} to={numHref('library.tracks')} />,
      }} /></p>
      <Note><Px kind="rule">{`${t('playlists.rule')}: ${l.rules.count}. ${t('playlists.linesNote')}`}</Px></Note>
      <Columns>
        {l.lines.map((x) => <LineCard key={x.id} x={x} n={l.n} src={src} />)}
      </Columns>
    </div>
  );
}

function LineCard({ x, n, src }: { x: LineData; n: number; src: Source }) {
  return (
    <div data-line-card={x.id} className="min-w-0">
      <Section title={lineName(x)} flush>
        <Pad><p data-px="rule">{x.words}</p></Pad>
        <Rows label={`${t('playlists.lineMatches')}, ${lineName(x)}`}>
          {/* PX (TX5): a line's share is a lever, set in jimbo-dj. */}
          <Line label={t('playlists.lineMatches')} hint={<Px kind="setting">{tf('playlists.lineShare', { n: x.share, of: n })}</Px>}>
            <Count n={x.count} to={numOrRows(src, x.id)} of={x.words} />
          </Line>
        </Rows>
        <Pad>
          <p className="eyebrow">{t('playlists.conditions')}</p>
          <Tree node={x.match} src={src} line={x.id} />
        </Pad>
      </Section>
    </div>
  );
}

const OPS: { part: 'all' | 'any' | 'not'; label: StringKey }[] = [
  { part: 'all', label: 'playlists.op.all' }, { part: 'any', label: 'playlists.op.any' }, { part: 'not', label: 'playlists.op.not' },
];

/** A tree as ConditionGroup rows: each group's AND, OR and NOT parts, named in words; `chip` makes each node's chip
 *  (a group's chip carries its own rows, so nesting shows as groups inside groups). */
function treeRows(node: Node, chip: (x: Node) => ConditionChip): ConditionRow[] {
  if (node.type === 'condition') return [{ kind: 'all', title: t('playlists.op.all'), chips: [chip(node)] }];
  return OPS.filter((o) => node[o.part]?.length).map((o) => ({ kind: o.part, title: t(o.label), chips: node[o.part]!.map(chip) }));
}

/** TX4: a style or mood condition's value opens its tag page (jimbo-dj's `genre` condition is an analyzer style). */
const CONDITION_TAG: Record<string, TagKind> = { genre: 'style', style: 'style', mood: 'mood' };
function conditionLabel(x: Condition): ReactNode {
  // PX (TX5): a condition's words are a rule (decade:2010s, 100-110 BPM); a tag in it is a TagLink.
  return <Px kind="rule">{conditionWords(x)}</Px>;
}
function conditionWords(x: Condition): ReactNode {
  const kind = CONDITION_TAG[x.f];
  if (!kind || !x.v) return x.text;
  const at = x.text.toLowerCase().lastIndexOf(x.v.toLowerCase());
  const link = <TagLink kind={kind} k={x.v} name={at >= 0 ? x.text.slice(at, at + x.v.length) : x.v} />;
  if (at < 0) return <>{x.text} {link}</>;
  return <>{x.text.slice(0, at)}{link}{x.text.slice(at + x.v.length)}</>;
}

const groupLabel = (g: Group) => <Px kind="rule">{`${t('playlists.group')}: ${g.words}`}</Px>;

/** A line's conditions, each with its count opening its rows (F8, F1). */
export function Tree({ node, src, line }: { node: Node; src: Source; line: string }) {
  const chip = (x: Node): ConditionChip => x.type === 'condition'
    ? { id: x.path, label: conditionLabel(x), meta: <Count n={x.count} to={numOrRows(src, line, 'count', x.path)} of={x.text} /> }
    : { id: x.path, label: groupLabel(x), meta: <Count n={x.count} to={numOrRows(src, line, 'count', x.path)} of={x.words} />, rows: treeRows(x, chip) };
  return <ConditionGroup rows={treeRows(node, chip)} />;
}

function Stored({ p }: { p: PlaylistPage }) {
  const s = p.stored;
  return (
    <Section title={<>{`${t('playlists.stored')} · `}<NumLink text={count(s.count, 'track')} to="#stored" /></>} plain>
      {/* PX (TX5): the stored tracks are the rows right here. */}
      <div className="space-y-3" id="stored">
        <Note><Parts k="playlists.storedNote" vars={{ live: <NumLink text={count(s.live, 'track')} to="#stored" /> }} />{s.count > s.rows.length && <Px kind="pager">{` ${tf('playlists.storedMore', { n: s.rows.length })}`}</Px>}</Note>
        <TrackList rows={s.rows} />
      </div>
    </Section>
  );
}

/** A playlist's tracks (or the rows behind a Junction number): each with its cover, as rows or tiles (remembered).
 *  `facts`: a short fact per row (the Ask box's closeness); `why`: only where the row needs it to make sense (whether a
 *  server has a copy, and why not). */
export function TrackList({ rows, facts: factsOf, why: whyOf }: {
  rows: TrackRowData[]; facts?: (i: number) => string; why?: (i: number) => string;
}) {
  const [layout, layoutSwitch] = useTrackLayout('playlist-tracks');
  if (rows.length === 0) return null;
  return (
    <div className="space-y-3">
      <div className="flex justify-end">{layoutSwitch}</div>
      <TrackItems layout={layout} items={rows.map((r, i) => ({
        key: `${r.rating_key}-${i}`, position: i + 1, title: r.title, subtitle: [r.artist, r.album].filter(Boolean).join(' · '),
        facts: [factsOf?.(i), r.live ? null : t('playlists.removed')].filter(Boolean).join(' · ') || undefined,
        imageUrl: trackArt(r.rating_key), to: r.live ? trackHref(r.rating_key) : undefined, tileTo: trackHref(r.rating_key),
        ...(whyOf ? { detail: whyOf(i), ...thumbWhy } : {}),
      }))} />
    </div>
  );
}

// --- the Junction (T25) -------------------------------------------------------------------------------------

/** jimbo-dj's cap on tracks by one artist (rules.clean: 1 to 20); the cap's lever shows it out of that. */
const MAX_PER_ARTIST = 20;

const lineName = (x: { id: string; label?: string | null }) => (x.label ? `${tf('playlists.line', { id: x.id })} · ${x.label}` : tf('playlists.line', { id: x.id }));
const pct = (v: number, max: number) => tf('unit.pct', { n: Math.round((100 * v) / Math.max(max, 1)) });

/** A number in a named list: its label and rule, and the number opening its rows (or plain when there are none). */
function NumRow({ label, rule, children }: { label: string; rule: string; children: ReactNode }) {
  return <Line label={label} hint={<Px kind="rule">{rule}</Px>}><span className="text-15 tabular-nums">{children}</span></Line>;
}

/** What the lines pick now: the summary, the drawing (lines meeting in one) with its list view and a summary for
 *  screen readers (L6), read-only levers for each share and the cap (F9), and the picked tracks with their line (B3). */
function JunctionView({ l, src }: { l: Lines; src: Source }) {
  const p = l.picked;
  if (!p) return null;
  const href = (line: string, which: Which) => numOrRows(src, line, which);
  const nums: { k: string; label: string; text: string; which: Which; n: number; rows?: boolean }[] = [
    { k: 'picked', label: t('junction.picked'), text: tf('junction.pickedOf', { n: count(p.count, 'track'), of: l.n }), which: 'picked', n: p.count },
    { k: 'minutes', label: t('junction.minutes'), text: count(p.minutes, 'minute'), which: 'picked', n: p.count, rows: true },
    { k: 'total', label: t('junction.total'), text: count(l.total, 'track'), which: 'total', n: l.total },
  ];
  const bans = l.bans ?? { songs: 0, artists: 0, styles: 0 };
  return (
    <>
      <Section title={t('junction.title')} flush>
        {l.summary && <Pad><p data-px="rule">{l.summary}</p></Pad>}
        <Rows label={t('junction.numbers')}>
          {nums.map((h) => (
            <NumRow key={h.k} label={h.label} rule={`${t('playlists.rule')}: ${l.rules[h.k] ?? ''}`}>
              {/* Minutes aren't a count of the picks: they open the picks' rows, not the picks' number. */}
              <Count n={h.n} to={h.rows ? sourceRowsHref(src, '', h.which) : href('', h.which)} text={h.text} />
            </NumRow>
          ))}
          <NumRow label={t('junction.bans')} rule={`${t('playlists.rule')}: ${l.rules.banned ?? ''}`}>
            {/* PX (TX5): Never in mixes is a list set in jimbo-dj: its sizes are settings. */}
            <Px kind="setting">{tf('junction.bansCount', { songs: count(bans.songs, 'song'), artists: count(bans.artists, 'artist'), styles: count(bans.styles, 'style') })}</Px>
          </NumRow>
        </Rows>
      </Section>

      <Section title={t('junction.drawing')}>
        {/* PX (TX5): the drawing and its screen-reader summary say in a picture what the list view below links. */}
        <div className="space-y-3" data-px="axis">
          <JunctionDrawing n={l.n} section={MODULE_SECTION.L} code={badge('L')} meet={tf('junction.meet', { n: count(p.count, 'track') })}
            lines={l.lines.map((x) => ({ id: x.id, name: x.label ?? tf('playlists.line', { id: x.id }), got: x.got ?? 0 }))}
            summary={tf('junction.summary', {
              lines: count(l.lines.length, 'line'), n: count(p.count, 'track'), of: l.n,
              each: l.lines.map((x) => tf('junction.summaryLine', { line: lineName(x), got: count(x.got ?? 0, 'track'), share: x.share })).join('; '),
            })} />
          <Note><Px kind="rule">{t('junction.drawingNote')}</Px></Note>
        </div>
      </Section>

      <Section title={t('junction.list')} flush>
        {l.lines.map((x) => (
          <div key={x.id} className="divide-etched">
            {/* PX (TX5): a share's lever (set in jimbo-dj, read-only here). */}
            <Pad>
              <div data-px="setting"><ProgressBar label={lineName(x)} value={x.share} max={Math.max(l.n, 1)} format={(v, max) => `${pct(v, max)} · ${count(v, 'track')}`} /></div>
              <Note><Px kind="rule">{x.words}</Px></Note>
            </Pad>
            <Rows label={tf('junction.lineNumbers', { line: lineName(x) })}>
              {([['count', 'junction.matches'], ['got', 'junction.got'], ['available', 'junction.available'], ['banned', 'junction.banned']] as const).map(([w, label]) => {
                const n = (w === 'count' ? x.count : x[w]) ?? 0;
                return (
                  <NumRow key={w} label={t(label)} rule={l.rules[w] ?? ''}>
                    <Count n={n} to={href(x.id, w)} of={`${t(label)}, ${lineName(x)}`} />
                  </NumRow>
                );
              })}
            </Rows>
          </div>
        ))}
        <Pad>
          <div data-px="setting" className="space-y-2">
          <ProgressBar label={t('junction.cap')} value={l.per_artist} max={MAX_PER_ARTIST}
            format={(v) => tf('junction.capOf', { n: v, max: MAX_PER_ARTIST })} />
          <Note>{tf('junction.capDetail', { n: l.per_artist, max: MAX_PER_ARTIST })}</Note>
          <Note>{l.shuffle ? tf('junction.shuffleOn', { n: l.shuffle }) : t('junction.shuffleOff')}</Note>
          </div>
          <Note><Px kind="label">{t('junction.leversNote')}</Px></Note>
        </Pad>
      </Section>

      <Section title={<>{`${t('junction.pickedTracks')} · `}<Count n={p.count} to={href('', 'picked')} /></>} plain>
        <div className="space-y-3">
          <Note><Px kind="rule">{t('junction.flowOrder')}</Px></Note>
          {/* PX (TX5): a picked track's position is its rank, its key and BPM its own facts. */}
          <div data-px="rank" className="contents"><List>
            {p.tracks.map((tr, i) => (
              <TrackRow key={`${tr.rating_key}-${i}`} position={i + 1} imageUrl={trackArt(tr.rating_key)} title={tr.title} subtitle={tr.artist}
                to={trackHref(tr.rating_key)} facts={facts(tr)}
                detail={<PickedWhy tr={tr} first={i === 0} line={l.lines.find((x) => x.id === tr.line)} />} {...thumbWhy} />
            ))}
          </List></div>
          {l.read_only && <Note><Px kind="label">{l.read_only}</Px></Note>}
        </div>
      </Section>
    </>
  );
}

/** A picked track's key and tempo (F10), the key named for screen readers. */
function facts(tr: Picked): ReactNode {
  if (!tr.camelot && tr.bpm == null) return undefined;
  return (
    <Px kind="fact">
      {tr.camelot && <><span className="sr-only">{`${t('kit.key')} `}</span>{tr.camelot}</>}
      {tr.camelot && tr.bpm != null && ' · '}
      {tr.bpm != null && `${Math.round(tr.bpm)} ${t('kit.bpm')}`}
    </Px>
  );
}

/** Why a picked track is here (B3): the line that brought it in, each of that line's conditions met or not under
 *  its AND, OR and NOT parts, and how it follows the track before. */
function PickedWhy({ tr, first, line }: { tr: Picked; first: boolean; line?: LineData }) {
  const name = tf('playlists.line', { id: tr.line });
  const met = tr.met;
  const word = (path: string) => t(met?.[path] ? 'junction.met' : 'junction.notMet');
  const chip = (x: Node): ConditionChip => x.type === 'condition'
    ? { id: x.path, label: <Px kind="rule">{x.text}</Px>, meta: word(x.path) }
    : { id: x.path, label: groupLabel(x), meta: word(x.path), rows: treeRows(x, chip) };
  return (
    <div className="space-y-2">
      <p data-px="rule">{tf('junction.why', { line: tr.line_name ? `${name} (${tr.line_name})` : name })}</p>
      {line && met && <ConditionGroup rows={treeRows(line.match, chip)} />}
      <p data-px="fact">{transitionText(tr.transition, first)}</p>
    </div>
  );
}

/** flow.describe in words: Camelot steps (0 the same key) and the tempo gap, half and double time the same. */
function transitionText(x: Transition | undefined, first: boolean): string {
  if (first) return t('junction.transition.first');
  const steps = x?.key_steps;
  const key = steps == null ? t('junction.transition.keyUnknown')
    : steps === 0 ? t('junction.transition.sameKey') : tf('junction.transition.keySteps', { n: count(steps, 'step') });
  const gap = x?.bpm_gap;
  const tempo = gap == null ? t('junction.transition.tempoUnknown')
    : tf('junction.transition.tempo', { n: tf('unit.pct', { n: (gap * 100).toFixed(1) }) });
  return tf('junction.transition.from', { key, tempo });
}

/** Any tree in jimbo-dj's URL form: /library/junction?b=…&n=…&per=…&shuffle=…. */
export function Junction({ query }: { query: string }) {
  const tree = treeQuery(query);
  return (
    <Page>
      <ModuleHead module="L" screen={t('junction.pageTitle')} back={toPlaylists} lede={t('junction.intro')} />
      <AskBox key={tree} />
      {tree.includes('b=') ? <JunctionLoad tree={tree} /> : <Section><p className="text-15">{t('junction.empty')}</p></Section>}
    </Page>
  );
}

function JunctionLoad({ tree }: { tree: string }) {
  const load = useGet<Lines>(junctionApi(tree));
  if (load.state === 'loading') return <Waiting text={t('junction.loading')} />;
  if (load.state === 'failed') return <Failed why={load.status === 400 ? t('junction.unreadable') : undefined} />;
  return (
    <>
      <Note><Px kind="label">{`${t('junction.name')}: ${load.data.name}`}</Px></Note>
      <JunctionView l={load.data} src={{ tree }} />
      <SaveCard key={tree} tree={tree} name={load.data.name} />
      <ReachView tree={tree} />
      <LinesView l={load.data} src={{ tree }} />
    </>
  );
}

// --- rooted to roaming (T26) -------------------------------------------------------------------------------

const stopName = (s: Stop) => t(`reach.stop.${s}` as StringKey);

/** A tag a stop takes in, in words: its name (TX4: a link to its page when it is in use), how it came in, and
 *  whether any album carries it yet. */
function tagText(x: ReachTag): ReactNode {
  const how = x.via === 'ladder' ? t('reach.via.ladder')
    : x.via === 'movement' ? tf('reach.via.movement', { name: x.movement_name ?? x.movement ?? '' })
      : x.via === 'neighbour' ? tf('reach.via.neighbour', { of: x.of ?? '' }) : '';
  return <>{x.in_use ? <TagLink k={x.key} name={x.name} /> : x.name}{how && ` (${how}${x.in_use ? '' : `, ${t('reach.notInUse')}`})`}</>;
}

/** Nodes joined with ", ". */
const joinNodes = (xs: ReactNode[]) => xs.map((x, i) => <Fragment key={i}>{i > 0 && ', '}{x}</Fragment>);

/** How far each line could reach if it followed its tag: rooted (the tag alone), its ladder, its movement and its
 *  neighbours on the map. Per line: a read-only slider drawn as four stops with the line at rooted (jimbo-dj's lines
 *  don't follow tags), a summary for screen readers and the list view with every number opening its rows (L6, W3). */
function ReachView({ tree, slug }: { tree: string; slug?: string }) {
  const load = useGet<Reach>(reachApi(tree));
  return (
    <div className="space-y-3">
      <h2 className="h-section">{t('reach.title')}</h2>
      <p className="text-15">{t('reach.intro')}</p>
      {load.state === 'loading' && <Waiting text={t('reach.loading')} />}
      {load.state === 'failed' && <Failed />}
      {load.state === 'ok' && load.data.following === 0 && <Section><p className="text-15">{t('reach.none')}</p></Section>}
      {load.state === 'ok' && load.data.lines.filter((x) => x.stops.length).map((x) => (
        <ReachLineView key={x.id} x={x} r={load.data} tree={tree} slug={slug} />
      ))}
      {load.state === 'ok' && load.data.following > 0 && <Note><Px kind="rule">{t('reach.note')}</Px></Note>}
    </div>
  );
}

function ReachLineView({ x, r, tree, slug }: { x: ReachLine; r: Reach; tree: string; slug?: string }) {
  const name = lineName(x);
  const named = [...new Set(x.follows.flatMap((f) => f.movements.map((m) => m.name)))];
  const href = (stop: Stop, which: 'count' | 'added') => reachRowsHref(tree, x.id, stop, which, slug);
  return (
    <Section title={name} flush>
      <Pad>
        <p>{tfParts('reach.follows', { tags: joinNodes(x.follows.map((f) => <TagLink key={f.key} k={f.key} name={f.name} />)) }).map((y, i) => <Fragment key={i}>{y}</Fragment>)}</p>
        <Note>{named.length ? tf('reach.namedBy', { movements: named.join(', ') }) : t('reach.noMovement')}</Note>
        <p className="sr-only">
          {tf('reach.summary', {
            line: name, rooted: count(x.stops[0].count, 'track'),
            each: x.stops.map((s) => tf('reach.summaryStop', { stop: stopName(s.stop), n: count(s.count, 'track'), added: count(s.added, 'track') })).join('; '),
          })}
        </p>
        <div aria-hidden="true" data-drawing="reach">
          <Stepper current={0} steps={x.stops.map((s, i) => `${stopName(s.stop)} · ${count(s.count, 'track')}${i === 0 ? ` · ${t('reach.here')}` : ''}`)} />
        </div>
        <p className="eyebrow">{tf('reach.list', { line: name })}</p>
      </Pad>
      {x.stops.map((s) => (
        <div key={s.stop} className="divide-etched">
          <Rows label={`${stopName(s.stop)}, ${name}`}>
            <NumRow label={stopName(s.stop)} rule={`${r.rules[s.stop] ?? ''} · ${tf('reach.tagsAt', { n: count(s.tags, 'tag') })}`}>
              <Count n={s.count} to={href(s.stop, 'count')} of={`${t('reach.matches')}, ${stopName(s.stop)}, ${name}`} />
            </NumRow>
            {s.stop !== 'rooted' && (
              <NumRow label={t('reach.added')} rule={r.rules.added ?? ''}>
                <Count n={s.added} to={href(s.stop, 'added')} of={`${t('reach.added')}, ${stopName(s.stop)}, ${name}`} />
              </NumRow>
            )}
          </Rows>
          <Pad><Note>{s.new_tags.length ? tfParts('reach.takesIn', { tags: joinNodes(s.new_tags.map(tagText)) }).map((y, i) => <Fragment key={i}>{y}</Fragment>) : t('reach.takesNothing')}</Note></Pad>
        </div>
      ))}
    </Section>
  );
}

/** The head of a rows page: what the rows are, and back to the playlist or the Junction. */
function backTo(ref: string | null, query: string) {
  return ref !== null ? { to: playlistHref(ref), label: t('playlists.rows.backLabel') } : { to: junctionHref(query), label: t('junction.backLabel') };
}

/** What the rows are and the rule that selected them (W3). */
/** A rows page's heading: what the rows are (a line's words: a rule), their count, opening their number page (a saved
 *  playlist's, a switch's copies) or, for a tree in the URL, which has no number page yet, these rows themselves. */
function RowsHead({ text, n, to, note }: { text: string; n: number; to?: string; note: string }) {
  const here = useLocation();
  return (
    <div className="space-y-1">
      <p className="text-15"><Px kind="rule">{text}</Px>{text && ' · '}<NumLink text={count(n, 'track')} to={to ?? `${here.pathname}${here.search}`} /></p>
      <Note><Px kind="rule">{note}</Px></Note>
    </div>
  );
}

/** The tracks behind a stop's number: all it matches, or only those the rooted line doesn't. */
export function ReachRows({ query }: { query: string }) {
  const load = useGet<ReachRowsData>(reachRowsApi(query));
  const q = new URLSearchParams(query);
  const added = q.get('which') === 'added';
  return (
    <Page>
      <ModuleHead module="L" screen={t(added ? 'reach.rows.titleAdded' : 'reach.rows.title')} back={backTo(q.get('ref'), query)} />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed why={load.status === 404 ? t('playlists.notFound') : undefined} />}
      {load.state === 'ok' && (
        <>
          <RowsHead text={[tf('playlists.line', { id: load.data.line }), load.data.words, stopName(load.data.stop)].join(' · ')} n={load.data.count}
            note={`${t('playlists.rule')}: ${load.data.rule}.`} />
          <TrackList rows={load.data.rows} />
        </>
      )}
    </Page>
  );
}

// --- the rows behind a count --------------------------------------------------------------------------------

const ROW_TITLES: Record<Which, StringKey> = {
  count: 'playlists.rows.title', got: 'junction.rows.got', available: 'junction.rows.available', banned: 'junction.rows.banned',
  picked: 'junction.rows.picked', total: 'junction.rows.total',
};

export function PlaylistRows({ query }: { query: string }) {
  const load = useGet<LineRows>(rowsApi(query));
  const q = new URLSearchParams(query);
  const which = (q.get('which') ?? 'count') as Which;
  return (
    <Page>
      <ModuleHead module="L" screen={t(ROW_TITLES[which] ?? 'playlists.rows.title')} back={backTo(q.get('ref'), query)} />
      {q.get('ref') && <div className="controls"><Onward to={playlistNum(q.get('ref')!, q.get('line') ?? '', which, q.get('path') ?? '')} label={t('px.about')} /></div>}
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed why={load.status === 404 ? t('playlists.notFound') : undefined} />}
      {load.state === 'ok' && (
        <>
          <RowsHead text={[load.data.line && tf('playlists.line', { id: load.data.line }), load.data.words].filter(Boolean).join(' · ')} n={load.data.count}
            to={q.get('ref') ? playlistNum(q.get('ref')!, q.get('line') ?? '', which, q.get('path') ?? '') : undefined}
            note={which === 'count' ? t('playlists.rows.note') : `${t('playlists.rule')}: ${load.data.rule}.`} />
          <TrackList rows={load.data.rows}
            facts={(i) => (load.data.rows[i].line ? tf('playlists.line', { id: load.data.rows[i].line! }) : '')} />
        </>
      )}
    </Page>
  );
}

/** The stored tracks behind a switch's copies: each with whether that server has a copy and, if not, why. */
export function PlaylistCopies({ query }: { query: string }) {
  const load = useGet<CopyRows>(copiesApi(query));
  const q = new URLSearchParams(query);
  const ref = q.get('ref') ?? '';
  return (
    <Page>
      <ModuleHead module="L" screen={t(q.get('missing') === 'true' ? 'playlists.copies.titleMissing' : 'playlists.copies.title')}
        back={{ to: playlistHref(ref), label: t('playlists.rows.backLabel') }} />
      <div className="controls"><Onward to={copiesNum(ref, q.get('server') ?? '', q.has('missing') ? q.get('missing') === 'true' : undefined)} label={t('px.about')} /></div>
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed why={load.status === 404 ? t('playlists.notFound') : undefined} />}
      {load.state === 'ok' && (
        <>
          <RowsHead text={serverName(load.data.server)} n={load.data.count}
            to={copiesNum(ref, q.get('server') ?? '', q.has('missing') ? q.get('missing') === 'true' : undefined)} note={`${t('playlists.rule')}: ${load.data.rule}.`} />
          <TrackList rows={load.data.rows}
            why={(i) => {
              const r = load.data.rows[i];
              return r.copy ? tf('playlists.copies.yes', { name: serverName(load.data.server) })
                : tf('playlists.copies.no', { name: serverName(load.data.server), why: r.reason ? (load.data.reasons[r.reason] ?? r.reason) : '' });
            }} />
        </>
      )}
    </Page>
  );
}

