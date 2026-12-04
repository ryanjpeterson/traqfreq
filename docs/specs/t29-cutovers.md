# T29–T44: Cut-overs, one writer at a time (P6)

**Goal (Ryan):** move the library, the listening history and the analysis into traqfreq, so jimbo-dj can be taken down. P0–P5 built a full traqfreq that only reads: it reads jimbo-dj's SQLite file (`traqfreq.legacy.connect()`, read-only), so stopping jimbo-dj would freeze its data. P6 moves jimbo-dj's writes over one at a time.

**Order (confirmed by Ryan 2026-11-27, T29):**
1. Plex scan and play log
2. History imports
3. Analyzer

After these three, the library, listens and analysis live in traqfreq.

4. Playlists
5. Fix in Plex
6. Jobs and log
7. Backups

**Native services (Ryan, 2026-11-27):** jimbodj-text (the CLAP text server on :4491 that the Ask box uses) and the native analyzer (`jimbodj-analyze` and its launchd agent) stay on the mini as they are. traqfreq takes only the server side of the analyzer: the queue and storing results.

**Every cut-over takes the same steps:**
1. **Build.** traqfreq's writer for the cut-over is deployed. It writes only once the cut-over is owned.
2. **Switch off.** That job is switched off in jimbo-dj. This is Ryan's step at deploy, and it comes before the copy, so no write can fall between them.
3. **Copy once.** The data is copied into traqfreq's own database and checked by count (`traqfreq-cutover copy <name>`).
4. **Read and write the copy.** From the copy on, traqfreq reads its own copy and writes it.
5. **Gate.** A week with jimbo-dj's switch off and nothing missed.

## Rules for every cut-over
- **One writer.** A table has one writer at a time. Until a cut-over is deployed and its jimbo-dj switch is off, jimbo-dj writes that table and traqfreq only reads it. From the copy on, traqfreq writes its own copy, and jimbo-dj must write nothing that traqfreq would miss. The legacy DB stays read-only forever: only `traqfreq.legacy.connect()` opens it, with `mode=ro` and `query_only`.
- **Tables move whole.** jimbo-dj's code writes a table from more than one place. So a cut-over owns whole tables, plus a few `meta` keys by name. It never owns a table's rows split by source.
- **The jimbo-dj schema, unchanged.** traqfreq's copy of a table has jimbo-dj's schema: the `CREATE` statement and its indexes come from jimbo-dj's `sqlite_master` at copy time. So every vendored reader works on the copy as it is. traqfreq's own columns and tables come later, beside jimbo-dj's, never in place of them.
- **Transparent.** Every automatic change is logged with its reason and how to undo it: a copy, a sync, an import, a push, a Fix or a rollback. Every number can show its rows.
- **No paid APIs.** Plex, Jellyfin and Navidrome are local. Last.fm, ListenBrainz and MusicBrainz are free and throttled the way jimbo-dj throttles them.
- **Hands off the music.** Audio files are read-only. Plex metadata changes only through the previewed, undoable genre Fix (cut-over 5).
- **Nothing counts twice.** jimbo-dj's dedupe and priority rules (`history.py`) are vendored unchanged. A play read twice, or from two sources, still counts once.
- **Tests use only the fixture** (`scripts/make_fixture.py`, invented rows), never real data. A live copy runs only at deploy, on the mini, by Ryan's command.

## traqfreq's library database
- **The file:** `TRAQFREQ_DATA_DIR/library.sqlite`, in the container `/data/library.sqlite` (`./data` on the server checkout).
- **Kept apart from `traqfreq.sqlite`.** That file holds caches, snapshots and refresh logs, and all of it can be rebuilt. `library.sqlite` holds data that exists nowhere else once jimbo-dj is off, so it is the file to back up (cut-over 7).
- **Like jimbo-dj's `db.connect`:** WAL, no memory-mapped reads. Never open it over SMB from the laptop: a checkpoint from another host is how jimbo-dj's database broke on 2026-11-10 (`dbheal.py`).
- **Tables:**
  - The owned tables, copied with jimbo-dj's schema.
  - `meta (key, value)`: only the keys a cut-over owns.
  - `cutovers (name, state, copied_at, stamp, counts, note)`: one row per cut-over. `state` is `owned` or `rolled_back`.
  - `cutover_log (id, at, name, action, reason, detail)`: every copy, refused copy and rollback, with its reason.
- **Code:** `src/traqfreq/own.py`.
  - `CUTOVERS` is the registry: each cut-over's tables (required or optional) and `meta` keys.
  - `copy(legacy_db, data_dir, name, reason)` makes the one-time copy and its check.
  - `rollback(data_dir, name, reason)` hands the tables back to jimbo-dj's copy.
  - `status(data_dir)` reports each cut-over's state.
  - `reader(settings)` opens the reading connection.
  - The command is `traqfreq-cutover status | copy <name> | rollback <name> --reason "…"`.

### The reading connection
Every page and API read goes through one connection (`own.reader`). It is jimbo-dj's database, opened read-only by `legacy.connect()`, with `library.sqlite` attached read-only as `own`. For each table an owned cut-over holds, the connection gets a TEMP VIEW with the table's name over `own.<table>`. SQLite looks up an unqualified name in `temp` first, so every reader sees traqfreq's copy without being changed. For the `meta` table, the TEMP VIEW takes traqfreq's keys first and jimbo-dj's for the rest.

- **The connection is still read-only.** `query_only` stays on, and the legacy file is still `mode=ro`.
- **Table checks still work.** `sqlite_master` is still jimbo-dj's, and jimbo-dj keeps its now-frozen copy of every table. So the 45 places that check whether a table exists still find it. `PRAGMA table_info` sees the view's columns, which are the copy's.
- **Before any copy,** the reading connection is exactly the legacy connection. A rolled-back cut-over's tables are not viewed.

### The one-time copy and its count check
`copy` writes only `library.sqlite`. It attaches jimbo-dj's file read-only (`mode=ro`). In one transaction, so jimbo-dj's side is read as one snapshot, it does this:
1. Creates each owned table and its indexes from jimbo-dj's `CREATE` statements.
2. Copies every row (`INSERT … SELECT *`).
3. Copies the owned `meta` keys.
4. Checks the copy:
   - **Per table:** the row counts are equal, and no row differs either way (`EXCEPT` both ways, so 0 and 0).
   - **The numbers jimbo-dj shows** (`legacy.MEASURES`: tracks, albums and artists counted its way, and plays) are equal through the reading connection and on jimbo-dj's side.
   - **Every owned `meta` key** is equal.
5. Records the stamp of what was copied: jimbo-dj's `last_sync`, the highest listen id, each table's count, and the newest `history_imports.at`. Commits.

Any failed check rolls the whole transaction back, so nothing is half-copied. The refusal and its reason go to `cutover_log`. A cut-over already owned is refused, so a second copy can't overwrite traqfreq's own writes. After a rollback, `copy` can run again. The tables put aside by the rollback stay in the file under their own names, for looking at later.

### Switch-off check ("nothing missed")
After the copy, jimbo-dj's copy of an owned table must not change. `GET /api/cutovers` compares jimbo-dj's side now with the stamp taken at copy time: counts, the highest id, `last_sync` and the newest import. Any change means jimbo-dj wrote after the switch-off (a manual Sync, an upload, a job left on). SETUP shows that with the rows that are new on jimbo-dj's side. Those rows are missed, never merged by themselves. The fix is to read them again into traqfreq. Each source can do that: Plex history from the last listen, Last.fm from the last scrobble, an upload again.

### Rollback (each cut-over)
1. **In traqfreq:** `traqfreq-cutover rollback <name> --reason "…"`. The owned tables are renamed `<table>__rolled_back_<unix time>`, the cut-over's `meta` keys go aside the same way, `state` becomes `rolled_back`, and the step is logged. Reads go back to jimbo-dj's copy at once.
2. **In jimbo-dj:** Ryan switches the job back on.
3. **Catching up:** jimbo-dj catches up by itself where its source allows it. Each cut-over below says how far.

What traqfreq wrote in the meantime stays in the put-aside tables and is never lost.

## What jimbo-dj writes today (read at 1d8a7cb, `git show` only)
- **Plex sync** (`library.sync`, `plex.py`, `metadata.py`): every track into `tracks`, upserted, with `removed_at` set on tracks a sync no longer sees. Then `albums` and `artists` (genres, release date, label, MusicBrainz IDs), then the audio streams (bit depth, sample rate, the track's Plex genres and moods). It sets `meta.last_sync` and `meta.server`.
  - **When it runs:** nightly (schedule job `sync`, 02:00), when the watcher sees Plex change (`watcher.py`: every `WATCH_INTERVAL`, default 300 s; off with `JIMBODJ_WATCH=off`), or from Sync in the UI.
  - **After each sync** (`routes/work.py`): `_history_after_sync` imports new Last.fm scrobbles (API) and Plex's play history, in that order. Then the MusicBrainz enricher runs (`musicbrainz.enrich`: `mb_artists`, `mb_releases`, `mb_artist_names`; one request a second; `MUSICBRAINZ=0` turns it off). The enricher also runs when the app starts, if there is anything new.
- **Play log and history** (`history.py`): one table, `listens`, for every source: Last.fm, Plex, Spotify, Apple Music.
  - `_insert` keeps a listen out if it is already there.
  - `dedupe` decides what counts: Last.fm first, then Plex, Spotify, Apple Music, each within its time window.
  - `rematch` fills `listen_matches` and copy-level `rating_key` against the live tracks.
  - Each import is a row in `history_imports`. It bumps `meta.history_version` (and `match_version` when keys are recomputed).
  - Plex history is read from the last Plex listen minus a day. Last.fm's from the last scrobble. Uploads come through Settings (`routes/settings.py`).
- **Analyzer** (`analysis_store.py`, `analyzer_control.py`, `routes/library.py`): the native agent asks `POST /api/analysis/agent` every 20 s whether to run (`--api`, `config.native_api_url()`). The analyzer takes work from the web app and sends results to `POST /api/analysis/results`. The web app, the only writer, stores `analysis`, `features` and `embeddings`. `retagged` records files whose size changed only because a genre tag was written, so they aren't analysed again. Start, stop, the nightly window and the settings live in `meta`.
- **Playlists** (`store.py`, `playlists.py`, `mixes.py`, `clusters.py`, `refresh.py`, `bans.py`):
  - **Tables:** `saved_playlists`, `mixes`, `cluster_runs`, `clusters`, `cluster_members` and `bans`.
  - **Pushes:** only to Plex, only playlists whose title starts with one of its emoji. `in_plex` is its one switch.
  - **Jobs:** `daily_mix`, `weekly_mix`, `dig_mix`, `this_day`, `refresh` and `recluster` build and push.
- **Fix in Plex** (`tagwrite.py`):
  - **What it changes:** an album's genre field in Plex, locked afterwards, and optionally the track files' genre tag (only with `MUSIC_MOUNT_MODE=rw`).
  - **Logs:** before and after go in `tag_edits` and `tag_file_edits` by batch, with undo. Files whose size changed go in `retagged`.
  - **File tags:** the `file_tags` job reads the files' genre tags into `file_tags`. It reads the files and writes only the database.
- **Jobs** (`schedule.py`, `jobs.py`): a scheduler thread in the web process (`JIMBODJ_SCHEDULER=off` stops it). Settings are in `meta.schedule` (each job on or off). Each job's last run is in `meta.schedule_last`. Running jobs are kept in memory only.
  - **The jobs:** sync, daily_mix, weekly_mix, recluster, dig_mix, this_day, refresh, releases, journey, stats and file_tags.
- **Backups:** jimbo-dj has no scheduled backup. It has `GET /api/backup` (an SQLite online backup, on demand), the CLI's dated `.bak-YYYYMMDD` before a migration, and `dbheal.py`, which copies a corrupt database aside and recovers it. jimbo-backup (rsync jobs) covers the music and Immich, not jimbo-dj.
- **Not in P6** (caches and DISCOVER, P7): `mb_artist_pages`, `mb_related`, `setlist_cache`, `journey_events`, the `releases` check and jimbo-dj's `stats` cache. They are written on page views or by jobs whose module comes in P7. Until then they stay jimbo-dj's, and traqfreq reads them as now.

## The cut-overs

### 1. Plex scan and play log: T29–T31
jimbo-dj's `sync` job also imports Plex's plays and Last.fm's scrobbles, and the MusicBrainz lookups follow it. So these move together, with one switch-off. `listens` is one deduplicated table for every source, so it moves whole here. Uploads come in cut-over 2.
- **traqfreq holds** (registry name `plex`):
  - **Tables:** `tracks`, `albums`, `artists`, `listens`, `listen_matches`, `history_imports`, `mb_artists` and `mb_releases`, plus `mb_artist_names` if present.
  - **`meta` keys:** `last_sync`, `server`, `history_version`, `match_version`, `plex_history_version`, `history_tz`, `applemusic_utc` and `watch_fingerprint` (the watcher's, added in T30).
- **One-time copy:** `traqfreq-cutover copy plex`, run on the mini at deploy (T31), right after jimbo-dj's switch-off, with the check above. Live sizes for reference: 54,355 track rows and about 351,000 listens.
- **What traqfreq writes from then on:**
  - **Plex sync:** jimbo-dj's `library.sync`, `plex.track_row`, `metadata.sync_albums_artists` and `sync_streams`, vendored unchanged with a stand-in for its db module. It writes only `library.sqlite` and reads Plex only (GET).
  - **The watcher:** as jimbo-dj has it, but off unless `TRAQFREQ_WATCH=on` (every `TRAQFREQ_WATCH_INTERVAL` s, default 300).
  - **Built in T30** (`src/traqfreq/plexsync.py`, `vendor/plex.py`, `metadata.py`, `library.py`, `watcher.py`): settings `TRAQFREQ_PLEX_URL`, `TRAQFREQ_PLEX_TOKEN` (a secret, in a header, never shown or logged), `TRAQFREQ_PLEX_MUSIC_SECTION`, `TRAQFREQ_PLEX_PATH_MAP`. plexapi's `PlexServer` is a GET-only httpx stand-in; `vendor/db.py`'s `connect` opens only `library.sqlite` and refuses unless `plex` is owned. Before writing, the sync works out every stored track's `local_path` again with the path map and refuses if any differs (set it to jimbo-dj's `PLEX_PATH_MAP`, or `MUSIC_DIR_N=MUSIC_MOUNT/N`). `traqfreq-cutover sync --reason …` runs one by hand. Rows the switch-off check finds are listed on SETUP (the Cut-overs card) by a rule per table: `listens` by id, `history_imports` by `at`, `tracks`, `albums`, `artists` by `seen_at` after the copy's `last_sync`, the MusicBrainz tables by `fetched_at` after the copy; `listen_matches` by count.
  - **Built in T31** (`src/traqfreq/playlog.py`, `nightly.py`, `c1_gate.py`, `vendor/playlog.py`, `vendor/musicbrainz.py`): jimbo-dj's `import_lastfm_api`, `import_plex`, `_insert`, `dedupe`, `rematch`, `_finish_import` and `_bump`, and the enricher's `todo`, `status`, `enrich` and throttle, vendored unchanged (the artist pages and name search stay P7's). Stand-ins: `PlexServer.history` (GET only, plexapi's query), `statcache.forget` (traqfreq's caches key on `history_version`), MusicBrainz's `USER_AGENT` and `enabled` (`TRAQFREQ_MUSICBRAINZ`). Settings `TRAQFREQ_LASTFM_USER`, `TRAQFREQ_LASTFM_API_KEY` (a secret), `TRAQFREQ_NIGHTLY` (`02:00` in TZ, `off`). `plexsync.run_all` is the chain (sync, Last.fm, Plex history, MusicBrainz) for the watcher, the nightly run and `traqfreq-cutover sync`; `traqfreq-cutover history` and `musicbrainz` run a part. Each import's run names its `history_imports` id and the listen ids it added (the undo). A missed night runs once when traqfreq is back. `requests` is a dependency (jimbo-dj's code uses it). The fixture's `mb_releases` gained jimbo-dj's added column `group_mbid`, and its meta `plex_history_version` "2", as jimbo-dj's file has them. The gate: `GET /api/cutovers/gate`, `scripts/c1_gate.py --url`.
  - **After each sync:** the Last.fm API import, then Plex's play history (`history.import_lastfm_api`, `import_plex`, `_insert`, `dedupe`, `rematch` and `_finish_import`, vendored unchanged). Then the MusicBrainz enricher.
  - **Logs:** every run goes in a `runs` table in `library.sqlite`, with its counts (cut-over 6 shows the log). Every import is a `history_imports` row.
  - **Undo:** a sync can't be undone and doesn't need to be, since the next sync reads Plex again. An import is undone by its `history_imports` id (cut-over 2 builds the button).
- **Switched off in jimbo-dj** (Ryan, at deploy):
  - Settings → Schedule: job **Sync the library from Plex** off. This also stops its Last.fm and Plex history imports.
  - `JIMBODJ_WATCH=off` and `MUSICBRAINZ=0` in jimbo-dj's `.env`, then a restart.
  - Don't press Sync or Import history in jimbo-dj any more. The switch-off check catches it if it happens.
- **Switching back:** the job back on, the two env lines removed, a restart. jimbo-dj then catches up by itself: a full Plex sync, Plex plays from its last listen minus a day, Last.fm from its last scrobble, MusicBrainz for what's new.
- **Rollback:** `traqfreq-cutover rollback plex --reason "…"`, then switch back as above.
- **What it costs until cut-overs 3 and 4** (known and accepted): jimbo-dj's own copy of the library freezes. New music isn't analysed (the queue reads jimbo-dj's `tracks`) and isn't in jimbo-dj's mixes until those cut-overs. This is why the analyzer comes third.
- **Gate:** a week with jimbo-dj's switch off and nothing missed.
  - The switch-off check stays clean all week: jimbo-dj's `last_sync`, listens and imports are unchanged.
  - Every track Plex lists is in traqfreq, live.
  - Every Plex play in Plex's history for the week is a listen in traqfreq.
  - Last.fm's own scrobble count for the week equals traqfreq's Last.fm listens.
  - The P1 and P2 numbers move only by what's new.
  - The run log shows a sync and an import every night.
  - `scripts/c1_gate.py --url`, recorded in HANDOFF.
- **Sessions:**
  - **T29:** this spec, `library.sqlite`, the registry, the reading connection, the one-time copy and its count check, rollback and status, all on the fixture.
  - **T30:** the Plex sync and the watcher (vendored; Plex reached through a stand-in in tests), the runs log, and the switch-off check on SETUP (`GET /api/cutovers`).
  - **T31:** the play log (Last.fm API, Plex history, dedupe, rematch) and MusicBrainz. Then the deploy: Ryan runs the copy and switches jimbo-dj off. The gate script.

### 2. History imports: T32–T34
- **traqfreq holds:** nothing new. `listens` and `history_imports` are already traqfreq's after cut-over 1.
- **What traqfreq writes:**
  - Uploads: Spotify's Extended Streaming History, Apple Music's export and Last.fm exports (`import_spotify`, `import_applemusic`, `import_lastfm_files`, vendored unchanged).
  - ListenBrainz: new, its free API, a user token if the listens are private. It gets a place in `PRIORITY` and a window, and is counted once with Last.fm. jimbo-dj never had it.
  - The listening time zone.
  - **Undo per import:** each import's added rows carry its `history_imports` id in a traqfreq column beside jimbo-dj's (`listens_import`). Undo removes exactly those rows, then runs dedupe and rematch again.
- **Switched off in jimbo-dj:** nothing new. Uploads to jimbo-dj stop at cut-over 1 (they'd land in a table traqfreq no longer reads). Any upload between cut-over 1 and T32 waits for traqfreq's upload page, or the switch-off check names it.
- **Rollback:** by import (undo). Rolling back cut-over 1 also hands history back.
- **Gate:** each source imported once on live data, with its counts matching the file or API, and nothing counted twice. Every import is undone and redone once on the fixture. A week with no new rows on jimbo-dj's side.
- **Sessions:**
  - **T32:** uploads and undo per import.
  - **T33:** ListenBrainz.
  - **T34:** the imports page on HISTORY and SETUP, the time zone setting, the gate.
- **Built in T32** (`src/traqfreq/imports.py`, `vendor/uploads.py`): jimbo-dj's `import_spotify`, `import_applemusic`, `import_lastfm_files` and their readers (`spotify_rows`, `lastfm_rows`, `applemusic_kind`, `applemusic_activity_rows`, `applemusic_daily_rows`, `_fill_artists`, `_drop_covered_daily`, `fix_applemusic_utc`), `listen_tz` and `schedule.tz`, vendored unchanged at 1d8a7cb. Files wait in `TRAQFREQ_DATA_DIR/history-inbox/<source>/` (jimbo-dj's names and 512 MB limit) and are deleted once imported (they hold IPs); the import runs through `playlog._import` (library.sqlite only, once `plex` is owned, one at a time, a `runs` row with reason and undo). jimbo-dj's exports folder (`HISTORY_EXPORTS_DIR`) isn't carried over: `traqfreq-cutover upload <source> FILE…` reads files from disk.
  - **The undo record is three traqfreq tables, not a column in `listens`**, so jimbo-dj's schema stays as copied: `listens_import (listen_id, import_id)`, `import_aside (import_id, kind, at, row)` (kind `removed`: what an import took out, i.e. Apple Music's day summary on days Play Activity covers; kind `listen`: an undone import's listens) and `import_state (import_id, state, at, reason)`. An import's listens are the ids above the highest before it (one writer). T31's imports are filled in from their runs (`backfill`).
  - **Undo** sets exactly that import's listens aside, puts back what it took out, then dedupe and rematch. **Redo** puts them back (under the old id when free, else a new one; a listen another import brought in the meantime is skipped and counted), takes out the day summary again, dedupe and rematch. The `history_imports` row stays as jimbo-dj wrote it; `import_state` says undone or redone (T34's page shows it). Refused: imports jimbo-dj made before the copy (no record of their listens), imports that added nothing, and an import whose listens a later import took out (undo that one first). Undoing an older import doesn't bring back plays a later import skipped because the older one had them: uploading the file again does.
  - `GET /api/imports`, `PUT`/`DELETE /api/imports/files/{source}[/{name}]`, `POST /api/imports/{source}`, `POST /api/imports/{id}/undo`, `…/redo` (body `{"reason": …}`; 409 refused, 422 failed); `traqfreq-cutover upload | imports | undo | redo`. On the fixture, every source is imported, undone and redone with `listens`, `listen_matches` and `history_imports` back exactly (`tests/test_imports.py`).
- **Built in T33** (`src/traqfreq/listenbrainz.py`, `sources.py`): traqfreq's own code, not vendored. `GET https://api.listenbrainz.org/1/user/<user>/listens` (`count` 1000), paged back with `max_ts` (from just after each page's oldest second) until a page reaches the newest ListenBrainz listen there is (`min_ts` checked on our side, since the API's own `min_ts` pages forward from the oldest); at most one request a second, 429 and `X-RateLimit-Remaining: 0` wait `X-RateLimit-Reset-In`. Settings `TRAQFREQ_LISTENBRAINZ_USER`, `TRAQFREQ_LISTENBRAINZ_TOKEN` (optional; `Authorization: Token` header only, never shown, returned or logged). Rows through the vendored `_insert`/`_finish_import` (source `listenbrainz`, no `ms_played`, `uri` the recording MBID).
  - **Its place: last** (`sources.PRIORITY`, `DEDUPE_SECONDS`, `SOURCES`: the vendored constants plus ListenBrainz, never an edit of them), window 300 s like Last.fm's. It scrobbles the same plays as Last.fm, which stays first, so a play both have counts once, as Last.fm's; Plex, Spotify and Apple Music know more (the track, the length played) and win too. Last with 300 s is how jimbo-dj's unchanged `dedupe` already treats a source it doesn't know, so the vendored code counts it this way as it is (`test_priority_extension`).
  - Through `playlog._import` (job `listenbrainz_import`, in `imports.IMPORT_JOBS`), so it's refused before the copy and gets T32's undo and redo. It joins the chain (`playlog.after_sync`) right after Last.fm when its user is set, so each sync and the nightly run read it. `traqfreq-cutover listenbrainz --reason …`. SETUP's Cut-overs card shows its user and the token as Set. On the fixture: counted once with Last.fm, undo and redo exact (`tests/test_listenbrainz.py`).
- **Built in T34** (`web/src/pages/HistoryImports.tsx`, `c2_gate.py`): the imports page on HISTORY (`/history/imports`) and an Imports card on SETUP, jimbo-ui only (file-drop, select-field, toast added to `jimbo-ui.json`; nothing pending). One reason field goes with every change; per upload source the inbox (put, import, clear), ListenBrainz and Last.fm's API, every import with its state, undo and redo, why not; 409 and 422 shown in the server's words.
  - **ListenBrainz and Last.fm's API are sources of the same route:** `POST /api/imports/listenbrainz` and `POST /api/imports/lastfm_api` (`imports.run`; `lastfm` stays the export upload), through playlog's functions.
  - **The listening time zone:** jimbo-dj's `set_listen_tz` vendored unchanged; `imports.set_timezone` writes meta `history_tz` in `library.sqlite` (a `plex` key, so only once it's owned), with a reason, logged in `runs` (job `listen_tz`, before and after, the undo naming the old zone); refused for an unknown or the same zone. `PUT /api/imports/timezone`, `traqfreq-cutover timezone <zone|default>`.
  - **Counts matching the file:** files are deleted once imported, so each upload is checked against them inside its import (`imports.file_check`): every row jimbo-dj's reader reads is a listen by `_insert`'s rule, or too early, or Apple Music's day summary taken out, and the file's rows equal the import's. Kept in the run's counts.
  - **The gate** (`GET /api/imports/gate`, `scripts/c2_gate.py`): a week (plex owned, switch-off clean, the first upload or ListenBrainz import 7 days old); each upload source's newest upload with its file check and its recorded listens equal to what it added; ListenBrainz's `listen-count` (less its listens from the last import on) equal to traqfreq's; no two plays from different sources within jimbo-dj's window for the pair; undo and redo proven on the fixture in CI (`tests/test_c2_gate.py` undoes and redoes every source with the library back exactly).

### 3. Analyzer: T35–T36
- **traqfreq holds** (registry name `analysis`):
  - **Tables:** `analysis`, `features`, `embeddings` (about 600 MB, almost all of the file) and `retagged`.
  - **`meta`:** the analyzer's settings and window keys.
- **One-time copy:** `traqfreq-cutover copy analysis`, with the count check. Embeddings are compared by count and by the sum of `length(vec)` per kind, not by `EXCEPT` on the blobs.
- **What traqfreq writes:**
  - The server side of jimbo-dj's analyzer, vendored unchanged: the queue (`_NEEDS_WORK` against traqfreq's `tracks`) and `POST /api/analysis/agent`, `/results`, `/heartbeat`, `/start` and `/stop`.
  - Results are stored with `analysis_store`.
  - The nightly window and the settings.
- **Switched off in jimbo-dj:** the native agent is pointed at traqfreq. Its launchd job gets `--api http://localhost:4492` (the same install script, with the URL). jimbo-dj's Analyzer stays stopped. The analyzer binary and its models stay where they are (Ryan, 2026-11-27).
- **Switching back:** reinstall the agent with jimbo-dj's URL. jimbo-dj re-analyses what it hasn't seen.
- **Rollback:** `rollback analysis`, then switching back.
- **Gate:**
  - A week of nightly runs into traqfreq, and every track new since cut-over 1 analysed.
  - The Analysis numbers (done, errors, version) equal what jimbo-dj showed at the copy plus the new tracks.
  - Radio, the Ask box and flow order unchanged on the P5 trees (the P5 gate still passes against the copy).
- **Sessions:**
  - **T35:** copy, queue, endpoints (and the gate, built early).
  - **T36:** the agent pointed at traqfreq, progress on SETUP.
- **Built in T35** (`src/traqfreq/analysis.py`, `c3_gate.py`; `own.CUTOVERS["analysis"]`):
  - **The registry:** tables `analysis`, `features`, `embeddings`, `retagged`; meta `analyzer_settings`, `analyzer_command`, `analyzer_agent`, `analyzer_nightly`, `analyzer_last_start`, `analyzer_last_run`, `analysis_pause`. `requires=("plex",)`: the copy is refused until `plex` is owned (the queue reads traqfreq's `tracks`).
  - **The copy's check:** `embeddings` by `EXCEPT` both ways on every column but `vec`, then per `kind` the rows and `SUM(length(vec))` on both sides (`own._blob_check`, the cut-over's `blobs`); the other three tables by `EXCEPT` as before. The cut-over's own numbers (`measures`) on both sides and through the reading connection: analysed (status ok), errors, versions (`version:count`), features, tracks with embeddings. The stamp adds `last_analyzed_at`; the switch-off check names new `analysis` rows (`analyzed_at`) and `retagged` rows (`at`), the rest by count. On the dev data (2,036 analysed tracks, four kinds) the copy takes 0.3 s.
  - **Vendored unchanged at 1d8a7cb:** `analysis_store.py` and `analyzer_control.py` and `pause.py` whole, `live.progress`; the stand-in config gains `host_dir` (empty: the install command names jimbo-dj's checkout until T36).
  - **The endpoints** (the same paths, bodies and replies as jimbo-dj's, so the agent and analyzer work unchanged): `GET /api/analysis/todo`, `POST /api/analysis/results`, `/heartbeat`, `/agent`, `/start`, `/stop`; `GET`/`PUT /api/analysis/pause`, `GET /api/analysis/control`, `PUT /api/analysis/settings`, `GET /api/analysis/status`, `GET /api/analysis/log`. Every write goes to `library.sqlite` through `vendor/db.connect`, only once `analysis` is owned: before that 409 with the reason (the people's calls logged as refused, the agent's 20-second polls not). A bad request is 400, as in jimbo-dj; a batch of results is stored all or none.
  - **Transparent:** Start, Stop, settings and pause need a reason and are `runs` rows with how to undo them (settings: the values before; Start says when it ended a pause). Each nightly window the agent's poll looks at is a run (`analysis_nightly`: started for N tracks, or nothing to analyse), and each run the agent reports as ended (`analysis_run`: exit, headline, what it stored). Each batch of results is an `analysis_log` row (traqfreq's table) naming each track, its status and version, and what it had before. A result replaces the track's older analysis, as in jimbo-dj: the way back is to analyse again or `rollback analysis`.
  - **The gate** (`GET /api/analysis/gate`, `scripts/c3_gate.py --url`): 1. a week: `analysis` owned, its switch-off check clean, the copy 7 days old; 2. nights: each of the last 7 nights (TZ) has an `analysis_nightly` run, and a run started there ended with exit 0 (or there was nothing to analyse); 3. new tracks: every live track jimbo-dj's frozen `tracks` doesn't have is out of `_NEEDS_WORK` at the current version (analysed or an error the analyzer reported); 4. numbers: at the copy and now, every `analysis` row differing from jimbo-dj's frozen copy is named by a logged batch, none gone; 5. the P5 trees: `scripts/p5_gate.py` (needs jimbo-dj; not checked here). 409 before the copy.
- **Built in T36** (`web/src/pages/Analyzer.tsx`, `web/src/app/analyzer.ts`; `analysis.point_agent`):
  - **Pointing the agent (corrects "Switched off" above):** jimbo-dj's `scripts/install-analyzer.sh` at 1d8a7cb (read with `git show`, unchanged) takes no URL: it builds the venv, (re)starts the text server and runs `install-schedule.sh`, which writes the launchd job with `jimbodj-analyzer-agent` alone. The agent and the `jimbodj-analyze` it starts (with the settings' arguments, never `--api`) both take the URL from `config.native_api_url()`: `JIMBODJ_API` (environment, then jimbo-dj's `.env`), else `http://localhost:${JIMBODJ_PORT:-4490}`. Nothing else reads it. So: `JIMBODJ_API=http://localhost:4492` in jimbo-dj's `.env`, then the install script again (it boots the agent out and in). Switching back: the line out, the script again. A `--api` in the plist alone would send the polls here and the results to jimbo-dj.
  - **`GET /api/analysis/control`** adds `point_agent` (`env`, `url` from `TRAQFREQ_PORT`, the `line`, the way `back`, the agent's `log`).
  - **SETUP's Analyzer card** (jimbo-ui only: `JobTile`, `KeyValue`, `TextField`, `SelectField`, `SwitchRow`, `CodeBlock`, `toast`; `jimbo-ui.json` adds job-tile, switch-row, code-block): progress from `/status`'s `progress` (done = analysed + errors at the current version, of all live tracks; not running, the count leads the note) and, while the agent runs, the heartbeat's speed, time left, workers and computer; the agent (online within 75 s), the nightly window and its next start, the pause, the last run (`meaning`, `headline`). One reason field for Start, Stop, Pause (hours, or until resumed), Resume and Save (only the settings that changed, workers checked 1–64 or blank for automatic); a refusal shows the server's words inline and in a toast. The `JIMBODJ_API` line and the install command (`<your jimbo-dj checkout>`: traqfreq has no host path for it) with Copy. The newest batches from `/log`. Reads again every 20 s, keeping the last answer while it reads. Before the copy: jimbo-dj's numbers, "jimbo-dj is its server", the controls off.
  - **Cut-over 3's gate card** beside the others on SETUP: the five checks with what each found (days since the copy and anything moved, each night, new tracks analysed and waiting, the numbers at the copy and now with changed/explained/gone, the P5 note); "waits for cut-over 3's copy" on 409.

### 4. Playlists: T37–T39
- **traqfreq holds** (registry name `playlists`):
  - **Tables:** `saved_playlists`, `mixes`, `cluster_runs`, `clusters`, `cluster_members` and `bans`.
  - **traqfreq's own table** `playlist_servers (playlist_id, server, on, pushed_at, server_key, error)`, beside them.
- **What traqfreq writes:**
  - **Saving:** from the Junction.
  - **Three switches per playlist and mix** (Ryan, 2026-11-24): Plex, Jellyfin and Navidrome, each on its own.
  - **Pushes:** a playlist goes to each server whose switch is on and comes off a server whose switch goes off.
    - Only playlists traqfreq made (jimbo-dj's emoji rule), never a playlist someone else made.
    - Each push is previewed (tracks found and missing on that server, from P3's matches), logged and undoable: the server's list before the push is kept.
  - **Jobs:** the daily, weekly, dig and this-day mixes, Keep fresh and re-clustering.
  - **NaviBeat first** (T37): read what NaviBeat takes from Navidrome's playlists before the Navidrome push is built (below, "NaviBeat").
- **Switched off in jimbo-dj:** Settings → Schedule: `daily_mix`, `weekly_mix`, `dig_mix`, `this_day`, `refresh` and `recluster` off, and "push clusters" off. Don't use Push to Plex in jimbo-dj, and (T37) don't make, rename or delete a playlist or change Never in mixes there either: every one of those writes the tables traqfreq now owns. Its emoji playlists in Plex are taken over as they are, by `plex_key`, with nothing deleted.
- **Switching back:** those jobs back on. jimbo-dj pushes its stored lists again.
- **Rollback:** `rollback playlists`, and every push undone from the log.
- **Gate:**
  - The P5 gate still passes on traqfreq's copy.
  - A week of mixes and Keep fresh on all three servers per the switches, and nothing pushed that a switch didn't name.
  - Every push in the log with its undo, and one undone and redone on live data.
- **Sessions:**
  - **T37:** NaviBeat, the copy, saving, the switches stored.
  - **T38:** pushing to Plex, Jellyfin and Navidrome, with preview, log and undo.
  - **T39:** the scheduled mixes, Keep fresh, re-clustering, the gate.
- **NaviBeat (read in T37,** its App Store page and navibeat.app, version 1.5.12 of November 2026**):** a paid third-party Navidrome client for iPhone, iPad, Mac, Apple TV and Apple Watch. It speaks the OpenSubsonic API (Navidrome 0.50 or later), so it sees exactly the playlists Navidrome serves to the account it signs in with (`getPlaylists`, `getPlaylist`); it has no channel of its own to traqfreq. What it does with them:
  - Lists, plays, queues and mixes them; sorts by name, recently created or recently changed; shows playlist folders and an owner menu when several accounts share playlists; renames and deletes only playlists the signed-in account owns, and adds songs to them ("Add to Playlist", bulk add, a smart-playlist snapshot written as a real server playlist).
  - Keeps playlists offline on the iPhone and the Watch. A downloaded playlist picks up songs added on the server, keeps the server's order, and shows Downloaded only when every song is on the device.
  - Refuses an edit when the server left missing songs out of the list, so no song is lost.
  - Its own smart playlists are rules kept in the app (iCloud Keychain), not Navidrome's.
  - **What T38's Navidrome push must do so it doesn't surprise NaviBeat:**
    1. **Change a playlist in place, never delete and make it again.** Keep its Navidrome id in `playlist_servers.server_key` and replace its songs with `updatePlaylist` (or `createPlaylist` with `playlistId`). A new id would orphan NaviBeat's downloads, pins and Home rows; with the same id its offline copy follows the server.
    2. **Push only songs Navidrome has** (P3's matches, the preview's "found"), so the list Navidrome returns has every entry it counts; a missing song is named in the preview and the log, never sent.
    3. **Push as Ryan's own account**, so the lists show up in NaviBeat as his and it can play and download them. It can also edit them; the next push would replace such an edit, so the preview shows the server's list as it is now (kept for the undo) and names what a push takes out.
    4. **Mark them as traqfreq's** the way jimbo-dj does in Plex: the emoji title, plus the playlist's comment (Navidrome's `comment`) saying it is made by traqfreq. Only those are ever changed or taken off; a playlist made in NaviBeat is never touched.
    5. **Order is the saved order** (jimbo-dj's flow order); NaviBeat keeps it.
- **Built in T37** (`own.CUTOVERS["playlists"]`, `src/traqfreq/playlist_writes.py`, `web/src/pages/PlaylistWrites.tsx`):
  - **The copy:** `traqfreq-cutover copy playlists --reason …` (after `plex`). `saved_playlists` is required; `mixes`, `cluster_runs`, `clusters`, `cluster_members` and `bans` are copied when jimbo-dj has made them. Meta `cluster_run`, `bans_version`, `store_adopted`, `cover_style`; the per-playlist `poster:<key>` digests stay behind (they only spare re-uploading a cover: T38's call). Checked like the others (rows and `EXCEPT` both ways) plus the playlists' own numbers: saved, in Plex, stale, stored tracks.
  - **`playlist_servers`** (`playlist_id, server, "on", pushed_at, server_key, error, set_at, set_by`; `on` quoted, it's an SQL keyword) is made in the copy's transaction (`Cutover.after_copy`) with one Plex row per saved playlist from jimbo-dj's `in_plex`, `plex_key`, `pushed_at` and `plex_error` (`set_by` jimbo-dj), checked against jimbo-dj's side. A server without a row is off. It is read through the reading connection like the owned tables and put aside by `rollback playlists` with them (`Cutover.own_tables`). A mix is a saved playlist of kind `mix`, so it has the three switches too.
  - **The switch-off check** names new `saved_playlists` rows by `updated_at`, `mixes`, `cluster_runs` and `bans` by `created_at`; the mark `last_playlist_at` (the newest `updated_at` or `pushed_at`) catches a jimbo-dj push that changes nothing else.
  - **Writes, only once `playlists` is owned (else 409 with the reason, logged in `runs`):** `POST /api/junction/save` (jimbo-dj's `POST /api/make` for a rules spec: the tree at the asked length picked by `rules.build` with Never in mixes left out, i.e. what the Junction previews; title `playlists.named("explore", name)`; written by jimbo-dj's `store.save`, vendored unchanged with `set_in_plex`, `full_title`, `named`; the same name again replaces it and keeps its switches); `PUT /api/playlists/{ref}/servers/{server}` (`{on, reason}`; Plex's switch also sets `in_plex` with jimbo-dj's `set_in_plex`); `GET /api/playlists/log`, `GET /api/playlists/{ref}/log`, `POST /api/playlists/log/{id}/undo`. Each save and switch change is a `playlist_log` row (a traqfreq table) with its reason and the playlist or switch before and after, and a `runs` row. Undo goes newest first per playlist: refused while a newer change stands, or once undone; a new playlist's undo takes it out with its switches. Nothing is pushed: every answer says so.
  - **PLAYLISTS:** after the copy a playlist's page shows the three switches as `SwitchRow`s under one reason field, then its changes with Undo; before it, the switches stay read-only. The Junction has "Save as a playlist" (name, tracks 5–200 or the tree's own, reason) and says it is refused before the copy.
  - **Not in T37:** saving from other pages (History, More like this, setlists), Keep fresh's setting, Never in mixes changes (bans are copied and read, but nothing writes them until a later session: don't change them in jimbo-dj after the copy either), rename and delete.
- **Built in T38** (`src/traqfreq/playlist_push.py`, `push_clients.py`, `web/src/pages/PlaylistWrites.tsx`):
  - **Preview** (`GET /api/playlists/{ref}/servers/{server}/preview`, GET requests to the server only): from the switch, push (on) or remove (off and on the server) or nothing; the tracks found there in the saved order (Plex: live rating keys; Jellyfin and Navidrome: P3's matched items, a shared file once) and the missing ones with P3's reason; the server's list now; what goes out and comes in; a digest. A playlist on the server that isn't traqfreq's, a server not set up or not answering is named (`read_error`) and gives no digest.
  - **Push** (`POST …/push`, `{digest, reason}`): only once `playlists` is owned (409), refused unless the plan still has the preview's digest. **Plex:** jimbo-dj's `store.sync` (and so `playlists.push`/`delete`), vendored unchanged with `NotOurs`, `legacy_title`, `is_cluster`, `_check`, `owned`, over `push_clients.PlexPlaylistServer`, a stand-in for plexapi that writes only under `/playlists`; jimbo-dj's playlists are found by title (its rule) and by `plex_key`, replaced in place (same ratingKey), nothing deleted; a playlist renamed out of the emoji rule or away from its title is left alone. **Jellyfin:** the playlists of `TRAQFREQ_JELLYFIN_USER` (now required for pushing), made with `POST /Playlists`, replaced with `POST /Playlists/{id}` (10.9+), taken off with `DELETE /Items/{id}` only for an id among the user's playlists; only the id traqfreq keeps is changed. **Navidrome:** NaviBeat's five rules: `updatePlaylist` in place (every old entry out, the found songs in, one request), only found songs, as `TRAQFREQ_NAVIDROME_USER`, marked by the emoji title and the comment "Made by traqfreq." (an owner, title and comment check before any change), the saved order. A switch turned off takes the playlist off (Navidrome `deletePlaylist`; switching it back on makes a new id, which the preview's "makes it" says).
  - **Log and undo:** each push is a `playlist_log` row (`action` push, `server`) with the server's list before and after (and the switch row; Plex also jimbo-dj's `plex_key`, `pushed_at`, `plex_error`), and a `runs` row (`playlist_push`); `playlist_servers` gets `pushed_at`, `server_key` and `error` (a failed push keeps its error, 502, nothing logged to undo). Undo (`POST /api/playlists/log/{id}/undo`) puts the before list back in place, makes it again if the push took it off, takes it off if the push made it; refused while a newer push to that server stands or once the server reads otherwise than the push left it. A switch change can't be undone while a push after it stands.
  - **Rollback:** `traqfreq-cutover rollback playlists` first undoes every standing push, newest first (`playlist_push.undo_all`); if one can't be undone nothing is rolled back (the others stay undone), unless `--leave-pushes`.
  - **Covers:** none uploaded. Plex keeps a playlist's poster when its list is replaced in place, so jimbo-dj's covers stay on the playlists taken over; new ones get Plex's own. The `poster:<key>` digests stay behind (they belong to jimbo-dj's images): a later cover writer uploads each cover once.
  - **Waiting** (`GET /api/playlists/pushes/due`): switches on and never pushed, saved since the last push, or failed; off with a `server_key` still kept. Read from `library.sqlite` only; T39's jobs push from it.
  - **Not in T38:** the scheduled mixes, Keep fresh, re-clustering and the gate (T39); pushes are made one at a time from a playlist's page.
- **Built in T39** (`src/traqfreq/playlist_jobs.py`, `c4_gate.py`, `scripts/c4_gate.py`, `web/src/pages/PlaylistJobs.tsx`; jimbo-dj's `mixes`, `make`, `refresh`, `clusters`, `schedule`, `discover.recent_keys`, `history.last_of`/`band_share`/`lost_love`, `store.mark_stale` and the full vector `Index`, vendored unchanged at 1d8a7cb beside two labelled stand-ins: `jimbodj_vectors.get` builds the index without jimbo-dj's cache, `stats.this_day` returns only the library part):
  - **Six jobs** (`daily_mix`, `weekly_mix`, `dig_mix`, `this_day`, `refresh`, `recluster`), only once `playlists` is owned (else refused and logged), each with a reason, as jimbo-dj runs them on traqfreq's copy: library.sqlite is the main database and jimbo-dj's is attached read-only (`legacy.attach`) with TEMP VIEWs for the tables traqfreq doesn't own (plays, tracks, vectors…). Each save goes through jimbo-dj's `store.save` and is a `playlist_log` save row; the mixes keep jimbo-dj's `default_in_plex` (a new mix in Plex turns its Plex switch on, logged). Then **the push**: every switch on for what the job saved, and every `playlist_push.due` row for it, previewed and pushed with that preview's digest and the reason "Scheduled: <job> (at its time)" or "<job> job: <reason>"; a server that isn't set up waits (counted), one that refuses is named in the run (`push_failures`) and the run isn't ok. Each run is a `runs` row (`playlist_job_<job>`) with its playlist log ids and its undo.
  - **Undo a run** (`POST /api/playlists/jobs/runs/{id}/undo`, `traqfreq-cutover job-undo <id> --reason`): its playlist log entries undone newest first (pushes, switches, saves), then its `mixes` rows out, Keep fresh's `refreshed` marks back, and a re-cluster's previous run back in use (`clusters.use_run`; runs older than the last three that `clusters.run` keeps can't come back). Stops, named, at an entry a newer change stands on.
  - **Keep fresh:** jimbo-dj's `refresh.due`/`rebuild` per playlist. Rules, filter→rules, period, all-time, week, on-this-day and listening playlists are rebuilt; Radio, journey phases, New releases and the unfiltered library refuse (they need jimbo-dj's live parts), each named in `refresh_failures`, and the run isn't ok.
  - **Re-clustering:** skipped below 95% analysed, as in jimbo-dj; `clusters.run` (UMAP + HDBSCAN, the `cluster` extra in the image), a collapsed run kept out (the current clusters stay). Each cluster playlist saved as jimbo-dj saves it. **Stale clusters go through the same push:** `store.mark_stale` (logged), their switches turned off (logged), and the push takes them off each server. jimbo-dj's deletion of unknown cluster playlists in Plex is dropped: only playlists traqfreq made, by `server_key`, are ever taken off. "Push clusters" (jimbo-dj's `turn_on`) isn't carried over: the switches decide.
  - **Schedule (until T42):** a thread beside the nightly one (`playlist_jobs.start`), at jimbo-dj's times in TZ, moved by its `SCHEDULE_*` variables; every 30 s it runs what's due since the last scheduled run (or since the later of the process start and the copy, so the copy doesn't set them all off at once). A missed run runs once. `TRAQFREQ_PLAYLIST_JOBS=off` stops it; `traqfreq-cutover job <name> --reason [--force]` runs one by hand. T42's scheduler takes these jobs over.
  - **The switch undo** now compares only the switch's own fields (`on`, `set_at`, `set_by`), so a push and its undo don't block undoing the switch change before it; the push fields stay as the server has them. A Plex switch's undo also puts back the playlist's `updated_at` (jimbo-dj's `set_in_plex` stamps it), kept in the switch's log entry as `playlist_updated_at`.
  - **Gate** (`GET /api/playlists/gate`, 409 before the copy; `python scripts/c4_gate.py --url …`): (1) switch-off clean and a week since the copy; (2) the daily mix, this day and Keep fresh ended well on each of the last 7 days (TZ), the weekly mix, dig and re-cluster within the week; (3) Plex, Jellyfin and Navidrome each with a mix switched on and a job push on each of the 7 days; (4) every push went the way its switch said at that moment; (5) every push keeps its undo, and one was undone and pushed again; (6) the P5 gate (not checked here). Cards on SETUP and PLAYLISTS: the jobs (when, next, last run) and the gate.
  - **Not in T39:** saving from other pages, rename and delete, Never in mixes changes, covers, PX.

### 5. Fix in Plex: T40–T41
- **traqfreq holds** (registry name `tags`): `tag_edits`, `tag_file_edits` and `file_tags`. `retagged` is already traqfreq's, from cut-over 3.
- **What traqfreq writes:**
  - **Album genres:** the audit's fixes to album genre fields in Plex (`tagwrite.plan`, `apply` and `undo`, vendored unchanged).
    - Only an album's genre field, only from the page, previewed first.
    - Each album is checked to still have the tags the preview saw.
    - The field is locked after the change, and the batch is logged with undo.
  - **The files' genre tags:** only with the music mount read-write (`MUSIC_MOUNT_MODE=rw`), the one exception to audio files being read-only, as in jimbo-dj. traqfreq's compose keeps the music mount `:ro` unless Ryan changes it.
  - **The `file_tags` read:** reads the files, writes only the database.
- **Switched off in jimbo-dj:** the `file_tags` job off. Don't use Fix in Plex in jimbo-dj any more.
- **Switching back:** the job back on. Undo any traqfreq batch first if jimbo-dj should own them.
- **Rollback:** every batch undone, then `rollback tags`.
- **Gate:**
  - One live batch previewed, applied and undone, and Plex the same afterwards.
  - The P4 gate still passes.
  - A week of `file_tags` runs, with no rows new on jimbo-dj's side.
- **Sessions:**
  - **T40:** the copy, plan, apply and undo for Plex.
  - **T41:** files too, the file tags job, the gate.

- **Built in T40** (`own.CUTOVERS["tags"]`, `src/traqfreq/tagfix.py`, `push_clients.PlexAlbumGenres`, `web/src/pages/TagsFix.tsx`; jimbo-dj's `tagwrite.py` vendored whole and unchanged at 1d8a7cb, one import line apart):
  - **The copy:** `traqfreq-cutover copy tags --reason …` (after `plex`: a Fix also writes `albums.genres`). `tag_edits`, `tag_file_edits` and `file_tags` are all optional (jimbo-dj makes each only once used) and checked like the others (rows and `EXCEPT` both ways). When jimbo-dj has neither batch log, `Cutover.after_copy` makes both with its `tagwrite.SCHEMA`, one statement at a time inside the copy's transaction. No meta keys. **The switch-off check** names new `tag_edits` and `tag_file_edits` rows by `applied_at` and `file_tags` rows by `read_at`; the mark `last_tag_edit_at` (newest `applied_at` or `undone_at`) catches an undo made in jimbo-dj.
  - **Plan** (`GET /api/tags/fix/plan?kinds=…&albums=…`, read-only): `tagwrite.plan` on the audit through the reading connection (only `FIXABLE` kinds; 400 for another), plus a digest of its albums with their genres before and after, whether it's owned and Plex set up (`TRAQFREQ_PLEX_TOKEN`), and at most 500 albums a batch.
  - **Apply** (`POST /api/tags/fix/apply`, `{kinds, albums?, digest, reason}`): only once `tags` is owned (409, logged in `runs`), with a reason, and only while the plan still has the digest. Then `tagwrite.apply` on `library.sqlite` with `files=False` and a file reader and writer that refuse: each album read from Plex again and skipped when its genres aren't the preview's ("sync, then look again"), removals then additions with the field locked, `albums.genres` set to Plex's result, `tag_edits` rows by batch. The batch also goes in traqfreq's `tag_log` (reason, kinds, digest, counts, its `runs` row, job `tag_fix`).
  - **The Plex writer** (`push_clients.PlexAlbumGenres`): a stand-in for the plexapi album tagwrite uses (`fetchItem`, `genres`, `isLocked`, `addGenre`, `removeGenre`, `editTags`, `reload`), sending what plexapi sends. GETs to read; the one write is `PUT /library/sections/{id}/all`, refused unless `type=9`, the `id` is an album it read as an album, and every other field is `genre[n].tag.tag`, `genre[].tag.tag-` or `genre.locked`. `fetchItem` refuses anything that isn't an album; `editTags` refuses any tag but `genre`.
  - **Undo** (`POST /api/tags/fix/batches/{batch}/undo`, `{reason}`): jimbo-dj's `tagwrite.undo` (what the batch added out, what it took out back, the lock as it was; other changes made in Plex since stay), refused once undone, while a newer standing batch has one of its albums (newest first per album), or when the batch changed files too (a jimbo-dj batch with "the files too": T41). Logged in `tag_log` (`undoes` the apply) and `runs` (`tag_fix_undo`). jimbo-dj's own batches from before the copy can be undone here too.
  - **Batches** (`GET /api/tags/fix/batches`): `tagwrite.batches`, each with who applied it (traqfreq with its reason, or jimbo-dj), its log, how many albums still stand and its undo.
  - **Rollback:** `traqfreq-cutover rollback tags` first undoes every batch traqfreq applied that still stands, newest first (`tagfix.undo_all`); if one can't be undone nothing is rolled back (the others stay undone), unless `--leave-batches`.
  - **Caches:** jimbo-dj's `tagwrite.stamp` looks in jimbo-dj's `sqlite_master` only, so the tags caches also key on `tag_edits` as the reading connection sees it (`tags.fixes_stamp`: newest change and the row counts), and the audit shows a batch at once.
  - **TAGS:** on the proposals page, Fix in Plex (jimbo-ui only: `SwitchRow`, `TextField`, `Button`, `toast`, blocks): the kinds as switches (jimbo-dj's default, broad), Preview (each album's genres before → after and its changes), Apply to n albums with the reason, the batches with Undo. Before the copy it says Fix in Plex is still jimbo-dj's, links there, and Apply waits.
  - **Not in T40:** the files' genre tags (`MUSIC_MOUNT_MODE=rw`), the `file_tags` job and the gate (T41).

- **Built in T41** (`src/traqfreq/file_tags.py`, `c5_gate.py`, `scripts/c5_gate.py`, `tagfix.py` with the files, `web/src/pages/TagFiles.tsx`; jimbo-dj's `filetags.py` vendored whole and unchanged at 1d8a7cb):
  - **The music, mounted as in jimbo-dj:** compose mounts `MUSIC_DIR_1` (…`_4`, jimbo-dj's names) at `/music/N` with `${MUSIC_MOUNT_MODE:-ro}`, so the tracks' `local_path` (jimbo-dj's) are the same files. Unset, an empty folder (`./data/no-music`). `MUSIC_MOUNT_MODE` is also passed in (`Settings.music_mount_mode`, `ro` unless `rw`).
  - **The files too** (`files` on the plan and apply): the preview lists, per album, each live track file with a local path whose genres the batch changes, as the last `file_tags` read saw them and after (jimbo-dj's `file_after`), and files never read or unreadable (`before` null); the digest covers them. Apply with the files is refused (409, logged in `runs`) unless `MUSIC_MOUNT_MODE=rw` and the `analysis` cut-over is owned (so a retag lands in `retagged` and isn't analysed again), every file was read, and each file, read again just before, still holds what the preview saw (named; "read the files again, then preview again"). Without the files, Plex is fixed as in T40 and no file is opened.
  - **The guarded writer:** jimbo-dj's `tagwrite.apply` and `undo` run with `filetags.read_genres` and a writer that calls `filetags.write_genres` (the genre tag only, every other tag and the audio kept) only with the mount `rw`, only for a path the preview named and only with exactly the genres it named (an undo: the before logged in `tag_file_edits`). Anything else raises before the file is opened. `filetags.remember` updates `file_tags`.
  - **Undo** now covers files: refused while a batch with standing files meets a read-only mount (nothing undone); jimbo-dj's undo puts each file back unless it changed since. Each undo reads Plex (each album's genres and lock) and the files again and records whether they match the batch's before (`counts.same`, the albums or files that differ), in `tag_log` and `runs`. jimbo-dj's batches with files from before the copy can be undone here with `rw`. `undo_all` (rollback) includes batches with only files left standing.
  - **The `file_tags` read** (`file_tags.run`): jimbo-dj's `filetags.scan` on `library.sqlite` (only new or changed files by size and date; rows for tracks gone are dropped), only once `tags` is owned (else refused, logged), under the same lock as Fix in Plex. Refused when the music isn't mounted where the tracks' paths say (none of up to 50 files spread over the library exists), because jimbo-dj's scan would turn every row into "missing". Each run in `runs` (job `file_tags`, its counts, "nothing to undo"). **When it runs until T42 (decided here):** a thread of its own, like T39's, at jimbo-dj's time (`SCHEDULE_FILE_TAGS`, 02:45 in TZ, after the 02:00 sync), checked every 30 s, a missed run once; `TRAQFREQ_FILE_TAGS=off` stops it; `traqfreq-cutover file-tags --reason` and `POST /api/tags/files/run` run one now. `GET /api/tags/files` gives its state.
  - **Gate** (`GET /api/tags/gate`, `scripts/c5_gate.py`, cards on SETUP and TAGS' proposals page): (1) `tags` owned, its switch-off check clean (no new `tag_edits`, `tag_file_edits` or `file_tags` rows on jimbo-dj's side, no undo there) and 7 days since the copy; (2) a `file_tags` run ended well on each of the last 7 days; (3) a traqfreq batch applied from a preview (its digest) and undone, with `counts.same` (Plex and its files as before); (4) the P4 gate (`tags_gate.compare`, as `/api/tags/compare`), run for the answer.
  - **Rollback:** `traqfreq-cutover rollback tags` undoes every batch first, Plex and files; with a file batch standing and the mount read-only it is refused (or `--leave-batches`).
  - **Not in T41:** jimbo-dj's scheduler and the `jobs` table (T42 takes over the nightly, playlist-jobs and file_tags threads).

### 6. Jobs and log: T42–T43
- **traqfreq holds:** `jobs` (each job's settings) and `runs` (every run: when, how long, ok or not, its note and counts, and what it changed with its undo), in `library.sqlite`. Started in T30 for the sync.
- **What traqfreq writes:** one scheduler in the one process (one writer), the jobs taken over so far, Run now, each job on or off. A job that was due while traqfreq was down runs once when it's back, as in jimbo-dj.
  - **The log page:** every automatic change with its reason and undo, on SETUP.
  - **What's left from jimbo-dj's list** (`releases`, `journey`, `stats`): each is either taken over here or named for P7.
- **Switched off in jimbo-dj:** `JIMBODJ_SCHEDULER=off`, then a restart. By then every job is off one by one anyway.
- **Switching back:** remove the line.
- **Gate:** a week with jimbo-dj's scheduler off, every job's runs in traqfreq's log, and none missed.
- **Sessions:**
  - **T42:** the scheduler and its tables.
  - **T43:** the log page and the leftover jobs.

- **Built in T42** (T43 folded in; `src/traqfreq/scheduler.py`, `c6_gate.py`, `scripts/c6_gate.py`, `web/src/pages/Jobs.tsx`):
  - **One scheduler** (`scheduler.start`, a thread `traqfreq-scheduler`; `TRAQFREQ_SCHEDULER=off` stops it, on by default from the environment): every 30 s it looks at each job in jimbo-dj's order and runs the due ones one at a time; Run now and the scheduled runs share one lock (409 "… is running" for a Run now meanwhile). The three stand-in threads (`nightly`, `playlist_jobs`, `file_tags`) are gone; their jobs' own code (`plexsync.run_all`, `playlist_jobs.run`, `file_tags.run`) is what runs, logging its run in `runs` as before, with the same reasons ("Nightly (02:00)", "Scheduled: {label} ({when})"), so the gates of cut-overs 1, 4 and 5 read the same rows.
  - **The jobs taken over:** `sync` (at `TRAQFREQ_NIGHTLY`, needs `plex`), `daily_mix`, `weekly_mix`, `recluster`, `dig_mix`, `this_day`, `refresh` (jimbo-dj's `SCHEDULE_*` times, need `playlists`), `file_tags` (`SCHEDULE_FILE_TAGS`, needs `tags`). A job is due only once its cut-over is owned; before that the scheduler doesn't even try and writes nothing.
  - **The `jobs` table** (`library.sqlite`, `own.SCHEMA`, `TRAQFREQ_TABLES`): `id`, `enabled` (1 by default: a job without a row is on, as in jimbo-dj), `set_at`, `reason`, `last_at` (the last scheduled start, written just before the run). **A missed run runs once:** the next time after `last_at` (else the newest scheduled run in `runs`, as before T42, else the later of the process start and the copy). `TRAQFREQ_NIGHTLY=off`, `TRAQFREQ_PLAYLIST_JOBS=off` and `TRAQFREQ_FILE_TAGS=off` still turn a group off; the switch can't override them.
  - **On or off and Run now** (`POST /api/jobs/{job}` `{enabled, reason}`, `POST /api/jobs/{job}/run` `{reason}`, `traqfreq-cutover schedule | schedule-switch <job> on|off | schedule-run <job> --reason …`): each switch is a `runs` row (`job_switch`: the job, on or off, what it was, how to switch it back). Run now runs in the background with the reason given (the job itself still refuses before its copy, logged); 400 for a P7 job, 404 for an unknown one. `GET /api/jobs`: the scheduler, each job (time, cut-over, switch, next, last run, running), the P7 jobs and jimbo-dj's scheduler as its `meta.schedule`/`schedule_last` show it (read-only).
  - **What's left of jimbo-dj's list, named for P7:** `releases` (MusicBrainz new releases into jimbo-dj's releases tables, which DISCOVER reads), `journey` (`journey_events`), `stats` (jimbo-dj's `stats` cache). Each writes a table traqfreq doesn't own. With `JIMBODJ_SCHEDULER=off` jimbo-dj's new-releases check stops until P7; journey and stats are rebuilt by jimbo-dj when it starts, and its data no longer changes once the cut-overs are done.
  - **The log page** (SETUP → Log, `/setup/log`; `GET /api/runs?limit&offset&job&failed`): every `runs` row newest first, 50 a page, with its job, when, how long, done or not, note, reason and undo; one job's (with each job's count) or only the ones not done. Undo is made where the change was (a playlist's page, the imports page, Fix in Plex's batches); each run's undo says where.
  - **SETUP** (jimbo-ui only: `TextField`, `Switch`, `Button`, `toast`, `SelectField`, `SwitchRow`, `Pager`, blocks): "Scheduled jobs": a reason field, each job with its time, next and last run, a switch and Run now (both wait for a reason); the P7 jobs; jimbo-dj's scheduler (its newest job); onward to the log. Cut-over 6's gate card.
  - **Gate** (`GET /api/jobs/gate`, `scripts/c6_gate.py`): (1) no job of jimbo-dj's ran in the last 7 days (its `meta.schedule_last`, read-only); (2) `plex`, `playlists` and `tags` owned; (3) each job switched on: its cut-over copied at least 7 days ago, and every time it was due in the week (up to an hour ago) a run that ended well, started from a minute before that time up to the next (a job switched off is named, not counted); (4) every run of the week has its undo text, and every one that ended well its reason.
  - **Switching back:** remove `JIMBODJ_SCHEDULER=off` from jimbo-dj's `.env` and restart it; switch traqfreq's jobs off (SETUP) or `TRAQFREQ_SCHEDULER=off`, so one writer runs each job.

### 7. Backups: T44
- **What traqfreq writes:** a nightly SQLite online backup of `library.sqlite` (and `traqfreq.sqlite`) into `TRAQFREQ_DATA_DIR/backups/`. It keeps 7 daily and 4 weekly. A restore check opens each backup and runs `PRAGMA integrity_check` and the count check against the live file. A jimbo-backup job copies that folder to the internal and external backup drives (a hook, as Immich's job has).
- **Switched off in jimbo-dj:** nothing; it never had scheduled backups. jimbo-dj's last database is kept as a final backup when P8 retires it.
- **Gate:** a restore of last night's backup on the laptop, the P1 to P5 gate numbers equal on it, and a week of backups in the log.

- **Built in T44** (`src/traqfreq/backups.py`, `c7_gate.py`, `scripts/c7_gate.py`, `deploy/jimbo-backup/`, `web/src/pages/Backups.tsx`):
  - **The backup:** SQLite's online backup of `library.sqlite` (needed: refused before it exists) and `traqfreq.sqlite` (optional) into `backups/<day>/` (the day in TZ), each a closed file in rollback-journal mode, and `manifest.json` (bytes, sha256, every table's rows, the check). Each file is copied inside one read transaction on the live file, whose row counts are read in that same transaction. Made in `.partial-<day>`; put in place (replacing that day's earlier one) only once it checked; one that didn't is kept aside as `.failed-<day>` and nothing is replaced or removed.
  - **The restore check:** each copy opened read-only, `PRAGMA integrity_check` "ok", every table's rows equal to the live file's. `check` repeats it on a kept backup against its manifest, with the sha256; `restore` restores a backup folder only into a folder with no database in it, then checks.
  - **Kept:** the newest 7 (daily), then the newest of each calendar week among the older ones for 4 weeks (weekly). The run that made the new one removes the rest and names them.
  - **A job of the scheduler:** `backup` (`TRAQFREQ_BACKUP`, 01:30 in TZ by default, `off` for none), traqfreq's own (no jimbo-dj job, no cut-over: `scheduler.OWN`, after jimbo-dj's jobs; `scheduler.MOVED` is jimbo-dj's, which cut-over 6's gate counts). Due once `library.sqlite` exists; Run now and the switch as for every job. Each run in `runs` (job `backup`): its note, each file's totals, what was kept and removed, "Nothing to undo". `latest.json` (the newest run's day, time, ok, note) for jimbo-backup.
  - **The jimbo-backup hook** (`deploy/jimbo-backup/`, copied into jimbo-backup's `jobs/` by Ryan; jimbo-backup unchanged): two jobs copy traqfreq's `data/backups` (never the live files) to the internal and external (removable) backup drives; their `before_sync` (`traqfreq-hook.inc`, not a `.sh` so not read as a job) marks the run failed with the reason when `latest.json` is missing, says the last backup didn't check, or is older than 26 h. As jimbo-backup's rule says, the folder is still copied.
  - **API:** `GET /api/backups` (kept backups, why kept, each file's check, the newest run and laptop restore, the job), `GET /api/backups/{day}/check`, `GET /api/backups/{day}/{file}` (only `library.sqlite`, `traqfreq.sqlite` or `manifest.json` of a kept backup), `POST /api/backups/restores` (a laptop restore's record, a `backup_restore` run), `GET /api/backups/gate`. **Command:** `traqfreq-cutover backup --reason … | backups | backup-check <day> | backup-restore <folder> <empty folder>`.
  - **Gate** (`c7_gate.check`): (1) a week of backups: the job on, its first backup at least 7 days ago, every night it was due in the week (up to an hour ago) a run that ended well; (2) kept as planned: a backup made since it was last due, every kept one checked, nothing past 7 daily and 4 weekly; (3) last night's backup checks again (sha256, integrity, counts); (4) a `backup_restore` run this week that ended well: the newest backup at the time, its restore check ok, the P1–P5 numbers equal. **The script** (on the laptop): downloads last night's backup over Tailscale into `data/restore/<day>/`, restores it, gets jimbo-dj's database through its own `GET /api/backup` (or `--legacy`), runs a traqfreq on the copy on 127.0.0.1 with every writer and outside call off, asks both sides for P1–P5 (`/api/history/compare`, `/api/library/compare`, `/api/servers/compare`, `/api/tags/compare`, `/api/playlists/compare`) and compares their numbers (`c7_gate.summary`: every true/false and whole number to three levels, times and stamps left out), then records the restore and prints the gate.
  - **SETUP** (jimbo-ui only): "Backups" (the time and what's kept, the last run, Back up now with a reason, each kept backup with its check, the newest restore, where jimbo-backup takes them) and cut-over 7's gate card; the backup is the ninth line of "Scheduled jobs".
  - **Switching back:** `TRAQFREQ_BACKUP=off` and the two job files removed from jimbo-backup.

## After P6
jimbo-dj writes nothing. Every jimbo-dj table traqfreq reads is either its own copy or a P7 cache. P8's gate (jimbo-dj off for a week) then only stops a container that nobody reads any more. Detaching the legacy file entirely, so traqfreq runs with no `TRAQFREQ_LEGACY_DB`, is P8's last step.
