# Architecture

## Shape

    browser → traqfreq web (React, served by FastAPI :4492) → API (src/traqfreq/app.py)
                                                              ├→ jimbo-dj's SQLite (read-only, /legacy)
                                                              ├→ traqfreq.sqlite (caches, snapshots, refresh log, /data)
                                                              ├→ library.sqlite (P6: traqfreq's own copy of each cut-over's tables, /data)
                                                              ├→ Jellyfin, Navidrome (GET only, on refresh; readers T17, T18)
                                                              ├→ Plex (T30: GET only, traqfreq's sync and watcher into library.sqlite, once plex is owned; T31: its play history)
                                                              ├→ ListenBrainz, MusicBrainz (T31/T33: after each sync, once plex is owned; free; Last.fm on request only, C1b)
                                                              └→ jimbodj-text, Ollama (the Ask box, T28: words to numbers)
    scripts/c1_gate.py → traqfreq (GET /api/cutovers/gate, which reads Plex with GET)
    scripts/p5_gate.py → traqfreq (GET) and jimbo-dj (GET /api/saved, POST /api/rules/preview: a preview, writes nothing)

- `src/traqfreq/app.py`: the FastAPI app and every route; serves `web/dist`.
- `legacy.py` (the read-only connection), `history.py`, `counted.py`, `periods.py` (HISTORY), `library.py`, `entities.py`, `library_gate.py` (LIBRARY), `identity.py`, `servers.py`, `snapshots.py`, `matching.py`, `reading.py` (the GET-only server client and refresh), `servers_gate.py` (the P3 gate) (SERVERS), `tags.py` (TAGS: the ladder, tracks by source, gate check 2), `playlists.py`, `junction.py`, `reach.py`, `ask.py` (the Ask box), `playlists_compare.py` and `playlists_gate.py` (the P5 gate) (PLAYLISTS), `store.py` (cache, server snapshots and the refresh log), `own.py` (P6: `library.sqlite`, the cut-over registry, the reading connection, the one-time copy and rollback, the switch-off check, the `runs` log; the `traqfreq-cutover` command), `playlist_writes.py`, `playlist_push.py` and `push_clients.py` (T38: pushing to the three servers), `playlist_jobs.py` and `c4_gate.py` (T39: the six playlist jobs, their thread and cut-over 4's gate), `tagfix.py` (T40: Fix in Plex for albums' genre fields, its batches in `tag_log`, undo; `push_clients.PlexAlbumGenres` writes only an album's genre field; T41: the files too, through a guarded writer, only with `MUSIC_MOUNT_MODE=rw`), `file_tags.py` (T41: jimbo-dj's `file_tags` read), `scheduler.py` (T42: the one scheduler, the `jobs` table, Run now, the log page's reads), `c6_gate.py` (T42: cut-over 6's gate), `backups.py` (T44: the nightly online backups of `library.sqlite` and `traqfreq.sqlite`, their restore check, the keep plan, `latest.json` for jimbo-backup), `c7_gate.py` (T44: cut-over 7's gate and the P1–P5 numbers the laptop restore compares), `c5_gate.py` (T41: cut-over 5's gate), `retire.py` (T75: the P8 gate, gates recorded or accepted by hand, the retirement), `gatecache.py` (every gate's answer built hourly, served unless `?fresh=1`) (T37: cut-over 4's writes, saving from the Junction, the three switches in `playlist_servers`, `playlist_log` and undo), `plexsync.py` (T30: the only way into jimbo-dj's vendored Plex sync and watcher, with traqfreq's checks), `vendor/` (jimbo-dj's code).
- `web/src/pages` (every page on jimbo-ui from T31f: `@/components/ui`, `jimbo-pending` while a jimbo-ui PR is unreleased (none since 0.18.3), and traqfreq's domain components `LineMap`, `JunctionDrawing` and `ModuleHead`; the old kit is gone), `web/src/app` (routes on React Router's `BrowserRouter`, the dock's tabs, API calls), `web/src/copy/strings.json` (all copy). The shell is jimbo-ui's `AppShell` with the accent top bar (T31c; `web/src/app/AppShell.tsx`, the released reference from jimbo-ui 0.18.2).

## Data flow

1. jimbo-dj syncs Plex, imports history and analyses audio into its database.
2. A traqfreq request opens that database read-only (from P6 through `own.reader`, with traqfreq's copy of every cut-over's tables in front of it), runs jimbo-dj's vendored counting on it, and stores the result in `traqfreq.sqlite` keyed by jimbo-dj's stamps (last sync, history version, analyzer results).
3. The next request with the same stamps reads the cache; a new sync or import changes the key and the summary is rebuilt.
4. Gate pages put jimbo-dj's stored `stats` rows next to traqfreq's numbers.

## Where data lives

- jimbo-dj's `data/jimbodj.sqlite` (with `-wal`, `-shm`): precious, owned and backed up by jimbo-dj; traqfreq never writes it.
- `data/traqfreq.sqlite` in the server checkout: caches and server snapshots (`snapshots`, one row per server), all rebuildable by reading again.
- `data/library.sqlite` (P6, from the first copy): traqfreq's own copy of each cut-over's tables, plus `cutovers`, `cutover_log` and `runs` (every sync from T30; every import and MusicBrainz pass from T31), and from T32 the undo record per import (`listens_import`, `import_aside`, `import_state`). Uploaded export files wait in `data/history-inbox/<source>/` until they're imported, then are deleted. Precious from the copy on: once jimbo-dj's job is off, nowhere else has it (backed up from cut-over 7). Never opened over SMB.

## Jobs and schedules

Until cut-over 1 is copied, none: every number is built on request. From T30, the watcher (jimbo-dj's, vendored; off unless `TRAQFREQ_WATCH=on`) looks at Plex every `TRAQFREQ_WATCH_INTERVAL` seconds and syncs when the library changed, waiting while Plex scans; it writes nothing until the `plex` cut-over is owned. From T31 each sync is followed by the play log (ListenBrainz from T33, then Plex's plays; Last.fm no longer, C1b) and MusicBrainz (`plexsync.run_all`), and a thread runs that chain nightly at `TRAQFREQ_NIGHTLY` (02:00 in TZ; a missed night runs once when the app is back). `traqfreq-cutover sync | history | listenbrainz | musicbrainz --reason …` run them by hand. Cut-over 6 brings every job under one scheduler.

## Deploy

jimbo-deploy: merge to `main` on GitHub, then the `deploy traqfreq` snippet on the Mac mini (in the README): `git pull --ff-only` in `/Volumes/jimbos-sloppydrive/traqfreq`, `docker compose up -d --build`. No migrations (the cache table is created on start). Rollback: check out the previous commit and run it again.
