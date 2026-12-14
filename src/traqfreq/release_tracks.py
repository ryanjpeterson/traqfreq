"""T47, P7 DISCOVER: missing tracks (docs/specs/p7-new-modules.md, "Built in T47").

Not in jimbo-dj: an owned album checked against its MusicBrainz release's track list. Plex gives each album the
MusicBrainz release it was tagged with (``albums.mbid``); jimbo-dj's enricher caches that release's title, date and
labels (``mb_releases``) but no track list. So traqfreq keeps its own cache, ``mb_release_tracks`` (library.sqlite,
traqfreq's table, own.SCHEMA), filled by its own job:

- **The ``release_tracks`` job** (traqfreq.discover, on traqfreq's scheduler, daily at ``TRAQFREQ_RELEASE_TRACKS``,
  05:30 by default): runs only while cut-over 8 (``discover``) is owned and MusicBrainz is on
  (``TRAQFREQ_MUSICBRAINZ``), as the ``releases`` job. Each live album's release that isn't cached, or was read more
  than ``REFRESH_DAYS`` ago, or failed more than a day ago, is read once (``release/<mbid>?inc=recordings``), through
  the vendored enricher's throttle (one request every 1.1 s across the process, shared with the enricher and the
  artist pages), within ``BUDGET`` seconds; what's left waits for the next run. It sends a release's MusicBrainz ID,
  nothing else. A read that fails keeps what was cached (as jimbo-dj's enricher). Every run is a ``runs`` row.
- **The comparison** (read-only, ``albums``): each album with a live track is one of: ``gaps`` (tracks on its release
  that the library hasn't got), ``complete``, ``no_match`` (Plex gave no MusicBrainz release: "no MusicBrainz
  match"), ``not_found`` (MusicBrainz has no release with that ID) or ``not_checked`` (the job hasn't read it yet). A
  release's track is owned when a live track of the album has the same title (jimbo-dj's ``norm_title``: without
  "(Remastered)", "[Live]" and the like), else the same disc and track number as a live track whose title matched none.

Reading never creates a table or the file: before the job has run, every album with an ID is ``not_checked``.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

import requests

from . import own
from .vendor import musicbrainz
from .vendor.jimbodj_history import norm_artist, norm_title

log = logging.getLogger(__name__)

TABLE = "mb_release_tracks"
REFRESH_DAYS = musicbrainz.REFRESH_DAYS  # as the enricher's releases: 120 days
RETRY_ERRORS_AFTER = musicbrainz.RETRY_ERRORS_AFTER  # a day
BUDGET = 50 * 60  # seconds a run may spend, as jimbo-dj's releases job
STATES = ("gaps", "complete", "no_match", "not_found", "not_checked")

RULES = {
    "albums": "each album with a live track: its MusicBrainz release (albums.mbid, from Plex) against the release's "
              "track list (mb_release_tracks, read by the release_tracks job). gaps: tracks on the release the library "
              "hasn't got; complete; no MusicBrainz match: Plex gave no release ID; not found: MusicBrainz has no "
              "release with that ID; not checked: the job hasn't read it yet",
    "gaps": "a track on the album's MusicBrainz release that no live track of the album matches: not the same title "
            "(jimbo-dj's norm_title, without \"(Remastered)\", \"[Live]\" and the like), nor the same disc and track "
            "number as a live track whose title matched none",
    "job": "the release_tracks job reads each album's release once (release/<mbid>?inc=recordings), one request every "
           "{interval} s, again after {days} days (a failed read after a day), only while cut-over 8 is owned and "
           "MusicBrainz is on",
}


# --- the cache -------------------------------------------------------------------------------------------------------

def _tracks(d: dict) -> list[dict]:
    """A release's track list from MusicBrainz's answer: disc, position, its printed number, title, recording, length."""
    out = []
    for i, m in enumerate(d.get("media") or [], 1):
        disc = m.get("position") or i
        for t in m.get("tracks") or []:
            rec = t.get("recording") or {}
            out.append({"disc": disc, "position": t.get("position"), "number": t.get("number"),
                        "title": t.get("title") or rec.get("title") or "", "recording": rec.get("id"),
                        "length_ms": t.get("length") or rec.get("length")})
    return out


def todo(con: sqlite3.Connection, now: int | None = None) -> list[str]:
    """The releases to read: every live album's MusicBrainz ID not cached, cached too long ago or failed a day ago;
    never read first."""
    now = now or int(time.time())
    return [r[0] for r in con.execute(
        f"SELECT DISTINCT a.mbid FROM albums a LEFT JOIN {TABLE} c ON c.mbid = a.mbid "
        "WHERE a.mbid IS NOT NULL AND a.mbid != '' AND EXISTS (SELECT 1 FROM tracks t WHERE t.album_key = a.album_key "
        "AND t.removed_at IS NULL) AND (c.mbid IS NULL OR c.fetched_at < ? OR (c.status = 'error' AND c.fetched_at < ?)) "
        "ORDER BY c.fetched_at IS NOT NULL, c.fetched_at, a.mbid",
        (now - REFRESH_DAYS * 86400, now - RETRY_ERRORS_AFTER))]


def refresh(con: sqlite3.Connection, budget: float = BUDGET, limit: int | None = None,
            should_stop: Callable[[], bool] | None = None) -> dict:
    """Read every release in todo(), one request every INTERVAL s (the enricher's throttle), until ``budget`` seconds
    have gone; writes mb_release_tracks on ``con`` (library.sqlite)."""
    con.executescript(own.SCHEMA_RELEASE_TRACKS)
    work = todo(con)
    if limit is not None:
        work = work[:limit]
    session = musicbrainz._session()
    t0 = time.time()
    ok = missing = errors = 0
    for mbid in work:
        if (should_stop and should_stop()) or time.time() - t0 > budget:
            break
        now = int(time.time())
        try:
            r = musicbrainz._get(session, f"release/{mbid}", {"inc": "recordings"})
            if r.status_code == 404:
                row = (mbid, now, "missing", None, None)
                missing += 1
            else:
                r.raise_for_status()
                d = r.json()
                row = (mbid, now, "ok", d.get("title"), json.dumps(_tracks(d)))
                ok += 1
        except (requests.RequestException, ValueError) as e:
            log.info("musicbrainz release tracks %s: %s", mbid, e)
            row = (mbid, now, "error", None, None)
            errors += 1
        with con:
            if row[2] == "error" and con.execute(f"SELECT 1 FROM {TABLE} WHERE mbid = ? AND status = 'ok'", (mbid,)).fetchone():
                pass  # a refresh that failed keeps what we had
            else:
                con.execute(f"INSERT OR REPLACE INTO {TABLE} VALUES (?, ?, ?, ?, ?)", row)
    looked = ok + missing + errors
    return {"looked_up": looked, "ok": ok, "missing": missing, "errors": errors, "left": len(work) - looked}


def cached(data_dir: Path) -> dict[str, dict]:
    """Every cached release (mbid → status, title, tracks, fetched_at), read-only; empty before the job made any."""
    p = own.path(data_dir) if data_dir is not None else None
    if p is None or not p.is_file():
        return {}
    con = sqlite3.connect(f"file:{quote(str(p.resolve()))}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (TABLE,)).fetchone():
            return {}
        return {r["mbid"]: {"status": r["status"], "title": r["title"], "fetched_at": r["fetched_at"],
                            "tracks": json.loads(r["tracks"]) if r["tracks"] else []}
                for r in con.execute(f"SELECT * FROM {TABLE}")}
    finally:
        con.close()


# --- the comparison ----------------------------------------------------------------------------------------------------

def _compare(release: list[dict], owned: list[dict]) -> tuple[list[dict], list[dict]]:
    """(the release's tracks, each with how it's owned, or not; the missing ones)."""
    left = list(owned)
    out = [{**t, "owned_by": None, "how": None} for t in release]
    for t in out:
        n = norm_title(t["title"])
        hit = next((o for o in left if norm_title(o["title"]) == n), None)
        if hit:
            t.update(owned_by=hit["rating_key"], how="title")
            left.remove(hit)
    for t in out:
        if t["owned_by"] is None:
            hit = next((o for o in left if (o["disc"] or 1) == t["disc"] and o["track_no"] == t["position"]), None)
            if hit:
                t.update(owned_by=hit["rating_key"], how="position")
                left.remove(hit)
    return out, [t for t in out if t["owned_by"] is None]


def wish_key(artist: str | None, title: str | None) -> str:
    """A missing track's wishlist key: its album's artist and its title, as a listen's match key."""
    return f"track:{norm_artist(artist)}|{norm_title(title)}"


def albums(conn: sqlite3.Connection, data_dir: Path) -> list[dict]:
    """Every album with a live track, checked against its release: gaps first (most missing first), then not
    checked, no match, not found and complete, each by artist and title."""
    cache = cached(data_dir)
    owned: dict[int, list[dict]] = {}
    for r in conn.execute("SELECT rating_key, title, disc, track_no, album_key FROM tracks WHERE removed_at IS NULL "
                          "ORDER BY album_key, disc, track_no, rating_key"):
        owned.setdefault(r["album_key"], []).append(dict(r))
    out = []
    for r in conn.execute("SELECT t.album_key, MIN(t.album) AS album, MIN(t.artist) AS artist, a.mbid AS mbid "
                          "FROM tracks t LEFT JOIN albums a ON a.album_key = t.album_key WHERE t.removed_at IS NULL "
                          "GROUP BY t.album_key"):
        mine = owned.get(r["album_key"], [])
        row = {"album_key": r["album_key"], "album": r["album"], "artist": r["artist"], "mbid": r["mbid"] or None,
               "tracks_owned": len(mine), "tracks_release": None, "missing": 0, "release_title": None,
               "checked_at": None, "tracks": None, "gaps": []}
        c = cache.get(r["mbid"]) if r["mbid"] else None
        if not r["mbid"]:
            row["state"] = "no_match"
        elif c is None or c["status"] == "error":
            row["state"] = "not_checked"
            row["checked_at"] = c and c["fetched_at"]
        elif c["status"] == "missing":
            row.update(state="not_found", checked_at=c["fetched_at"])
        else:
            tracks, gaps = _compare(c["tracks"], mine)
            row.update(state="gaps" if gaps else "complete", tracks_release=len(tracks), missing=len(gaps),
                       release_title=c["title"], checked_at=c["fetched_at"], tracks=tracks,
                       gaps=[{**g, "album_key": r["album_key"], "album": r["album"], "artist": r["artist"],
                              "mbid": r["mbid"], "wish": wish_key(r["artist"], g["title"])} for g in gaps])
        out.append(row)
    order = {s: i for i, s in enumerate(("gaps", "not_checked", "no_match", "not_found", "complete"))}
    return sorted(out, key=lambda a: (order[a["state"]], -a["missing"], (a["artist"] or "").lower(),
                                      (a["album"] or "").lower(), a["album_key"]))


def album_rows(conn: sqlite3.Connection, data_dir: Path, state: str | None = None) -> list[dict]:
    """PX: ``discover.albums``' rows: the albums in one state, or all."""
    if state is not None and state not in STATES:
        raise ValueError(f"state is one of {', '.join(STATES)}")
    return [a for a in albums(conn, data_dir) if state is None or a["state"] == state]


def gap_rows(conn: sqlite3.Connection, data_dir: Path, album_key: int | None = None) -> list[dict]:
    """PX: ``discover.gaps``' rows: every missing track (one album's, or all), album by album in release order."""
    return [g for a in albums(conn, data_dir) if album_key is None or a["album_key"] == album_key for g in a["gaps"]]


def summary(rows: list[dict]) -> dict:
    c = Counter(a["state"] for a in rows)
    return {"albums": len(rows), **{s: c.get(s, 0) for s in STATES}, "missing": sum(a["missing"] for a in rows)}
