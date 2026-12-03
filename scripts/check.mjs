// Brand fast checks (jimbo-ui's rules for traqfreq, docs/specs/t31b-jimbo-ui.md; app rules in docs/brand.md). No
// dependencies; exits 1 on any failure. From T31f (PU's end) every page is on jimbo-ui and the old Berlin kit is gone.
//   C1  tokens only (jimbo-ui C1): no literal hex, colour functions, named colours, fonts or radii in web/src, no
//       arbitrary colour (bg-[#…]) or Tailwind palette colour (text-red-500, bg-white) and no named font
//       (font-['…']) in a class: colours come from the theme's tokens and section colours
//   T2 T3 W2  copy lint on every web/src/**/*strings.json (module names in CAPITALS, sentence case, plain words)
//   W1  no copy literals in JSX outside the strings files (text nodes and text attributes)
//   J   jimbo-ui (rules J2, J3, J5): foundation files byte-identical to the release in jimbo-ui.json
//       (scripts/jimbo-foundation.json), nothing else in components/ui, every pending file marked with its PR and
//       listed in components.pending, no UI package but jimbo-ui's; every app file: no old kit (and no
//       web/src/components/kit folder), no Radix or other UI package, no raw <button> <a> <input> <select>
//       <textarea>, layout-only className on jimbo-ui components (J3). jimbo-ui's own files (foundation,
//       tokens.css, brand.config.ts, jimbo-pending/, and the reference copies jimbo-ui.json's `reference` map
//       names) are skipped by C1 and W1. Contrast (old C2 C4 C7) is jimbo-ui's contrast.mjs --check.
//   Refresh the manifest after a jimbo-ui update: node scripts/check.mjs --write-foundation <exported release dir>
// Usage: node scripts/check.mjs [--root <dir>]
import { readFileSync, readdirSync, statSync, existsSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

export const MODULE_NAMES = ['LIBRARY', 'HISTORY', 'TAGS', 'DISCOVER', 'MIXES', 'FETCH', 'SETUP'];

// ---------- C1 ----------
const NAMED = 'aqua|black|blue|fuchsia|gray|grey|green|lime|maroon|navy|olive|orange|purple|red|silver|teal|white|yellow|pink|brown|gold';
const COLOUR_PROPS = /(?:^|[\s;{])((?:background(?:-color)?|color|border(?:-[a-z]+)*|outline(?:-color)?|fill|stroke|box-shadow|text-decoration-color)\s*:\s*([^;}]+))/gi;

export function lintStyleSource(text, file) {
  const out = [];
  const lines = text.split('\n');
  const isCss = file.endsWith('.css');
  lines.forEach((raw, i) => {
    const line = raw.replace(/\/\*.*?\*\//g, '').replace(/^\s*\/\/.*$/, '');
    const at = `${file}:${i + 1}`;
    if (/#[0-9a-fA-F]{3,8}\b/.test(line) && (isCss || /['"`][^'"`]*#[0-9a-fA-F]{3,8}\b/.test(line))) {
      out.push(['C1', `${at} literal hex colour`]);
    }
    if (/\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(/i.test(line)) out.push(['C1', `${at} literal colour function`]);
    const ff = line.match(/font-family\s*:\s*([^;}]+)|fontFamily\s*:\s*([^,}]+)/);
    if (ff && !/^\s*['"`]?\s*(?:var\(--[\w-]+\)|inherit)/.test(ff[1] ?? ff[2])) out.push(['C1', `${at} literal font family`]);
    const br = line.match(/border-radius\s*:\s*([^;}]+)|borderRadius\s*:\s*([^,}]+)/);
    if (br && !/^\s*['"`]?\s*(?:var\(--[\w-]+\)|0(?:px)?\b)/.test(br[1] ?? br[2])) out.push(['C1', `${at} literal radius`]);
    if (isCss) {
      for (const m of line.matchAll(COLOUR_PROPS)) {
        if (new RegExp(`\\b(?:${NAMED})\\b`, 'i').test(m[2])) out.push(['C1', `${at} named colour in "${m[1].trim()}"`]);
      }
    }
  });
  if (!isCss) out.push(...lintClassColours(text, file));
  return out;
}

/** C1 in class names: an arbitrary colour, a Tailwind palette colour or a named font steps outside the theme. */
const PALETTE = 'slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose';
const COLOUR_UTILS = 'bg|text|border(?:-[trblxy])?|fill|stroke|ring|outline|from|via|to|decoration|accent|caret|shadow|divide|placeholder';
const CLASS_COLOUR = new RegExp(`(?:^|[\\s"'\`:])(?:${COLOUR_UTILS})-(?:(?:${PALETTE})-\\d{2,3}|white|black|\\[(?:#|rgb|hsl|oklch|color))`, 'g');
export function lintClassColours(text, file) {
  const out = [];
  text.split('\n').forEach((raw, i) => {
    const line = raw.replace(/^\s*\/\/.*$/, '');
    for (const m of line.matchAll(CLASS_COLOUR)) out.push(['C1', `${file}:${i + 1} "${m[0].trim().replace(/^["'`:]/, '')}" is not a theme colour; use a token`]);
    if (/\bfont-\[/.test(line)) out.push(['C1', `${file}:${i + 1} named font in a class; fonts come from the theme`]);
  });
  return out;
}

// ---------- J (pages) / W1 ----------
const IMPORTS = /^\s*import\s+(?:type\s+)?(?:([\s\S]*?)\s+from\s+)?['"]([^'"]+)['"]/gm;
/** The old Berlin kit (gone from T31f): any import of a components/kit folder. */
const OLD_KIT = (from) => /(?:^|\/)components\/kit$/.test(from);
const JIMBO_UI = (from) => /^@\/components\//.test(from);

/** Packages an app file may import: React, the router, icons, React Query, the self-hosted font. */
const JIMBO_PAGE_PACKAGES = /^(?:react|react\/jsx-runtime|react-dom|react-dom\/client|react-router-dom|lucide-react|@tanstack\/react-query|@fontsource\/[\w./-]+)$/;
const JIMBO_RAW = /<(button|input|select|textarea|a)\b/g;
/** J3: what className may not set on a jimbo-ui component (colour, border, radius, shadow, padding, height, type size). */
const RESTYLE = /(?:^|\s)(?:[\w-]+:)*(?:bg-|text-(?:xs|sm|base|lg|xl|\d|\[|foreground|muted|primary|secondary|accent|destructive|highlight|support|subtle|section|white|black)|border(?:-|$|\s)|rounded|shadow|p[xytrbl]?-|h-|min-h-|max-h-|ring|outline)/;

/** J for every app file: never the old kit, no other UI library or Radix, no raw controls, layout-only className (J3). */
export function lintJimboPage(text, file) {
  const out = [];
  const jimboNames = new Set();
  for (const m of text.matchAll(IMPORTS)) {
    const [, what = '', from] = m;
    if (OLD_KIT(from)) out.push(['J', `${file} imports the old kit (gone from T31f); use @/components/ui and jimbo-pending`]);
    else if (JIMBO_UI(from)) {
      const names = (what.match(/\{([^}]*)\}/)?.[1] ?? '').split(',').map((n) => n.trim().replace(/^type\s+/, '').split(/\s+as\s+/).pop()).filter(Boolean);
      if (/^@\/components\/(?:ui|jimbo-pending)\//.test(from)) for (const n of names) if (/^[A-Z]/.test(n)) jimboNames.add(n);
    } else if (!from.startsWith('.') && !from.startsWith('@/') && !JIMBO_PAGE_PACKAGES.test(from) && !from.endsWith('.css') && !from.endsWith('.json')) {
      out.push(['J', `${file} imports the package "${from}"; UI comes from jimbo-ui only (J2)`]);
    }
  }
  if (file.endsWith('.tsx')) {
    text.split('\n').forEach((line, i) => {
      for (const m of line.matchAll(JIMBO_RAW)) out.push(['J', `${file}:${i + 1} raw <${m[1]}>; use jimbo-ui's Button (asChild with a Link) or its fields`]);
      for (const m of line.matchAll(/<([A-Z]\w*)\b[^>]*?className="([^"]*)"/g)) {
        if (!jimboNames.has(m[1])) continue;
        const bad = m[2].split(/\s+/).filter((c) => RESTYLE.test(` ${c}`));
        if (bad.length) out.push(['J', `${file}:${i + 1} <${m[1]} className> sets ${bad.join(' ')}; layout only on jimbo-ui components (J3)`]);
      }
    });
  }
  return out;
}

const TEXT_ATTRS = /\b(aria-label|title|alt|placeholder|label|detail|why|aria-description)=(["'])([^"']*\p{L}[^"']*)\2/gu;

/** W1: copy in JSX comes from strings.json via t(), never a literal. */
export function lintJsxCopy(text, file) {
  const out = [];
  const src = text.replace(/\/\*[\s\S]*?\*\//g, (c) => c.replace(/[^\n]/g, ' '));
  src.split('\n').forEach((raw, i) => {
    const line = raw.replace(/^\s*\/\/.*$/, '');
    const at = `${file}:${i + 1}`;
    // A text node: after a tag's closing > (not =>) up to the next < or {, holding a letter.
    for (const m of line.matchAll(/(?<=[\w"'}\/])(?<![=-])>([^<>{}]*\p{L}[^<>{}]*)(?=<|\{|$)/gu)) {
      const s = m[1].trim();
      if (s && !/^[)\]};,.:&|?]/.test(s) && !/[;=]\s*$/.test(s) && !/^(?:as|extends|from)\b/.test(s)) out.push(['W1', `${at} copy literal "${s}" in JSX; use t()`]);
    }
    for (const m of line.matchAll(TEXT_ATTRS)) out.push(['W1', `${at} ${m[1]}="${m[3]}" is a copy literal; use t()`]);
  });
  return out;
}

// ---------- T2 / T3 / W2 ----------
const PROPER = new Set(['Plex', 'Jellyfin', 'Navidrome', 'Tailscale', 'Last.fm', 'ListenBrainz', 'Mixxx', 'Ollama', 'Soulseek', 'Fira', 'Sans',
  'Berlin', 'Gelb', 'Mac', 'Junction', 'Apple', 'Music', 'Spotify', 'MusicBrainz', 'Discogs', 'Plexamp', 'Camelot', 'I']);
const ACRONYMS = new Set(['API', 'BPM', 'DB', 'URL', 'ID', 'KB/s', 'MB', 'GB', 'FLAC', 'MP3', 'AAC', 'OK', 'UTC', 'CSV', 'JSON', 'SQLite', 'AND', 'OR', 'NOT', 'LUFS', 'EP', 'CLAP']);
const BANNED = ['magic', 'magical', 'smart', 'ai-powered', 'oops', 'whoops'];

export function lintCopy(strings, file = 'strings.json') {
  const out = [];
  for (const [key, s] of Object.entries(strings)) {
    const at = `${file} ${key}`;
    if (s.includes('!')) out.push(['W2', `${at}: no exclamation marks`]);
    if (/\p{Extended_Pictographic}/u.test(s)) out.push(['W2', `${at}: no emoji`]);
    for (const w of BANNED) if (new RegExp(`(?:^|[^\\w-])${w}(?![\\w-])`, 'i').test(s)) out.push(['W2', `${at}: banned word "${w}"`]);
    // Words with their position; a word after . ? : · or at the start begins a sentence.
    const words = [...s.matchAll(/[\p{L}][\p{L}\p{N}.'’/_-]*/gu)];
    words.forEach((m, i) => {
      const w = m[0].replace(/[.'’]+$/, '').replace(/['’]s$/, '');
      const before = s.slice(0, m.index).trimEnd();
      const starts = i === 0 || /[.?:·—]$/.test(before);
      const upper = w.toUpperCase();
      if (MODULE_NAMES.includes(upper)) {
        if (w !== upper && /^\p{Lu}/u.test(w)) out.push(['T2', `${at}: module name "${w}" must be ${upper}`]);
        return;
      }
      if (/[_\d]/.test(w) || ACRONYMS.has(w) || PROPER.has(w)) return;
      if (w.length > 1 && w === upper && /\p{Lu}/u.test(w)) { out.push(['T3', `${at}: "${w}" in capitals; only module names are`]); return; }
      if (!starts && /^\p{Lu}\p{Ll}/u.test(w)) out.push(['T3', `${at}: "${w}" should be lower case (sentence case)`]);
    });
  }
  return out;
}


// ---------- J (jimbo-ui) ----------
export const FOUNDATION_MANIFEST = join('scripts', 'jimbo-foundation.json');
const WEB_SRC = join('web', 'src');
/** jimbo-ui's packages (its foundation and kit) plus traqfreq's own (React, the self-hosted font). */
export const JIMBO_PACKAGES = new Set([
  'react', 'react-dom', 'react-router-dom', 'radix-ui', 'class-variance-authority', 'clsx', 'tailwind-merge',
  'lucide-react', 'cmdk', 'vaul', 'sonner', 'tw-animate-css', '@tanstack/react-query',
]);
const sha = (text) => createHash('sha256').update(text).digest('hex');

/** The app's copies of jimbo-ui's reference files (jimbo-ui.json `reference` values), as repo paths. */
export function referenceCopies(cfg) {
  return new Set(Object.values(cfg?.reference ?? {}).map((v) => String(v).replace(/\s*\(.*\)\s*$/, '').trim()));
}

/** Files that are jimbo-ui's, not traqfreq's own code: skipped by C1, W1 and the page J (checkJimbo checks them). */
export function jimboOwned(rel, manifest, cfg) {
  const p = rel.split('\\').join('/');
  return Boolean(manifest?.files?.[p]) || p === 'web/src/styles/tokens.css' || p === 'web/src/lib/brand.config.ts'
    || p.startsWith('web/src/components/jimbo-pending/') || referenceCopies(cfg).has(p);
}

export function readConfig(root) {
  const f = join(root, 'jimbo-ui.json');
  return existsSync(f) ? JSON.parse(readFileSync(f, 'utf8')) : null;
}

export function readManifest(root) {
  const f = join(root, FOUNDATION_MANIFEST);
  return existsSync(f) ? JSON.parse(readFileSync(f, 'utf8')) : null;
}

/** J for the whole app: foundation as released, pending marked and listed, packages. */
export function checkJimbo(root) {
  const out = [];
  const cfgFile = join(root, 'jimbo-ui.json');
  if (!existsSync(cfgFile)) return out; // not on jimbo-ui (yet)
  const cfg = JSON.parse(readFileSync(cfgFile, 'utf8'));
  const manifest = readManifest(root);
  if (!manifest) return [['J', `${FOUNDATION_MANIFEST} is missing; write it with --write-foundation`]];
  if (manifest.version !== cfg.version) out.push(['J', `jimbo-ui.json is on ${cfg.version} but ${FOUNDATION_MANIFEST} is for ${manifest.version}`]);
  for (const [p, hash] of Object.entries(manifest.files)) {
    const f = join(root, p);
    if (!existsSync(f)) out.push(['J', `${p} is missing (jimbo-ui ${manifest.version} foundation)`]);
    else if (sha(readFileSync(f)) !== hash) out.push(['J', `${p} differs from jimbo-ui ${manifest.version}; foundation is never edited in an app (J2)`]);
  }
  const uiDir = join(root, WEB_SRC, 'components', 'ui');
  if (existsSync(uiDir)) {
    for (const n of readdirSync(uiDir)) {
      const p = `web/src/components/ui/${n}`;
      if (!manifest.files[p] && !referenceCopies(cfg).has(p)) out.push(['J', `${p} is not a jimbo-ui ${manifest.version} primitive or reference kit file (J2)`]);
    }
  }
  const pending = (cfg.components?.pending ?? []).map((x) => x.path.replace(/^\.\//, ''));
  const pendDir = join(root, WEB_SRC, 'components', 'jimbo-pending');
  if (existsSync(pendDir)) {
    for (const n of readdirSync(pendDir)) {
      const rel = `src/components/jimbo-pending/${n}`;
      const head = readFileSync(join(pendDir, n), 'utf8').split('\n').slice(0, 3).join('\n');
      const pr = head.match(/jimbo-ui pending: (https:\/\/github\.com\/ryanjpeterson\/jimbo-ui\/pull\/\d+)/);
      if (!pr) out.push(['J', `web/${rel} has no "jimbo-ui pending: <PR url>" line at the top (J5)`]);
      const entry = (cfg.components?.pending ?? []).find((x) => x.path.replace(/^\.\//, '') === rel);
      if (!pending.includes(rel)) out.push(['J', `web/${rel} is not listed in jimbo-ui.json components.pending (J5)`]);
      else if (pr && entry.pr !== pr[1]) out.push(['J', `web/${rel} names ${pr[1]} but jimbo-ui.json says ${entry.pr}`]);
    }
  }
  for (const p of pending) if (!existsSync(join(root, 'web', p))) out.push(['J', `jimbo-ui.json lists web/${p} as pending but it doesn't exist`]);
  if (existsSync(join(root, WEB_SRC, 'components', 'kit'))) out.push(['J', 'web/src/components/kit exists; the old Berlin kit is gone from T31f (PU gate 2)']);
  const pkg = JSON.parse(readFileSync(join(root, 'web', 'package.json'), 'utf8'));
  for (const name of Object.keys(pkg.dependencies ?? {})) {
    if (!JIMBO_PACKAGES.has(name) && !name.startsWith('@fontsource/')) out.push(['J', `web/package.json depends on "${name}"; UI packages come from jimbo-ui only (J2)`]);
  }
  return out;
}

/** --write-foundation <release dir>: hash the release's foundation files as they sit in web/src. */
export function writeFoundation(root, releaseDir, version) {
  const files = {};
  const base = join(releaseDir, 'foundation', 'src');
  for (const f of walk(base, ['.ts', '.tsx', '.css'], () => false)) {
    const p = `web/src/${relative(base, f).split('\\').join('/')}`;
    files[p] = sha(readFileSync(f));
  }
  const manifest = { $comment: 'jimbo-ui foundation files as released (check.mjs J). Regenerate with --write-foundation after an update.', version, files };
  writeFileSync(join(root, FOUNDATION_MANIFEST), JSON.stringify(manifest, null, 2) + '\n');
  return manifest;
}

// ---------- runner ----------
function walk(dir, exts, skip) {
  if (!existsSync(dir)) return [];
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) return n === 'node_modules' || n === 'dist' ? [] : walk(p, exts, skip);
    return exts.some((e) => p.endsWith(e)) && !skip(p) ? [p] : [];
  });
}

export function runAll(root) {
  const problems = [];
  const manifest = readManifest(root);
  const cfg = readConfig(root);
  const owned = (p) => jimboOwned(relative(root, p), manifest, cfg);
  const isTest = (p) => /\.test\.tsx?$/.test(p) || p.includes(`${join('src', 'test')}`);
  for (const f of walk(join(root, 'web', 'src'), ['.css', '.ts', '.tsx'], owned)) {
    const text = readFileSync(f, 'utf8');
    const rel = relative(root, f);
    problems.push(...lintStyleSource(text, rel));
    if (isTest(f) || f.endsWith('.css')) continue;
    problems.push(...lintJimboPage(text, rel));
    if (f.endsWith('.tsx')) problems.push(...lintJsxCopy(text, rel));
  }
  problems.push(...checkJimbo(root));
  for (const copy of walk(join(root, 'web', 'src'), ['strings.json'], () => false)) {
    problems.push(...lintCopy(JSON.parse(readFileSync(copy, 'utf8')), relative(root, copy)));
  }
  return problems;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const i = process.argv.indexOf('--root');
  const root = resolve(i > 0 ? process.argv[i + 1] : join(dirname(fileURLToPath(import.meta.url)), '..'));
  const w = process.argv.indexOf('--write-foundation');
  if (w > 0) {
    const version = JSON.parse(readFileSync(join(root, 'jimbo-ui.json'), 'utf8')).version;
    const m = writeFoundation(root, resolve(process.argv[w + 1]), version);
    console.log(`Wrote ${FOUNDATION_MANIFEST}: ${Object.keys(m.files).length} files, jimbo-ui ${version}`);
    process.exit(0);
  }
  const problems = runAll(root);
  for (const [rule, msg] of problems) console.log(`${rule}  ${msg}`);
  console.log(problems.length ? `\n${problems.length} brand problem(s).` : 'Brand checks: C1 T2 T3 W1 W2 J pass.');
  process.exit(problems.length ? 1 : 0);
}
