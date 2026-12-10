import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { BarChart, Columns, List, Page, Part, Section, StatGrid, StatTile } from '@/components/ui/kit';
import { KeyValue } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { NumLink, Px } from '@/components/NumLink';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf } from '@/copy/t';
import { Parts } from './History';
import { Fragment } from 'react';
import { useGet } from '@/app/api';
import { formatUtc } from '@/app/time';
import { sourceName } from '@/app/history';
import { LIBRARY_COMPARE } from '@/app/route';
import { count, fmt1, pct, tracksHref, valueLabel, type LibraryGate, type LibraryStats } from '@/app/library';
import { artistHref } from '@/app/entities';
import { libraryNum, numHref } from '@/app/numbers';
import { SetupEmpty } from './SetupEmpty';
import { GateCard } from './gates';
import { PlaylistsCard, PlaylistsGateCard } from './PlaylistsGate';
import { Note, Pad, Problem, Waiting } from './blocks';

/** A number that opens its page (W3, PX): its metric (the tracks, by default) over the rows of the number's query;
 *  plain text at zero. */
export function TracksLink({ text, n, query, extra, metric = 'library.tracks' }: {
  text: string; n: number; query: string; extra?: Record<string, string>; metric?: string;
}) {
  // PX (TX5): a zero opens its page too (it says why there's nothing).
  void n;
  return <NumLink text={text} to={libraryNum(metric, query, extra)} of={t('px.of')} />;
}

/** PX (TX5): "40.0 % · Rule: …": a share opening the same number as its count, then the rule. */
function PctRule({ p, to, rule: r }: { p: string; to: string; rule: string }) {
  return <><NumLink text={p} to={to} />{' · '}<Px kind="rule">{r}</Px></>;
}

/** LIBRARY, read-only: jimbo-dj's library numbers (its library.stats), each with its rule, each opening its rows.
 *  On jimbo-ui from T31d. */
export function Library() {
  const load = useGet<LibraryStats>('/api/library/stats');
  return (
    <Page>
      <ModuleHead module="L" screen={t('library.sub')} />
      {load.state === 'loading' && <Waiting text={t('library.loading')} />}
      {/* A 404 means jimbo-dj's database has no tracks table: an empty state pointing to SETUP (D1). */}
      {load.state === 'failed' && (load.status === 404
        ? <SetupEmpty body={t('empty.L')} />
        : <Problem title={t('library.failed')} body={t('library.failedBody')} />)}
      {load.state === 'ok' && <LibraryBody s={load.data} />}
    </Page>
  );
}

const q = (s: LibraryStats, k: string) => (typeof s.rows[k] === 'string' ? (s.rows[k] as string) : '');
const qOf = (s: LibraryStats, k: string, v: string) => (s.rows[k] as Record<string, string> | undefined)?.[v] ?? '';
const rule = (s: LibraryStats, k: string) => `${t('library.rule')}: ${s.rules[k] ?? ''}`;

function LibraryBody({ s }: { s: LibraryStats }) {
  const gate = useGet<LibraryGate>('/api/library/compare');
  const jd = s.jimbodj;
  const stored = jd == null ? t('library.unstored') : jd.fresh ? t('library.storedFresh') : t('library.storedStale');
  const ph = s.play_history;
  const p = s.paths;
  const unmapped = s.tracks - p.mapped;
  const tracks = tracksHref(q(s, 'tracks'));
  return (
    <>
      <Section plain title={t('library.head')}
        action={<Button asChild variant="secondary" size="sm"><Link to={tracks}>{t('library.tracks.show')}</Link></Button>}>
        <div className="space-y-3">
          <StatGrid>
            <StatTile label={t('library.tracks')} value={s.tracks} accent="accent" to={s.tracks ? numHref('library.tracks') : undefined} />
            <StatTile label={t('library.albums')} value={s.albums} to={s.albums ? numHref('library.albums') : undefined} />
            <StatTile label={t('library.artists')} value={s.artists} to={s.artists ? numHref('library.artists') : undefined} />
            <StatTile label={t('library.hours')} value={tf('unit.hour', { n: fmt1(s.hours) })} accent="support" to={s.tracks ? libraryNum('library.hours', q(s, 'hours')) : undefined} />
            <StatTile label={t('library.size')} value={tf('unit.gb', { n: fmt1(s.size_gb) })} accent="highlight" to={s.tracks ? libraryNum('library.size_gb', q(s, 'size_gb')) : undefined} />
          </StatGrid>
          <div className="space-y-1">
            {([['library.tracks', 'tracks'], ['library.albums', 'albums'], ['library.artists', 'artists'], ['library.hours', 'hours'], ['library.size', 'size_gb']] as const)
              .map(([label, k]) => <Note key={k}><Px kind="rule">{`${t(label)} · ${rule(s, k)}`}</Px></Note>)}
            <Note>{stored}</Note>
          </div>
        </div>
      </Section>

      <Columns count={3}>
        <GateCard load={gate} label={t('libcompare.card')} href={LIBRARY_COMPARE} gate="library" />
        <PlaylistsCard />
        <PlaylistsGateCard />
      </Columns>

      <Part eyebrow={t('module.L')} title={t('library.files')}>
        <Columns count={3}>
          <Bars s={s} k="codecs" label={t('library.codecs')} values={s.codecs} />
          <Bars s={s} k="containers" label={t('library.containers')} values={s.containers} />
          <Bars s={s} k="bitrate_kbps" label={t('library.bitrate')} values={s.bitrate_kbps} ordered />
        </Columns>
      </Part>

      <Part eyebrow={t('module.L')} title={t('library.plays')}>
        <Columns>
          {s.plays_all && <EverySource s={s} />}
          {s.plays_all && <BySource s={s} />}
          {s.plays_all && (
            <TopArtists s={s} top={s.plays_all.top_artists} rowsKey="all.top_artists" label={t('library.top.all')}
              ruleKey="all.top_artists" note={t('library.top.allNote')} />
          )}
          <Section title={t('library.plays.plex')} flush>
            <List bare>
              <KeyValue label={t('library.played')} hint={<PctRule p={pct(ph.played_pct)} to={libraryNum('library.tracks', q(s, 'played_tracks'))} rule={rule(s, 'played_tracks')} />}>
                <TracksLink text={count(ph.played_tracks, 'track')} n={ph.played_tracks} query={q(s, 'played_tracks')} />
              </KeyValue>
              <KeyValue label={t('library.plexPlays')} hint={<Px kind="rule">{rule(s, 'total_plays')}</Px>}>
                <TracksLink text={count(ph.total_plays, 'play')} n={ph.played_tracks} query={q(s, 'total_plays')} metric="library.plex_plays" />
              </KeyValue>
              <KeyValue label={t('library.rated')} hint={<PctRule p={pct(ph.rated_pct)} to={libraryNum('library.tracks', q(s, 'rated_tracks'))} rule={rule(s, 'rated_tracks')} />}>
                <TracksLink text={count(ph.rated_tracks, 'track')} n={ph.rated_tracks} query={q(s, 'rated_tracks')} />
              </KeyValue>
            </List>
            <Pad><Note><Px kind="rule">{t('library.plays.note')}</Px></Note></Pad>
          </Section>
          <TopArtists s={s} top={s.top_artist_keys} rowsKey="top_artists" label={t('library.top')}
            ruleKey="top_artists" note={t('library.top.note')} />
        </Columns>
      </Part>

      <Part eyebrow={t('module.L')} title={t('library.analysis')}>
        <Columns>
          <Section title={t('library.sonic')} flush>
            <Pad><p>{t('library.sonic.what')}</p></Pad>
            <List bare>
              <KeyValue label={t('library.analysed')} hint={<NumLink text={pct(s.sonic_analysis.pct)} to={libraryNum('library.tracks', q(s, 'sonic_analysis'))} />}>
                <TracksLink text={count(s.sonic_analysis.tracks, 'track')} n={s.sonic_analysis.tracks} query={q(s, 'sonic_analysis')} />
              </KeyValue>
            </List>
            <Pad><Note><Px kind="rule">{rule(s, 'sonic_analysis')}</Px></Note></Pad>
          </Section>
          <Section title={t('library.analyzer')} flush>
            <Pad><p data-px="version">{tf('library.analyzer.what', { v: s.analyzer.version })}</p></Pad>
            <List bare>
              <KeyValue label={t('library.analysed')} hint={<NumLink text={pct(s.analyzer.pct)} to={libraryNum('library.tracks', q(s, 'analyzer'))} />}>
                <TracksLink text={count(s.analyzer.tracks, 'track')} n={s.analyzer.tracks} query={q(s, 'analyzer')} />
              </KeyValue>
              <KeyValue label={t('library.analyzer.errors')} hint={<Px kind="rule">{rule(s, 'analyzer_errors')}</Px>}>
                <TracksLink text={count(s.analyzer.errors, 'track')} n={s.analyzer.errors} query={q(s, 'analyzer_errors')} />
              </KeyValue>
            </List>
            <Pad><Note><Px kind="rule">{rule(s, 'analyzer')}</Px></Note></Pad>
          </Section>
        </Columns>
      </Part>

      <Part eyebrow={t('module.L')} title={t('library.paths')}>
        <Columns>
          <Section title={t('library.paths.files')} flush>
            <List bare>
              <KeyValue label={t('library.mapped')} hint={<PctRule p={pct(p.mapped_pct)} to={libraryNum('library.tracks', q(s, 'mapped'))} rule={rule(s, 'mapped')} />}>
                <TracksLink text={count(p.mapped, 'track')} n={p.mapped} query={q(s, 'mapped')} />
              </KeyValue>
              <KeyValue label={t('library.unmapped')} hint={t('library.unmapped.rule')}>
                <TracksLink text={count(unmapped, 'track')} n={unmapped} query={q(s, 'unmapped')} />
              </KeyValue>
              <KeyValue label={t('library.multiPart')} hint={<Px kind="rule">{rule(s, 'multi_part_tracks')}</Px>}>
                <TracksLink text={count(p.multi_part_tracks, 'track')} n={p.multi_part_tracks} query={q(s, 'multi_part_tracks')} />
              </KeyValue>
              <KeyValue label={t('library.removed')} hint={<Px kind="rule">{rule(s, 'removed_since_first_sync')}</Px>}>
                <TracksLink text={count(p.removed_since_first_sync, 'track')} n={p.removed_since_first_sync} query={q(s, 'removed_since_first_sync')} />
              </KeyValue>
            </List>
            {p.unmapped_examples.length > 0 && (
              <Pad>
                <p className="eyebrow">{t('library.unmapped.examples')}</p>
                <ul className="space-y-1" aria-label={t('library.unmapped.examples')}>
                  {/* PX (TX5): one track's own path. */}
                  {p.unmapped_examples.map((x) => <li key={x} className="break-all" data-px="fact"><code>{x}</code></li>)}
                </ul>
              </Pad>
            )}
          </Section>
          <Section title={t('library.folders')} flush action={<StatusBadge state="off" label={t('library.folders.notCompared')} />}>
            <Pad><p>{t('library.folders.why')}</p></Pad>
            {Object.keys(p.folders).length === 0 ? <Pad><p>{t('library.folders.none')}</p></Pad> : (
              <List bare>
                {Object.entries(p.folders).map(([dir, f]) => (
                  <KeyValue key={dir} label={<code>{dir}</code>}
                    hint={<Px kind="fact">{`${tf('library.folders.readFrom', { dir: f.read_from })} · ${f.readable_here ? t('library.folders.readable') : t('library.folders.unreadable')}`}</Px>}>
                    {/* PX (TX5): jimbo-dj's stored count for the folder (paths.folders, not compared): that row's own value. */}
                    <Px kind="fact">{count(f.tracks, 'track')}</Px>
                  </KeyValue>
                ))}
              </List>
            )}
            <Pad><Note><Px kind="rule">{rule(s, 'folders')}</Px></Note></Pad>
          </Section>
        </Columns>
      </Part>

      {s.cache && (
        <Note><Px kind="time">{tf('library.cache', { at: formatUtc(new Date(s.cache.built_at * 1000).toISOString()), s: s.cache.seconds })}</Px></Note>
      )}
    </>
  );
}

/** Tracks by one value (codec, container, bitrate bucket): bars that open their tracks, with a summary (L6). */
function Bars({ s, k, label, values, ordered = false }: {
  s: LibraryStats; k: string; label: string; values: Record<string, number>; ordered?: boolean;
}) {
  const items = Object.entries(values);
  const top = [...items].sort((a, b) => b[1] - a[1])[0];
  const inAny = items.reduce((a, [, n]) => a + n, 0);
  const topTo = top ? libraryNum('library.tracks', qOf(s, k, top[0])) : '';
  const summary = top && top[1] > 0
    ? <Parts k="library.bars.summary" vars={{ top: <Px kind="axis">{valueLabel(top[0])}</Px>, n: <NumLink text={count(top[1], 'track')} to={topTo} />, pct: <NumLink text={pct((100 * top[1]) / (s.tracks || 1))} to={topTo} /> }} />
    : t('library.bars.none');
  const outside = s.tracks - inAny;
  return (
    <Section title={label}>
      <div className="space-y-3">
        <p className="text-15">{summary}</p>
        <div data-px="axis"><BarChart title={label} format={(n) => n.toLocaleString('en')}
          items={(ordered ? items : [...items].sort((a, b) => b[1] - a[1])).map(([v, n]) => ({
            id: v, label: valueLabel(v), value: n, to: libraryNum('library.tracks', qOf(s, k, v)),
          }))} /></div>
        {/* PX (TX5): the tracks in no bucket open the tracks with no value for it (bitrate) or the whole library. */}
        {outside > 0 && <Note><Parts k={k === 'bitrate_kbps' ? 'library.bars.noBitrate' : 'library.bars.rest'} vars={{ n: <NumLink text={count(outside, 'track')} to={k === 'bitrate_kbps' ? libraryNum('library.tracks', 'bitrate=none') : numHref('library.tracks')} /> }} /></Note>}
        <Note><Px kind="rule">{rule(s, k)}</Px></Note>
      </div>
    </Section>
  );
}

/** Play history from every source (traqfreq's: plays_of per track); each number opens its tracks. */
function EverySource({ s }: { s: LibraryStats }) {
  const a = s.plays_all!;
  return (
    <Section title={t('library.all')} flush>
      <Pad><p>{t('library.all.what')}</p></Pad>
      <List bare>
        <KeyValue label={t('library.all.played')} hint={<PctRule p={pct(a.played_pct)} to={libraryNum('library.tracks', q(s, 'all.played_tracks'))} rule={rule(s, 'all.played_tracks')} />}>
          <TracksLink text={count(a.played_tracks, 'track')} n={a.played_tracks} query={q(s, 'all.played_tracks')} />
        </KeyValue>
        <KeyValue label={t('library.all.plays')} hint={<Px kind="rule">{rule(s, 'all.plays')}</Px>}>
          <TracksLink text={count(a.plays, 'play')} n={a.played_tracks} query={q(s, 'all.plays')} metric="library.plays" />
        </KeyValue>
      </List>
    </Section>
  );
}

/** Plays by source as bars (each opening that source's tracks) with a summary (L6) and each source's tracks. */
function BySource({ s }: { s: LibraryStats }) {
  const a = s.plays_all!;
  const sources = Object.entries(a.by_source);
  const top = [...sources].sort((x, y) => y[1] - x[1])[0];
  return (
    <Section title={t('library.all.bySource')}>
      <div className="space-y-3">
        {top && <p className="text-15"><Parts k="library.all.sourceSummary" vars={{
          top: sourceName(top[0]),
          n: <NumLink text={count(top[1], 'play')} to={libraryNum('library.source_plays', qOf(s, 'all.by_source', top[0]))} />,
          t: <NumLink text={count(a.tracks_by_source[top[0]] ?? 0, 'track')} to={libraryNum('library.tracks', qOf(s, 'all.by_source', top[0]))} />,
        }} /></p>}
        <div data-px="axis"><BarChart title={t('library.all.bySource')} format={(n) => n.toLocaleString('en')}
          items={sources.map(([src, n]) => ({
            id: src, label: sourceName(src), value: n,
            to: libraryNum('library.source_plays', qOf(s, 'all.by_source', src)),
          }))} /></div>
        <Note>{sources.map(([src], i) => <Fragment key={src}>{i > 0 && ' · '}{`${sourceName(src)} `}<Parts k="library.all.onTracks" vars={{
          n: <NumLink text={count(a.tracks_by_source[src] ?? 0, 'track')} to={libraryNum('library.tracks', qOf(s, 'all.by_source', src))} />,
        }} /></Fragment>)}</Note>
        <Note><Px kind="rule">{`${t('library.all.overlap')} ${rule(s, 'all.by_source')}`}</Px></Note>
      </div>
    </Section>
  );
}

/** Top artists: each artist opens its page, each count its played tracks. */
function TopArtists({ s, top, rowsKey, ruleKey, label, note }: {
  s: LibraryStats; top: { artist: string; artist_key: number; plays: number }[]; rowsKey: string; ruleKey: string; label: string; note: string;
}) {
  return (
    <Section title={label} flush>
      {top.length === 0 ? <Pad><p>{t('library.top.none')}</p></Pad> : (
        <List bare>
          {top.map((a, i) => (
            <KeyValue key={a.artist_key} label={<><Px kind="rank">{`${i + 1}. `}</Px><Link className="link-action" to={artistHref(a.artist_key)}>{a.artist}</Link></>}>
              <TracksLink text={count(a.plays, 'play')} n={a.plays} query={qOf(s, rowsKey, String(a.artist_key))} extra={{ name: a.artist }}
                metric={rowsKey === 'top_artists' ? 'library.plex_plays' : 'library.plays'} />
            </KeyValue>
          ))}
        </List>
      )}
      <Pad><Note><Px kind="rule">{`${rule(s, ruleKey)}. ${note}`}</Px></Note></Pad>
    </Section>
  );
}
