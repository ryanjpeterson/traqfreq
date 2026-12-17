"""T44: the gate of P6 cut-over 7, "Backups" (docs/specs/t29-cutovers.md). Read-only.

A restore of last night's backup on the laptop with the P1 to P5 gate numbers equal on it, and a week of backups in
the log. Four checks, each with the rows behind it:

1. **A week of backups:** the backup job is on, its first backup ran at least 7 days ago, and every time it was due
   in the last 7 days (up to an hour ago) has a ``backup`` run that ended well (integrity ok, counts equal to the live
   file), started from a minute before that time up to the next. Missed nights and failed runs are named.
2. **Kept as planned:** last night's backup is there (made at or after the last due time), every kept backup's
   manifest says it checked, and nothing is kept past 7 daily and 4 weekly.
3. **Last night's backup checks again:** each file's sha256 as its manifest says, ``PRAGMA integrity_check`` "ok", and
   every table's count equal to the live file's when it was taken (``backups.check``).
4. **Restored on the laptop:** a ``backup_restore`` run in the last 7 days that ended well: the newest backup, its
   restore check ok, and the P1 to P5 gate numbers equal on the restored copy and on the live traqfreq
   (``scripts/c7_gate.py`` makes the restore, compares and records it).

``passed`` needs all four. ``summary`` and ``compare`` are the gate numbers the script compares.
"""
from __future__ import annotations

import time

from . import backups, own, scheduler
from .c1_gate import DAY, EXAMPLES, WEEK, _when
from .c6_gate import EARLY, GRACE, _dues

GATES = {"P1": "/api/history/compare", "P2": "/api/library/compare", "P3": "/api/servers/compare",
         "P4": "/api/tags/compare", "P5": "/api/playlists/compare"}
# Keys that change from one asking to the next without the data changing: never compared. ``age`` is P3's snapshot
# age in seconds (``age_s``), which moves with the clock between the live and the restored asking.
VOLATILE = ("at", "time", "stamp", "seconds", "took", "elapsed", "checked", "built", "cache", "hit", "ms", "url",
            "today", "now", "key", "age")


# --- the gate numbers ---------------------------------------------------------------------------------------------
def _volatile(k: str) -> bool:
    k = k.lower()
    return any(k == v or k.endswith("_" + v) or k.startswith(v + "_") for v in VOLATILE)


def summary(answer, depth: int = 0) -> dict:
    """A gate answer's numbers: every true/false and every whole number, down to three levels (lists of checks by
    their ``id``, else their position), times and stamps left out. ``passed`` is always there when the answer has it."""
    out: dict = {}
    if isinstance(answer, dict):
        items = answer.items()
    elif isinstance(answer, list):
        items = ((str(x.get("id") if isinstance(x, dict) and x.get("id") is not None else i), x)
                 for i, x in enumerate(answer))
        out["len"] = len(answer)
    else:
        return out
    for k, v in items:
        if _volatile(str(k)):
            continue
        if isinstance(v, bool) or (isinstance(v, int) and not isinstance(v, bool)):
            out[str(k)] = v
        elif isinstance(v, (dict, list)) and depth < 2:
            sub = summary(v, depth + 1)
            for sk, sv in sub.items():
                out[f"{k}.{sk}"] = sv
    return out


def compare(live: dict | None, restored: dict | None, live_error: str | None = None,
            restored_error: str | None = None) -> dict:
    """One gate's numbers on the live traqfreq and on the restored copy: equal when both answered and every number
    is the same. The ones that differ are named."""
    if live_error or restored_error or live is None or restored is None:
        return {"equal": False, "error": live_error or restored_error or "no answer", "differ": []}
    a, b = summary(live), summary(restored)
    differ = [{"key": k, "live": a.get(k), "restored": b.get(k)} for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]
    return {"equal": not differ, "numbers": len(a), "live_passed": live.get("passed"),
            "restored_passed": restored.get("passed"), "differ": differ[:EXAMPLES], "differ_n": len(differ)}


# --- 1 --------------------------------------------------------------------------------------------------------
def week(settings, now: float, runs: list[dict]) -> dict:
    row = scheduler._rows(settings.data_dir).get("backup")
    on = scheduler.env_on(settings, "backup") and scheduler.enabled(row)
    mine = sorted((r for r in runs if r["job"] == backups.JOB), key=lambda r: r["started_at"])
    base = {"id": "week", "when": scheduler.when(settings, "backup"), "on": on, "env": "TRAQFREQ_BACKUP"}
    if not on:
        return base | {"passed": False, "note": "the backup job is off", "due": 0, "missing": [], "failed": [],
                       "off": {"env": not scheduler.env_on(settings, "backup"), "at": _when(row and row.get("set_at")),
                               "reason": row and row.get("reason")}}
    first = mine[0]["started_at"] if mine else None
    days = round((now - first) / DAY, 1) if first else 0
    dues = _dues(settings, "backup", now - WEEK * DAY, now - GRACE)
    missing, failed = [], []
    for t in dues:
        nxt = scheduler.next_after(settings, "backup", t) or (t + DAY)
        in_slot = [r for r in mine if t - EARLY <= r["started_at"] < nxt - EARLY]
        if not in_slot:
            missing.append(_when(t))
        elif not any(r["ok"] for r in in_slot):
            failed.append({"at": _when(t), "run": in_slot[-1]["id"], "note": in_slot[-1]["note"]})
    full = days >= WEEK
    return base | {"passed": bool(dues) and not missing and not failed and full, "due": len(dues),
                   "ran": len(dues) - len(missing) - len(failed), "days": days, "week": full, "first": _when(first),
                   "missing": missing[:EXAMPLES], "missing_n": len(missing), "failed": failed[:EXAMPLES]}


# --- 2 --------------------------------------------------------------------------------------------------------
def last_due(settings, now: float) -> float | None:
    """The newest time the backup was due, an hour or more ago (None when it's off)."""
    dues = _dues(settings, "backup", now - 2 * DAY, now - GRACE)
    return dues[-1] if dues else None


def kept(settings, now: float) -> dict:
    names = backups.ids(settings.data_dir)
    plan = backups.keep_plan(names)
    rows = []
    for n in names:
        m = backups.manifest(settings.data_dir, n) or {}
        rows.append({"id": n, "at": _when(m.get("at")), "ok": bool(m.get("ok")), "kept": plan.get(n)})
    due = last_due(settings, now)
    newest = backups.manifest(settings.data_dir, names[0]) if names else None
    fresh = bool(newest) and due is not None and (newest.get("at") or 0) >= due - EARLY
    bad = [r["id"] for r in rows if not r["ok"]]
    extra = [r["id"] for r in rows if not r["kept"]]
    return {"id": "kept", "passed": fresh and not bad and not extra, "rows": rows, "newest": names[0] if names else None,
            "due": _when(due), "fresh": fresh, "bad": bad, "extra": extra,
            "keep": {"daily": backups.KEEP_DAILY, "weekly": backups.KEEP_WEEKLY}}


# --- 3 --------------------------------------------------------------------------------------------------------
def checked(settings) -> dict:
    names = backups.ids(settings.data_dir)
    if not names:
        return {"id": "check", "passed": False, "note": "no backup yet", "backup": None, "files": {}}
    c = backups.check(settings.data_dir, names[0])
    return {"id": "check", "passed": c["ok"], "backup": names[0], "at": _when(c.get("at")), "files": c["files"],
            "error": c.get("error")}


# --- 4 --------------------------------------------------------------------------------------------------------
def restored(runs: list[dict], now: float) -> dict:
    mine = [r for r in runs if r["job"] == backups.RESTORE_JOB and r["started_at"] >= now - WEEK * DAY]
    good = [r for r in mine if r["ok"]]
    pick = (good or mine or [None])[0]
    if pick is None:
        return {"id": "restore", "passed": False, "restores": 0, "newest": None,
                "note": "no restore on the laptop recorded this week: run scripts/c7_gate.py"}
    c = pick["counts"]
    return {"id": "restore", "passed": bool(good), "restores": len(mine),
            "newest": {"run": pick["id"], "at": _when(pick["started_at"]), "ok": pick["ok"], "note": pick["note"],
                       "backup": c.get("backup"), "was_newest": c.get("backup") == c.get("newest"),
                       "restore_ok": bool((c.get("restore") or {}).get("ok")),
                       "gates": {k: {"equal": bool(g.get("equal")), "differ_n": g.get("differ_n", 0),
                                     "error": g.get("error")}
                                 for k, g in (c.get("gates") or {}).items() if isinstance(g, dict)}}}


def check(settings, now: float | None = None) -> dict:
    """The four checks, read-only (check 3 reads last night's backup files whole)."""
    fz = own.frozen_gate(settings.data_dir, "c7")  # T75: frozen once jimbo-dj is retired (P8)
    if fz is not None:
        return fz
    now = now or time.time()
    runs = own.runs(settings.data_dir, 100_000)
    checks = [week(settings, now, runs), kept(settings, now), checked(settings), restored(runs, now)]
    return {"passed": all(c["passed"] for c in checks), "week": bool(checks[0].get("week")), "checks": checks,
            "checked_at": _when(now), "tz": scheduler.tz(settings), "gates": GATES}
