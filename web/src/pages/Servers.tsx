import { Fragment, useState, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { BarChart, Columns, List, Page, Pager, PillTabs, Section, SectionMark } from '@/components/ui/kit';
import { KeyValue } from '@/components/ui/kit';
import { TrackRow } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { NumLink, Px } from '@/components/NumLink';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf, tfParts, tMaybe, tRetired, type StringKey } from '@/copy/t';
import { copiesNumOf, matchesNum, rowsToNumber } from '@/app/numbers';
import { post, useGet, type Load, type Posted } from '@/app/api';
import { MODULE_SECTION, badge, type ModuleId } from '@/app/modules';
import { duration, fmt } from '@/app/history';
import { trackHref } from '@/app/entities';
import { formatUtc } from '@/app/time';
import {
  OTHER_SERVERS, SERVERS_PATH, SERVER_COPIES, SERVER_MATCHES, ageLabel, copiesApi, matchesApi, copiesHref, copiesTitle, copyQuery, matchQuery, matchesHref, matchesTitle,
  pairName, reasonName, refreshApi, refreshesApi, serverName, tierIn, tierName,
  type Copies, type Copy, type Identity, type Item, type MatchRow, type Matches, type Pair, type PairId, type ServerId,
  type RefreshEntry, type RefreshState, type ServerStatus, type Servers, type Snapshot,
} from '@/app/servers';
import { Group, Note, Onward, Pad, Problem, Waiting } from './blocks';

/** SETUP → SERVERS (T15–T18) and the servers on a LIBRARY track's page. On jimbo-ui from T31d. */

const PAIRS: PairId[] = ['jellyfin', 'navidrome', 'jellyfin-navidrome'];
const unixUtc = (s: number) => formatUtc(new Date(s * 1000).toISOString());
type Unit = 'copy' | 'item' | 'file' | 'song' | 'key' | 'page' | 'request';
/** "1 copy", "14 items" (W3: numbers carry units). */
export const n = (v: number, unit: Unit) => `${fmt(v)} ${t(`servers.unit.${unit}.${v === 1 ? 'one' : 'other'}` as StringKey)}`;
/** BackButton says "Back to …" itself. */
const backTo = (key: StringKey) => t(key).replace(/^Back to /, '');

function Failed({ load }: { load: { state: 'failed'; status?: number } }) {
  return <Problem title={t('servers.failed')} body={t(load.status === 404 ? 'servers.failed.noLibrary' : 'servers.failed.body')} />;
}

const plexState = (s: ServerStatus) => (s.server === 'plex'
  ? { state: s.read ? 'ready' as const : 'needs' as const, label: s.read ? tRetired('servers.plex.read', s.retired) : t('servers.plex.unread') }
  : { state: s.set_up ? 'ready' as const : 'off' as const, label: t(s.set_up ? 'servers.setUp' : 'servers.notSetUp') });

// --- SETUP's SERVERS page --------------------------------------------------------------------------------

/** SETUP → SERVERS (T15): the three servers, Plex's side of each copy, the matches by tier and reason, a song's three IDs. */
export function SetupServers({ query }: { query: string }) {
  const [reload, setReload] = useState(0);  // a refresh (T16) reads the status, snapshots and matches again
  const servers = useGet<Servers>('/api/servers', reload);
  const identity = useGet<Identity>('/api/servers/identity');
  const matches = useGet<Matches>('/api/servers/matches', reload);
  const refreshed = () => setReload((r) => r + 1);
  return (
    <Page>
      <ModuleHead module="S" screen={t('servers.title')} back={{ to: '/setup', label: backTo('servers.back') }} lede={t('servers.intro')} />
      {/* T76 (P8): once jimbo-dj is retired, Plex's side is traqfreq's own sync */}
      <Note>{tRetired('servers.readOnly', servers.state === 'ok' && servers.data.servers.some((x) => x.retired))}</Note>
      <h2 className="h-section">{t('servers.three')}</h2>
      {servers.state === 'loading' && <Waiting text={t('servers.loading')} />}
      {servers.state === 'failed' && <Failed load={servers} />}
      {servers.state === 'ok' && (
        <Columns count={3}>
          {servers.data.servers.map((s) => (
            <ServerCard key={s.server} s={s} snap={matches.state === 'ok' ? matches.data.snapshots.find((x) => x.server === s.server) : undefined}
              reload={reload} onRefreshed={refreshed} />
          ))}
        </Columns>
      )}
      <IdentityCard load={identity} />
      <h2 className="h-section">{t('servers.matches')}</h2>
      {matches.state === 'loading' && <Waiting text={t('servers.loading')} />}
      {matches.state === 'failed' && <Failed load={matches} />}
      {matches.state === 'ok' && (
        <>
          <Note>{t('servers.matches.how')}</Note>
          <Columns count={3}>
            {PAIRS.map((p) => {
              const pair = matches.data.pairs.find((x) => x.pair === p);
              return pair ? <PairCard key={p} p={pair} /> : <MissingPair key={p} p={p} snaps={matches.data.snapshots} />;
            })}
          </Columns>
        </>
      )}
      <ThreeIdsCard query={query} />
    </Page>
  );
}

/** One server's column: set up or not (secrets only as set), and how old its snapshot is; Plex is jimbo-dj's sync. */
function ServerCard({ s, snap, reload, onRefreshed }: { s: ServerStatus; snap?: Snapshot; reload: number; onRefreshed: () => void }) {
  const plex = s.server === 'plex';
  const st = plexState(s);
  return (
    <Section title={serverName(s.server)} flush action={<StatusBadge state={st.state} label={st.label} />}>
      <Group label={tf('servers.facts', { s: serverName(s.server) })}><List bare>
        {plex && s.server_name && <KeyValue label={t('servers.plex.name')}>{s.server_name}</KeyValue>}
        {plex && s.version && <KeyValue label={t('servers.plex.version')}><Px kind="version">{s.version}</Px></KeyValue>}
        {plex && s.last_sync != null && <KeyValue label={tRetired('servers.plex.sync', s.retired)}><Px kind="date">{unixUtc(s.last_sync)}</Px></KeyValue>}
        {plex && s.tracks != null && <KeyValue label={t('servers.plex.tracks')}><NumLink text={n(s.tracks, 'copy')} to={copiesNumOf('setup.copies')} /></KeyValue>}
        {!plex && s.url && <KeyValue label={t('servers.url')}><code>{s.url}</code></KeyValue>}
        {!plex && <SnapshotFacts snap={snap} />}
        {s.settings.map((x) => (
          <KeyValue key={x.env} label={<code>{x.env}</code>}>
            {!x.set ? t('servers.setting.unset') : x.secret ? t('servers.setting.secret') : (x.value ?? t('servers.setting.set'))}
          </KeyValue>
        ))}
      </List></Group>
      <Pad>
        {plex ? <Note>{tRetired('servers.plex.snapshot', s.retired)}</Note> : <SnapshotLine snap={snap} s={s.server} />}
        {s.note && <Note>{s.note}</Note>}
      </Pad>
      {!plex && s.refresh && <RefreshPanel s={s} st={s.refresh} reload={reload} onRefreshed={onRefreshed} />}
    </Section>
  );
}

/** "14 items in 2 pages and 3 requests; 14 new, 0 gone; 0.4 s" or the server's own message. */
function refreshSummary(e: RefreshEntry): string {
  if (!e.ok) return e.error ?? t('servers.refresh.noAnswer');
  const c = e.counts;
  return tf('servers.refresh.counts', {
    items: n(c.items ?? 0, 'item'), pages: n(c.pages ?? 0, 'page'), requests: n(c.requests ?? 0, 'request'),
    added: fmt(c.added ?? 0), removed: fmt(c.removed ?? 0), sec: (c.seconds ?? 0).toFixed(1),
  });
}

/** T16: refresh a server's snapshot (GET requests to it only; B2: nothing is written to it), the last refresh and the log. */
function RefreshPanel({ s, st, reload, onRefreshed }: { s: ServerStatus; st: RefreshState; reload: number; onRefreshed: () => void }) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Posted<{ refresh: RefreshEntry }> | null>(null);
  const log = useGet<RefreshState>(refreshesApi(s.server), reload);
  const name = serverName(s.server);
  const entries = log.state === 'ok' ? log.data.log : st.log;
  const last = entries[0] ?? st.last;
  const running = busy || st.running;
  const run = async () => {
    setBusy(true);
    setResult(null);
    const r = await post<{ refresh: RefreshEntry }>(refreshApi(s.server));
    setBusy(false);
    setResult(r);
    onRefreshed();
  };
  return (
    <>
      <Pad>
        <p className="eyebrow">{t('servers.refresh.label')}</p>
        <Button onClick={run} disabled={!st.set_up || running} loading={running}>
          {running ? t('servers.refresh.running') : tf('servers.refresh.button', { s: name })}
        </Button>
        <Note>{st.set_up ? tf('servers.refresh.how', { s: name }) : tf('servers.refresh.notSetUp', { s: name })}</Note>
        <div aria-live="polite">
          {result && (result.ok
            ? <StatusBadge state="ready" label={tf('servers.refresh.done', { n: n(result.data.refresh.counts.items ?? 0, 'item') })} />
            : (
              <div className="space-y-1">
                <StatusBadge state="needs" label={t('servers.refresh.failed')} />
                <p>{result.message ?? t('servers.refresh.noAnswer')}</p>
              </div>
            ))}
        </div>
        {last
          ? <p>{tf(last.ok ? 'servers.refresh.lastDone' : 'servers.refresh.lastFailed', { at: unixUtc(last.finished_at) })}</p>
          : <Note>{t('servers.refresh.never')}</Note>}
      </Pad>
      {entries.length > 0 && (
        <Group label={tf('servers.refresh.log', { s: name })}><List bare>
          {entries.map((e) => (
            <KeyValue key={e.id} label={unixUtc(e.finished_at)} hint={refreshSummary(e)}>
              {t(e.ok ? 'servers.refresh.ok' : 'servers.refresh.notOk')}
            </KeyValue>
          ))}
        </List></Group>
      )}
    </>
  );
}

/** T17: what the server said of itself in its snapshot (name, version) and whose play counts it holds. */
function SnapshotFacts({ snap }: { snap?: Snapshot }) {
  if (!snap || !snap.snapshot) return null;
  const st = snap.stamp;
  const str = (k: string) => (typeof st[k] === 'string' && st[k] ? (st[k] as string) : null);
  const name = str('server_name');
  const version = str('version');
  if (!name && !version && !('user' in st)) return null;
  return (
    <>
      {name && <KeyValue label={t('servers.snapshot.name')}>{name}</KeyValue>}
      {version && <KeyValue label={t('servers.snapshot.version')}><Px kind="version">{version}</Px></KeyValue>}
      {'user' in st && (
        <KeyValue label={t('servers.snapshot.plays')} hint={str('user') ? t('servers.snapshot.playsWhy') : t('servers.snapshot.noUserWhy')}>
          {str('user') ?? t('servers.snapshot.noUser')}
        </KeyValue>
      )}
    </>
  );
}

function SnapshotLine({ snap, s }: { snap?: Snapshot; s: ServerId }) {
  if (!snap) return null;
  if (!snap.snapshot) {
    return (
      <>
        <StatusBadge state="needs" label={t('servers.snapshot.none')} />
        <Note>{tf('servers.snapshot.noneWhy', { s: serverName(s) })}</Note>
      </>
    );
  }
  return (
    <>
      {/* The snapshot's own facts: its age, size, read time and folders (PX: fact; its items are counted per pair below). */}
      <p data-px="fact">{tf('servers.snapshot.age', { age: ageLabel(snap.age_s), n: n(snap.items, 'item') })}</p>
      <Note><Px kind="fact">
        {[tf('servers.snapshot.read', { at: unixUtc(snap.read_at) }),
          tf('servers.snapshot.folders', { f: snap.folders.join(', ') || t('servers.none'), why: snap.folder_rule }),
          snap.hidden_paths > 0 ? tf('servers.snapshot.hidden', { n: n(snap.hidden_paths, 'item') }) : ''].filter(Boolean).join(' · ')}
      </Px></Note>
    </>
  );
}

/** PX (TX3): each identity count's number: the copies, or the distinct files, songs or match keys among them. */
const COUNT_METRIC: Record<string, string> = {
  copies: 'setup.copies', with_file: 'setup.copies', files: 'setup.files', songs: 'setup.songs',
  songs_with_versions: 'setup.songs', match_keys: 'setup.match_keys',
};

/** Pieces of a sentence as children, each with its own key. */
const withKeys = (parts: ReactNode[]) => parts.map((x, i) => <Fragment key={i}>{x}</Fragment>);

const COUNTS: { key: string; unit: Unit }[] = [
  { key: 'copies', unit: 'copy' }, { key: 'with_file', unit: 'copy' }, { key: 'files', unit: 'file' },
  { key: 'songs', unit: 'song' }, { key: 'songs_with_versions', unit: 'song' }, { key: 'match_keys', unit: 'key' },
];

/** Plex's side (T13): every live copy's file key, song and match key, and its issues; each count opens its copies. */
function IdentityCard({ load }: { load: Load<Identity> }) {
  return (
    <Section title={t('servers.identity')} flush>
      {load.state === 'loading' && <Pad><Waiting text={t('servers.loading')} /></Pad>}
      {load.state === 'failed' && <Pad><Failed load={load} /></Pad>}
      {load.state === 'ok' && (() => {
        const d = load.data;
        const issues = Object.entries(d.issues);
        return (
          <>
            <Pad><p>{withKeys(tfParts('servers.identity.summary', {
              copies: <NumLink text={n(d.counts.copies, 'copy')} to={copiesNumOf('setup.copies')} />,
              files: <NumLink text={n(d.counts.files, 'file')} to={copiesNumOf('setup.files', d.rows.files)} />,
              songs: <NumLink text={n(d.counts.songs, 'song')} to={copiesNumOf('setup.songs')} />,
              clean: <span data-px="fact">{fmt(d.clean)}</span>,
            }))}</p></Pad>
            <Group label={t('servers.identity')}><List bare>
              {COUNTS.map(({ key, unit }) => (
                <KeyValue key={key} label={t(`servers.count.${key}` as StringKey)} hint={<Px kind="rule">{d.rules[key]}</Px>}>
                  <NumLink text={n(d.counts[key], unit)} to={copiesNumOf(COUNT_METRIC[key], d.rows[key] ?? '')} of={rowsOf(t(`servers.count.${key}` as StringKey))} />
                </KeyValue>
              ))}
            </List></Group>
            <Pad>
              <p className="eyebrow">{t('servers.issues')}</p>
              <div data-px="axis"><BarChart title={t('servers.issues')} format={(v) => v.toLocaleString('en')}
                items={issues.map(([k, v]) => ({ id: k, label: t(`servers.issue.${k}` as StringKey), value: v, to: copiesNumOf('setup.copies', d.rows[k]) }))} /></div>
            </Pad>
            <Group label={t('servers.issues')}><List bare>
              {issues.map(([k, v]) => (
                <KeyValue key={k} label={t(`servers.issue.${k}` as StringKey)} hint={<Px kind="rule">{d.rules[k]}</Px>}>
                  <NumLink text={n(v, 'copy')} to={copiesNumOf('setup.copies', d.rows[k])} of={rowsOf(t(`servers.issue.${k}` as StringKey))} />
                </KeyValue>
              ))}
            </List></Group>
            <Pad><Note><Px kind="fact">{tf('servers.identity.folders', {
              f: d.roots.map((r) => `${r.folder} (${n(r.tracks, 'copy')})`).join(', ') || t('servers.none'), why: d.root_rule,
            })}</Px></Note></Pad>
          </>
        );
      })()}
    </Section>
  );
}

/** A count's link name for screen readers: "3, show the rows: Path hidden". */
const rowsOf = (what: string) => tf('servers.showRows', { what });

/** A pair's side names: "Plex copies" / "Jellyfin items". */
const sideName = (v: number, s: ServerId) => tf(`servers.side.${s === 'plex' ? 'plex' : 'items'}.${v === 1 ? 'one' : 'other'}` as StringKey, { n: fmt(v), s: serverName(s) });

/** One pair: the summary (L6), the matches by tier as bars, and the misses by reason; each count opens its rows. */
function PairCard({ p }: { p: Pair }) {
  const c = p.counts;
  const lname = p.left === 'plex' ? 'copies' : 'left';
  const tiers = Object.entries(p.tiers);
  const reasons = [...new Set([...Object.keys(p.unmatched_left), ...Object.keys(p.unmatched_items)])];
  const notes = Object.entries(p.notes).filter(([, v]) => v > 0);
  return (
    <Section title={pairName(p.pair)} flush>
      <Pad>
        {/* PX (TX3): the matched and unmatched counts open their number pages; Plex's copies too. */}
        <p>{withKeys(tfParts('servers.pair.summary', {
          matched: <NumLink text={fmt(c.matched)} to={matchesNum(`server=${p.pair}&side=both`)} />,
          left: p.left === 'plex' ? <NumLink text={sideName(c[lname], p.left)} to={copiesNumOf('setup.copies')} /> : <Px kind="fact">{sideName(c[lname], p.left)}</Px>,
          im: <NumLink text={fmt(c.items_matched)} to={matchesNum(`server=${p.pair}&side=both`)} />,
          items: <Px kind="fact">{sideName(c.items, p.right)}</Px>,
          lu: <NumLink text={sideName(c[`${lname}_unmatched`], p.left)} to={matchesNum(`server=${p.pair}&side=left`)} />,
          iu: <NumLink text={sideName(c.items_unmatched, p.right)} to={matchesNum(`server=${p.pair}&side=right`)} />,
        }))}</p>
        <p className="eyebrow">{t('servers.byTier')}</p>
        <div data-px="axis"><BarChart title={tf('servers.byTierOf', { p: pairName(p.pair) })} format={(v) => v.toLocaleString('en')}
          items={tiers.map(([k, v]) => ({ id: k, label: tierName(k), value: v, to: matchesNum(p.rows[k]) }))} /></div>
      </Pad>
      <Group label={tf('servers.byTierOf', { p: pairName(p.pair) })}><List bare>
        {tiers.map(([k, v]) => (
          <KeyValue key={k} label={tierName(k)} hint={<Px kind="rule">{p.rules[k]}</Px>}>
            <NumLink text={fmt(v)} to={matchesNum(p.rows[k])} of={rowsOf(`${pairName(p.pair)}, ${tierName(k)}`)} />
          </KeyValue>
        ))}
      </List></Group>
      <Pad>
        {notes.length > 0 && (
          <Note><Px kind="fact">{notes.map(([k, v]) => `${t(`servers.note.${k}` as StringKey)}: ${fmt(v)} (${p.rules[k]})`).join(' · ')}</Px></Note>
        )}
        <p className="eyebrow">{t('servers.notMatched')}</p>
        {reasons.length === 0 && <p>{t('servers.notMatched.none')}</p>}
      </Pad>
      {reasons.length > 0 && (
        <Group label={tf('servers.notMatchedOf', { p: pairName(p.pair) })}><List bare>
          {reasons.map((r) => {
            const l = p.unmatched_left[r] ?? 0;
            const i = p.unmatched_items[r] ?? 0;
            const split = [l ? sideName(l, p.left) : '', i ? sideName(i, p.right) : ''].filter(Boolean).join(', ');
            return (
              <KeyValue key={r} label={reasonName(r)} hint={<Px kind="fact">{split}</Px>}>
                <NumLink text={fmt(l + i)} to={matchesNum(p.rows[r])} of={rowsOf(`${pairName(p.pair)}, ${reasonName(r)}`)} />
              </KeyValue>
            );
          })}
        </List></Group>
      )}
      <Pad>
        <Button asChild variant="secondary" size="sm">
          <Link to={matchesHref(p.rows.all)}>{t('servers.pair.all')}<span className="sr-only">{`, ${pairName(p.pair)}`}</span></Link>
        </Button>
      </Pad>
    </Section>
  );
}

/** A pair with no snapshot on one side: its column says so. */
function MissingPair({ p, snaps }: { p: PairId; snaps: Snapshot[] }) {
  const without = snaps.filter((s) => !s.snapshot && (p === 'jellyfin-navidrome' || s.server === p)).map((s) => serverName(s.server));
  return (
    <Section title={pairName(p)} action={<StatusBadge state="off" label={t('servers.snapshot.none')} />}>
      <p>{tf('servers.pair.missing', { s: without.join(', ') })}</p>
    </Section>
  );
}

// --- A song's three IDs (SETUP) and On servers (LIBRARY's track page) -----------------------------------------

const PICK = 5;

/** A song's three IDs: pick a copy (five a page), see its Plex rating key, Jellyfin item and Navidrome song. */
function ThreeIdsCard({ query }: { query: string }) {
  const navigate = useNavigate();
  const q = new URLSearchParams(query);
  const at = Math.max(0, Number(q.get('at')) || 0);
  const list = useGet<Copies>(copiesApi('sort=artist&limit=' + PICK + '&offset=' + at));
  const picked = Number(q.get('copy')) || (list.state === 'ok' ? list.data.copies[0]?.rating_key : undefined);
  const href = (copy: number | undefined, off: number) => `${SERVERS_PATH}?${new URLSearchParams({
    ...(copy ? { copy: String(copy) } : {}), ...(off ? { at: String(off) } : {}),
  }).toString()}`.replace(/\?$/, '');
  return (
    <>
      <h2 className="h-section">{t('servers.ids')}</h2>
      <p>{t('servers.ids.what')}</p>
      {list.state === 'loading' && <Waiting text={t('servers.loading')} />}
      {list.state === 'failed' && <Failed load={list} />}
      {list.state === 'ok' && (
        <>
          <nav aria-label={t('servers.ids.pick')}>
            <PillTabs<string> value={String(picked ?? '')} onChange={(rk) => navigate(href(Number(rk), at))}
              options={list.data.copies.map((c) => ({ value: String(c.rating_key), label: copyLabel(c) }))} />
          </nav>
          <Pager page={Math.floor(at / PICK) + 1} totalPages={Math.ceil(list.data.total / PICK)} total={list.data.total} pageSize={PICK}
            onPage={(p) => navigate(href(undefined, (p - 1) * PICK))} />
          {picked != null && <PickedIds key={picked} rk={picked} />}
        </>
      )}
    </>
  );
}

const copyLabel = (c: Copy) => `${c.title || t('rows.untitled')} · ${c.track_artist || c.artist || t('rows.unknown')}`;

function PickedIds({ rk }: { rk: number }) {
  const load = useGet<Matches>(matchesApi('rating_key=' + rk));
  const one = useGet<Copies>(copiesApi('rating_key=' + rk));
  const c = one.state === 'ok' ? one.data.copies[0] : undefined;
  return (
    <Section title={c ? copyLabel(c) : <Px kind="id">{tf('servers.rows.copy', { k: rk })}</Px>} flush
      action={c ? <Button asChild variant="secondary" size="sm"><Link to={trackHref(rk)}>{t('servers.ids.track')}</Link></Button> : undefined}>
      <OnServersBody load={load} copy={c} rk={rk} />
    </Section>
  );
}

/** LIBRARY's track page (T15): this copy on each server, with its tier and that server's own play count, labelled. */
export function OnServers({ rk, plexPlays }: { rk: number; plexPlays: number }) {
  const load = useGet<Matches>(matchesApi('rating_key=' + rk));
  const copy = useGet<Copies>(copiesApi('rating_key=' + rk));
  return (
    <Section title={t('servers.on')} flush>
      <OnServersBody load={load} copy={copy.state === 'ok' ? copy.data.copies[0] : undefined} rk={rk} plexPlays={plexPlays} />
    </Section>
  );
}

function OnServersBody({ load, copy, rk, plexPlays }: { load: Load<Matches>; copy?: Copy; rk: number; plexPlays?: number }) {
  if (load.state === 'loading') return <Pad><Waiting text={t('servers.loading')} /></Pad>;
  if (load.state === 'failed') return <Pad><Failed load={load} /></Pad>;
  const m = load.data;
  if (m.copy && !m.copy.live) return <Pad><p>{t('servers.on.notLive')}</p></Pad>;
  const rows = m.rows?.rows ?? [];
  const plays = rows.filter((r) => r.side === 'both' && r.pair !== 'jellyfin-navidrome' && (r.right?.play_count ?? 0) > 0);
  return (
    <>
      <Group label={t('servers.on')}><List bare>
        <KeyValue label={serverName('plex')}
          hint={[tf('servers.on.ratingKey', { k: rk }), copy?.file ?? copy?.plex_path ?? '',
            plexPlays != null ? tf('servers.on.plays', { n: fmt(plexPlays), unit: t(plexPlays === 1 ? 'unit.play.one' : 'unit.play.other'), s: serverName('plex') }) : '']
            .filter(Boolean).join(' · ')}>
          <code>{String(rk)}</code>
        </KeyValue>
        {OTHER_SERVERS.map((s) => <ServerLine key={s} s={s} m={m} row={rows.find((r) => r.pair === s)} />)}
      </List></Group>
      <Pad>
        <Note>{plays.length > 0 || plexPlays != null ? t('servers.on.never') : t('servers.on.idsOnly')}</Note>
        <p><Link className="link-action" to={matchesHref(matchQuery('', { rating_key: rk }))}>{t('servers.on.rows')}</Link></p>
      </Pad>
    </>
  );
}

function ServerLine({ s, m, row }: { s: ServerId; m: Matches; row?: MatchRow }) {
  const snap = m.snapshots.find((x) => x.server === s);
  let value = t('servers.none');
  let sub: string;
  if (!snap || !snap.snapshot) sub = tf('servers.snapshot.noneWhy', { s: serverName(s) });
  else if (!row) sub = t('servers.on.noRow');
  else if (row.side === 'both' && row.right) {
    const it = row.right;
    value = it.id;
    sub = [
      tf('servers.on.tier', { tier: tierIn(row.tier ?? '') }) + (row.how === 'loose' ? ` (${t('servers.note.loose')})` : '')
        + (row.mbid_from ? ` (${tf('servers.on.mbidFrom', { s: serverName(row.mbid_from) })})` : '')
        + (row.multi_part ? ` (${t('servers.note.multi_part')})` : '') + (row.shared ? ` (${t('servers.note.shared_file')})` : ''),
      it.file ?? (it.hidden ? t('servers.on.hidden') : t('servers.none')),
      it.duration_ms != null ? duration(Math.round(it.duration_ms / 1000)) : '',
      tf('servers.on.plays', { n: fmt(it.play_count ?? 0), unit: t(it.play_count === 1 ? 'unit.play.one' : 'unit.play.other'), s: serverName(s) }),
    ].filter(Boolean).join(' · ');
  } else {
    value = t('servers.on.notMatched');
    sub = `${reasonName(row.reason ?? '')}: ${m.reasons[row.reason ?? ''] ?? ''}`;
  }
  return <KeyValue label={serverName(s)} hint={sub}><code>{value}</code></KeyValue>;
}

// --- The rows pages -----------------------------------------------------------------------------------------

/** A row of the servers' rows pages: numbered, its line's mark, why it's here (W3). */
function ServerRow({ position, module, title, subtitle, why, to }: { position: number; module: ModuleId; title: string; subtitle: string; why: ReactNode; to?: string }) {
  return (
    <TrackRow position={position} title={title} to={to} subtitle={subtitle} detail={why}
      mark={<SectionMark section={MODULE_SECTION[module]} code={badge(module)} size="sm" />}
      showLabel={t('kit.why.show')} hideLabel={t('kit.why.hide')} />
  );
}

const issueNames = (c: Copy) => c.issues.map((i) => tMaybe(`servers.issue.${i}`) ?? i).join(', ');

/** Why a copy is in these rows (W3): its file key, song, match key and issues. */
export function copyWhy(c: Copy): string {
  return [
    tf('servers.on.ratingKey', { k: c.rating_key }),
    c.file ? tf('servers.why.file', { f: c.file }) : tf('servers.why.noFile', { p: c.plex_path ?? t('servers.none') }),
    c.song ? tf('servers.why.song', { s: c.song }) : '',
    c.match_key ? tf('servers.why.key', { k: c.match_key }) : '',
    c.duration_ms != null ? duration(Math.round(c.duration_ms / 1000)) : t('servers.why.noDuration'),
    c.issues.length ? tf('servers.why.issues', { i: issueNames(c) }) : t('servers.why.clean'),
  ].filter(Boolean).join(' · ');
}

/** PX (TX3): a rows page's link back to its number page, "About this number". */
function AboutNumber({ rows }: { rows: string }) {
  const to = rowsToNumber(rows);
  return to ? <div className="controls"><Onward to={to} label={t('px.about')} /></div> : null;
}

/** The copies behind an identity count, 50 a page, with the rule that selected them. */
export function ServerCopies({ query }: { query: string }) {
  const q = copyQuery(query);
  const load = useGet<Copies>(copiesApi(q));
  const navigate = useNavigate();
  return (
    <Page>
      <ModuleHead module="S" screen={copiesTitle(query)} back={{ to: SERVERS_PATH, label: backTo('servers.rows.back') }} />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed load={load} />}
      {load.state === 'ok' && (() => {
        const l = load.data;
        return (
          <>
            <p className="text-15">{tf('servers.rows.total', { n: n(l.total, 'copy'), a: fmt(l.total ? l.offset + 1 : 0), b: fmt(l.offset + l.copies.length) })}</p>
            <AboutNumber rows={`${SERVER_COPIES}${query ? `?${query.replace(/^\?/, '')}` : ''}`} />
            <Note>{`${t('rows.rule')}: ${l.rule}.`}</Note>
            {l.copies.length === 0 ? <p>{t('servers.rows.none')}</p> : (
              <List>
                {l.copies.map((c, i) => (
                  <ServerRow key={c.rating_key} position={l.offset + i + 1} module="L" title={c.title || t('rows.untitled')}
                    subtitle={[c.track_artist || c.artist || t('rows.unknown'), c.album].filter(Boolean).join(' · ')}
                    why={copyWhy(c)} to={trackHref(c.rating_key)} />
                ))}
              </List>
            )}
            <Pager page={Math.floor(l.offset / l.limit) + 1} totalPages={Math.ceil(l.total / l.limit)} total={l.total} pageSize={l.limit}
              onPage={(p) => navigate(copiesHref(copyQuery(query, { offset: (p - 1) * l.limit })))} />
          </>
        );
      })()}
    </Page>
  );
}

const isCopy = (x: MatchRow['left']): x is Copy & Partial<Item> => !!x && 'rating_key' in x && x.rating_key != null;

function sideLine(server: ServerId, x: MatchRow['left']): string {
  if (!x) return '';
  if (isCopy(x)) return tf('servers.why.plexSide', { k: x.rating_key, f: x.file ?? x.plex_path ?? t('servers.none') });
  const it = x as Item;
  return tf('servers.why.itemSide', {
    s: serverName(server), id: it.id, f: it.file ?? (it.hidden ? t('servers.on.hidden') : it.path ?? t('servers.none')),
  });
}

const sides = (p: PairId): ServerId[] => (p === 'jellyfin-navidrome' ? ['jellyfin', 'navidrome'] : ['plex', p]);

/** Why a row is here (W3): both sides, the tier and how, or the one reason. */
export function matchWhy(r: MatchRow, reasons: Record<string, string>): string {
  const [ls, rs] = sides(r.pair);
  if (r.side === 'both') {
    return [
      sideLine(ls, r.left), sideLine(rs, r.right),
      tf('servers.on.tier', { tier: tierIn(r.tier ?? '') }),
      r.how === 'loose' ? t('servers.note.loose') : '',
      r.shared ? t('servers.note.shared_file') : '',
      r.multi_part ? t('servers.note.multi_part') : '',
      r.mbid_from ? tf('servers.on.mbidFrom', { s: serverName(r.mbid_from) }) : '',
      r.via != null ? tf('servers.why.via', { k: r.via }) : '',
      r.right?.play_count ? tf('servers.on.plays', { n: fmt(r.right.play_count), unit: t(r.right.play_count === 1 ? 'unit.play.one' : 'unit.play.other'), s: serverName(rs) }) : '',
    ].filter(Boolean).join(' · ');
  }
  const side = r.side === 'left' ? sideLine(ls, r.left) : sideLine(rs, r.right);
  return [side, `${t('servers.on.notMatched')}: ${reasonName(r.reason ?? '')}`, reasons[r.reason ?? ''] ?? ''].filter(Boolean).join(' · ');
}

/** The match rows behind a pair's count, 50 a page, with the rule that selected them. */
export function ServerMatches({ query }: { query: string }) {
  const q = matchQuery(query);
  const load = useGet<Matches>(matchesApi(q));
  const navigate = useNavigate();
  return (
    <Page>
      <ModuleHead module="S" screen={matchesTitle(query)} back={{ to: SERVERS_PATH, label: backTo('servers.rows.back') }} />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed load={load} />}
      {load.state === 'ok' && (() => {
        const rows = load.data.rows;
        if (!rows) return <p>{t('servers.rows.none')}</p>;
        return (
          <>
            <p className="text-15">{tf('servers.rows.totalRows', { n: fmt(rows.total), a: fmt(rows.total ? rows.offset + 1 : 0), b: fmt(rows.offset + rows.rows.length) })}</p>
            <AboutNumber rows={`${SERVER_MATCHES}${query ? `?${query.replace(/^\?/, '')}` : ''}`} />
            <Note>{`${t('rows.rule')}: ${rows.rule}. ${load.data.read_only}`}</Note>
            {rows.rows.length === 0 ? <p>{t('servers.rows.none')}</p> : (
              <List>
                {rows.rows.map((r, i) => {
                  const x = (r.left ?? r.right)!;
                  const rk = isCopy(r.left) ? r.left.rating_key : null;
                  const [ls, rs] = sides(r.pair);
                  const where = r.side === 'both' ? pairName(r.pair) : tf('servers.rows.only', { s: serverName(r.side === 'left' ? ls : rs) });
                  return (
                    <ServerRow key={`${r.pair}-${i + rows.offset}`} position={rows.offset + i + 1} module="S"
                      title={x.title || t('rows.untitled')}
                      subtitle={[where, ('track_artist' in x && x.track_artist) || x.artist || t('rows.unknown'), x.album].filter(Boolean).join(' · ')}
                      why={matchWhy(r, load.data.reasons)} to={rk != null ? trackHref(rk) : undefined} />
                  );
                })}
              </List>
            )}
            <Pager page={Math.floor(rows.offset / rows.limit) + 1} totalPages={Math.ceil(rows.total / rows.limit)} total={rows.total} pageSize={rows.limit}
              onPage={(p) => navigate(matchesHref(matchQuery(query, { offset: (p - 1) * rows.limit })))} />
          </>
        );
      })()}
    </Page>
  );
}

/** SETUP's card for the servers: each one's status in words, opening the SERVERS page. */
export function ServersCard() {
  const load = useGet<Servers>('/api/servers');
  return (
    <Section title={t('servers.title')} flush>
      {load.state === 'loading' && <Pad><Waiting text={t('servers.loading')} /></Pad>}
      {load.state === 'failed' && <Pad><StatusBadge state="needs" label={t('servers.failed')} /></Pad>}
      {load.state === 'ok' && (
        <List bare>
          {load.data.servers.map((s) => {
            const st = plexState(s);
            return <KeyValue key={s.server} label={serverName(s.server)}><StatusBadge state={st.state} label={st.label} /></KeyValue>;
          })}
        </List>
      )}
      <Pad>
        <Note>{t('servers.card.what')}</Note>
        <Button asChild variant="secondary" size="sm"><Link to={SERVERS_PATH}>{t('servers.open')}</Link></Button>
      </Pad>
    </Section>
  );
}
