"""T42: the gate of P6 cut-over 6, "Jobs and log" (docs/specs/t29-cutovers.md). Read-only.

A week with jimbo-dj's scheduler off, every job's runs in traqfreq's log, and none missed. Four checks, each with the
rows behind it:

1. **jimbo-dj's scheduler off, a week:** no job of jimbo-dj's ran in the last 7 days (its ``meta.schedule_last``,
   which jimbo-dj writes after every scheduled or Run now job; read-only). The newest run there is named, with its job.
2. **The jobs' cut-overs owned:** each cut-over that moved a job traqfreq runs (``plex`` for the sync, ``playlists`` for
   the six playlist jobs, ``tags`` for file_tags) is owned, so with jimbo-dj's scheduler off every job runs somewhere.
3. **None missed, a week:** for each job traqfreq runs that is switched on, its cut-over was copied at least 7 days
   ago, and every time it was due in the last 7 days (up to an hour ago) has a run that ended well in ``runs`` (started
   from a minute before that time up to the next one). Missed times and runs that didn't end well are named; a job switched
   off is named with when and why, and not counted.
4. **Every run in the log, with its reason and undo:** every ``runs`` row of the week says how to undo it (or that
   there's nothing to undo), and every one that changed something (ended well) has its reason, so the log page can
   show each automatic change with both.

``passed`` needs all four.
"""
from __future__ import annotations

import time

from . import own, scheduler
from .c1_gate import DAY, EXAMPLES, WEEK, _when

GRACE = 3600.0  # a due time counts once it's an hour old (a sync can take that long)
EARLY = 60.0  # a run may start this much before its time (the 30 s check)


# --- 1 --------------------------------------------------------------------------------------------------------
def jimbodj(js: dict, now: float) -> dict:
    if not js["read"]:
        return {"id": "jimbodj", "passed": False, "error": js["error"], "recent": [], "newest": None}
    recent = [{"job": j["id"], "label": j["label"], "at": _when(j["last_at"]), "ok": j["last_ok"], "note": j["last_note"]}
              for j in sorted(js["jobs"], key=lambda j: -(j["last_at"] or 0)) if j["last_at"] and j["last_at"] > now - WEEK * DAY]
    newest = max(js["jobs"], key=lambda j: j["last_at"] or 0)
    days = round((now - js["newest"]) / DAY, 1) if js["newest"] else None
    return {"id": "jimbodj", "passed": not recent, "recent": recent[:EXAMPLES], "days": days,
            "newest": js["newest"] and {"job": newest["id"], "label": newest["label"], "at": _when(js["newest"])},
            "env": js["env"]}


# --- 2 --------------------------------------------------------------------------------------------------------
def owned(settings) -> dict:
    rows = []
    for name in dict.fromkeys(scheduler.TAKEN[j].cutover for j in scheduler.MOVED):  # cut-over 6's (not P7's)
        rec = own.record(settings.data_dir, name)
        rows.append({"cutover": name, "state": rec["state"], "copied_at": _when(rec["copied_at"]),
                     "jobs": [j for j in scheduler.MOVED if scheduler.TAKEN[j].cutover == name],
                     "passed": rec["state"] == own.OWNED})
    return {"id": "owned", "passed": all(r["passed"] for r in rows), "rows": rows}


# --- 3 --------------------------------------------------------------------------------------------------------
def _dues(settings, job: str, start: float, end: float) -> list[float]:
    out, t = [], start
    for _ in range(24 * 8 + 2):  # hourly at most, over a week
        nxt = scheduler.next_after(settings, job, t)
        if nxt is None or nxt > end:
            break
        out.append(nxt)
        t = nxt
    return out


def missed(settings, now: float, runs: list[dict] | None = None, jobs: tuple[str, ...] | None = None) -> dict:
    """``jobs``: cut-over 6's (``scheduler.MOVED``) unless given (T48: DISCOVER's gate asks for its own four)."""
    rows_by_id = scheduler._rows(settings.data_dir)
    every = runs if runs is not None else own.runs(settings.data_dir, 100_000)
    rows = []
    for j in (jobs if jobs is not None else scheduler.MOVED):  # jimbo-dj's jobs (the backup is cut-over 7's gate)
        job = scheduler.TAKEN[j]
        row = rows_by_id.get(j)
        on = scheduler.env_on(settings, j) and scheduler.enabled(row)
        rec = own.record(settings.data_dir, job.cutover)
        base = {"job": j, "label": scheduler.label(j), "when": scheduler.when(settings, j), "on": on}
        if not on:
            rows.append(base | {"passed": None, "off": {"env": not scheduler.env_on(settings, j), "env_name": job.env,
                                                       "at": _when(row and row.get("set_at")),
                                                       "reason": row and row.get("reason")}})
            continue
        if rec["state"] != own.OWNED:
            rows.append(base | {"passed": False, "due": 0, "missing": [], "failed": [],
                                "note": f"the {job.cutover} cut-over isn't owned: the job is still jimbo-dj's"})
            continue
        start = max(now - WEEK * DAY, rec["copied_at"] or 0)
        days = round((now - (rec["copied_at"] or now)) / DAY, 1)
        dues = _dues(settings, j, start, now - GRACE)
        mine = sorted((r for r in every if r["job"] == job.logs and r["started_at"] >= start - EARLY),
                      key=lambda r: r["started_at"])
        missing, failed = [], []
        for t in dues:
            nxt = scheduler.next_after(settings, j, t) or (t + DAY)
            in_slot = [r for r in mine if t - EARLY <= r["started_at"] < nxt - EARLY]
            if not in_slot:
                missing.append(_when(t))
            elif not any(r["ok"] for r in in_slot):
                failed.append({"at": _when(t), "run": in_slot[-1]["id"], "note": in_slot[-1]["note"]})
        rows.append(base | {"due": len(dues), "ran": len(dues) - len(missing) - len(failed), "days": days,
                            "missing": missing[:EXAMPLES], "missing_n": len(missing), "failed": failed[:EXAMPLES],
                            "week": days >= WEEK, "passed": not missing and not failed and days >= WEEK})
    counted = [r for r in rows if r["passed"] is not None]
    return {"id": "runs", "passed": bool(counted) and all(r["passed"] for r in counted), "rows": rows,
            "off": [r["job"] for r in rows if r["passed"] is None]}


# --- 4 --------------------------------------------------------------------------------------------------------
def _bare(r: dict) -> list[str]:
    """What a run lacks: a run that changed something (ended well) needs its reason; every run needs its undo (or
    "nothing to undo"). A refusal for want of a reason has none to show, by its nature."""
    out = []
    if r["ok"] and (not (r.get("reason") or "").strip() or r.get("reason") == "-"):
        out.append("reason")
    if not (r.get("undo") or "").strip():
        out.append("undo")
    return out


def logged(runs: list[dict], now: float) -> dict:
    week = [r for r in runs if r["started_at"] >= now - WEEK * DAY]
    bare = [{"run": r["id"], "job": r["job"], "at": _when(r["started_at"]), "missing": _bare(r)} for r in week if _bare(r)]
    return {"id": "log", "passed": bool(week) and not bare, "runs": len(week),
            "jobs": len({r["job"] for r in week}), "bare": bare[:EXAMPLES], "bare_n": len(bare)}


def check(settings, now: float | None = None) -> dict:
    """The four checks, read-only. Works before every copy too (the owned check then says which cut-overs wait)."""
    fz = own.frozen_gate(settings.data_dir, "c6")  # T75: frozen once jimbo-dj is retired (P8)
    if fz is not None:
        return fz
    now = now or time.time()
    runs = own.runs(settings.data_dir, 100_000)
    js = scheduler.jimbodj_schedule(settings)
    checks = [jimbodj(js, now), owned(settings), missed(settings, now, runs), logged(runs, now)]
    week = bool(checks[0]["passed"]) and all(r.get("week", True) for r in checks[2]["rows"] if r["passed"] is not None)
    return {"passed": all(c["passed"] for c in checks), "week": week, "checks": checks,
            "checked_at": _when(now), "tz": scheduler.tz(settings)}
