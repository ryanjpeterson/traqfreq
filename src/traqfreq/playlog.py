"""T31, P6 cut-over 1: traqfreq's play log and MusicBrainz lookups (docs/specs/t29-cutovers.md).

After each Plex sync, as jimbo-dj's ``_history_after_sync`` does, with traqfreq's order since C1b (``after_sync``):
Plex's newest plays (Plex is first: it's local), ListenBrainz when it's set up; Last.fm only from exports and the
manual import (its scrobble API needs Pro now). Then the MusicBrainz enricher. jimbo-dj's code does the work, vendored
unchanged (vendor/playlog.py: ``import_lastfm_api``, ``import_plex``, ``_insert``, ``dedupe``, ``rematch``,
``_finish_import``; vendor/musicbrainz.py: ``enrich``). This module is the only way in, with traqfreq's rules:

- **One writer.** Everything goes through ``vendor/db.connect``: traqfreq's library.sqlite only, and only once the
  ``plex`` cut-over is owned; before that each step refuses with the reason. One import at a time (a lock), one
  MusicBrainz pass at a time (another).
- **Nothing counts twice.** jimbo-dj's ``_insert`` keeps out a listen already there and its ``dedupe`` decides what
  counts, by traqfreq's source order (``sources.PRIORITY``, Plex first).
- **Logged with an undo.** Every import, refused, failed or done, is a row in ``runs`` (when library.sqlite exists)
  and every done import a ``history_imports`` row, as in jimbo-dj. An import's listens are the ids between the
  highest before and after it (one writer, so nothing else lands between); T32 records them in ``listens_import``
  and ``traqfreq-cutover undo <import>`` takes exactly them out again (traqfreq.imports).
- **Secrets stay secret.** The Last.fm key, the ListenBrainz token and the Plex token are never shown, returned or
  logged.

T33: ListenBrainz (traqfreq.listenbrainz, traqfreq's own code) runs through the same ``_import``, so it gets the same
refusals, ``runs`` row and undo; in the chain it comes before Plex's plays when TRAQFREQ_LISTENBRAINZ_USER is set.
"""
from __future__ import annotations

import threading
import time

from . import own, sources
from .settings import Settings
from .vendor import db, musicbrainz, playlog, plex

sources.use_order()  # the vendored dedupe counts by traqfreq's order (Plex first), not jimbo-dj's

CUTOVER = "plex"
JOB_LASTFM = "lastfm_import"
JOB_LISTENBRAINZ = "listenbrainz_import"
JOB_PLEX = "plex_history"
JOB_MB = "musicbrainz"
JOB_ORDER = "dedupe_order"
ORDER_META = "dedupe_order"
NOTHING = "Nothing was written."
MB_UNDO = ("Nothing to undo: these are MusicBrainz's answers kept as a cache (mb_artists, mb_releases); each is read "
           "again after 120 days.")

_history_lock = threading.Lock()
_mb_lock = threading.Lock()


class StepRefused(RuntimeError):
    """The step didn't start: the reason says why. Nothing was written."""


class StepFailed(RuntimeError):
    """The step started and stopped on an error (Last.fm or Plex down, say). The message holds no secret."""


def _clean(text: str, settings: Settings) -> str:
    for secret in (settings.plex_token, settings.lastfm_api_key, settings.listenbrainz_token):
        if secret:
            text = text.replace(secret, "…")
    return text


def _refuse(settings: Settings, job: str, t0: float, reason: str, why: str):
    if own.path(settings.data_dir).is_file():
        own.log_run(settings.data_dir, job, t0, False, {}, f"Refused: {why}", reason or "-", NOTHING)
    raise StepRefused(why)


def _check_owned(settings: Settings, job: str, t0: float, reason: str) -> None:
    if not (reason or "").strip():
        raise StepRefused("a reason is required")
    state = own.record(settings.data_dir, CUTOVER)["state"]
    if state != own.OWNED:
        _refuse(settings, job, t0, reason,
                f"the {CUTOVER} cut-over isn't owned by traqfreq ({state.replace('_', ' ')}), so jimbo-dj still writes "
                f"the play log. Run traqfreq-cutover copy {CUTOVER} at deploy, after jimbo-dj's sync is off.")


def _ids(a: int, b: int) -> str:
    return f"id {a}" if a == b else f"ids {a}–{b}"


def _max_id(con) -> int:
    return con.execute("SELECT COALESCE(MAX(id), 0) FROM listens").fetchone()[0]


def _import(settings: Settings, job: str, source: str, reason: str, work) -> dict:
    """Run one vendored import on library.sqlite and log it. ``work(con)`` returns jimbo-dj's ``_finish_import`` dict."""
    t0 = time.time()
    _check_owned(settings, job, t0, reason)
    if not _history_lock.acquire(blocking=False):
        _refuse(settings, job, t0, reason, "an import is already running")
    try:
        from . import imports  # T32: undo per import (imports imports this module)

        own.connect(settings.data_dir).close()  # traqfreq's own tables (listens_import, import_aside) are there
        con = db.connect(own.path(settings.data_dir))
        try:
            imports.backfill(con, settings.data_dir)
            before = _max_id(con)
            snap = imports.snapshot(con)
            try:
                r = work(con)
            except Exception as e:  # noqa: BLE001 - logged; history is extra, a sync never fails over it
                why = _clean(f"{type(e).__name__}: {e}", settings)
                after = _max_id(con)
                undo = (f"Listens {_ids(before + 1, after)} were added before the error, with no import row, so no "
                        f"undo by import: importing the same files again adds nothing for them." if after > before
                        else NOTHING)
                own.log_run(settings.data_dir, job, t0, False, {"first_id": before + 1, "last_id": after},
                            f"Failed: {why}", reason, undo)
                raise StepFailed(why) from None
            after = _max_id(con)
            import_id = con.execute("SELECT MAX(id) FROM history_imports WHERE source = ?", (source,)).fetchone()[0]
            took = imports.record(con, import_id, before, snap)["removed"]
        finally:
            con.close()
        counts = {**r, "import_id": import_id, "first_id": before + 1 if after > before else None,
                  "last_id": after if after > before else None, "taken_out": took}
        note = (f"{r.get('added', 0):,} new listens of {r.get('rows', 0):,} read"
                + (f" ({r['duplicates']:,} listens in all are another play's duplicate)" if r.get("duplicates") else "")
                + f"; {r.get('matched', 0):,} of {r.get('songs', 0):,} songs are in the library")
        undo = (f"Import {import_id} added listens {_ids(before + 1, after)}: traqfreq-cutover undo {import_id} "
                f"--reason … sets them aside" + (f" and puts back the {took:,} it took out" if took else "")
                + ", then dedupes and rematches." if after > before or took
                else f"Import {import_id} added no listens: nothing to undo.")
        run_id = own.log_run(settings.data_dir, job, t0, True, counts, note, reason, undo)
        return {"ok": True, "job": job, "run": run_id, "note": note, **counts}
    finally:
        _history_lock.release()


def import_lastfm(settings: Settings, reason: str) -> dict:
    """New scrobbles from Last.fm's API, from the newest one there is on (jimbo-dj's ``import_lastfm_api``)."""
    if not (settings.lastfm_user and settings.lastfm_api_key):
        t0 = time.time()
        _check_owned(settings, JOB_LASTFM, t0, reason)
        _refuse(settings, JOB_LASTFM, t0, reason, "TRAQFREQ_LASTFM_USER and TRAQFREQ_LASTFM_API_KEY are not both set")
    return _import(settings, JOB_LASTFM, "lastfm", reason,
                   lambda con: playlog.import_lastfm_api(con, settings.lastfm_user, settings.lastfm_api_key))


def import_listenbrainz(settings: Settings, reason: str) -> dict:
    """New listens from ListenBrainz's API, from the newest ListenBrainz listen there is on (traqfreq.listenbrainz).
    The token is optional: without it only public listens are read."""
    from . import listenbrainz

    if not settings.listenbrainz_user:
        t0 = time.time()
        _check_owned(settings, JOB_LISTENBRAINZ, t0, reason)
        _refuse(settings, JOB_LISTENBRAINZ, t0, reason, "TRAQFREQ_LISTENBRAINZ_USER is not set")
    return _import(settings, JOB_LISTENBRAINZ, listenbrainz.LISTENBRAINZ, reason,
                   lambda con: listenbrainz.import_api(con, settings.listenbrainz_user, settings.listenbrainz_token))


def import_plex_history(settings: Settings, reason: str, transport=None) -> dict:
    """Plex's play history for the music library, from the last Plex listen minus a day (jimbo-dj's ``import_plex``)."""
    from .plexsync import config_for

    if not (settings.plex_url and settings.plex_token):
        t0 = time.time()
        _check_owned(settings, JOB_PLEX, t0, reason)
        _refuse(settings, JOB_PLEX, t0, reason, "TRAQFREQ_PLEX_URL and TRAQFREQ_PLEX_TOKEN are not both set")

    def work(con):
        cfg = config_for(settings, transport)
        server = plex.connect(cfg)
        try:
            return playlog.import_plex(con, server, plex.music_section(server, cfg))
        finally:
            server.close()

    return _import(settings, JOB_PLEX, "plex", reason, work)


def _per_source(con) -> dict[str, int]:
    return {r[0]: r[1] for r in con.execute("SELECT source, SUM(counted) FROM listens GROUP BY source ORDER BY source")}


def reorder(settings: Settings, reason: str) -> dict | None:
    """C1b: when traqfreq's source order and Last.fm gap rule (``sources.order_key``, C1c) aren't the ones the listens were last deduped by
    (meta ``dedupe_order``; none yet = jimbo-dj's), dedupe every listen again by it, once, logged with the plays per
    source before and after. Only ``counted`` and ``dup_of`` change: no listen is added or deleted. Returns None
    when there's nothing to do."""
    order = sources.order_key()
    t0 = time.time()
    _check_owned(settings, JOB_ORDER, t0, reason)
    if not _history_lock.acquire(blocking=False):
        _refuse(settings, JOB_ORDER, t0, reason, "an import is already running")
    try:
        con = db.connect(own.path(settings.data_dir))
        try:
            was = db.get_meta(con, ORDER_META) or ",".join(sources.JIMBODJ_PRIORITY)
            if was == order:
                return None
            before = _per_source(con)
            dupes = sources.dedupe(con)
            playlog.rematch(con)  # bumps history_version, so every cached number is rebuilt
            with con:
                db.set_meta(con, ORDER_META, order)
            after = _per_source(con)
        finally:
            con.close()
    finally:
        _history_lock.release()
    moved = {s: after.get(s, 0) - before.get(s, 0) for s in sorted(set(before) | set(after))
             if after.get(s, 0) != before.get(s, 0)}
    names = sources.describe
    note = (f"Every listen counted again in the order {names(order)} (was {names(was)}): "
            f"{sum(before.values()):,} plays before, {sum(after.values()):,} after"
            + ("; " + ", ".join(f"{sources.SOURCES.get(k, k)} {v:+,}" for k, v in moved.items()) if moved else "")
            + f"; {dupes:,} listens are another play's duplicate.")
    undo = (f"Nothing was added or deleted, only which listen of a play counts. Putting the order {names(was)} back "
            f"in sources.py counts them by it again at the next sync.")
    counts = {"order": order, "was": was, "plays_before": sum(before.values()), "plays_after": sum(after.values()),
              "before": before, "after": after, "duplicates": dupes}
    run_id = own.log_run(settings.data_dir, JOB_ORDER, t0, True, counts, note, reason, undo)
    return {"ok": True, "job": JOB_ORDER, "run": run_id, "note": note, **counts}


def after_sync(settings: Settings, reason: str, transport=None) -> list[dict]:
    """After each sync (C1b, Plex first): the listens deduped again if the source order changed (``reorder``), then
    (T33) ListenBrainz when it's set up, then Plex's plays. Last.fm is no longer read here: its scrobble API needs a
    Pro subscription now, and traqfreq takes no paid APIs, so Last.fm is historical (an export uploaded under HISTORY,
    or the manual import on IMPORTS for a Pro account). A step that is refused or fails is logged and the next one
    still runs. Returns each step's outcome."""
    out = []
    try:
        if (r := reorder(settings, reason)) is not None:
            out.append({"step": "order", **r})
    except StepRefused as e:
        out.append({"step": "order", "ok": False, "note": str(e)})
    steps = []
    if settings.listenbrainz_user:
        steps.append(("listenbrainz", lambda: import_listenbrainz(settings, reason)))
    steps.append(("plex", lambda: import_plex_history(settings, reason, transport)))
    for name, step in steps:
        try:
            out.append({"step": name, **step()})
        except (StepRefused, StepFailed) as e:
            out.append({"step": name, "ok": False, "note": str(e)})
    return out


# --- MusicBrainz ----------------------------------------------------------------------------------------------
def mb_status(settings: Settings) -> dict:
    """What SETUP shows: on or off, and once plex is owned, jimbo-dj's ``status`` on the copy (read-only)."""
    out = {"enabled": musicbrainz.enabled(), "env": "TRAQFREQ_MUSICBRAINZ", "status": None}
    if own.record(settings.data_dir, CUTOVER)["state"] == own.OWNED:
        con = db.connect(own.path(settings.data_dir))
        try:
            out["status"] = musicbrainz.status(con)
        finally:
            con.close()
    return out


def enrich(settings: Settings, reason: str, limit: int | None = None, should_stop=None) -> dict:
    """jimbo-dj's enricher on library.sqlite: whatever ``todo`` lists, one request every 1.1 s. Logged in ``runs``."""
    t0 = time.time()
    _check_owned(settings, JOB_MB, t0, reason)
    if not musicbrainz.enabled():
        _refuse(settings, JOB_MB, t0, reason, "MusicBrainz is off (TRAQFREQ_MUSICBRAINZ=0)")
    if not _mb_lock.acquire(blocking=False):
        _refuse(settings, JOB_MB, t0, reason, "a MusicBrainz pass is already running")
    try:
        con = db.connect(own.path(settings.data_dir))
        try:
            todo = sum(len(v) for v in musicbrainz.todo(con).values())
            try:
                r = musicbrainz.enrich(con, should_stop=should_stop, limit=limit)
            except Exception as e:  # noqa: BLE001 - what was looked up before the error is kept, as in jimbo-dj
                why = _clean(f"{type(e).__name__}: {e}", settings)
                own.log_run(settings.data_dir, JOB_MB, t0, False, {"todo": todo}, f"Failed: {why}", reason, MB_UNDO)
                raise StepFailed(why) from None
        finally:
            con.close()
        # jimbo-dj's enrich calls the lookups that found something "ok"; here it's "found", so it can't overwrite the
        # step's own "ok" (a pass that found nothing new was reported as failed).
        counts = {**{k: v for k, v in r.items() if k != "ok"}, "found": r["ok"], "todo": todo}
        note = (f"Nothing new to look up" if not todo else
                f"{r['ok']:,} found, {r['missing']} not on MusicBrainz, {r['errors']} failed"
                + (f", {r['left']:,} left for the next pass" if r["left"] else ""))
        run_id = own.log_run(settings.data_dir, JOB_MB, t0, True, counts, note, reason, MB_UNDO)
        return {**counts, "ok": True, "job": JOB_MB, "run": run_id, "note": note}
    finally:
        _mb_lock.release()
