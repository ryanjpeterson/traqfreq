"""Settings read from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# Repo checkout default: <repo>/web/dist (src layout: src/traqfreq/settings.py -> parents[2]).
DEFAULT_WEB_DIR = Path(__file__).resolve().parents[2] / "web" / "dist"

# The modules in nav order (L1). LIBRARY and SETUP are core and always on.
MODULES = ("L", "H", "T", "D", "M", "F", "S")
CORE = frozenset({"L", "S"})
NAMES = {"L": "LIBRARY", "H": "HISTORY", "T": "TAGS", "D": "DISCOVER", "M": "MIXES", "F": "FETCH", "S": "SETUP"}


def parse_modules(raw: str | None) -> frozenset[str]:
    """TRAQFREQ_MODULES: comma-separated letters or names (``H,TAGS``). Core modules are always on."""
    on = set(CORE)
    by_name = {v: k for k, v in NAMES.items()}
    for part in (raw or "").split(","):
        p = part.strip().upper()
        if p in NAMES:
            on.add(p)
        elif p in by_name:
            on.add(by_name[p])
    return frozenset(on)


def parse_nightly(raw: str | None, name: str = "TRAQFREQ_NIGHTLY") -> str | None:
    """TRAQFREQ_NIGHTLY (or TRAQFREQ_BACKUP): "HH:MM" (jimbo-dj's sync time, 02:00, by default), or off/0/false/no/empty
    for none."""
    v = (raw or "").strip().lower()
    if v in ("", "0", "off", "false", "no"):
        return None
    h, _, m = v.partition(":")
    if not (h.isdigit() and m.isdigit() and int(h) < 24 and int(m) < 60):
        raise ValueError(f"{name} must be HH:MM or off, not {raw!r}")
    return f"{int(h):02d}:{int(m):02d}"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    legacy_db: Path | None
    port: int
    host: str
    web_dir: Path = DEFAULT_WEB_DIR
    modules: frozenset[str] = CORE
    tz: str | None = None  # TZ: jimbo-dj's listening time zone when its meta history_tz isn't set
    # P3 SERVERS (docs/specs/t13-servers.md). Empty = not set up. Secrets are never shown or logged.
    plex_roots: tuple[str, ...] = ()  # Plex's music folders, only if jimbo-dj stored none
    jellyfin_url: str | None = None
    jellyfin_key: str | None = None
    jellyfin_user: str | None = None
    navidrome_url: str | None = None
    navidrome_user: str | None = None
    navidrome_password: str | None = None
    navidrome_roots: tuple[str, ...] = ()  # Navidrome's music folders as its real paths show them (T18), if needed
    # T28's Ask box: jimbo-dj's CLAP text server (jimbodj-text, read-only) and, optionally, a local Ollama.
    text_url: str | None = None  # empty = words aren't compared by sound
    ollama_url: str | None = None  # empty = off (the default)
    ollama_model: str = "qwen2.5:7b"
    # T30, P6 cut-over 1: traqfreq's own Plex sync (GET only), writing only once the plex cut-over is owned.
    # The token is never shown or logged. The path map must be jimbo-dj's (PLEX_PATH_MAP or its MUSIC_DIR_N),
    # or the sync refuses rather than rewrite every track's local_path.
    plex_url: str | None = None
    plex_token: str | None = field(default=None, repr=False)
    plex_section: str | None = None  # empty = the only music library
    plex_path_map: str | None = None  # "plex1=local1,plex2=local2", as jimbo-dj's PLEX_PATH_MAP
    # T31, the rest of cut-over 1: the play log after each sync (Last.fm's free API, then Plex's history) and the
    # nightly run. The Last.fm key is never shown or logged. nightly: "HH:MM" in TZ, None = off (TRAQFREQ_NIGHTLY=off).
    lastfm_user: str | None = None
    lastfm_api_key: str | None = field(default=None, repr=False)
    nightly: str | None = None
    # T33, cut-over 2: ListenBrainz's free API after Last.fm. The token is optional (only for private listens), goes
    # in a header and is never shown, returned or logged.
    listenbrainz_user: str | None = None
    listenbrainz_token: str | None = field(default=None, repr=False)
    # T39, cut-over 4: the six playlist jobs at jimbo-dj's times (its SCHEDULE_* variables) once playlists is owned;
    # TRAQFREQ_PLAYLIST_JOBS=off turns the thread off (traqfreq-cutover job still runs one by hand). On by default from
    # the environment; off for a Settings made in code (tests), so no thread starts there.
    playlist_jobs: bool = False
    # T41, cut-over 5: how the music folders are mounted (MUSIC_MOUNT_MODE, as in jimbo-dj; compose mounts them with it).
    # Only "rw" lets Fix in Plex write the files' genre tag, the one exception to audio files being read-only; anything
    # else refuses every file write with the reason. file_tags: the file_tags read at jimbo-dj's time (SCHEDULE_FILE_TAGS)
    # once tags is owned; TRAQFREQ_FILE_TAGS=off turns its thread off. Off for a Settings made in code (tests).
    music_mount_mode: str = "ro"
    file_tags: bool = False
    # T42, cut-over 6: traqfreq's one scheduler thread (traqfreq.scheduler), which runs every job above at jimbo-dj's
    # times; TRAQFREQ_SCHEDULER=off stops it, as JIMBODJ_SCHEDULER=off stops jimbo-dj's. On by default from the
    # environment; off for a Settings made in code (tests), so no thread starts there.
    scheduler: bool = False
    # T44, cut-over 7: the nightly backup of library.sqlite and traqfreq.sqlite (traqfreq.backups), a job of the
    # scheduler at TRAQFREQ_BACKUP ("HH:MM" in TZ, 01:30 by default from the environment, before jimbo-backup's 03:00);
    # off/None for a Settings made in code (tests).
    backup: str | None = None
    # T45, cut-over 8 (P7): DISCOVER's three jobs (releases, journey, stats) at jimbo-dj's times once discover is owned;
    # TRAQFREQ_DISCOVER_JOBS=off turns them off. On from the environment; off for a Settings made in code (tests).
    discover_jobs: bool = False
    # T47 (P7 DISCOVER): the release_tracks job (each album's MusicBrainz track list, traqfreq.release_tracks) at
    # TRAQFREQ_RELEASE_TRACKS ("HH:MM" in TZ, 05:30 by default from the environment, after the journey's 04:30), once
    # discover is owned and MusicBrainz is on; off/None for a Settings made in code (tests).
    release_tracks: str | None = None
    # Every gate's answer built once an hour in the background (traqfreq.gatecache), so SETUP's cards load at once;
    # TRAQFREQ_GATE_CACHE=off asks every gate on each read, as before. On from the environment; off for a Settings
    # made in code (tests), so no thread starts there.
    gate_cache: bool = False

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        legacy = env.get("TRAQFREQ_LEGACY_DB") or None
        return cls(
            data_dir=Path(env.get("TRAQFREQ_DATA_DIR", "./data")),
            legacy_db=Path(legacy) if legacy else None,
            port=int(env.get("TRAQFREQ_PORT", "4492")),
            host=env.get("TRAQFREQ_HOST", "0.0.0.0"),
            web_dir=Path(env.get("TRAQFREQ_WEB_DIR", str(DEFAULT_WEB_DIR))),
            modules=parse_modules(env.get("TRAQFREQ_MODULES")),
            tz=env.get("TZ") or None,
            plex_roots=tuple(r.strip() for r in (env.get("TRAQFREQ_PLEX_ROOTS") or "").split(",") if r.strip()),
            jellyfin_url=env.get("TRAQFREQ_JELLYFIN_URL") or None,
            jellyfin_key=env.get("TRAQFREQ_JELLYFIN_KEY") or None,
            jellyfin_user=env.get("TRAQFREQ_JELLYFIN_USER") or None,
            navidrome_url=env.get("TRAQFREQ_NAVIDROME_URL") or None,
            navidrome_user=env.get("TRAQFREQ_NAVIDROME_USER") or None,
            navidrome_password=env.get("TRAQFREQ_NAVIDROME_PASSWORD") or None,
            navidrome_roots=tuple(r.strip() for r in (env.get("TRAQFREQ_NAVIDROME_ROOTS") or "").split(",") if r.strip()),
            text_url=(env.get("TRAQFREQ_TEXT_URL") or "").rstrip("/") or None,
            ollama_url=(env.get("TRAQFREQ_OLLAMA_URL") or "").rstrip("/") or None,
            ollama_model=env.get("TRAQFREQ_OLLAMA_MODEL") or "qwen2.5:7b",
            plex_url=(env.get("TRAQFREQ_PLEX_URL") or "").rstrip("/") or None,
            plex_token=env.get("TRAQFREQ_PLEX_TOKEN") or None,
            plex_section=env.get("TRAQFREQ_PLEX_MUSIC_SECTION") or None,
            plex_path_map=env.get("TRAQFREQ_PLEX_PATH_MAP") or None,
            lastfm_user=env.get("TRAQFREQ_LASTFM_USER") or None,
            lastfm_api_key=env.get("TRAQFREQ_LASTFM_API_KEY") or None,
            nightly=parse_nightly(env.get("TRAQFREQ_NIGHTLY", "02:00")),
            listenbrainz_user=(env.get("TRAQFREQ_LISTENBRAINZ_USER") or "").strip() or None,
            listenbrainz_token=(env.get("TRAQFREQ_LISTENBRAINZ_TOKEN") or "").strip() or None,
            playlist_jobs=(env.get("TRAQFREQ_PLAYLIST_JOBS") or "on").strip().lower() not in ("0", "off", "false", "no"),
            music_mount_mode=(env.get("MUSIC_MOUNT_MODE") or "ro").strip().lower(),
            file_tags=(env.get("TRAQFREQ_FILE_TAGS") or "on").strip().lower() not in ("0", "off", "false", "no"),
            scheduler=(env.get("TRAQFREQ_SCHEDULER") or "on").strip().lower() not in ("0", "off", "false", "no"),
            backup=parse_nightly(env.get("TRAQFREQ_BACKUP", "01:30"), "TRAQFREQ_BACKUP"),
            discover_jobs=(env.get("TRAQFREQ_DISCOVER_JOBS") or "on").strip().lower() not in ("0", "off", "false", "no"),
            release_tracks=parse_nightly(env.get("TRAQFREQ_RELEASE_TRACKS", "05:30"), "TRAQFREQ_RELEASE_TRACKS"),
            gate_cache=(env.get("TRAQFREQ_GATE_CACHE") or "on").strip().lower() not in ("0", "off", "false", "no"),
        )
