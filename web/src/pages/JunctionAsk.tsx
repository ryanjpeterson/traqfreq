import { Fragment, useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Page, Section } from '@/components/ui/kit';
import { TextField } from '@/components/ui/forms';
import { ModuleHead } from '@/components/ModuleHead';
import { NumLink, Px } from '@/components/NumLink';
import { TagLink } from '@/components/TagLink';
import { StatusBadge } from '@/components/StatusBadge';
import { t, tf, tfParts, type StringKey } from '@/copy/t';
import { useGet } from '@/app/api';
import { fmt } from '@/app/history';
import {
  JUNCTION_PATH, askApi, askRowsApi, askRowsHref, count, junctionHref,
  type AskAnswer, type AskLine, type AskRows as AskRowsData,
} from '@/app/playlists';
import { Failed, TrackList, Tree } from './Playlists';
import { Line, Note, Onward, Rows, Waiting } from './blocks';

/** T28: the Ask box. A few words become lines for the Junction: typed facet:value parts as they are, the other
 *  words by sound (jimbo-dj's CLAP text server against every analysed track) and, when it's on, by Ollama. Each line
 *  shows its conditions with their counts (W3) and opens in the Junction. Nothing is saved. On jimbo-ui from T31f:
 *  the lever's words field is the kit's TextField (a search field), the count beside it once there's an answer. */

type Asked = { state: 'loading' } | { state: 'ok'; data: AskAnswer } | { state: 'failed'; status?: number };

export function AskBox() {
  const [words, setWords] = useState('');
  const [asked, setAsked] = useState('');
  const [answer, setAnswer] = useState<Asked | null>(null);
  useEffect(() => {
    if (!asked) return;
    let live = true;
    setAnswer({ state: 'loading' });
    fetch(askApi(asked))
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then((data: AskAnswer) => live && setAnswer({ state: 'ok', data }))
      .catch((e) => live && setAnswer({ state: 'failed', status: typeof e === 'number' ? e : undefined }));
    return () => { live = false; };
  }, [asked]);
  const ask = () => setAsked(words.trim());
  const first = answer?.state === 'ok' ? answer.data.lines[0] : undefined;
  return (
    <Section>
      <div className="space-y-3">
        <form role="search" className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); ask(); }}>
          <TextField className="min-w-0 flex-1 basis-60" type="search" label={t('ask.title')} hint={<Px kind="rule">{t('ask.detail')}</Px>}
            value={words} onChange={setWords} placeholder={t('ask.placeholder')}
            suffix={first ? <span className="pr-3 text-sm tabular-nums">{count(first.count, 'track')}</span> : undefined} />
          <Button type="submit" variant="secondary" disabled={!words.trim()}>{t('ask.button')}</Button>
        </form>
        {answer?.state === 'loading' && <Waiting text={t('ask.loading')} />}
        {answer?.state === 'failed' && (
          <StatusBadge state="needs" label={t(answer.status === 400 ? 'ask.failed' : 'ask.failedOther')} />
        )}
        {answer?.state === 'ok' && <AskAnswerView a={answer.data} />}
      </div>
    </Section>
  );
}

const sourceName = (s: AskLine['source']) => t(`ask.source.${s}` as StringKey);

function AskAnswerView({ a }: { a: AskAnswer }) {
  return (
    <section className="space-y-4" aria-label={t('ask.lines')}>
      {a.lines.length === 0 && <p>{t('ask.none')}</p>}
      {a.lines.map((x) => <AskLineView key={x.source} x={x} />)}
      {a.words && <SoundNote a={a} />}
      <OllamaNote a={a} />
      <Note>{a.read_only}</Note>
    </section>
  );
}

function AskLineView({ x }: { x: AskLine }) {
  return (
    <div className="space-y-2" data-ask-line={x.source}>
      <p className="eyebrow">{`${sourceName(x.source)} · ${x.words} · ${count(x.count, 'track')}`}</p>
      <Tree node={x.match} src={{ tree: x.query }} line="a" />
      <Note>{`${t('playlists.rule')}: ${x.rule}.`}</Note>
      <Onward to={junctionHref(x.query)} label={t('ask.open')} of={sourceName(x.source)} />
    </div>
  );
}

function SoundNote({ a }: { a: AskAnswer }) {
  const s = a.sound;
  if (s.state === 'off') return <Note>{t('ask.sound.off')}</Note>;
  if (s.state === 'unavailable') return <Note>{t('ask.sound.unavailable')}</Note>;
  if (s.state === 'no_vectors') return <Note>{t('ask.sound.noVectors')}</Note>;
  if (s.state !== 'ok') return null;
  return (
    <div className="space-y-2">
      <p className="eyebrow">{t('ask.sound')}</p>
      <div className="rounded-xl border border-border">
        <Rows label={t('ask.sound')}>
          <Line label={t('ask.sound.nearOf')} hint={s.rule}>
            <NumLink to={askRowsHref(a.words)} text={tf('ask.sound.near', { n: fmt(s.near ?? 0) })} />
          </Line>
          {(s.styles ?? []).map((x) => (
            <Line key={x.style} label={tfParts('ask.sound.style', { style: <TagLink kind="style" k={x.style.split('---').pop() || x.style} name={x.style} /> }).map((y, i) => <Fragment key={i}>{y}</Fragment>)}>
              <NumLink to={askRowsHref(a.words, x.style)} text={tf('ask.sound.onNear', { m: fmt(x.near), n: fmt(s.near ?? 0) })} of={x.style} />
            </Line>
          ))}
        </Rows>
      </div>
      {!s.styles?.length && <Note>{t('ask.sound.noStyle')}</Note>}
    </div>
  );
}

function OllamaNote({ a }: { a: AskAnswer }) {
  const o = a.ollama;
  if (o.state === 'off') return <Note>{t('ask.ollama.off')}</Note>;
  if (o.state === 'unavailable') return <Note>{t('ask.ollama.unavailable')}</Note>;
  if (o.state !== 'ok') return null;
  const kept = Object.entries(o.kept ?? {}).flatMap(([f, v]) => v.map((x) => `${f}:${x}`));
  const dropped = (o.dropped ?? []).map((d) => `${d.f}:${d.v}`);
  return (
    <div className="space-y-1">
      <p className="eyebrow">{t('ask.ollama')}</p>
      <Note>{kept.length ? tf('ask.ollama.kept', { list: kept.join(', ') }) : t('ask.ollama.nothing')}</Note>
      {dropped.length > 0 && <Note>{tf('ask.ollama.dropped', { list: dropped.join(', ') })}</Note>}
    </div>
  );
}

/** The rows behind the sound side's numbers: the tracks nearest the words, closest first, with their scores. */
export function AskRows({ query }: { query: string }) {
  const load = useGet<AskRowsData>(askRowsApi(query));
  const style = new URLSearchParams(query).get('style');
  return (
    <Page>
      <ModuleHead module="L" screen={style ? tf('ask.rows.titleStyle', { style }) : t('ask.rows.title')}
        back={{ to: JUNCTION_PATH, label: t('junction.backLabel') }} />
      {load.state === 'loading' && <Waiting text={t('rows.loading')} />}
      {load.state === 'failed' && <Failed why={load.status === 503 ? t('ask.sound.unavailable') : undefined} />}
      {load.state === 'ok' && (
        <>
          <div className="space-y-1">
            <p className="text-15">{`“${load.data.text}” · ${count(load.data.count, 'track')}`}</p>
            <Note>{`${t('playlists.rule')}: ${load.data.rule}.`}</Note>
          </div>
          <TrackList rows={load.data.rows} facts={(i) => tf('ask.rows.score', { n: fmt(load.data.rows[i].score) })} />
        </>
      )}
    </Page>
  );
}
