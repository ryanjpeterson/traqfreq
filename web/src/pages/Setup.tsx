import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Columns, List, Page, Section } from '@/components/ui/kit';
import { KeyValue } from '@/components/ui/kit';
import { ModuleHead } from '@/components/ModuleHead';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tMaybe, tRetired, type StringKey } from '@/copy/t';
import { useGet, type Activity, type Measure, type ModuleSwitch, type Summary } from '@/app/api';
import { formatUtc } from '@/app/time';
import { numHref, tableNum } from '@/app/numbers';
import { NumLink, Px } from '@/components/NumLink';
import { LIBRARY_COMPARE } from '@/app/route';
import type { Compare } from '@/app/periods';
import type { LibraryGate } from '@/app/library';
import { GateCard, TagsGateCard } from './gates';
import { ServersCard } from './Servers';
import { ServersGateCard } from './ServersGate';
import { PlaylistsGateCard } from './PlaylistsGate';
import { CutoversCard } from './Cutovers';
import { ImportsCard, ImportsGateCard } from './HistoryImports';
import { AnalyzerCard, AnalyzerGateCard } from './Analyzer';
import { PlaylistJobsCard, PlaylistJobsGateCard } from './PlaylistJobs';
import { TagFilesCard, TagsFixGateCard } from './TagFiles';
import { JobsCard, JobsGateCard } from './Jobs';
import { BackupsCard, BackupsGateCard } from './Backups';
import { DiscoverGateCard } from './DiscoverNeighbours';
import { ModulesCard } from './Modules';
import { RetireCard } from './Retire';
import { Group, Note, Pad, Waiting } from './blocks';

/** SETUP: what traqfreq can read from jimbo-dj's database, the cut-overs, the servers, every gate, and which modules
 *  are on. On jimbo-ui from T31d. T36: the analyzer's progress and controls (each change with a reason). T42: the
 *  scheduler's jobs (on or off, Run now), onward to the log page, and cut-over 6's gate. T44: the backups and cut-over
 *  7's gate. T45: the modules card has DISCOVER's switch (Modules.tsx). T75 (P8): retiring jimbo-dj (Retire.tsx).
 *  T76: once retired, the database and scan cards say they read traqfreq's own file (``*.retired`` copy). */
export function Setup({ modules }: { modules: ModuleSwitch[] }) {
  const historyOn = modules.find((m) => m.id === 'H')?.on ?? false;
  const tagsOn = modules.find((m) => m.id === 'T')?.on ?? false;
  const discoverOn = modules.find((m) => m.id === 'D')?.on ?? false;  // T48: DISCOVER's gate, while it's switched on
  const summary = useGet<Summary>('/api/legacy/summary');
  const activity = useGet<Activity>('/api/legacy/activity');
  const libraryGate = useGet<LibraryGate>('/api/library/compare');
  // T76 (P8): once jimbo-dj is retired, the database and scan cards are traqfreq's own file, worded for after.
  const retired = summary.state === 'ok' ? summary.data.retired : activity.state === 'ok' ? activity.data.retired : undefined;
  const w = (key: StringKey) => tRetired(key, retired);
  return (
    <Page>
      <ModuleHead module="S" screen={t('setup.sub')} lede={w('setup.lede')} />
      <Columns>
        <Section title={w('setup.db')} flush
          action={summary.state === 'ok' ? <StatusBadge state="ready" label={t('setup.db.ok')} />
            : summary.state === 'failed' ? <StatusBadge state="needs" label={t('setup.db.failed')} /> : undefined}>
          {summary.state === 'loading' && <Pad><Waiting text={w('setup.db.loading')} /></Pad>}
          {summary.state === 'failed' && <Pad><p>{w('setup.db.failedBody')}</p></Pad>}
          {summary.state === 'ok' && (
            <>
              {(summary.data.measures ?? []).length > 0 && (
                <Group label={w('setup.measures')}><List bare>
                  {(summary.data.measures ?? []).map((m) => <MeasureRow key={m.id} m={m} retired={retired} />)}
                </List></Group>
              )}
              <Pad><p className="eyebrow">{t('setup.db.raw')}</p></Pad>
              <Group label={t('setup.db')}><List bare>
                {Object.entries(summary.data.counts).map(([table, n]) => (
                  <KeyValue key={table} label={<code>{table}</code>}><NumLink to={tableNum(table)} text={`${n.toLocaleString('en')} ${t('setup.db.rows')}`} /></KeyValue>
                ))}
              </List></Group>
              <Pad>
                {summary.data.missing_tables.length > 0 && <p>{`${t('setup.db.missing')}: ${summary.data.missing_tables.join(', ')}`}</p>}
                <Note>{w('setup.db.source')}</Note>
              </Pad>
            </>
          )}
        </Section>

        <div className="flex min-w-0 flex-col gap-6">
          <Section title={t('jimbo.link')}>
            <div className="space-y-3">
              <p>{t('jimbo.linkNote')}</p>
              <Button asChild><Link to="/jimbo-ui">{t('jimbo.open')}</Link></Button>
            </div>
          </Section>
          <ServersCard />
          <ModulesCard modules={modules} />
        </div>
      </Columns>

      <CutoversCard />
      {historyOn && <ImportsCard />}
      <AnalyzerCard />
      <PlaylistJobsCard />
      {tagsOn && <TagFilesCard />}
      <JobsCard />
      <BackupsCard />
      <RetireCard />

      <h2 className="h-section">{t('setup.gates')}</h2>
      <Columns>
        <GateCard load={libraryGate} label={t('libcompare.card')} href={LIBRARY_COMPARE} gate="library" />
        {historyOn && <HistoryGate />}
        <ServersGateCard />
        {tagsOn && <TagsGateCard />}
        <PlaylistsGateCard />
        {historyOn && <ImportsGateCard />}
        <AnalyzerGateCard />
        <PlaylistJobsGateCard />
        {tagsOn && <TagsFixGateCard />}
        <JobsGateCard />
        <BackupsGateCard />
        {discoverOn && <DiscoverGateCard />}
      </Columns>

      <Columns>
        <Section title={t('setup.scan')}>
          {activity.state === 'loading' && <Waiting text={w('setup.db.loading')} />}
          {activity.state === 'failed' && <StatusBadge state="needs" label={t('setup.db.failed')} />}
          {activity.state === 'ok' && (
            <div className="space-y-2">
              {activity.data.last_scan
                ? <p className="h-section" data-px="date">{formatUtc(activity.data.last_scan.at)}</p>
                : <p>{w('setup.scan.none')}</p>}
              <Note>{w('setup.scan.source')}</Note>
            </div>
          )}
        </Section>

        <Section title={t('setup.jobs')} flush>
          {activity.state === 'loading' && <Pad><Waiting text={w('setup.db.loading')} /></Pad>}
          {activity.state === 'failed' && <Pad><StatusBadge state="needs" label={t('setup.db.failed')} /></Pad>}
          {activity.state === 'ok' && (
            <>
              {activity.data.jobs.length === 0 ? <Pad><p>{w('setup.jobs.none')}</p></Pad> : (
                <Group label={t('setup.jobs')}><List bare>
                  {activity.data.jobs.map((j) => (
                    <KeyValue key={j.id} label={`${tMaybe(`source.${j.source}`) ?? j.source} ${t('setup.jobs.import')}`}
                      // PX (TX5): one of jimbo-dj's import runs: its stamp and counts are that run's own facts.
                      hint={<Px kind="fact">{[j.at && formatUtc(j.at), j.rows != null && `${j.rows.toLocaleString('en')} ${t('setup.jobs.rows')}`,
                        j.added != null && `${j.added.toLocaleString('en')} ${t('setup.jobs.added')}`, j.note]
                        .filter(Boolean).join(' · ')}</Px>}>
                      {null}
                    </KeyValue>
                  ))}
                </List></Group>
              )}
              <Pad><Note>{w('setup.jobs.source')}</Note></Pad>
            </>
          )}
        </Section>
      </Columns>
    </Page>
  );
}

/** PX (TX3): each of jimbo-dj's numbers on SETUP is a number of LIBRARY's or HISTORY's, counted the same way. */
const MEASURE_METRIC: Record<string, string> = {
  tracks: 'library.tracks', albums: 'library.albums', artists: 'library.artists', plays: 'history.plays',
};

/** One of jimbo-dj's numbers with the rule it uses (W3) and how it compares with jimbo-dj's stored copy. */
function MeasureRow({ m, retired }: { m: Measure; retired?: boolean }) {
  // PX (TX5): the rule's words, then jimbo-dj's stored value opening traqfreq's number (the compare pages' rule).
  const to = MEASURE_METRIC[m.id] ? numHref(MEASURE_METRIC[m.id]) : null;
  const compare = m.jimbodj == null ? tRetired('setup.measure.unstored', retired)
    : m.matches ? tRetired('setup.measure.same', retired)
      : <>{`${tRetired('setup.measure.differs', retired)}: `}<NumLink to={to} text={m.jimbodj.value.toLocaleString('en')} /></>;
  return (
    <KeyValue label={t(`setup.measure.${m.id}` as StringKey)} hint={<><Px kind="rule">{t(`setup.measure.${m.id}.rule` as StringKey)}</Px> {compare}</>}>
      <NumLink to={MEASURE_METRIC[m.id] ? numHref(MEASURE_METRIC[m.id]) : null} text={m.value.toLocaleString('en')} />
    </KeyValue>
  );
}

/** The P1 gate (T8): HISTORY's numbers next to jimbo-dj's stored ones. Only when HISTORY is on (L2). */
function HistoryGate() {
  const load = useGet<Compare>('/api/history/compare');
  return <GateCard load={load} gate="history" />;
}
