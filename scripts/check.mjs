// Brand fast checks (docs/specs/brand.md). No dependencies; exits 1 on any failure.
//   C1  no literal colours, fonts or radii outside tokens/
//   C7  nav/top-bar rules use chrome, chrome-ink or a module colour only
//   C2  exactly seven module colours, canonical values, never redefined per mode
//   C4  contrast of every text and mark pair, light and dark
//   T2 T3 W2  copy lint on every web/src/**/*strings.json
//   K1  pages on the old kit use only its eleven components: kit imports by name, no other UI imports, no raw controls
//       (PU, T31c: a page is on the old kit or on jimbo-ui, never both; jimbo-ui pages are checked by J)
//   W1  no copy literals in JSX outside the strings files (text nodes and text attributes)
//   J   jimbo-ui (PU, docs/specs/t31b-jimbo-ui.md; jimbo-ui rules J2 and J5): foundation files byte-identical to the
//       release in jimbo-ui.json (scripts/jimbo-foundation.json), nothing else in components/ui, every pending file
//       marked with its PR and listed in components.pending, no UI package but jimbo-ui's. jimbo-ui's own files
//       (foundation, tokens.css, brand.config.ts, jimbo-pending/, and the reference copies jimbo-ui.json's
//       `reference` map names) are skipped by C1 K1 W1. Pages on jimbo-ui (T31c): never the old kit, no Radix or
//       other UI package, no raw <button> <a> <input> <select> <textarea>, layout-only className on jimbo-ui
//       components (J3).
//   Refresh the manifest after a jimbo-ui update: node scripts/check.mjs --write-foundation <exported release dir>
// Usage: node scripts/check.mjs [--root <dir>]
import { readFileSync, readdirSync, statSync, existsSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

export const CANONICAL_MODULES = {
  L: '#E60012', H: '#0079C2', T: '#00843A', D: '#7354C2', M: '#B0006E', F: '#6D4C2F', S: 'ink',
};
export const MODULE_NAMES = ['LIBRARY', 'HISTORY', 'TAGS', 'DISCOVER', 'MIXES', 'FETCH', 'SETUP'];
const MODE_KEYS = new Set(['paper', 'ink', 'ink2', 'rule', 'card', 'chrome', 'chromeInk', 'markOutline']);

// ---------- colour maths (WCAG 2.x) ----------
export function luminance(hex) {
  let h = hex.replace('#', '');
  if (h.length === 3) h = [...h].map((c) => c + c).join('');
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
export function contrast(a, b) {
  const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

// ---------- C2 ----------
export function checkModules(tokens) {
  const out = [];
  const keys = Object.keys(tokens.modules ?? {});
  const want = Object.keys(CANONICAL_MODULES);
  if (keys.length !== 7 || want.some((k) => !keys.includes(k))) {
    out.push(['C2', `modules must be exactly ${want.join(' ')}; got ${keys.join(' ') || 'none'}`]);
  }
  for (const [k, v] of Object.entries(tokens.modules ?? {})) {
    if (CANONICAL_MODULES[k] && String(v.color).toUpperCase() !== CANONICAL_MODULES[k].toUpperCase()) {
      out.push(['C2', `module ${k} is ${v.color}, must be ${CANONICAL_MODULES[k]}`]);
    }
  }
  for (const [mode, vals] of Object.entries(tokens.modes ?? {})) {
    for (const k of Object.keys(vals)) {
      if (!MODE_KEYS.has(k)) out.push(['C2', `mode ${mode} defines "${k}"; modes may not add or retune colours`]);
    }
  }
  return out;
}

// ---------- C4 ----------
export function checkContrast(tokens) {
  const out = [];
  const need = (mode, what, fg, bg, min) => {
    const r = contrast(fg, bg);
    if (r < min) out.push(['C4', `${mode}: ${what} ${fg} on ${bg} is ${r.toFixed(2)}:1, needs ${min}:1`]);
  };
  for (const [mode, m] of Object.entries(tokens.modes ?? {})) {
    need(mode, 'ink', m.ink, m.paper, 7);
    need(mode, 'ink on card', m.ink, m.card, 4.5);
    need(mode, 'ink2', m.ink2, m.paper, 4.5);
    need(mode, 'ink2 on card', m.ink2, m.card, 4.5);
    need(mode, 'chromeInk', m.chromeInk, m.chrome, 4.5);
    const outlined = new Set(m.markOutline?.modules ?? []);
    for (const [k, mod] of Object.entries(tokens.modules ?? {})) {
      const fill = mod.color === 'ink' ? m.ink : mod.color;
      const text = mod.color === 'ink' ? m.paper : '#FFFFFF';
      need(mode, `text on ${mod.name ?? k}`, text, fill, 4.5);
      // Marks (bullets, bands, chart marks) are non-text: 3:1 against the ground.
      if (contrast(fill, m.paper) >= 3) continue;
      if (outlined.has(k)) need(mode, `${mod.name ?? k} mark outline`, m.markOutline.color, m.paper, 3);
      else out.push(['C4', `${mode}: ${mod.name ?? k} mark ${fill} on ${m.paper} is ${contrast(fill, m.paper).toFixed(2)}:1 and has no outline`]);
    }
  }
  return out;
}

// ---------- C1 / C7 ----------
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
  if (isCss) out.push(...lintNavRules(text, file), ...lintLineVars(text, file));
  return out;
}

// --line / --line-ink / --line-outline are the kit's per-module indirection: they may only point at module tokens.
export function lintLineVars(text, file) {
  const out = [];
  for (const m of text.matchAll(/--line(-ink|-outline)?\s*:\s*([^;}]+)/g)) {
    const want = m[1] === '-outline' ? /^var\(--mark-outline-[a-z]\)$/ : new RegExp(`^var\\(--mod-[a-z]${m[1] ?? ''}\\)$`);
    if (!want.test(m[2].trim())) out.push(['C7', `${file} --line${m[1] ?? ''} is "${m[2].trim()}"; it must point at a module token`]);
  }
  return out;
}

// ---------- K1 / W1 ----------
export const KIT = ['LineBullet', 'NavItem', 'Status', 'Band', 'Button', 'ConditionChip', 'LineLever', 'StationRow', 'Text', 'Card', 'ArtTile'];
const KIT_EXTRAS = ['MODULE_IDS', 'ModuleId', 'type ModuleId'];
const ALLOWED_PACKAGES = /^(?:react|react\/jsx-runtime|react-dom|react-dom\/client|@fontsource\/[\w./-]+)$/;
const RAW_CONTROLS = /<(button|input|select|textarea|a|img|svg|canvas)\b/g;

const IMPORTS = /^\s*import\s+(?:type\s+)?(?:([\s\S]*?)\s+from\s+)?['"]([^'"]+)['"]/gm;
const OLD_KIT = (from) => from.startsWith('.') && /components\/kit$/.test(from);
const JIMBO_UI = (from) => /^@\/components\//.test(from);

/** T31c: which UI a file is drawn with: 'old' (the Berlin kit), 'jimbo' (jimbo-ui), 'mixed' (both: refused), or 'none'. */
export function pageKind(text) {
  let old = false, jimbo = false;
  for (const m of text.matchAll(IMPORTS)) {
    if (OLD_KIT(m[2])) old = true;
    if (JIMBO_UI(m[2])) jimbo = true;
  }
  return old && jimbo ? 'mixed' : old ? 'old' : jimbo ? 'jimbo' : 'none';
}

/** K1 for an old-kit page, J for every other app file (anything under web/src outside components/kit and tests). */
export function lintPageImports(text, file) {
  const kind = pageKind(text);
  if (kind === 'mixed') return [['K1', `${file} imports both the old kit and jimbo-ui; a page is on one, never both`]];
  if (kind !== 'old') return lintJimboPage(text, file);
  const out = [];
  for (const m of text.matchAll(/^\s*import\s+(?:type\s+)?(?:([\s\S]*?)\s+from\s+)?['"]([^'"]+)['"]/gm)) {
    const [, what = '', from] = m;
    if (from.startsWith('.')) {
      if (/(?:^|\/)components\//.test(from) && !/components\/kit$/.test(from)) {
        out.push(['K1', `${file} imports "${from}"; import the kit from components/kit`]);
      } else if (/components\/kit$/.test(from)) {
        const names = (what.match(/\{([^}]*)\}/)?.[1] ?? '').split(',').map((n) => n.trim().split(/\s+as\s+/)[0]).filter(Boolean);
        for (const n of names) if (!KIT.includes(n) && !KIT_EXTRAS.includes(n)) out.push(['K1', `${file} imports "${n}" from the kit; only the eleven components`]);
      }
    } else if (!ALLOWED_PACKAGES.test(from) && !from.endsWith('.css')) {
      out.push(['K1', `${file} imports the package "${from}"; UI comes from the kit only`]);
    }
  }
  if (file.endsWith('.tsx')) {
    text.split('\n').forEach((line, i) => {
      for (const m of line.matchAll(RAW_CONTROLS)) out.push(['K1', `${file}:${i + 1} raw <${m[1]}>; use a kit component`]);
    });
  }
  return out;
}

/** Packages a jimbo-ui page (or any app file not on the old kit) may import: React, the router, icons, React Query. */
const JIMBO_PAGE_PACKAGES = /^(?:react|react\/jsx-runtime|react-dom|react-dom\/client|react-router-dom|lucide-react|@tanstack\/react-query|@fontsource\/[\w./-]+)$/;
const JIMBO_RAW = /<(button|input|select|textarea|a)\b/g;
/** J3: what className may not set on a jimbo-ui component (colour, border, radius, shadow, padding, height, type size). */
const RESTYLE = /(?:^|\s)(?:[\w-]+:)*(?:bg-|text-(?:xs|sm|base|lg|xl|\d|\[|foreground|muted|primary|secondary|accent|destructive|highlight|support|subtle|section|white|black)|border(?:-|$|\s)|rounded|shadow|p[xytrbl]?-|h-|min-h-|max-h-|ring|outline)/;

/** J for a page on jimbo-ui: never the old kit, no other UI library or Radix, no raw controls, layout-only className (J3). */
export function lintJimboPage(text, file) {
  const out = [];
  const jimboNames = new Set();
  for (const m of text.matchAll(IMPORTS)) {
    const [, what = '', from] = m;
    if (OLD_KIT(from)) out.push(['J', `${file} imports the old kit; a page on jimbo-ui uses @/components/ui and jimbo-pending`]);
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

/** K1 for the kit folder itself: only the eleven components (plus their helpers and tests). */
export function lintKitFolder(names) {
  const helpers = new Set(['index.ts', 'modules.ts', 'kit.css']);
  return names
    .filter((n) => !helpers.has(n) && !/\.test\.tsx?$/.test(n) && !KIT.includes(n.replace(/\.tsx$/, '')))
    .map((n) => ['K1', `web/src/components/kit/${n} is not one of the eleven kit components`]);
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

export function lintNavRules(text, file) {
  const out = [];
  for (const m of text.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const selector = m[1].trim();
    if (!/\b(?:nav|topbar|rail|bottombar|strip|dock)\b/i.test(selector.replace(/[.#]/g, ' '))) continue;
    for (const d of m[2].matchAll(/(background(?:-color)?|color)\s*:\s*([^;]+)/gi)) {
      for (const v of d[2].matchAll(/var\(--([\w-]+)\)/g)) {
        if (!/^(?:chrome|chrome-ink|mod-[a-z](?:-ink)?|line|line-ink)$/.test(v[1])) {
          out.push(['C7', `${file} "${selector}" uses --${v[1]} for ${d[1]}; nav uses chrome, chrome-ink or a module colour`]);
        }
      }
    }
  }
  return out;
}

// ---------- T2 / T3 / W2 ----------
const PROPER = new Set(['Plex', 'Jellyfin', 'Navidrome', 'Tailscale', 'Last.fm', 'Mixxx', 'Ollama', 'Soulseek', 'Fira', 'Sans',
  'Berlin', 'Gelb', 'Mac', 'Junction', 'Apple', 'Music', 'Spotify', 'MusicBrainz', 'Discogs', 'Plexamp', 'Camelot', 'I']);
const ACRONYMS = new Set(['API', 'BPM', 'DB', 'URL', 'ID', 'KB/s', 'MB', 'GB', 'FLAC', 'MP3', 'AAC', 'OK', 'UTC', 'CSV', 'JSON', 'SQLite', 'AND', 'OR', 'NOT', 'LUFS', 'EP']);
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

/** Files that are jimbo-ui's, not traqfreq's own code: skipped by C1, K1 and W1 (J checks them instead). */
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
  const tokenDir = join(root, 'tokens');
  for (const f of walk(tokenDir, ['.json'], (p) => p.endsWith('.schema.json'))) {
    const tokens = JSON.parse(readFileSync(f, 'utf8'));
    const rel = relative(root, f);
    problems.push(...[...checkModules(tokens), ...checkContrast(tokens)].map(([r, m]) => [r, `${rel}: ${m}`]));
  }
  const manifest = readManifest(root);
  const cfg = readConfig(root);
  const generated = (p) => p.endsWith(join('styles', 'berlin.css')) || jimboOwned(relative(root, p), manifest, cfg);
  const isTest = (p) => /\.test\.tsx?$/.test(p) || p.includes(`${join('src', 'test')}`);
  const kitDir = join(root, 'web', 'src', 'components', 'kit');
  for (const f of walk(join(root, 'web', 'src'), ['.css', '.ts', '.tsx'], generated)) {
    const text = readFileSync(f, 'utf8');
    const rel = relative(root, f);
    problems.push(...lintStyleSource(text, rel));
    if (isTest(f) || f.endsWith('.css')) continue;
    if (!f.startsWith(kitDir)) problems.push(...lintPageImports(text, rel));
    if (f.endsWith('.tsx')) problems.push(...lintJsxCopy(text, rel));
  }
  if (existsSync(kitDir)) problems.push(...lintKitFolder(readdirSync(kitDir)));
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
  console.log(problems.length ? `\n${problems.length} brand problem(s).` : 'Brand checks: C1 C2 C4 C7 T2 T3 W1 W2 K1 J pass.');
  process.exit(problems.length ? 1 : 0);
}
