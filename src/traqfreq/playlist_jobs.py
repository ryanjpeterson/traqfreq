"""T39, P6 cut-over 4: the six playlist jobs on traqfreq's copy (docs/specs/t29-cutovers.md, "4. Playlists",
"Built in T39"): the daily, weekly and dig mixes, On this day, Keep fresh (``refresh``) and re-clustering
(``recluster``).

- **jimbo-dj's code, unchanged.** Each job is jimbo-dj's (``routes/work.py``'s ``_build_mix``, ``_this_day_playlist``,
  ``_scheduled_refresh``, ``_scheduled_recluster`` and ``_store_clusters``, read at 1d8a7cb) on the vendored
  ``mixes.build``, ``make.build``, ``refresh.rebuild`` and ``clusters.run``/``playlist``, and saves through
  jimbo-dj's ``store.save``. Only the push differs: jimbo-dj wrote Plex straight away (``store.sync``); here each saved
  playlist goes through ``playlist_push`` (a preview, then the push with that preview's digest and a reason naming the
  job) to each server whose switch is on, from ``playlist_push.due``. Nothing is pushed that a switch didn't name.
- **Only once owned.** Every job refuses (409, logged in ``runs``) until the ``playlists`` cut-over is owned; the
  scheduler doesn't even try before then.
- **One connection that reads everything and writes only traqfreq's copy** (``_job_con``): library.sqlite as ``main``
  (the owned tables, written), jimbo-dj's file attached read-only (``legacy.attach``, ``mode=ro``) with a TEMP VIEW for
  each table traqfreq doesn't own yet (the analyzer's, before cut-over 3, say). A write to a jimbo-dj table fails.
- **Logged with an undo.** Each save, switch change and push is a ``playlist_log`` row (undone one by one like any
  other), and each job is a ``runs`` row naming them; ``undo_run`` undoes them newest first, takes the mix rows the job
  added out again, puts the current cluster run back and Keep fresh's period marks.
- **Clusters that go gone** (jimbo-dj's ``_store_clusters``): marked stale by jimbo-dj's ``store.mark_stale``, then
  each switch that is on is turned off (logged) and the push takes them off that server, through the same preview and
  push. A playlist traqfreq didn't make is never deleted: jimbo-dj's last step (deleting cluster playlists in Plex that
  the store doesn't know) is left out.
- **When they run** until cut-over 6's scheduler (T42): a thread beside the nightly one, at jimbo-dj's own times
  (``vendor/schedule.py``: its SCHEDULE_* variables and defaults, in TZ); a run missed while traqfreq was down runs once.
  TRAQFREQ_PLAYLIST_JOBS=off turns the thread off. ``traqfreq-cutover job <name> --reason …`` runs one now.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import sqlite3
import threading
import time
from urllib.parse import quote

from . import junction, legacy, own, playlist_push, playlist_writes as pw
from .playlog import StepFailed, StepRefused
from .settings import Settings
from .vendor import bans, clusters, config, db, discover, jimbodj_vectors, live, make, mixes, playlists, refresh, schedule, store
from .vendor import history as vh

log = logging.getLogger(__name__)

JOBS = ("daily_mix", "weekly_mix", "dig_mix", "this_day", "refresh", "recluster")
MIX_KIND = {"daily_mix": "daily", "weekly_mix": "weekly", "dig_mix": "dig"}
RUN_JOB = {j: f"playlist_job_{j}" for j in JOBS}
JOB_UNDO = "playlist_job_undo"
LABEL = {j: schedule.JOBS[j][0] for j in JOBS}
SCHEDULED = "Scheduled: {label} ({when})"
CHECK_EVERY = 30.0
RECLUSTER_MIN_PCT = 95  # jimbo-dj's _scheduled_recluster: wait until 95% of the library is analysed
CLUSTER_TRACKS = 100  # _store_clusters' n
CLUSTER_SIZE = 80  # _scheduled_recluster's min_cluster_size

_lock = threading.Lock()
_state = {"started": False, "started_at": None}


class BadRequest(pw.BadRequest):
    pass


# --- the job connection ---------------------------------------------------------------------------------------

def _tables(con: sqlite3.Connection, schema: str) -> set[str]:
    return {r[0] for r in con.execute(f"SELECT name FROM {schema}.sqlite_master WHERE type IN ('table', 'view') "
                                      "AND name NOT LIKE 'sqlite_%'")}


def _job_con(settings: Settings, job: str, t0: float, reason: str) -> sqlite3.Connection:
    """library.sqlite to write (only once playlists is owned: pw._writer refuses and logs it), with jimbo-dj's file
    read-only behind it for every table traqfreq doesn't own yet."""
    pw._writer(settings, job, t0, reason).close()
    if settings.legacy_db is None:
        raise StepRefused("TRAQFREQ_LEGACY_DB is not set")
    p = own.path(settings.data_dir)
    con = sqlite3.connect(f"file:{quote(str(p.resolve()))}", uri=True, timeout=60, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("PRAGMA mmap_size=0")
    legacy.attach(con, settings.legacy_db, "jd")
    have = _tables(con, "main")
    for name in sorted(_tables(con, "jd") - have):
        try:
            con.execute(f'CREATE TEMP VIEW "{name}" AS SELECT * FROM jd."{name}"')
        except sqlite3.Error:  # a virtual table whose module isn't here: nothing in the jobs reads it
            continue
    return con


def _ensure(con: sqlite3.Connection, table: str, schema: str) -> None:
    """jimbo-dj's ensure_schema for a table the copy didn't bring (jimbo-dj never made it): made in main, never as a
    view. vendor/mixes.py's and clusters.py's ensure_schema stay the read-only stand-ins."""
    if table not in _tables(con, "main"):
        con.execute(f'DROP VIEW IF EXISTS temp."{table}"')
        con.executescript(schema)


def _bans(con: sqlite3.Connection):
    """Never in mixes (jimbo-dj's bans.get) or None, as jimbo-dj's jobs pass it (``bans.get(con) or None``)."""
    if "bans" not in _tables(con, "main") | _tables(con, "temp"):
        return None
    return bans.get(con) or None


# --- saving, logged ---------------------------------------------------------------------------------------------

class _Job:
    """One job's writes: each save logged in playlist_log (before and after), the playlists to push afterwards."""

    def __init__(self, settings: Settings, con: sqlite3.Connection, job: str, reason: str):
        self.settings, self.con, self.job, self.reason = settings, con, job, reason
        self.s = config.from_traqfreq(settings)
        self.pids: list[int] = []
        self.counts: dict = {}
        self.extra: dict = {}

    def saved(self, pid: int, before: dict | None) -> None:
        with self.con:
            pw._log(self.con, pid, "save", self.reason, before, pw._row(self.con, pid))
        if pid not in self.pids:
            self.pids.append(pid)

    def save(self, kind: str, title: str, keys: list[int], summary: str, source: dict, in_plex: bool | None = None,
             default_in_plex: bool = False) -> int:
        """jimbo-dj's store.save, logged. A new mix that jimbo-dj starts in Plex (daily, weekly, dig) gets traqfreq's
        Plex switch on with it, so the two stay in step (T37); Jellyfin's and Navidrome's start off."""
        full = playlists.full_title(self.s, title)
        old = self.con.execute("SELECT id FROM saved_playlists WHERE title = ?", (full,)).fetchone()
        before = pw._row(self.con, old["id"]) if old else None
        row = store.save(self.con, self.s, kind, title, keys, summary, source, in_plex=in_plex,
                         default_in_plex=default_in_plex)
        self.saved(row["id"], before)
        if row["in_plex"] and not pw._is_on(self.con, row["id"], "plex"):
            pw._set(self.con, row["id"], "plex", True, f"{self.reason} (jimbo-dj starts this mix in Plex)")
        return row["id"]


def _index(con):
    return jimbodj_vectors.get(con, max_age=0)


def _today(con, today: dt.date | None) -> dt.date:
    return today or dt.datetime.now(vh.listen_tz(con)).date()


# --- the jobs (jimbo-dj's routes/work.py, each on traqfreq's copy) ----------------------------------------------

def _mix(j: _Job, today: dt.date | None) -> str:
    """_build_mix: build, keep in ``mixes`` (the last 30 of a kind), save as "🎧 Daily mix" (starts in Plex)."""
    kind = MIX_KIND[j.job]
    con = j.con
    m = mixes.build(_index(con), kind, today=today, hist=vh.track_stats(con),
                    taste=discover.recent_keys(con) if kind == "dig" else None, exclude=_bans(con))
    if not m["tracks"]:  # jimbo-dj's store.save would refuse ("no tracks"): nothing kept, nothing saved
        j.counts.update(tracks=0, period=m["period"])
        return "no track fits it now: nothing saved"
    _ensure(con, "mixes", mixes.SCHEMA)
    mid = mixes.save(con, m)
    j.extra["mix_ids"] = [mid]
    j.save("mix", m["title"], [t["rating_key"] for t in m["tracks"]], m["summary"],
           {"mix": m["kind"], "period": m["period"]}, default_in_plex=m["kind"] in ("daily", "weekly", "dig"))
    j.counts.update(tracks=len(m["tracks"]), period=m["period"])
    if kind == "dig":
        return f"{len(m['tracks'])} tracks you've never played"
    return (f"{len(m['tracks'])} tracks ({m['counts']['favourite']} favourites, {m['counts']['overlooked']} overlooked, "
            f"{m['counts']['new']} new, {m['counts']['rediscover']} old loves)")


def _this_day(j: _Job, today: dt.date | None) -> str:
    """_this_day_playlist: today across the years (make.build for an ``on`` spec), saved as "🎧 On this day"."""
    con = j.con
    d = _today(con, today)
    spec = {"type": "on", "month": d.month, "day": d.day}
    try:
        keys = make.build(con, _index(con), spec, exclude=_bans(con))
    except make.Unmakeable:
        j.counts["tracks"] = 0
        return "nothing from your library was played on this date: nothing saved"
    j.save("mix", "On this day", keys, make.summary(con, spec, len(keys)), {"mix": "this_day", "month": d.month,
                                                                            "day": d.day})
    j.counts["tracks"] = len(keys)
    return f"{len(keys)} tracks for {d.day} {d.strftime('%B')}"


def _refresh(j: _Job, today: dt.date | None) -> str:
    """_scheduled_refresh: every kept-fresh playlist that is due (daily ones each day, weekly ones each week) made again
    from what made it (refresh.rebuild). One failing doesn't stop the rest; each is named."""
    con = j.con
    d = _today(con, today)
    ids = refresh.due(con, d)
    if not ids:
        j.counts.update(due=0, refreshed=0, failed=0)
        return "nothing due"
    idx = _index(con)
    done, failed, marks = 0, [], {}
    for pid in ids:
        before = pw._row(con, pid)
        marks[str(pid)] = con.execute("SELECT refreshed FROM saved_playlists WHERE id = ?", (pid,)).fetchone()[0]
        try:
            refresh.rebuild(con, idx, pid, d, exclude=_bans(con))
        except (refresh.Unsupported, make.Unmakeable, KeyError, ValueError, ImportError, AttributeError) as e:
            why = str(e) if isinstance(e, (refresh.Unsupported, make.Unmakeable, KeyError, ValueError)) else \
                "traqfreq can't remake this kind yet (jimbo-dj's Radio, journey and New releases come later)"
            failed.append({"playlist_id": pid, "title": before and before["title"], "why": why[:200]})
            marks.pop(str(pid))
            continue
        j.saved(pid, before)
        done += 1
    j.extra["refreshed_before"] = marks
    j.counts.update(due=len(ids), refreshed=done, failed=len(failed))
    if failed:
        j.extra["refresh_failures"] = failed
    return f"{done} refreshed" + (f", {len(failed)} failed ({failed[0]['title']}: {failed[0]['why']})" if failed else "")


def _recluster(j: _Job, today: dt.date | None, force: bool = False) -> str:  # noqa: ARG001
    """_scheduled_recluster and _store_clusters: wait for 95% analysed, group the library again (names kept), save
    every cluster's playlist (switches kept), mark the gone ones stale and turn their switches off (the push takes them
    off). A grouping that collapses keeps the current clusters, as in jimbo-dj."""
    con = j.con
    prog = live.progress(con)
    if prog["pct"] < RECLUSTER_MIN_PCT and not force:
        j.counts.update(skipped=1, analysed_pct=round(prog["pct"], 1))
        return f"skipped: only {prog['pct']:.0f}% of the library is analysed (waiting for {RECLUSTER_MIN_PCT}%)"
    for t in ("cluster_runs", "clusters", "cluster_members"):
        _ensure(con, t, clusters.SCHEMA)
    idx = _index(con)
    before_run = clusters.current_run_id(con)
    try:
        r = clusters.run(con, idx, min_cluster_size=CLUSTER_SIZE)
    except clusters.RunRejected as e:
        raise StepFailed(f"Kept the current clusters: {e}") from None
    except ImportError as e:
        raise StepFailed(f"re-clustering needs umap-learn and scikit-learn (traqfreq's cluster extra, in the image): "
                         f"{e}") from None
    j.extra["cluster_run"] = {"before": before_run, "after": r["run_id"]}
    rid = clusters.current_run_id(con)
    titles = set()
    for c in clusters.list_clusters(con)["clusters"]:
        pl = clusters.playlist(con, idx, c["id"], n=CLUSTER_TRACKS)
        st = c["stats"]
        summary = (f"Sounds like: {', '.join(st['genres'][:3])}. Moods: {', '.join(st['moods'][:3])}. "
                   f"~{st['bpm']} BPM. Made by jimbo-dj.")  # _store_clusters' summary, as jimbo-dj writes it
        pid = j.save("cluster", pl["title"], [t["rating_key"] for t in pl["tracks"]], summary,
                     {"cluster_id": c["id"], "run_id": rid})
        titles.add(pw._row(con, pid)["title"])
    befores = {r["id"]: pw._row(con, r["id"]) for r in
               con.execute("SELECT id FROM saved_playlists WHERE kind = 'cluster' AND stale = 0")}
    gone = store.mark_stale(con, "cluster", titles)
    off = 0
    for g in gone:
        j.saved(g["id"], befores[g["id"]])
        for server in pw.SERVERS:
            if pw._is_on(con, g["id"], server):
                pw._set(con, g["id"], server, False, f"{j.reason} (the cluster {g['title']} is gone)")
                off += 1
    j.counts.update(clusters=r["clusters"], tracks=r["tracks"], unclustered=r["unclustered"], saved=len(titles),
                    gone=len(gone), switched_off=off)
    return (f"{r['clusters']} clusters from {r['tracks']:,} tracks ({r['unclustered']:,} fit nowhere) in {r['seconds']} s; "
            f"{len(titles)} saved, {len(gone)} gone ({off} switches off)")


FUNCS = {"daily_mix": _mix, "weekly_mix": _mix, "dig_mix": _mix, "this_day": _this_day, "refresh": _refresh,
         "recluster": _recluster}


# --- pushing what the job saved -------------------------------------------------------------------------------

def push_reason(job: str, reason: str) -> str:
    return reason if job in reason or LABEL[job] in reason else f"{LABEL[job]} job: {reason}"


def push_saved(settings: Settings, pids: list[int], reason: str) -> dict:
    """Each of these playlists to each server ``playlist_push.due`` names (a switch on and a push waiting, or a switch
    off with the playlist still on the server): preview, then push with that preview's digest. A server that isn't set
    up, can't be read or refuses is named, and the rest go on."""
    pushed, failed, skipped = [], [], []
    if not pids:
        return {"pushed": pushed, "failed": failed, "skipped": skipped}
    rows = [r for r in playlist_push.due(settings)["rows"] if r["playlist_id"] in pids]
    # The job just saved these, so every switch that is on waits for a push, even when the save fell in the same
    # second as the last push (due compares updated_at, whole seconds, with pushed_at).
    con = own.connect(settings.data_dir)
    try:
        slugs = store.slugs(con)
        have = {(r["playlist_id"], r["server"]) for r in rows}
        for r in con.execute('SELECT s.playlist_id, s.server, p.title FROM playlist_servers s JOIN saved_playlists p '
                             'ON p.id = s.playlist_id WHERE s."on" = 1 AND s.playlist_id IN '
                             "(SELECT value FROM json_each(?)) ORDER BY p.title, s.server", (json.dumps(pids),)):
            if (r["playlist_id"], r["server"]) not in have:
                rows.append({"playlist_id": r["playlist_id"], "server": r["server"], "title": r["title"],
                             "slug": slugs.get(r["playlist_id"])})
    finally:
        con.close()
    for r in sorted(rows, key=lambda r: (pids.index(r["playlist_id"]), pw.SERVERS.index(r["server"]))):
        ref, server = r["slug"] or str(r["playlist_id"]), r["server"]
        what = {"playlist_id": r["playlist_id"], "title": r["title"], "server": server}
        need = playlist_push.set_up(settings, server)
        if need:
            skipped.append(what | {"why": f"not set up: {', '.join(need)}"})
            continue
        try:
            p = playlist_push.preview(settings, ref, server)
            if p["read_error"] or not p["digest"]:
                failed.append(what | {"why": p["read_error"] or "no preview"})
                continue
            if p["action"] == "none":
                continue
            out = playlist_push.push(settings, ref, server, reason, p["digest"])
            pushed.append(what | {"action": out["action"], "log_id": out["log_id"], "sent": out["sent"],
                                  "missing": out["missing"]})
        except (StepRefused, StepFailed, pw.BadRequest, pw.NotFound) as e:
            failed.append(what | {"why": str(e)[:300]})
    return {"pushed": pushed, "failed": failed, "skipped": skipped}


# --- one run ------------------------------------------------------------------------------------------------------

def _max_log(settings: Settings) -> int:
    con = own.connect(settings.data_dir)
    try:
        return con.execute("SELECT COALESCE(MAX(id), 0) FROM playlist_log").fetchone()[0]
    finally:
        con.close()


def _log_ids(settings: Settings, after: int) -> list[int]:
    con = own.connect(settings.data_dir)
    try:
        return [r[0] for r in con.execute("SELECT id FROM playlist_log WHERE id > ? ORDER BY id", (after,))]
    finally:
        con.close()


def _undo_text(run_id: int) -> str:
    return (f"POST /api/playlists/jobs/runs/{run_id}/undo with a reason, or traqfreq-cutover job-undo {run_id} "
            f"--reason …: its saves, switches and pushes undone newest first (each is in the playlist log too).")


def run(settings: Settings, job: str, reason: str, today: dt.date | None = None, force: bool = False) -> dict:
    """Run one job now: build and save on traqfreq's copy, then push what it saved as its switches say. A ``runs`` row
    (``playlist_job_<job>``) names every playlist log entry it made and how to undo them."""
    t0 = time.time()
    if job not in JOBS:
        raise BadRequest(f"a job is one of {', '.join(JOBS)}")
    pw._needs_reason(reason)
    reason = reason.strip()
    with _lock:
        first = _max_log(settings) if own.path(settings.data_dir).is_file() else 0
        con = _job_con(settings, RUN_JOB[job], t0, reason)
        j = _Job(settings, con, job, reason)
        try:
            with junction._Run(con, settings.tz):
                note = (FUNCS[job](j, today, force) if job == "recluster" else FUNCS[job](j, today))
        except (StepFailed, LookupError, ValueError, sqlite3.Error) as e:
            ids = _log_ids(settings, first)
            msg = str(e)[:300]
            run_id = own.log_run(settings.data_dir, RUN_JOB[job], t0, False, j.counts | {"log_ids": ids} | j.extra,
                                 f"{LABEL[job]}: {msg}", reason,
                                 _undo_text(0) if ids else "Nothing was saved: nothing to undo.")
            if ids:
                _set_undo(settings, run_id)
            raise StepFailed(f"{LABEL[job]}: {msg}") from None
        finally:
            con.close()
        pushes = push_saved(settings, j.pids, push_reason(job, reason))
        if j.extra.get("mix_ids"):
            w = db.connect(own.path(settings.data_dir))
            try:
                mixes.mark_pushed(w, j.extra["mix_ids"][0], {"pushed": [p["server"] for p in pushes["pushed"]],
                                                             "failed": [p["server"] for p in pushes["failed"]]})
            finally:
                w.close()
        ids = _log_ids(settings, first)
        counts = j.counts | {"saved": len(j.pids), "pushed": len(pushes["pushed"]), "push_failed": len(pushes["failed"]),
                             "not_set_up": len(pushes["skipped"]), "log_ids": ids,
                             "push_failures": pushes["failed"][:20]} | j.extra
        push_note = (f" Pushed {len(pushes['pushed'])}" + (f", {len(pushes['failed'])} failed" if pushes["failed"] else "")
                     + (f", {len(pushes['skipped'])} waiting for a server's settings" if pushes["skipped"] else "") + "."
                     if j.pids else "")
        ok = not pushes["failed"] and not (job == "refresh" and j.counts.get("failed"))
        run_id = own.log_run(settings.data_dir, RUN_JOB[job], t0, ok, counts, f"{LABEL[job]}: {note}.{push_note}",
                             reason, _undo_text(0) if ids else "Nothing changed: nothing to undo.")
        if ids:
            _set_undo(settings, run_id)
    return {"job": job, "run_id": run_id, "ok": ok, "note": note, "saved": j.pids, "log_ids": ids, **pushes,
            "counts": counts}


def _set_undo(settings: Settings, run_id: int) -> None:
    con = own.connect(settings.data_dir)
    try:
        con.execute("UPDATE runs SET undo = ? WHERE id = ?", (_undo_text(run_id), run_id))
    finally:
        con.close()


# --- undoing a run ------------------------------------------------------------------------------------------------

def _run_row(settings: Settings, run_id: int) -> dict:
    con = own.connect(settings.data_dir)
    try:
        r = con.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        undone = con.execute("SELECT id FROM runs WHERE job = ? AND ok = 1 AND json_extract(counts, '$.undid') = ?",
                             (JOB_UNDO, run_id)).fetchone()
    finally:
        con.close()
    if r is None or r["job"] not in RUN_JOB.values():
        raise pw.NotFound(f"no playlist job run {run_id}")
    return dict(r) | {"counts": json.loads(r["counts"]), "undone_by": undone and undone["id"]}


def undo_run(settings: Settings, run_id: int, reason: str) -> dict:
    """Undo one job run: its playlist log entries newest first (pushes put back on each server, switches back, saves
    back, a new playlist taken out), the mix rows it added taken out, the cluster run before it made current again and
    Keep fresh's period marks put back. Stops at the first entry that can't be undone (a newer change stands): what was
    undone stays undone, and the answer says which."""
    t0 = time.time()
    pw._needs_reason(reason)
    reason = reason.strip()
    r = _run_row(settings, run_id)
    if r["undone_by"]:
        raise StepRefused(f"already undone (run {r['undone_by']})")
    pw._writer(settings, JOB_UNDO, t0, reason).close()
    c = r["counts"]
    done, skipped = [], []
    with _lock:
        con = own.connect(settings.data_dir)
        try:
            standing = {e["id"]: e["undone_by"] for e in con.execute(
                "SELECT id, undone_by, action FROM playlist_log WHERE id IN (SELECT value FROM json_each(?))",
                (json.dumps(c.get("log_ids") or []),))}
        finally:
            con.close()
        for log_id in sorted(c.get("log_ids") or [], reverse=True):
            if log_id not in standing or standing[log_id] is not None:
                skipped.append(log_id)
                continue
            con = own.connect(settings.data_dir)
            try:
                action = con.execute("SELECT action FROM playlist_log WHERE id = ?", (log_id,)).fetchone()[0]
            finally:
                con.close()
            if action == "undo":
                skipped.append(log_id)
                continue
            try:
                pw.undo(settings, log_id, reason)
            except (StepRefused, StepFailed) as e:
                own.log_run(settings.data_dir, JOB_UNDO, t0, False, {"undid": run_id, "undone": done, "stuck": log_id},
                            f"Undo of run {run_id} stopped at playlist log entry {log_id}: {e}", reason,
                            "Undo the newer change first, then undo this run again.")
                raise StepRefused(f"undone {len(done)} of the run's changes; stopped at playlist log entry {log_id}: "
                                  f"{e}") from None
            done.append(log_id)
        w = db.connect(own.path(settings.data_dir))
        try:
            with w:
                for mid in c.get("mix_ids") or []:
                    w.execute("DELETE FROM mixes WHERE id = ?", (mid,))
                for pid, mark in (c.get("refreshed_before") or {}).items():
                    w.execute("UPDATE saved_playlists SET refreshed = ? WHERE id = ?", (mark, int(pid)))
                cr = c.get("cluster_run") or {}
                back = cr.get("before")
                if cr and back is not None and w.execute("SELECT 1 FROM cluster_runs WHERE id = ?", (back,)).fetchone():
                    clusters.use_run(w, back)
        finally:
            w.close()
    own.log_run(settings.data_dir, JOB_UNDO, t0, True, {"undid": run_id, "undone": done, "skipped": skipped},
                f"Undid run {run_id} ({r['job'].removeprefix('playlist_job_')}): {len(done)} changes undone.", reason,
                "Run the job again.")
    return {"undid": run_id, "undone": done, "skipped": skipped}


# --- when they run (until cut-over 6's scheduler) -------------------------------------------------------------------

def last_scheduled(settings: Settings, job: str) -> float | None:
    for r in own.runs(settings.data_dir, limit=500, job=RUN_JOB[job]):
        if (r["reason"] or "").startswith("Scheduled"):
            return r["started_at"]
    return None


def due_jobs(settings: Settings, now: float, since: float) -> list[str]:
    """The jobs due at ``now``: jimbo-dj's next time after the last scheduled run (a missed one runs once), or after the
    later of the process start and the copy when none has run yet (so the copy doesn't set them all off at once)."""
    if not pw.is_owned(settings):
        return []
    copied = own.record(settings.data_dir, pw.CUTOVER)["copied_at"] or 0
    out = []
    for j in JOBS:
        last = last_scheduled(settings, j)
        base = last if last is not None else max(since, copied)
        if now >= schedule.next_after(j, base):
            out.append(j)
    return out


def run_due(settings: Settings, now: float, since: float) -> list[dict]:
    out = []
    for j in due_jobs(settings, now, since):
        try:
            out.append(run(settings, j, SCHEDULED.format(label=LABEL[j], when=schedule.describe(j))))
        except (StepRefused, StepFailed, pw.BadRequest) as e:
            out.append({"job": j, "ok": False, "note": str(e)})
        except Exception as e:  # noqa: BLE001 - one job failing doesn't stop the rest, or the loop
            log.exception("playlist job %s", j)
            out.append({"job": j, "ok": False, "note": str(e)})
    return out


def _loop(settings: Settings, interval: float) -> None:
    since = _state["started_at"]
    while True:
        try:
            run_due(settings, time.time(), since)
        except Exception:  # noqa: BLE001 - the loop must never die
            log.exception("playlist jobs loop")
        time.sleep(interval)


def start(settings: Settings, interval: float = CHECK_EVERY) -> bool:
    """Start the jobs thread once (TRAQFREQ_PLAYLIST_JOBS on, the default). Nothing runs before the copy."""
    if not settings.playlist_jobs:
        return False
    with _lock:
        if _state["started"]:
            return True
        _state.update(started=True, started_at=time.time())
    threading.Thread(target=_loop, args=(settings, interval), daemon=True, name="traqfreq-playlist-jobs").start()
    return True


def state(settings: Settings) -> dict:
    """Each job: jimbo-dj's label and time, the next run, the last run (scheduled or not)."""
    owned = pw.is_owned(settings)
    now = time.time()
    rows = []
    for j in JOBS:
        last = own.runs(settings.data_dir, limit=1, job=RUN_JOB[j])
        base = last_scheduled(settings, j) or _state["started_at"] or now
        rows.append({"id": j, "label": LABEL[j], "when": schedule.describe(j), "env": schedule.JOBS[j][1],
                     "next": schedule.next_after(j, max(base, now - 1)) if owned else None,
                     "last": last[0] if last else None})
    return {"owned": owned, "enabled": settings.playlist_jobs, "started": _state["started"], "tz": str(schedule.tz()),
            "env": "TRAQFREQ_PLAYLIST_JOBS", "jobs": rows}
