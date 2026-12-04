"""jimbo-dj's file tags (filetags.py), copied unchanged at 1d8a7cb: the whole file since T41.

jimbo-dj reads every genre value in the audio files into its ``file_tags`` table (its "file_tags" job) and writes a
file's genre tag only for Fix in Plex with "the files too" on. T21 copied what reads that table (``by_album``,
``stamp``, ``status``); T41 (P6 cut-over 5, ``tags``) copies the rest unchanged: ``SCHEMA``, ``ensure``,
``read_genres``, ``write_genres``, ``remember`` and ``scan``.

traqfreq calls them only from ``traqfreq.file_tags`` (the read: ``scan``, on library.sqlite once ``tags`` is owned; it
opens files only to read them) and ``traqfreq.tagfix`` (Fix in Plex with the files too). ``write_genres`` is reached
only through ``tagfix``'s guarded writer: only with ``MUSIC_MOUNT_MODE=rw``, only a file and the genres its preview
named, only the genre tag. Audio files are otherwise read-only to traqfreq.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from collections.abc import Callable

VENDORED_FROM = "jimbo-dj 1d8a7cb src/jimbodj/filetags.py (the whole file)"

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS file_tags (
    rating_key  INTEGER PRIMARY KEY,
    size        INTEGER,
    mtime       INTEGER,
    genres      TEXT,          -- JSON [genre] as the file has them (a "A; B" value split in two)
    read_at     INTEGER NOT NULL,
    error       TEXT           -- why the file couldn't be read (missing, not audio, unreadable)
);
"""
BATCH = 500
_SPLIT = re.compile(r"\s*[;\x00]\s*")  # several values in one frame; "/" and "," are left to the tag rules


def ensure(con) -> None:
    con.executescript(SCHEMA)


def read_genres(path: str) -> list[str]:
    """Every genre value in one file's tags, in order, without repeats. Raises OSError or ValueError when
    the file can't be read as audio."""
    import mutagen  # imported here: the analyzer and tests without files don't need it

    f = mutagen.File(path, easy=True)
    if f is None:
        raise ValueError("not an audio file mutagen knows")
    vals = (f.tags or {}).get("genre") or []
    out: list[str] = []
    for v in vals:
        for g in _SPLIT.split(str(v)):
            g = g.strip()
            if g and g not in out:
                out.append(g)
    return out


def write_genres(path: str, genres_: list[str]) -> None:
    """Set one file's genre tag (every genre a value of its own), leaving every other tag and the audio as
    they are. Raises OSError (a read-only mount: errno 30) or ValueError."""
    import mutagen

    f = mutagen.File(path, easy=True)
    if f is None:
        raise ValueError("not an audio file mutagen knows")
    if f.tags is None:
        f.add_tags()
    if genres_:
        f["genre"] = list(genres_)
    elif "genre" in f:
        del f["genre"]
    f.save()


def remember(con, rating_key: int, path: str, genres_: list[str]) -> None:
    """Store what was just written, so the next scan doesn't read the file again."""
    ensure(con)
    st = os.stat(path)
    with con:
        con.execute("INSERT OR REPLACE INTO file_tags VALUES (?,?,?,?,?,NULL)",
                    (rating_key, st.st_size, int(st.st_mtime), json.dumps(genres_), int(time.time())))


def scan(con, progress: Callable[[int, int], None] | None = None, reader: Callable[[str], list[str]] = read_genres) -> dict:
    """Read the tags of every live track whose file is new or changed since the last read."""
    ensure(con)
    t0 = time.time()
    known = {r[0]: (r[1], r[2]) for r in con.execute("SELECT rating_key, size, mtime FROM file_tags")}
    rows = con.execute("SELECT rating_key, local_path FROM tracks WHERE removed_at IS NULL AND local_path IS NOT NULL").fetchall()
    done = read = failed = 0
    pending: list[tuple] = []
    now = int(t0)

    def flush():
        with con:
            con.executemany("INSERT OR REPLACE INTO file_tags VALUES (?,?,?,?,?,?)", pending)
        pending.clear()

    for rk, path in rows:
        done += 1
        try:
            st = os.stat(path)
            sig = (st.st_size, int(st.st_mtime))
        except OSError as e:
            pending.append((rk, None, None, None, now, f"missing: {e.strerror or e}"[:200]))
            failed += 1
            sig = None
        if sig is not None and known.get(rk) != sig:
            try:
                pending.append((rk, sig[0], sig[1], json.dumps(reader(path)), now, None))
                read += 1
            except Exception as e:  # noqa: BLE001 - one odd file doesn't stop the rest
                pending.append((rk, sig[0], sig[1], None, now, str(e)[:200] or type(e).__name__))
                failed += 1
        if len(pending) >= BATCH:
            flush()
        if progress and done % 1000 == 0:
            progress(done, len(rows))
    if pending:
        flush()
    live = {r[0] for r in rows}
    gone = [k for k in known if k not in live]
    if gone:
        with con:
            con.executemany("DELETE FROM file_tags WHERE rating_key=?", [(k,) for k in gone])
    return {"files": len(rows), "read": read, "failed": failed, "unchanged": len(rows) - read - failed,
            "seconds": round(time.time() - t0, 1)}


def by_album(con) -> dict[int, dict]:
    """album_key → {"tracks": tracks read, "tags": Counter-like {genre: tracks carrying it}}."""
    from collections import Counter, defaultdict

    out: dict[int, dict] = defaultdict(lambda: {"tracks": 0, "tags": Counter()})
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='file_tags'").fetchone():
        return {}
    for a, g in con.execute("SELECT t.album_key, f.genres FROM file_tags f JOIN tracks t ON t.rating_key=f.rating_key "
                            "WHERE t.removed_at IS NULL AND f.genres IS NOT NULL"):
        out[a]["tracks"] += 1
        try:
            out[a]["tags"].update(set(json.loads(g)))
        except ValueError:
            pass
    return dict(out)


def stamp(con):
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='file_tags'").fetchone():
        return None
    return con.execute("SELECT MAX(read_at) FROM file_tags").fetchone()[0]


def status(con) -> dict:
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='file_tags'").fetchone():
        return {"read": 0, "failed": 0, "last": None}
    r = con.execute("SELECT SUM(error IS NULL), SUM(error IS NOT NULL), MAX(read_at) FROM file_tags").fetchone()
    return {"read": r[0] or 0, "failed": r[1] or 0, "last": r[2]}
