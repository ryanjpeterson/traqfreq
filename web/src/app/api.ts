import { useEffect, useState } from 'react';
import type { ModuleId } from './modules';

/** T45: `switchable` modules have a switch on SETUP (DISCOVER first); once set, it decides (else TRAQFREQ_MODULES, `env`). */
export type ModuleSwitch = { id: ModuleId; on: boolean; core: boolean; switchable?: boolean; env?: boolean;
  set_at?: number | null; set_reason?: string | null };
export type MeasureId = 'tracks' | 'albums' | 'artists' | 'plays';
/** A number jimbo-dj shows, counted its way (rule = the SQL), next to the copy jimbo-dj last stored. */
export type Measure = {
  id: MeasureId; value: number; rule: string;
  jimbodj: { value: number; built_at: string | null; source: string } | null; matches: boolean | null;
};
export type Summary = {
  measures?: Measure[]; counts: Record<string, number>; missing_tables: string[]; times: Record<string, string>;
  retired?: boolean;  // T76 (P8): jimbo-dj is retired; the counts are traqfreq's copies
};
export type Job = {
  id: number; kind: string; source: string; at: string | null; rows: number | null; added: number | null; note: string | null;
};
export type Activity = {
  last_scan: { at: string; source: string } | null; jobs: Job[]; jobs_source: string | null;
  retired?: boolean;  // T76 (P8): from traqfreq's library.sqlite
};

/** Until /api/modules answers (or if it fails), only the core modules are on. */
export const CORE_ONLY: ModuleSwitch[] = (['L', 'H', 'T', 'D', 'M', 'F', 'S'] as ModuleId[])
  .map((id) => ({ id, on: id === 'L' || id === 'S', core: id === 'L' || id === 'S' }));

export type Load<T> = { state: 'loading' } | { state: 'ok'; data: T } | { state: 'failed'; status?: number };

/** GET a JSON endpoint once (again whenever `reload` changes). */
export function useGet<T>(url: string, reload = 0): Load<T> {
  const [load, setLoad] = useState<Load<T>>({ state: 'loading' });
  useEffect(() => {
    let live = true;
    fetch(url)
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then((data: T) => live && setLoad({ state: 'ok', data }))
      .catch((e) => live && setLoad({ state: 'failed', status: typeof e === 'number' ? e : undefined }));
    return () => { live = false; };
  }, [url, reload]);
  return load;
}

/** The answer to a POST to traqfreq's own API: the JSON either way, so an error shows its own message. */
export type Posted<T> = { ok: true; data: T } | { ok: false; status: number; message: string | null };

/** POST to traqfreq's own API (never to a media server: traqfreq reads those with GET only). */
export async function post<T>(url: string, body?: unknown): Promise<Posted<T>> {
  return send<T>('POST', url, body);
}

/** T34: POST, PUT or DELETE to traqfreq's own API, with a JSON body (or a file, sent as it is). */
export async function send<T>(method: 'POST' | 'PUT' | 'DELETE', url: string, payload?: unknown): Promise<Posted<T>> {
  try {
    const init: RequestInit = { method };
    if (payload instanceof Blob) init.body = payload;
    else if (payload !== undefined) {
      init.headers = { 'Content-Type': 'application/json' };
      init.body = JSON.stringify(payload);
    }
    const r = await fetch(url, init);
    const body = await r.json().catch(() => null);
    if (r.ok) return { ok: true, data: body as T };
    const d = body?.detail;
    return { ok: false, status: r.status, message: typeof d === 'string' ? d : (d?.message ?? null) };
  } catch {
    return { ok: false, status: 0, message: null };
  }
}

/** T45: sent on `window` after a module is switched on SETUP, so the nav and every page read the switches again. */
export const MODULES_CHANGED = 'traqfreq:modules';

/** T45: switch a module on or off (only one with a switch: DISCOVER), with a reason; logged. */
export function switchModule(id: ModuleId, on: boolean, reason: string): Promise<Posted<{ module: ModuleId; on: boolean; was: boolean; note: string }>> {
  return post(`/api/modules/${id}`, { on, reason });
}

/** The module switches, and whether the answer is in (false while loading). */
export function useModules(): [ModuleSwitch[], boolean] {
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const again = () => setReload((x) => x + 1);
    window.addEventListener(MODULES_CHANGED, again);
    return () => window.removeEventListener(MODULES_CHANGED, again);
  }, []);
  const load = useGet<{ modules: ModuleSwitch[] }>('/api/modules', reload);
  return [load.state === 'ok' ? load.data.modules : CORE_ONLY, load.state !== 'loading'];
}
