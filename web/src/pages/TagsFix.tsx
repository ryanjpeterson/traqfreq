import { NumLink, Px } from '@/components/NumLink';
import { proposalsNum } from '@/app/numbers';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Section, SwitchRow } from '@/components/ui/kit';
import { TextField } from '@/components/ui/forms';
import { toast } from '@/components/ui/feedback';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf, tMaybe } from '@/copy/t';
import { useGet, type Posted } from '@/app/api';
import { count } from '@/app/history';
import { failure } from '@/app/imports';
import { formatUtc } from '@/app/time';
import { fixInPlexHref, type Inbox } from '@/app/tags';
import {
  FIX_BATCHES_API, applyFix, fixPlanApi, undoBatch,
  type Applied, type Batch, type Batches, type FixFile, type FixItem, type FixKind, type FixPlan, type Undone,
} from '@/app/tagFix';
import { Line, MoreToggle, Note, Pad, Rows, Waiting } from './blocks';
import { changeWords } from './TagsProposals';

/** T40–T41 (P6 cut-over 5): Fix in Plex on TAGS' proposals inbox, on jimbo-ui only (SwitchRow, TextField, Button, toast).
 *  Pick the kinds of fix and whether the files too, preview what each album's genre field (and each file's genre tag)
 *  would become, apply with a reason, then the batches with their undo. Before the copy the preview still works and
 *  Apply says it waits (the server refuses it, 409); Files too waits for MUSIC_MOUNT_MODE=rw, with the server's reason. */

type Said = { ok: boolean; text: string } | null;
const FIRST = 15;
const at = (s: number) => formatUtc(new Date(s * 1000).toISOString());
const tagList = (tags: string[]) => tags.join(', ') || t('tags.fix.noTags');
const albumName = (a: { artist: string | null; title: string | null }) =>
  tf('tags.fix.album', { artist: a.artist || t('rows.unknown'), title: a.title || t('rows.untitled') });
const undoKey = (b: Batch) => `undo-${b.batch}`;
const whys = (rows: { why: string }[]) => rows.map((r) => r.why).join('; ');

function SaidLine({ said }: { said: Said }) {
  if (!said) return null;
  return (
    <div role="status" className="flex min-w-0 flex-wrap items-center gap-2">
      <StatusBadge state={said.ok ? 'ready' : 'needs'} label={t(said.ok ? 'tags.fix.applied' : 'tags.fix.refused')} />
      <span className="min-w-0 break-words text-sm">{said.text}</span>
    </div>
  );
}

const fileName = (f: { path: string }) => f.path.split('/').pop() || f.path;

function appliedText(r: Applied, files: boolean): string {
  const base = albumsText(r);
  return files && r.applied ? `${base} ${tf('tags.fix.filesDone', { n: count(r.files, 'file') })}${r.files_error ? ` ${r.files_error}` : ''}` : base;
}

function albumsText(r: Applied): string {
  const n = count(r.applied, 'album');
  if (!r.applied) return tf('tags.fix.doneNone', { why: whys([...r.skipped, ...r.failed]) });
  if (r.failed.length) return tf('tags.fix.doneFailed', { n, m: count(r.failed.length, 'album'), why: whys(r.failed) });
  if (r.skipped.length) return tf('tags.fix.doneSkipped', { n, m: count(r.skipped.length, 'album') });
  return tf('tags.fix.done', { n });
}

function undoneText(r: Undone): string {
  const n = count(r.undone, 'album');
  if (!r.failed.length && r.files) return tf('tags.fix.undoneFiles', { n, f: count(r.files, 'file') });
  return r.failed.length ? tf('tags.fix.undoneFailed', { n, m: count(r.failed.length, 'album'), why: whys(r.failed) })
    : tf('tags.fix.undoneDone', { n });
}

/** The Fix in Plex card: kinds, reason, preview with Apply, then the batches with Undo. */
export function FixInPlex({ f, fixable, defaults }: {
  f: Inbox['fix_in_plex']; fixable: Inbox['fixable']; defaults: Inbox['default'];
}) {
  const [picked, setPicked] = useState<FixKind[]>(defaults.filter((k): k is FixKind => fixable.some((x) => x.kind === k)));
  const [asked, setAsked] = useState<FixKind[] | null>(null);
  const [files, setFiles] = useState(false);
  const [askedFiles, setAskedFiles] = useState(false);
  const [reason, setReason] = useState('');
  const [reload, setReload] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [said, setSaid] = useState<Said>(null);
  const owned = Boolean(f.owned);
  const why = reason.trim();
  const order = (ks: FixKind[]) => fixable.map((x) => x.kind as FixKind).filter((k) => ks.includes(k));
  const pick = (k: FixKind, on: boolean) => setPicked(order(on ? [...picked, k] : picked.filter((x) => x !== k)));

  const act = async <T,>(key: string, okText: (r: T) => string, step: () => Promise<Posted<T>>) => {
    setBusy(key);
    const r = await step();
    setBusy(null);
    if (r.ok) {
      const text = okText(r.data);
      setSaid({ ok: true, text });
      toast({ title: text });
    } else {
      const text = failure(r, t('tags.fix.refusedBody'));
      setSaid({ ok: false, text });
      toast({ title: t('tags.fix.refused'), body: text, tone: 'error' });
    }
    setReload((n) => n + 1);
  };

  return (
    <Section title={t('tags.fix.title')} flush
      action={<StatusBadge state={owned ? 'ready' : 'off'} label={t(owned ? 'tags.fix.status.owned' : 'tags.fix.status.jimbodj')} />}>
      <Pad>
        <Note><Px kind="label">{t(owned ? 'tags.fix.lede' : 'tags.fix.ledeBefore')}</Px></Note>
        {!owned && (
          <div><Button asChild variant="secondary" size="sm"><Link to={fixInPlexHref(f)} reloadDocument>{t('tags.prop.where.open')}</Link></Button></div>
        )}
      </Pad>
      <Rows label={t('tags.fix.kinds')}>
        {fixable.map((k) => (
          <SwitchRow key={k.kind} label={k.label} hint={<NumLink to={proposalsNum('kind', k.kind)} text={tf('tags.fix.kindHint', { n: count(k.albums, 'album') })} />}
            checked={picked.includes(k.kind as FixKind)} onChange={(on) => pick(k.kind as FixKind, on)} disabled={busy !== null} />
        ))}
        <SwitchRow label={t('tags.fix.files')} hint={t('tags.fix.filesHint')} checked={files} onChange={setFiles} disabled={busy !== null} />
      </Rows>
      <Pad>
        <div className="flex flex-wrap items-center gap-3">
          <Button size="sm" variant="secondary" disabled={picked.length === 0 || busy !== null}
            onClick={() => { setAsked(picked); setAskedFiles(files); setSaid(null); setReload((n) => n + 1); }}>
            {t(asked ? 'tags.fix.previewAgain' : 'tags.fix.preview')}
          </Button>
          {picked.length === 0 && <Note>{t('tags.fix.pickOne')}</Note>}
        </div>
        <TextField label={t('tags.fix.reason')} value={reason} onChange={setReason} hint={t('tags.fix.reasonHint')} />
        <SaidLine said={said} />
      </Pad>
      {asked && (
        <Preview kinds={asked} files={askedFiles} reload={reload} reason={why} busy={busy}
          apply={(p) => act<Applied>('apply', (r) => appliedText(r, askedFiles), () => applyFix(p.kinds, p.digest ?? '', why, askedFiles))} />
      )}
      <BatchList reload={reload} reason={why} busy={busy}
        undo={(b) => act<Undone>(undoKey(b), undoneText, () => undoBatch(b.batch, why))} />
    </Section>
  );
}

const fileWords = (f: FixFile) => (f.before === null
  ? tf('tags.fix.fileUnreadLine', { file: fileName(f) })
  : tf('tags.fix.fileLine', { file: fileName(f), before: tagList(f.before), after: tagList(f.after ?? []) }));

function ItemLine({ a }: { a: FixItem }) {
  return (
    <Line label={albumName(a)}
      hint={<>
        <span className="block break-words">{tf('tags.fix.beforeAfter', { before: tagList(a.before), after: tagList(a.after) })}</span>
        <span className="block break-words">{a.changes.map(changeWords).join('; ')}</span>
        {(a.files ?? []).map((f) => <span key={f.rating_key} className="block break-words">{fileWords(f)}</span>)}
      </>} />
  );
}

function FilesNotes({ p }: { p: FixPlan }) {
  if (!p.files_asked) return p.files_note ? <Note>{p.files_note}</Note> : null;
  return (
    <>
      <Note>{p.file_count ? tf('tags.fix.filesWrite', { n: count(p.file_count, 'file') }) : t('tags.fix.filesNone')}</Note>
      {p.files_unread > 0 && <Note>{tf('tags.fix.filesUnread', { n: count(p.files_unread, 'file') })}</Note>}
      {!p.files.writable && p.files.why && <Note>{tf('tags.fix.filesCant', { why: p.files.why })}</Note>}
    </>
  );
}

function Preview({ kinds, files, reload, reason, busy, apply }: {
  kinds: FixKind[]; files: boolean; reload: number; reason: string; busy: string | null; apply: (p: FixPlan) => void;
}) {
  const load = useGet<FixPlan>(fixPlanApi(kinds, files), reload);
  const [open, setOpen] = useState(false);
  if (load.state === 'loading') return <Pad><Waiting text={t('tags.fix.reading')} /></Pad>;
  if (load.state === 'failed') return <Pad><Note>{t('tags.fix.readFailed')}</Note></Pad>;
  const p = load.data;
  const shown = open ? p.items : p.items.slice(0, FIRST);
  return (
    <>
      <Pad><p className="text-15 font-semibold">{p.albums ? tf('tags.fix.willChange', { n: count(p.albums, 'album') }) : t('tags.fix.nothing')}</p></Pad>
      {p.albums > 0 && (
        <Rows label={tf('tags.fix.willChange', { n: count(p.albums, 'album') })}>
          {shown.map((a) => <ItemLine key={a.album_key} a={a} />)}
        </Rows>
      )}
      <Pad>
        {p.items.length > FIRST && (
          <div><MoreToggle open={open} onToggle={() => setOpen(!open)} label={open ? t('tags.fix.fewer') : tf('tags.fix.all', { n: p.items.length })} /></div>
        )}
        <FilesNotes p={p} />
        {!p.owned && <Note><Px kind="label">{t('tags.fix.notOwned')}</Px></Note>}
        {p.set_up.length > 0 && <Note>{tf('tags.fix.notSetUp', { s: p.set_up.join(', ') })}</Note>}
        {p.too_many && <Note>{tf('tags.fix.tooMany', { n: p.max_albums })}</Note>}
        {p.albums > 0 && (
          <div>
            <Button size="sm" disabled={!p.can_apply || !p.digest || reason === '' || busy !== null} loading={busy === 'apply'}
              onClick={() => apply(p)}>
              {tf('tags.fix.apply', { n: count(p.albums, 'album') })}
            </Button>
          </div>
        )}
        {p.can_apply && reason === '' && <Note>{t('tags.fix.needsReason')}</Note>}
      </Pad>
    </>
  );
}

function batchHint(b: Batch): string {
  const state = b.standing === 0 && b.files_standing === 0 ? t('tags.fix.undoneAll')
    : b.undone ? tf('tags.fix.undoneSome', { n: b.undone }) : '';
  const files = b.files ? `${t('tags.fix.withFiles')}: ${count(b.files, 'file')}${b.files_standing && b.files_standing !== b.files
    ? ` (${tf('tags.fix.standingFiles', { n: b.files_standing })})` : ''}` : '';
  return [at(b.applied_at), t(b.by === 'traqfreq' ? 'tags.fix.byTraqfreq' : 'tags.fix.byJimbodj'), b.reason,
    b.items.slice(0, 3).map(albumName).join(', '), files, state]
    .filter(Boolean).join(' · ');
}

function BatchList({ reload, reason, busy, undo }: {
  reload: number; reason: string; busy: string | null; undo: (b: Batch) => void;
}) {
  const load = useGet<Batches>(FIX_BATCHES_API, reload);
  if (load.state === 'loading') return <Pad><Waiting text={t('tags.fix.batchesLoading')} /></Pad>;
  if (load.state === 'failed' || !load.data.owned) return null;
  const rows = load.data.batches;
  const kindWords = (b: Batch) => b.kinds.map((k) => tMaybe(`tags.prop.kind.${k}`) ?? k).join(', ');
  return (
    <Rows label={t('tags.fix.batches')}>
      {rows.length === 0 && <Pad><Note>{t('tags.fix.noBatches')}</Note></Pad>}
      {rows.map((b) => (
        <Line key={b.batch} label={tf('tags.fix.batch', { n: count(b.albums, 'album'), kinds: kindWords(b) })} hint={batchHint(b)}>
          {(b.standing > 0 || b.files_standing > 0) && (
            <Button size="sm" variant="secondary" disabled={reason === '' || busy !== null} loading={busy === undoKey(b)}
              onClick={() => undo(b)}>
              {t('tags.fix.undo')}
            </Button>
          )}
        </Line>
      ))}
    </Rows>
  );
}
