// node --test scripts/  — proves the brand checks catch what they should.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { cpSync, mkdtempSync, readFileSync, writeFileSync, mkdirSync, rmSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  checkContrast, checkJimbo, checkModules, contrast, jimboOwned, readManifest, lintCopy, lintJsxCopy, lintKitFolder, lintLineVars, lintNavRules, lintPageImports, lintStyleSource,
  pageKind, lintJimboPage, readConfig,
} from './check.mjs';
import { buildCss } from './build-tokens.mjs';

const berlin = JSON.parse(readFileSync(new URL('../tokens/berlin.json', import.meta.url)));
const rules = (ps) => ps.map(([r]) => r);

test('contrast maths', () => {
  assert.equal(contrast('#000000', '#FFFFFF').toFixed(1), '21.0');
  assert.ok(contrast('#FFFFFF', '#0079C2') >= 4.5);
});

test('Berlin tokens pass C2 and C4', () => {
  assert.deepEqual(checkModules(berlin), []);
  assert.deepEqual(checkContrast(berlin), []);
});

test('C2: an eighth colour or a retuned module fails', () => {
  const t = structuredClone(berlin);
  t.modules.X = { name: 'EXTRA', color: '#123456' };
  t.modules.H.color = '#0088DD';
  t.modes.dark.accent = '#FF00FF';
  assert.equal(rules(checkModules(t)).filter((r) => r === 'C2').length, 3);
});

test('C4: dark-mode MIXES and FETCH need their paper outline', () => {
  const t = structuredClone(berlin);
  delete t.modes.dark.markOutline;
  const msgs = checkContrast(t).map(([, m]) => m).join('\n');
  assert.match(msgs, /MIXES mark/);
  assert.match(msgs, /FETCH mark/);
  assert.doesNotMatch(msgs, /LIBRARY mark/);
});

test('C4: weak ink2 fails', () => {
  const t = structuredClone(berlin);
  t.modes.light.ink2 = '#999999';
  assert.ok(rules(checkContrast(t)).includes('C4'));
});

test('C1: literal colours, fonts and radii fail; tokens pass', () => {
  const bad = '.a { color: #333; background: rgb(0,0,0); font-family: Helvetica; border-radius: 4px; border: 1px solid red; }';
  assert.equal(lintStyleSource(bad, 'x.css').filter(([r]) => r === 'C1').length, 5);
  const good = '.a { color: var(--ink); font-family: var(--font); border-radius: var(--radius); border: 1px solid var(--rule); }';
  assert.deepEqual(lintStyleSource(good, 'x.css'), []);
  assert.equal(lintStyleSource("const s = { color: '#FF0000', fontFamily: 'Arial' };", 'x.tsx').length, 2);
});

test('C7: nav rules use chrome or module colours only', () => {
  assert.deepEqual(rules(lintStyleSource('.topbar { background: var(--card); }', 'x.css')), ['C7']);
  assert.deepEqual(lintStyleSource('.nav-item { background: var(--mod-h); color: var(--mod-h-ink); }', 'x.css'), []);
});

test('T2 T3 W2 copy lint', () => {
  const bad = {
    a: 'Open your Library', b: 'Update In Plex', c: 'UPDATE now', d: 'Oops! Download failed',
    e: 'Smart picks 🎧', f: 'Set-up is done',
  };
  const got = rules(lintCopy(bad));
  for (const r of ['T2', 'T3', 'W2']) assert.ok(got.includes(r), r);
  const good = {
    a: 'Update in Plex', b: 'LIBRARY · Browse', c: "Can't reach Plex. Pages show the last scan from 03:12.",
    d: 'Connect Plex, Jellyfin or Navidrome in SETUP to see your library here.', e: '1,932 plays merged',
  };
  assert.deepEqual(lintCopy(good), []);
});

test('token build writes light, dark and outline variables', () => {
  const css = buildCss(berlin);
  assert.match(css, /--chrome: #F0D722;/);
  assert.match(css, /--mod-s: var\(--ink\);/);
  assert.match(css, /prefers-color-scheme: dark[\s\S]*--mark-outline-m: 1px solid #FFFFFF;/);
  assert.match(css, /:root\[data-theme="dark"\] \.oldkit[\s\S]*--mark-outline-f: 1px solid #FFFFFF;/);
  assert.match(css, /\.oldkit \{[\s\S]*--mark-outline-m: none;/);
  assert.doesNotMatch(css, /^:root \{/m); // T31c: scoped to .oldkit, never the whole page
});

test('C7 accepts the kit line indirection only when it points at module tokens', () => {
  assert.deepEqual(lintNavRules('.kit-nav.is-current { background: var(--line); color: var(--line-ink); }', 'k.css'), []);
  assert.deepEqual(rules(lintNavRules('.kit-nav { background: var(--card); }', 'k.css')), ['C7']);
  assert.deepEqual(lintLineVars('.line-m { --line: var(--mod-m); --line-ink: var(--mod-m-ink); --line-outline: var(--mark-outline-m); }', 'k.css'), []);
  assert.deepEqual(rules(lintLineVars('.line-x { --line: var(--card); --line-ink: var(--ink); --line-outline: 1px solid var(--ink); }', 'k.css')), ['C7', 'C7', 'C7']);
});

test('K1 catches non-kit imports, unknown kit names, UI packages and raw controls', () => {
  const ok = `import { useState } from 'react';\nimport { Button, Card, type ModuleId } from './components/kit';\nimport { t } from './copy/t';\nexport const A = () => <main><Button>{t('x')}</Button></main>;`;
  assert.deepEqual(lintPageImports(ok, 'App.tsx'), []);
  assert.deepEqual(rules(lintPageImports(`import { Button, Modal } from './components/kit';`, 'a.tsx')), ['K1']);
  const kit = `import { Button } from './components/kit';\n`;
  assert.deepEqual(rules(lintPageImports(`${kit}import { Fancy } from './components/fancy/Fancy';`, 'a.tsx')), ['K1']);
  assert.deepEqual(rules(lintPageImports(`${kit}import { Dialog } from '@radix-ui/react-dialog';`, 'a.tsx')), ['K1']);
  assert.deepEqual(rules(lintPageImports(`${kit}export const A = () => <div><button>{t('x')}</button><a href="/">{t('y')}</a></div>;`, 'a.tsx')), ['K1', 'K1']);
  // T31c: an old-kit page may not reach for jimbo-ui (never a mix).
  assert.deepEqual(rules(lintPageImports(`${kit}import { Badge } from '@/components/ui/kit';`, 'a.tsx')), ['K1']);
});

test('pageKind tells old-kit, jimbo-ui and mixed pages apart', () => {
  assert.equal(pageKind(`import { Card } from '../components/kit';`), 'old');
  assert.equal(pageKind(`import { Page } from '@/components/ui/kit';`), 'jimbo');
  assert.equal(pageKind(`import { SectionMark } from '@/components/jimbo-pending/SectionMark';`), 'jimbo');
  assert.equal(pageKind(`import { useState } from 'react';`), 'none');
  assert.equal(pageKind(`import { Card } from '../components/kit';\nimport { Page } from '@/components/ui/kit';`), 'mixed');
});

test('J for jimbo-ui pages: never the old kit, jimbo-ui packages only, no raw controls, layout-only className (J3)', () => {
  const ok = [
    `import { Link } from 'react-router-dom';`,
    `import { MapIcon } from 'lucide-react';`,
    `import { Button } from '@/components/ui/button';`,
    `import { Card } from '@/components/ui/card';`,
    `import { Page, PageHeader } from '@/components/ui/kit';`,
    `import { SectionMark } from '@/components/jimbo-pending/SectionMark';`,
    `import { LineMap } from '@/components/LineMap';`,
    `import { t } from '@/copy/t';`,
    `export const A = () => <Page><Card className="w-full sm:col-span-2"><Button asChild><Link to="/">{t('x')}</Link></Button></Card><span className="bg-muted p-2" /></Page>;`,
  ].join('\n');
  assert.deepEqual(lintJimboPage(ok, 'a.tsx'), []);
  assert.deepEqual(lintPageImports(ok, 'a.tsx'), []);
  assert.deepEqual(rules(lintJimboPage(`import { Dialog } from 'radix-ui';`, 'a.tsx')), ['J']);
  assert.deepEqual(rules(lintJimboPage(`import { Dialog } from '@mui/material';`, 'a.tsx')), ['J']);
  assert.deepEqual(rules(lintJimboPage(`export const A = () => <div><button>{t('x')}</button><a href="/">{t('y')}</a><input /></div>;`, 'a.tsx')), ['J', 'J', 'J']);
  const restyled = `import { Card } from '@/components/ui/card';\nimport { Badge } from '@/components/ui/kit';\nexport const A = () => <Card className="w-full bg-primary rounded-none p-8"><Badge tone="accent" className="text-lg">{t('x')}</Badge></Card>;`;
  const msgs = lintJimboPage(restyled, 'a.tsx').map(([, m]) => m).join('\n');
  assert.match(msgs, /<Card className> sets bg-primary rounded-none p-8/);
  assert.match(msgs, /<Badge className> sets text-lg/);
  assert.deepEqual(rules(lintPageImports(`import { Card } from '../components/kit';\nimport { Page } from '@/components/ui/kit';`, 'a.tsx')), ['K1']);
});

test('K1 allows only the eleven components in the kit folder', () => {
  assert.deepEqual(lintKitFolder(['Button.tsx', 'Button.test.tsx', 'index.ts', 'modules.ts', 'kit.css']), []);
  assert.deepEqual(rules(lintKitFolder(['Button.tsx', 'Modal.tsx'])), ['K1']);
});

test('W1 catches copy literals in JSX text and text attributes', () => {
  assert.deepEqual(rules(lintJsxCopy(`const A = () => <p>Save the playlist</p>;`, 'a.tsx')), ['W1']);
  assert.deepEqual(rules(lintJsxCopy(`const A = () => <Button aria-label="Close">{t('x')}</Button>;`, 'a.tsx')), ['W1']);
  assert.deepEqual(rules(lintJsxCopy(`const A = () => <Card label="Last scan" />;`, 'a.tsx')), ['W1']);
  const ok = [
    `const [s, set] = useState<Summary | null>(null);`,
    `const A = () => <p>{t('x')}: {n}</p>;`,
    `const B = (e: Event) => e.preventDefault();`,
    `const C = () => <span aria-hidden="true">×</span>;`,
    `const D = () => <Status state="ready" />;`,
    `if (a > b && c < d) go();`,
  ].join('\n');
  assert.deepEqual(lintJsxCopy(ok, 'ok.tsx'), []);
});

test('J: foundation as released, pending marked and listed, jimbo-ui packages only', () => {
  const root = new URL('..', import.meta.url).pathname;
  assert.deepEqual(checkJimbo(root), []);
  const tmp = mkdtempSync(join(tmpdir(), 'traqfreq-j-'));
  try {
    for (const p of ['jimbo-ui.json', 'scripts/jimbo-foundation.json', 'web/package.json', 'web/src/components/ui', 'web/src/components/jimbo-pending', 'web/src/lib', 'web/src/styles', 'web/src/components/ColorPicker.tsx']) {
      // jimbo-pending is empty (and absent) when nothing is pending, as after jimbo-ui 0.18.2.
      if (existsSync(join(root, p))) cpSync(join(root, p), join(tmp, p), { recursive: true });
    }
    mkdirSync(join(tmp, 'web/src/components/jimbo-pending'), { recursive: true });
    assert.deepEqual(checkJimbo(tmp), []);
    // An edited primitive, an extra one, an unmarked and unlisted pending file, a foreign UI package.
    writeFileSync(join(tmp, 'web/src/components/ui/button.tsx'), readFileSync(join(tmp, 'web/src/components/ui/button.tsx'), 'utf8') + '\n// tweak\n');
    writeFileSync(join(tmp, 'web/src/components/ui/fancy.tsx'), 'export {};\n');
    writeFileSync(join(tmp, 'web/src/components/jimbo-pending/Extra.tsx'), 'export {};\n');
    const pkg = JSON.parse(readFileSync(join(tmp, 'web/package.json'), 'utf8'));
    pkg.dependencies['@mui/material'] = '1.0.0';
    writeFileSync(join(tmp, 'web/package.json'), JSON.stringify(pkg));
    const msgs = checkJimbo(tmp).map(([, m]) => m).join('\n');
    assert.match(msgs, /button\.tsx differs/);
    assert.match(msgs, /fancy\.tsx is not a jimbo-ui/);
    assert.match(msgs, /Extra\.tsx has no "jimbo-ui pending/);
    assert.match(msgs, /Extra\.tsx is not listed/);
    assert.match(msgs, /@mui\/material/);
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
});

test('J: jimbo-ui files are skipped by C1 K1 W1, traqfreq files are not', () => {
  const m = readManifest(new URL('..', import.meta.url).pathname);
  assert.ok(jimboOwned('web/src/components/ui/button.tsx', m));
  assert.ok(jimboOwned('web/src/components/jimbo-pending/SectionMark.tsx', m));
  assert.ok(jimboOwned('web/src/styles/tokens.css', m));
  assert.ok(!jimboOwned('web/src/pages/Library.tsx', m));
  assert.ok(!jimboOwned('web/src/components/kit/Button.tsx', m));
  // T31c: the app's copies of jimbo-ui's reference files (jimbo-ui.json `reference`) are jimbo-ui's too.
  const cfg = readConfig(new URL('..', import.meta.url).pathname);
  assert.ok(jimboOwned('web/src/components/ui/kit.tsx', m, cfg));
  assert.ok(jimboOwned('web/src/pages/config/ThemePanel.tsx', m, cfg));
  assert.ok(jimboOwned('web/src/app/AppShell.tsx', m, cfg));
  assert.ok(jimboOwned('web/src/components/HeaderTitle.tsx', m, cfg));
  assert.ok(!jimboOwned('web/src/pages/MapHome.tsx', m, cfg));
  assert.ok(!jimboOwned('web/src/components/LineMap.tsx', m, cfg));
});
