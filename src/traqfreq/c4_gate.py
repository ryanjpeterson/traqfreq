"""T39: the gate of P6 cut-over 4, "Playlists" (docs/specs/t29-cutovers.md). Read-only.

A week of mixes and Keep fresh on every server a mix is switched on for, as the switches say, nothing pushed that a switch didn't name,
every push in the log with its undo and one undone and redone, and the P5 trees still passing. Six checks, each with
the rows behind it:

1. **Switch-off, a week:** the ``playlists`` cut-over is owned, its switch-off check is clean (jimbo-dj's
   saved_playlists, mixes, cluster runs and bans unchanged since the copy, and no push of its own: a jimbo-dj playlist
   job or Push to Plex left on would show here), and the copy is at least 7 days old.
2. **The jobs, every day:** each of the last 7 days (before today, in TZ) the daily mix, On this day and Keep fresh
   ran and ended well (``runs``: ``playlist_job_<job>``); the weekly mix, the library dig and re-clustering each ran
   well within the week (a re-cluster skipped while less than 95% is analysed counts, as in jimbo-dj).
3. **On every server in use:** a server is in use when at least one mix has its switch on for it; each of the last 7
   days a job pushed to each server in use (a ``playlist_log`` push whose reason names a job), and at least one server
   is in use. A server with no mix on (Ryan's Jellyfin and Navidrome: backups of Plex, never pushed to) is shown as
   not used and not required (decided 2026-12-17). Failed job pushes are named.
4. **Only what a switch named:** every push since the copy went the way its switch said at that moment: made or
   replaced with the switch on, taken off with it off.
5. **Every push undoable, one undone and redone:** every push since the copy keeps the server's list before it (its
   undo), and at least one push was undone and the same playlist pushed to the same server again afterwards.
6. **The P5 trees:** ``scripts/p5_gate.py`` against the deployed traqfreq and jimbo-dj (not checked here: it needs
   jimbo-dj running).

``passed`` needs every check that ran and the week.
"""
from __future__ import annotations

import datetime as dt
import json
import time

from . import nightly, own, playlist_jobs, playlist_writes as pw
from .c1_gate import DAY, EXAMPLES, WEEK, _when, switch_off

CUTOVER = pw.CUTOVER
DAILY = ("daily_mix", "this_day", "refresh")
WEEKLY = ("weekly_mix", "dig_mix", "recluster")


def _day(ts: float, settings) -> str:
    return dt.datetime.fromtimestamp(ts, nightly.zone(settings)).date().isoformat()


def _dates(settings, now: float) -> list[str]:
    today = dt.datetime.fromtimestamp(now, nightly.zone(settings)).date()
    return [(today - dt.timedelta(days=i)).isoformat() for i in range(1, WEEK + 1)]


# --- 1 --------------------------------------------------------------------------------------------------------
def week(rec: dict, now: float) -> dict:
    out = switch_off(rec)
    days = (now - rec["copied_at"]) / DAY if rec.get("copied_at") else 0.0
    return {**out, "id": "week", "days": round(days, 1), "passed": out["passed"] and days >= WEEK}


# --- 2 --------------------------------------------------------------------------------------------------------
def jobs(runs: list[dict], settings, now: float) -> dict:
    dates = _dates(settings, now)
    rows = []
    for j in DAILY + WEEKLY:
        mine = [r for r in runs if r["job"] == playlist_jobs.RUN_JOB[j] and _day(r["started_at"], settings) in dates]
        ok_days = sorted({_day(r["started_at"], settings) for r in mine if r["ok"]})
        failed = [{"run": r["id"], "day": _day(r["started_at"], settings), "note": r["note"]} for r in mine if not r["ok"]]
        if j in DAILY:
            missing = [d for d in dates if d not in ok_days]
            passed = not missing
        else:
            missing = [] if ok_days else ["the week"]
            passed = bool(ok_days)
        rows.append({"job": j, "label": playlist_jobs.LABEL[j], "every": "day" if j in DAILY else "week",
                     "ok_days": ok_days, "missing": missing, "failed": failed[:EXAMPLES], "passed": passed})
    return {"id": "jobs", "passed": all(r["passed"] for r in rows), "rows": rows, "days": dates}


def _pushes(con, since: float) -> list[dict]:
    out = []
    for r in con.execute("SELECT * FROM playlist_log WHERE action = 'push' AND at >= ? ORDER BY id", (since,)):
        d = dict(r)
        d["before"], d["after"] = json.loads(d["before"] or "null") or {}, json.loads(d["after"] or "null") or {}
        out.append(d)
    return out


def _by_job(reason: str) -> bool:
    r = reason or ""
    return r.startswith("Scheduled") or any(playlist_jobs.LABEL[j] in r for j in playlist_jobs.JOBS)


# --- 3 --------------------------------------------------------------------------------------------------------
def servers(con, pushes: list[dict], runs: list[dict], settings, now: float) -> dict:
    dates = _dates(settings, now)
    rows = []
    for server in pw.SERVERS:
        on = con.execute('SELECT COUNT(*) FROM playlist_servers s JOIN saved_playlists p ON p.id = s.playlist_id '
                         "WHERE s.server = ? AND s.\"on\" = 1 AND p.kind = 'mix'", (server,)).fetchone()[0]
        mine = [p for p in pushes if p["server"] == server and _by_job(p["reason"])]
        days = sorted({_day(p["at"], settings) for p in mine} & set(dates))
        failed = [{"run": r["id"], "day": _day(r["started_at"], settings), "why": f["why"], "title": f["title"]}
                  for r in runs if r["job"] in playlist_jobs.RUN_JOB.values()
                  for f in (r["counts"].get("push_failures") or []) if f["server"] == server]
        missing = [d for d in dates if d not in days]
        used = on > 0
        rows.append({"server": server, "mixes_on": on, "used": used, "job_pushes": len(mine), "days": days,
                     "missing": missing if used else [], "failed": failed[:EXAMPLES], "passed": not used or not missing})
    return {"id": "servers", "passed": any(r["used"] for r in rows) and all(r["passed"] for r in rows), "rows": rows}


# --- 4 --------------------------------------------------------------------------------------------------------
def switches(pushes: list[dict]) -> dict:
    wrong = []
    for p in pushes:
        sw = (p["before"].get("switch") or {})
        on = bool(sw.get("on"))
        made = p["after"].get("action") in ("created", "updated")
        if made != on:
            wrong.append({"log_id": p["id"], "playlist_id": p["playlist_id"], "server": p["server"],
                          "action": p["after"].get("action"), "switch_on": on, "reason": p["reason"]})
    return {"id": "switches", "passed": not wrong, "pushes": len(pushes), "wrong": len(wrong),
            "wrong_examples": wrong[:EXAMPLES]}


# --- 5 --------------------------------------------------------------------------------------------------------
def undo(pushes: list[dict]) -> dict:
    no_undo = [p["id"] for p in pushes if "items" not in p["before"] or "exists" not in p["before"]]
    redone = []
    for p in pushes:
        if p["undone_by"] is None:
            continue
        again = next((q for q in pushes if q["id"] > p["undone_by"] and q["playlist_id"] == p["playlist_id"]
                      and q["server"] == p["server"]), None)
        if again:
            redone.append({"pushed": p["id"], "undone": p["undone_by"], "pushed_again": again["id"],
                           "server": p["server"], "playlist_id": p["playlist_id"]})
    undone = sum(1 for p in pushes if p["undone_by"] is not None)
    return {"id": "undo", "passed": not no_undo and bool(redone), "pushes": len(pushes), "without_undo": len(no_undo),
            "without_undo_examples": no_undo[:EXAMPLES], "undone": undone, "redone": len(redone),
            "redone_examples": redone[:EXAMPLES]}


# --- 6 --------------------------------------------------------------------------------------------------------
def p5() -> dict:
    return {"id": "p5", "passed": None,
            "note": "The P5 gate on traqfreq's copy: run python scripts/p5_gate.py --url <traqfreq> --jimbodj <jimbo-dj> "
                    "(it needs jimbo-dj running; not checked here)."}


def check(settings, now: float | None = None) -> dict:
    """The six checks, read-only. Raises LookupError before the copy (nothing to check yet)."""
    fz = own.frozen_gate(settings.data_dir, "c4")  # T75: frozen once jimbo-dj is retired (P8)
    if fz is not None:
        return fz
    now = now or time.time()
    st = own.status(settings.data_dir, legacy_db=settings.legacy_db)
    rec = next(c for c in st["cutovers"] if c["name"] == CUTOVER)
    if rec["state"] != own.OWNED or settings.legacy_db is None:
        raise LookupError(f"the {CUTOVER} cut-over isn't owned yet ({rec['state'].replace('_', ' ')}): nothing to gate")
    runs = [r for r in own.runs(settings.data_dir, 100_000) if r["started_at"] >= rec["copied_at"]]
    con = own.connect(settings.data_dir)
    try:
        pushes = _pushes(con, rec["copied_at"])
        checks = [week(rec, now), jobs(runs, settings, now), servers(con, pushes, runs, settings, now),
                  switches(pushes), undo(pushes), p5()]
    finally:
        con.close()
    ok = all(c["passed"] is not False for c in checks)
    return {"cutover": CUTOVER, "copied_at": _when(rec["copied_at"]), "week": checks[0]["passed"], "passed": ok,
            "checks": checks, "checked_at": _when(now)}
