# Roadmap

The phases and sessions are planned in [docs/specs/README.md](../specs/README.md); each phase's spec is in `docs/specs/`.

## Now

- **PU, traqfreq on jimbo-ui, T31b–T31f** ([spec](../specs/t31b-jimbo-ui.md)), before cut-over 2 (Ryan, 2026-12-01): every page rebuilt on jimbo-ui's shadcn components, its kit and its tab-dock shell, keeping the name and the subway theme (the Berlin look, section colours for the lines, square section marks, a yellow top bar); anything jimbo-ui lacks goes to jimbo-ui by PR. Gate: every page test still passes, the feature checklist in light, mid and dark, no jimbo-ui binding break, deployed.
  - T31b done: the spec; local dev on realistic data (`scripts/dev.py`); `jimbo-ui.json`; the foundation beside the old kit; jimbo-ui#11 (section colours, `SectionMark`, Berlin, Fira Sans).
  - T31c done: the shell on jimbo-ui (`AppShell` with the yellow accent bar, pending on jimbo-ui#12; the dock), the map home as `LineMap`, Search, Not found, the D/M/F pages, `/jimbo-ui` (its Style guide replaced `/kit`); old-kit pages checked under Tailwind's preflight; `check.mjs` splits old-kit and jimbo-ui pages.
  - Updated to jimbo-ui 0.18.2 (2026-12-02): jimbo-ui#11 and #12 released, so `SectionMark`, the section colours, `AppShell bar="accent"` and `HeaderTitle onAccent` come from the release; nothing pending.
  - T31d done: SETUP (servers, cut-overs, every gate card) and every LIBRARY page on jimbo-ui; jimbo-ui#13 (`TrackRow`, `KeyValue hint`) open, pending copies meanwhile.
  - T31e done: every HISTORY page on jimbo-ui (overview, heatmap, counted once, years, Wrapped, Top, compare, rows); jimbo-ui#14 (`Heatmap steps`/`keyLabels`, `RankedList` counts) open, pending copies meanwhile; the `--heat-*` tokens gone.
  - T31f done: every TAGS and PLAYLISTS page on jimbo-ui; jimbo-ui#15 (read-only `ConditionGroup`) open, pending copy meanwhile; the old kit, its tokens and its checks removed; PU gates 1–3 pass.
  - Updated to jimbo-ui 0.18.3 (2026-12-02): jimbo-ui#13–#15 released; nothing pending.
  - Deployed on the mini 2026-12-02 (Ryan); gate 4 waits for Ryan's look.
- **P6 cut-overs, one writer at a time, T29–T44** ([spec](../specs/t29-cutovers.md)). Order (Ryan, 2026-11-27): Plex scan and play log, history imports, analyzer, playlists, Fix in Plex, jobs and log, backups. Each: switched off in jimbo-dj, copied once into traqfreq's `library.sqlite` and checked by count, then read and written there; gate a week with jimbo-dj's switch off and nothing missed.
  - T29 done: the spec; `library.sqlite`, the cut-over registry, the reading connection (traqfreq's copy in front of jimbo-dj's database, every reader unchanged), the one-time copy with its count check, rollback, `traqfreq-cutover`, `GET /api/cutovers`. On the fixture; nothing copied live yet.
  - T30 done: the Plex sync and the watcher (jimbo-dj's, vendored; GET only; writing only once `plex` is owned), the `runs` log, the switch-off check and the Cut-overs card on SETUP. On the fixture with a Plex stand-in; nothing copied or switched off live.
  - T31 done: the play log (Last.fm API, Plex history, dedupe, rematch) and MusicBrainz (jimbo-dj's, vendored), the nightly sync and imports, the gate script, and Ryan's deploy steps in HANDOFF. On the fixture with stand-ins; nothing copied or switched off live.
  - T32 done (cut-over 2 begins): Spotify, Apple Music and Last.fm uploads (jimbo-dj's readers, vendored) into `library.sqlite`, and undo and redo per import (each import's listens recorded in traqfreq tables beside jimbo-dj's). API and `traqfreq-cutover upload | undo | redo`; the imports page is T34's. On the fixture.
  - T33 done: ListenBrainz (its free API, an optional token never shown), last in the priority order (a traqfreq extension), counted once with Last.fm, after Last.fm in each sync, with undo per import; `traqfreq-cutover listenbrainz`. On the fixture.
  - T34 done (cut-over 2 built): the imports page on HISTORY and its card on SETUP (uploads, ListenBrainz and Last.fm's API, undo and redo), the listening time zone, the gate (`c2_gate`, each upload checked against its files, ListenBrainz's count against its API). Its gate runs on live data after cut-over 1's deploy.
  - T35 done (cut-over 3 begins): the analysis copy (embeddings checked by rows and `length(vec)` sums per kind), jimbo-dj's queue and analyzer control vendored on its own paths (writing only once owned; every change, nightly window, run and batch of results logged), and cut-over 3's gate (`c3_gate`). On the fixture and the dev data.
  - T36 done (cut-over 3 built): the agent pointed here by one `.env` line and jimbo-dj's install script (unchanged), the analyzer's progress and controls on SETUP (each change with a reason), cut-over 3's gate card, Ryan's live steps in HANDOFF. On the fixture.
  - T37 done (cut-over 4 begins): NaviBeat read (what T38's Navidrome push must keep), `traqfreq-cutover copy playlists` (six tables, `playlist_servers` from jimbo-dj's `in_plex`), saving from the Junction, the three switches per playlist and mix set on PLAYLISTS, each change logged and undone newest first. Nothing pushed yet. On the fixture.
  - T38 done: pushing to Plex (jimbo-dj's `store.sync`, `playlists.push`/`delete`, vendored, over a stand-in that writes only `/playlists`), Jellyfin and Navidrome (in place, NaviBeat's rules) per the switches; each push previewed (found and missing from P3's matches, the server's list now, what goes out) with a digest, logged with the server's list before it and undone; `rollback playlists` undoes every push first. On the fixture with stand-in servers.
  - T39 done (cut-over 4 built): jimbo-dj's six playlist jobs (daily, weekly, dig and this-day mixes, Keep fresh, re-clustering; vendored unchanged) on traqfreq's copy, each saving then pushing through T38's preview and push to the servers whose switch is on, logged and undoable as a run; a thread at jimbo-dj's times until T42; stale clusters taken off through the same push; cut-over 4's gate (`c4_gate`) with its cards on SETUP and PLAYLISTS. On the fixture with stand-in servers.
  - T40 done (cut-over 5 begins): `traqfreq-cutover copy tags` (`tag_edits`, `tag_file_edits`, `file_tags`, the logs made with jimbo-dj's schema when it has none), Fix in Plex for albums' genre fields through jimbo-dj's `tagwrite` (vendored whole) over a client that can write only an album's genre field: previewed with a digest, each album checked and locked, each batch logged with its reason and undone newest first, rollback undoing every batch first; on TAGS' proposals page. On the fixture.
  - T41 done (cut-over 5 built): the files' genre tags through jimbo-dj's `tagwrite` and `filetags` (vendored whole) with a guarded writer, only with `MUSIC_MOUNT_MODE=rw` (compose mounts the music `:ro` by default), previewed per file and checked before writing, undone with Plex; jimbo-dj's `file_tags` read on its own thread at 02:45 until T42; cut-over 5's gate (`c5_gate`, script, cards on SETUP and TAGS); Ryan's live steps in HANDOFF. On the fixture with temporary FLAC files.
  - T42 done (cut-over 6 built, T43 folded in): one scheduler in the process (`scheduler.py`, `TRAQFREQ_SCHEDULER`) and its `jobs` table take over the nightly, playlist-jobs and file_tags threads at jimbo-dj's times (a missed run once), each job on or off with a reason and Run now, the log page (SETUP → Log, from `runs`), `releases`, `journey` and `stats` named for P7, cut-over 6's gate (`c6_gate`, script, card on SETUP).
  - Cut-over 1 live 2026-12-08 (copied, jimbo-dj's sync off, first sync through); C1b the same day: Plex first in the source order, Last.fm history only; C1c: from August 2025 Last.fm only fills gaps. Its gate week ends 2026-12-15.
  - T44 done (cut-over 7 built; P6's code done): the nightly online backup of `library.sqlite` and `traqfreq.sqlite` (`backups.py`, a job of the scheduler, `TRAQFREQ_BACKUP`), checked against the live file, 7 daily and 4 weekly; the jimbo-backup jobs and hook (`deploy/jimbo-backup/`); cut-over 7's gate (`c7_gate`, a card, `scripts/c7_gate.py` restoring last night's backup on the laptop and comparing P1–P5).
- **P5 PLAYLISTS, the Junction preview, T24–T28** ([spec](../specs/t24-playlists.md)): done, gate passed on live data 2026-11-26. With P5, traqfreq shows everything jimbo-dj shows, read-only.

## Next

1. **Cut-over 1's deploy** (Ryan, steps in HANDOFF): `TRAQFREQ_PLEX_*` and `TRAQFREQ_LASTFM_*` in the mini's `.env`, jimbo-dj's sync off, `traqfreq-cutover copy plex`, the first sync, `TRAQFREQ_WATCH=on`, then the gate week (`scripts/c1_gate.py`).
2. **Cut-over 2 on live data** (Ryan, after cut-over 1): each export uploaded once on the imports page, ListenBrainz imported, then a week and `scripts/c2_gate.py`.
3. **Cut-over 3 on live data** (Ryan, after cut-overs 1 and 2; steps in HANDOFF): jimbo-dj's Analyzer stopped, `JIMBODJ_API` in jimbo-dj's `.env` and its install script run, `traqfreq-cutover copy analysis`, the nightly window back on in SETUP, then a week of nights and `scripts/c3_gate.py` with `scripts/p5_gate.py`.
4. **Cut-over 4 on live data** (Ryan, steps in HANDOFF): jimbo-dj's six playlist jobs and push clusters off, no more Push to Plex or playlist changes there, `TRAQFREQ_JELLYFIN_USER` and the Navidrome account in `.env`, `traqfreq-cutover copy playlists`, then a week of jobs, one push undone and redone, and `scripts/c4_gate.py` with `scripts/p5_gate.py`.
5. **Cut-over 5 on live data** (Ryan, steps in HANDOFF): jimbo-dj's `file_tags` job off, no more Fix in Plex there, `MUSIC_DIR_N` in traqfreq's `.env` (and `MUSIC_MOUNT_MODE=rw` only for the files too), `traqfreq-cutover copy tags`, one batch previewed, applied and undone, then a week of reads and `scripts/c5_gate.py`.
6. **Cut-over 6 on live data** (Ryan, steps in HANDOFF, after cut-overs 1, 4 and 5): `JIMBODJ_SCHEDULER=off` in jimbo-dj's `.env` and a restart, then a week and `scripts/c6_gate.py`.
7. **Cut-over 7 on live data** (Ryan, steps in HANDOFF): Back up now once, the two jimbo-backup job files and the hook copied into jimbo-backup's `jobs/`, then a week of nights and `scripts/c7_gate.py` on the laptop.
8. **PX, every number and tag opens its own page, TX1–TX5** ([spec](../specs/px-every-number.md); planned 2026-12-04, read-only, can be built while the cut-overs' live weeks run): a number's page (its value, how it's counted, its rows, over time, what's in its rows, where else it turns up) and a tag's page for genres, styles, moods and spellings (its numbers and related tags, artists, albums, playlists and periods). Gate: every number and tag on every page is a link that resolves, every number equals its rows, every tag has a page. TX1 done (2026-12-08: the number page, HISTORY's five metrics, the crawl with HISTORY's 165 remaining gaps listed); TX2 done (2026-12-09: LIBRARY's nine metrics and a saved playlist's two, facets for tracks and albums, the plays pairs, the crawl over LIBRARY's routes with 201 gaps listed; the Junction's URL trees, reach and Ask are left); TX3 done (2026-12-09: TAGS' six metrics and SETUP's eight, the copy, match, run, compare and rowless kinds, P3's copies per server, the crawl over TAGS' and SETUP's routes with 154 gaps listed); TX4 done (2026-12-09: every tag a page: genres with their related parts, styles, moods and spellings, `TagLink` everywhere, the `tag` filter on listens; the crawl over every TAGS route, 546 gaps listed in all); TX5 done (2026-12-10: the 546 gaps closed, the crawl and `scripts/px_gate.py` as the gate, passed on the dev data); the gate passed on live data on 2026-12-10 (4,565 number pages, 1,219 tag pages). PX is done.

## Later

- **P7:** jimbo-dj's `releases`, `journey` and `stats` jobs move with DISCOVER and the caches they write (named on SETUP since T42).
- **P7 new modules** (~30): DISCOVER, MIXES, FETCH, the language loop.
- **P8** retire jimbo-dj; the other nine design directions ship as skins.

## Ideas

- From PX's spec: a track's own facts (BPM, key, bitrate, label, country) opening the tracks that share them; "sounds like" neighbours of a tag by the analysis vectors (DISCOVER, P7).

- Import Jellyfin and Navidrome plays as listens, under HISTORY's priority rules (needs a rule for overlaps first).
- A separate rule for Last.fm batch scrobbles before any burst check changes a count (T7 found the burst rule would hold about a fifth of plays).

## Decided against

- Rewriting jimbo-dj in place: risks its database and analysis.
- A git dependency on jimbo-dj: its repo is private; vendor instead.
- Album art in P2: it comes from Plex with jimbo-dj's token; traqfreq doesn't call Plex.
- Audio fingerprints to match tracks across servers: they would open the files.
