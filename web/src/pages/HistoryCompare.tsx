import { Link } from 'react-router-dom';
import { Page, Section } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf } from '@/copy/t';
import { useGet } from '@/app/api';
import { MODULE_PATH } from '@/app/route';
import { count, fmt } from '@/app/history';
import { Px } from '@/components/NumLink';
import { periodName, wrappedHref, type Compare, type CompareField, type CompareRow } from '@/app/periods';
import { Failed } from './HistoryWrapped';
import { CacheNote } from './History';
import { Check, Note, Pad, Rows, Waiting } from './blocks';
import { SummaryLinks } from './gates';

const short = (v: unknown) => {
  const s = JSON.stringify(v);
  return s && s.length > 120 ? `${s.slice(0, 117)}...` : String(s);
};

/** Every number jimbo-dj stored for HISTORY next to traqfreq's (P1 gate, T8; F12). On jimbo-ui from T31e; the P1
 *  card on HISTORY and SETUP is GateCard in gates.tsx. */
export function HistoryCompare() {
  const load = useGet<Compare>('/api/history/compare');
  return (
    <Page>
      <ModuleHead module="H" screen={t('compare.title')} back lede={t('compare.intro')}
        actions={load.state === 'ok' ? <StatusBadge state={load.data.passed ? 'ready' : 'needs'} label={t(load.data.passed ? 'compare.passed' : 'compare.notPassed')} /> : undefined} />
      {load.state === 'loading' && <Waiting text={t('compare.loading')} />}
      {load.state === 'failed' && <Failed />}
      {load.state === 'ok' && (
        <>
          <div className="space-y-1">
            <p className="text-15"><SummaryLinks c={load.data} gate="history" /></p>
            <Note>{`${load.data.rules.fresh}. ${load.data.rules.passed}.`}</Note>
            {load.data.stored === 0 && <p>{t('compare.none')}</p>}
          </div>
          <Section title={t('compare.rows')} flush>
            <Rows label={t('compare.title')}>
              {load.data.rows.map((r) => <CompareLine key={`${r.name}-${r.params}`} r={r} />)}
            </Rows>
            <Pad><Note><Px kind="label">{tf('wrapped.notInP1', { what: Object.values(load.data.not_in_p1).join('; ') })}</Px></Note></Pad>
          </Section>
          <CacheNote cache={load.data.cache} />
        </>
      )}
    </Page>
  );
}

function CompareLine({ r }: { r: CompareRow }) {
  const name = r.name === 'history.overview' ? t('compare.overview') : tf('compare.wrapped', { period: periodName(r.params) });
  const href = r.name === 'history.wrapped' ? wrappedHref(r.params) : MODULE_PATH.H;
  const state = r.matches ? t('compare.match') : r.fresh ? t('compare.differs') : t('compare.differsStale');
  const bad = r.fields.filter((f) => f.matches === false);
  return (
    <Check name={name} state={r.matches ? 'ready' : r.fresh ? 'needs' : 'off'} label={state}
      rule={[tf('compare.fields', { m: fmt(r.matching), n: count(r.compared, 'field') }), r.fresh ? t('compare.fresh') : t('compare.stale')].join(' · ')}>
      {/* PX (TX5): a differing field's two values are that stored row's own values. */}
      {bad.map((f) => <p key={f.field} className="meta break-all" data-px="fact"><code>{diff(f)}</code></p>)}
      <p><Link className="link-action" to={href}>{t('compare.openPage')}<span className="sr-only">{`, ${name}`}</span></Link></p>
    </Check>
  );
}

function diff(f: CompareField): string {
  if ('first_diff' in f) return `${f.field}: ${short(f.first_diff)}`;
  return tf('compare.diff', { field: f.field, jd: short(f.jimbodj), tq: short(f.traqfreq) });
}
