"""T32, P6 cut-over 2: history uploads and undo per import (docs/specs/t29-cutovers.md, "2. History imports").

Uploads: Spotify's Extended Streaming History, Apple Music's privacy export and Last.fm exports, read by jimbo-dj's
code vendored unchanged (vendor/uploads.py: ``import_spotify``, ``import_applemusic``, ``import_lastfm_files``). As in
jimbo-dj, a file is first put in the inbox (``TRAQFREQ_DATA_DIR/history-inbox/<source>/``) and imported on request;
it's deleted once it's in (Spotify's and Apple's files hold IP addresses). The import itself runs through
``playlog._import``, as T31's Last.fm and Plex imports do: library.sqlite only, only once the ``plex`` cut-over is
owned, one import at a time, a ``runs`` row with its reason and undo.

Undo per import: every import from T32 on records which listens it added (``listens_import``, a traqfreq table
beside jimbo-dj's ``listens``; T31's imports are filled in from their runs) and the listens it took out (Apple
Music's day summary on days Play Activity covers: ``import_aside`` kind ``removed``). **Undo** sets exactly that
import's listens aside (``import_aside`` kind ``listen``) and deletes them, puts back what it took out, then runs
jimbo-dj's ``dedupe`` and ``rematch`` again. **Redo** puts the set-aside listens back (a listen the library got again
in the meantime, from another import, is skipped and counted), takes out again what the import took out, then
dedupe and rematch. The ``history_imports`` row stays as jimbo-dj wrote it; ``import_state`` says it's undone.

Imports made before traqfreq kept a record (jimbo-dj's, copied at cut-over 1) have no exact undo, and say so.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from pathlib import Path
from urllib.parse import quote

from . import own, playlog
from .playlog import StepRefused
from .settings import Settings
from .vendor import db, uploads
from .sources import SOURCES  # T33: jimbo-dj's, with ListenBrainz
from .vendor.playlog import EARLIEST, dedupe, rematch

UPLOADS = {"spotify": uploads.import_spotify, "applemusic": uploads.import_applemusic,
           "lastfm": uploads.import_lastfm_files}
JOBS = {"spotify": "spotify_upload", "applemusic": "applemusic_upload", "lastfm": "lastfm_upload"}
JOB_UNDO, JOB_REDO = "import_undo", "import_redo"
# Every job whose import is a history_imports row (and so has an undo once it's recorded), by its source.
IMPORT_JOBS = {**{v: k for k, v in JOBS.items()}, playlog.JOB_LASTFM: "lastfm", playlog.JOB_PLEX: "plex",
               playlog.JOB_LISTENBRAINZ: "listenbrainz"}
MAX_BYTES = 512_000_000  # jimbo-dj's limit per file
UNDONE, REDONE = "undone", "redone"
# The listens an import can take out: Apple Music's day summary (_drop_covered_daily) and undated rows (dedupe).
_MAY_GO = "(source = 'applemusic' AND uri LIKE 'daily:%') OR started_at < ?"


# --- the inbox ------------------------------------------------------------------------------------------------
def inbox(data_dir: Path, source: str) -> Path:
    if source not in UPLOADS:
        raise StepRefused(f"no source {source!r}: upload {', '.join(UPLOADS)}")
    return Path(data_dir) / "history-inbox" / source


def store_file(settings: Settings, source: str, name: str, body: bytes) -> dict:
    """One export file into the inbox, named as jimbo-dj names it (``api_history_file``). Nothing is read yet."""
    d = inbox(settings.data_dir, source)
    safe = re.sub(r"[^A-Za-z0-9_.()\- ]+", "_", name)[:120]
    if not safe.lower().endswith((".json", ".csv")):
        raise StepRefused("upload .json or .csv files")
    if len(body) > MAX_BYTES:
        raise StepRefused("that file is over 512 MB")
    d.mkdir(parents=True, exist_ok=True)
    (d / safe).write_bytes(body)
    return {"stored": safe, "bytes": len(body)}


def waiting(settings: Settings) -> dict[str, list[dict]]:
    """The files in the inbox, per source (name and size; never their contents)."""
    out = {}
    for source in UPLOADS:
        d = inbox(settings.data_dir, source)
        out[source] = [{"name": f.name, "bytes": f.stat().st_size} for f in sorted(d.iterdir()) if f.is_file()] \
            if d.is_dir() else []
    return out


def clear(settings: Settings, source: str) -> dict:
    d = inbox(settings.data_dir, source)
    n = 0
    if d.is_dir():
        for f in d.iterdir():
            f.unlink(missing_ok=True)
            n += 1
    return {"cleared": n}


# --- recording what an import did -----------------------------------------------------------------------------
def snapshot(con: sqlite3.Connection) -> dict[int, dict]:
    """The listens an import could take out, before it runs (playlog._import calls this)."""
    return {r["id"]: dict(r) for r in con.execute(f"SELECT * FROM listens WHERE {_MAY_GO}", (EARLIEST,))}


def _owner(con, listen_id: int) -> int | None:
    r = con.execute("SELECT import_id FROM listens_import WHERE listen_id = ?", (listen_id,)).fetchone()
    return r[0] if r else None


def record(con: sqlite3.Connection, import_id: int, before_max: int, snap: dict[int, dict]) -> dict:
    """After an import: its listens are every id above ``before_max`` (one writer, so nothing else lands between),
    and the snapshot's listens that are gone are what it took out (kept aside, with the import that added them)."""
    now = time.time()
    with con:
        con.execute("DELETE FROM listens_import WHERE listen_id > ?", (before_max,))  # never a stale owner
        added = con.execute("INSERT INTO listens_import (listen_id, import_id) SELECT id, ? FROM listens "
                            "WHERE id > ?", (import_id, before_max)).rowcount
        still = {r[0] for r in con.execute(f"SELECT id FROM listens WHERE {_MAY_GO}", (EARLIEST,))}
        gone = [row for i, row in snap.items() if i not in still]
        for row in gone:
            con.execute("INSERT INTO import_aside (import_id, kind, at, row) VALUES (?, 'removed', ?, ?)",
                        (import_id, now, json.dumps({**row, "_import": _owner(con, row["id"])}, sort_keys=True)))
            con.execute("DELETE FROM listens_import WHERE listen_id = ?", (row["id"],))
    return {"listens": added, "removed": len(gone)}


def backfill(con: sqlite3.Connection, data_dir: Path) -> int:
    """T31's imports (Last.fm API, Plex history) ran before listens_import: their runs name their listen ids. Filled
    in once, for runs whose import has no record yet. Returns how many listens were filled in."""
    n = 0
    with con:
        for run in own.runs(data_dir, 100_000):
            source = IMPORT_JOBS.get(run["job"])
            c = run["counts"]
            if not (run["ok"] and source and c.get("import_id") and c.get("first_id")):
                continue
            if con.execute("SELECT 1 FROM listens_import WHERE import_id = ? LIMIT 1", (c["import_id"],)).fetchone() \
                    or con.execute("SELECT 1 FROM import_state WHERE import_id = ?", (c["import_id"],)).fetchone():
                continue
            n += con.execute("INSERT OR IGNORE INTO listens_import (listen_id, import_id) SELECT id, ? FROM listens "
                             "WHERE id BETWEEN ? AND ? AND source = ?",
                             (c["import_id"], c["first_id"], c["last_id"], source)).rowcount
    return n


# --- uploading ------------------------------------------------------------------------------------------------
def upload(settings: Settings, source: str, reason: str, files: list[tuple[str, bytes]] | None = None) -> dict:
    """Import ``files`` (name, contents), or what's waiting in the inbox (deleted once it's in), with jimbo-dj's code.
    Refused (and logged) before the copy, without a reason, with nothing to import or while another import runs."""
    if source not in UPLOADS:
        raise StepRefused(f"no source {source!r}: upload {', '.join(UPLOADS)}")
    job = JOBS[source]
    t0 = time.time()
    playlog._check_owned(settings, job, t0, reason)
    paths = []
    if files is None:
        d = inbox(settings.data_dir, source)
        paths = sorted(f for f in d.iterdir() if f.is_file()) if d.is_dir() else []
        files = [(f.name, f.read_bytes()) for f in paths]
    if not files:
        playlog._refuse(settings, job, t0, reason, f"nothing to import: upload the {SOURCES[source]} export files first")
    r = playlog._import(settings, job, source, reason, lambda con: UPLOADS[source](con, files))
    for f in paths:  # uploads hold IPs: gone once they're in (jimbo-dj's rule)
        f.unlink(missing_ok=True)
    return {**r, "files": [name for name, _ in files]}


# --- undo and redo --------------------------------------------------------------------------------------------
def _put_back(con: sqlite3.Connection, row: dict) -> int | None:
    """A set-aside listen back into listens: under its old id when that's free, else a new one. None when the same
    listen (source, second, song) is there again already."""
    cols = [k for k in row if not k.startswith("_")]
    if con.execute("SELECT 1 FROM listens WHERE id = ?", (row["id"],)).fetchone():
        cols.remove("id")
    cur = con.execute(f"INSERT OR IGNORE INTO listens ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                      [row[c] for c in cols])
    return cur.lastrowid if cur.rowcount else None


def _state(con, import_id: int) -> str | None:
    r = con.execute("SELECT state FROM import_state WHERE import_id = ?", (import_id,)).fetchone()
    return r[0] if r else None


def _start(settings: Settings, job: str, import_id: int, reason: str):
    """The checks undo and redo share. Returns (t0, connection, the history_imports row); holds the import lock."""
    t0 = time.time()
    playlog._check_owned(settings, job, t0, reason)
    if not playlog._history_lock.acquire(blocking=False):
        playlog._refuse(settings, job, t0, reason, "an import is already running")
    try:
        own.connect(settings.data_dir).close()  # traqfreq's tables are there
        con = db.connect(own.path(settings.data_dir))
        imp = con.execute("SELECT * FROM history_imports WHERE id = ?", (import_id,)).fetchone()
        if imp is None:
            con.close()
            playlog._refuse(settings, job, t0, reason, f"there's no import {import_id}")
        backfill(con, settings.data_dir)
        return t0, con, dict(imp)
    except BaseException:
        playlog._history_lock.release()
        raise


def _finish(settings: Settings, con, job: str, t0: float, reason: str, counts: dict, note: str, undo: str) -> dict:
    counts["duplicates"] = dedupe(con)
    counts.update({k: v for k, v in rematch(con).items() if k in ("songs", "matched")})  # rematch bumps history_version
    run_id = own.log_run(settings.data_dir, job, t0, True, counts, note, reason, undo)
    return {"ok": True, "job": job, "run": run_id, "note": note, **counts}


def undo(settings: Settings, import_id: int, reason: str) -> dict:
    """Take out exactly the listens import ``import_id`` added, put back what it took out, dedupe and rematch."""
    t0, con, imp = _start(settings, JOB_UNDO, import_id, reason)
    try:
        if _state(con, import_id) == UNDONE:
            playlog._refuse(settings, JOB_UNDO, t0, reason, f"import {import_id} is already undone")
        ids = [r[0] for r in con.execute("SELECT listen_id FROM listens_import WHERE import_id = ? ORDER BY listen_id",
                                         (import_id,))]
        took = [json.loads(r[0]) for r in con.execute(
            "SELECT row FROM import_aside WHERE import_id = ? AND kind = 'removed' ORDER BY id", (import_id,))]
        # Listens of this import that a later import took out come back only with that import's undo.
        later = sorted({r[0] for r in con.execute(
            "SELECT import_id FROM import_aside WHERE kind = 'removed' AND json_extract(row, '$._import') = ? "
            "AND import_id NOT IN (SELECT import_id FROM import_state WHERE state = ?)", (import_id, UNDONE))})
        if later:
            playlog._refuse(settings, JOB_UNDO, t0, reason,
                            f"import {later[-1]} took out listens this import added (Apple Music's day summary on days "
                            f"Play Activity covers): undo import {later[-1]} first")
        if not ids and not took:
            playlog._refuse(settings, JOB_UNDO, t0, reason,
                            f"import {import_id} ({SOURCES.get(imp['source'], imp['source'])}) was made before traqfreq "
                            f"kept a record of its listens (by jimbo-dj, before the copy), so there's no exact undo"
                            if (imp["added"] or 0) > 0 else f"import {import_id} added no listens: nothing to undo")
        now = time.time()
        back = 0
        with con:
            for i in ids:
                row = con.execute("SELECT * FROM listens WHERE id = ?", (i,)).fetchone()
                if row is not None:
                    con.execute("INSERT INTO import_aside (import_id, kind, at, row) VALUES (?, 'listen', ?, ?)",
                                (import_id, now, json.dumps(dict(row), sort_keys=True)))
                    con.execute("DELETE FROM listens WHERE id = ?", (i,))
            con.execute("DELETE FROM listens_import WHERE import_id = ?", (import_id,))
            for row in took:
                new = _put_back(con, row)
                if new is not None:
                    back += 1
                    if row.get("_import"):
                        con.execute("INSERT OR REPLACE INTO listens_import (listen_id, import_id) VALUES (?, ?)",
                                    (new, row["_import"]))
            con.execute("DELETE FROM import_aside WHERE import_id = ? AND kind = 'removed'", (import_id,))
            con.execute("INSERT OR REPLACE INTO import_state (import_id, state, at, reason) VALUES (?, ?, ?, ?)",
                        (import_id, UNDONE, now, reason))
        counts = {"import_id": import_id, "source": imp["source"], "removed": len(ids), "put_back": back}
        note = (f"Import {import_id} ({SOURCES.get(imp['source'], imp['source'])}) undone: {len(ids):,} listens set aside"
                + (f", {back:,} it had taken out put back" if back else ""))
        redo_text = (f"Redo import {import_id}: traqfreq-cutover redo {import_id} --reason … puts its {len(ids):,} "
                     f"listens back (kept in import_aside)")
        return _finish(settings, con, JOB_UNDO, t0, reason, counts, note, redo_text)
    finally:
        con.close()
        playlog._history_lock.release()


def redo(settings: Settings, import_id: int, reason: str) -> dict:
    """Put an undone import's listens back, take out again what it took out, dedupe and rematch."""
    t0, con, imp = _start(settings, JOB_REDO, import_id, reason)
    try:
        if _state(con, import_id) != UNDONE:
            playlog._refuse(settings, JOB_REDO, t0, reason, f"import {import_id} isn't undone")
        rows = [json.loads(r[0]) for r in con.execute(
            "SELECT row FROM import_aside WHERE import_id = ? AND kind = 'listen' ORDER BY id", (import_id,))]
        before = playlog._max_id(con)
        snap = snapshot(con)
        put = skipped = 0
        now = time.time()
        with con:
            for row in rows:
                new = _put_back(con, row)
                if new is None:
                    skipped += 1
                    continue
                put += 1
                con.execute("INSERT OR REPLACE INTO listens_import (listen_id, import_id) VALUES (?, ?)", (new, import_id))
            con.execute("DELETE FROM import_aside WHERE import_id = ? AND kind = 'listen'", (import_id,))
            con.execute("INSERT OR REPLACE INTO import_state (import_id, state, at, reason) VALUES (?, ?, ?, ?)",
                        (import_id, REDONE, now, reason))
        if imp["source"] == "applemusic":
            uploads._drop_covered_daily(con)  # what the import took out, taken out again (jimbo-dj's rule)
        # Listens put back under a new id sit above `before`; record() would give them to this import anyway.
        took = record(con, import_id, max(before, playlog._max_id(con)), snap)["removed"]
        counts = {"import_id": import_id, "source": imp["source"], "put_back": put, "skipped": skipped, "removed": took}
        note = (f"Import {import_id} ({SOURCES.get(imp['source'], imp['source'])}) redone: {put:,} listens back"
                + (f", {skipped:,} already there again from another import" if skipped else "")
                + (f", {took:,} day-summary listens taken out again" if took else ""))
        undo_text = f"Undo import {import_id} again: traqfreq-cutover undo {import_id} --reason …"
        return _finish(settings, con, JOB_REDO, t0, reason, counts, note, undo_text)
    finally:
        con.close()
        playlog._history_lock.release()


# --- reading --------------------------------------------------------------------------------------------------
def listing(settings: Settings, limit: int = 50) -> dict:
    """Every import in traqfreq's library.sqlite, newest first, with its state and whether it can be undone, and the
    files waiting in the inbox. Read-only (never creates the file). Before the copy: owned False, no imports."""
    out = {"owned": own.record(settings.data_dir, playlog.CUTOVER)["state"] == own.OWNED, "imports": [],
           "waiting": waiting(settings), "sources": {k: SOURCES[k] for k in UPLOADS}}
    if not out["owned"]:
        return out
    con = sqlite3.connect(f"file:{quote(str(own.path(settings.data_dir).resolve()))}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        has = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        mine = {"listens_import", "import_aside", "import_state"} <= has
        # T31's imports name their listens in their runs; backfill() records them at the next import, undo or redo.
        t31 = {run["counts"]["import_id"] for run in own.runs(settings.data_dir, 100_000)
               if run["ok"] and run["job"] in IMPORT_JOBS and run["counts"].get("first_id")}
        for r in con.execute("SELECT * FROM history_imports ORDER BY id DESC LIMIT ?", (limit,)):
            item = {**dict(r), "label": SOURCES.get(r["source"], r["source"]), "state": "done", "listens": 0, "aside": 0}
            if mine:
                st = con.execute("SELECT state, at, reason FROM import_state WHERE import_id = ?", (r["id"],)).fetchone()
                if st:
                    item.update(state=st["state"], state_at=st["at"], state_reason=st["reason"])
                item["listens"] = con.execute("SELECT COUNT(*) FROM listens_import WHERE import_id = ?",
                                              (r["id"],)).fetchone()[0]
                item["aside"] = con.execute("SELECT COUNT(*) FROM import_aside WHERE import_id = ? AND kind = 'listen'",
                                            (r["id"],)).fetchone()[0]
            recorded = item["listens"] > 0 or r["id"] in t31
            item["can_undo"] = item["state"] != UNDONE and recorded
            item["can_redo"] = item["state"] == UNDONE
            if item["state"] != UNDONE and not recorded:
                item["why_not"] = ("added no listens" if not (r["added"] or 0) else
                                   "made before traqfreq kept a record of its listens (by jimbo-dj, before the copy)")
            out["imports"].append(item)
    finally:
        con.close()
    return out
