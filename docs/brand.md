# traqfreq brand (jimbo-ui per-app note)

traqfreq follows jimbo-ui's rulebook (B C S K L N M P J A) for everything visual; jimbo-ui wins on any conflict. This note keeps traqfreq's identity choices and the app rules jimbo-ui doesn't cover. The record of this app for jimbo-ui is `jimbo-ui.json`. The old Berlin kit's rules are history in `docs/specs/brand-berlin.md`.

## Identity
- **Idea:** the library is a city and the app is its transit map. Modules are lines, tracks are stations, and colour tells you which line you're on.
- **Look:** the Berlin template is the default theme (yellow `#F0D722` accent bar, ink text, Fira Sans self-hosted), set in `web/src/lib/brand.config.ts`. Every look on `/jimbo-ui` keeps the section colours.
- **Sections → lines:** jimbo-ui section colours 1–6 are the lines, each with a square `SectionMark`.

| Module | Mark | Section | Colour |
|---|---|---|---|
| LIBRARY (core) | L1 | 1 | `#E60012` |
| HISTORY | H2 | 2 | `#0079C2` |
| TAGS | T3 | 3 | `#00843A` |
| DISCOVER | D4 | 4 | `#7354C2` |
| MIXES | M5 | 5 | `#B0006E` |
| FETCH | F6 | 6 | `#6D4C2F` |
| SETUP | S0 | 0 | ink |

- **Motif:** squares (marks, stops on the map, the Junction drawing). Where a section colour is under 3:1 on the page, jimbo-ui's `--section-n-mark` shade is used; no outlines.

## App rules (old letters kept)
- **T2** module names are one word in CAPITALS. **T3** everything else is sentence case.
- **W1** all copy comes from `web/src/copy/strings.json`. **W2** say what happened, why, and the next step; no "!", emoji, "magic", "smart", "AI-powered", "oops". **W3** numbers carry units and can show their rows (F1).
- **D1** sample data never ships; empty states point to SETUP.
- **L1** nav order: LIBRARY, the switched-on modules (HISTORY, TAGS, DISCOVER, MIXES, FETCH), SETUP, plus search. **L2** an off module leaves no trace (dashed on the map). **L6** every drawing has a list view and a screen-reader summary.
- **B1** every automatic change is in SETUP's activity log with reason and undo. **B2** nothing writes to Plex, Jellyfin, Navidrome, files or slskd without a preview and confirm. **B3** every playlist track shows which line brought it in and why.

## Checked by `node scripts/check.mjs`
C1 (no literal colours, fonts or radii, in CSS or classes), T2 T3 W2 (copy lint), W1 (no copy literals in JSX), J (foundation as released, pending copies marked and listed, jimbo-ui packages only, no raw controls, layout-only `className`, never the old kit).
