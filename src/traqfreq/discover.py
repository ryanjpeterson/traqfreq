"""T45, P7 DISCOVER: cut-over 8's three jobs on traqfreq's copy (docs/specs/p7-new-modules.md, "Built in T45").

jimbo-dj's ``releases``, ``journey`` and ``stats`` jobs stop when cut-over 6 sets ``JIMBODJ_SCHEDULER=off``. Cut-over 8
(``traqfreq-cutover copy discover``, own.CUTOVERS ``discover``) copies the caches they write, and these three take them
over as jobs of traqfreq's one scheduler (traqfreq.scheduler), at jimbo-dj's times (its ``SCHEDULE_RELEASES``,
``SCHEDULE_JOURNEY``, ``SCHEDULE_STATS``):

- **releases** (03:30): jimbo-dj's ``releases.refresh``, vendored unchanged: each followed artist's MusicBrainz page
  (``musicbrainz.artist_page``) and, for an artist only in the history, its name match (``find_artist``), most played
  first, within jimbo-dj's budget (50 minutes). Writes mb_artist_pages (cut-over 8's) and mb_artist_names (cut-over 1's).
  Refused while MusicBrainz is off (``TRAQFREQ_MUSICBRAINZ=0``), as jimbo-dj's says "MusicBrainz is off".
- **journey** (04:30): jimbo-dj's ``journey.update(force=True)``, vendored unchanged (its job forces a rebuild): every
  phase, era and first again from the play log, into journey_events and meta ``journey_state``.
- **stats** (hourly at :05): jimbo-dj's rebuilds its ``stats`` rows (statcache.refresh). Those rows are jimbo-dj's
  summaries of its own data, which P1's and P2's compare pages hold traqfreq's numbers against, and their builders
  (jimbo-dj's overview, Wrapped, Home's pool, the tag pages) aren't traqfreq's: so the copy keeps them **as they were on
  the copy day** (a fixed yardstick that no restart of jimbo-dj moves) and nothing here writes them. What the job does
  for traqfreq is what it did for jimbo-dj: it builds traqfreq's own summaries (``store.cached``: HISTORY's summary,
  LIBRARY's stats, TAGS' ladder) when their data has changed, so no page waits for one.

**Only once owned.** Each refuses until ``discover`` is owned (and ``plex``, which it needs), logged in ``runs`` with the
reason; the scheduler doesn't even try before then. Every run, refused, failed or done, is a ``runs`` row (job
``releases``, ``journey`` or ``stats``) with its counts, note, reason and undo.

**One connection that reads everything and writes only traqfreq's copy** (``_job_con``, as the playlist jobs'):
library.sqlite as ``main``, jimbo-dj's file attached read-only (``mode=ro``) with a TEMP VIEW for each table traqfreq
doesn't own yet (the analyzer's, before cut-over 3), so jimbo-dj's code reads what it always read. A write to a
jimbo-dj table fails.
"""
from __future__ import annotations

import logging
import sqlite3
import threading
import time
from urllib.parse import quote

from . import history, legacy, library, own, release_tracks, store, tags
from .playlog import StepFailed, StepRefused
from .settings import Settings
from .vendor import journey, musicbrainz, releases, schedule
from .vendor.jimbodj_history import in_zone

log = logging.getLogger(__name__)

CUTOVER = "discover"
JOBS = ("releases", "journey", "stats")
# T47: traqfreq's own DISCOVER job (no jimbo-dj counterpart): each album's MusicBrainz track list (release_tracks).
OWN_JOBS = ("release_tracks",)
LABEL = {**{j: schedule.JOBS[j][0] for j in JOBS}, "release_tracks": "Read albums' track lists"}
NOTHING = "Nothing was written."
UNDO = {
    "releases": "Nothing to undo: these are MusicBrainz's answers kept as a cache (mb_artist_pages, mb_artist_names); "
                "each artist's page is read again on its own schedule (every 7 to 45 days). To hand DISCOVER's caches "
                "back to jimbo-dj: traqfreq-cutover rollback discover --reason ….",
    "journey": "Nothing to undo: journey_events is worked out whole from the play log each time, so the same plays give "
               "the same phases (each keeps when it was first seen). To hand it back to jimbo-dj: traqfreq-cutover "
               "rollback discover --reason ….",
    "stats": "Nothing to undo: it only builds traqfreq's own summaries (traqfreq.sqlite) ahead of the pages that read "
             "them; jimbo-dj's stats rows are kept as copied.",
    "release_tracks": "Nothing to undo: these are MusicBrainz's answers kept as a cache (mb_release_tracks, traqfreq's "
                      "own table); each release is read again after 120 days. Missing tracks only reads it.",
}
# stats: traqfreq's summaries the job keeps built, each (name in store.stats, its key, its builder).
SUMMARIES = ("history.summary", "library.stats", "tags.ladder")

_lock = threading.Lock()


# --- refusing, logged --------------------------------------------------------------------------------------------
def _refuse(settings: Settings, job: str, t0: float, reason: str, why: str):
    if own.path(settings.data_dir).is_file():
        own.log_run(settings.data_dir, job, t0, False, {}, f"Refused: {why}", reason or "-", NOTHING)
    raise StepRefused(why)


def _check(settings: Settings, job: str, t0: float, reason: str) -> None:
    """A reason, and the discover cut-over (and plex, which the jobs read) owned; otherwise refused and logged."""
    if job not in JOBS + OWN_JOBS:
        raise StepRefused(f"no DISCOVER job {job!r}: one of {', '.join(JOBS + OWN_JOBS)}")
    if not (reason or "").strip():
        raise StepRefused("a reason is required")
    for name in (CUTOVER, "plex"):
        state = own.record(settings.data_dir, name)["state"]
        if state != own.OWNED:
            _refuse(settings, job, t0, reason,
                    f"the {name} cut-over isn't owned by traqfreq ({state.replace('_', ' ')}), so jimbo-dj still writes "
                    f"DISCOVER's caches. Run traqfreq-cutover copy {name} once jimbo-dj's scheduler is off "
                    f"(JIMBODJ_SCHEDULER=off, cut-over 6).")
    if not own.can_read(settings.legacy_db, settings.data_dir):  # T75: or jimbo-dj retired
        _refuse(settings, job, t0, reason, "TRAQFREQ_LEGACY_DB is not set")


# --- the job connection ------------------------------------------------------------------------------------------
def _tables(con: sqlite3.Connection, schema: str) -> set[str]:
    return {r[0] for r in con.execute(f"SELECT name FROM {schema}.sqlite_master WHERE type IN ('table', 'view') "
                                      "AND name NOT LIKE 'sqlite_%'")}


def _job_con(settings: Settings) -> sqlite3.Connection:
    """library.sqlite to write, opened the way jimbo-dj opens its file (WAL, synchronous NORMAL, no memory-mapped reads),
    with jimbo-dj's file read-only behind it for every table traqfreq doesn't own yet."""
    p = own.path(settings.data_dir)
    con = sqlite3.connect(f"file:{quote(str(p.resolve()))}", uri=True, timeout=60, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("PRAGMA mmap_size=0")
    if own.retired(settings.data_dir) is not None:  # T75: every table it reads is in library.sqlite
        return con
    legacy.attach(con, settings.legacy_db, "jd")
    have = _tables(con, "main")
    for name in sorted(_tables(con, "jd") - have):
        try:
            con.execute(f'CREATE TEMP VIEW "{name}" AS SELECT * FROM jd."{name}"')
        except sqlite3.Error:  # a virtual table whose module isn't here: nothing in the jobs reads it
            continue
    return con


def _rows(con: sqlite3.Connection, table: str) -> int:
    return con.execute(f'SELECT COUNT(*) FROM main."{table}"').fetchone()[0] if table in _tables(con, "main") else 0


# --- the three jobs ----------------------------------------------------------------------------------------------
def _releases(settings: Settings, con: sqlite3.Connection) -> tuple[dict, str]:
    if not musicbrainz.enabled():
        raise StepRefused("MusicBrainz is off (TRAQFREQ_MUSICBRAINZ=0)")
    before = {"pages": _rows(con, "mb_artist_pages"), "names": _rows(con, "mb_artist_names")}
    r = releases.refresh(con)
    counts = {**r, "pages_before": before["pages"], "pages": _rows(con, "mb_artist_pages"),
              "names_before": before["names"], "names": _rows(con, "mb_artist_names")}
    note = (f"{r['checked']:,} discographies checked" + (f", {r['matched']:,} matched by name" if r.get("matched") else "")
            + (f", {r['left']:,} left for next time" if r.get("left") else ""))
    return counts, note


def _journey(settings: Settings, con: sqlite3.Connection) -> tuple[dict, str]:
    tz = history.listen_tz(con, settings.tz)
    with in_zone(tz):
        r = journey.update(con, force=True)
    counts = {k: r.get(k) for k in ("events", "phases", "seconds", "rebuilt")} | {"tz": str(tz)}
    note = f"{r.get('phases', 0):,} phases, {r.get('events', 0):,} moments in all ({r.get('seconds', 0)} s)"
    return counts, note  # jimbo-dj's _journey_note


def _builders(settings: Settings, conn: sqlite3.Connection) -> dict:
    """Each summary the stats job keeps built: (its key now, its builder), as its endpoint caches it (app.py)."""
    return {"history.summary": (history.cache_key(conn, settings.tz), lambda: history.summary(conn, settings.tz)),
            "library.stats": (library.cache_key(conn), lambda: library.stats(conn, settings.tz)),
            "tags.ladder": (tags.cache_key(conn), lambda: tags.overview(conn))}


def _stats(settings: Settings, _con: sqlite3.Connection) -> tuple[dict, str]:
    conn = own.reader(settings.legacy_db, settings.data_dir)  # the pages' reading connection
    built, current, failed = [], [], {}
    try:
        for name, (key, build) in _builders(settings, conn).items():
            try:
                _value, info = store.cached(settings.data_dir, name, key, build)
            except Exception as e:  # noqa: BLE001 - one summary failing mustn't stop the others (statcache.refresh)
                log.exception("stats %s", name)
                failed[name] = f"{type(e).__name__}: {e}"[:200]
                continue
            (current if info["hit"] else built).append(name)
    finally:
        conn.close()
    counts = {"built": built, "current": current, "failed": failed}
    note = (f"{len(built)} rebuilt" if built else "all current") + (f"; failed: {', '.join(failed)}" if failed else "")
    if failed:
        raise StepFailed(note)  # statcache.refresh raises when one failed
    return counts, note


def _release_tracks(settings: Settings, con: sqlite3.Connection) -> tuple[dict, str]:
    """T47: each live album's MusicBrainz release track list into mb_release_tracks (traqfreq.release_tracks)."""
    if not musicbrainz.enabled():
        raise StepRefused("MusicBrainz is off (TRAQFREQ_MUSICBRAINZ=0)")
    before = _rows(con, release_tracks.TABLE)
    r = release_tracks.refresh(con)
    counts = {**r, "releases_before": before, "releases": _rows(con, release_tracks.TABLE)}
    note = (f"{r['ok']:,} track lists read" + (f", {r['missing']:,} not in MusicBrainz" if r["missing"] else "")
            + (f", {r['errors']:,} failed" if r["errors"] else "") + (f", {r['left']:,} left for next time" if r["left"] else "")
            if r["looked_up"] or r["left"] else "every album's track list is current")
    return counts, note


WORK = {"releases": _releases, "journey": _journey, "stats": _stats, "release_tracks": _release_tracks}


def run(settings: Settings, job: str, reason: str) -> dict:
    """Run one DISCOVER job with ``reason`` on library.sqlite, logged in ``runs`` (job ``releases``, ``journey`` or
    ``stats``). Refused (logged) before the copy; one DISCOVER job at a time."""
    t0 = time.time()
    _check(settings, job, t0, reason)
    if not _lock.acquire(blocking=False):
        _refuse(settings, job, t0, reason, "a DISCOVER job is already running")
    try:
        con = _job_con(settings)
        try:
            try:
                counts, note = WORK[job](settings, con)
            except StepRefused as e:
                _refuse(settings, job, t0, reason, str(e))
            except StepFailed as e:
                own.log_run(settings.data_dir, job, t0, False, {}, f"Failed: {e}", reason, UNDO[job])
                raise
            except Exception as e:  # noqa: BLE001 - logged as failed; what was written before the error is kept
                why = f"{type(e).__name__}: {e}"[:300]
                own.log_run(settings.data_dir, job, t0, False, {}, f"Failed: {why}", reason, UNDO[job])
                raise StepFailed(why) from None
        finally:
            con.close()
        run_id = own.log_run(settings.data_dir, job, t0, True, counts, note, reason, UNDO[job])
        return {"ok": True, "job": job, "run_id": run_id, "note": note, "counts": counts}
    finally:
        _lock.release()


# --- what SETUP and the command show ------------------------------------------------------------------------------
def state(settings: Settings) -> dict:
    """The cut-over, each job's newest run and what its tables hold (read-only: reading creates nothing)."""
    rec = own.record(settings.data_dir, CUTOVER)
    tables: dict[str, int | None] = {}
    if own.can_read(settings.legacy_db, settings.data_dir):
        try:
            conn = own.reader(settings.legacy_db, settings.data_dir)
        except legacy.LegacyDBMissing:
            conn = None
        if conn is not None:
            try:
                have = legacy.table_names(conn)
                for t in own.CUTOVERS[CUTOVER].optional:
                    tables[t] = conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] if t in have else None
            finally:
                conn.close()
    jobs = []
    for j in JOBS + OWN_JOBS:
        last = own.runs(settings.data_dir, limit=1, job=j)
        jobs.append({"id": j, "label": LABEL[j], "when": schedule.describe(j) if j in JOBS else
                     (f"Every day at {settings.release_tracks}" if settings.release_tracks else "Off"),
                     "last": last[0] if last else None})
    return {"cutover": CUTOVER, "state": rec["state"], "copied_at": rec["copied_at"], "tables": tables, "jobs": jobs,
            "musicbrainz": musicbrainz.enabled(), "kept": "stats"}
