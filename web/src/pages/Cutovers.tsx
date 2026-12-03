import { List, Section } from '@/components/ui/kit';
import { KeyValue } from '@/components/ui/kit';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { CUTOVERS_API, rowText, unixUtc, type Cutover, type Cutovers, type Run, type SwitchOff } from '@/app/cutovers';
import { Check, Note, Pad, Rows, Waiting } from './blocks';

/** T30: P6's cut-overs on SETUP (jimbo-ui from T31d, F11). Each cut-over's state; once traqfreq owns it, the switch-off
 *  check (jimbo-dj's side now against the copy's stamp, naming every row new on jimbo-dj's side); traqfreq's Plex
 *  sync (settings, watcher, the newest runs). T31: the nightly run, the play log's Last.fm settings (never the key)
 *  and MusicBrainz. Read-only: copies, rollbacks and syncs run with traqfreq-cutover. */
export function CutoversCard() {
  const load = useGet<Cutovers>(CUTOVERS_API);
  return (
    <Section title={t('cutover.card')} flush
      action={load.state === 'failed' ? <StatusBadge state="needs" label={t('cutover.failed')} /> : undefined}>
      {load.state === 'loading' && <Pad><Waiting text={t('cutover.loading')} /></Pad>}
      {load.state === 'ok' && <Body c={load.data} />}
    </Section>
  );
}

const utc = (at: number | string | null | undefined) => unixUtc(at, t('time.utc'));
const onOff = (on: boolean) => <StatusBadge state={on ? 'ready' : 'off'} label={t(on ? 'status.on' : 'status.off')} />;

function Body({ c }: { c: Cutovers }) {
  return (
    <>
      <Rows label={t('cutover.parts')}>
        {c.cutovers.map((x) => <CutoverPart key={x.name} x={x} />)}
      </Rows>
      <div role="group" aria-labelledby="cut-sync">
        <Pad><p className="eyebrow" id="cut-sync">{t('cutover.sync')}</p></Pad>
        <List bare>
          <KeyValue label={t('cutover.plexUrl')}><code>{c.plex.url ?? t('cutover.notSet')}</code></KeyValue>
          <KeyValue label={t('cutover.plexToken')}>{t(c.plex.token_set ? 'cutover.set' : 'cutover.notSet')}</KeyValue>
          <KeyValue label={t('cutover.plexSection')}>{c.plex.section ?? t('cutover.onlyLibrary')}</KeyValue>
          <KeyValue label={t('cutover.pathMap')}><code>{c.plex.path_map ?? t('cutover.notSet')}</code></KeyValue>
          <KeyValue label={t('cutover.watcher')}
            hint={c.watcher.enabled ? [tf('cutover.watcherEvery', { n: c.watcher.interval }),
              c.watcher.checked_at && tf('cutover.watcherChecked', { at: utc(c.watcher.checked_at) }),
              c.watcher.scanning && t('cutover.watcherScanning'), c.watcher.error].filter(Boolean).join(' · ')
              : t('cutover.watcherOffWhy')}>
            {onOff(c.watcher.enabled)}
          </KeyValue>
          <KeyValue label={t('cutover.nightly')}
            hint={c.nightly.enabled ? [tf('cutover.nightlyAt', { at: c.nightly.at ?? '', tz: c.nightly.tz }),
              c.nightly.next && tf('cutover.nightlyNext', { at: utc(c.nightly.next) })].filter(Boolean).join(' · ')
              : t('cutover.nightlyOffWhy')}>
            {onOff(c.nightly.enabled)}
          </KeyValue>
        </List>
        <Pad><Note>{`${t('cutover.settingsSource')} ${[...c.plex.env, c.nightly.env].join(', ')}`}</Note></Pad>
      </div>
      <div role="group" aria-labelledby="cut-log">
        <Pad><p className="eyebrow" id="cut-log">{t('cutover.playlog')}</p></Pad>
        <List bare>
          <KeyValue label={t('cutover.lastfmUser')}>{c.lastfm.user ?? t('cutover.notSet')}</KeyValue>
          <KeyValue label={t('cutover.lastfmKey')}>{t(c.lastfm.key_set ? 'cutover.set' : 'cutover.notSet')}</KeyValue>
          <KeyValue label={t('cutover.listenbrainzUser')}>{c.listenbrainz.user ?? t('cutover.notSet')}</KeyValue>
          <KeyValue label={t('cutover.listenbrainzToken')}>{t(c.listenbrainz.token_set ? 'cutover.set' : 'cutover.notSet')}</KeyValue>
          <KeyValue label={t('cutover.musicbrainz')}
            hint={!c.musicbrainz.enabled ? t('cutover.mbOffWhy')
              : c.musicbrainz.status ? tf('cutover.mbLeft', { n: c.musicbrainz.status.remaining.toLocaleString('en') })
                : t('cutover.mbNotOwned')}>
            {onOff(c.musicbrainz.enabled)}
          </KeyValue>
        </List>
        <Pad><Note>{`${t('cutover.playlogSource')} ${[...c.lastfm.env, ...c.listenbrainz.env, c.musicbrainz.env].join(', ')}`}</Note></Pad>
      </div>
      <Pad>
        <p className="eyebrow">{t('cutover.runs')}</p>
        {c.runs.length === 0 && <p>{t('cutover.runsNone')}</p>}
      </Pad>
      {c.runs.length > 0 && (
        <Rows label={t('cutover.runs')}>
          {c.runs.map((r) => <RunRow key={r.id} r={r} />)}
        </Rows>
      )}
      <Pad><Note>{t('cutover.runsSource')}</Note></Pad>
    </>
  );
}

const STATE = {
  not_copied: { state: 'off', label: 'cutover.state.not_copied', why: 'cutover.why.not_copied' },
  owned: { state: 'ready', label: 'cutover.state.owned', why: 'cutover.why.owned' },
  rolled_back: { state: 'needs', label: 'cutover.state.rolled_back', why: 'cutover.why.rolled_back' },
} as const;

function CutoverPart({ x }: { x: Cutover }) {
  const s = STATE[x.state] ?? STATE.not_copied;
  return (
    <Check name={x.title} state={s.state} label={t(s.label)} rule={x.tables.join(', ')}>
      <p>{x.copied_at ? `${t(s.why)} ${tf('cutover.copiedAt', { at: utc(x.copied_at) })}` : t(s.why)}</p>
      {x.switch_off && <SwitchOffPart s={x.switch_off} />}
    </Check>
  );
}

function SwitchOffPart({ s }: { s: SwitchOff }) {
  if ('error' in s) {
    return <><StatusBadge state="needs" label={t('cutover.check.failed')} /><Note>{s.error}</Note></>;
  }
  const moved = s.tables.filter((x) => x.moved);
  const marks = Object.entries(s.marks).filter(([, m]) => m.moved);
  return (
    <div className="space-y-1.5 pt-1">
      <div className="flex flex-wrap items-center gap-2">
        <p className="eyebrow">{t('cutover.check')}</p>
        <StatusBadge state={s.clean ? 'ready' : 'needs'} label={t(s.clean ? 'cutover.check.clean' : 'cutover.check.moved')} />
      </div>
      {s.clean ? <p>{t('cutover.check.cleanWhy')}</p> : (
        <>
          <p>{tf('cutover.check.movedWhy', { n: s.missed.toLocaleString('en') })}</p>
          <ul className="space-y-1.5" aria-label={t('cutover.check')}>
            {moved.map((x) => (
              <li key={x.table} className="min-w-0 break-words">
                <strong><code>{x.table}</code></strong>
                <Note>
                  {[tf('cutover.check.counts', { copied: (x.copied ?? 0).toLocaleString('en'), now: (x.now ?? 0).toLocaleString('en') }),
                    x.new != null && x.rule && tf('cutover.check.new', { n: x.new.toLocaleString('en'), rule: x.rule.where, since: String(x.rule.since ?? '–') })]
                    .filter(Boolean).join(' · ')}
                </Note>
                {x.examples.map((r, i) => <p key={i} className="meta break-all"><code>{rowText(r)}</code></p>)}
              </li>
            ))}
            {marks.map(([k, m]) => (
              <li key={k} className="min-w-0 break-words">
                <strong><code>{k}</code></strong>
                <Note>{tf('cutover.check.mark', { copied: String(m.copied ?? '–'), now: String(m.now ?? '–') })}</Note>
              </li>
            ))}
          </ul>
          <Note>{t('cutover.check.fix')}</Note>
        </>
      )}
      <Note>{tf('cutover.check.source', { at: utc(s.checked_at) })}</Note>
    </div>
  );
}

const JOBS = ['plex_sync', 'lastfm_import', 'listenbrainz_import', 'plex_history', 'musicbrainz', 'spotify_upload', 'applemusic_upload',
  'lastfm_upload', 'import_undo', 'import_redo', 'listen_tz',
  'analysis_start', 'analysis_stop', 'analysis_settings', 'analysis_pause', 'analysis_run', 'analysis_nightly',
  'playlist_save', 'playlist_switch', 'playlist_undo', 'playlist_push', 'playlist_push_undo',
  'playlist_job_daily_mix', 'playlist_job_weekly_mix', 'playlist_job_dig_mix', 'playlist_job_this_day',
  'playlist_job_refresh', 'playlist_job_recluster', 'playlist_job_undo'];

function RunRow({ r }: { r: Run }) {
  const job = JOBS.includes(r.job) ? t(`cutover.job.${r.job}` as StringKey) : r.job;
  return (
    <Check name={`${job} · ${utc(r.started_at)} · ${tf('unit.sec', { n: r.seconds })}`}
      state={r.ok ? 'ready' : 'needs'} label={t(r.ok ? 'cutover.run.ok' : 'cutover.run.failed')}>
      <Note>{r.note}</Note>
      <Note>{`${t('cutover.run.reason')}: ${r.reason} · ${t('cutover.run.undo')}: ${r.undo}`}</Note>
    </Check>
  );
}
