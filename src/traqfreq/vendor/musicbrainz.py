"""jimbo-dj's MusicBrainz enricher, for P6 cut-over 1 (T31, docs/specs/t29-cutovers.md): ``throttle``, ``_get``,
``_session``, ``_year``, ``_genres``, ``_artist_row``, ``_release_row``, ``KINDS``, ``_BACKFILL``, ``todo``, ``status`` and
``enrich`` with their constants, copied unchanged from jimbo-dj's musicbrainz.py at 1d8a7cb. Never edit the copies;
copy them again when jimbo-dj changes.

T45 (P7 DISCOVER) copies the rest unchanged: the artist pages and the name search (``PAGE_REFRESH_DAYS``,
``PAGE_VERSION``, ``MAX_RELEASE_GROUPS``, ``PAGE_SCHEMA``, ``_LINK_TYPES``, ``_link_label``, ``_page_data``,
``_ensure_page_schema``, ``cached_page``, ``artist_page``, ``find_artist``), which the vendored releases.py calls; they
write mb_artist_pages (cut-over 8, ``discover``) and mb_artist_names (cut-over 1), only through traqfreq.discover's
connection once ``discover`` is owned. Its name search sends an artist's name, the one lookup that isn't an ID. Stand-ins, marked below: ``USER_AGENT`` (traqfreq's name; MusicBrainz asks for a
descriptive one) and ``enabled`` (``TRAQFREQ_MUSICBRAINZ``, on unless 0/off/false/no, as jimbo-dj's MUSICBRAINZ).

Free and keyless, one request every INTERVAL s, the only lookups outside the tailnet in cut-over 1 besides Last.fm.
It sends MusicBrainz IDs that Plex gave, nothing else. It writes only mb_artists and mb_releases, through the
connection traqfreq.playlog hands it (vendor/db.connect: library.sqlite, only once ``plex`` is owned).
"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import threading
import time
from collections.abc import Callable

import requests

from .. import __version__

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/musicbrainz.py (throttle … enrich; T45: the artist pages and find_artist)"

# --- src/jimbodj/musicbrainz.py ---------------------------------------------------------------------------
log = logging.getLogger(__name__)

API = "https://musicbrainz.org/ws/2"
USER_AGENT = f"traqfreq/{__version__} ( https://github.com/ryanjpeterson/traqfreq )"  # stand-in: traqfreq's name
INTERVAL = 1.1  # seconds between requests (the limit is 1/s)
REFRESH_DAYS = 120
RETRY_ERRORS_AFTER = 86400
PAGE_REFRESH_DAYS = 30  # an artist page's links, members and discography
PAGE_VERSION = 2  # bump when _page_data changes, so cached pages are fetched again (2: every release type)
MAX_RELEASE_GROUPS = 1000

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


# --- src/jimbodj/musicbrainz.py, the artist pages (T45) ----------------------------------------------------
# --- Artist pages: links, members and the discography, fetched when a page opens ------------------

PAGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS mb_artist_pages (
    mbid        TEXT PRIMARY KEY,
    fetched_at  INTEGER NOT NULL,
    status      TEXT NOT NULL,     -- ok | missing | error
    data        TEXT               -- JSON: links, members, member_of, discography, life span, area…
);
CREATE TABLE IF NOT EXISTS mb_artist_names (
    name        TEXT PRIMARY KEY,  -- history.norm_artist(name)
    fetched_at  INTEGER NOT NULL,
    mbid        TEXT,              -- NULL: MusicBrainz has no confident match
    found_name  TEXT
);
"""

_LINK_TYPES = {"official homepage": "Website", "bandcamp": "Bandcamp", "wikidata": "Wikidata", "wikipedia": "Wikipedia",
               "discogs": "Discogs", "allmusic": "AllMusic", "last.fm": "Last.fm", "songkick": "Songkick",
               "youtube": "YouTube", "soundcloud": "SoundCloud", "free streaming": "Streaming", "streaming": "Streaming",
               "social network": "Social", "setlistfm": "setlist.fm", "lyrics": "Lyrics", "myspace": "Myspace"}


def _link_label(rel_type: str, url: str) -> str:
    host = re.sub(r"^https?://(www\.)?", "", url).split("/")[0]
    if rel_type in ("social network", "free streaming", "streaming", "purchase for download", "other databases"):
        return host.split(".")[-2].capitalize() if host.count(".") else host
    return _LINK_TYPES.get(rel_type, rel_type.capitalize())


def _page_data(d: dict, groups: list[dict]) -> dict:
    links, members, member_of = [], [], []
    seen = set()
    for rel in d.get("relations") or []:
        if rel.get("target-type") == "url":
            url = (rel.get("url") or {}).get("resource")
            if url and url not in seen:
                seen.add(url)
                links.append({"type": rel.get("type"), "label": _link_label(rel.get("type") or "", url), "url": url})
        elif rel.get("target-type") == "artist" and rel.get("type") == "member of band":
            a = rel.get("artist") or {}
            item = {"name": a.get("name"), "mbid": a.get("id"), "begin": _year(rel.get("begin")), "end": _year(rel.get("end")),
                    "ended": bool(rel.get("ended")), "roles": [x for x in rel.get("attributes") or [] if x not in ("original",)]}
            (members if rel.get("direction") == "backward" else member_of).append(item)
    life = d.get("life-span") or {}
    disco = sorted(({"mbid": g.get("id"), "title": g.get("title"), "first_release": g.get("first-release-date") or None,
                     "type": g.get("primary-type"), "secondary": g.get("secondary-types") or []} for g in groups),
                   key=lambda g: (g["first_release"] or "9999", g["title"] or ""))
    return {"name": d.get("name"), "disambiguation": d.get("disambiguation") or None, "type": d.get("type"),
            "country": d.get("country"), "area": (d.get("area") or {}).get("name"),
            "begin_area": (d.get("begin-area") or {}).get("name"), "begin": life.get("begin"), "end": life.get("end"),
            "ended": bool(life.get("ended")), "genres": _genres(d), "links": links,
            "members": sorted(members, key=lambda m: (m["ended"] or m["end"] is not None, m["begin"] or 9999)),
            "member_of": member_of, "discography": disco, "v": PAGE_VERSION}


def _ensure_page_schema(con: sqlite3.Connection) -> None:
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='mb_artist_names'").fetchone():
        con.executescript(PAGE_SCHEMA)


def cached_page(con: sqlite3.Connection, mbid: str) -> tuple[dict | None, int | None]:
    _ensure_page_schema(con)
    r = con.execute("SELECT fetched_at, status, data FROM mb_artist_pages WHERE mbid=?", (mbid,)).fetchone()
    if not r or r["status"] != "ok":
        return None, r["fetched_at"] if r else None
    return json.loads(r["data"]), r["fetched_at"]


def artist_page(con: sqlite3.Connection, mbid: str, fetch: bool = True, max_age_days: float = PAGE_REFRESH_DAYS) -> dict | None:
    """An artist's links (url-rels), members (artist-rels) and whole discography (a release-group browse:
    albums, EPs, singles, live, compilations…), cached in mb_artist_pages for `max_age_days` (the release
    watcher asks more often for artists you play a lot). A page from an older PAGE_VERSION counts as stale.
    Two or more requests through the shared throttle; a failed refresh keeps what we had."""
    data, at = cached_page(con, mbid)
    current = bool(data) and data.get("v", 1) >= PAGE_VERSION
    fresh = at and time.time() - at < (max_age_days * 86400 if current else 0 if data else RETRY_ERRORS_AFTER)
    if fresh or not fetch or not enabled():
        return data
    session = _session()
    now = int(time.time())
    try:
        r = _get(session, f"artist/{mbid}", {"inc": "url-rels+artist-rels+genres"})
        if r.status_code == 404:
            with con:
                con.execute("INSERT OR REPLACE INTO mb_artist_pages VALUES (?,?,?,NULL)", (mbid, now, "missing"))
            return None
        r.raise_for_status()
        d = r.json()
        groups, offset = [], 0
        while True:
            g = _get(session, "release-group", {"artist": mbid, "limit": 100, "offset": offset})
            g.raise_for_status()
            body = g.json()
            groups += body.get("release-groups") or []
            offset += 100
            if offset >= int(body.get("release-group-count") or 0) or offset >= MAX_RELEASE_GROUPS:
                break
        data = _page_data(d, groups)
        with con:
            con.execute("INSERT OR REPLACE INTO mb_artist_pages VALUES (?,?,?,?)", (mbid, now, "ok", json.dumps(data)))
        return data
    except (requests.RequestException, ValueError) as e:
        log.info("musicbrainz artist page %s: %s", mbid, e)
        if data is None:
            with con:
                con.execute("INSERT OR REPLACE INTO mb_artist_pages VALUES (?,?,?,NULL)", (mbid, now, "error"))
        return data


def find_artist(con: sqlite3.Connection, name: str, fetch: bool = True) -> str | None:
    """An artist's MBID by name, for artists only in the history (or without an ID in Plex). Only a
    confident match counts: the same name (normalised) with a search score of 90 or more. Cached, a miss too."""
    from .history import norm_artist
    _ensure_page_schema(con)
    key = norm_artist(name)
    if not key:
        return None
    r = con.execute("SELECT fetched_at, mbid FROM mb_artist_names WHERE name=?", (key,)).fetchone()
    if r and time.time() - r["fetched_at"] < PAGE_REFRESH_DAYS * 86400:
        return r["mbid"]
    if not fetch or not enabled():
        return r["mbid"] if r else None
    try:
        q = name.replace('"', "")
        res = _get(_session(), "artist", {"query": f'artist:"{q}" OR alias:"{q}"', "limit": 8})
        res.raise_for_status()
        found = None
        for a in res.json().get("artists") or []:
            names = [a.get("name"), a.get("sort-name")] + [x.get("name") for x in a.get("aliases") or []]
            if int(a.get("score") or 0) >= 90 and any(norm_artist(n) == key for n in names if n):
                found = a
                break
    except (requests.RequestException, ValueError) as e:
        log.info("musicbrainz search %r: %s", name, e)
        return r["mbid"] if r else None
    with con:
        con.execute("INSERT OR REPLACE INTO mb_artist_names VALUES (?,?,?,?)",
                    (key, int(time.time()), found.get("id") if found else None, found.get("name") if found else None))
    return found.get("id") if found else None
