"""jimbo-dj's play log writers, for P6 cut-over 1 (T31, docs/specs/t29-cutovers.md): ``rematch``, ``dedupe``,
``_title_part``, ``_insert``, ``_finish_import``, ``import_plex``, ``import_lastfm_api`` and ``_bump``, with the constants
they use (EARLIEST, PLEX_HISTORY_VERSION, MATCH_VERSION, DAY, LASTFM_API), copied unchanged from jimbo-dj's
history.py at 1d8a7cb. Never edit the copies; copy them again when jimbo-dj changes.

What they call comes from the copies already here (vendor/jimbodj_history.py: MIN_PLAY_MS, DEDUPE_SECONDS, PRIORITY,
REPEAT_SECONDS, window_sql, match_key, norm_title; vendor/songs.py: Index, is_live) or from stand-ins: ``ensure_schema``
(vendor/history.py, does nothing: the copy made the tables with jimbo-dj's schema), ``db.get_meta``/``set_meta``
(vendor/db.py, copies) and ``statcache.forget`` (vendor/statcache.py: traqfreq's caches key on meta history_version,
which ``_bump`` sets).

They write the connection they're given. traqfreq hands them only ``db.connect(own.path(...))``, which opens
library.sqlite and refuses unless the ``plex`` cut-over is owned (traqfreq.playlog is the only caller). jimbo-dj's
database is never written. Plex is read with GET only (vendor/plexserver.py ``history``); Last.fm through its free
API, throttled as jimbo-dj throttles it.
"""
from __future__ import annotations

import datetime as dt
import sqlite3
import time
from collections import defaultdict
from collections.abc import Callable, Iterable

from .history import ensure_schema  # noqa: F401 - stand-in (does nothing)
from .jimbodj_history import (DEDUPE_SECONDS, MIN_PLAY_MS, PRIORITY, REPEAT_SECONDS,  # noqa: F401 - copies
                              match_key, norm_title, window_sql)

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/history.py (rematch, dedupe, _title_part, _insert, _finish_import, import_plex, import_lastfm_api, _bump)"

# --- src/jimbodj/history.py -------------------------------------------------------------------------------
EARLIEST = 1_000_000_000  # 2001: Last.fm exports some old scrobbles with no date (uts 0 or 1); those are dropped
PLEX_HISTORY_VERSION = "2"  # 2: Plex plays start at viewedAt (1 subtracted the track's length)
MATCH_VERSION = "3"  # 2: a play that names its album or a live take counts for that copy of the song;
# 3: keys keep letters in every script, and punctuation-only names keep a key (listens.match_key recomputed)
DAY = 86400


def rematch(con: sqlite3.Connection) -> dict:
    """Match every distinct (artist, title) heard to a library copy of the song (the album artist or the
    track artist). listen_matches holds each song's default copy: the original over a compilation, single or
    live take, then the most played. A play that says which copy it was gets that one in listens.rating_key
    (Plex plays always know): one on an album the library has (Spotify's "Sing the Sorrow"), or a live
    play ("Girls Not Grey - Live", or on a live album) the live copy — so the history counts the studio
    track and the live take apart, while pages put them together as one song (songs.py)."""
    from . import songs
    ensure_schema(con)
    idx = songs.Index(con)
    lib: dict[str, list[dict]] = defaultdict(list)
    for t in idx.tracks.values():
        for artist in {t["artist"], t["track_artist"]} - {None, ""}:
            lib[match_key(artist, t["title"])].append(t)

    def pick(cands: list[dict], album: str | None, title: str | None) -> int:
        an = norm_title(album)
        same = [t for t in cands if an and norm_title(t["album"]) == an]
        live = songs.is_live(title, album)
        pool = same or [t for t in cands if (t["kind"] == "live") == live] or cands
        return min(pool, key=lambda t: (t["rank"], -(t["view_count"] or 0), t["rating_key"]))["rating_key"]

    keys = [r[0] for r in con.execute("SELECT DISTINCT match_key FROM listens")]
    rows = [(k, pick(lib[k], None, None) if k in lib else None) for k in keys]
    default = dict(rows)
    exact = []  # (rating_key, match_key, album, title) where the play names a copy other than the default
    for r in con.execute("SELECT DISTINCT match_key, album, title FROM listens WHERE source != 'plex'"):
        cands = lib.get(r["match_key"])
        if cands and len(cands) > 1:
            rk = pick(cands, r["album"], r["title"])
            if rk != default[r["match_key"]]:
                exact.append((rk, r["match_key"], r["album"], r["title"]))
    with con:
        con.execute("DELETE FROM listen_matches")
        con.executemany("INSERT INTO listen_matches VALUES (?, ?)", rows)
        con.execute("UPDATE listens SET rating_key=NULL WHERE source != 'plex' AND rating_key IS NOT NULL")
        con.executemany("UPDATE listens SET rating_key=? WHERE source != 'plex' AND match_key=? AND album IS ? AND title IS ?", exact)
    matched = sum(1 for _, rk in rows if rk)
    _bump(con)
    return {"songs": len(rows), "matched": matched, "versions": len(exact)}


def dedupe(con: sqlite3.Connection) -> int:
    """Count each play once (see the module doc): too short isn't a play; a source's own repeat within
    REPEAT_SECONDS isn't counted again; then each source in PRIORITY order wins over the ones after it.
    Returns how many listens are set aside as another play's duplicate."""
    with con:
        con.execute("DELETE FROM listens WHERE started_at < ?", (EARLIEST,))
        con.execute("UPDATE listens SET dup_of=NULL, counted = CASE WHEN COALESCE(ms_played, ?) < ? THEN 0 ELSE 1 END",
                    (MIN_PLAY_MS, MIN_PLAY_MS))
        con.execute(
            "UPDATE listens SET counted=0, dup_of=source WHERE counted=1 AND EXISTS (SELECT 1 FROM listens x "
            "WHERE x.source=listens.source AND x.match_key=listens.match_key AND x.id < listens.id "
            "AND x.started_at BETWEEN listens.started_at - ? AND listens.started_at + ?)", (REPEAT_SECONDS, REPEAT_SECONDS))
        sources = [r[0] for r in con.execute("SELECT DISTINCT source FROM listens")]
        order = [x for x in PRIORITY if x in sources] + sorted(set(sources) - set(PRIORITY))
        for i, winner in enumerate(order):
            for loser in order[i + 1:]:
                w = f"MAX({window_sql(loser)}, {window_sql(winner).replace('listens.', 'w.')})"
                con.execute(
                    "UPDATE listens SET counted=0, dup_of=? WHERE source=? AND counted=1 AND EXISTS (SELECT 1 FROM listens w "
                    f"WHERE w.source=? AND w.counted=1 AND w.match_key=listens.match_key "
                    f"AND w.started_at BETWEEN listens.started_at - {w} AND listens.started_at + {w})", (winner, loser, winner))
    return con.execute("SELECT COUNT(*) FROM listens WHERE dup_of IS NOT NULL").fetchone()[0]


def _title_part(mk: str) -> str:
    return mk.split("|", 1)[1] if "|" in mk else ""


def _insert(con: sqlite3.Connection, source: str, rows: Iterable[dict]) -> tuple[int, int]:
    """Add a source's listens. Reading the same file, export or Plex history again adds nothing:
    - the same source, start second and artist + title is the same listen (the table's UNIQUE key);
    - so is the same source, start second and title under another artist name (an artist renamed in Plex,
      a scrobble corrected on Last.fm, an Apple Music artist filled in differently);
    - for Plex, the same library track (uri plex:<key>) at the same moment, or exactly an hour off (a play
      read once on each side of a daylight-saving change).
    Two different songs that start in the same second (an album scrobbled at once) are both kept."""
    seen: set[tuple[int, str]] = set()
    plex_seen: set[tuple[str, int]] = set()
    for started, mk, uri in con.execute("SELECT started_at, match_key, uri FROM listens WHERE source=?", (source,)):
        if t := _title_part(mk):
            seen.add((started, t))
        if source == "plex" and uri:
            plex_seen.add((uri, started))
    before = con.execute("SELECT COUNT(*) FROM listens WHERE source=?", (source,)).fetchone()[0]
    n = 0
    batch = []
    sql = ("INSERT OR IGNORE INTO listens (source, started_at, ms_played, artist, title, album, uri, "
           "match_key, rating_key) VALUES (?,?,?,?,?,?,?,?,?)")
    with con:
        for r in rows:
            n += 1
            if not r.get("started_at") or r["started_at"] < EARLIEST:
                continue
            started = int(r["started_at"])
            mk = match_key(r.get("artist"), r.get("title"))
            t = _title_part(mk)
            if t and (started, t) in seen:
                continue
            uri = r.get("uri")
            if source == "plex" and uri:
                if any((uri, started + d) in plex_seen for d in (0, -3600, 3600)):
                    continue
                plex_seen.add((uri, started))
            if t:
                seen.add((started, t))
            batch.append((source, started, r.get("ms_played"), r.get("artist"), r.get("title"), r.get("album"),
                          uri, mk, r.get("rating_key")))
            if len(batch) >= 5000:
                con.executemany(sql, batch)
                batch = []
        if batch:
            con.executemany(sql, batch)
    after = con.execute("SELECT COUNT(*) FROM listens WHERE source=?", (source,)).fetchone()[0]
    return n, after - before


def _finish_import(con: sqlite3.Connection, source: str, n: int, added: int, note: str = "") -> dict:
    dupes = dedupe(con)
    m = rematch(con)
    with con:
        con.execute("INSERT INTO history_imports (source, at, rows, added, note) VALUES (?,?,?,?,?)",
                    (source, int(time.time()), n, added, note))
    return {"source": source, "rows": n, "added": added, "duplicates": dupes, **m}


def import_plex(con: sqlite3.Connection, server, section) -> dict:
    """Plex's own play history for the music library, from the last listen we have on."""
    from .db import get_meta, set_meta
    ensure_schema(con)
    if get_meta(con, "plex_history_version") != PLEX_HISTORY_VERSION:
        with con:  # read it all again with the corrected start times
            con.execute("DELETE FROM listens WHERE source='plex'")
            set_meta(con, "plex_history_version", PLEX_HISTORY_VERSION)
    last = con.execute("SELECT MAX(started_at) FROM listens WHERE source='plex'").fetchone()[0]
    since = dt.datetime.fromtimestamp(last - DAY) if last else None
    items = server.history(librarySectionID=section.key, mindate=since)
    keys = {r[0]: r for r in con.execute("SELECT rating_key, duration_ms, album FROM tracks")}

    def rows():
        for h in items:
            if getattr(h, "type", None) != "track" or not getattr(h, "viewedAt", None):
                continue
            rk = int(h.ratingKey) if h.ratingKey else None
            t = keys.get(rk)
            # viewedAt is about when the play started (checked against Plexamp's Last.fm scrobbles).
            dur = (t["duration_ms"] if t and t["duration_ms"] else 210_000)
            raw = getattr(h, "_data", None)
            raw = raw.attrib.get("viewedAt") if raw is not None else None
            # The raw epoch, not plexapi's local datetime, so a change of TZ can't move a play and read it twice.
            started = int(raw) if raw and str(raw).isdigit() else h.viewedAt.timestamp()
            yield {"started_at": started, "ms_played": dur, "artist": h.grandparentTitle,
                   "title": h.title, "album": t["album"] if t else getattr(h, "parentTitle", None), "uri": f"plex:{rk}",
                   "rating_key": rk}

    n, added = _insert(con, "plex", rows())
    return _finish_import(con, "plex", n, added)


LASTFM_API = "https://ws.audioscrobbler.com/2.0/"


def import_lastfm_api(con: sqlite3.Connection, user: str, api_key: str, progress: Callable[[int, int], None] | None = None) -> dict:
    """Scrobbles from the Last.fm API (free; an API key and a username), from the newest one we have on."""
    import requests

    ensure_schema(con)
    last = con.execute("SELECT MAX(started_at) FROM listens WHERE source='lastfm'").fetchone()[0]
    params = {"method": "user.getrecenttracks", "user": user, "api_key": api_key, "format": "json", "limit": 200,
              **({"from": int(last) + 1} if last else {})}
    page, pages, got = 1, 1, []
    sess = requests.Session()
    sess.headers["User-Agent"] = "jimbo-dj (self-hosted)"
    while page <= pages:
        for attempt in range(4):
            r = sess.get(LASTFM_API, params={**params, "page": page}, timeout=30)
            if r.status_code < 500:
                break
            time.sleep(2 ** attempt)
        body = r.json()
        if "error" in body:
            raise RuntimeError(f"Last.fm: {body.get('message', body['error'])}")
        rt = body.get("recenttracks", {})
        pages = int(rt.get("@attr", {}).get("totalPages", 1) or 1)
        tracks = rt.get("track", [])
        for t in tracks if isinstance(tracks, list) else [tracks]:
            if t.get("@attr", {}).get("nowplaying") or not t.get("date"):
                continue
            got.append({"started_at": int(t["date"]["uts"]), "artist": (t.get("artist") or {}).get("#text"),
                        "title": t.get("name"), "album": (t.get("album") or {}).get("#text") or None,
                        "uri": t.get("mbid") or None})
        if progress:
            progress(page, pages)
        page += 1
        time.sleep(0.25)  # Last.fm asks for no more than 5 requests a second
    n, added = _insert(con, "lastfm", got)
    return _finish_import(con, "lastfm", n, added, f"user {user}")


def _bump(con: sqlite3.Connection) -> None:
    from . import statcache
    from .db import set_meta
    with con:
        set_meta(con, "history_version", str(time.time()))
    statcache.forget()  # the next read of a stats page sees it's stale and rebuilds it in the background
