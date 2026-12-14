"""T47, P7 DISCOVER: the wishlist (docs/specs/p7-new-modules.md, "Built in T47").

Not in jimbo-dj. traqfreq's own table in library.sqlite (``wishlist``, own.SCHEMA): artists, albums and tracks you want,
added from DISCOVER's three lists (played not owned, missing tracks, new releases). Nothing is fetched: FETCH (P7, later)
reads it.

**Every change is logged with its reason and can be undone (B1).** Each add, remove and undo is a ``wishlist_log`` row
(the item before and after) and a ``runs`` row (job ``wishlist``) with its note, reason and how to undo it. An undo puts
the item back as it was before that change, and is a change of its own (it can be undone too); it is refused when the item
has changed since (undo the later change first) or the change was already undone.

An item's key is what it is, not how it was spelled: ``artist:<norm_artist>``, ``album:<norm_artist>|<norm_title>``,
``track:<norm_artist>|<norm_title>`` (jimbo-dj's normalisation, as a listen's match key), so the same album wished for from
played not owned and from a new release is one item. Reading never creates the file or a table.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from urllib.parse import quote

from . import own
from .playlog import StepRefused
from .vendor.jimbodj_history import norm_artist, norm_title

JOB = "wishlist"
KINDS = ("artist", "album", "track")
ORIGINS = ("unowned", "gaps", "releases")  # played not owned, missing tracks, new releases
ACTIONS = ("add", "remove", "undo")
COLUMNS = ("key", "kind", "artist", "title", "album", "mbid", "origin", "listed", "added_at", "reason", "changed_at")
RULES = {
    "wishlist": "the artists, albums and tracks on the wishlist (traqfreq's wishlist table), newest first; each added "
                "from played not owned, missing tracks or a new release, with its reason. Nothing is fetched: FETCH "
                "reads it later",
    "changes": "every add, remove and undo (wishlist_log), newest first, each with its reason and the item before and "
               "after; an undo puts the item back as it was before the change it undoes",
}

_lock = threading.Lock()


class BadRequest(ValueError):
    """Not a wishlist item, or no such change."""


def key_of(kind: str, artist: str | None, title: str | None = None) -> str:
    if kind not in KINDS:
        raise BadRequest(f"kind is one of {', '.join(KINDS)}")
    if not norm_artist(artist):
        raise BadRequest("an artist is required")
    if kind == "artist":
        return f"artist:{norm_artist(artist)}"
    if not norm_title(title):
        raise BadRequest(f"a {kind} needs its title")
    return f"{kind}:{norm_artist(artist)}|{norm_title(title)}"


def describe(row: dict) -> str:
    """An item in words: "Night Ferry by The Paper Lanterns"."""
    return row["artist"] if row["kind"] == "artist" else f"{row['title']} by {row['artist']}"


# --- reading -----------------------------------------------------------------------------------------------------------

def _ro(data_dir: Path) -> sqlite3.Connection | None:
    p = own.path(data_dir) if data_dir is not None else None
    if p is None or not p.is_file():
        return None
    con = sqlite3.connect(f"file:{quote(str(p.resolve()))}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'wishlist'").fetchone():
        con.close()
        return None
    return con


def items(data_dir: Path, kind: str | None = None, origin: str | None = None) -> list[dict]:
    """PX: ``discover.wishlist``' rows: what's on the wishlist now, newest first."""
    if kind is not None and kind not in KINDS:
        raise ValueError(f"kind is one of {', '.join(KINDS)}")
    if origin is not None and origin not in ORIGINS:
        raise ValueError(f"origin is one of {', '.join(ORIGINS)}")
    con = _ro(data_dir)
    if con is None:
        return []
    try:
        rows = [dict(r) for r in con.execute("SELECT * FROM wishlist WHERE listed = 1 ORDER BY added_at DESC, key")]
    finally:
        con.close()
    return [{**r, "listed": True} for r in rows
            if (kind is None or r["kind"] == kind) and (origin is None or r["origin"] == origin)]


def listed_keys(data_dir: Path) -> list[str]:
    return [r["key"] for r in items(data_dir)]


def _log_row(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["before"] = json.loads(d["before"]) if d["before"] else None
    d["after"] = json.loads(d["after"]) if d["after"] else None
    item = d["after"] or d["before"] or {}
    d["kind"], d["what"] = item.get("kind"), describe(item) if item else d["key"]
    return d


def changes(data_dir: Path, action: str | None = None) -> list[dict]:
    """PX: ``discover.wishlist_changes``' rows: every add, remove and undo, newest first."""
    if action is not None and action not in ACTIONS:
        raise ValueError(f"action is one of {', '.join(ACTIONS)}")
    con = _ro(data_dir)
    if con is None:
        return []
    try:
        return [_log_row(r) for r in con.execute(
            "SELECT * FROM wishlist_log" + (" WHERE action = ?" if action else "") + " ORDER BY id DESC",
            (action,) if action else ())]
    finally:
        con.close()


# --- changing it, logged -------------------------------------------------------------------------------------------------

def _reason(reason: str | None) -> str:
    if not (reason or "").strip():
        raise StepRefused("a reason is required")
    return reason.strip()


def _row(con: sqlite3.Connection, key: str) -> dict | None:
    r = con.execute("SELECT * FROM wishlist WHERE key = ?", (key,)).fetchone()
    return dict(r) if r else None


def _put(con: sqlite3.Connection, row: dict | None, key: str) -> None:
    if row is None:
        con.execute("DELETE FROM wishlist WHERE key = ?", (key,))
    else:
        con.execute(f"INSERT OR REPLACE INTO wishlist ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
                    [row[c] for c in COLUMNS])


def _change(settings, key: str, before: dict | None, after: dict | None, action: str, reason: str, note: str,
            undoes: int | None = None) -> dict:
    """Write the item as ``after``, log the change (wishlist_log and runs) in one go."""
    t0 = time.time()
    con = own.connect(settings.data_dir)
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            now = _row(con, key)
            if now != before:
                raise StepRefused("the wishlist changed meanwhile; try again")
            _put(con, after, key)
            cur = con.execute("INSERT INTO wishlist_log (at, key, action, reason, before, after, undoes) "
                              "VALUES (?, ?, ?, ?, ?, ?, ?)",
                              (t0, key, action, reason, json.dumps(before, sort_keys=True) if before else None,
                               json.dumps(after, sort_keys=True) if after else None, undoes))
            log_id = cur.lastrowid
            if undoes is not None:
                con.execute("UPDATE wishlist_log SET undone_by = ? WHERE id = ?", (log_id, undoes))
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
    finally:
        con.close()
    undo = (f"Undo it: DISCOVER → Wishlist → Changes, change #{log_id}, or POST /api/discover/wishlist/undo/{log_id} "
            "{\"reason\": …}.")
    run_id = own.log_run(settings.data_dir, JOB, t0, True,
                         {"change": log_id, "action": action, "key": key, "undoes": undoes}, note, reason, undo)
    con = own.connect(settings.data_dir)
    try:
        con.execute("UPDATE wishlist_log SET run_id = ? WHERE id = ?", (run_id, log_id))
    finally:
        con.close()
    return {"ok": True, "change": log_id, "run_id": run_id, "key": key, "action": action, "note": note,
            "item": after, "undoes": undoes}


def add(settings, item: dict, reason: str | None) -> dict:
    """Add an artist, album or track (``{kind, artist, title?, album?, mbid?, origin}``) with a reason. Refused when
    it's on the wishlist already."""
    reason = _reason(reason)
    kind = item.get("kind")
    key = key_of(kind, item.get("artist"), item.get("title"))
    origin = item.get("origin")
    if origin not in ORIGINS:
        raise BadRequest(f"origin is one of {', '.join(ORIGINS)}")
    with _lock:
        before = current(settings, key)
        if before and before["listed"]:
            raise StepRefused(f"{describe(before)} is on the wishlist already")
        now = time.time()
        after = {"key": key, "kind": kind, "artist": str(item["artist"]).strip(),
                 "title": (str(item.get("title")).strip() or None) if kind != "artist" and item.get("title") else None,
                 "album": (str(item["album"]).strip() or None) if item.get("album") else None,
                 "mbid": (str(item["mbid"]).strip() or None) if item.get("mbid") else None,
                 "origin": origin, "listed": 1, "added_at": now, "reason": reason, "changed_at": now}
        return _change(settings, key, before, after, "add", reason, f"Added {describe(after)} to the wishlist.")


def remove(settings, key: str, reason: str | None) -> dict:
    """Take an item off the wishlist, with a reason. Refused when it isn't on it."""
    reason = _reason(reason)
    with _lock:
        before = current(settings, key)
        if not before or not before["listed"]:
            raise StepRefused(f"{key} isn't on the wishlist")
        after = {**before, "listed": 0, "changed_at": time.time()}
        return _change(settings, key, before, after, "remove", reason, f"Took {describe(before)} off the wishlist.")


def undo(settings, change_id: int, reason: str | None) -> dict:
    """Undo one change: the item goes back to what it was before it. Refused when already undone or when the item has
    changed since."""
    reason = _reason(reason)
    with _lock:
        log = {c["id"]: c for c in changes(settings.data_dir)}
        c = log.get(int(change_id))
        if c is None:
            raise BadRequest(f"no wishlist change #{change_id}")
        if c["undone_by"]:
            raise StepRefused(f"change #{change_id} was undone already (by #{c['undone_by']})")
        now = current(settings, c["key"])
        if now != c["after"]:
            raise StepRefused(f"{c['what']} has changed since #{change_id}: undo the later change first")
        restore = c["before"]
        if restore is not None:
            restore = {**restore, "changed_at": time.time()}
        word = "back on" if restore and restore["listed"] else "off"
        note = f"Undid #{change_id}: {c['what']} is {word} the wishlist" + ("" if restore else " (never on it before)") + "."
        return _change(settings, c["key"], now, restore, "undo", reason, note, undoes=int(change_id))


def current(settings, key: str) -> dict | None:
    """The item's row as it is now (on the list or not), or None if it was never wished for."""
    p = own.path(settings.data_dir)
    if not p.is_file():
        return None
    con = own.connect(settings.data_dir)
    try:
        return _row(con, key)
    finally:
        con.close()


def page(data_dir: Path, limit: int = 50) -> dict:
    """``GET /api/discover/wishlist``: what's on it, its counts by kind and where they came from, the newest changes."""
    rows = items(data_dir)
    log = changes(data_dir)
    return {"items": rows, "total": len(rows),
            "kinds": {k: sum(r["kind"] == k for r in rows) for k in KINDS},
            "origins": {o: sum(r["origin"] == o for r in rows) for o in ORIGINS},
            "changes": log[:limit], "changes_total": len(log),
            "actions": {a: sum(c["action"] == a for c in log) for a in ACTIONS},
            "rules": RULES}
