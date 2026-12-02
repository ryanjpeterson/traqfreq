// node --test scripts/  — proves the brand checks catch what they should.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { cpSync, mkdtempSync, readFileSync, writeFileSync, mkdirSync, rmSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  checkJimbo, jimboOwned, readManifest, lintClassColours, lintCopy, lintJsxCopy, lintStyleSource, lintJimboPage, readConfig, runAll,
} from './check.mjs';

const rules = (ps) => ps.map(([r]) => r);
const ROOT = new URL('..', import.meta.url).pathname;

test('the app passes every check (T31f: on jimbo-ui alone)', () => {
  assert.deepEqual(runAll(ROOT), []);
});

test('C1: literal colours, fonts and radii fail; tokens pass', () => {
  const bad = '.a { color: #333; background: rgb(0,0,0); font-family: Helvetica; border-radius: 4px; border: 1px solid red; }';
  assert.equal(lintStyleSource(bad, 'x.css').filter(([r]) => r === 'C1').length, 5);
  const good = '.a { color: var(--ink); font-family: var(--font); border-radius: var(--radius); border: 1px solid var(--rule); }';
  assert.deepEqual(lintStyleSource(good, 'x.css'), []);
  assert.equal(lintStyleSource("const s = { color: '#FF0000', fontFamily: 'Arial' };", 'x.tsx').length, 2);
});

test('C1 in classes: arbitrary and palette colours and named fonts fail; theme tokens pass', () => {
  const bad = `const A = () => <div className="bg-[#F0D722] text-red-500 border-white font-['Comic_Sans'] hover:bg-blue-600" />;`;
  assert.equal(lintClassColours(bad, 'a.tsx').length, 5);
  assert.equal(rules(lintStyleSource(bad, 'a.tsx')).filter((r) => r === 'C1').length, 6); // and the literal hex
  const good = `const A = () => <div className="bg-primary text-section-3-foreground bg-section-1-mark border-border text-muted-foreground font-display" />;`;
  assert.deepEqual(lintClassColours(good, 'a.tsx'), []);
  assert.deepEqual(lintStyleSource(good, 'a.tsx'), []);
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

test('J for every app file: never the old kit, jimbo-ui packages only, no raw controls, layout-only className (J3)', () => {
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
  assert.deepEqual(rules(lintJimboPage(`import { Dialog } from 'radix-ui';`, 'a.tsx')), ['J']);
  assert.deepEqual(rules(lintJimboPage(`import { Dialog } from '@mui/material';`, 'a.tsx')), ['J']);
  assert.deepEqual(rules(lintJimboPage(`export const A = () => <div><button>{t('x')}</button><a href="/">{t('y')}</a><input /></div>;`, 'a.tsx')), ['J', 'J', 'J']);
  const restyled = `import { Card } from '@/components/ui/card';\nimport { Badge } from '@/components/ui/kit';\nexport const A = () => <Card className="w-full bg-primary rounded-none p-8"><Badge tone="accent" className="text-lg">{t('x')}</Badge></Card>;`;
  const msgs = lintJimboPage(restyled, 'a.tsx').map(([, m]) => m).join('\n');
  assert.match(msgs, /<Card className> sets bg-primary rounded-none p-8/);
  assert.match(msgs, /<Badge className> sets text-lg/);
  // T31f: the old Berlin kit is gone; importing it, by any path, fails.
  assert.deepEqual(rules(lintJimboPage(`import { Card } from '../components/kit';`, 'a.tsx')), ['J']);
  assert.deepEqual(rules(lintJimboPage(`import { Band } from '@/components/kit';`, 'a.tsx')), ['J']);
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
    `const D = () => <StatusBadge state="ready" />;`,
    `if (a > b && c < d) go();`,
  ].join('\n');
  assert.deepEqual(lintJsxCopy(ok, 'ok.tsx'), []);
});

test('J: foundation as released, pending marked and listed, jimbo-ui packages only', () => {
  const root = ROOT;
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
    // T31f, PU gate 2: the old kit's folder must not come back.
    mkdirSync(join(tmp, 'web/src/components/kit'), { recursive: true });
    assert.match(checkJimbo(tmp).map(([, m]) => m).join('\n'), /components\/kit exists/);
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
});

test('J: jimbo-ui files are skipped by C1 and W1, traqfreq files are not', () => {
  const m = readManifest(new URL('..', import.meta.url).pathname);
  assert.ok(jimboOwned('web/src/components/ui/button.tsx', m));
  assert.ok(jimboOwned('web/src/components/jimbo-pending/SectionMark.tsx', m));
  assert.ok(jimboOwned('web/src/styles/tokens.css', m));
  assert.ok(!jimboOwned('web/src/pages/Library.tsx', m));
  assert.ok(!jimboOwned('web/src/components/JunctionDrawing.tsx', m));
  // T31c: the app's copies of jimbo-ui's reference files (jimbo-ui.json `reference`) are jimbo-ui's too.
  const cfg = readConfig(new URL('..', import.meta.url).pathname);
  assert.ok(jimboOwned('web/src/components/ui/kit.tsx', m, cfg));
  assert.ok(jimboOwned('web/src/pages/config/ThemePanel.tsx', m, cfg));
  assert.ok(jimboOwned('web/src/app/AppShell.tsx', m, cfg));
  assert.ok(jimboOwned('web/src/components/HeaderTitle.tsx', m, cfg));
  assert.ok(!jimboOwned('web/src/pages/MapHome.tsx', m, cfg));
  assert.ok(!jimboOwned('web/src/components/LineMap.tsx', m, cfg));
});
