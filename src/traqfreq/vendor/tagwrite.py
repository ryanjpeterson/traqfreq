"""jimbo-dj's Fix in Plex (tagwrite.py), copied unchanged at 1d8a7cb: the whole file since T40.

Fix in Plex writes albums' genre tags to Plex and logs each batch in ``tag_edits`` (and the files' in
``tag_file_edits``). T22 copied the preview (``FIXABLE``, ``DEFAULT``, ``stamp``, ``_dedupe``, ``proposal``, ``plan``);
T40 (P6 cut-over 5, ``tags``) copies the rest unchanged: ``SCHEMA``, ``ensure``, ``apply``, ``undo``, ``batches``
and the file parts. traqfreq calls them only from ``traqfreq.tagfix``, on library.sqlite once the ``tags`` cut-over
is owned, over ``push_clients.PlexAlbumGenres`` (a stand-in for the plexapi album that can write nothing but an
album's genre field). Since T41 a batch can change the files' genre tags too (``files=True``), only with the music
mount read and write (``MUSIC_MOUNT_MODE=rw``), the files previewed and checked first, through ``tagfix``'s guarded
writer (only a file and the genres its preview named); otherwise the reader and writer refuse.

One line differs from jimbo-dj: the import. jimbo-dj's ``from .tags import KINDS, norm`` is its tags.py, which is
vendor/jimbodj_tags.py here (vendor/tags.py is only the stand-in ``get``). ``from . import filetags`` inside the
copies is vendor/filetags.py, jimbo-dj's whole filetags.py since T41.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Callable

from .jimbodj_tags import KINDS, norm

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/tagwrite.py (the whole file)"

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS tag_edits (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    batch       TEXT NOT NULL,
    album_key   INTEGER NOT NULL,
    title       TEXT,
    artist      TEXT,
    kinds       TEXT,              -- JSON [issue kind] this batch fixed
    before      TEXT NOT NULL,     -- JSON [tag] in Plex before
    after       TEXT NOT NULL,     -- JSON [tag] in Plex after
    was_locked  INTEGER NOT NULL DEFAULT 0,
    applied_at  INTEGER NOT NULL,
    undone_at   INTEGER,
    error       TEXT
);
CREATE INDEX IF NOT EXISTS tag_edits_batch ON tag_edits(batch);
CREATE TABLE IF NOT EXISTS tag_file_edits (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    batch       TEXT NOT NULL,
    album_key   INTEGER NOT NULL,
    rating_key  INTEGER NOT NULL,
    path        TEXT NOT NULL,
    before      TEXT NOT NULL,     -- JSON [genre] in the file before
    after       TEXT NOT NULL,
    applied_at  INTEGER NOT NULL,
    undone_at   INTEGER
);
CREATE INDEX IF NOT EXISTS tag_file_edits_batch ON tag_file_edits(batch);
"""
# What can be fixed, in the order the page offers them. "niche" and "untagged" need a person to decide.
FIXABLE = ["broad", "spelling", "case", "split", "junk"]
DEFAULT = ["broad"]


_READ_ONLY = ("read-only", "read only", "readonly", "erofs", "permission denied", "not writable", "operation not permitted")


def read_only(why: str | None) -> bool:
    """Does this failure say something couldn't be written (a read-only mount or file system, no permission)?"""
    w = (why or "").lower()
    return any(x in w for x in _READ_ONLY)


def ensure(con) -> None:
    con.executescript(SCHEMA)


def stamp(con):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='tag_edits'").fetchone():
        return None
    a, u = con.execute("SELECT MAX(applied_at), MAX(undone_at) FROM tag_edits").fetchone()
    return max(a or 0, u or 0) or None


def _dedupe(tags: list[str]) -> list[str]:
    seen, out = set(), []
    for t in tags:
        if t and norm(t) not in seen:
            seen.add(norm(t))
            out.append(t)
    return out


def proposal(row: dict, kinds: list[str]) -> tuple[list[str], list[dict]]:
    """An audited album row (tags.Library.albums) → (its Plex tags after the fixes of these kinds, the changes)."""
    before = [t["name"] for t in row["tags"]]
    after = list(before)
    changes = []
    for i in row["issues"]:
        if i["kind"] not in kinds:
            continue
        if i["op"] == "rename" and i["tag"] in after:
            at = after.index(i["tag"])
            after[at:at + 1] = i["to"]
            changes.append({"kind": i["kind"], "op": "rename", "tag": i["tag"], "to": i["to"]})
        elif i["op"] == "remove" and i["tag"] in after:
            after.remove(i["tag"])
            changes.append({"kind": i["kind"], "op": "remove", "tag": i["tag"]})
        elif i["op"] == "add" and i["tag"]:
            after.append(i["tag"])
            changes.append({"kind": i["kind"], "op": "add", "tag": i["tag"], "because": i.get("because") or []})
    after = _dedupe(after)
    return (after, changes) if after != before else (before, [])


def plan(lib, kinds: list[str] | None = None, album_keys: list[int] | None = None) -> dict:
    """The preview: every album whose Plex tags these kinds of fix would change, worst first, and how many
    albums each kind of fix touches across the library."""
    kinds = [k for k in (kinds or DEFAULT) if k in FIXABLE]
    want = set(album_keys) if album_keys else None
    items, counts = [], {k: 0 for k in FIXABLE}
    for row in lib.albums.values():
        for k in FIXABLE:
            if any(i["kind"] == k for i in row["issues"]) and proposal(row, [k])[1]:
                counts[k] += 1
        if want is not None and row["album_key"] not in want:
            continue
        after, changes = proposal(row, kinds)
        if changes:
            items.append({"album_key": row["album_key"], "title": row["title"], "artist": row["artist"], "year": row["year"],
                          "before": [t["name"] for t in row["tags"]], "after": after, "changes": changes})
    items.sort(key=lambda x: (x["artist"] or "", x["year"] or 0, x["title"] or ""))
    return {"kinds": kinds, "fixable": [{"kind": k, "label": KINDS[k], "albums": counts[k]} for k in FIXABLE],
            "albums": len(items), "items": items}


def file_after(current: list[str], changes: list[dict]) -> list[str]:
    """A file's genres with an album's changes made to them (matched by canonical name, so "idm" is IDM):
    renamed in place, removed, or added at the end. The file's other genres stay."""
    out = list(current)
    for c in changes:
        k = norm(c["tag"])
        if c["op"] == "rename":
            at = next((i for i, t in enumerate(out) if norm(t) == k), None)
            if at is not None:
                out = [t for i, t in enumerate(out) if i == at or norm(t) != k]
                out[at:at + 1] = c["to"]
        elif c["op"] == "remove":
            out = [t for t in out if norm(t) != k]
        elif c["op"] == "add" and all(norm(t) != k for t in out):
            out.append(c["tag"])
    return _dedupe(out)


class ReadOnly(OSError):
    pass


def _keep_analysis(con, rating_key: int, new: int) -> None:
    """A tag write changed the file's size, not its sound: say so, so the analyzer's queue skips it."""
    r = con.execute("SELECT file_size FROM analysis WHERE rating_key=?", (rating_key,)).fetchone()
    if not r or r[0] is None or r[0] == new:
        return
    with con:
        con.execute("INSERT OR IGNORE INTO retagged VALUES (?,?,?,?)", (rating_key, r[0], new, int(time.time())))


def _write_file(con, rk: int, path: str, genres_: list[str], writer) -> None:
    import os

    from . import filetags
    try:
        writer(path, genres_)
    except Exception as e:  # mutagen wraps the OSError in a MutagenError
        errno = getattr(e, "errno", None) or getattr(getattr(e, "__cause__", None), "errno", None)
        if errno in (13, 30) or read_only(str(e)):
            raise ReadOnly(errno, f"{e}: the music folders are mounted read-only") from e
        raise
    filetags.remember(con, rk, path, genres_)
    _keep_analysis(con, rk, os.stat(path).st_size)


def _files(con, batch: str, album_key: int, changes: list[dict], reader, writer) -> int:
    """Make an album's changes in each of its track files. Returns files changed; raises ReadOnly."""
    n = 0
    for rk, path in con.execute("SELECT rating_key, local_path FROM tracks WHERE album_key=? AND removed_at IS NULL "
                                "AND local_path IS NOT NULL", (album_key,)).fetchall():
        before = reader(path)
        after = file_after(before, changes)
        if after == before:
            continue
        _write_file(con, rk, path, after, writer)
        with con:
            con.execute("INSERT INTO tag_file_edits (batch, album_key, rating_key, path, before, after, applied_at) VALUES (?,?,?,?,?,?,?)",
                        (batch, album_key, rk, path, json.dumps(before), json.dumps(after), int(time.time())))
        n += 1
    return n


def _genres(album) -> list[str]:
    return [g.tag for g in (album.genres or [])]


def _set_local(con, album_key: int, tags: list[str]) -> None:
    with con:
        con.execute("UPDATE albums SET genres=? WHERE album_key=?", (json.dumps(tags), album_key))


def apply(con, server, items: list[dict], kinds: list[str], progress: Callable[[int, int], None] | None = None,
          files: bool = False, reader=None, writer=None) -> dict:
    """Write the preview's albums to Plex, and with files=True into their track files too. Each item needs
    album_key, before, after and changes (from plan())."""
    from . import filetags
    ensure(con)
    reader, writer = reader or filetags.read_genres, writer or filetags.write_genres
    batch = uuid.uuid4().hex[:12]
    done, skipped, failed = 0, [], []
    files_done, files_error = 0, None
    for n, it in enumerate(items, 1):
        key, before, after = int(it["album_key"]), list(it["before"]), list(it["after"])
        try:
            album = server.fetchItem(key)
            now = _genres(album)
            if sorted(map(norm, now)) != sorted(map(norm, before)):
                skipped.append({"album_key": key, "title": it.get("title"), "why": f"Plex has {', '.join(now) or 'no tags'} now; sync, then look again"})
                continue
            was_locked = bool(album.isLocked("genre"))
            gone = [t for t in now if t not in after]
            new = [t for t in after if t not in now]
            if gone:
                album.removeGenre(gone, locked=True)
                album.reload()
            if new:
                album.addGenre(new, locked=True)
                album.reload()
            result = _genres(album)
            _set_local(con, key, result)
            with con:
                con.execute("INSERT INTO tag_edits (batch, album_key, title, artist, kinds, before, after, was_locked, applied_at) "
                            "VALUES (?,?,?,?,?,?,?,?,?)", (batch, key, it.get("title"), it.get("artist"), json.dumps(kinds),
                                                         json.dumps(now), json.dumps(result), int(was_locked), int(time.time())))
            done += 1
            if files and files_error is None:
                try:
                    files_done += _files(con, batch, key, it.get("changes") or [], reader, writer)
                except ReadOnly as e:
                    files_error = str(e)  # every other file would fail the same way: stop writing files
                    failed.append({"album_key": key, "title": it.get("title"), "why": f"Files not changed: {e}"})
                except Exception as e:  # noqa: BLE001
                    failed.append({"album_key": key, "title": it.get("title"), "why": f"Files not changed: {str(e)[:140]}"})
        except Exception as e:  # noqa: BLE001 - one album failing doesn't stop the rest
            log.warning("tag fix for album %s failed: %s", key, e)
            failed.append({"album_key": key, "title": it.get("title"), "why": str(e)[:160]})
        if progress:
            progress(n, len(items))
    return {"batch": batch if done else None, "applied": done, "skipped": skipped, "failed": failed,
            "files": files_done, "files_error": files_error}


def undo(con, server, batch: str, reader=None, writer=None) -> dict:
    """Put a batch's albums back: remove what it added, add back what it removed, restore the lock. An album
    changed in Plex since keeps those other changes. Files it wrote get their genres back too, unless the
    file's genres changed again since."""
    from . import filetags
    ensure(con)
    reader, writer = reader or filetags.read_genres, writer or filetags.write_genres
    rows = con.execute("SELECT * FROM tag_edits WHERE batch=? AND undone_at IS NULL", (batch,)).fetchall()
    frows = con.execute("SELECT * FROM tag_file_edits WHERE batch=? AND undone_at IS NULL", (batch,)).fetchall()
    if not rows and not frows:
        raise KeyError(f"nothing to undo in {batch}")
    done, failed, files_done = 0, [], 0
    for r in frows:
        try:
            if reader(r["path"]) == json.loads(r["after"]):
                _write_file(con, r["rating_key"], r["path"], json.loads(r["before"]), writer)
                files_done += 1
            with con:
                con.execute("UPDATE tag_file_edits SET undone_at=? WHERE id=?", (int(time.time()), r["id"]))
        except Exception as e:  # noqa: BLE001
            failed.append({"album_key": r["album_key"], "title": r["path"].rsplit("/", 1)[-1], "why": str(e)[:160]})
            if isinstance(e, ReadOnly):
                break
    for r in rows:
        before, after = json.loads(r["before"]), json.loads(r["after"])
        try:
            album = server.fetchItem(r["album_key"])
            now = _genres(album)
            gone = [t for t in now if t in after and t not in before]
            back = [t for t in before if t not in now]
            if gone:
                album.removeGenre(gone, locked=True)
                album.reload()
            if back:
                album.addGenre(back, locked=True)
                album.reload()
            if not r["was_locked"]:
                album.editTags("genre", [], locked=False)
                album.reload()
            _set_local(con, r["album_key"], _genres(album))
            with con:
                con.execute("UPDATE tag_edits SET undone_at=? WHERE id=?", (int(time.time()), r["id"]))
            done += 1
        except Exception as e:  # noqa: BLE001
            log.warning("undoing tag fix %s for album %s failed: %s", batch, r["album_key"], e)
            failed.append({"album_key": r["album_key"], "title": r["title"], "why": str(e)[:160]})
            with con:
                con.execute("UPDATE tag_edits SET error=? WHERE id=?", (str(e)[:200], r["id"]))
    return {"batch": batch, "undone": done, "files": files_done, "failed": failed}


def batches(con, limit: int = 20) -> list[dict]:
    """The latest fixes, newest first: when, how many albums, which kinds, a few titles, undone or not."""
    ensure(con)
    out = []
    for b in con.execute("SELECT batch, MIN(applied_at) at, COUNT(*) n, SUM(undone_at IS NOT NULL) undone, MAX(kinds) kinds "
                         "FROM tag_edits GROUP BY batch ORDER BY at DESC LIMIT ?", (limit,)):
        albums = [dict(r) | {"before": json.loads(r["before"]), "after": json.loads(r["after"])} for r in con.execute(
            "SELECT album_key, title, artist, before, after, undone_at FROM tag_edits WHERE batch=? ORDER BY artist, title", (b["batch"],))]
        f = con.execute("SELECT COUNT(*), SUM(undone_at IS NOT NULL) FROM tag_file_edits WHERE batch=?", (b["batch"],)).fetchone()
        out.append({"batch": b["batch"], "applied_at": b["at"], "albums": b["n"], "undone": b["undone"] or 0,
                    "kinds": json.loads(b["kinds"] or "[]"), "items": albums, "files": f[0] or 0, "files_undone": f[1] or 0})
    return out
