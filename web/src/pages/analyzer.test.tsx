import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Shell } from '../App';
import { CORE_ONLY } from '../app/api';
import { changedSettings, parseWorkers, type AnalyzerSettings } from '../app/analyzer';
import ANSWERS from './analyzer.answers.json';

// T36: SETUP's analyzer card and cut-over 3's gate card, on GET /api/analysis/control, /status, /log and /gate from the
// fixture with analyzer=True (invented rows; scripts/analyzer_answers.py): before the copy (jimbo-dj's copy, the gate
// 409), during a run (a heartbeat, a batch stored) and after it (stopped, the workers changed, a pause). Steps answer
// as the server does (409 with its words).
const A = ANSWERS as Record<string, any>;  // eslint-disable-line @typescript-eslint/no-explicit-any
type Call = { url: string; method: string; body: unknown };

function api(phase: Record<string, unknown>, steps: Record<string, { status: number; body: unknown }> = {}) {
  const calls: Call[] = [];
  const answers: Record<string, unknown> = {
    '/api/modules': { modules: CORE_ONLY }, '/api/analysis/control': phase.control, '/api/analysis/status': phase.status,
    '/api/analysis/log': phase.log, '/api/analysis/gate': phase.gate,
  };
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET';
    const body = typeof init?.body === 'string' ? JSON.parse(init.body) : init?.body;
    calls.push({ url, method, body });
    const step = steps[`${method} ${url}`];
    if (step) return { ok: step.status < 400, status: step.status, json: async () => step.body };
    const a = answers[url];
    if (a && typeof a === 'object' && 'detail' in (a as object)) return { ok: false, status: 409, json: async () => a };
    if (a === undefined) return { ok: false, status: 503, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => a };
  }));
  return calls;
}

function open() {
  window.history.replaceState(null, '', '/setup');
  return render(<Shell />);
}

const section = async (title: string) => within((await screen.findByRole('heading', { name: title })).closest('section') as HTMLElement);
const check = (name: string) => within(document.querySelector(`[data-check="${name}"]`) as HTMLElement);

beforeEach(() => { window.scrollTo = vi.fn() as unknown as typeof window.scrollTo; });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('helpers', () => {
  it('sends only what changed, and reads the workers field', () => {
    const s: AnalyzerSettings = { workers: 2, priority: 'low', clap: true, nightly: true, start: '02:30', stop: '08:00' };
    expect(changedSettings(s, { ...s })).toEqual({});
    expect(changedSettings(s, { ...s, workers: null, stop: '' })).toEqual({ workers: null, stop: '' });
    expect(parseWorkers('')).toBeNull();
    expect(parseWorkers(' 4 ')).toBe(4);
    expect(parseWorkers('two')).toBeUndefined();
    expect(parseWorkers('2.5')).toBeUndefined();
  });
});

describe('the analyzer on SETUP', () => {
  it('before the copy: jimbo-dj\'s numbers, nothing can change, how to point the agent here, the gate waits', async () => {
    const calls = api(A.before);
    open();
    const c = await section('Analyzer');
    expect(await c.findByText('jimbo-dj is its server')).toBeTruthy();
    expect(c.getByText(/Until cut-over 3's copy, jimbo-dj is the analyzer's server/)).toBeTruthy();
    expect(await c.findByText(/^3 of 5 tracks\. No run reported yet\./)).toBeTruthy();  // jimbo-dj's copy: 2 analysed at version 2, 1 error
    expect((c.getByLabelText('Reason for the next change') as HTMLInputElement).disabled).toBe(true);
    expect((c.getByRole('button', { name: 'Start now' }) as HTMLButtonElement).disabled).toBe(true);
    // the agent hasn't asked traqfreq; the line and jimbo-dj's install script, unchanged
    expect(c.getByText('Not heard from')).toBeTruthy();
    expect(c.getByText('JIMBODJ_API=http://localhost:4492')).toBeTruthy();
    expect(c.getByText('cd <your jimbo-dj checkout> && scripts/install-analyzer.sh')).toBeTruthy();
    expect(c.getByText(/set it to http:\/\/localhost:4490/)).toBeTruthy();
    expect(c.getByText('No results stored here yet.')).toBeTruthy();
    const g = await section('Cut-over 3 gate');
    expect(await g.findByText('The gate waits for cut-over 3\'s copy: nothing to check yet.')).toBeTruthy();
    expect(calls.some((x) => x.method !== 'GET')).toBe(false);
  });

  it('during a run: the progress and the heartbeat, Start with a reason, a refusal in the server\'s words', async () => {
    const calls = api(A.running, {
      'POST /api/analysis/start': { status: 200, body: A.started },
      'POST /api/analysis/stop': { status: 409, body: { detail: 'a reason is required' } },
    });
    open();
    const c = await section('Analyzer');
    expect(await c.findByText('traqfreq is its server')).toBeTruthy();
    expect(await c.findByText('Running')).toBeTruthy();
    expect(c.getByText('On 1 of 2 in this run, on mini.')).toBeTruthy();
    expect(c.getByText('0.50 tracks a second')).toBeTruthy();
    expect(c.getByText('Online')).toBeTruthy();
    expect(c.getByText(/^Batch 1 · /)).toBeTruthy();
    expect(c.getByText(/1 stored, 0 errors · mini · tracks 104/)).toBeTruthy();
    const start = c.getByRole('button', { name: 'Start now' }) as HTMLButtonElement;
    expect(start.disabled).toBe(true);  // no reason yet
    await userEvent.type(c.getByLabelText('Reason for the next change'), 'New albums');
    await waitFor(() => expect(start.disabled).toBe(false));
    fireEvent.click(start);
    expect(await c.findByText(/Asked the agent to start a run/)).toBeTruthy();
    expect(calls.find((x) => x.method === 'POST')).toEqual({ url: '/api/analysis/start', method: 'POST', body: { reason: 'New albums' } });
    fireEvent.click(c.getByRole('button', { name: 'Stop' }));
    expect(await c.findByText('a reason is required')).toBeTruthy();
    expect(c.getByText('Refused')).toBeTruthy();
  });

  it('settings: only what changed is sent, with the reason; a bad workers number is refused here', async () => {
    const calls = api(A.idle, { 'PUT /api/analysis/settings': { status: 200, body: A.after.control } });
    open();
    const c = await section('Analyzer');
    await c.findByText('traqfreq is its server');
    expect(c.getByRole('button', { name: 'Nothing changed' })).toBeTruthy();
    await userEvent.type(c.getByLabelText('Reason for the next change'), 'The mini is idle at night');
    const workers = c.getByLabelText(/^Workers/) as HTMLInputElement;
    await userEvent.clear(workers);
    await userEvent.type(workers, '99');
    expect(c.getByText('A whole number from 1 to 64, or blank')).toBeTruthy();
    await userEvent.clear(workers);
    await userEvent.type(workers, '4');
    fireEvent.click(c.getByRole('button', { name: 'Save 1 changed' }));
    expect(await c.findByText('Saved the settings.')).toBeTruthy();
    expect(calls.find((x) => x.method === 'PUT')).toEqual({
      url: '/api/analysis/settings', method: 'PUT', body: { workers: 4, reason: 'The mini is idle at night' } });
  });

  it('after the run: stopped, paused for two hours with Resume, the last run, and the gate\'s five checks', async () => {
    const calls = api(A.after, { 'PUT /api/analysis/pause': { status: 200, body: { paused: false, since: null, until: null } } });
    open();
    const c = await section('Analyzer');
    expect((await c.findAllByText('Paused')).length).toBeGreaterThanOrEqual(2);  // the tile and the pause row
    expect(c.queryByText('Not paused')).toBeNull();
    expect(c.getByText(/^Until 20/)).toBeTruthy();
    expect(c.getByText(/Last run ended .*: finished/)).toBeTruthy();
    expect(c.queryByRole('button', { name: 'Pause' })).toBeNull();
    await userEvent.type(c.getByLabelText('Reason for the next change'), 'Recording done');
    fireEvent.click(c.getByRole('button', { name: 'Resume' }));
    expect(await c.findByText('Resumed the analysis.')).toBeTruthy();
    expect(calls.find((x) => x.method === 'PUT')?.body).toEqual({ paused: false, reason: 'Recording done' });
    const g = await section('Cut-over 3 gate');
    expect((await g.findAllByText('Not passed')).length).toBe(3);  // the card, the week and the nights
    expect(check('A week with jimbo-dj\'s analyzer off').getByText('Not passed')).toBeTruthy();
    expect(check('A nightly run every night').getAllByText(/: not yet\. the window wasn't looked at/).length).toBe(7);
    expect(check('New tracks analysed').getByText('Passed')).toBeTruthy();
    expect(check('The analysis numbers').getByText(/Changed 1, named by a batch 1, unexplained 0, gone 0/)).toBeTruthy();
    expect(check('Radio, the ask box and flow order').getByText('Not checked')).toBeTruthy();
  });
});
