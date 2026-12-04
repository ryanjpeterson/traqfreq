# traqfreq

The redesign of jimbo-dj, run beside it on the Mac mini (jimbo-dj :4490, traqfreq :4492, over Tailscale). See `CLAUDE.md` for how to run and test, and `HANDOFF.md` for where the build stands.

How and why it works: [docs/explain](docs/explain/README.md)

## Local dev on realistic data

Never open jimbo-dj's database over SMB. `scripts/dev.py` takes jimbo-dj's own online backup over Tailscale, samples it, and runs traqfreq read-only on it (everything lands in git-ignored `data/dev/`):

```bash
uv run python scripts/dev.py
```

That fetches the backup (`GET http://macmini:4490/api/backup`, about 800 MB) if `data/dev/` has none, samples 2,000 random tracks with every listen of their songs, builds the web app if needed and serves it on http://127.0.0.1:4492. Parts: `fetch`, `seed --tracks N [--seed S] [--full]`, `run [--vite] [--build] [--modules L,H,T,S]` (`--vite`: hot reload on :5173). Every writer and outside call is off in that run. Spec: `docs/specs/t31b-jimbo-ui.md`.

## Deploy

Code is edited and committed on the laptop in `~/Development/traqfreq` and pushed with jimbo-deploy's `scripts/push.sh`, which pushes every branch to GitHub and Forgejo (`http://macmini:4470/ryanjpeterson/traqfreq`, a normal repo, not a mirror) at the same time. `origin` fetches from GitHub and pushes to both. The server checkout at `/Volumes/jimbos-sloppydrive/traqfreq` pulls from GitHub and runs compose; nothing is committed there. `ssh macmini` from the laptop is not set up, so run this as a Termius snippet on the mini, named `deploy traqfreq`:

```bash
cd /Volumes/jimbos-sloppydrive/traqfreq && git pull --ff-only && docker compose -f docker-compose.yml up -d --build && docker compose -f docker-compose.yml ps
```

Then check `http://macmini:4492/api/health` and open `http://macmini:4492/`.

The compose file mounts jimbo-dj's data folder read-only at `/legacy` (default `../jimbo-dj/data`, next to this checkout). Optional `.env` next to `docker-compose.yml` (copy `.env.example`, which lists every setting by phase, read now or planned): `JIMBODJ_DATA_DIR` (if jimbo-dj keeps its data elsewhere), `TRAQFREQ_MODULES` (modules to switch on besides LIBRARY and SETUP, e.g. `H,T`). From P3 (SERVERS, `docs/specs/t13-servers.md`), all optional: `TRAQFREQ_PLEX_ROOTS` (Plex's music folders, only if jimbo-dj stored none), `TRAQFREQ_JELLYFIN_URL`, `TRAQFREQ_JELLYFIN_KEY`, `TRAQFREQ_JELLYFIN_USER`, `TRAQFREQ_NAVIDROME_URL`, `TRAQFREQ_NAVIDROME_USER`, `TRAQFREQ_NAVIDROME_PASSWORD`. traqfreq only reads those servers (GET), and never shows the key or the password. From P5 (T28, the Ask box): `TRAQFREQ_TEXT_URL` (jimbo-dj's CLAP text server, jimbodj-text; compose defaults to `http://host.docker.internal:4491`), and optionally `TRAQFREQ_OLLAMA_URL` and `TRAQFREQ_OLLAMA_MODEL` (a local Ollama, off unless set). From P6 (T30, traqfreq's own Plex sync, which writes nothing until `traqfreq-cutover copy plex` has run): `TRAQFREQ_PLEX_URL`, `TRAQFREQ_PLEX_TOKEN` (never shown or logged), `TRAQFREQ_PLEX_MUSIC_SECTION`, `TRAQFREQ_PLEX_PATH_MAP` (must give jimbo-dj's local paths), and `TRAQFREQ_WATCH=on` / `TRAQFREQ_WATCH_INTERVAL` for the watcher. From T31 (the play log, MusicBrainz and the nightly run, same rule): `TRAQFREQ_LASTFM_USER`, `TRAQFREQ_LASTFM_API_KEY` (never shown or logged), `TRAQFREQ_MUSICBRAINZ` (on unless `0`), `TRAQFREQ_NIGHTLY` (`02:00` in TZ by default, `off` for none). From T33 (ListenBrainz, after Last.fm, same rule): `TRAQFREQ_LISTENBRAINZ_USER`, `TRAQFREQ_LISTENBRAINZ_TOKEN` (optional, for private listens; never shown or logged). Commands in the container: `docker compose exec web uv run traqfreq-cutover status | copy plex | sync | history | listenbrainz | musicbrainz | upload | undo | redo | timezone --reason "…"`; the cut-over 1 gate: `python scripts/c1_gate.py --url http://macmini:4492`. From T34, uploads, imports, undo, redo and the listening time zone are on HISTORY → Imports (`/history/imports`); the cut-over 2 gate: `python scripts/c2_gate.py --url http://macmini:4492`. From T35 (the analyzer's server side, which writes nothing until `traqfreq-cutover copy analysis` has run): the native agent and analyzer call `http://macmini:4492/api/analysis/…` as they call jimbo-dj; the cut-over 3 gate: `python scripts/c3_gate.py --url http://macmini:4492`. From T39 (playlist jobs, which run nothing until `traqfreq-cutover copy playlists` has run): `TRAQFREQ_PLAYLIST_JOBS` (on by default, `off` for none; jimbo-dj's times in TZ, moved by its `SCHEDULE_*` variables); run one by hand with `traqfreq-cutover job daily_mix --reason "…"`, undo a run with `traqfreq-cutover job-undo <run> --reason "…"`; the cut-over 4 gate: `python scripts/c4_gate.py --url http://macmini:4492`. From T41 (Fix in Plex's files and the file_tags read, which write nothing until `traqfreq-cutover copy tags` has run): `MUSIC_DIR_1` (…`_4`, jimbo-dj's names: the music at `/music/N` as in jimbo-dj), `MUSIC_MOUNT_MODE` (`ro` by default; `rw` lets Fix in Plex write the files' genre tag, nothing else), `TRAQFREQ_FILE_TAGS` (on by default, `off` for none; jimbo-dj's `SCHEDULE_FILE_TAGS`, 02:45 in TZ); read the files now with `traqfreq-cutover file-tags --reason "…"`; the cut-over 5 gate: `python scripts/c5_gate.py --url http://macmini:4492`.
