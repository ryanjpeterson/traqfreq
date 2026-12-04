"""T40–T41, P6 cut-over 5: Fix in Plex for albums' genre fields and, with the music mount read and write, the files'
genre tags (docs/specs/t29-cutovers.md, "5. Fix in Plex", "Built in T40", "Built in T41").

The one exception to "never change Plex metadata" (CLAUDE.md), done the way jimbo-dj does it, with its own code:
``tagwrite.plan``, ``apply`` and ``undo`` (vendor/tagwrite.py, copied unchanged at 1d8a7cb).

- **Only once owned, only from the page.** Every write is refused (409, logged in ``runs``) until the ``tags``
  cut-over is owned (it needs ``plex``: a Fix also writes ``albums.genres`` in traqfreq's copy, as jimbo-dj's does).
  There is no job: a batch is applied only by ``POST /api/tags/fix/apply`` from TAGS, with a reason.
- **Previewed first.** ``plan`` is jimbo-dj's preview (each album's Plex genres now, after, and each change) for the
  kinds of fix picked (and, if given, only some albums), with a digest of its albums, befores and afters. ``apply``
  takes that digest and is refused when the plan reads otherwise now (preview again).
- **Each album checked, then locked.** jimbo-dj's ``apply`` reads each album from Plex first and skips one whose
  genres aren't the ones the preview saw ("sync, then look again"); it removes, then adds, with the field locked, so
  a Plex metadata refresh doesn't undo the fix.
- **Only an album's genre field.** Plex is reached through ``push_clients.PlexAlbumGenres``, which can send nothing
  but an album's genre field.
- **The files too (T41), only with ``MUSIC_MOUNT_MODE=rw``.** The one exception to audio files being read-only, as in
  jimbo-dj: with ``files`` on, the preview also lists each track file whose genre tag the batch changes (its genres as
  the last ``file_tags`` read saw them, and after), in the digest. Apply is refused unless the mount is read and write,
  the ``analysis`` cut-over is owned (so a retag isn't analysed again: ``retagged``), every file was read, and every
  file still holds what the preview saw (each read again first). jimbo-dj's ``apply`` then writes them through a
  guarded writer: only a file the preview named, only the genres it named, only the genre tag. Each file goes in
  ``tag_file_edits`` with its before and after; ``undo`` puts them back (only with the mount read and write).
- **Logged with an undo.** jimbo-dj's ``tag_edits`` keeps each album's before and after by batch (and whether the
  field was locked); traqfreq's ``tag_log`` adds the reason, the preview's digest and the ``runs`` row, and for an undo
  whether Plex (genres and lock) and the files read the same as before the batch (cut-over 5's gate). ``undo`` is
  jimbo-dj's (what the batch added comes out, what it took out goes back, the lock as it was), newest first per
  album; ``undo_all`` undoes every batch traqfreq applied that still stands (``traqfreq-cutover rollback tags`` runs
  it first).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time

from . import own, tags
from .playlog import StepFailed, StepRefused
from .push_clients import PlexAlbumGenres
from .reading import ServerError
from .settings import Settings
from .vendor import config, db, filetags, tagwrite
from .vendor.jimbodj_tags import norm

CUTOVER = "tags"
JOB_APPLY, JOB_UNDO = "tag_fix", "tag_fix_undo"
JOBS = (JOB_APPLY, JOB_UNDO)
MAX_ALBUMS = 500  # one batch at most; jimbo-dj's page applies what its preview lists, in one go
FILES = ("The files' genre tags aren't changed (Files too is off).")
FILES_ENV = "MUSIC_MOUNT_MODE"
EXAMPLES = 10
RULES = {
    "plan": "jimbo-dj's Fix in Plex preview (tagwrite.plan): every album whose Plex genres these kinds of fix would "
            "change, with its genres now (the last sync), after, and each change",
    "digest": "a hash of the preview's albums, their genres before and after; Apply is refused unless the plan still "
              "has it",
    "check": "before each album is changed, Plex is read again: an album whose genres aren't the ones the preview "
             "saw is skipped (sync, then look again)",
    "lock": "the genre field is locked after the change, so a Plex metadata refresh doesn't undo it; an undo puts the "
            "lock back as it was",
    "writes": "only the album's genre field in Plex (and albums.genres in traqfreq's copy); never another field, a "
              "track or an artist. With Files too, each previewed track file's genre tag and nothing else in it",
    "files": "only with the music mount read and write (MUSIC_MOUNT_MODE=rw) and the analysis cut-over owned; every "
             "file read by the file_tags read first, and read again before the batch: one that changed since is "
             "refused (read the files again, then preview again). A file's other genres stay (jimbo-dj's file_after)",
    "undo": "jimbo-dj's undo: what the batch added comes out, what it took out goes back, the lock as it was; other "
            "changes made in Plex since stay. Newest first per album.",
    "fixable": "the kinds jimbo-dj's Fix in Plex can fix (tagwrite.FIXABLE); niche and untagged need a person",
}

_lock = threading.Lock()


class BadRequest(ValueError):
    """Refused for what the request holds (an unknown kind, too many albums). Nothing written."""


class NotFound(LookupError):
    pass


def is_owned(settings: Settings) -> bool:
    return own.record(settings.data_dir, CUTOVER)["state"] == own.OWNED


def _needs_reason(reason: str) -> str:
    if not (reason or "").strip():
        raise StepRefused("a reason is required")
    return reason.strip()


def set_up(settings: Settings) -> list[str]:
    """The settings Fix in Plex still needs (their environment names); [] when set up."""
    return [] if settings.plex_token else ["TRAQFREQ_PLEX_TOKEN"]


def _writer(settings: Settings, job: str, t0: float, reason: str) -> sqlite3.Connection:
    state = own.record(settings.data_dir, CUTOVER)["state"]
    if state != own.OWNED:
        why = (f"the {CUTOVER} cut-over isn't owned by traqfreq ({state.replace('_', ' ')}), so Fix in Plex is still "
               f"jimbo-dj's. Run traqfreq-cutover copy {CUTOVER} at deploy, after jimbo-dj's file_tags job is "
               f"switched off.")
        if own.path(settings.data_dir).is_file():
            own.log_run(settings.data_dir, job, t0, False, {}, f"Refused: {why}", reason or "-", "Nothing was written.")
        raise StepRefused(why)
    return db.connect(own.path(settings.data_dir))


def _server(settings: Settings) -> PlexAlbumGenres:
    missing = set_up(settings)
    if missing:
        raise StepRefused(f"Plex isn't set up for Fix in Plex: {', '.join(missing)} missing in traqfreq's .env")
    s = config.from_traqfreq(settings)
    try:
        return PlexAlbumGenres(s.plex_url, s.plex_token)
    except ServerError as e:
        raise StepFailed(str(e)) from None


def _no_files(*_a, **_k):
    """The file reader and writer handed to jimbo-dj's apply and undo when Files too is off: any call is refused."""
    raise PermissionError("Files too is off: the files' genre tags aren't read or written here")


def files_state(settings: Settings) -> dict:
    """Whether Fix in Plex may write the files' genre tags now, and if not why (``why``)."""
    mode = settings.music_mount_mode or "ro"
    why = None
    if mode != "rw":
        why = (f"the music folders are mounted read-only ({FILES_ENV}={mode}), so the files' genre tags can't be "
               f"written. Plex can still be fixed. To write the files too, set {FILES_ENV}=rw in traqfreq's .env and "
               f"redeploy (the only thing traqfreq ever writes into a file is its genre tag).")
    elif own.record(settings.data_dir, "analysis")["state"] != own.OWNED:
        why = ("the analysis cut-over isn't owned, so a retagged file would be analysed again (retagged is the "
               "analyzer's): run traqfreq-cutover copy analysis first")
    return {"mode": mode, "env": FILES_ENV, "writable": why is None, "why": why}


def _guarded(settings: Settings, allowed: dict[str, list[str]]):
    """The writer handed to jimbo-dj's apply or undo with Files too: jimbo-dj's ``filetags.write_genres`` (the genre tag
    only), and only with the mount read and write, for a file the preview (or the batch's log) named, with exactly the
    genres it named. Anything else is refused before the file is opened."""
    def write(path: str, genres_: list[str]) -> None:
        if (settings.music_mount_mode or "ro") != "rw":
            raise PermissionError(f"read-only: {FILES_ENV} isn't rw, the file isn't written")
        if path not in allowed:
            raise PermissionError(f"{path} isn't a file this batch previewed: not written")
        if list(genres_) != list(allowed[path]):
            raise PermissionError(f"{path}: {genres_} isn't what the preview said ({allowed[path]}): not written")
        filetags.write_genres(path, list(genres_))
    return write


def _file_rows(conn: sqlite3.Connection, album_key: int) -> list[sqlite3.Row]:
    """The album's track files as jimbo-dj's apply will find them (live tracks with a local path), with what the last
    file_tags read saw in each."""
    try:
        return conn.execute("SELECT t.rating_key, t.title, t.local_path, f.genres, f.read_at, f.error FROM tracks t "
                            "LEFT JOIN file_tags f ON f.rating_key = t.rating_key WHERE t.album_key = ? "
                            "AND t.removed_at IS NULL AND t.local_path IS NOT NULL ORDER BY t.rating_key",
                            (album_key,)).fetchall()
    except sqlite3.OperationalError:  # no file_tags table anywhere yet: nothing read
        return conn.execute("SELECT rating_key, title, local_path, NULL AS genres, NULL AS read_at, NULL AS error "
                            "FROM tracks WHERE album_key = ? AND removed_at IS NULL AND local_path IS NOT NULL "
                            "ORDER BY rating_key", (album_key,)).fetchall()


def _files_preview(conn: sqlite3.Connection, item: dict) -> list[dict]:
    """Each of an album's files the batch would change (jimbo-dj's ``file_after`` on the genres the last read saw), or
    can't tell yet (never read, or unreadable: ``before`` None)."""
    out = []
    for r in _file_rows(conn, item["album_key"]):
        before = None
        if r["genres"] is not None and r["error"] is None:
            try:
                before = json.loads(r["genres"])
            except ValueError:
                before = None
        after = tagwrite.file_after(before, item["changes"]) if before is not None else None
        if before is None or after != before:
            out.append({"rating_key": r["rating_key"], "title": r["title"], "path": r["local_path"],
                        "before": before, "after": after, "read_at": r["read_at"], "error": r["error"]})
    return out


def _kinds(raw) -> list[str]:
    if raw is None or raw == "" or raw == []:
        return list(tagwrite.DEFAULT)
    kinds = [k.strip() for k in (raw.split(",") if isinstance(raw, str) else raw) if str(k).strip()]
    bad = [k for k in kinds if k not in tagwrite.FIXABLE]
    if bad:
        raise BadRequest(f"not a kind Fix in Plex fixes: {', '.join(bad)} (it fixes {', '.join(tagwrite.FIXABLE)})")
    return kinds


def _albums(raw) -> list[int] | None:
    if raw is None or raw == "" or raw == []:
        return None
    try:
        keys = [int(k) for k in (raw.split(",") if isinstance(raw, str) else raw)]
    except (TypeError, ValueError):
        raise BadRequest("albums must be album keys (numbers)") from None
    if len(keys) > MAX_ALBUMS:
        raise BadRequest(f"at most {MAX_ALBUMS} albums in one batch")
    return keys


def digest(items: list[dict], files: bool = False) -> str:
    """A hash of the preview's albums, their genres before and after, and with Files too each file's path, before and
    after (the same as T40's without it)."""
    rows = [[i["album_key"], i["before"], i["after"]] for i in items]
    if files:
        rows = [r + [[[f["path"], f["before"], f["after"]] for f in i.get("files") or []]] for r, i in zip(rows, items)]
    raw = json.dumps(rows, separators=(",", ":"))
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def _plan(conn: sqlite3.Connection, kinds: list[str], albums: list[int] | None, files: bool = False) -> dict:
    p = tagwrite.plan(tags.library(conn), kinds, albums)
    if files:
        for it in p["items"]:
            it["files"] = _files_preview(conn, it)
    every = [f for it in p["items"] for f in it.get("files") or []]
    return p | {"digest": digest(p["items"], files) if p["items"] else None, "files_asked": files,
                "file_count": sum(1 for f in every if f["before"] is not None),
                "files_unread": sum(1 for f in every if f["before"] is None)}


def _truthy(v) -> bool:
    return v is True or str(v).strip().lower() in ("1", "true", "on", "yes")


def plan(conn: sqlite3.Connection, settings: Settings, kinds=None, albums=None, files=False) -> dict:
    """The preview (``GET /api/tags/fix/plan?kinds=…&albums=…&files=…``): jimbo-dj's plan, with Files too each file it
    would change, its digest, and whether Apply can run (owned, Plex set up, and with files the mount read and write
    and every file read)."""
    k, a, f = _kinds(kinds), _albums(albums), _truthy(files)
    p = _plan(conn, k, a, f)
    owned = is_owned(settings)
    fs = files_state(settings) | {"read": filetags.status(conn)}
    can = owned and not set_up(settings) and 0 < p["albums"] <= MAX_ALBUMS
    if f:
        can = can and fs["writable"] and not p["files_unread"]
    return p | {"owned": owned, "set_up": set_up(settings), "albums_asked": a, "too_many": p["albums"] > MAX_ALBUMS,
                "max_albums": MAX_ALBUMS, "files": fs, "files_note": None if f else FILES, "rule": RULES,
                "can_apply": can}


def _log(con, action: str, reason: str, batch: str | None, kinds, dig: str | None, counts: dict, run_id: int | None,
         undoes: int | None = None) -> int:
    with con:
        return con.execute("INSERT INTO tag_log (at, batch, action, reason, kinds, digest, counts, run_id, undoes) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (time.time(), batch, action, reason, json.dumps(kinds), dig,
                            json.dumps(counts, sort_keys=True), run_id, undoes)).lastrowid


def _undo_text(batch: str) -> str:
    return f"POST /api/tags/fix/batches/{batch}/undo with a reason (TAGS → Proposals → Fix in Plex's batches)."


def _refuse(settings: Settings, job: str, t0: float, reason: str, why: str) -> None:
    own.log_run(settings.data_dir, job, t0, False, {}, f"Refused: {why}", reason or "-", "Nothing was written.")
    raise StepRefused(why)


def _check_files(items: list[dict]) -> list[str]:
    """Each previewed file read again (jimbo-dj's ``read_genres``): what differs from what the preview saw, named."""
    out = []
    for it in items:
        for f in it.get("files") or []:
            try:
                now = filetags.read_genres(f["path"])
            except Exception as e:  # noqa: BLE001 - a missing or unreadable file is named, nothing written
                out.append(f"{f['path'].rsplit('/', 1)[-1]} can't be read ({str(e)[:80]})")
                continue
            if now != f["before"]:
                out.append(f"{f['path'].rsplit('/', 1)[-1]} has {', '.join(now) or 'no genre'} now, the preview saw "
                           f"{', '.join(f['before'] or []) or 'no genre'}")
    return out


def apply(settings: Settings, body: dict) -> dict:
    """Apply the previewed fixes (``{kinds, albums?, files?, digest, reason}``): refused before the copy, without a
    reason, or unless the plan still has the preview's digest. With ``files``, also refused unless the mount is read and
    write, the analysis cut-over owned, every file read, and every file still as the preview saw it. Then jimbo-dj's
    ``tagwrite.apply`` over the genre-only Plex client (and the guarded file writer): each album checked, changed and
    locked, logged in ``tag_edits`` (and each file in ``tag_file_edits``) by batch; the batch in ``tag_log``."""
    t0 = time.time()
    reason = (body or {}).get("reason") or ""
    _needs_reason(reason)
    kinds, albums, files = _kinds(body.get("kinds")), _albums(body.get("albums")), _truthy(body.get("files"))
    want = body.get("digest")
    if not want:
        raise BadRequest("the preview's digest is required: preview first")
    con = _writer(settings, JOB_APPLY, t0, reason)
    try:
        with _lock:
            if files:
                fs = files_state(settings)
                if not fs["writable"]:
                    _refuse(settings, JOB_APPLY, t0, reason, f"Files too: {fs['why']}")
            conn = own.reader(settings.legacy_db, settings.data_dir)
            try:
                p = _plan(conn, kinds, albums, files)
            finally:
                conn.close()
            if p["digest"] != want:
                raise StepRefused("the plan has changed since the preview (a sync, a file_tags read or another batch): "
                                  "preview again")
            if not p["items"]:
                raise StepRefused("nothing to fix for these kinds")
            if len(p["items"]) > MAX_ALBUMS:
                raise BadRequest(f"at most {MAX_ALBUMS} albums in one batch: pick some albums")
            allowed: dict[str, list[str]] = {}
            if files:
                if p["files_unread"]:
                    _refuse(settings, JOB_APPLY, t0, reason,
                            f"Files too: {p['files_unread']} of the batch's files haven't been read (or couldn't be): "
                            f"run the file_tags read, then preview again")
                changed = _check_files(p["items"])
                if changed:
                    _refuse(settings, JOB_APPLY, t0, reason,
                            f"Files too: {len(changed)} files changed since they were read ("
                            + "; ".join(changed[:5]) + "): run the file_tags read, then preview again")
                allowed = {f["path"]: f["after"] for it in p["items"] for f in it["files"]}
            server = _server(settings)
            try:
                if files:
                    res = tagwrite.apply(con, server, p["items"], p["kinds"], files=True, reader=filetags.read_genres,
                                         writer=_guarded(settings, allowed))
                else:
                    res = tagwrite.apply(con, server, p["items"], p["kinds"], files=False, reader=_no_files,
                                         writer=_no_files)
            finally:
                server.close()
            counts = {"albums": len(p["items"]), "applied": res["applied"], "skipped": len(res["skipped"]),
                      "failed": len(res["failed"]), "plex_requests": server.requests}
            if files:
                counts |= {"files_previewed": p["file_count"], "files": res["files"]}
            batch = res["batch"]
            ok = not res["failed"]
            files_note = (f"{res['files']} of {p['file_count']} files' genre tags changed"
                          + (f" ({res['files_error']})" if res["files_error"] else "") + "." if files else FILES)
            note = (f"Fix in Plex: {res['applied']} of {len(p['items'])} albums' genres changed and locked"
                    + (f", {len(res['skipped'])} skipped (Plex had other tags)" if res["skipped"] else "")
                    + (f", {len(res['failed'])} failed" if res["failed"] else "") + f". {files_note}")
            run_id = own.log_run(settings.data_dir, JOB_APPLY, t0, ok, counts | {"batch": batch}, note, reason.strip(),
                                 _undo_text(batch) if batch else "Nothing was changed.")
            log_id = _log(con, "apply", reason.strip(), batch, p["kinds"], want, counts, run_id)
        return res | {"log_id": log_id, "run_id": run_id, "counts": counts, "note": note, "files_note": files_note,
                      "undo": _undo_text(batch) if batch else None}
    finally:
        con.close()


def _same(a: list[str], b: list[str]) -> bool:
    return sorted(map(norm, a)) == sorted(map(norm, b))


def _afterwards(con, server: PlexAlbumGenres, rows: list, frows: list) -> dict:
    """After an undo: does Plex read as it did before the batch (each album's genres and its lock), and does each file
    the batch changed hold its genres from before? Read from Plex and the files again (cut-over 5's gate)."""
    differs = []
    for r in rows:
        try:
            album = server.fetchItem(r["album_key"])
            now, locked = [g.tag for g in (album.genres or [])], bool(album.isLocked("genre"))
        except Exception as e:  # noqa: BLE001 - named, not raised: the undo itself is done
            differs.append({"album_key": r["album_key"], "title": r["title"], "why": f"Plex not read: {str(e)[:120]}"})
            continue
        before = json.loads(r["before"])
        if not _same(now, before) or locked != bool(r["was_locked"]):
            differs.append({"album_key": r["album_key"], "title": r["title"], "plex": now, "before": before,
                            "locked": locked, "was_locked": bool(r["was_locked"])})
    files_differ = []
    for r in frows:
        try:
            now = filetags.read_genres(r["path"])
        except Exception as e:  # noqa: BLE001
            files_differ.append({"path": r["path"], "why": f"not read: {str(e)[:120]}"})
            continue
        if now != json.loads(r["before"]):
            files_differ.append({"path": r["path"], "now": now, "before": json.loads(r["before"])})
    return {"albums_same": len(rows) - len(differs), "albums_differ": differs[:EXAMPLES],
            "files_same": len(frows) - len(files_differ), "files_differ": files_differ[:EXAMPLES],
            "same": not differs and not files_differ}


def _undo(settings: Settings, con, batch: str, reason: str, server: PlexAlbumGenres) -> dict:
    rows = con.execute("SELECT * FROM tag_edits WHERE batch = ? AND undone_at IS NULL", (batch,)).fetchall()
    frows = con.execute("SELECT * FROM tag_file_edits WHERE batch = ? AND undone_at IS NULL", (batch,)).fetchall()
    if not rows and not frows:
        if con.execute("SELECT 1 FROM tag_edits WHERE batch = ? UNION ALL SELECT 1 FROM tag_file_edits WHERE batch = ?",
                       (batch, batch)).fetchone():
            raise StepRefused(f"batch {batch} is undone already")
        raise NotFound(f"no Fix in Plex batch {batch}")
    if frows:
        fs = files_state(settings)
        if not fs["writable"]:
            raise StepRefused(f"batch {batch} also changed {len(frows)} files' genre tags, and they can't be put back "
                              f"now: {fs['why']} The batch is left as it is.")
    keys = sorted({r["album_key"] for r in rows} | {r["album_key"] for r in frows})
    first = con.execute("SELECT MIN(id) FROM tag_edits WHERE batch = ?", (batch,)).fetchone()[0] or 0
    newer = con.execute(f"SELECT batch, album_key, title FROM tag_edits WHERE album_key IN ({','.join('?' * len(keys))}) "
                        f"AND batch != ? AND undone_at IS NULL AND id > ? ORDER BY id DESC LIMIT 1",
                        (*keys, batch, first)).fetchone()
    if newer:
        raise StepRefused(f"{newer['title'] or newer['album_key']} was changed again since, by batch {newer['batch']}: "
                          f"undo that one first")
    t0 = time.time()
    if frows:
        allowed = {r["path"]: json.loads(r["before"]) for r in frows}
        res = tagwrite.undo(con, server, batch, reader=filetags.read_genres, writer=_guarded(settings, allowed))
    else:
        res = tagwrite.undo(con, server, batch, reader=_no_files, writer=_no_files)
    after = _afterwards(con, server, rows, frows)
    ok = not res["failed"]
    counts = {"albums": len(rows), "undone": res["undone"], "failed": len(res["failed"]),
              "plex_requests": server.requests, "same": after["same"], "albums_same": after["albums_same"],
              "albums_differ": after["albums_differ"]}
    if frows:
        counts |= {"files": len(frows), "files_undone": res["files"], "files_same": after["files_same"],
                   "files_differ": after["files_differ"]}
    applied = con.execute("SELECT id FROM tag_log WHERE batch = ? AND action = 'apply' ORDER BY id DESC LIMIT 1",
                          (batch,)).fetchone()
    run_id = own.log_run(settings.data_dir, JOB_UNDO, t0, ok, counts | {"batch": batch},
                         f"Undid Fix in Plex batch {batch}: {res['undone']} of {len(rows)} albums put back"
                         + (f", {res['files']} of {len(frows)} files" if frows else "")
                         + (f", {len(res['failed'])} failed (try again)" if res["failed"] else "")
                         + (". Plex and the files read as before the batch." if after["same"]
                            else ". Not everything reads as before the batch (changed since?): see the counts."),
                         reason, "Preview and apply the fixes again (TAGS → Proposals → Fix in Plex).")
    log_id = _log(con, "undo", reason, batch, None, None, counts, run_id, undoes=applied["id"] if applied else None)
    return res | {"log_id": log_id, "run_id": run_id, "counts": counts, "afterwards": after}


def undo(settings: Settings, batch: str, reason: str) -> dict:
    """Undo one batch (``{reason}``), jimbo-dj's or traqfreq's: refused before the copy, once undone, while a newer
    batch on one of its albums stands, or when it changed files and the mount isn't read and write."""
    t0 = time.time()
    _needs_reason(reason)
    con = _writer(settings, JOB_UNDO, t0, reason)
    try:
        with _lock:
            tagwrite.ensure(con)
            server = _server(settings)
            try:
                return _undo(settings, con, batch, reason.strip(), server)
            finally:
                server.close()
    finally:
        con.close()


def undo_all(settings: Settings, reason: str) -> dict:
    """Every batch traqfreq applied that still stands (in Plex or in the files), undone newest first (``rollback tags``
    runs it before handing back). Each that can't be undone, or leaves an album or file failed, is named; the others
    are still undone."""
    t0 = time.time()
    _needs_reason(reason)
    con = _writer(settings, JOB_UNDO, t0, reason)
    undone, failed = [], []
    try:
        with _lock:
            tagwrite.ensure(con)
            todo = [r["batch"] for r in con.execute(
                "SELECT l.batch FROM tag_log l WHERE l.action = 'apply' AND l.batch IS NOT NULL AND (EXISTS "
                "(SELECT 1 FROM tag_edits e WHERE e.batch = l.batch AND e.undone_at IS NULL) OR EXISTS "
                "(SELECT 1 FROM tag_file_edits f WHERE f.batch = l.batch AND f.undone_at IS NULL)) ORDER BY l.id DESC")]
            if todo:
                server = _server(settings)
                try:
                    for b in todo:
                        try:
                            r = _undo(settings, con, b, reason.strip(), server)
                            undone.append({"batch": b, "undone": r["undone"], "files": r["files"]})
                            if r["failed"]:
                                failed.append({"batch": b, "why": "; ".join(f["why"] for f in r["failed"])})
                        except (StepRefused, StepFailed, NotFound) as e:
                            failed.append({"batch": b, "why": str(e)})
                finally:
                    server.close()
    finally:
        con.close()
    return {"undone": undone, "failed": failed}


def batches(settings: Settings, limit: int = 20) -> dict:
    """The latest batches, newest first (jimbo-dj's ``tagwrite.batches``): each album before and after, undone or not,
    how many files it changed and how many still stand,
    and from traqfreq's ``tag_log`` who applied it (traqfreq with its reason, or jimbo-dj before the copy) and its
    undo. Before the copy: none here (Fix in Plex is jimbo-dj's; its page lists them)."""
    if not is_owned(settings):
        return {"owned": False, "batches": [], "rule": RULES}
    con = own.connect(settings.data_dir)
    try:
        if "tag_edits" not in own._tables_in(con, "main"):
            return {"owned": True, "batches": [], "rule": RULES}
        out = tagwrite.batches(con, limit)
        logs: dict[str, list[dict]] = {}
        for r in con.execute("SELECT * FROM tag_log WHERE batch IS NOT NULL ORDER BY id"):
            logs.setdefault(r["batch"], []).append({"id": r["id"], "at": r["at"], "action": r["action"],
                                                    "reason": r["reason"], "run_id": r["run_id"],
                                                    "counts": json.loads(r["counts"])})
        for b in out:
            entries = logs.get(b["batch"], [])
            applied = next((e for e in entries if e["action"] == "apply"), None)
            b["by"] = "traqfreq" if applied else "jimbo-dj"
            b["reason"] = applied["reason"] if applied else None
            b["log"] = entries
            b["standing"] = b["albums"] - b["undone"]
            b["files_standing"] = b["files"] - b["files_undone"]
            b["undo"] = _undo_text(b["batch"]) if b["standing"] or b["files_standing"] else None
        return {"owned": True, "batches": out, "rule": RULES}
    finally:
        con.close()
