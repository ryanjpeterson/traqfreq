# T31b–T31f: traqfreq on jimbo-ui (PU)

**Goal (Ryan, 2026-12-01):** move traqfreq onto jimbo-ui, his shared UI system, before cut-over 2 (T32), so the screens P6 still adds (the imports page, the log) are built once, in jimbo-ui. traqfreq keeps its name and its subway theme. Every component it needs is rebuilt on jimbo-ui, so nothing loses function while the look matches his other apps. Anything new goes into jimbo-ui itself (a PR to `ryanjpeterson/jimbo-ui`), not into traqfreq. And a local build he can look at against realistic data.

**Ryan's choices (asked in T31b, 2026-12-01):**
1. **Local data:** jimbo-dj's own online backup (`GET :4490/api/backup`) over Tailscale, then a sample of it on the laptop (`scripts/dev.py`).
2. **The yellow:** yellow `#F0D722` is the Berlin template's accent, *and* a jimbo-ui PR adds a generic AppShell option that fills the top bar with the accent. The yellow bar stays.
3. **The line colours:** a jimbo-ui PR adds a generic palette of **section colours** (up to eight named colours, each with its foreground), for any app whose sections carry a colour. traqfreq maps its seven lines onto it.

**jimbo-ui is binding (its rules J1–J6).** From T31b on, traqfreq has a `jimbo-ui.json` and follows jimbo-ui's rulebook. Where traqfreq's own Berlin rules and jimbo-ui's disagree, jimbo-ui wins, and this spec says what changes (see "What replaces traqfreq's brand rules"). Until each page has moved, the old kit and jimbo-ui live side by side in `web/`; a page is on one or the other, never a mix.

## Sessions and gate

| Session | What |
|---|---|
| **T31b** | This spec. Local dev on realistic data (`scripts/dev.py`). `jimbo-ui.json`, traqfreq registered in jimbo-ui. jimbo-ui's foundation and Tailwind 4 in `web/`, beside the old kit; the brand checks taught about it. jimbo-ui PR 1: section colours, the Berlin template, Fira Sans. |
| **T31c** | The shell: `BrowserRouter`, `AppShell` with the yellow bar (PR 2, pending until released), the dock, `HeaderTitle` "traqfreq", the map home as the domain `LineMap`, the jimbo-ui config page at `/jimbo-ui` (its Style guide replaces `/kit`). Section marks (`SectionMark`) and page heads. |
| **T31d** | SETUP (servers, cut-overs and the switch-off card, every gate card) and LIBRARY (numbers, rows, albums, artists, a track, compare). |
| **T31e** | HISTORY: overview, heatmap, counted once, years, Wrapped, Top, compare, rows. |
| **T31f** | TAGS and PLAYLISTS (the ladder, genres, proposals, lines, the Junction and its levers, the Ask box). The old kit, `tokens/berlin.json` and its build removed; the brand checks replaced; the gate. |

**Gate "Same app, jimbo-ui look":**
1. **Nothing lost.** Every Vitest page test from before the move still passes. A test may change how it finds things (role and name, not class names); it may not drop an assertion about what a page shows, links or does. The feature checklist below is walked on the dev data, at 375 px and desktop, in a light, a mid and a dark look, and recorded in HANDOFF.
2. **On jimbo-ui.** jimbo-ui's `scripts/inventory.mjs` shows traqfreq with no binding break (J2: `components/ui` exactly as released, no other UI library, no Radix outside it; J5: every pending piece marked, listed and its PR still open; J6: the config page at `/jimbo-ui`). No import of the old kit is left, and `web/src/components/kit` is gone.
3. **Checks green.** `uv run pytest`, `node scripts/check.mjs` (its new form), `node --test scripts/check.test.mjs`, `cd web && npm test`, the build, and jimbo-ui's `contrast.mjs --check` on the Berlin template.
4. **Deployed** on the mini from `main` and looked at by Ryan.

Then T32 (cut-over 2) builds its imports page in jimbo-ui from the start.

## Feature checklist (every one keeps working)
- **F1 Every number opens its rows.** Each count on every page is a link to the rows behind it, with the rule and parameters shown (W3, Transparent).
- **F2 Nav.** LIBRARY first, then each switched-on module in order, then SETUP; Search; an off module leaves no trace and its path is "No such page" (old L1, L2).
- **F3 The map home.** The lines drawn with their stations, off lines dashed, a list view and a screen-reader summary (old L6), each line's card with its state and Open.
- **F4 Status in words.** Ready, needs something, off: always a word, never colour alone.
- **F5 The heatmap** with its levels, legend, list by month and year stepping; bar lists with their one-line summary.
- **F6 Counted once:** gap buckets, checks and their findings, each opening rows.
- **F7 Rows pages:** paged, newest first, the SQL rule shown, each row's why line opening and closing.
- **F8 The Junction drawing:** lines joining, their conditions (AND, OR, NOT, nested groups) with counts, the reach stops.
- **F9 Levers:** each line's share, read-only today (P5), the count beside it, off levers shown as off; adjustable where the page already allows it (the Ask box field).
- **F10 Picked tracks:** in flow order, each with its line, key and BPM, and "why this track" (old B3).
- **F11 SETUP's cut-overs card:** each cut-over's state, the switch-off check with every moved table, its new rows and moved marks, the Plex and play-log settings (secrets only as Set), the nightly run, the runs with reason and undo; every gate card (P1–P5, cut-over 1).
- **F12 Compare pages** for P1–P5 with matches, stale rows and explained differences.
- **F13 The dev board's job:** every component in every state, viewable in dev. On jimbo-ui this is the config page's **Style guide** tab, with traqfreq's own components added to it (jimbo-ui P5); `/kit` goes.
- **F14 Phone:** no page side-scroll at 375 px; key and BPM under the artist on station rows; touch targets 44 px.

## Component map
The eleven kit components and the shell, each to jimbo-ui. "Kit" = jimbo-ui's reference kit (`reference/web/src/components/ui/*`), "foundation" = its shadcn primitives (`components/ui/*`), **PR** = added to jimbo-ui first (generic, J4), and meanwhile a J5 pending version in `web/src/components/jimbo-pending/`, listed in `jimbo-ui.json` `components.pending`.

| traqfreq | Today | On jimbo-ui | Notes |
|---|---|---|---|
| **LineBullet** | square badge L1…S0 in the module colour, sizes 22–44 | **`SectionMark`** (PR 1): a square mark in a section colour with a short code (L1), sizes sm–xl, text in the section's foreground | Generic: a section's coloured code. The square uses the kit's small radius. Decorative or labelled, as now. |
| **NavItem** | top-bar link, wordmark, current = module fill | `AppShell` tabs (top-bar links on desktop, the dock on phones); `HeaderTitle` for the wordmark; in-page pickers (Top's period, what, order) → `PillTabs` or `ViewSwitch` (links, so the URL holds the view) | The current tab: the shell's own active style (underline on the yellow bar, solid fill in the dock). |
| **Status** | ready filled, needs outlined, off dashed, with a word | `Badge` with a tone (`tones`): ready → accent, needs → highlight, off → muted; the word stays | jimbo-ui's flat rule (S1) has no outlines or dashes on shapes, so the shape difference goes; the word was always there (F4). |
| **Band** | module strip: mark + name · screen | `PageHeader` (a compact hero, L11): eyebrow = `SectionMark` + module name, title = the screen, `plain` | Section-coloured head via PR 1's `tone="section-n"`. |
| **Button** | primary ink, secondary outline, quiet link, href routes | foundation `Button` (`default`, `secondary`, `ghost`, `link`), `asChild` with a router `Link` | One primary per view stays (K2 = jimbo-ui's rule too). |
| **ConditionChip** | AND OR NOT true false, removable | kit **`ConditionGroup`** (jimbo-ui 0.18, from jimbo-dj): All of / Any of / Except groups, `ConditionChip`, rows | Already in jimbo-ui. Nested groups render as groups inside groups. |
| **LineLever** | read-only share bar, range input, off, optional field | kit **`ShareSliders`** (shares that add up) and **`RangeField`**; read-only → `ProgressBar` with the count; the Ask field → kit `TextField` | A line's colour on its bar: section colour (PR 1). |
| **StationRow** | position, line, title, artist, key, BPM, why toggle | **`TrackRow`** (PR 3): a numbered row with a coloured mark, title and subtitle, trailing facts (key · BPM) and an expandable why | Generic: a numbered row with an inline detail. Checked against `EntityRow`/`EventRow` first; if one fits with a `detail` variant, that instead (dedupe rule). |
| **Text** | title, heading, body, label, note | `.h-page`, `.h-section`, `.eyebrow`, `.meta`, kit `Lede` (W3 notes) | |
| **Card** | label, off dashed | kit `Section` (titled block), foundation `Card`; off → `EmptyState` or a muted `Badge` | |
| **ArtTile** | art or "No artwork", key · BPM chip | kit `MediaCard` with `badge`; no art → its fallback | |
| **Top bar** | yellow chrome, black text, nav | `AppShell` **`bar="accent"`** (PR 2): the top bar filled with the accent, text in its foreground | Generic: any app may fill its top bar with the accent. |
| **Phone bottom bar** | 76 px, five at most: LIBRARY, two modules, Map, SETUP | the floating tab dock (≤ 5 tabs), same five | Icons from `lucide-react` (jimbo-ui P4), or the section mark as the icon. |
| **Map home** | lines drawn with CSS from bullets, list view, summary | domain **`LineMap`** in traqfreq (`web/src/components/LineMap.tsx`), built from jimbo-ui tokens and section colours, plus the kit `List` for its list view | A domain component: listed in `jimbo-ui.json` `local` as `kind: domain`. |
| **Junction drawing** | lines joining into the playlist | domain **`JunctionDrawing`**, tokens and section colours only; its counts link (F1) | Domain. |
| **Heatmap** | HISTORY's year grid, five levels | kit **`Heatmap`** | `--heat-*` tokens go. |
| **Bar lists, top artists** | share bars in lists | kit `RankedList`, `BarChart` | |
| **Headline numbers** | big number + rule + jimbo-dj comparison | kit `StatTile` / `StatGrid` (with `to` when jimbo-ui#7 lands; until then the tile inside a `Link`) | F1. |
| **Rows pages** | `StationRow` lists, 50 a page | kit `List` of `EventRow` (dated listens) or `TrackRow`, `Pager` | |
| **`/kit` dev board** | every component, every state, dev only | the config page's **Style guide** tab, with `LineMap`, `JunctionDrawing`, `SectionMark` states | J6 / P5. |

The section codes and names stay in `strings.json` (`module.*`); which section colour each line uses lives in `brand.config.ts`.

## The subway theme on jimbo-ui
Berlin · Gelb becomes jimbo-ui pieces, each through a jimbo-ui PR (generic names, never "traqfreq"):

1. **PR 1 — section colours, the Berlin template, Fira Sans** (T31b, feature release):
   - **Section colours:** a fixed palette of up to eight named colours an app maps its sections to (`--section-1…8` and `--section-1…8-foreground`), set in the app's `brand.config.ts` (`sections`), not by the theme, so they stay the same in every look. The engine makes each foreground (white or ink, ≥ 4.5:1) and, where a colour is under 3:1 against the page in a tone, uses the colour's own lighter shade there as a mark colour (`--section-n-mark`). This replaces Berlin's 1 px paper outline on MIXES and FETCH in dark mode: jimbo-ui's flat rule (S1) forbids outlines on shapes. A rule in group C, the tokens in `globals.css`, `contrast.mjs` checks them.
   - **The Berlin look** (Everyday), as built in jimbo-ui#11: jimbo-ui's C6 needs the accent at 3.5:1 on the page, and yellow on paper is 1.4:1, so Berlin can't be yellow-on-white. It is written **dark**: accent `#F0D722` on `#111111` (Berlin's dark paper), highlight `#FF3341` and support `#4DA3DD` (Berlin's red and blue, lightened to pass on dark); and **mid**: ink `#111111` as the accent on a `#F0D722` page, highlight `#B8000E`, support `#004F80`. Light is made from its own colours (an olive accent on cream), as for every look. Headings and body Fira Sans (700 / 400), motif **squares**, backdrop none on a solid base. traqfreq's default is Berlin dark: the yellow is the accent, so with PR 2 the top bar is yellow with ink text, as today.
   - **Fira Sans** in `FONTS` (sans).
   - The Style guide panel and the showcase show the section colours and `SectionMark`.
   - **`SectionMark`** (kit): see the component map.
2. **PR 2 — the accent top bar** (T31c): `AppShell bar="accent"`; the bar's links and actions in the accent's foreground, the current tab underlined in it. Off by default.
3. **PR 3 — `TrackRow`** (T31f), if no existing row fits. *Opened in T31d as jimbo-ui#13, with `KeyValue hint`.*

The square badges (L1 H2 T3 D4 M5 F6 S0) are `SectionMark`s; the motif (`ThemeDots`, the favicon) is squares. traqfreq's default theme is the Berlin template; like every jimbo-ui app, someone can pick another look on `/jimbo-ui` (the theme is app-wide; traqfreq has no auth, so `auth: "none"`).

**Fonts:** traqfreq self-hosts Fira Sans today (`@fontsource/fira-sans`; no CDN at runtime). jimbo-ui's `FONTS` entries load from Google Fonts. T31c checks how the foundation loads a font; if it fetches from Google at runtime, PR 2 also proposes a self-hosted path for a font an app bundles, and traqfreq keeps `@fontsource` meanwhile.

**Side by side until T31f (found in T31b):** jimbo-ui's `globals.css` brings Tailwind's preflight and base styles, which apply to the whole page once imported. So T31b installs the foundation without importing it; T31c imports it with the shell and checks that every page still on the old kit looks as before (the old kit sets its own type, spacing and controls; anything preflight resets is fixed in the old kit's CSS, never in foundation). The old Berlin tokens now build into `web/src/styles/berlin.css`; `tokens.css` is jimbo-ui's.

## What replaces traqfreq's brand rules
| Today | From PU |
|---|---|
| `docs/specs/brand.md` (Berlin rules C/T/L/K/W/D/B) | jimbo-ui's rulebook (B C S K L N M P J A) for everything visual. **`docs/brand.md`** (jimbo-ui's per-app note): the identity choices (subway idea, Berlin template, sections → lines, squares motif) and the app rules jimbo-ui doesn't cover, kept with their old letters: T2 module names one word in CAPITALS, W1 copy in `strings.json`, W2 plain words, W3 numbers carry units and show their source, D1 no sample data in `dist`, L1/L2 nav order and off modules, L6 a list view and summary for every drawing, B1–B3 (logged changes, preview before write, why this track). `brand.md` moves to `docs/specs/brand-berlin.md` as history at T31f. |
| `tokens/berlin.json` → `scripts/build-tokens.mjs` → `tokens.css` | jimbo-ui's theme engine: `brand.config.ts` (default theme = Berlin template, `sections`), `tokens.css` from jimbo-ui's `scripts/tokens.mjs`, the mapping in foundation `globals.css`. `tokens/`, `build-tokens.mjs` and the `tokens` npm script removed at T31f. |
| `check.mjs` **C1** literal colours / fonts / radii | jimbo-ui C1 (tokens only), checked in `check.mjs` (no hex, `rgb(`, arbitrary colours, palette colours or named fonts in `web/src` outside foundation) and by `inventory.mjs`. |
| **C2** seven module colours, **C4** contrast, **C7** nav colours | `contrast.mjs --check` in jimbo-ui (every template, and section colours against every tone); the shell's own colours. Removed from `check.mjs` at T31f. |
| **K1** only the eleven kit components | **J2/J3**: in `check.mjs` as **J**: no UI package but jimbo-ui's (React, Radix through foundation only, `lucide-react`, `cmdk`, `vaul`, `sonner`), `components/ui` files byte-identical to the release (`jimbo-ui.json` `version`), no Radix import outside it, no raw `<button> <a> <input> <select> <textarea>` in pages (use the primitives), `className` on jimbo-ui components only layout classes (a list of colour, border, radius, shadow, padding, height and type-size prefixes is refused). During PU, K1 stays for pages still on the old kit; a page on jimbo-ui must not import the old kit. |
| **T2 T3 W1 W2** copy lint | Kept as they are (app copy rules). |
| CLAUDE.md **Design** section | The jimbo-ui block (jimbo-ui's "Register an app"), plus: the Berlin template is the default; sections map L/H/T/D/M/F/S; module names in CAPITALS; copy in `strings.json`; the dev run. |

## Local dev with realistic data
**Built in T31b.** `scripts/dev.py`, run with `uv run python scripts/dev.py`:
- **`fetch`** downloads jimbo-dj's `GET http://macmini:4490/api/backup` over Tailscale into `data/dev/snapshot.sqlite` (through a `.part` file; SQLite's quick check must pass). jimbo-dj makes that copy itself, on the mini, with SQLite's online backup, so the live file is never opened by another host. **Never open jimbo-dj's database over SMB** (a checkpoint from another host broke it on 2026-11-10). The endpoint is a GET; it writes a temporary file in jimbo-dj's data folder and deletes it after sending (jimbo-dj's own code, unchanged).
- **`seed [--tracks 2000] [--seed 7] [--full]`** samples the snapshot (opened read-only) into `data/dev/jimbodj.sqlite`: N random live tracks and N/50 removed ones; their albums, artists and MusicBrainz rows; every row of each table keyed by `rating_key` (analysis, features, file tags, matches, clusters, embeddings); **every listen of each sampled track's song** (by match key), and every listen of the same share of songs not in the library, so repeats and duplicates keep the listen they are of (`dup_of` names a source; `counted.py` finds the listen by jimbo-dj's window); every other table whole when it has at most 50,000 rows (meta, imports, saved playlists, stored stats), else empty. jimbo-dj's stored stats are for the whole library, so compare and gate cards show differences on a sample; `--full` copies the whole snapshot instead (counts and gates then match jimbo-dj as of the snapshot).
- **`run [--vite] [--build] [--modules L,H,T,S]`** (also the default: fetch and seed first if missing) starts traqfreq on `127.0.0.1:4492` against the seed, with its own data folder `data/dev/data`. It drops every `TRAQFREQ_*` setting from the shell and turns off every writer and outside call: no Plex, Last.fm, MusicBrainz, Jellyfin, Navidrome, watcher or nightly run. It serves `web/dist` (built if missing), or with `--vite` runs Vite's dev server (hot reload) beside it.
- **Out of git, out of tests:** everything is under `data/` (git-ignored, as is `*.sqlite`). Tests use only `scripts/make_fixture.py`; `tests/test_dev.py` checks the sampler on the fixture (same schema, albums and artists only of sampled tracks, songs whole, the snapshot byte-identical) and that the run's environment has no secrets and no writers.
- **Built in T31b, beside the old kit:** `jimbo-ui.json` (0.18.1, `auth: none`), the 0.18.1 foundation in `web/` (Tailwind 4 plugin, `@/` alias, jimbo-ui's packages pinned to the showcase's versions), `brand.config.ts` (Berlin dark, section colours `#E60012 #0079C2 #00843A #7354C2 #B0006E #6D4C2F` for L H T D M F), `tokens.css` from PR 1's `tokens.mjs --sections` (marks for M and F step lighter on the dark page: `#B81A7D`, `#7C5E44`), `jimbo-pending/SectionMark.tsx` and `sections.css` (PR 1's code and mapping, verbatim), and `check.mjs` J.
- First run (T31b, 2026-12-01): the snapshot 785 MB (55,989 track rows); the seed 61 MB (2,040 tracks, 1,587 albums, 731 artists, 21,087 listens).

## Built in T31c (2026-12-02)
- **jimbo-ui PR 2** (https://github.com/ryanjpeterson/jimbo-ui/pull/12, open): `AppShell bar="accent"`, `HeaderTitle onAccent`, `useShellBar`; rule S6 amended. Pending in traqfreq as `jimbo-pending/AppShell.tsx` and `HeaderTitle.tsx`.
- **PR 1 (jimbo-ui#11) gained two commits:** `SectionMark section={0}`, a section with no colour of its own in the text colour (SETUP's S0), and a fix: the mark's classes are joined, not merged, because tailwind-merge reads a theme size (`text-13`) as a colour and dropped the section's foreground. The same merge affects other jimbo-ui components that put a `text-NN` size beside a text colour (e.g. `Badge`'s `text-11` against its tone): a foundation `cn` fix (teach tailwind-merge the theme's `text-*` sizes) is a separate jimbo-ui change, not made here.
- **Shell:** `BrowserRouter` (old pages' `navigate(href)` now goes through React Router), React Query, `AppShell bar="accent"` with the dock (LIBRARY, up to two switched-on modules, Map, SETUP) and a search action; when more lines are on than the dock holds, a top-bar ☰ `JumpMenu` lists every one (N7, so F2 holds on desktop too). jimbo-ui pages: the map home (`LineMap`, its summary and list view), Search, Not found, the D/M/F module pages (`ModuleHead`: `PageHeader` with the line's `SectionMark`), `/jimbo-ui` (lazy-loaded; Style guide → Lines with the marks, the map and module heads). The look is saved on traqfreq's server (`/api/theme`, `/api/brand/favicon`, in `<data>/brand/`).
- **Old-kit pages under preflight:** they sit in `.oldkit` (Berlin paper, ink and Fira Sans, full width under the bar). Found: `berlin.css` defined `--card` and `--radius` on `:root`, which overrode jimbo-ui's, so the Berlin tokens are now generated scoped to `.oldkit`; and LIBRARY's page grid grew past 375 px in the new frame, so `.stack` is one `minmax(0, 1fr)` column. Checked on the dev data: every route at 375 px in light and dark (no side-scroll, no page errors), LIBRARY, HISTORY, TAGS and SETUP at desktop width.
- **Fonts:** jimbo-ui's `loadFonts` fetches a theme font from Google Fonts only when its `FONTS` entry names one, and skips any font whose `#font-<key>` element exists. traqfreq's `index.html` loads no web font from a CDN: Fira Sans stays bundled (`@fontsource`); jimbo-ui pages use the system sans until the Berlin look (#11) names Fira Sans, when a `#font-fira-sans` marker keeps it self-hosted. No PR needed for that.
- **`check.mjs`:** `pageKind` splits files into old-kit, jimbo-ui and mixed (refused). K1 stays for old-kit pages; everything else gets J: no old kit, no Radix or other UI package (React, React Router, lucide-react and React Query allowed), no raw `<button> <a> <input> <select> <textarea>`, and J3 (no colour, border, radius, shadow, padding, height or type-size class on a jimbo-ui component). The app's reference copies (`jimbo-ui.json` `reference`) count as jimbo-ui's. 17 self-tests.


## jimbo-ui 0.18.2 (2026-12-02, between T31c and T31d)
jimbo-ui#11 and #12 merged and released as 0.18.2 (a feature release, drop-in). traqfreq updated from 0.18.1: the four changed foundation files copied in (`jimbo.ts`, `theme.ts`, `themes.ts`, `globals.css`; `scripts/jimbo-foundation.json` rewritten with `--write-foundation`), the reference kit and Style guide panel copied verbatim, and the four J5 pending copies deleted. `SectionMark`/`SectionId` come from `@/components/ui/kit`; the section mapping from `globals.css`; `AppShell` is the released reference at `web/src/app/AppShell.tsx` and `HeaderTitle` at `web/src/components/HeaderTitle.tsx` (both byte-identical to the release, so no override). `brand.config.ts` keeps `sections` (L H T D M F; S0 = section 0, the text colour) and now names the Berlin look's Fira Sans; an `#font-fira-sans` marker in `index.html` keeps it self-hosted. `tokens.css`: `tokens.mjs '#F0D722' '#FF3341' '#111111' '#4DA3DD' --headings=fira-sans --body=fira-sans --sections=#E60012,#0079C2,#00843A,#7354C2,#B0006E,#6D4C2F`. `components.pending` is empty. Found: the config page's Type tab loads every `FONTS` face from Google Fonts for its previews (jimbo-ui's `ThemePanel`, unchanged since T31c); only on `/jimbo-ui`.

## Built in T31d (2026-12-02)
- **SETUP and LIBRARY on jimbo-ui**, each page whole: SETUP (the database, the `/jimbo-ui` link, servers, modules, cut-overs with the switch-off check, the gates P1–P5 and cut-over 1's runs, scan, jobs), SERVERS and its rows pages, and LIBRARY (numbers, rows, albums, artists, an album, an artist, a track, its listens, compare, F12). The playlist sub-routes stay on the old kit until T31f.
- **The component map in practice:** `Band` → `ModuleHead` (`PageHeader` with `back`, `lede`, `actions`); `Card` → `Section` (`flush` around rows); `StationRow` → `TrackRow` (pending, jimbo-ui#13); key–value lines → `KeyValue` with `hint` for a rule (pending, #13); `Status` → `StatusBadge` (ready `default`, needs `highlight`, off `secondary`, the word always shown, F4); `NavItem` filters → `PillTabs`; bars → `BarChart` (a table for screen readers); headline numbers → `StatTile` with `to`, the rules as notes under the grid (a tile clips its `sub`, and F1 needs the whole rule).
- **jimbo-ui#13** (open): `TrackRow` and `KeyValue hint`, generic, with the catalogue entry, Style guide blocks, guide §8 and CHANGELOG Unreleased (feature, Apps must: nothing).
- **Gate cards:** P1/P2 as `GateCard` and P4 as a jimbo-ui `TagsGateCard` (`src/pages/gates.tsx`) for SETUP; HISTORY's and TAGS' own pages keep their old-kit cards until T31e/T31f.
- **Checked:** Vitest 242 with every page assertion kept, pytest 331, brand checks, build, `docker build .`; the dev data at 375 px and 1024 px in Berlin light, mid and dark, no side-scroll.
