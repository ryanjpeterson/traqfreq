import { BarChart, Columns, Page, Section } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import {
  count, duration, fmt, localTime, rowsHref, sourceName,
  type CheckReport, type Counted, type Finding, type GapBucket, type GapPair,
} from '@/app/history';
import { historyNum } from '@/app/numbers';
import { CacheNote, RowsLink } from './History';
import { Label, Line, Note, Pad, Problem, Rows, Waiting } from './blocks';

type CheckId = 'burst' | 'loop' | 'rhythm';
const CHECKS: CheckId[] = ['burst', 'loop', 'rhythm'];

/** "Up to 10 s", "Over 30 s, up to 1 min". */
export function bucketLabel(b: GapBucket, i: number, all: GapBucket[]): string {
  return i === 0 ? tf('counted.bucket.first', { b: duration(b.max) })
    : tf('counted.bucket.range', { a: duration(all[i - 1].max), b: duration(b.max) });
}

/** Counted once (T7, F6): the listen each repeat and duplicate is of and how far apart, then the read-only checks.
 *  On jimbo-ui from T31e. */
export function HistoryCounted() {
  const load = useGet<Counted>('/api/history/counted');
  return (
    <Page>
      <ModuleHead module="H" screen={t('counted.title')} back lede={t('counted.intro')} />
      {load.state === 'loading' && <Waiting text={t('counted.loading')} />}
      {load.state === 'failed' && <Problem title={t('history.failed')} body={t('history.failedBody')} />}
      {load.state === 'ok' && <CountedBody c={load.data} />}
    </Page>
  );
}

function CountedBody({ c }: { c: Counted }) {
  const g = c.gaps;
  const tz = c.timezone ?? 'UTC';
  return (
    <>
      <Section plain title={t('counted.gaps')}>
        <div className="space-y-3">
          <p className="text-15">
            {tf('counted.gaps.summary', {
              repeats: count(g.repeats, 'listen'),
              duplicates: count(g.duplicates, 'listen'),
              found: g.not_found ? tf('counted.gaps.someMissing', { n: count(g.not_found, 'listen') }) : t('counted.gaps.allFound'),
            })}
          </p>
          <Note>{t('counted.gaps.rule')}</Note>
          <Columns>
            {g.pairs.map((p) => <PairCard key={`${p.source}-${p.of}`} p={p} />)}
          </Columns>
        </div>
      </Section>

      <Section plain title={t('counted.checks')}>
        <div className="space-y-3">
          <Note>{tf('counted.checks.rule', { n: count(c.checks.plays_checked, 'play') })}</Note>
          <Columns count={3}>
            {CHECKS.map((k) => <CheckCard key={k} id={k} r={c.checks[k]} tz={tz} />)}
          </Columns>
        </div>
      </Section>

      <CacheNote cache={c.cache} />
    </>
  );
}

/** One source pair's gaps as bars (F5, F6): each bucket inside the window opens its rows, then "no listen in the
 *  window"; the chart's table is its list view. */
function PairCard({ p }: { p: GapPair }) {
  const label = p.kind === 'repeat'
    ? tf('counted.pair.repeat', { source: sourceName(p.source) })
    : tf('counted.pair.duplicate', { source: sourceName(p.source), of: sourceName(p.of) });
  const window = p.windows.length > 1
    ? tf('counted.pair.windows', { a: duration(p.windows[0]), b: duration(p.windows[p.windows.length - 1]) })
    : tf('counted.pair.window', { w: duration(p.windows[0]) });
  const base = { status: p.kind, source: p.source, of: p.of } as const;
  // Only the buckets inside this pair's window (a repeat's window is 30 s), so the chart isn't padded with zeros.
  const widest = p.windows[p.windows.length - 1];
  const shown = p.buckets.filter((b) => b.min <= widest);
  const items = [
    ...shown.map((b, i) => ({
      id: String(b.min), label: bucketLabel(b, i, p.buckets), value: b.listens,
      to: b.listens ? historyNum({ ...base, gap: `${b.min}-${b.max}` }) : undefined,
    })),
    { id: 'none', label: t('counted.bucket.none'), value: p.not_found, to: p.not_found ? historyNum({ ...base, gap: 'none' }) : undefined },
  ];
  return (
    <Section title={label}>
      <div className="space-y-3">
        <p className="text-15">{`${count(p.listens, 'listen')}. ${window}`}</p>
        <BarChart title={label} items={items} format={(n) => fmt(n)} />
        {p.beyond > 0 && <Note>{`${t('counted.bucket.beyond')}: ${count(p.beyond, 'listen')}`}</Note>}
      </div>
    </Section>
  );
}

function CheckCard({ id, r, tz }: { id: CheckId; r: CheckReport; tz: string }) {
  const name = t(`counted.${id}` as StringKey);
  const found = id === 'burst'
    ? tf('counted.burst.found', { n: count(r.findings, 'finding'), held: count(r.plays, 'play') })
    : tf('counted.found', { n: count(r.findings, 'finding'), plays: count(r.plays, 'play') });
  return (
    <Section title={name} flush action={<StatusBadge state="off" label={t('counted.report')} />}>
      <Pad>
        <p>{t(`counted.${id}.body` as StringKey)}</p>
        <p className="font-semibold">{found}</p>
        {r.findings === 0 && <p>{t('counted.none')}</p>}
      </Pad>
      {r.findings > 0 && (
        <>
          <Pad><Label>{tf('counted.newest', { n: fmt(r.newest.length) })}</Label></Pad>
          <Rows label={name}>
            {r.newest.map((f) => <FindingRow key={f.start} f={f} tz={tz} />)}
          </Rows>
        </>
      )}
      <Pad><Note>{tf('counted.rule', { rule: r.rule })}</Note></Pad>
    </Section>
  );
}

function FindingRow({ f, tz }: { f: Finding; tz: string }) {
  const what = f.songs === 1 ? [f.artist, f.title].filter(Boolean).join(' · ') : '';
  return (
    <Line label={tf('counted.finding', { when: localTime(f.first, tz), tz, plays: count(f.plays, 'play'), songs: count(f.songs, 'song') })}
      hint={[what, f.gap_s != null && tf('counted.finding.gap', { gap: duration(f.gap_s) }),
        Object.entries(f.sources).map(([s, n]) => `${sourceName(s)} ${fmt(n)}`).join(' · ')].filter(Boolean).join(' · ')}>
      <RowsLink n={f.plays} unit="play" filter={{ status: 'play', start: f.start, end: f.end }} />
    </Line>
  );
}
