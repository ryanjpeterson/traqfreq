"""T41, P6 cut-over 5: the ``file_tags`` read (docs/specs/t29-cutovers.md, "5. Fix in Plex", "Built in T41").

jimbo-dj's "file_tags" job reads every genre value in the audio files into its ``file_tags`` table: the files' own
tags, one of the audit's sources (TAGS). Once the ``tags`` cut-over is owned, jimbo-dj's job is off and this one reads
into traqfreq's copy instead, with jimbo-dj's code unchanged (vendor/filetags.py ``scan``: only files new or changed
since the last read, by size and modification time; a file gone from the library loses its row).

- **Reads the files, writes only the database.** mutagen opens each file only to read it; the one table written is
  ``file_tags`` in library.sqlite. It never writes a file, whatever ``MUSIC_MOUNT_MODE`` says.
- **Only once owned.** Before the copy every run is refused (logged in ``runs``): jimbo-dj's job is still the writer.
- **Not over an empty mount.** jimbo-dj's ``scan`` records a missing file as an error row in place of what was read
  before. So a run is refused when the music folders aren't mounted where the tracks' paths say (none of up to
  ``SAMPLE`` files, spread across the library, is there): nothing is written, and the reason names the setting.
- **Each run logged** in ``runs`` (job ``file_tags``) with its counts (files, read, unchanged, couldn't be read) and
  its reason. Nothing to undo: it records what the files hold, and the next run reads a changed file again.
- **When it runs, until cut-over 6's scheduler (T42):** a thread of its own beside the nightly and playlist-jobs ones,
  at jimbo-dj's time for its job (``SCHEDULE_FILE_TAGS``, 02:45 by default, in TZ: after the 02:00 sync), checked
  every 30 s; a run missed while traqfreq was down runs once. ``TRAQFREQ_FILE_TAGS=off`` turns the thread off;
  ``traqfreq-cutover file-tags --reason …`` and ``POST /api/tags/files/run`` run one now.
"""
from __future__ import annotations

import logging
import threading
import time

from . import own, tagfix
from .playlog import StepRefused
from .settings import Settings
from .vendor import db, filetags, schedule

log = logging.getLogger(__name__)

JOB = "file_tags"
CUTOVER = tagfix.CUTOVER
SAMPLE = 50
CHECK_EVERY = 30.0
SCHEDULED = "Scheduled: {label} ({when})"
LABEL = schedule.JOBS[JOB][0]
UNDO = ("Nothing to undo: the run only records what the files hold (no file is written), and the next run reads a "
        "changed file again.")
RULES = {
    "reads": "jimbo-dj's filetags.scan: every live track's file whose size or modification time changed since the "
             "last read is read again (mutagen, read-only); a file gone from the library loses its row",
    "writes": "only the file_tags table in traqfreq's library.sqlite; never a file",
    "mount": f"refused when none of up to {SAMPLE} files spread across the library is where its path says (the music "
             "folders aren't mounted): nothing written",
    "when": "until T42's scheduler: jimbo-dj's time for its file_tags job (SCHEDULE_FILE_TAGS, in TZ), on a thread of "
            "its own; TRAQFREQ_FILE_TAGS=off stops it",
}

_state = {"started": False, "started_at": None}
_start_lock = threading.Lock()


def _refuse(settings: Settings, t0: float, reason: str, why: str) -> None:
    if own.path(settings.data_dir).is_file():
        own.log_run(settings.data_dir, JOB, t0, False, {}, f"Refused: {why}", reason or "-", "Nothing was written.")
    raise StepRefused(why)


def mounted(con) -> dict:
    """Are the music folders where the tracks' paths say? Up to ``SAMPLE`` live tracks' files, spread across the
    library, looked for (``os.path.exists``: nothing is opened)."""
    import os

    paths = [r[0] for r in con.execute("SELECT local_path FROM tracks WHERE removed_at IS NULL "
                                       "AND local_path IS NOT NULL ORDER BY rating_key")]
    if not paths:
        return {"files": 0, "sampled": 0, "found": 0, "mounted": True, "missing_examples": []}
    step = max(1, len(paths) // SAMPLE)
    sample = paths[::step][:SAMPLE]
    missing = [p for p in sample if not os.path.exists(p)]
    return {"files": len(paths), "sampled": len(sample), "found": len(sample) - len(missing),
            "mounted": len(missing) < len(sample), "missing_examples": missing[:3]}


def run(settings: Settings, reason: str) -> dict:
    """One read of the files' genre tags into traqfreq's ``file_tags`` (jimbo-dj's ``filetags.scan``). Refused before the
    copy, without a reason, or when the music folders aren't mounted. Logged in ``runs``."""
    t0 = time.time()
    if not (reason or "").strip():
        raise StepRefused("a reason is required")
    reason = reason.strip()
    state = own.record(settings.data_dir, CUTOVER)["state"]
    if state != own.OWNED:
        _refuse(settings, t0, reason,
                f"the {CUTOVER} cut-over isn't owned by traqfreq ({state.replace('_', ' ')}), so jimbo-dj's file_tags "
                f"job is still the one reading the files")
    con = db.connect(own.path(settings.data_dir))
    try:
        with tagfix._lock:  # one writer of file_tags at a time: Fix in Plex with the files too also writes it
            m = mounted(con)
            if not m["mounted"]:
                _refuse(settings, t0, reason,
                        f"the music folders aren't mounted where the tracks' paths say (none of {m['sampled']} files "
                        f"sampled is there, e.g. {m['missing_examples'][0]}): set MUSIC_DIR_1 (…_4) in traqfreq's .env "
                        f"as in jimbo-dj's, and redeploy. Nothing was read or written.")
            r = filetags.scan(con)
            st = filetags.status(con)
    finally:
        con.close()
    note = (f"Read the files' genre tags: {r['read']:,} files read, {r['unchanged']:,} unchanged"
            + (f", {r['failed']:,} couldn't be read" if r["failed"] else "") + f" ({r['files']:,} files).")
    counts = r | {"mount_sampled": m["sampled"], "mount_found": m["found"], "rows_read": st["read"],
                  "rows_failed": st["failed"]}
    run_id = own.log_run(settings.data_dir, JOB, t0, True, counts, note, reason, UNDO)
    return {"ok": True, "run_id": run_id, "counts": counts, "note": note, "undo": UNDO}


# --- the schedule until T42 ---------------------------------------------------------------------------------------
def last_scheduled(settings: Settings) -> float | None:
    for r in own.runs(settings.data_dir, limit=500, job=JOB):
        if (r["reason"] or "").startswith("Scheduled"):
            return r["started_at"]
    return None


def due(settings: Settings, now: float, since: float) -> bool:
    """Due at ``now``: jimbo-dj's next time after the last scheduled run (a missed one runs once), or after the later of
    the process start and the copy when none has run yet."""
    rec = own.record(settings.data_dir, CUTOVER)
    if rec["state"] != own.OWNED:
        return False
    last = last_scheduled(settings)
    base = last if last is not None else max(since, rec["copied_at"] or 0)
    return now >= schedule.next_after(JOB, base)


def run_due(settings: Settings, now: float, since: float) -> dict | None:
    if not due(settings, now, since):
        return None
    try:
        return run(settings, SCHEDULED.format(label=LABEL, when=schedule.describe(JOB)))
    except StepRefused as e:
        return {"ok": False, "note": str(e)}
    except Exception as e:  # noqa: BLE001 - logged, and the loop goes on
        log.exception("file_tags read")
        own.log_run(settings.data_dir, JOB, now, False, {}, f"Failed: {str(e)[:200]}",
                    SCHEDULED.format(label=LABEL, when=schedule.describe(JOB)), "Nothing to undo.")
        return {"ok": False, "note": str(e)}


def _loop(settings: Settings, interval: float) -> None:
    since = _state["started_at"]
    while True:
        try:
            run_due(settings, time.time(), since)
        except Exception:  # noqa: BLE001 - the loop must never die
            log.exception("file_tags loop")
        time.sleep(interval)


def start(settings: Settings, interval: float = CHECK_EVERY) -> bool:
    """Start the thread once (TRAQFREQ_FILE_TAGS on, the default). Nothing runs before the copy."""
    if not settings.file_tags:
        return False
    with _start_lock:
        if _state["started"]:
            return True
        _state.update(started=True, started_at=time.time())
    threading.Thread(target=_loop, args=(settings, interval), daemon=True, name="traqfreq-file-tags").start()
    return True


def state(settings: Settings) -> dict:
    """The read's time, next and last runs, what traqfreq's ``file_tags`` holds, and how the music is mounted."""
    rec = own.record(settings.data_dir, CUTOVER)
    owned = rec["state"] == own.OWNED
    now = time.time()
    base = last_scheduled(settings) or _state["started_at"] or now
    status = None
    if owned:
        con = own.connect(settings.data_dir)
        try:
            status = filetags.status(con)
        finally:
            con.close()
    return {"owned": owned, "enabled": settings.file_tags, "started": _state["started"], "env": "TRAQFREQ_FILE_TAGS",
            "label": LABEL, "when": schedule.describe(JOB), "when_env": schedule.JOBS[JOB][1], "tz": str(schedule.tz()),
            "next": schedule.next_after(JOB, max(base, now - 1)) if owned else None,
            "runs": own.runs(settings.data_dir, limit=8, job=JOB), "status": status,
            "files": tagfix.files_state(settings), "rule": RULES, "undo": UNDO}
