# Integrations

## Summary

One required: jimbo-dj's database, read-only. Jellyfin and Navidrome are optional (P3, read-only: GET requests only, on a refresh from SETUP; Jellyfin's reader since T17, Navidrome's since T18). The Ask box (T28) uses jimbo-dj's CLAP text server and, only when set, a local Ollama; both turn words into numbers or values and read nothing. From T31, once cut-over 1 is owned, Last.fm's API (new scrobbles, on request only since C1b: it needs Pro now) and MusicBrainz (lookups by the IDs Plex gave, one a second) are the only calls outside the tailnet, both free, as jimbo-dj makes them. From T33, ListenBrainz's API too (new listens, when set up; free), which jimbo-dj never had.

## Services

| Name | Kind | What for | Direction | Required | Auth |
|-|-|-|-|-|-|
| jimbo-dj | jimbo | its SQLite: library, listening history, stored stats (and through it Plex's library) | read | yes | file mount, read-only |
| Plex | self-hosted | the library and Plex plays as jimbo-dj synced them; from T30, traqfreq's own sync and watcher (jimbo-dj's, vendored), GET only, writing only `library.sqlite` and only once the `plex` cut-over is owned (not live until T31's deploy); T38: playlists pushed through jimbo-dj's `store.sync` over a stand-in that writes only under `/playlists` (never metadata; no covers uploaded), only once `playlists` is owned, by hand or (T39) by the playlist jobs per the switches; T40: albums' genre fields through jimbo-dj's `tagwrite` over a stand-in that writes nothing else, only once `tags` is owned, previewed, locked and undoable; album covers for the Years cards (GET `/photo/:/transcode`, kept in the data folder, whenever Plex is set up); T41: no new Plex write (the files' genre tags are local files, below) | both | yes (via jimbo-dj until cut-over 1) | token (`TRAQFREQ_PLEX_TOKEN`, in a header, never shown or logged), `TRAQFREQ_PLEX_URL`, `TRAQFREQ_PLEX_MUSIC_SECTION`, `TRAQFREQ_PLEX_PATH_MAP` |
| The music folders | self-hosted | T41: mounted at `/music/N` as in jimbo-dj (`MUSIC_DIR_N`); the `file_tags` read opens each file only to read its genre tags (mutagen); with `MUSIC_MOUNT_MODE=rw` only, Fix in Plex with the files too writes a previewed file's genre tag and nothing else | both | no | file mount, read-only unless `MUSIC_MOUNT_MODE=rw` |
| Jellyfin | self-hosted | P3: map each song to its Jellyfin item; server name and version, music folders, every audio item, one user's play counts (T17). T38: the playlists of `TRAQFREQ_JELLYFIN_USER` pushed (made, replaced in place with `POST /Playlists/{id}`, taken off), only once `playlists` is owned | both | no | API key (`TRAQFREQ_JELLYFIN_KEY`), optional user (`TRAQFREQ_JELLYFIN_USER`) |
| Navidrome | self-hosted | P3: map each song to its Navidrome song over Subsonic; ping, music folders, scan status, every album and song, the user's play counts (T18). T37: its playlists' switch is stored; T38 pushes as `TRAQFREQ_NAVIDROME_USER` (`createPlaylist`, `updatePlaylist`, `deletePlaylist` only), changing a playlist in place so NaviBeat (Ryan's OpenSubsonic client, offline by playlist id) keeps its downloads | both | no | user and password (`TRAQFREQ_NAVIDROME_USER`, `TRAQFREQ_NAVIDROME_PASSWORD`), token auth; optional `TRAQFREQ_NAVIDROME_ROOTS`; Report Real Path for file matching |
| jimbodj-text | jimbo | T28's Ask box: jimbo-dj's CLAP text server (native on the mini, :4491) turns words into a vector to compare with the tracks' CLAP vectors; `POST /embed`, which reads and changes nothing | read | no | none (`TRAQFREQ_TEXT_URL`) |
| Ollama | self-hosted | T28's Ask box, optional and off by default: reads words into styles, moods and decades the library has; `POST /api/chat` with a JSON schema | read | no | none (`TRAQFREQ_OLLAMA_URL`, `TRAQFREQ_OLLAMA_MODEL`) |
| ListenBrainz | service | T34: also on request from the imports page, and `GET /1/user/<user>/listen-count` for cut-over 2's gate. T33: new listens before Plex's plays in each sync (`GET /1/user/<user>/listens`, paged by `max_ts` from the newest one there is, one request a second, honouring its rate-limit headers), traqfreq's own code; counted once (ListenBrainz last in the order). Only once `plex` is owned | read | no | `TRAQFREQ_LISTENBRAINZ_USER`; optional token (`TRAQFREQ_LISTENBRAINZ_TOKEN`, for private listens, in a header only, never shown or logged) |
| Last.fm | service | T31: new scrobbles (`user.getrecenttracks` from the newest one there is), jimbo-dj's import vendored. C1b: on request from IMPORTS only (the API needs Pro now), not in the sync or the gate; exports are the way in. Only once `plex` is owned | read | no (without it only Plex's plays are read) | API key (`TRAQFREQ_LASTFM_API_KEY`, never shown or logged), `TRAQFREQ_LASTFM_USER` |
| MusicBrainz | service | T31: genres, origins, release dates and labels for the artists and albums Plex gave an ID, jimbo-dj's enricher vendored, one request a second, into `mb_artists`/`mb_releases`. Only once `plex` is owned. T45: each followed artist's page (release groups) and name search for the `releases` job (jimbo-dj's `artist_page`/`find_artist`, vendored), into `mb_artist_pages`/`mb_artist_names`, only once `discover` is owned. T47: each owned album's release track list (`release_tracks` job, same throttle). T48: neighbours' relations read only from these pages and jimbo-dj's `mb_related`, never fetched | read | no (`TRAQFREQ_MUSICBRAINZ=0` turns it off) | none, a User-Agent naming traqfreq |
| jimbo-dj's native analyzer | jimbo | T35: `jimbodj-analyze` and its launchd agent (native on the mini, for the GPU) call traqfreq's `/api/analysis/…` as they call jimbo-dj's: the agent's poll, the queue, results, heartbeats, the pause. traqfreq writes what they send only once `analysis` is owned. T36: pointed here by one line in jimbo-dj's `.env` (`JIMBODJ_API=http://localhost:4492`, read only by the agent and the analyzer) and jimbo-dj's install script run again, unchanged | write | no | none (on the mini, over localhost) |
| jimbo-backup | jimbo | T44: copies traqfreq's `data/backups` (its own checked SQLite backups, never the live files) to the internal and external backup drives, with two job files and a `before_sync` hook kept in `deploy/jimbo-backup/` (the run fails when the last backup is missing, old or didn't check) | write (to the drives) | no | none (files on the mini) |
| Tailscale | self-hosted | the only way in | read | yes | tailnet |

Later phases add setlist.fm, the local language server and ntfy (planned in `.env.example`); all free.

## jimbo standards

- jimbo-deploy: `deploy.json` (port 4492, service `web`).
- jimbo-explain 0.1.0: these docs, `jimbo-explain.json`.
- jimbo-ui is a standard, not an integration: traqfreq uses its components and theme engine (`jimbo-ui.json`, `docs/brand.md`); the old Berlin kit went in T31f.

## Secrets and config

In `.env` next to `docker-compose.yml` on the Mac mini, never committed; `.env.example` lists every setting by phase. Secrets: `TRAQFREQ_JELLYFIN_KEY`, `TRAQFREQ_NAVIDROME_PASSWORD`, `TRAQFREQ_PLEX_TOKEN`, `TRAQFREQ_LASTFM_API_KEY`, `TRAQFREQ_LISTENBRAINZ_TOKEN` (never shown on a page or logged). Other settings: `JIMBODJ_DATA_DIR`, `TRAQFREQ_DATA_DIR`, `TRAQFREQ_PORT`, `TRAQFREQ_MODULES`, `TZ`, `TRAQFREQ_PLEX_ROOTS`, `TRAQFREQ_JELLYFIN_URL`, `TRAQFREQ_JELLYFIN_USER`, `TRAQFREQ_NAVIDROME_URL`, `TRAQFREQ_NAVIDROME_USER`, `TRAQFREQ_TEXT_URL`, `TRAQFREQ_OLLAMA_URL`, `TRAQFREQ_OLLAMA_MODEL`, `TRAQFREQ_PLEX_URL`, `TRAQFREQ_PLEX_MUSIC_SECTION`, `TRAQFREQ_PLEX_PATH_MAP`, `TRAQFREQ_WATCH`, `TRAQFREQ_WATCH_INTERVAL`, `TRAQFREQ_LASTFM_USER`, `TRAQFREQ_LISTENBRAINZ_USER`, `TRAQFREQ_MUSICBRAINZ`, `TRAQFREQ_NIGHTLY`.

## When one is down

- jimbo-dj's database missing: the API answers 503 and pages say so; SETUP still loads.
- jimbo-dj stopped but its database there: traqfreq keeps showing the last synced data.
- Jellyfin or Navidrome not set up or down: their column says so; every page works without them.
- Plex down during traqfreq's sync (after cut-over 1): the run is logged as not done with the reason, and the next sync or watcher look reads Plex again.
- Last.fm, ListenBrainz or MusicBrainz down (after cut-over 1): that step is logged as not done and the next step still runs; the next sync reads from the newest scrobble again, and failed lookups are retried after a day.
- jimbodj-text or Ollama not set up or down: the Ask box says so and its typed parts still work.
