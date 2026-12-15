# History

## Timeline

| When | What happened |
|-|-|
| 2026-11 (before 22) | Planning in chat: a pitch deck, ten design directions, the Berlin · Gelb brand, and the decision to build beside jimbo-dj instead of inside it |
| 2026-11-22 | P0 shell: repo, read-only legacy DB, fixture, CI (T1); web shell and tokens (T2); the eleven kit components (T3); nav, map home, SETUP, container on :4492 (T4); deployed, gate passed |
| 2026-11-22 | P1 HISTORY: read API counted with jimbo-dj's vendored code (T5), overview (T6), counted once (T7), Years, Wrapped, Top and the gate (T8); gate passed, 862 of 862 numbers |
| 2026-11-22 | P2 LIBRARY: numbers and rows (T9), the page (T10), albums, artists and tracks (T11), plays from every source |
| 2026-11-23 | P2 gate built (T12) and passed on live data, 60 of 60 fields; P3 spec and track identity on the Plex side (T13); `.env.example`; jimbo-explain docs; matching on snapshots (T14); the SERVERS page and On servers (T15); the GET-only server client and refresh (T16); Jellyfin's reader (T17), checked live and from the deployed container; Navidrome's reader (T18), read live |
| 2026-11-24 | P3 gate built (T19) and passed on the deployed app once Navidrome reported real paths: every pair one to one over 53,274 copies |
| 2026-12-01 | PU planned and started (T31b): traqfreq onto jimbo-ui before cut-over 2, keeping its name and subway theme; local dev on jimbo-dj's backup; jimbo-ui#11 (section colours, SectionMark, the Berlin look) |
| 2026-12-02 | T31c: the shell on jimbo-ui with the yellow accent top bar (jimbo-ui#12) and the dock; the map home as `LineMap`; `/jimbo-ui` replaces `/kit`; old-kit pages kept as they were under Tailwind's preflight |
| 2026-12-02 | Ryan deployed `main` (f46571e, jimbo-ui 0.18.3) on the mini. T32: cut-over 2 begins, history uploads (Spotify, Apple Music, Last.fm exports) and undo per import, on the fixture |
| 2026-12-02 | Updated to jimbo-ui 0.18.3: jimbo-ui#13–#15 released, so `TrackRow`, `KeyValue hint`, `Heatmap steps`/`keyLabels`, `RankedList` and the read-only `ConditionGroup` come from the release; all five pending copies gone |
| 2026-12-02 | Updated to jimbo-ui 0.18.2: section colours, `SectionMark`, the Berlin look with Fira Sans (self-hosted) and the accent top bar now come from the release; all four pending copies gone |
| 2026-12-02 | T31d: SETUP and every LIBRARY page on jimbo-ui; jimbo-ui#13 (`TrackRow`, `KeyValue hint`) opened, pending in traqfreq meanwhile |
| 2026-12-02 | T31e: every HISTORY page on jimbo-ui; jimbo-ui#14 (`Heatmap steps`/`keyLabels`, `RankedList` counts) opened, pending in traqfreq meanwhile |
| 2026-12-02 | T33: ListenBrainz's listens through its free API (traqfreq's own code), last in the priority order so a play Last.fm has counts once, after Last.fm in each sync, with an undo per import; on the fixture |
| 2026-12-02 | T31f: every TAGS and PLAYLISTS page on jimbo-ui; jimbo-ui#15 (read-only `ConditionGroup`) opened; the old Berlin kit, its tokens and checks removed; PU gates 1–3 pass, gate 4 waits for Ryan's deploy |
| 2026-12-03 | T34: HISTORY's imports page (uploads, ListenBrainz and Last.fm's API, undo and redo, each with a reason) and SETUP's card, the listening time zone (meta `history_tz`, logged with undo), cut-over 2's gate (`c2_gate`); cut-over 2 is built |
| 2026-12-03 | T35: cut-over 3's server side: the analysis copy (embeddings by count and `length(vec)` sums), jimbo-dj's queue and analyzer control vendored on its own paths, every change logged, and the gate (`c3_gate`); on the fixture and the dev data |
| 2026-12-03 | Years redesigned Wrapped-style (PR #51): a year, month, week or day against the one before, cover cards from Plex |
| 2026-12-03 | T36: the analyzer's progress and controls on SETUP (each change with a reason), cut-over 3's gate card, the agent pointed here by one `.env` line with jimbo-dj's install script unchanged; cut-over 3 is built |
| 2026-12-03 | T37–T38: cut-over 4's copy, saving from the Junction, the three switches, and pushing to Plex, Jellyfin and Navidrome, previewed, logged and undone |
| 2026-12-03 | T39: jimbo-dj's six playlist jobs on traqfreq's copy, each pushing per the switches and undone as a run; cut-over 4's gate; cut-over 4 is built |
| 2026-12-03 | T40: cut-over 5 begins: the tags copy and Fix in Plex for albums' genre fields (jimbo-dj's tagwrite over a genre-only Plex client), previewed, locked, logged and undone; rollback undoes every batch |
| 2026-12-04 | T42: one scheduler and its `jobs` table replace the three stand-in threads; each job on or off and Run now; the log page on SETUP; `releases`, `journey`, `stats` named for P7; cut-over 6's gate; cut-over 6 is built (T43 folded in) |
| 2026-12-04 | T44: nightly online backups of `library.sqlite` and `traqfreq.sqlite`, checked, 7 daily and 4 weekly, a job of the scheduler; the jimbo-backup jobs and hook; the laptop restore with P1–P5 compared; cut-over 7's gate; cut-over 7 is built and P6's code is done |
| 2026-12-03 | T41: the files' genre tags too (only with `MUSIC_MOUNT_MODE=rw`, through a guarded writer), jimbo-dj's `file_tags` read on traqfreq's copy, cut-over 5's gate; cut-over 5 is built |
| 2026-12-08 | Cut-over 1 live on the mini: copied, jimbo-dj's sync off, the first sync through (path check on live tracks only). C1b: Plex first in the source order, Last.fm history only (its API needs Pro). C1c: from August 2025 Last.fm only fills gaps (no other source within 3 h); the rest is `covered` |
| 2026-12-14 | T45, P7 begins: cut-over 8 copies DISCOVER's caches (`mb_artist_pages`, `journey_events`, `setlist_cache`, `stats`); jimbo-dj's `releases`, `journey` and `stats` jobs taken over by the scheduler (vendored unchanged); the DISCOVER switch on SETUP, off by default |
| 2026-12-14 | T47: played not owned (jimbo-dj's list, vendored), missing tracks (owned albums against their MusicBrainz release's track list, a new throttled `release_tracks` job and cache), the wishlist (traqfreq's own, every add, remove and undo logged with its reason); six more DISCOVER numbers, crawled |
| 2026-12-14 | T48: neighbours of an artist or style (jimbo-dj's Radio, vendored, and MusicBrainz relations where cached), the album of the day and the dig on DISCOVER, DISCOVER's gate (`scripts/d_gate.py`, cards on DISCOVER and SETUP); five more DISCOVER numbers, crawled; DISCOVER's code done |
| 2026-12-14 | T46: the DISCOVER page: new releases out now and coming soon, the journey, a story for each artist, album, song and style linked from LIBRARY and TAGS; four DISCOVER numbers in the registry, crawled, every number a link |
| 2026-12-04 | Track and listen lists show each track's cover and its listen time or facts, as a list or tiles; the why only where a row needs it; jimbo-ui#16 (`TrackRow imageUrl`) opened, pending in traqfreq meanwhile |

## Milestones

- 2026-11-22, 2026.11.0: first deployable shell (P0 gate).
- 2026-11-22, PR #2/#3: P1 gate passed, HISTORY equal to jimbo-dj's.
- 2026-11-23, PR #9 (bbc6cf9): P2 gate, passed on live data the same day.
- 2026-11-23, PR #10 (341088e): P3 begins: one song across servers.
- 2026-11-23, PR #14 (bf15089): traqfreq can read servers: the GET-only client and snapshot refresh (T16).
- 2026-11-23, PR #16 (c76f665): Jellyfin read live, 53,133 of 53,133 Plex copies matched by file (T17).
- 2026-11-24, PR #18: P3 gate passed, one song on Plex, Jellyfin and Navidrome (53,274 of 53,274 on each pair).
- 2026-11-24, PR #25: P4 TAGS built (T20–T23: the ladder, tracks by source, the proposals inbox, tag pages, the genre map and movements). Its gate: checks 1 and 2 pass live, and check 3 waits on jimbo-dj's stored audit.
- 2026-11-24: P4 gate passed on the deployed app, all three checks, once jimbo-dj's stored audit caught up.
- 2026-11-24, T24: P5 begins, PLAYLISTS. The Junction preview's spec, the saved playlists with three switches each, and their lines counted with jimbo-dj's rules.
- 2026-11-25, T25: the Junction. jimbo-dj's picking vendored, any tree previewed at `/library/junction`, and each switch with its copies on that server.
- 2026-11-25, T26: rooted to roaming. Each line following its style tag along the ladder, the movements and the genre map, a read-only preview beside the Junction.
- 2026-11-25, T27: flow order and why this track. jimbo-dj's flow order vendored; each picked track with its conditions met or not and its transition.
- 2026-11-26, T28: the Ask box (words to a line by sound, through jimbo-dj's CLAP text server) and the P5 gate. **P5 gate passed on live data**: 10 of 10 trees, 77 of 77 saved playlists.
- 2026-12-01, T31: cut-over 1 built (T29–T31): traqfreq's own library.sqlite, the Plex sync, the play log and MusicBrainz (jimbo-dj's, vendored), the nightly run and the gate. Waiting on Ryan's deploy: jimbo-dj's sync off, the copy, the gate week.

## Pivots and renames

- Built beside jimbo-dj, not in it (planning, before 2026-11-22): a rewrite in place would risk jimbo-dj's database.
- 2026-11-22: sessions moved from a cloud container (T1, T2) to the laptop working in the server checkout over SMB (T3 on).
- 2026-11-27: sessions moved off the SMB server checkout to a laptop clone (`~/Development/traqfreq`); Forgejo changed from a pull mirror to a normal repo pushed together with GitHub (jimbo-deploy standard).
- 2026-11-22: reuse by vendoring jimbo-dj's pure functions unchanged instead of depending on its repo (it is private).

## By the numbers

First commit 2026-11-22 (84579ad), latest on `main` 2026-11-23 (c76f665, T17 merged). 76 commits, 31 on the main line, 16 pull requests. CHANGELOG versions 2026.11.0 and 2026.11.1; no tags. Built by Ryan with Claude Code sessions T1–T19.
