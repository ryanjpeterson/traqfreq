import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { List, Page, Section } from '@/components/ui/kit';
import { TrackRow } from '@/components/jimbo-pending/TrackRow';
import { ModuleHead } from '@/components/ModuleHead';
import { NumLink } from '@/components/NumLink';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf, tMaybe, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { count, fmt } from '@/app/history';
import {
  PROPOSALS_API, PROPOSAL_GROUPS, TAGS_PROPOSALS, fixInPlexHref, params, proposalsApi, proposalsHref,
  tagAlbumHref, type AuditCheck, type Change, type Fix, type Inbox, type ProposalAlbum, type ProposalAlbums,
  type ProposalGroup, type Rec, type RuleQuestion,
} from '@/app/tags';
import { Line, MoreToggle, Note, Pad, Rows, Waiting } from './blocks';
import { Failed, OffsetPager, tagsMark } from './Tags';

/** T22 on jimbo-ui (T31f): the proposals inbox and the albums behind its numbers. Shown, never applied. */

const FIRST = 15;  // jimbo-dj's overview shows its top 15 fixes (and 12 suggestions); the rest behind a toggle

/** One fix, in words: add Metal, remove 2010s, rename "doom metal" to Doom Metal. */
export function fixWords(f: Pick<Fix, 'op' | 'tag' | 'to'>): string {
  if (f.op === 'add') return f.tag ? tf('tags.prop.op.add', { tag: f.tag }) : t('tags.prop.op.untagged');
  if (f.op === 'remove') return tf('tags.prop.op.remove', { tag: f.tag ?? '' });
  return tf('tags.prop.op.rename', { tag: f.tag ?? '', to: f.to.join(' + ') });
}

/** A change Fix in Plex's preview would make, as its preview says it (jimbo-dj's TagFix why()). */
export function changeWords(c: Change): string {
  const base = fixWords({ op: c.op, tag: c.tag, to: c.to ?? [] });
  return c.because?.length ? `${base} ${tf('tags.prop.for', { s: c.because.join(', ') })}` : base;
}

function srcWords(src: string, v: number): string {
  const name = tMaybe(`tags.prop.src.${src}`) ?? src;
  if (src === 'mb-release' || src === 'mb-artist') return `${name} ${count(v, 'vote')}`;
  if (src === 'plex' || src === 'plex-artist') return name;
  return `${name} ${Math.round(v * 100)}%`;
}

export function recWords(r: Rec): string {
  return `${r.tag} (${Object.entries(r.sources).map(([s, v]) => srcWords(s, v)).join(', ')})`;
}

/** An album's proposed change in one line: before, after Fix in Plex's preview, why, and the rest. */
export function proposalWhy(a: ProposalAlbum): string {
  const none = t('tags.prop.noTags');
  const parts = [tf('tags.prop.before', { s: a.before.join(', ') || none })];
  parts.push(a.changes.length ? tf('tags.prop.after', { s: a.after.join(', ') || none }) : t('tags.prop.unchanged'));
  if (a.changes.length) parts.push(tf('tags.prop.changes', { s: a.changes.map(changeWords).join('; ') }));
  const left = a.issues.filter((i) => !a.changes.some((c) => c.kind === i.kind && c.tag === i.tag));
  if (left.length) parts.push(tf('tags.prop.issues', { s: left.map((i) => `${tMaybe(`tags.prop.kind.${i.kind}`) ?? i.kind}: ${changeWords(i)}`).join('; ') }));
  if (a.recs.length) parts.push(tf('tags.prop.recs', { s: a.recs.map(recWords).join('; ') }));
  if (a.ladder.length) parts.push(tf('tags.prop.ladderLine', { s: a.ladder.map((p) => `${p.tag} ${tf('tags.prop.for', { s: p.because.join(', ') })}`).join('; ') }));
  parts.push(tf('tags.prop.proposed', { s: a.proposed.join(', ') || none }));
  return parts.join(' · ');
}

/** Fix in Plex stays in jimbo-dj until P6: said, with a link there. */
function FixInPlexCard({ f }: { f: Inbox['fix_in_plex'] }) {
  return (
    <Section title={t('tags.prop.where.label')} action={<StatusBadge state="off" label={t('tags.prop.where.status')} />}>
      <div className="space-y-3">
        <p className="text-15">{tf('tags.prop.where.body', { until: f.until })}</p>
        <Button asChild variant="secondary" size="sm"><Link to={fixInPlexHref(f)} reloadDocument>{t('tags.prop.where.open')}</Link></Button>
      </div>
    </Section>
  );
}

function Toggle({ n, open, setOpen }: { n: number; open: boolean; setOpen: (v: boolean) => void }) {
  if (n <= FIRST) return null;
  return <Pad><div><MoreToggle open={open} onToggle={() => setOpen(!open)} label={tf(open ? 'tags.prop.fewer' : 'tags.prop.all', { n })} /></div></Pad>;
}

/** A group of the inbox: its rows, whose rule it is (jimbo-dj's or traqfreq's own) and the rule. */
function Group({ title, note, by, children }: { title: string; note: string; by: 'jimbodj' | 'traqfreq'; children: ReactNode }) {
  return (
    <Section title={title} flush>
      <Pad><Note>{`${t(by === 'jimbodj' ? 'tags.prop.byJimbodj' : 'tags.prop.byTraqfreq')} ${note}`}</Note></Pad>
      {children}
    </Section>
  );
}

/** A row of the inbox: what, a line under it, and its albums (F1). */
function Item({ label, hint, n, to, of }: { label: string; hint: string; n: number; to: string; of: string }) {
  return <Line label={label} hint={hint}><NumLink to={to} text={count(n, 'album')} of={of} /></Line>;
}

const None = ({ text }: { text: string }) => <Pad><p>{text}</p></Pad>;

function Fixes({ d }: { d: Inbox }) {
  const [open, setOpen] = useState(false);
  const shown = open ? d.fixes : d.fixes.slice(0, FIRST);
  return (
    <Group title={t('tags.prop.fixes')} note={`${t('rows.rule')}: ${d.rule.fix}.`} by="jimbodj">
      {d.fixes.length === 0 ? <None text={t('tags.prop.noFixes')} /> : (
        <Rows label={t('tags.prop.fixes')}>
          {shown.map((f) => <Item key={f.id} label={fixWords(f)} hint={f.label} n={f.albums} to={proposalsHref('fix', f.id)} of={fixWords(f)} />)}
        </Rows>
      )}
      <Toggle n={d.fixes.length} open={open} setOpen={setOpen} />
    </Group>
  );
}

function Suggestions({ d }: { d: Inbox }) {
  const [open, setOpen] = useState(false);
  const shown = open ? d.suggestions : d.suggestions.slice(0, FIRST);
  return (
    <Group title={t('tags.prop.suggestions')} note={`${t('rows.rule')}: ${d.rule.suggest}.`} by="jimbodj">
      {d.suggestions.length === 0 ? <None text={t('tags.prop.noSuggestions')} /> : (
        <Rows label={t('tags.prop.suggestions')}>
          {shown.map((s) => <Item key={s.key} label={s.tag} hint={t(s.in_use ? 'tags.prop.inUse' : 'tags.prop.notInUse')} n={s.albums} to={proposalsHref('suggest', s.key)} of={s.tag} />)}
        </Rows>
      )}
      <Toggle n={d.suggestions.length} open={open} setOpen={setOpen} />
    </Group>
  );
}

function PartLine({ m, n, k, ok, stored }: { m: number; n: number; k: StringKey; ok: boolean; stored: boolean }) {
  return (
    <Line label={tf(k, { m: fmt(m), n: fmt(n) })} hint={stored ? undefined : t('tags.prop.check.notStored')}>
      <StatusBadge state={ok ? 'ready' : 'needs'} label={t(ok ? 'compare.match' : 'compare.differs')} />
    </Line>
  );
}

/** Gate check 3: the audit's numbers here next to jimbo-dj's stored run. */
export function AuditCheckCard({ c }: { c: AuditCheck }) {
  const [open, setOpen] = useState(false);
  if (!c.stored || !c.tags || !c.issues || !c.fixes || !c.suggestions) {
    return (
      <Section title={t('tags.prop.check.label')} action={<StatusBadge state="needs" label={t('compare.notPassed')} />}>
        <p className="text-15">{t('tags.prop.check.none')}</p>
      </Section>
    );
  }
  const differing = c.tags.differing;
  return (
    <Section title={t('tags.prop.check.label')} flush
      action={<StatusBadge state={c.passed ? 'ready' : 'needs'} label={t(c.passed ? 'compare.passed' : 'compare.notPassed')} />}>
      <Rows label={t('tags.prop.check.label')}>
        <PartLine m={c.tags.ok} n={c.tags.tags} k="tags.prop.check.tags" ok={c.tags.matches} stored={c.tags.stored} />
        <PartLine m={c.issues.ok} n={c.issues.kinds} k="tags.prop.check.issues" ok={c.issues.matches} stored={c.issues.stored} />
        <PartLine m={c.fixes.ok} n={c.fixes.items} k="tags.prop.check.fixes" ok={c.fixes.matches} stored={c.fixes.stored} />
        <PartLine m={c.suggestions.ok} n={c.suggestions.items} k="tags.prop.check.suggestions" ok={c.suggestions.matches} stored={c.suggestions.stored} />
      </Rows>
      <Pad>
        <Note>{`${c.source} · ${t(c.fresh ? 'compare.fresh' : 'compare.stale')}${!c.matches && !c.fresh ? ` · ${t('compare.differsStale')}` : ''}`}</Note>
        <Note>{`${t('rows.rule')}: ${c.rule}.`}</Note>
        {differing.length > 0 && <div><MoreToggle open={open} onToggle={() => setOpen(!open)} label={tf(open ? 'tags.prop.check.hide' : 'tags.prop.check.show', { n: differing.length })} /></div>}
      </Pad>
      {differing.length > 0 && open && (
        <Rows label={t('tags.prop.check.differList')}>
          {differing.map((r) => (
            <Line key={r.key} label={r.name}
              hint={<><span className="block">{tf('tags.check.ours', { v: tagNumbers(r.traqfreq) })}</span><span className="block">{tf('tags.check.theirs', { v: tagNumbers(r.jimbodj) })}</span></>}>
              <StatusBadge state="needs" label={t('compare.differs')} />
            </Line>
          ))}
        </Rows>
      )}
    </Section>
  );
}

export function questionWords(q: RuleQuestion): string {
  return tf('tags.prop.question', { broad: q.broad, match: q.match, last: q.last });
}

function tagNumbers(r: { albums: number; artists: number; tracks: number; musicbrainz: number; sound: number; issues: unknown[] } | null): string {
  return r ? tf('tags.prop.check.numbers', { albums: fmt(r.albums), artists: fmt(r.artists), tracks: fmt(r.tracks), mb: fmt(r.musicbrainz),
    sound: fmt(r.sound), issues: fmt(r.issues.length) }) : t('tags.check.absent');
}

/** TAGS → the proposals inbox (T22): every album's proposed tag change, shown, never applied. */
export function Proposals() {
  const load = useGet<Inbox>(PROPOSALS_API);
  return (
    <Page>
      <ModuleHead module="T" screen={t('tags.prop.title')} back lede={t('tags.prop.intro')} />
      {load.state === 'loading' && <Waiting text={t('tags.prop.loading')} />}
      {load.state === 'failed' && <Failed />}
      {load.state === 'ok' && <InboxBody d={load.data} />}
    </Page>
  );
}

function InboxBody({ d }: { d: Inbox }) {
  const s = d.summary;
  return (
    <>
      <FixInPlexCard f={d.fix_in_plex} />
      <Section title={t('tags.prop.sum.label')} flush>
        <Rows label={t('tags.prop.sum.label')}>
          <Line label={<NumLink to={proposalsHref('all')} text={tf('tags.prop.sum.proposed', { n: count(s.proposed, 'album') })} />} />
        </Rows>
        <Pad><Note>{tf('tags.prop.sum.note', { albums: count(s.albums, 'album'), clean: fmt(s.clean), fixable: count(s.fixable, 'album') })}</Note></Pad>
      </Section>
      <AuditCheckCard c={d.check} />
      <Group title={t('tags.prop.kinds')} note={`${t('rows.rule')}: ${d.rule.kind}.`} by="jimbodj">
        <Rows label={t('tags.prop.kinds')}>
          {d.kinds.map((k) => <Item key={k.kind} label={k.label} hint={t(k.fixable ? 'tags.prop.fixable' : 'tags.prop.person')} n={k.albums} to={proposalsHref('kind', k.kind)} of={k.label} />)}
        </Rows>
      </Group>
      <Fixes d={d} />
      <Suggestions d={d} />
      <Group title={t('tags.prop.ladder')} note={`${t('rows.rule')}: ${d.rule.ladder}.`} by="traqfreq">
        {d.ladder.length === 0 ? <None text={t('tags.prop.noLadder')} /> : (
          <Rows label={t('tags.prop.ladder')}>
            {d.ladder.map((g) => <Item key={g.key} label={tf('tags.prop.op.add', { tag: g.tag })} hint={tf('tags.prop.for', { s: g.because.join(', ') })} n={g.albums} to={proposalsHref('ladder', g.key)} of={g.tag} />)}
          </Rows>
        )}
      </Group>
      <Group title={t('tags.prop.rules')} note={`${t('rows.rule')}: ${d.rule.rule}.`} by="traqfreq">
        {d.rules.length === 0 ? <None text={t('tags.prop.noRules')} /> : (
          <Rows label={t('tags.prop.rules')}>
            {d.rules.map((q) => <Item key={q.key} label={q.tag} hint={questionWords(q)} n={q.albums} to={proposalsHref('rule', q.key)} of={q.tag} />)}
          </Rows>
        )}
      </Group>
    </>
  );
}

function heading(d: ProposalAlbums): string {
  if (d.group === 'kind') return tf('tags.prop.albums.kind', { label: d.label ?? '' });
  if (d.group === 'fix' && d.fix) return tf('tags.prop.albums.fix', { fix: fixWords(d.fix) });
  if (d.group === 'suggest') return tf('tags.prop.albums.suggest', { tag: d.tag ?? '' });
  if (d.group === 'ladder') return tf('tags.prop.albums.ladder', { tag: d.tag ?? '' });
  if (d.group === 'rule') return tf('tags.prop.albums.rule', { tag: d.tag ?? '' });
  return t('tags.prop.albums.all');
}

/** The albums behind one of the inbox's numbers, each before and after Fix in Plex's preview. */
export function ProposalAlbums({ query }: { query: string }) {
  const p = params(query);
  const raw = p.get('group');
  const group: ProposalGroup = PROPOSAL_GROUPS.includes(raw as ProposalGroup) ? (raw as ProposalGroup) : 'all';
  const value = p.get('value') ?? undefined;
  const offset = Number(p.get('offset') ?? 0) || 0;
  const load = useGet<ProposalAlbums>(proposalsApi(group, value, offset));
  const d = load.state === 'ok' ? load.data : null;
  return (
    <Page>
      <ModuleHead module="T" screen={d ? heading(d) : t('tags.prop.albums.sub')} back={{ to: TAGS_PROPOSALS, label: t('tags.prop.title') }} />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed />}
      {d && (
        <>
          <div className="space-y-1">
            {d.question && <p className="text-15">{questionWords(d.question)}</p>}
            <p className="text-15">{tf('tags.rows.total', { n: count(d.total, 'album') })}</p>
            <Note>{`${t('rows.rule')}: ${d.rule}.`}</Note>
            <Note>{d.kinds.length ? tf('tags.prop.albums.kinds', { s: d.kinds.map((k) => tMaybe(`tags.prop.kind.${k}`) ?? k).join(', ') }) : t('tags.prop.albums.noKinds')}</Note>
          </div>
          {d.items.length === 0 ? <p>{t('tags.rows.none')}</p> : (
            <List>
              {d.items.map((a, i) => (
                <TrackRow key={a.album_key} position={d.offset + i + 1} mark={tagsMark()} title={a.title || t('rows.untitled')} to={tagAlbumHref(a.album_key)}
                  subtitle={[a.artist || t('rows.unknown'), a.year].filter(Boolean).join(' · ')}
                  detail={proposalWhy(a)} defaultOpen showLabel={t('kit.why.show')} hideLabel={t('kit.why.hide')} />
              ))}
            </List>
          )}
          <OffsetPager total={d.total} limit={d.limit} offset={d.offset} href={(o) => proposalsHref(group, value, o)} />
        </>
      )}
    </Page>
  );
}
