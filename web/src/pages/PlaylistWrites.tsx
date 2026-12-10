import { Px } from '@/components/NumLink';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Section, SwitchRow } from '@/components/ui/kit';
import { TextField } from '@/components/ui/forms';
import { toast } from '@/components/ui/feedback';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf, tMaybe } from '@/copy/t';
import { useGet, type Posted } from '@/app/api';
import { failure } from '@/app/imports';
import { formatUtc } from '@/app/time';
import {
  PLAYLIST_LOG_API, changeText, copiesHref, playlistHref, playlistLogApi, pushPlaylist, pushPreviewApi, saveTree,
  serverName, setSwitch, undoChange,
  type PlaylistLog, type PushPreview, type Pushed, type Saved, type Server, type Switch,
} from '@/app/playlists';
import { Line, Links, Note, Onward, Pad, Rows, Waiting } from './blocks';

/** T37: PLAYLISTS' writes (P6 cut-over 4), on jimbo-ui only (SwitchRow, TextField, Button, toast, List). Once cut-over
 *  4 is copied traqfreq keeps the three switches per playlist and mix and saves from the Junction; each change takes
 *  the reason typed above it, is logged and can be undone, newest first. Before the copy the server refuses each
 *  change (409) with its own words, shown inline and in a toast. T38: each server's push is previewed first (found
 *  and missing tracks, the server's list now, what goes out), then pushed with the same reason, logged and undoable. */

type Said = { ok: boolean; text: string } | null;
const at = (s: number) => formatUtc(new Date(s * 1000).toISOString());

function Said({ said }: { said: Said }) {
  if (!said) return null;
  return (
    <div role="status" className="flex min-w-0 flex-wrap items-center gap-2">
      <StatusBadge state={said.ok ? 'ready' : 'needs'} label={t(said.ok ? 'playlists.write.done' : 'playlists.write.refused')} />
      <span className="min-w-0 break-words text-sm">{said.text}</span>
    </div>
  );
}

/** Run one change: a toast and the line under the reason field say how it went; then the page reads again. */
function useAct(done: () => void) {
  const [busy, setBusy] = useState<string | null>(null);
  const [said, setSaid] = useState<Said>(null);
  const act = async <T,>(key: string, okText: (r: T) => string, step: () => Promise<Posted<T>>) => {
    setBusy(key);
    const r = await step();
    setBusy(null);
    if (r.ok) {
      const text = okText(r.data);
      setSaid({ ok: true, text });
      toast({ title: text });
    } else {
      const text = failure(r, t('playlists.write.refusedBody'));
      setSaid({ ok: false, text });
      toast({ title: t('playlists.write.refused'), body: text, tone: 'error' });
    }
    done();
  };
  return { busy, said, act };
}

function switchHint(s: Switch): string {
  const by = s.set_by === 'jimbo-dj' ? t('playlists.switch.fromJimbodj') : s.set_at ? tf('playlists.switch.setAt', { at: at(s.set_at) }) : '';
  const pushed = s.pushed_at ? tf('playlists.switch.pushed', { at: at(s.pushed_at) }) : t('playlists.switch.notPushed');
  return [by, pushed, s.error].filter(Boolean).join(' · ');
}

/** The three switches as controls (a playlist's page, after cut-over 4's copy), with the changes and their undo. */
export function SwitchControls({ switches, slug, done }: { switches: Switch[]; slug: string; done: () => void }) {
  const [reason, setReason] = useState('');
  const [reload, setReload] = useState(0);
  const after = () => { setReload((n) => n + 1); done(); };
  const { busy, said, act } = useAct(after);
  const why = reason.trim();
  return (
    <Section title={t('playlists.switches')} flush>
      <Pad>
        <TextField label={t('playlists.write.reason')} value={reason} onChange={setReason} hint={t('playlists.write.reasonHint')} />
        <Said said={said} />
      </Pad>
      {switches.map((s) => (
        <SwitchRow key={s.server} label={serverName(s.server)} hint={switchHint(s)} checked={s.on}
          disabled={why === '' || busy !== null}
          onChange={(on) => act(s.server, () => tf(on ? 'playlists.change.on' : 'playlists.change.off', { name: serverName(s.server) }),
            () => setSwitch(slug, s.server, on, why))} />
      ))}
      <Pushes switches={switches} slug={slug} reason={why} busy={busy} act={act} reload={reload} />
      <Changes url={playlistLogApi(slug)} reload={reload} reason={why} busy={busy} act={act} />
    </Section>
  );
}

type Act = ReturnType<typeof useAct>['act'];

const pushKey = (server: Server) => `push-${server}`;

/** T38: one Preview per server; the preview says what a push does and holds the Push button. */
function Pushes({ switches, slug, reason, busy, act, reload }: {
  switches: Switch[]; slug: string; reason: string; busy: string | null; act: Act; reload: number;
}) {
  const [open, setOpen] = useState<Server | null>(null);
  const doPush = (server: Server, p: PushPreview) => act<Pushed>(pushKey(server), (r) => {
    setOpen(null);
    return tf(`playlists.push.done.${r.action}`, { name: serverName(server), n: r.sent });
  }, () => pushPlaylist(slug, server, p.digest ?? '', reason));
  return (
    <Rows label={t('playlists.push.title')}>
      <Pad><Note>{t('playlists.push.lede')}</Note></Pad>
      {switches.map((s) => (
        <div key={s.server}>
          <Line label={serverName(s.server)} hint={t(s.on ? 'playlists.push.whenOn' : 'playlists.push.whenOff')}>
            <Button size="sm" variant="secondary" aria-expanded={open === s.server}
              onClick={() => setOpen(open === s.server ? null : s.server)}>
              {t(open === s.server ? 'playlists.push.close' : 'playlists.push.preview')}
              <span className="sr-only">{`, ${serverName(s.server)}`}</span>
            </Button>
          </Line>
          {open === s.server && (
            <PushCard slug={slug} server={s.server} reason={reason} busy={busy} reload={reload}
              push={(p) => doPush(s.server, p)} />
          )}
        </div>
      ))}
    </Rows>
  );
}

const named = (r: { title: string | null; artist: string | null; id?: string }) =>
  [r.artist, r.title].filter(Boolean).join(' – ') || r.id || '?';

function PushCard({ slug, server, reason, busy, reload, push }: {
  slug: string; server: Server; reason: string; busy: string | null; reload: number; push: (p: PushPreview) => void;
}) {
  const load = useGet<PushPreview>(pushPreviewApi(slug, server), reload);
  if (load.state === 'loading') return <Pad><Waiting text={t('playlists.push.reading')} /></Pad>;
  if (load.state === 'failed') return <Pad><Note>{t('playlists.push.readFailed')}</Note></Pad>;
  const p = load.data;
  const name = serverName(server);
  const what = p.action === 'push'
    ? tf(p.now ? (p.same ? 'playlists.push.willSame' : 'playlists.push.willReplace') : 'playlists.push.willMake',
      { name, n: p.found.count, had: p.now?.items.length ?? 0 })
    : p.action === 'remove' ? tf('playlists.push.willRemove', { name, had: p.now?.items.length ?? 0 })
      : p.action === 'none' ? tf('playlists.push.nothing', { name }) : null;
  return (
    <div className="space-y-3 px-4 pb-4">
      {p.read_error && (
        <div role="status" className="flex min-w-0 flex-wrap items-center gap-2">
          <StatusBadge state="needs" label={t('playlists.push.cant')} />
          <span className="min-w-0 break-words text-sm">{p.read_error}</span>
        </div>
      )}
      {what && <p className="text-15 font-semibold break-words">{what}</p>}
      <Links>
        <span>{tf('playlists.push.found', { n: p.found.count })}</span>
        <span>{tf('playlists.push.missing', { n: p.missing.count })}</span>
        {p.now && <span>{tf('playlists.push.now', { n: p.now.items.length })}</span>}
        {p.takes_out && p.takes_out.count > 0 && <span>{tf('playlists.push.takesOut', { n: p.takes_out.count })}</span>}
      </Links>
      {p.missing.count > 0 && (
        <div className="space-y-1">
          <p className="meta">{t('playlists.push.missingTitle')}</p>
          <ul className="space-y-1 text-sm">
            {p.missing.rows.slice(0, 5).map((m) => (
              <li key={m.rating_key} className="break-words">{`${named(m)} · ${tMaybe(`playlists.reason.${m.reason}`) ?? m.reason}`}</li>
            ))}
          </ul>
          <Onward to={copiesHref(slug, server, true)} label={t('playlists.push.missingRows')} of={name} />
        </div>
      )}
      {p.takes_out && p.takes_out.count > 0 && (
        <div className="space-y-1">
          <p className="meta">{t('playlists.push.takesOutTitle')}</p>
          <ul className="space-y-1 text-sm">
            {p.takes_out.rows.slice(0, 5).map((i) => <li key={i.id} className="break-words">{named(i)}</li>)}
          </ul>
        </div>
      )}
      {p.digest && p.action !== 'none' && (
        <Button size="sm" disabled={reason === '' || busy !== null} loading={busy === pushKey(server)} onClick={() => push(p)}>
          {tf(p.action === 'remove' ? 'playlists.push.removeButton' : 'playlists.push.button', { name })}
        </Button>
      )}
      {p.digest && reason === '' && <Note>{t('playlists.push.needsReason')}</Note>}
    </div>
  );
}

/** The newest changes of one playlist (or all), each with its reason and an Undo while it's the newest standing. */
function Changes({ url, reload, reason, busy, act }: { url: string; reload: number; reason: string; busy: string | null; act: Act }) {
  const load = useGet<PlaylistLog>(url, reload);
  if (load.state === 'loading') return <Pad><Waiting text={t('playlists.change.loading')} /></Pad>;
  if (load.state === 'failed' || !load.data.owned) return null;
  const rows = load.data.entries;
  return (
    <Rows label={t('playlists.change.title')}>
      {rows.length === 0 && <Pad><Note>{t('playlists.change.none')}</Note></Pad>}
      {rows.map((e) => (
        <Line key={e.id} label={changeText(e)}
          hint={[tf('playlists.change.entry', { n: e.id }), at(e.at), e.reason, e.undone_by ? tf('playlists.change.undoneBy', { n: e.undone_by }) : '']
            .filter(Boolean).join(' · ')}>
          {e.can_undo && (
            <Button size="sm" variant="secondary" disabled={reason === '' || busy !== null} loading={busy === `undo${e.id}`}
              onClick={() => act(`undo${e.id}`, () => tf('playlists.change.undone', { n: e.id }), () => undoChange(e.id, reason))}>
              {t('playlists.change.undoButton')}
            </Button>
          )}
        </Line>
      ))}
    </Rows>
  );
}

/** Save what the Junction picks now (jimbo-dj's Make a playlist for a tree): a name, a length, the reason. */
export function SaveCard({ tree, name }: { tree: string; name: string }) {
  const owned = useGet<PlaylistLog>(`${PLAYLIST_LOG_API}?limit=1`);
  const [title, setTitle] = useState(name);
  const [length, setLength] = useState('');
  const [reason, setReason] = useState('');
  const [saved, setSaved] = useState<Saved | null>(null);
  const { busy, said, act } = useAct(() => undefined);
  const n = length.trim() === '' ? null : Number(length);
  const bad = n !== null && !(Number.isInteger(n) && n >= 5 && n <= 200);
  const isOwned = owned.state === 'ok' && owned.data.owned;
  return (
    <Section title={t('playlists.save.title')}>
      <div className="space-y-4">
      {owned.state === 'ok' && !isOwned && <Note><Px kind="label">{t('playlists.save.notOwned')}</Px></Note>}
      <TextField label={t('playlists.save.name')} value={title} onChange={setTitle} hint={t('playlists.save.nameHint')} />
      <TextField label={t('playlists.save.length')} value={length} onChange={setLength} inputMode="numeric" optional
        hint={<Px kind="setting">{t('playlists.save.lengthHint')}</Px>} />
      <TextField label={t('playlists.write.reason')} value={reason} onChange={setReason} hint={t('playlists.save.reasonHint')} />
      <Button size="sm" disabled={reason.trim() === '' || bad || busy !== null} loading={busy === 'save'}
        onClick={() => act<Saved>('save', (r) => {
          setSaved(r);
          return tf(r.action === 'replaced' ? 'playlists.save.replaced' : 'playlists.save.saved', { title: r.playlist.title, n: r.playlist.tracks });
        }, () => saveTree(tree, title, n, reason.trim()))}>
        {t('playlists.save.button')}
      </Button>
      <Said said={said} />
      {saved && <div><Onward to={playlistHref(saved.playlist.slug)} label={t('playlists.save.open')} of={saved.playlist.title} /></div>}
      <Note>{t('playlists.save.pushNote')}</Note>
      </div>
    </Section>
  );
}
