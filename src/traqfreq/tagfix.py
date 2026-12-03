"""T40, P6 cut-over 5: Fix in Plex for albums' genre fields (docs/specs/t29-cutovers.md, "5. Fix in Plex", "Built in
T40").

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
  but an album's genre field. The files' genre tags are T41: ``files`` is always off here and the file reader and
  writer refuse, so audio files stay read-only.
- **Logged with an undo.** jimbo-dj's ``tag_edits`` keeps each album's before and after by batch (and whether the
  field was locked); traqfreq's ``tag_log`` adds the reason, the preview's digest and the ``runs`` row. ``undo`` is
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
from .vendor import config, db, tagwrite

CUTOVER = "tags"
JOB_APPLY, JOB_UNDO = "tag_fix", "tag_fix_undo"
JOBS = (JOB_APPLY, JOB_UNDO)
MAX_ALBUMS = 500  # one batch at most; jimbo-dj's page applies what its preview lists, in one go
FILES = ("The files' genre tags aren't changed: that comes in T41, and only with the music mount read and write "
         "(MUSIC_MOUNT_MODE=rw).")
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
              "track, an artist or a file",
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
    """The file reader and writer handed to jimbo-dj's apply and undo: files are T41, so any call is refused."""
    raise PermissionError("traqfreq doesn't read or write the files' genre tags yet (T41): not changed")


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


def digest(items: list[dict]) -> str:
    raw = json.dumps([[i["album_key"], i["before"], i["after"]] for i in items], separators=(",", ":"))
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def _plan(conn: sqlite3.Connection, kinds: list[str], albums: list[int] | None) -> dict:
    p = tagwrite.plan(tags.library(conn), kinds, albums)
    return p | {"digest": digest(p["items"]) if p["items"] else None}


def plan(conn: sqlite3.Connection, settings: Settings, kinds=None, albums=None) -> dict:
    """The preview (``GET /api/tags/fix/plan?kinds=…&albums=…``): jimbo-dj's plan, its digest, and whether Apply can
    run (owned, Plex set up)."""
    k, a = _kinds(kinds), _albums(albums)
    p = _plan(conn, k, a)
    owned = is_owned(settings)
    return p | {"owned": owned, "set_up": set_up(settings), "albums_asked": a, "too_many": p["albums"] > MAX_ALBUMS,
                "max_albums": MAX_ALBUMS, "files": FILES, "rule": RULES,
                "can_apply": owned and not set_up(settings) and 0 < p["albums"] <= MAX_ALBUMS}


def _log(con, action: str, reason: str, batch: str | None, kinds, dig: str | None, counts: dict, run_id: int | None,
         undoes: int | None = None) -> int:
    with con:
        return con.execute("INSERT INTO tag_log (at, batch, action, reason, kinds, digest, counts, run_id, undoes) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (time.time(), batch, action, reason, json.dumps(kinds), dig,
                            json.dumps(counts, sort_keys=True), run_id, undoes)).lastrowid


def _undo_text(batch: str) -> str:
    return f"POST /api/tags/fix/batches/{batch}/undo with a reason (TAGS → Proposals → Fix in Plex's batches)."


def apply(settings: Settings, body: dict) -> dict:
    """Apply the previewed fixes (``{kinds, albums?, digest, reason}``): refused before the copy, without a reason, or
    unless the plan still has the preview's digest. Then jimbo-dj's ``tagwrite.apply`` (files off) over the genre-only
    Plex client: each album checked, changed and locked, logged in ``tag_edits`` by batch; the batch in ``tag_log``."""
    t0 = time.time()
    reason = (body or {}).get("reason") or ""
    _needs_reason(reason)
    kinds, albums = _kinds(body.get("kinds")), _albums(body.get("albums"))
    want = body.get("digest")
    if not want:
        raise BadRequest("the preview's digest is required: preview first")
    con = _writer(settings, JOB_APPLY, t0, reason)
    try:
        with _lock:
            conn = own.reader(settings.legacy_db, settings.data_dir)
            try:
                p = _plan(conn, kinds, albums)
            finally:
                conn.close()
            if p["digest"] != want:
                raise StepRefused("the plan has changed since the preview (a sync or another batch): preview again")
            if not p["items"]:
                raise StepRefused("nothing to fix for these kinds")
            if len(p["items"]) > MAX_ALBUMS:
                raise BadRequest(f"at most {MAX_ALBUMS} albums in one batch: pick some albums")
            server = _server(settings)
            try:
                res = tagwrite.apply(con, server, p["items"], p["kinds"], files=False, reader=_no_files,
                                     writer=_no_files)
            finally:
                server.close()
            counts = {"albums": len(p["items"]), "applied": res["applied"], "skipped": len(res["skipped"]),
                      "failed": len(res["failed"]), "plex_requests": server.requests}
            batch = res["batch"]
            ok = not res["failed"]
            note = (f"Fix in Plex: {res['applied']} of {len(p['items'])} albums' genres changed and locked"
                    + (f", {len(res['skipped'])} skipped (Plex had other tags)" if res["skipped"] else "")
                    + (f", {len(res['failed'])} failed" if res["failed"] else "") + f". {FILES}")
            run_id = own.log_run(settings.data_dir, JOB_APPLY, t0, ok, counts | {"batch": batch}, note, reason.strip(),
                                 _undo_text(batch) if batch else "Nothing was changed.")
            log_id = _log(con, "apply", reason.strip(), batch, p["kinds"], want, counts, run_id)
        return res | {"log_id": log_id, "run_id": run_id, "counts": counts, "note": note, "files_note": FILES,
                      "undo": _undo_text(batch) if batch else None}
    finally:
        con.close()


def _undo(settings: Settings, con, batch: str, reason: str, server: PlexAlbumGenres) -> dict:
    rows = con.execute("SELECT * FROM tag_edits WHERE batch = ? AND undone_at IS NULL", (batch,)).fetchall()
    if not rows:
        if con.execute("SELECT 1 FROM tag_edits WHERE batch = ?", (batch,)).fetchone():
            raise StepRefused(f"batch {batch} is undone already")
        raise NotFound(f"no Fix in Plex batch {batch}")
    if con.execute("SELECT 1 FROM tag_file_edits WHERE batch = ? AND undone_at IS NULL", (batch,)).fetchone():
        raise StepRefused(f"batch {batch} also changed files' genre tags (jimbo-dj's \"the files too\"): undoing files "
                          f"comes in T41, so the batch is left as it is")
    keys = [r["album_key"] for r in rows]
    newer = con.execute(f"SELECT batch, album_key, title FROM tag_edits WHERE album_key IN ({','.join('?' * len(keys))}) "
                        f"AND batch != ? AND undone_at IS NULL AND id > (SELECT MIN(id) FROM tag_edits WHERE batch = ?) "
                        f"ORDER BY id DESC LIMIT 1", (*keys, batch, batch)).fetchone()
    if newer:
        raise StepRefused(f"{newer['title'] or newer['album_key']} was changed again since, by batch {newer['batch']}: "
                          f"undo that one first")
    t0 = time.time()
    res = tagwrite.undo(con, server, batch, reader=_no_files, writer=_no_files)
    ok = not res["failed"]
    counts = {"albums": len(rows), "undone": res["undone"], "failed": len(res["failed"]),
              "plex_requests": server.requests}
    applied = con.execute("SELECT id FROM tag_log WHERE batch = ? AND action = 'apply' ORDER BY id DESC LIMIT 1",
                          (batch,)).fetchone()
    run_id = own.log_run(settings.data_dir, JOB_UNDO, t0, ok, counts | {"batch": batch},
                         f"Undid Fix in Plex batch {batch}: {res['undone']} of {len(rows)} albums put back"
                         + (f", {len(res['failed'])} failed (try again)" if res["failed"] else "") + ".",
                         reason, "Preview and apply the fixes again (TAGS → Proposals → Fix in Plex).")
    log_id = _log(con, "undo", reason, batch, None, None, counts, run_id, undoes=applied["id"] if applied else None)
    return res | {"log_id": log_id, "run_id": run_id, "counts": counts}


def undo(settings: Settings, batch: str, reason: str) -> dict:
    """Undo one batch (``{reason}``), jimbo-dj's or traqfreq's: refused before the copy, once undone, while a newer
    batch on one of its albums stands, or when it changed files too (T41)."""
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
    """Every batch traqfreq applied that still stands, undone newest first (``rollback tags`` runs it before handing
    back). Each that can't be undone, or leaves an album failed, is named; the others are still undone."""
    t0 = time.time()
    _needs_reason(reason)
    con = _writer(settings, JOB_UNDO, t0, reason)
    undone, failed = [], []
    try:
        with _lock:
            tagwrite.ensure(con)
            todo = [r["batch"] for r in con.execute(
                "SELECT l.batch FROM tag_log l WHERE l.action = 'apply' AND l.batch IS NOT NULL AND EXISTS "
                "(SELECT 1 FROM tag_edits e WHERE e.batch = l.batch AND e.undone_at IS NULL) ORDER BY l.id DESC")]
            if todo:
                server = _server(settings)
                try:
                    for b in todo:
                        try:
                            r = _undo(settings, con, b, reason.strip(), server)
                            undone.append({"batch": b, "undone": r["undone"]})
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
            b["undo"] = _undo_text(b["batch"]) if b["standing"] else None
        return {"owned": True, "batches": out, "rule": RULES}
    finally:
        con.close()
