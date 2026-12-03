"""jimbo-dj's saved playlists (store.py): how a row reads and how a slug finds it, copied unchanged at 1d8a7cb.
Not copied: save, sync, rename, set_in_plex, mark_stale, revive, delete, adopt (they write). ``ensure_schema``
is a stand-in that does nothing (the legacy database is read-only; jimbo-dj made the table).

T37 (cut-over 4) copies ``save`` and ``set_in_plex`` unchanged too: traqfreq.playlist_writes calls them on its own copy
in library.sqlite (vendor/db.connect), only once the playlists cut-over is owned. T38 copies ``sync`` (the Plex push)
unchanged: traqfreq.playlist_push calls it with no cover, and keeps traqfreq's playlist_servers in step beside it. T39 copies ``mark_stale`` unchanged: re-clustering marks the
clusters that are gone (traqfreq.playlist_jobs takes them off each server through playlist_push)."""
from __future__ import annotations

import json
import sqlite3
import time

from . import playlists, songs
from .config import Settings

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/store.py (SCHEMA, KINDS, _row, unique_slugs, slugs, resolve, get, by_title, listing; T37: save, set_in_plex; T38: sync; T39: mark_stale)"

# --- src/jimbodj/store.py --------------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS saved_playlists (
    id          INTEGER PRIMARY KEY,
    kind        TEXT NOT NULL,        -- mix | cluster | like | explore | blend | setlist | plex | history
    title       TEXT NOT NULL UNIQUE, -- the full Plex title, emoji included
    summary     TEXT,
    keys        TEXT NOT NULL,        -- JSON [rating_key] in play order
    source      TEXT,                 -- JSON: what made it (seed, blend parts, setlist, cluster id…)
    created_at  INTEGER NOT NULL,
    updated_at  INTEGER NOT NULL,
    in_plex     INTEGER NOT NULL DEFAULT 0,
    plex_key    INTEGER,              -- the Plex playlist's ratingKey while it's there
    pushed_at   INTEGER,
    plex_error  TEXT,
    stale       INTEGER NOT NULL DEFAULT 0,  -- a cluster that no longer exists, an old mix kind…
    stale_in_plex INTEGER                    -- it was in Plex when it went stale (so going back to an older run restores it)
);
"""

KINDS = {
    "mix": "Mix", "cluster": "Cluster", "like": "More like this", "explore": "Explore",
    "blend": "Genre blend", "setlist": "Setlist", "plex": "From Plex", "history": "From your history",
}

def _row(r: sqlite3.Row | None, tracks: bool = False) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    keys = json.loads(d.pop("keys") or "[]")
    d["source"] = json.loads(d["source"] or "{}")
    d["in_plex"], d["stale"] = bool(d["in_plex"]), bool(d["stale"])
    d["tracks"] = len(keys)
    if tracks:
        d["keys"] = keys
    return d


def unique_slugs(items: list[tuple[int, str]], reserved: tuple[str, ...] = ()) -> dict[int, str]:
    """(id, name) → id → a readable slug, unique: the oldest keeps "late-night-jazz", later ones get "-2"…
    A reserved slug (a path of its own) starts at "-2"."""
    out, seen = {}, dict.fromkeys(reserved, 1)
    for i, name in sorted(items):
        base = songs.slugify(name) or "playlist"
        n = seen.get(base, 0) + 1
        seen[base] = n
        out[i] = base if n == 1 else f"{base}-{n}"
    return out


def slugs(con) -> dict[int, str]:
    """Every saved playlist's slug, from its name without the emoji: /playlists/more-like-afi."""
    ensure_schema(con)
    return unique_slugs([(r[0], playlists.base_name(r[1])) for r in con.execute("SELECT id, title FROM saved_playlists")],
                        reserved=("new", "mixes", "blend", "setlist"))  # /playlists/new, and old /playlists/… paths that redirect


def resolve(con, ref: str | int) -> int | None:
    """A saved playlist's id from its slug (or an old numeric id)."""
    ref = str(ref)
    want = songs.squash(ref.lower())
    found = next((i for i, sl in slugs(con).items() if songs.squash(sl) == want), None)
    return found if found is not None else (int(ref) if ref.isdigit() else None)


def get(con, pid: int, tracks: bool = True) -> dict | None:
    ensure_schema(con)
    d = _row(con.execute("SELECT * FROM saved_playlists WHERE id=?", (pid,)).fetchone(), tracks)
    if d:
        d["slug"] = slugs(con).get(pid)
    return d


def by_title(con, title: str) -> dict | None:
    ensure_schema(con)
    return _row(con.execute("SELECT * FROM saved_playlists WHERE title=?", (title,)).fetchone(), True)


def listing(con, kind: str | None = None) -> list[dict]:
    ensure_schema(con)
    q = "SELECT * FROM saved_playlists" + (" WHERE kind=?" if kind else "") + " ORDER BY in_plex DESC, updated_at DESC"
    out, sl = [], slugs(con)
    for r in con.execute(q, (kind,) if kind else ()):
        d = _row(r, True)
        d["slug"] = sl.get(d["id"])
        d["preview"] = d.pop("keys")[:4]
        out.append(d)
    return out


# --- src/jimbodj/store.py (T37) ---------------------------------------------------------------------------
def save(con, s: Settings, kind: str, title: str, keys: list[int], summary: str = "", source: dict | None = None,
         in_plex: bool | None = None, default_in_plex: bool = False) -> dict:
    """Create or update by title. in_plex None keeps the current switch (new ones get default_in_plex)."""
    ensure_schema(con)
    title = playlists.full_title(s, title)
    keys = [int(k) for k in keys]
    if not keys:
        raise ValueError("no tracks")
    now = int(time.time())
    old = con.execute("SELECT id, in_plex FROM saved_playlists WHERE title=?", (title,)).fetchone()
    want = bool(old["in_plex"]) if (in_plex is None and old) else (default_in_plex if in_plex is None else in_plex)
    with con:
        if old:
            con.execute("UPDATE saved_playlists SET kind=?, summary=?, keys=?, source=?, updated_at=?, in_plex=?, stale=0 WHERE id=?",
                        (kind, summary, json.dumps(keys), json.dumps(source or {}), now, int(want), old["id"]))
            pid = old["id"]
        else:
            pid = con.execute("INSERT INTO saved_playlists (kind, title, summary, keys, source, created_at, updated_at, in_plex) "
                              "VALUES (?,?,?,?,?,?,?,?)",
                              (kind, title, summary, json.dumps(keys), json.dumps(source or {}), now, now, int(want))).lastrowid
    return get(con, pid)


def sync(con, server, s: Settings, pid: int, cover=None) -> dict:
    """Make Plex match the switch: push the tracks when on (and the cover, if given a callable
    cover(con, server, s, plex_key)), remove the playlist from Plex when off."""
    p = get(con, pid)
    try:
        if p["in_plex"]:
            r = playlists.push(server, s, p["title"], p["keys"], p["summary"] or "")
            if cover:
                r["cover"] = cover(con, server, s, r["rating_key"])
            with con:
                con.execute("UPDATE saved_playlists SET plex_key=?, pushed_at=?, plex_error=NULL WHERE id=?",
                            (r["rating_key"], int(time.time()), pid))
        else:
            gone = playlists.delete(server, s, p["title"])
            r = {"title": p["title"], "action": "removed" if gone else "not in Plex"}
            with con:
                con.execute("UPDATE saved_playlists SET plex_key=NULL, plex_error=NULL WHERE id=?", (pid,))
        return r
    except Exception as e:
        with con:
            con.execute("UPDATE saved_playlists SET plex_error=? WHERE id=?", (str(e)[:500], pid))
        raise


def set_in_plex(con, pid: int, on: bool) -> None:
    with con:
        con.execute("UPDATE saved_playlists SET in_plex=?, updated_at=? WHERE id=?", (int(on), int(time.time()), pid))


# --- src/jimbodj/store.py (T39) ---------------------------------------------------------------------------
def mark_stale(con, kind: str, keep_titles: set[str]) -> list[dict]:
    """Saved playlists of a kind that the latest run didn't make again (a cluster that's gone)."""
    ensure_schema(con)
    rows = [dict(r) for r in con.execute("SELECT id, title, in_plex FROM saved_playlists WHERE kind=? AND stale=0", (kind,))
            if r["title"] not in keep_titles]
    with con:
        for r in rows:
            con.execute("UPDATE saved_playlists SET stale=1, stale_in_plex=? WHERE id=?", (r["in_plex"], r["id"]))
    return rows


# --- traqfreq's stand-ins, not vendored -------------------------------------------------------------------
def ensure_schema(con: sqlite3.Connection) -> None:  # noqa: ARG001 - jimbo-dj creates the table; traqfreq only reads
    return None
