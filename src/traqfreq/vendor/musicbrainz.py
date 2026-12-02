"""jimbo-dj's MusicBrainz enricher, for P6 cut-over 1 (T31, docs/specs/t29-cutovers.md): ``throttle``, ``_get``,
``_session``, ``_year``, ``_genres``, ``_artist_row``, ``_release_row``, ``KINDS``, ``_BACKFILL``, ``todo``, ``status`` and
``enrich`` with their constants, copied unchanged from jimbo-dj's musicbrainz.py at 1d8a7cb. Never edit the copies;
copy them again when jimbo-dj changes.

Left out: the artist pages and the name search (``artist_page``, ``find_artist``, ``mb_artist_pages``), written on page
views: P7 caches, still jimbo-dj's. Stand-ins, marked below: ``USER_AGENT`` (traqfreq's name; MusicBrainz asks for a
descriptive one) and ``enabled`` (``TRAQFREQ_MUSICBRAINZ``, on unless 0/off/false/no, as jimbo-dj's MUSICBRAINZ).

Free and keyless, one request every INTERVAL s, the only lookups outside the tailnet in cut-over 1 besides Last.fm.
It sends MusicBrainz IDs that Plex gave, nothing else. It writes only mb_artists and mb_releases, through the
connection traqfreq.playlog hands it (vendor/db.connect: library.sqlite, only once ``plex`` is owned).
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
from collections.abc import Callable

import requests

from .. import __version__

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/musicbrainz.py (throttle … enrich; not the artist pages)"

# --- src/jimbodj/musicbrainz.py ---------------------------------------------------------------------------
log = logging.getLogger(__name__)

API = "https://musicbrainz.org/ws/2"
USER_AGENT = f"traqfreq/{__version__} ( https://github.com/ryanjpeterson/traqfreq )"  # stand-in: traqfreq's name
INTERVAL = 1.1  # seconds between requests (the limit is 1/s)
REFRESH_DAYS = 120
RETRY_ERRORS_AFTER = 86400

_throttle_lock = threading.Lock()
_last_request = [0.0]


def throttle() -> None:
    """Wait for our turn: one request every INTERVAL s across the whole process (the enricher and artist
    pages share it), so the two together never go over MusicBrainz's limit."""
    with _throttle_lock:
        wait = INTERVAL - (time.time() - _last_request[0])
        if wait > 0:
            time.sleep(wait)
        _last_request[0] = time.time()


def _get(session: requests.Session, path: str, params: dict) -> requests.Response:
    throttle()
    r = session.get(f"{API}/{path}", params={**params, "fmt": "json"}, timeout=20)
    if r.status_code == 503:  # rate limited: back off and try once more
        time.sleep(5)
        throttle()
        r = session.get(f"{API}/{path}", params={**params, "fmt": "json"}, timeout=20)
    return r


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
    return s


# --- traqfreq's stand-in, not vendored ---------------------------------------------------------------------
def enabled() -> bool:
    """TRAQFREQ_MUSICBRAINZ, read the way jimbo-dj reads MUSICBRAINZ (on unless 0, off, false or no)."""
    return os.environ.get("TRAQFREQ_MUSICBRAINZ", "1").strip().lower() not in ("0", "off", "false", "no")


# --- src/jimbodj/musicbrainz.py, continued ----------------------------------------------------------------
def _year(date: str | None) -> int | None:
    try:
        return int(date[:4]) if date and len(date) >= 4 else None
    except ValueError:
        return None


def _genres(*objs: dict) -> dict[str, int]:
    """Genres with their vote counts, merged from several MusicBrainz entities (highest count wins)."""
    out: dict[str, int] = {}
    for o in objs:
        for g in o.get("genres") or []:
            name = (g.get("name") or "").strip().lower()
            if name:
                out[name] = max(out.get(name, 0), int(g.get("count") or 0))
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def _artist_row(mbid: str, d: dict, now: int) -> tuple:
    life = d.get("life-span") or {}
    return (mbid, now, "ok", d.get("name"), d.get("type"), d.get("country"), (d.get("area") or {}).get("name"),
            (d.get("begin-area") or {}).get("name"), _year(life.get("begin")), _year(life.get("end")),
            json.dumps(_genres(d)))


def _release_row(mbid: str, d: dict, now: int) -> tuple:
    rg = d.get("release-group") or {}
    labels = []
    for li in d.get("label-info") or []:
        name = (li.get("label") or {}).get("name")
        if name and name not in labels and name != "[no label]":
            labels.append(name)
    return (mbid, now, "ok", d.get("title"), d.get("date"), d.get("country"), json.dumps(labels),
            rg.get("first-release-date") or d.get("date"), rg.get("primary-type"),
            json.dumps(rg.get("secondary-types") or []), json.dumps(_genres(rg, d)), rg.get("id") or "")


KINDS = {
    "artist": ("mb_artists", "artists", "genres+tags", _artist_row, 11),
    "release": ("mb_releases", "albums", "release-groups+genres+labels", _release_row, 12),
}


# Looked up again once, for a column added later: releases cached before group_mbid was kept.
_BACKFILL = {"release": " OR (c.status = 'ok' AND c.group_mbid IS NULL)"}


def todo(con: sqlite3.Connection, now: int | None = None) -> dict[str, list[str]]:
    now = now or int(time.time())
    out = {}
    for kind, (cache, src, *_rest) in KINDS.items():
        out[kind] = [r[0] for r in con.execute(
            f"SELECT DISTINCT s.mbid FROM {src} s LEFT JOIN {cache} c ON c.mbid = s.mbid WHERE s.mbid IS NOT NULL AND ("
            f"c.mbid IS NULL OR c.fetched_at < ? OR (c.status = 'error' AND c.fetched_at < ?){_BACKFILL.get(kind, '')}) "
            "ORDER BY c.fetched_at IS NOT NULL",
            (now - REFRESH_DAYS * 86400, now - RETRY_ERRORS_AFTER))]
    return out


def status(con: sqlite3.Connection) -> dict:
    q = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    return {
        "enabled": enabled(),
        "artists": {"with_id": q("SELECT COUNT(DISTINCT mbid) FROM artists WHERE mbid IS NOT NULL"),
                    "fetched": q("SELECT COUNT(*) FROM mb_artists WHERE status='ok'"),
                    "total": q("SELECT COUNT(*) FROM artists")},
        "albums": {"with_id": q("SELECT COUNT(DISTINCT mbid) FROM albums WHERE mbid IS NOT NULL"),
                   "fetched": q("SELECT COUNT(*) FROM mb_releases WHERE status='ok'"),
                   "total": q("SELECT COUNT(*) FROM albums")},
        "remaining": sum(len(v) for v in todo(con).values()),
        "last_fetched_at": q("SELECT MAX(m) FROM (SELECT MAX(fetched_at) m FROM mb_artists UNION ALL SELECT MAX(fetched_at) FROM mb_releases)"),
    }


def enrich(con: sqlite3.Connection, progress: Callable[[int, int, str], None] | None = None,
           should_stop: Callable[[], bool] | None = None, limit: int | None = None) -> dict:
    """Look up everything in todo(), one request every INTERVAL s. Artists first (fewer, and they fill in
    countries and genres for many albums at once)."""
    work = todo(con)
    items = [("artist", m) for m in work["artist"]] + [("release", m) for m in work["release"]]
    if limit is not None:
        items = items[:limit]
    session = _session()
    ok = missing = errors = 0
    for i, (kind, mbid) in enumerate(items):
        if should_stop and should_stop():
            break
        cache, _src, inc, to_row, ncols = KINDS[kind]
        now = int(time.time())
        try:
            r = _get(session, f"{kind}/{mbid}", {"inc": inc})
            if r.status_code == 404:
                row = (mbid, now, "missing") + (None,) * (ncols - 3)
                missing += 1
            else:
                r.raise_for_status()
                row = to_row(mbid, r.json(), now)
                ok += 1
        except (requests.RequestException, ValueError) as e:
            log.info("musicbrainz %s %s: %s", kind, mbid, e)
            row = (mbid, now, "error") + (None,) * (ncols - 3)
            errors += 1
        with con:
            if row[2] == "error" and con.execute(f"SELECT 1 FROM {cache} WHERE mbid=? AND status='ok'", (mbid,)).fetchone():
                pass  # a refresh that failed keeps what we had
            else:
                con.execute(f"INSERT OR REPLACE INTO {cache} VALUES ({', '.join('?' * ncols)})", row)
        if progress:
            progress(i + 1, len(items), f"{kind} {row[3] or mbid}")
    return {"looked_up": ok + missing + errors, "ok": ok, "missing": missing, "errors": errors, "left": len(items) - (ok + missing + errors)}
