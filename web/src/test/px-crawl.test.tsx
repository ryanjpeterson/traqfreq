/**
 * PX gate check 1, the crawl (docs/specs/px-every-number.md). Every route in route.ts is in px-routes.json, with the
 * URLs to open or the session that brings it in. Each crawled page is rendered on numbers.answers.json (the fixture's
 * answers, scripts/numbers_answers.py) and walked:
 *  - every run of digits is inside a link or under an element with a `data-px` kind;
 *  - every link inside the app resolves (parseRoute is never Not found), and every number page it opens is a metric
 *    in GET /api/numbers.
 * A digit that isn't yet linked is a known gap in px-gaps.json; the test fails on a gap that isn't listed and on one
 * that is listed but fixed. Every fixture tag name standing alone in a page is a link (TX5). TX5: the gate needs the list empty, and every route the crawl doesn't open says why.
 * Run with PX_WRITE=1 to write the gaps found and px-params.json (each number and params
 * pair the pages link to, for tests/test_numbers.py).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, waitFor } from '@testing-library/react';
import { Shell } from '../App';
import { ROUTES, parseRoute } from '../app/route';
import ANSWERS from '../pages/numbers.answers.json';
import ROUTE_TABLE from './px-routes.json';
import GAPS from './px-gaps.json';

const answers = ANSWERS as Record<string, unknown>;
const table = ROUTE_TABLE.routes as Record<string, { crawl?: string[] | 'numbers'; until?: string; why?: string }>;
const knownGaps = GAPS.gaps as Record<string, string[]>;
// Vitest runs in Node; the app's tsconfig has no Node types, so the little this needs is declared here.
declare const process: { env: Record<string, string | undefined>; cwd(): string };
const WRITE = process.env.PX_WRITE === '1';

/** Writes a file next to this test (run from web/). */
async function writeHere(name: string, text: string) {
  const fs = (await import(/* @vite-ignore */ `node:${'fs'}`)) as { writeFileSync(path: string, text: string): void };
  fs.writeFileSync(`${process.cwd()}/src/test/${name}`, text);
}

const METRICS = new Set((answers['/api/numbers'] as { numbers: { id: string }[] }).numbers.map((n) => n.id));
// Every module on, so no page is hidden by its switch.
const MODULES = { modules: (answers['/api/modules'] as { modules: { id: string; core: boolean }[] }).modules.map((m) => ({ ...m, on: true })) };

/** The crawled URLs: each route's own, and every number page in the answers. */
function urls(): string[] {
  const out: string[] = [];
  for (const [route, entry] of Object.entries(table)) {
    if (entry.crawl === 'numbers') {
      const module = route.split('/')[1];  // /library/n/:metric: LIBRARY's numbers only
      for (const k of Object.keys(answers)) {
        const m = /^\/api\/numbers\/([a-z]+)\.([a-z_]+)(\?.*)?$/.exec(k);
        if (m && m[1] === module && typeof answers[k] !== 'number') out.push(`/${m[1]}/n/${m[2]}${m[3] ?? ''}`);
      }
    } else if (entry.crawl) out.push(...entry.crawl);
  }
  return out;
}

function serve() {
  // jsdom has no ResizeObserver; jimbo-ui's TrendChart measures its width with one.
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    const data = url === '/api/modules' ? MODULES : answers[url];
    if (data === undefined && process.env.PX_DEBUG) console.warn(`PX: no answer for ${url}`);
    if (data === undefined || typeof data === 'number') return { ok: false, status: typeof data === 'number' ? data : 503, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => data };
  }));
}

const DIGITS = /\d[\d,.%]*/;

/** Each text node with digits that's neither in a link nor under a `data-px` kind, as its trimmed text. */
function gapsIn(root: HTMLElement): string[] {
  const out: string[] = [];
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    const text = (n.textContent ?? '').replace(/\s+/g, ' ').trim();
    const el = n.parentElement;
    if (!text || !DIGITS.test(text) || !el) continue;
    if (el.closest('a, [data-px], script, style, svg')) continue;
    out.push(text.length > 120 ? `${text.slice(0, 117)}...` : text);
  }
  return [...new Set(out)].sort();
}

/** Check 1's tags (TX5): every fixture tag name (the ladder's) that is a text of its own is a link: a `data-tag` link
 *  to its page, or a link that opens what the tag narrows (a facet, a line). The page's own tag (its heading, the
 *  current rung in bold) and what screen readers alone hear are left out. */
const LADDER = answers['/api/tags/ladder'] as { nodes: Record<string, { name: string }> };
const TAG_NAMES = new Set(Object.values(LADDER.nodes).map((n) => n.name.toLowerCase()));
function tagGapsIn(root: HTMLElement): string[] {
  const out: string[] = [];
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    const text = (n.textContent ?? '').trim();
    const el = n.parentElement;
    if (!text || !el || !TAG_NAMES.has(text.toLowerCase())) continue;
    if (el.closest('a, h1, h2, h3, strong, script, style, svg, [aria-hidden="true"], .sr-only')) continue;
    out.push(text);
  }
  return [...new Set(out)].sort();
}

const seenParams: Record<string, string[]> = {};
const found: Record<string, string[]> = {};

beforeEach(() => { window.scrollTo = vi.fn() as unknown as typeof window.scrollTo; serve(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('PX crawl', () => {
  it('every route in route.ts has an entry in px-routes.json', () => {
    expect(ROUTES.filter((r) => !(r in table))).toEqual([]);
    expect(Object.keys(table).filter((r) => !ROUTES.includes(r))).toEqual([]);
  });

  it.each(urls())('%s: every number goes somewhere', async (url) => {
    window.history.replaceState(null, '', url);
    const { container } = render(<Shell />);
    // Wait until the page has answered: no waiting line and no busy page left.
    await waitFor(() => {
      expect(container.querySelector('[role="status"], [aria-busy="true"]')).toBeNull();
      expect(container.querySelector('main h1, h1')).not.toBeNull();
    }, { timeout: 4000 });
    expect(parseRoute(url).page).not.toBe('notFound');
    expect(container.textContent).not.toContain('No such page');

    for (const a of container.querySelectorAll<HTMLAnchorElement>('a[href^="/"]')) {
      const href = a.getAttribute('href')!;
      if (href.startsWith('/api/') || href === '/jimbo-ui') continue;  // the config page: its own route, outside ROUTES
      expect(parseRoute(href).page, `${url}: ${href}`).not.toBe('notFound');
      const num = /^\/([a-z]+)\/n\/([a-z_]+)(\?.*)?$/.exec(href);
      if (num) {
        const id = `${num[1]}.${num[2]}`;
        expect(METRICS.has(id), `${url}: ${href} is no metric`).toBe(true);
        (seenParams[id] ??= []).push(num[3] ?? '');
      }
    }

    const route = Object.keys(table).find((r) => parseRoute(url).page === parseRoute(r.replace(/:metric/, 'x').replace(/:key/, '1').replace(/:ref|:tag/, 'x')).page
      && (r === url.split('?')[0] || (r.endsWith(':metric') && url.startsWith(r.split(':')[0])))) ?? url;
    expect(tagGapsIn(container), `${url}: tag names outside a link`).toEqual([]);
    const gaps = gapsIn(container);
    const key = route.endsWith(':metric') ? route : url;
    found[key] = [...new Set([...(found[key] ?? []), ...gaps])].sort();
    if (!WRITE) {
      const listed = new Set(knownGaps[key] ?? []);
      expect(gaps.filter((g) => !listed.has(g)), `${url}: digits outside a link or a data-px kind (not in px-gaps.json)`).toEqual([]);
    }
  });

  it('the gate (TX5): px-gaps.json is empty, and every route not crawled says why, none waiting on a PX session', () => {
    expect(knownGaps, 'px-gaps.json must be empty for the PX gate').toEqual({});
    const waiting = Object.entries(table).filter(([, e]) => !e.crawl && (!e.why || /^TX\d/.test(e.until ?? '')));
    expect(waiting.map(([r]) => r), 'routes not crawled without a reason, or waiting on a TX session').toEqual([]);
  });

  it('lists no gap that is fixed, and writes what it found with PX_WRITE=1', async () => {
    if (WRITE) {
      const sorted = Object.fromEntries(Object.entries(found).filter(([, g]) => g.length).sort());
      await writeHere('px-gaps.json', `${JSON.stringify({ about: GAPS.about, gaps: sorted }, null, 2)}\n`);
      const params = Object.fromEntries(Object.entries(seenParams).sort().map(([k, v]) => [k, [...new Set(v)].sort()]));
      await writeHere('px-params.json', `${JSON.stringify(params, null, 2)}\n`);
      return;
    }
    for (const [key, listed] of Object.entries(knownGaps)) {
      const now = new Set(found[key] ?? []);
      expect(listed.filter((g) => !now.has(g)), `${key}: listed in px-gaps.json but fixed`).toEqual([]);
    }
  });
});
