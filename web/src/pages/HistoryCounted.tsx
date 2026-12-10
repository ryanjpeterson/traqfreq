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
import { BySource, CacheNote, Parts, RowsLink } from './History';
import { NumLink, Px } from '@/components/NumLink';
import { HISTORY_COUNTED } from '@/app/route';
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
      <div id="gaps"><Section plain title={t('counted.gaps')}>
        <div className="space-y-3">
          <p className="text-15">
            <Parts k="counted.gaps.summary" vars={{
              repeats: <RowsLink n={g.repeats} unit="listen" filter={{ status: 'repeat' }} />,
              duplicates: <RowsLink n={g.duplicates} unit="listen" filter={{ status: 'duplicate' }} />,
              // PX (TX5): those without a listen in the window are each pair's "none" bar below.
              found: g.not_found ? <Parts k="counted.gaps.someMissing" vars={{ n: <NumLink text={count(g.not_found, 'listen')} to={`${HISTORY_COUNTED}#gaps`} /> }} /> : t('counted.gaps.allFound'),
            }} />
          </p>
          <Note><Px kind="rule">{t('counted.gaps.rule')}</Px></Note>
          <Columns>
            {g.pairs.map((p) => <PairCard key={`${p.source}-${p.of}`} p={p} />)}
          </Columns>
        </div>
      </Section></div>

      <Section plain title={t('counted.checks')}>
        <div className="space-y-3">
          <Note><Parts k="counted.checks.rule" vars={{ n: <RowsLink n={c.checks.plays_checked} unit="play" filter={{ status: 'play' }} /> }} /></Note>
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
      to: historyNum({ ...base, gap: `${b.min}-${b.max}` }),
    })),
    { id: 'none', label: t('counted.bucket.none'), value: p.not_found, to: historyNum({ ...base, gap: 'none' }) },
  ];
  return (
    <Section title={label}>
      <div className="space-y-3">
        <p className="text-15"><RowsLink n={p.listens} unit="listen" filter={base} />{'. '}<Px kind="rule">{window}</Px></p>
        {/* PX (TX5): every bar opens its number (a zero too); the chart's labels and its screen-reader table are its axis. */}
        <div data-px="axis"><BarChart title={label} items={items} format={(n) => fmt(n)} /></div>
        {p.beyond > 0 && <Note>{`${t('counted.bucket.beyond')}: `}<NumLink text={count(p.beyond, 'listen')} to={historyNum(base)} /></Note>}
      </div>
    </Section>
  );
}

function CheckCard({ id, r, tz }: { id: CheckId; r: CheckReport; tz: string }) {
  const name = t(`counted.${id}` as StringKey);
  // PX (TX5): a check's findings are its rows, listed below (the newest); its count opens that list.
  const list = `${HISTORY_COUNTED}#check-${id}`;
  const found = id === 'burst'
    ? <Parts k="counted.burst.found" vars={{ n: <NumLink text={count(r.findings, 'finding')} to={list} />, held: <NumLink text={count(r.plays, 'play')} to={list} /> }} />
    : <Parts k="counted.found" vars={{ n: <NumLink text={count(r.findings, 'finding')} to={list} />, plays: <NumLink text={count(r.plays, 'play')} to={list} /> }} />;
  return (
    <Section title={name} flush action={<StatusBadge state="off" label={t('counted.report')} />}>
      <Pad>
        <p data-px="rule">{t(`counted.${id}.body` as StringKey)}</p>
        <p className="font-semibold">{found}</p>
        {r.findings === 0 && <p>{t('counted.none')}</p>}
      </Pad>
      {r.findings > 0 && (
        <>
          <Pad><Label id={`check-${id}`}><Px kind="label">{tf('counted.newest', { n: fmt(r.newest.length) })}</Px></Label></Pad>
          <Rows label={name}>
            {r.newest.map((f) => <FindingRow key={f.start} f={f} tz={tz} />)}
          </Rows>
        </>
      )}
      <Pad><Note><Px kind="rule">{tf('counted.rule', { rule: r.rule })}</Px></Note></Pad>
    </Section>
  );
}

function FindingRow({ f, tz }: { f: Finding; tz: string }) {
  const what = f.songs === 1 ? [f.artist, f.title].filter(Boolean).join(' · ') : '';
  return (
    <Line label={<Parts k="counted.finding" vars={{
        when: <Px kind="date">{localTime(f.first, tz)}</Px>, tz,
        plays: <RowsLink n={f.plays} unit="play" filter={{ status: 'play', start: f.start, end: f.end }} />,
        songs: <Px kind="fact">{count(f.songs, 'song')}</Px>,
      }} />}
      hint={<><Px kind="fact">{[what, f.gap_s != null && tf('counted.finding.gap', { gap: duration(f.gap_s) })].filter(Boolean).join(' · ')}</Px>
        {Object.keys(f.sources).length > 0 && ' · '}<BySource by={f.sources} filter={{ status: 'play', start: f.start, end: f.end }} /></>}>
      <RowsLink n={f.plays} unit="play" filter={{ status: 'play', start: f.start, end: f.end }} />
    </Line>
  );
}
