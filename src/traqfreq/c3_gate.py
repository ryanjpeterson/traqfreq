"""T35: the gate of P6 cut-over 3, "Analyzer" (docs/specs/t29-cutovers.md). Read-only.

A week of nightly runs into traqfreq, every track new since cut-over 1 analysed, and the Analysis numbers equal to
what jimbo-dj showed at the copy plus what's new. Five checks, each with the rows behind it:

1. **Switch-off, a week:** the ``analysis`` cut-over is owned, its switch-off check is clean (jimbo-dj's analysis,
   features, embeddings and retagged unchanged since the copy: jimbo-dj's Analyzer left on would show here), and the
   copy is at least 7 days old.
2. **Nightly runs:** each of the last 7 nights (before today, in TZ) the agent's poll looked at the night's window
   (an ``analysis_nightly`` run) and either started a run that ended well (an ``analysis_run``, reason nightly, exit
   0) or found nothing to analyse.
3. **New tracks analysed:** every live track in traqfreq that jimbo-dj's frozen copy of ``tracks`` doesn't have
   (new since cut-over 1) is out of jimbo-dj's queue (``_NEEDS_WORK`` at the current analyzer version, vendored):
   analysed, or an error the analyzer reported.
4. **The Analysis numbers:** done, errors and versions at the copy (its check) and now. Every ``analysis`` row that
   differs from jimbo-dj's frozen copy belongs to a track a logged batch of results named (``analysis_log``), and no
   row is gone: so now = at the copy plus exactly what the logged results changed.
5. **Radio, the Ask box and flow order on the P5 trees:** ``scripts/p5_gate.py`` against the deployed traqfreq and
   jimbo-dj (not checked here: it needs jimbo-dj running).

``passed`` needs every check that ran and the week.
"""
from __future__ import annotations

import datetime as dt
import json
import time
from pathlib import Path

from . import analysis, nightly, own
from .c1_gate import DAY, EXAMPLES, WEEK, _when, switch_off
from .vendor.analysis_store import _NEEDS_WORK
from .vendor.analyzer_version import ANALYZER_VERSION

CUTOVER = analysis.CUTOVER


def _done_runs(settings, copied_at: float) -> list[dict]:
    return [r for r in own.runs(settings.data_dir, 100_000) if r["started_at"] >= copied_at]


# --- 1 --------------------------------------------------------------------------------------------------------
def week(rec: dict, now: float) -> dict:
    out = switch_off(rec)
    days = (now - rec["copied_at"]) / DAY if rec.get("copied_at") else 0.0
    return {**out, "id": "week", "days": round(days, 1), "passed": out["passed"] and days >= WEEK}


# --- 2 --------------------------------------------------------------------------------------------------------
def nights(runs: list[dict], settings, now: float) -> dict:
    today = dt.datetime.fromtimestamp(now, nightly.zone(settings)).date()
    dates = [(today - dt.timedelta(days=i)).isoformat() for i in range(1, WEEK + 1)]
    looked = {r["counts"].get("window", "")[:10]: r for r in runs if r["job"] == analysis.JOB_NIGHTLY}
    ended = [r for r in runs if r["job"] == analysis.JOB_RUN and r["reason"] == "nightly"]
    rows = []
    for d in dates:
        n = looked.get(d)
        if n is None:
            rows.append({"night": d, "passed": False, "note": "the window wasn't looked at (the agent was away?)"})
            continue
        if not n["counts"].get("started"):
            rows.append({"night": d, "passed": True, "run": n["id"], "note": n["note"]})
            continue
        run = next((r for r in ended if n["started_at"] - 60 <= r["started_at"] <= n["started_at"] + DAY), None)
        rows.append({"night": d, "run": n["id"], "ended": run and run["id"], "passed": bool(run and run["ok"]),
                     "note": f"{n['note']} {run['note'] if run else 'No end reported yet.'}"})
    return {"id": "nights", "passed": all(r["passed"] for r in rows), "rows": rows}


# --- 3 --------------------------------------------------------------------------------------------------------
NEW = "t.removed_at IS NULL AND t.rating_key NOT IN (SELECT rating_key FROM main.tracks)"


def new_tracks(conn) -> dict:
    args = {"version": ANALYZER_VERSION, "retry": 0}
    new = conn.execute(f"SELECT COUNT(*) FROM tracks t WHERE {NEW}").fetchone()[0]
    waiting = [dict(r) for r in conn.execute(
        f"SELECT t.rating_key, t.artist, t.title, a.version, a.status FROM tracks t LEFT JOIN analysis a "
        f"USING (rating_key) WHERE {NEW} AND {_NEEDS_WORK} ORDER BY t.added_at DESC", args)]
    errors = conn.execute(f"SELECT COUNT(*) FROM tracks t JOIN analysis a USING (rating_key) WHERE {NEW} "
                          f"AND a.status = 'error'").fetchone()[0]
    remaining = conn.execute(f"SELECT COUNT(*) FROM tracks t LEFT JOIN analysis a USING (rating_key) "
                             f"WHERE {_NEEDS_WORK}", args).fetchone()[0]
    return {"id": "new_tracks", "passed": not waiting, "new": new, "analysed": new - len(waiting) - errors,
            "errors": errors, "waiting": len(waiting), "waiting_examples": waiting[:EXAMPLES],
            "remaining_all": remaining, "version": ANALYZER_VERSION}


# --- 4 --------------------------------------------------------------------------------------------------------
def numbers(conn, rec: dict) -> dict:
    at_copy = {k: v["traqfreq"] for k, v in ((rec.get("check") or {}).get("measures") or {}).items()}
    now = {mid: conn.execute(sql).fetchone()[0] for mid, _t, sql in own.CUTOVERS[CUTOVER].measures}
    changed = {r[0] for r in conn.execute("SELECT rating_key FROM (SELECT * FROM analysis EXCEPT "
                                          "SELECT * FROM main.analysis)")}
    gone = [r[0] for r in conn.execute("SELECT rating_key FROM main.analysis EXCEPT SELECT rating_key FROM analysis")]
    logged: set[int] = set()
    new_rows = 0
    for (tracks,) in conn.execute("SELECT tracks FROM own.analysis_log WHERE at >= ?", (rec["copied_at"],)):
        for k, _status, _version, before_version, _before in json.loads(tracks):
            if k not in logged and before_version is None:
                new_rows += 1
            logged.add(k)
    unexplained = sorted(changed - logged)
    return {"id": "numbers", "passed": not unexplained and not gone, "at_copy": at_copy, "now": now,
            "changed": len(changed), "logged_tracks": len(logged), "new_rows": new_rows,
            "unexplained": len(unexplained), "unexplained_examples": unexplained[:EXAMPLES], "gone": len(gone),
            "gone_examples": gone[:EXAMPLES]}


# --- 5 --------------------------------------------------------------------------------------------------------
def p5() -> dict:
    return {"id": "p5", "passed": None,
            "note": "Radio, the Ask box and flow order on the P5 trees: run python scripts/p5_gate.py --url "
                    "<traqfreq> --jimbodj <jimbo-dj> (it needs jimbo-dj running; not checked here)."}


def check(settings, now: float | None = None) -> dict:
    """The five checks, read-only. Raises LookupError before the copy (nothing to check yet)."""
    fz = own.frozen_gate(settings.data_dir, "c3")  # T75: frozen once jimbo-dj is retired (P8)
    if fz is not None:
        return fz
    now = now or time.time()
    st = own.status(settings.data_dir, legacy_db=settings.legacy_db)
    rec = next(c for c in st["cutovers"] if c["name"] == CUTOVER)
    if rec["state"] != own.OWNED or settings.legacy_db is None:
        raise LookupError(f"the {CUTOVER} cut-over isn't owned yet ({rec['state'].replace('_', ' ')}): nothing to gate")
    runs = _done_runs(settings, rec["copied_at"])
    conn = own.reader(Path(settings.legacy_db), settings.data_dir)
    try:
        checks = [week(rec, now), nights(runs, settings, now), new_tracks(conn), numbers(conn, rec), p5()]
    finally:
        conn.close()
    ok = all(c["passed"] is not False for c in checks)
    return {"cutover": CUTOVER, "copied_at": _when(rec["copied_at"]), "week": checks[0]["passed"], "passed": ok,
            "checks": checks, "checked_at": _when(now)}
