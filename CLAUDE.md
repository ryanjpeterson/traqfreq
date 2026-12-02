# traqfreq

The redesign of jimbo-dj (ryanjpeterson/jimbo-dj), a self-hosted music app. traqfreq runs **beside** jimbo-dj on the Mac mini (jimbo-dj :4490, traqfreq :4492, both over Tailscale) and takes over one module at a time. jimbo-dj is never changed for this work. Python 3.12 + FastAPI (`src/traqfreq`); Vite + React + TypeScript in `web/`, built to `web/dist` and served by FastAPI. Test: `uv sync && uv run pytest`, `node scripts/check.mjs` (brand), `node --test scripts/check.test.mjs`, `cd web && npm test` (kit, Vitest). Build web: `cd web && npm ci && npm run build`. Serve: `uv run traqfreq`. Local dev on realistic data: `uv run python scripts/dev.py` (jimbo-dj's backup over Tailscale, sampled into git-ignored `data/dev/`; never over SMB, never in tests). Env: `TRAQFREQ_DATA_DIR` (./data), `TRAQFREQ_LEGACY_DB` (jimbo-dj's data/jimbodj.sqlite), `TRAQFREQ_PORT` (4492; 4491 is jimbodj-text). Deploy: jimbo-deploy standard, `deploy.json`, snippet in README.

## Side-by-side rules
- The legacy DB is **read-only**: only `traqfreq.legacy.connect()` opens it (`mode=ro` URI + `query_only`). Never write to it.
- One writer at a time: jimbo-dj keeps every write (imports, scans, analyzer, playlists, Fix in Plex, jobs, backups) until that module's cut-over (P6), when it is switched off in jimbo-dj.
- Tests run only against the fixture from `scripts/make_fixture.py` (invented rows). Never against real data.

## Product rules
Self-hosted. Transparent (every number can show its rows; every automatic change is logged with reason and undo). No paid APIs. Never change Plex metadata, except genre tags through an explicit, previewed, undoable Fix. Audio files are read-only. Nothing counts twice.

## jimbo-ui (PU, T31b–T31f: moving now)
This app uses jimbo-ui, and jimbo-ui is binding (rules J1–J6): use only its shadcn components and tokens, never restyle them, never add shadcn components or another UI library here. Anything jimbo-ui lacks is a PR to ryanjpeterson/jimbo-ui; until it's released, a temporary version lives in web/src/components/jimbo-pending/, listed under components.pending in jimbo-ui.json. Before creating a new UI component, check registry/components.json in jimbo-ui (and `node scripts/inventory.mjs --json` there) for an existing one with the same purpose. All brand, theme and style options belong in the jimbo-ui config section (/jimbo-ui; `auth: none`). After adding or changing a UI component, update `components` in this app's jimbo-ui.json — it's the only record; don't write app details into jimbo-ui.
- The move is page by page (spec `docs/specs/t31b-jimbo-ui.md`): a page is on the old kit or on jimbo-ui, never a mix. Foundation files are checked against the release by `check.mjs` J (`scripts/jimbo-foundation.json`; after a jimbo-ui update, `node scripts/check.mjs --write-foundation <exported release>`).
- Identity: the Berlin look is the default theme; the lines L1 H2 T3 D4 M5 F6 S0 are jimbo-ui section colours 1–6 (S is ink) with `SectionMark`s; module names in CAPITALS; copy in `strings.json`. Until T31f the section below still governs pages on the old kit.

## Design: Berlin · Gelb (old kit, until T31f)
Yellow chrome `#F0D722` with black text; square module badges **L1 H2 T3 D4 M5 F6 S0**; Fira Sans (self-hosted). Module colours: L `#E60012` · H `#0079C2` · T `#00843A` · D `#7354C2` · M `#B0006E` · F `#6D4C2F` · S ink. Dark mode: M and F marks on dark grounds get a 1 px paper outline (colours unchanged; white-text fills unaffected). Only the eleven kit components (LineBullet, NavItem, Status, Band, Button, ConditionChip, LineLever, StationRow, Text, Card, ArtTile). Brand rules C/T/L/K/W/D/B: `docs/specs/brand.md`. Tokens live only in `tokens/berlin.json`; `scripts/build-tokens.mjs` generates `web/src/styles/tokens.css` (never edit it). All copy goes in `web/src/copy/strings.json`. The kit is `web/src/components/kit` (pages import only from it, K1); `/kit` in `npm run dev` shows every state (dev only).

## Session protocol
- **Where:** on the laptop in `~/Development/traqfreq` (jimbo-deploy: the laptop clone is where code is edited and committed). Not in a cloud container. The server checkout `/Volumes/jimbos-sloppydrive/traqfreq` only pulls and runs compose: never commit or push from it (over SMB or on the mini). Push every branch with jimbo-deploy's `scripts/push.sh`, never a bare `git push`: it pushes to GitHub and Forgejo together, checks both match, and cleans up merged branches.
- One session = one 5-hour usage window = one pushed branch (`claude/tN-<slug>`). Read only CLAUDE.md, HANDOFF.md and the one spec you need (`docs/specs/README.md` lists them).
- Stop at the last green commit if the window runs low.
- At the end: tests green, push, update HANDOFF.md and CHANGELOG.md, then update the progress deck (Slides artifact "traqfreq: build phases", https://claude.ai/artifact/4xm8KY4kxsi36oa9gEToMe: `status`, the phase slide, `log`). Then copy the deck into the repo: read its `project/deck.json`, `project/deck.css` and `project/slides/*.html` into `docs/deck/` (same names, without `project/`), run `node scripts/build-deck.mjs`, and commit them with the session's docs. At the end of each phase, check that `docs/deck` matches the artifact.

## Docs (jimbo-explain)
This repo's docs follow jimbo-explain (`docs/explain/`, `jimbo-explain.json`). When a change adds, removes or changes a feature, dependency, integration, roadmap item or key decision, update the matching doc and facts in the same change, and move `synced` to HEAD. Check with the jimbo-explain skill's `scripts/check.mjs`.
