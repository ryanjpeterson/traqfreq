import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { List, Page, Section } from '@/components/ui/kit';
import { KeyValue } from '@/components/jimbo-pending/KeyValue';
import { ModuleHead } from '@/components/ModuleHead';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { count, dayLabel, fmt } from '@/app/history';
import { summary } from '@/app/gates';
import { tracksHref, valueLabel, type GateField, type GateRow, type LibraryGate } from '@/app/library';
import { Check, Note, Pad, Rows, Waiting } from './blocks';

const short = (v: unknown) => {
  const s = JSON.stringify(v);
  return s && s.length > 120 ? `${s.slice(0, 117)}...` : String(s);
};

/** Every LIBRARY number jimbo-dj stored (library.stats, library.charts) next to traqfreq's (P2 gate, T12; F12).
 *  On jimbo-ui from T31d; the P2 card is GateCard in gates.tsx. */
export function LibraryCompare() {
  const load = useGet<LibraryGate>('/api/library/compare');
  return (
    <Page>
      <ModuleHead module="L" screen={t('libcompare.title')} back lede={t('libcompare.intro')}
        actions={load.state === 'ok' ? <StatusBadge state={load.data.passed ? 'ready' : 'needs'} label={t(load.data.passed ? 'compare.passed' : 'compare.notPassed')} /> : undefined} />
      {load.state === 'loading' && <Waiting text={t('libcompare.loading')} />}
      {load.state === 'failed' && <div><StatusBadge state="needs" label={t('libcompare.failed')} /></div>}
      {load.state === 'ok' && <GateBody g={load.data} />}
    </Page>
  );
}

function GateBody({ g }: { g: LibraryGate }) {
  return (
    <>
      <div className="space-y-1">
        <p className="text-15">{summary(g)}</p>
        <Note>{`${g.rules.fresh}. ${g.rules.passed}.`}</Note>
        {g.stored === 0 && <p>{t('libcompare.none')}</p>}
      </div>
      {g.rows.map((r) => <GateSection key={r.name} r={r} />)}
      <Section title={t('libcompare.rules')} flush>
        <List bare>
          {Object.entries(g.chart_rules).map(([k, v]) => <KeyValue key={k} layout="stacked" label={<code>{k}</code>}>{v}</KeyValue>)}
        </List>
        <Pad><Note>{tf('libcompare.zone', { tz: g.timezone })}</Note></Pad>
      </Section>
      <Note>{tf('libcompare.notInP2', { what: Object.entries(g.not_in_p2).map(([k, v]) => `${k} (${v})`).join('; ') })}</Note>
    </>
  );
}

function GateSection({ r }: { r: GateRow }) {
  const title = t(`libcompare.${r.name}` as StringKey);
  const state = r.matches ? t('compare.match') : r.fresh ? t('compare.differs') : t('compare.differsStale');
  return (
    <Section title={`${title} · ${r.name}`} flush action={<StatusBadge state={r.matches ? 'ready' : r.fresh ? 'needs' : 'off'} label={state} />}>
      <Pad>
        <Note>
          {[tf('compare.fields', { m: fmt(r.matching), n: count(r.compared, 'field') }),
            tf('libcompare.stamp', { built: r.built_at ? dayLabel(r.built_at.slice(0, 10)) : '?', fresh: r.fresh ? t('compare.fresh') : t('compare.stale') })].join(' · ')}
        </Note>
      </Pad>
      <Rows label={title}>
        {r.fields.map((f) => <FieldLine key={f.field} f={f} />)}
      </Rows>
    </Section>
  );
}

type Bar = { label: string; jd: unknown; tq: unknown; rows?: string };

/** A distribution's bars (a list of {label, value} or a {value: count} dict), jimbo-dj's next to traqfreq's. */
function bars(f: GateField): Bar[] | null {
  const rows = typeof f.rows === 'object' ? f.rows : undefined;
  const asMap = (v: unknown): Map<string, unknown> | null => {
    if (Array.isArray(v)) {
      if (!v.every((b) => b && typeof b === 'object' && 'label' in b && 'value' in b)) return null;
      return new Map(v.map((b) => [String((b as { label: unknown }).label), (b as { value: unknown }).value]));
    }
    if (v && typeof v === 'object' && Object.values(v).every((x) => typeof x === 'number')) return new Map(Object.entries(v));
    return null;
  };
  const jd = asMap(f.jimbodj);
  const tq = asMap(f.traqfreq) ?? new Map();
  if (!jd) return null;
  const labels = [...jd.keys(), ...[...tq.keys()].filter((k) => !jd.has(k))];
  return labels.map((label) => ({ label, jd: jd.get(label), tq: tq.get(label), rows: rows?.[label] }));
}

function FieldLine({ f }: { f: GateField }) {
  const [open, setOpen] = useState(false);
  const list = f.matches === null ? null : bars(f);
  const scalar = f.size === undefined;
  let detail: string;
  if (f.matches === null) detail = tf('libcompare.skipped', { why: f.skipped ?? '' });
  else if (scalar) detail = f.matches ? tf('libcompare.same', { v: short(f.jimbodj) }) : tf('libcompare.value', { jd: short(f.jimbodj), tq: short(f.traqfreq) });
  else {
    const n = count(list ? list.length : f.size ?? 0, list ? 'bar' : 'entry');
    detail = f.matches ? tf('libcompare.entries', { n }) : tf('libcompare.entriesDiffer', { n, diff: short(f.first_diff) });
  }
  const status = f.matches === null ? { state: 'off' as const, label: t('libcompare.notCompared') }
    : { state: f.matches ? 'ready' as const : 'needs' as const, label: t(f.matches ? 'compare.match' : 'compare.differs') };
  const rowsHref = typeof f.rows === 'string' ? tracksHref(f.rows) : null;
  return (
    <Check name={f.field} {...status}>
      <Note>{detail}</Note>
      {(rowsHref || (list && list.length > 0)) && (
        <div className="controls">
          {rowsHref && (
            <Button asChild variant="ghost" size="sm">
              <Link to={rowsHref}>{t('libcompare.showRows')}<span className="sr-only">{`, ${f.field}`}</span></Link>
            </Button>
          )}
          {list && list.length > 0 && (
            <Button variant="ghost" size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>
              {t(open ? 'libcompare.hideBars' : 'libcompare.showBars')}<span className="sr-only">{`, ${f.field}`}</span>
            </Button>
          )}
        </div>
      )}
      {open && list && (
        <ul className="space-y-1.5" aria-label={tf('libcompare.barsOf', { field: f.field })}>
          {list.map((b) => (
            <li key={b.label} className="flex min-w-0 flex-wrap items-center justify-between gap-2">
              <span className="flex min-w-0 flex-wrap items-baseline gap-x-2 break-words">
                {b.rows != null
                  ? <Link className="link-action" to={tracksHref(b.rows)}>{valueLabel(b.label)}</Link>
                  : <strong>{valueLabel(b.label)}</strong>}
                <span className="meta">{tf('libcompare.bar', { jd: short(b.jd), tq: short(b.tq) })}</span>
              </span>
              {JSON.stringify(b.jd) !== JSON.stringify(b.tq) && <StatusBadge state="needs" label={t('compare.differs')} />}
            </li>
          ))}
        </ul>
      )}
    </Check>
  );
}
