# Features

## Summary

Read-only views of jimbo-dj's data on jimbo-ui in its Berlin look, each number with its rule and its rows, and a gate page per module comparing traqfreq with what jimbo-dj stored. 37 features in 6 areas. On jimbo-ui since PU (T31b–T31f; every page from T31f).

## Features

### Shell and SETUP

| Feature | What it does | Where | Status |
|-|-|-|-|
| Read-only legacy DB | Opens jimbo-dj's SQLite with `mode=ro` and `query_only` | `src/traqfreq/legacy.py` | stable |
| Nav | jimbo-ui's `AppShell` with the yellow (accent) top bar and the dock: LIBRARY, up to two modules, Map, SETUP; a ☰ for every line when more are on; off modules leave no trace (T31c) | `web/src/App.tsx`, `web/src/app/nav.ts` | changed |
| Map home | The modules as a line map (`LineMap`: section marks, tracks in the section colours, off lines dashed), a screen-reader summary and a list view; on jimbo-ui from T31c | `web/src/pages/MapHome.tsx`, `web/src/components/LineMap.tsx` | changed |
| SETUP | Last scan, history imports, modules switched on (`TRAQFREQ_MODULES`), counts as jimbo-dj counts them, the cut-overs, the analyzer (T36), every gate card; on jimbo-ui from T31d | `/setup`, `web/src/pages/Setup.tsx`, `web/src/pages/gates.tsx` | changed |
| Search | Search page placeholder | `/search` | beta |
| jimbo-ui config | Looks, colours, type, backdrop, brand, the Style guide (every jimbo-ui component, and traqfreq's line marks, line map and module heads) and About; the look saved app-wide on traqfreq's server; replaced the old `/kit` board (T31c) | `/jimbo-ui`, `web/src/pages/JimboConfig.tsx`, `src/traqfreq/brand.py` | new |
| Local dev on realistic data | jimbo-dj's online backup over Tailscale, sampled into `data/dev/`, a read-only run on :4492 or with Vite | `scripts/dev.py` | new |
| jimbo-ui foundation | jimbo-ui 0.18.3, the only UI kit from T31f (the old Berlin kit removed); the Berlin look (Fira Sans, self-hosted) and the lines as section colours (`BRAND.sections`); `check.mjs` J | `jimbo-ui.json`, `web/src/components/ui`, `web/src/lib` | beta |

### HISTORY (module H, switched on by `TRAQFREQ_MODULES`)

| Feature | What it does | Where | Status |
|-|-|-|-|
| Overview | Plays, hours, matched %, year heatmap, top artists, sources; every HISTORY page on jimbo-ui from T31e (the kit's `Heatmap` with the server's levels, `RankedList`, `BarChart`, `TrackRow`, `Pager`) | `/history`, `src/traqfreq/history.py` | stable |
| Listens | The plays behind any number, filtered by source, year, status | `/history/listens` | stable |
| Counted once | Duplicates and held bursts with their reasons; read-only bot checks | `/history/counted`, `src/traqfreq/counted.py` | stable |
| Years and On this day | A Wrapped-style recap of any year, month, week or day against the one before (number ones and top twenties as cover cards and artist photos, stats with their change, the period by month, day or hour), every year, this day in earlier years, highlights | `/history/years` | stable |
| Wrapped | A year, month or day: totals, sources, tops, by hour and weekday | `/history/wrapped` | stable |
| Top | Artists, songs, albums for all time, 30 days, 12 months, a year or month, by plays or minutes | `/history/top`, `src/traqfreq/periods.py` | stable |
| P1 gate | Every stored overview and Wrapped field next to traqfreq's; `scripts/p1_gate.py` | `/history/compare` | stable |

### LIBRARY (always on)

| Feature | What it does | Where | Status |
|-|-|-|-|
| Library numbers | Tracks, albums, artists, hours, size, codecs, containers, bitrate, analysis, paths; every LIBRARY page on jimbo-ui from T31d (`StatTile`s, `TrackRow`, `Pager`) | `/library`, `src/traqfreq/library.py` | changed |
| Plays from every source | Played tracks and plays by `plays_of` beside jimbo-dj's Plex-only numbers | `/library` | stable |
| Track rows | 50 a page behind every number, with key and BPM where analysed | `/library/tracks` | stable |
| Albums and artists | Lists by plays, added, name or year | `/library/albums`, `/library/artists` | stable |
| Album, artist, track pages | Tracks, plays, copies of each song, listens by source and year | `/library/album/<key>`, `/artist/<key>`, `/track/<key>`, `src/traqfreq/entities.py` | stable |
| Listens behind a page | The counted plays behind an album's, artist's or track's numbers | `/library/plays` | stable |
| P2 gate | `library.stats` and `library.charts` next to jimbo-dj's, every bar opening its tracks; `scripts/p2_gate.py` | `/library/compare`, `src/traqfreq/library_gate.py` | stable |

### SERVERS (P3, on SETUP)

| Feature | What it does | Where | Status |
|-|-|-|-|
| Server status | Plex through jimbo-dj's DB; Jellyfin and Navidrome set up or not (secrets never shown) | `GET /api/servers`, `src/traqfreq/servers.py` | new |
| Track identity | Plex's music folders, each copy's file key, loose key, song and match key, and its issues | `GET /api/servers/identity`, `src/traqfreq/identity.py` | new |
| Identity rows | The copies behind each count: by issue, song, file | `GET /api/servers/copies` | new |
| Server snapshots | Jellyfin `/Items` and Navidrome `search3` answers in one item shape, stored per server with when read and the server's stamp (read by each server's reader, T17 and T18, with the server's name, version and whose plays) | `src/traqfreq/snapshots.py`, `snapshots` table | new |
| Matches | Each Plex copy matched to one Jellyfin item and one Navidrome song (file, MusicBrainz ID, tags; one to one), Jellyfin to Navidrome, every miss with its reason; one copy's rows by `rating_key` | `GET /api/servers/matches`, `src/traqfreq/matching.py` | new |
| Snapshot refresh | Read a set-up server whole with GET requests only (timeouts, paging, no retries, the server's own error shown, secrets never shown), store its snapshot in traqfreq's database, one at a time, each refresh logged with its counts; Jellyfin's reader (T17: System/Info, folders, paged `/Items`, one user's play counts), Navidrome's (T18: ping, folders, scan status, albums, `search3`; a read a scan tore is not stored; `TRAQFREQ_NAVIDROME_ROOTS`) | `POST /api/servers/{server}/refresh`, `GET /api/servers/{server}/refreshes`, `src/traqfreq/reading.py`, `refreshes` table | new |
| SERVERS page | The three servers with status and snapshot age, Plex's identity counts, each pair's matches by tier and by reason (lists with bars and a summary), a song's three IDs; a refresh per server with the last refresh and its log; every count opens its rows | `/setup/servers`, `/setup/servers/copies`, `/setup/servers/matches`, `web/src/pages/Servers.tsx` | new |
| P3 gate | One to one per server, reasons that add up, a spot check asking each server by ID (file, duration within 2 s); `scripts/p3_gate.py`; the gate card on SETUP | `GET /api/servers/compare`, `src/traqfreq/servers_gate.py`, `web/src/pages/ServersGate.tsx` | new |
| On servers | On a track's page: its Jellyfin item and Navidrome song with the tier, and each server's own play count, labelled and never added | `/library/track/<key>` | new |

### TAGS (module T, switched on by `TRAQFREQ_MODULES`; P4, read-only)

| Feature | What it does | Where | Status |
|-|-|-|-|
| The ladder | Every genre tag in use on its rungs, broad to specific, any depth, shared parents: jimbo-dj's tag rules (vendored) name each tag and its broad tag, the rungs between come from the tags' names under the same broad tag; tags with no broad tag listed apart | `/tags`, `GET /api/tags/ladder`, `src/traqfreq/tags.py` | new |
| Same as jimbo-dj's families | Each broad tag's albums under it, carrying it, missing it and its children, next to jimbo-dj's rules run here and its stored `library.tags`; every ladder ends at jimbo-dj's broad tag | `/tags` | new |
| Tag rows | The albums carrying a tag, under it or missing it, and the artists carrying it, each saying why; the tags behind each summary number | `/tags/albums`, `/tags/artists`, `/tags/list`, `GET /api/tags/albums`, `GET /api/tags/artists` | new |
| A track by source | A track's tags from each source (its own and its file's genres, its album's and artist's Plex genres, MusicBrainz votes, the analyzer's styles with their scores, kept or not by jimbo-dj's strict test), each on its rung; its tags by jimbo-dj's per-track rule; linked from LIBRARY's track page | `/tags/track/<key>`, `GET /api/tags/track/{key}` | new |
| An album, track by track | Its tracks with their tags, the ones that differ from the album marked (and listed on their own), and the tags its tracks and files carry that speak for it (half its tracks); linked from LIBRARY's album page | `/tags/album/<key>`, `GET /api/tags/album/{key}` | new |
| The proposals inbox | Every album's proposed tag change from jimbo-dj's audit, grouped by kind of issue, by fix and by suggested genre (jimbo-dj's `fixes()` and `suggestions()`), each count opening its albums before and after Fix in Plex's preview (vendored); traqfreq's own ladder proposals and rule questions, labelled. The inbox itself applies nothing; Fix in Plex on top of it (T40) applies the fixes once cut-over 5 is copied, and links to jimbo-dj's until then | `/tags/proposals`, `/tags/proposals/albums`, `GET /api/tags/proposals`, `GET /api/tags/proposals/albums`, `src/traqfreq/proposals.py` | new |
| The audit, same as jimbo-dj's stored run | Gate check 3: every tag's numbers, the album issue counts, the top fixes and suggestions against jimbo-dj's stored `library.tags` (a differing row passes only when stale) | `/tags/proposals`, `GET /api/tags/proposals` | new |
| A page per tag | A tag's ladders up to its broad tag (every path), its children, the rule that gives its broad tag, its spellings and the rules that made them; its albums, artists, tracks (jimbo-dj's per-track rule) and plays (HISTORY's counted plays of those tracks, jimbo-dj's Top genres rule), its sound (albums by the analyzer's styles; what its plays sounded like, jimbo-dj's `sound_of`), and its movements; every number opening its rows | `/tags/tag/<key>`, `/tags/tracks`, `GET /api/tags/tag/{key}`, `GET /api/tags/tracks`, `src/traqfreq/tagpages.py` | new |
| The genre map | The whole ladder drawn as lines like the map home, one per broad tag, its tags as stations on their rungs (a shared tag on both branches), with a visually hidden summary | `/tags/map`, `GET /api/tags/map` | new |
| Movements | Named sets of tags across broad tags (Blackgaze with Shoegaze, post-punk, industrial, emo, doom and drone), read from `movements.json`; shown on the map and each tag's page; they change no ladder and no count | `src/traqfreq/movements.json` | new |
| P4 gate | Checks 1–3 (ladders, per-track tags, the audit) in one answer; `scripts/p4_gate.py`; the gate card on TAGS and SETUP | `GET /api/tags/compare`, `src/traqfreq/tags_gate.py`, `web/src/pages/TagsGenre.tsx` | new |
| Track by track, same as jimbo-dj | Gate check 2: every live track's tags against jimbo-dj's `_genre_tags` and its kept styles against `genres.Styles` (both vendored, run here), the tracks that differ with both answers | `/tags`, `GET /api/tags/tracks/check` | new |

### PLAYLISTS (under LIBRARY; P5, read-only)

| Feature | What it does | Where | Status |
|-|-|-|-|
| Pushing (T38) | From cut-over 4's copy, each playlist and mix goes to each server whose switch is on and comes off one whose switch went off, only playlists traqfreq made (jimbo-dj's emoji rule; on Navidrome also Ryan's account and the comment "Made by traqfreq."). Preview first: the tracks found there and the missing ones with P3's reason, the server's list now, what the push takes out and adds; the push takes the preview's digest. Plex through jimbo-dj's `store.sync` (vendored), jimbo-dj's playlists taken over in place by title and `plex_key`; Jellyfin and Navidrome changed in place (same id). Each push in the playlist's changes with the server's list before it and an Undo; `pushed_at`, `server_key` and `error` kept per switch; `rollback playlists` undoes every push first | `/library/playlists/<slug>` (Push to each server), `GET /api/playlists/{ref}/servers/{server}/preview`, `POST …/push`, `GET /api/playlists/pushes/due`, `src/traqfreq/playlist_push.py`, `push_clients.py` | new |
| Playlist jobs (T39) | From cut-over 4's copy, jimbo-dj's six playlist jobs run here (daily, weekly, dig and this-day mixes, Keep fresh, re-clustering; its code vendored), at its times in TZ until T42, or by hand with a reason. Each saves through jimbo-dj's `store.save`, then previews and pushes what it saved to every server whose switch is on; stale clusters are switched off and taken off the same way. Each run logged with its saves, switches and pushes and undone as a whole. Cut-over 4's gate: a week of jobs on all three servers, every push as its switch said and undoable, one undone and redone | SETUP and `/library/playlists` (cards), `GET /api/playlists/jobs`, `POST /api/playlists/jobs/{job}`, `POST /api/playlists/jobs/runs/{id}/undo`, `GET /api/playlists/gate`, `traqfreq-cutover job | job-undo | jobs`, `src/traqfreq/playlist_jobs.py`, `c4_gate.py` | new |
| Fix in Plex (T40) | From cut-over 5's copy, the audit's fixes applied to albums' genre fields in Plex (jimbo-dj's `tagwrite`, vendored): pick the kinds, preview each album before and after, apply with a reason; each album checked in Plex first and locked after; the batches with Undo, newest first per album. Only an album's genre field, never a file (T41) | `/tags/proposals`, `GET /api/tags/fix/plan`, `POST /api/tags/fix/apply`, `GET /api/tags/fix/batches`, `src/traqfreq/tagfix.py`, `web/src/pages/TagsFix.tsx` | new |
| Saved playlists | Every playlist jimbo-dj saved, by kind, with how many have lines, are on in Plex and are stale | `/library/playlists`, `GET /api/playlists`, `src/traqfreq/playlists.py` | new |
| Three switches | Each playlist's (and mix's) Plex, Jellyfin and Navidrome switches: read-only before cut-over 4 (Plex is jimbo-dj's, with its last push and error); from its copy (T37) traqfreq's own (`playlist_servers`), each set on the playlist's page with a reason, logged and undoable (`PUT /api/playlists/{ref}/servers/{server}`), and pushed from there (T38, below). Each says how many stored tracks have a copy on that server (P3's matches), naming the missing ones and why | `/library/playlists/<slug>`, `/library/playlists/copies`, `GET /api/playlists/{ref}/copies` | new |
| Lines | A tree's lines with their AND, OR and NOT conditions (nested groups too), each line's, group's and condition's count of live tracks by jimbo-dj's vendored rules, each opening its rows; any tree in jimbo-dj's URL form | `/library/playlists/<slug>`, `/library/playlists/rows`, `GET /api/playlists/{ref}`, `GET /api/playlists/lines` | new |
| The Junction | What a tree picks now, by jimbo-dj's vendored picking (shares, cap per artist, line order, shuffle, Never in mixes): each line's count, share, got, available and banned, the total, every picked track in jimbo-dj's flow order (vendored `flow.order`), each saying why it is there (its line's conditions as true or false chips, and its transition from the track before: Camelot steps and tempo gap); the drawing with its list view and read-only levers; any tree in jimbo-dj's URL form | `/library/junction?b=…`, `GET /api/junction`, `GET /api/junction/rows`, `src/traqfreq/junction.py` | new |
| The Ask box | A few words to lines for the Junction: typed `facet:value` parts as they are; the other words by sound (jimbo-dj's CLAP text server, jimbodj-text, against every analysed track's CLAP vector; the nearest tracks' styles become the line); and, only when a local Ollama is set, the words read into the library's own styles, moods and decades (anything else dropped and named). Each line with its counts, opening in the Junction; the nearest tracks open their rows | `/library/junction`, `/library/junction/ask`, `GET /api/junction/ask`, `GET /api/junction/ask/rows`, `src/traqfreq/ask.py` | new |
| The P5 gate | "Same tracks as jimbo-dj": ten trees (the saved ones with a tree, then `p5_trees.json`), lines and tracks in order against jimbo-dj's preview, and the saved list against its `GET /api/saved`. The card on LIBRARY and SETUP shows traqfreq's side (each tree's numbers opening their rows, the kinds of condition they use); `scripts/p5_gate.py` asks jimbo-dj | `GET /api/playlists/compare`, `scripts/p5_gate.py`, `src/traqfreq/playlists_gate.py`, `src/traqfreq/playlists_compare.py` | new |
| Rooted to roaming | New in traqfreq, a preview outside the gate: each line following the tag of a style condition it needs, with a read-only slider of four stops (rooted: the tag alone; ladder: the tags under it; movement: the tags of each movement naming one; roaming: their neighbours on the genre map, broad tags left out), each stop's count, what it adds and the tags it takes in, every count opening its rows. The Junction's numbers don't move | `/library/junction?b=…`, `/library/junction/reach`, `GET /api/junction/reach`, `GET /api/junction/reach/rows`, `src/traqfreq/reach.py` | new |

### Cut-overs (P6)
- `traqfreq-cutover status | copy <name> | rollback <name> --reason "…"` (T29): the one-time copy of a cut-over's jimbo-dj tables into `library.sqlite`, checked by count and row by row before it commits; rollback puts them aside and reads go back to jimbo-dj's copy. Every step logged with its reason. `GET /api/cutovers` shows each cut-over's state, check and stamp. Registered so far: `plex` (Plex scan and play log).
- The Plex sync and the watcher (T30): jimbo-dj's `library.sync`, `plex.py`, `metadata.py` and `watcher.py` vendored unchanged, writing `library.sqlite` only once `plex` is owned, Plex read with GET only. It refuses before the copy, without its settings, or when `TRAQFREQ_PLEX_PATH_MAP` wouldn't give jimbo-dj's local paths. Every run in `runs` with when, how long, ok or not, counts, note, reason and undo. `traqfreq-cutover sync --reason …`; the watcher with `TRAQFREQ_WATCH=on`.
- The play log and MusicBrainz (T31): after each sync, new Last.fm scrobbles, then Plex's plays (jimbo-dj's imports, dedupe and rematch, vendored), each play counted once; then MusicBrainz lookups. Each import in `runs` with its `history_imports` id and the listen ids it added. `traqfreq-cutover history | musicbrainz --reason …`.
- History uploads and undo per import (T32): Spotify's Extended Streaming History, Apple Music's Play Activity (or Play History Daily Tracks) and Last.fm exports, read by jimbo-dj's code (vendored) into `library.sqlite`; files wait in the inbox and are deleted once in. Each import records the listens it added, so undo sets exactly those aside (and puts back what it took out), then dedupes and rematches; redo puts them back. jimbo-dj's own imports from before the copy can't be undone exactly and say so. `GET /api/imports`, `PUT /api/imports/files/{source}/{name}`, `POST /api/imports/{source}`, `POST /api/imports/{id}/undo|redo`; `traqfreq-cutover upload | imports | undo | redo`.
- ListenBrainz (T33): new listens from its free API after Last.fm in each sync and the nightly run (an optional token for private listens, never shown), counted once with Last.fm, each import with its undo. `traqfreq-cutover listenbrainz --reason …`; SETUP shows the user and the token as Set.
- The imports page (T34): `/history/imports` and SETUP's Imports card: uploads to the inbox and their import, ListenBrainz and Last.fm's API on request, every import with undo and redo, a reason with every change, refusals in the server's words; the listening time zone (meta `history_tz`, logged with how to set it back); cut-over 2's gate (`GET /api/imports/gate`, `scripts/c2_gate.py`).
- The analyzer's server side (T35): the analysis cut-over (`traqfreq-cutover copy analysis`, after `plex`; embeddings checked by rows and `length(vec)` sums per kind), jimbo-dj's queue, results store, agent poll, Start, Stop, pause, settings and nightly window (vendored) on jimbo-dj's paths (`/api/analysis/todo|results|heartbeat|agent|start|stop|pause|settings|control|status|log`), writing only once owned. People's changes need a reason and are logged with an undo; each nightly window, each run and each batch of results (with what each track had before) logged. Cut-over 3's gate (`GET /api/analysis/gate`, `scripts/c3_gate.py`).
- Playlists' cut-over (T37): `traqfreq-cutover copy playlists` (after `plex`): `saved_playlists`, `mixes`, `cluster_runs`, `clusters`, `cluster_members` and `bans` with the count check and the playlists' numbers; `playlist_servers` made from jimbo-dj's `in_plex`; the switch-off check names new saves, mixes, runs and bans, and a jimbo-dj push. Saving from the Junction (`POST /api/junction/save`: what the Junction previews, jimbo-dj's Make a playlist for a tree; the same name replaces it and keeps its switches); every save and switch change in `playlist_log` with its reason, undone newest first (`GET /api/playlists/log`, `POST /api/playlists/log/{id}/undo`). PLAYLISTS shows the switches as controls with the changes and Undo; the Junction has Save as a playlist.
- The analyzer on SETUP (T36, `web/src/pages/Analyzer.tsx`): its progress (jimbo-ui's `JobTile`: done of all tracks at the current version, the newest heartbeat's speed, time left and workers), the agent (online, its computer, last asked), the nightly window, the pause, the last run; Start, Stop, Pause (for some hours or until resumed), Resume and the settings (workers, priority, CLAP, nightly window), each with a reason typed in the card and the server's words when refused; how to point the native agent here (the `JIMBODJ_API` line for jimbo-dj's `.env` and its install script, from `GET /api/analysis/control`'s `point_agent`); the newest batches of results. Reads again every 20 s. Before the copy it shows jimbo-dj's numbers and the controls are off. Cut-over 3's gate card beside the others.
- The nightly run (T31): the sync, the play log and MusicBrainz at `TRAQFREQ_NIGHTLY` (02:00 in TZ); a missed night runs once. The watcher and `traqfreq-cutover sync` run the same chain.
- The cut-over 1 gate (T31): switch-off clean, every Plex track live, every Plex play a listen, Last.fm's count equal, the P1/P2 numbers moving only by what's new, a sync and an import every night. `GET /api/cutovers/gate`, `scripts/c1_gate.py --url`.
- The switch-off check (T30): for each owned cut-over, jimbo-dj's side now against the copy's stamp (rows per table, highest listen id, last sync, newest import), naming the rows new on jimbo-dj's side. The Cut-overs card on SETUP shows it with the Plex settings (never the token), the watcher, the nightly run, Last.fm (never the key), MusicBrainz and the newest runs. `GET /api/cutovers`.

### Throughout

| Feature | What it does | Where | Status |
|-|-|-|-|
| Rules and rows | Every number carries its rule (W3) and a link to its rows | API `rules` and `rows` maps | stable |
| Stats cache | Built summaries kept in traqfreq's own SQLite, keyed by jimbo-dj's data stamps | `src/traqfreq/store.py` | stable |
| Brand checks | Copy, tokens and kit rules checked in CI | `scripts/check.mjs` | stable |

## Removed or retired

None yet.
