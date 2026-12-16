"""T42, P6 cut-over 6: traqfreq's one scheduler and its ``jobs`` table (docs/specs/t29-cutovers.md, "6. Jobs and log").

jimbo-dj runs its jobs from one scheduler thread in its web process (``schedule.py``: each job on or off in
``meta.schedule``, the last run of each in ``meta.schedule_last``, ``JIMBODJ_SCHEDULER=off`` stops it). Until T42
traqfreq had three threads standing in for the jobs it had taken over (the nightly sync, cut-over 4's playlist jobs,
cut-over 5's file_tags read). This module replaces all three with one scheduler, as jimbo-dj's:

- **One thread in the one process** (one writer), started with the app; ``TRAQFREQ_SCHEDULER=off`` stops it, as
  ``JIMBODJ_SCHEDULER=off`` stops jimbo-dj's. Every 30 s it looks at each job in jimbo-dj's order and runs the due
  ones one after another. Run now and the scheduled runs share one lock, so two jobs never write at once.
- **At jimbo-dj's times:** each job's time is jimbo-dj's (its ``SCHEDULE_*`` variables and defaults, in TZ; the sync's
  is ``TRAQFREQ_NIGHTLY``, 02:00 by default, as before).
- **A missed run runs once.** Each job's last scheduled start is kept in ``jobs.last_at``; when traqfreq starts after
  a time it missed, the job runs once (not once per missed time). Before T42 the last start was read from ``runs``
  (the newest run whose reason starts "Nightly" or "Scheduled"); that is still the fallback, so the deploy neither
  repeats nor skips a run. A job that never ran starts from the later of the process start and its cut-over's copy.
- **Only once owned.** A job is due only once the cut-over that moved it is owned (``plex``, ``playlists``, ``tags``);
  before that jimbo-dj still runs it and traqfreq doesn't even try (nothing is written).
- **Each job on or off** (``jobs.enabled``; on by default, as in jimbo-dj), switched with a reason. Each switch is a
  ``runs`` row (``job_switch``) with what it was and how to switch it back. The environment can still turn a group off
  (``TRAQFREQ_NIGHTLY=off``, ``TRAQFREQ_PLAYLIST_JOBS=off``, ``TRAQFREQ_FILE_TAGS=off``); the switch can't override it.
- **Run now** runs one job at once in the background with the reason given (409 while another job is running).
- **traqfreq's own jobs** (T44): ``backup`` (traqfreq.backups) has no jimbo-dj counterpart and no cut-over to wait
  for: it is due once ``library.sqlite`` exists, at ``TRAQFREQ_BACKUP`` (01:30 by default), after jimbo-dj's jobs in
  ``ORDER``. ``MOVED`` is jimbo-dj's jobs only (cut-over 6's gate counts those).
- **What was left of jimbo-dj's list** (``releases``, ``journey``, ``stats``) was named for P7 until T45; they are
  taken over now (traqfreq.discover), due once cut-over 8 (``discover``) is owned, at jimbo-dj's times (``SCHEDULE_*``),
  ``TRAQFREQ_DISCOVER_JOBS=off`` turning the three off. ``MOVED`` stays cut-over 6's eight (its gate counts those);
  ``DISCOVER`` is the three, which DISCOVER's gate counts (T48). ``P7`` is empty: every one of jimbo-dj's jobs is
  traqfreq's.

Each run is logged by the job itself in ``runs`` (``own.log_run``), with its reason, note, counts and undo: the log
page (``log``) reads them back, newest first.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from . import backups, discover, file_tags, legacy, nightly, own, playlist_jobs, plexsync
from .playlog import StepFailed, StepRefused
from .playlist_writes import BadRequest, NotFound
from .settings import Settings
from .vendor import schedule

log = logging.getLogger(__name__)

CHECK_EVERY = 30.0
JOB_SWITCH = "job_switch"
SCHEDULED = playlist_jobs.SCHEDULED  # "Scheduled: {label} ({when})", as T39 and T41 logged them


class Busy(RuntimeError):
    """Another job is running (Run now waits for nothing: try again when it's done)."""


@dataclass(frozen=True)
class Job:
    id: str  # jimbo-dj's schedule id
    cutover: str | None  # the cut-over that moved it to traqfreq (None: traqfreq's own job, T44)
    logs: str  # the runs.job its run is logged as
    env: str  # the environment variable that can turn it off
    prefix: str = "Scheduled"  # how a scheduled run's reason starts


TAKEN: dict[str, Job] = {
    "sync": Job("sync", plexsync.CUTOVER, plexsync.JOB, "TRAQFREQ_NIGHTLY", "Nightly"),
    **{j: Job(j, playlist_jobs.pw.CUTOVER, playlist_jobs.RUN_JOB[j], "TRAQFREQ_PLAYLIST_JOBS") for j in playlist_jobs.JOBS},
    "file_tags": Job("file_tags", file_tags.CUTOVER, file_tags.JOB, "TRAQFREQ_FILE_TAGS"),
    "backup": Job("backup", None, backups.JOB, "TRAQFREQ_BACKUP"),
    # T45, cut-over 8 (P7): DISCOVER's three, logged under their own names.
    **{j: Job(j, discover.CUTOVER, j, "TRAQFREQ_DISCOVER_JOBS") for j in discover.JOBS},
    # T47: traqfreq's own DISCOVER job (no jimbo-dj counterpart), due once cut-over 8 is owned, at its own time.
    "release_tracks": Job("release_tracks", discover.CUTOVER, "release_tracks", "TRAQFREQ_RELEASE_TRACKS"),
}
# traqfreq's own jobs (no jimbo-dj counterpart), after jimbo-dj's: T47's DISCOVER job, then the backup (no cut-over).
OWN = discover.OWN_JOBS + ("backup",)
DAILY = ("sync", "backup") + discover.OWN_JOBS  # the jobs traqfreq times itself (an "HH:MM" setting each)
DISCOVER = discover.JOBS  # T45: taken over with cut-over 8; DISCOVER's gate (T48) counts them
# jimbo-dj's jobs taken over in P6, in jimbo-dj's order: cut-over 6's gate counts these.
MOVED = tuple(j for j in schedule.JOBS if j in TAKEN and j not in DISCOVER)
ORDER = tuple(j for j in schedule.JOBS if j in TAKEN) + OWN  # every job, in jimbo-dj's order, then traqfreq's own

# What's left of jimbo-dj's job list, and why each waits (T42 named releases, journey and stats here; T45 took them
# over). Kept, empty, so the API and SETUP still answer it.
P7: dict[str, str] = {}

_run_lock = threading.Lock()  # one job at a time: the scheduled runs and Run now
_state: dict = {"started": False, "started_at": None, "running": None, "thread": None}
_start_lock = threading.Lock()


# --- each job's time ------------------------------------------------------------------------------------------
def label(job: str) -> str:
    if job in discover.OWN_JOBS:
        return discover.LABEL[job]
    return backups.LABEL if job == "backup" else schedule.JOBS[job][0]


def when_env(job: str) -> str:
    return ({"sync": "TRAQFREQ_NIGHTLY", "backup": "TRAQFREQ_BACKUP", "release_tracks": "TRAQFREQ_RELEASE_TRACKS"}.get(job)
            or schedule.JOBS[job][1])


def _daily(job: str, settings: Settings) -> str | None:
    """The "HH:MM" of a job traqfreq times itself (the sync, the backup, T47's release_tracks), or None when it's off."""
    return {"sync": settings.nightly, "release_tracks": settings.release_tracks}.get(job, settings.backup)


def when(settings: Settings, job: str) -> str:
    if job in DAILY:
        at = _daily(job, settings)
        return f"Every day at {at}" if at else f"Off ({when_env(job)}=off)"
    return schedule.describe(job)


def tz(settings: Settings) -> str:
    return str(nightly.zone(settings))


def next_after(settings: Settings, job: str, after: float) -> float | None:
    if job in DAILY:
        at = _daily(job, settings)
        return nightly.next_after(at, after, nightly.zone(settings)) if at else None
    return schedule.next_after(job, after)


def env_on(settings: Settings, job: str) -> bool:
    if job == "sync":
        return bool(settings.nightly)
    if job == "file_tags":
        return bool(settings.file_tags)
    if job == "backup":
        return bool(settings.backup)
    if job in DISCOVER:
        return bool(settings.discover_jobs)
    if job in discover.OWN_JOBS:
        return bool(settings.release_tracks)
    return bool(settings.playlist_jobs)


def scheduled_reason(settings: Settings, job: str) -> str:
    if job == "sync":
        return nightly.REASON.format(at=settings.nightly)
    return SCHEDULED.format(label=label(job), when=when(settings, job) if job in DAILY else schedule.describe(job))


# --- the jobs table -------------------------------------------------------------------------------------------
def _rows(data_dir: Path) -> dict[str, dict]:
    """Every row of ``jobs`` (empty when there's no file or no table yet: reading never creates them)."""
    p = own.path(data_dir)
    if not p.is_file():
        return {}
    con = sqlite3.connect(f"file:{quote(str(p.resolve()))}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'jobs'").fetchone():
            return {}
        return {r["id"]: dict(r) for r in con.execute("SELECT * FROM jobs")}
    finally:
        con.close()


def enabled(row: dict | None) -> bool:
    return True if row is None else bool(row["enabled"])


def _owned(settings: Settings, job: str) -> dict:
    """The job's cut-over record; for traqfreq's own jobs, "owned" once library.sqlite exists (there's something to
    back up), with no copy time."""
    name = TAKEN[job].cutover
    if name is None:
        return {"name": None, "state": own.OWNED if own.path(settings.data_dir).is_file() else "not_copied",
                "copied_at": None}
    return own.record(settings.data_dir, name)


def _last_from_runs(settings: Settings, job: str) -> float | None:
    """Before T42 each thread found its last scheduled run in ``runs`` by its reason: still the fallback."""
    j = TAKEN[job]
    for r in own.runs(settings.data_dir, limit=500, job=j.logs):
        if (r["reason"] or "").startswith(j.prefix):
            return r["started_at"]
    return None


def last_at(settings: Settings, job: str, row=None) -> float | None:
    """When the job last started on schedule: ``jobs.last_at``, else the newest scheduled run in ``runs``."""
    if row is None:
        row = _rows(settings.data_dir).get(job)
    if row and row.get("last_at"):
        return row["last_at"]
    return _last_from_runs(settings, job)


def _mark(settings: Settings, job: str, at: float) -> None:
    con = own.connect(settings.data_dir)
    try:
        con.execute("INSERT INTO jobs (id, enabled, last_at) VALUES (?, 1, ?) "
                    "ON CONFLICT(id) DO UPDATE SET last_at = excluded.last_at", (job, at))
    finally:
        con.close()


_UNREAD = object()


def due(settings: Settings, job: str, now: float, since: float, row=_UNREAD) -> bool:
    """Due at ``now``: switched on (the environment and ``jobs``), its cut-over owned, and now past jimbo-dj's next time
    after its last scheduled start (a missed one runs once), or after the later of ``since`` (the process start) and
    the copy when it never ran. ``row``: the job's ``jobs`` row if already read (None: it has none)."""
    if row is _UNREAD:
        row = _rows(settings.data_dir).get(job)
    if not env_on(settings, job) or not enabled(row):
        return False
    rec = _owned(settings, job)
    if rec["state"] != own.OWNED:
        return False
    last = last_at(settings, job, row)
    base = last if last is not None else max(since, rec["copied_at"] or 0)
    nxt = next_after(settings, job, base)
    return nxt is not None and now >= nxt


# --- running one -------------------------------------------------------------------------------------------------
def _call(settings: Settings, job: str, reason: str, transport=None) -> dict:
    """Run one job with ``reason``: the job's own code, which logs its run in ``runs``. Never raises: a refusal or a
    failure comes back as ``{"ok": False, "note": …}`` (an unexpected error is logged as a failed run too)."""
    t0 = time.time()
    try:
        if job == "sync":
            out = plexsync.run_all(settings, reason, transport)
            return {"job": job, "ok": bool(out.get("ok")), "note": (out.get("sync") or {}).get("note") or "", "out": out}
        if job == "file_tags":
            out = file_tags.run(settings, reason)
        elif job == "backup":
            out = backups.run(settings, reason)
        elif job in DISCOVER or job in discover.OWN_JOBS:
            out = discover.run(settings, job, reason)
        else:
            out = playlist_jobs.run(settings, job, reason)
        return {"job": job, "ok": bool(out.get("ok")), "note": out.get("note") or "", "run_id": out.get("run_id")}
    except (StepRefused, StepFailed, BadRequest, NotFound) as e:
        return {"job": job, "ok": False, "note": str(e)}
    except Exception as e:  # noqa: BLE001 - one job failing doesn't stop the rest, or the loop
        log.exception("job %s", job)
        if own.path(settings.data_dir).is_file():
            own.log_run(settings.data_dir, TAKEN[job].logs, t0, False, {}, f"Failed: {str(e)[:200]}", reason,
                        "Nothing to undo: it stopped with an error.")
        return {"job": job, "ok": False, "note": str(e)}


def _running(job: str, reason: str, now: float) -> None:
    _state["running"] = {"job": job, "label": label(job), "since": now, "reason": reason}


def run_due(settings: Settings, now: float, since: float, transport=None) -> list[dict]:
    """Run every job due at ``now``, in jimbo-dj's order, one at a time. Each is marked (``jobs.last_at``) before it
    starts, so a job that stops the process isn't started again in a loop."""
    out = []
    rows = _rows(settings.data_dir)
    for j in ORDER:
        if not due(settings, j, now, since, rows.get(j)):
            continue
        reason = scheduled_reason(settings, j)
        with _run_lock:
            _mark(settings, j, now)
            _running(j, reason, now)
            try:
                out.append(_call(settings, j, reason, transport))
            finally:
                _state["running"] = None
    return out


def _needs_reason(reason: str | None) -> str:
    if not (reason or "").strip():
        raise StepRefused("a reason is required")
    return reason.strip()


def _job(job: str) -> Job:
    if job in P7:
        raise BadRequest(f"{job} is still jimbo-dj's (named for P7): {P7[job]}")
    if job not in TAKEN:
        raise NotFound(f"no job {job!r}: one of {', '.join(ORDER)}")
    return TAKEN[job]


def run_now(settings: Settings, job: str, reason: str, transport=None, wait: bool = False) -> dict:
    """Run one job now with ``reason`` (switched off or not; the job itself still refuses before its copy, logged).
    In the background unless ``wait``; refused (Busy) while another job runs."""
    _job(job)
    reason = _needs_reason(reason)
    if not _run_lock.acquire(blocking=False):
        r = _state["running"] or {}
        raise Busy(f"{r.get('label', 'another job')} is running (since {r.get('since')}); try again when it's done")
    now = time.time()
    _running(job, reason, now)

    def go() -> dict:
        try:
            return _call(settings, job, reason, transport)
        finally:
            _state["running"] = None
            _run_lock.release()

    if wait:
        return {"started": True, "job": job, "reason": reason, "result": go()}
    th = threading.Thread(target=go, daemon=True, name=f"traqfreq-run-{job}")
    _state["thread"] = th
    th.start()
    return {"started": True, "job": job, "reason": reason, "label": label(job), "at": now}


def set_enabled(settings: Settings, job: str, on: bool, reason: str) -> dict:
    """Switch one job on or off (``jobs.enabled``), with a reason; logged in ``runs`` (``job_switch``) with how to switch
    it back."""
    t0 = time.time()
    _job(job)
    reason = _needs_reason(reason)
    was = enabled(_rows(settings.data_dir).get(job))
    con = own.connect(settings.data_dir)
    try:
        con.execute("INSERT INTO jobs (id, enabled, set_at, reason) VALUES (?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
                    "enabled = excluded.enabled, set_at = excluded.set_at, reason = excluded.reason",
                    (job, int(bool(on)), t0, reason))
    finally:
        con.close()
    word, back = ("on", "off") if on else ("off", "on")
    note = f"{label(job)}: switched {word}" + ("" if was != bool(on) else f" (it was already {word})") + "."
    run_id = own.log_run(settings.data_dir, JOB_SWITCH, t0, True, {"job": job, "enabled": bool(on), "was": was}, note,
                         reason, f"Switch it {back} again: SETUP → Scheduled jobs, or POST /api/jobs/{job} "
                                 f"{{\"enabled\": {json.dumps(was)}, \"reason\": …}}.")
    return {"job": job, "enabled": bool(on), "was": was, "run_id": run_id, "note": note}


# --- the thread ----------------------------------------------------------------------------------------------------
def _loop(settings: Settings, transport, interval: float) -> None:
    since = _state["started_at"]
    log.info("traqfreq scheduler on (%s): %s", tz(settings), ", ".join(f"{j} {when(settings, j)}" for j in ORDER))
    while True:
        try:
            run_due(settings, time.time(), since, transport)
        except Exception:  # noqa: BLE001 - the loop must never die
            log.exception("scheduler loop")
        time.sleep(interval)


def start(settings: Settings, transport=None, interval: float = CHECK_EVERY) -> bool:
    """Start the one scheduler thread once (TRAQFREQ_SCHEDULER on, the default from the environment). Returns whether
    it's on. Nothing runs before a job's cut-over is copied."""
    if not settings.scheduler:
        return False
    with _start_lock:
        if _state["started"]:
            return True
        _state.update(started=True, started_at=time.time())
    threading.Thread(target=_loop, args=(settings, transport, interval), daemon=True, name="traqfreq-scheduler").start()
    return True


# --- what SETUP shows ----------------------------------------------------------------------------------------------
def job_state(settings: Settings, job: str, rows: dict | None = None, now: float | None = None) -> dict:
    rows = _rows(settings.data_dir) if rows is None else rows
    now = now or time.time()
    row = rows.get(job)
    rec = _owned(settings, job)
    owned = rec["state"] == own.OWNED
    last = last_at(settings, job, row)
    on = env_on(settings, job) and enabled(row)
    base = last if last is not None else max(_state["started_at"] or now, rec["copied_at"] or 0)
    newest = own.runs(settings.data_dir, limit=1, job=TAKEN[job].logs)
    return {"id": job, "label": label(job), "when": when(settings, job), "when_env": when_env(job),
            "cutover": TAKEN[job].cutover, "owned": owned, "env": TAKEN[job].env, "env_on": env_on(settings, job),
            "enabled": enabled(row), "on": on, "set_at": row and row.get("set_at"), "set_reason": row and row.get("reason"),
            "last_scheduled": last, "next": next_after(settings, job, max(base, now - 1)) if owned and on else None,
            "logs": TAKEN[job].logs, "last": newest[0] if newest else None,
            "running": bool(_state["running"] and _state["running"]["job"] == job)}


def jimbodj_schedule(settings: Settings) -> dict:
    """jimbo-dj's scheduler as its database shows it (read-only): each job on or off (``meta.schedule``) and its last
    run (``meta.schedule_last``). jimbo-dj writes ``schedule_last`` after every scheduled or Run now job, so a job of
    its own running shows here."""
    out = {"env": "JIMBODJ_SCHEDULER", "read": False, "jobs": [], "newest": None, "error": None, "retired": False}
    if own.retired(settings.data_dir) is not None:  # T75: jimbo-dj is retired, its file isn't read
        out["retired"] = True
        return out
    if settings.legacy_db is None:
        out["error"] = "TRAQFREQ_LEGACY_DB is not set"
        return out
    try:
        con = legacy.connect(settings.legacy_db)
    except legacy.LegacyDBMissing as e:
        out["error"] = f"legacy DB not found: {e}"
        return out
    try:
        meta = {r[0]: r[1] for r in con.execute("SELECT key, value FROM meta WHERE key IN ('schedule', 'schedule_last')")}
    except sqlite3.Error as e:
        out["error"] = f"{type(e).__name__}: {e}"
        return out
    finally:
        con.close()

    def load(key: str) -> dict:
        try:
            v = json.loads(meta.get(key) or "{}")
        except ValueError:
            return {}
        return v if isinstance(v, dict) else {}

    sched, last = load("schedule"), load("schedule_last")
    switch = sched.get("jobs") or {}
    for j, (lab, _env, _default, on_default) in schedule.JOBS.items():
        lr = last.get(j) if isinstance(last.get(j), dict) else None
        out["jobs"].append({"id": j, "label": lab, "enabled": bool(switch.get(j, on_default)),
                            "last_at": lr and lr.get("at"), "last_ok": lr and lr.get("ok"),
                            "last_note": lr and lr.get("note"),
                            "owner": "traqfreq" if j in TAKEN else "p7"})
    ats = [j["last_at"] for j in out["jobs"] if j["last_at"]]
    out.update(read=True, newest=max(ats) if ats else None)
    return out


def state(settings: Settings) -> dict:
    """The scheduler (on, started, the zone, what's running), each job traqfreq runs, the ones named for P7, and jimbo-dj's
    scheduler as its database shows it."""
    rows = _rows(settings.data_dir)
    now = time.time()
    return {"scheduler": {"enabled": settings.scheduler, "started": _state["started"], "env": "TRAQFREQ_SCHEDULER",
                          "tz": tz(settings), "every": CHECK_EVERY, "running": _state["running"]},
            "jobs": [job_state(settings, j, rows, now) for j in ORDER],
            "p7": [{"id": j, "label": label(j), "when": schedule.describe(j), "why": P7[j]} for j in P7],
            "jimbodj": jimbodj_schedule(settings)}


# --- the log page ----------------------------------------------------------------------------------------------------
def run_where(job: str | None = None, failed: bool = False) -> tuple[str, list]:
    """PX (TX3): the one place the log's filters become SQL (the log page and the number page): one job's runs, only
    those that didn't end well."""
    where, args = [], []
    if job:
        where.append("job = ?")
        args.append(job)
    if failed:
        where.append("ok = 0")
    return (" WHERE " + " AND ".join(where)) if where else "", args


def runs_log(settings: Settings, limit: int = 50, offset: int = 0, job: str | None = None,
             failed: bool = False) -> dict:
    """Every run in ``runs``, newest first, ``limit`` at a time from ``offset``, optionally one job's or only the ones
    that didn't end well; with each job's count. Empty when there's no file (reading creates nothing)."""
    limit = max(1, min(int(limit or 50), 500))
    offset = max(0, int(offset or 0))
    p = own.path(settings.data_dir)
    out = {"runs": [], "jobs": [], "total": 0, "offset": offset, "limit": limit, "job": job, "failed": failed}
    if not p.is_file():
        return out
    con = sqlite3.connect(f"file:{quote(str(p.resolve()))}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'runs'").fetchone():
            return out
        w, args = run_where(job, failed)
        out["total"] = con.execute(f"SELECT COUNT(*) FROM runs{w}", args).fetchone()[0]
        out["runs"] = [{**dict(r), "ok": bool(r["ok"]), "counts": json.loads(r["counts"])} for r in
                       con.execute(f"SELECT * FROM runs{w} ORDER BY id DESC LIMIT ? OFFSET ?", args + [limit, offset])]
        out["jobs"] = [{"job": r[0], "runs": r[1], "failed": r[2]} for r in
                       con.execute("SELECT job, COUNT(*), SUM(ok = 0) FROM runs GROUP BY job ORDER BY job")]
    finally:
        con.close()
    return out
