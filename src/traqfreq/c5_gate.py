"""T41: the gate of P6 cut-over 5, "Fix in Plex" (docs/specs/t29-cutovers.md). Read-only.

One live batch previewed, applied and undone with Plex the same afterwards, the P4 gate still passing, and a week of
``file_tags`` reads with nothing new on jimbo-dj's side. Four checks, each with the rows behind it:

1. **Switch-off, a week:** the ``tags`` cut-over is owned, its switch-off check is clean (jimbo-dj's ``tag_edits``,
   ``tag_file_edits`` and ``file_tags`` unchanged since the copy, and no undo of its own: a Fix in Plex made in
   jimbo-dj, or its file_tags job left on, would show here), and the copy is at least 7 days old.
2. **The file_tags read, every day:** each of the last 7 days (before today, in TZ) a ``file_tags`` run ended well
   (``runs``). Refused and failed runs are named.
3. **One batch previewed, applied and undone:** a batch traqfreq applied from a preview (``tag_log``: its digest),
   that changed at least one album, and was undone from traqfreq, with Plex (each album's genres and lock) and any
   files it changed reading as before the batch when the undo was made (the undo's own check, ``counts.same``).
4. **The P4 gate:** ladders, per-track tags and the audit still equal jimbo-dj's (``tags_gate.compare``, as
   ``GET /api/tags/compare`` answers it), on traqfreq's copy.

``passed`` needs every check and the week.
"""
from __future__ import annotations

import datetime as dt
import json
import time

from . import file_tags, nightly, own, tagfix
from .c1_gate import DAY, EXAMPLES, WEEK, _when, switch_off

CUTOVER = tagfix.CUTOVER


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
def reads(runs: list[dict], settings, now: float) -> dict:
    dates = _dates(settings, now)
    mine = [r for r in runs if r["job"] == file_tags.JOB and _day(r["started_at"], settings) in dates]
    ok_days = sorted({_day(r["started_at"], settings) for r in mine if r["ok"]})
    failed = [{"run": r["id"], "day": _day(r["started_at"], settings), "note": r["note"]} for r in mine if not r["ok"]]
    missing = [d for d in dates if d not in ok_days]
    last = next((r for r in sorted(mine, key=lambda r: -r["started_at"]) if r["ok"]), None)
    return {"id": "file_tags", "passed": not missing, "days": dates, "ok_days": ok_days, "missing": missing,
            "runs": len(mine), "failed": failed[:EXAMPLES], "last": last and {"run": last["id"], "counts": last["counts"],
                                                                              "at": _when(last["started_at"])}}


# --- 3 --------------------------------------------------------------------------------------------------------
def batch(con) -> dict:
    """Every traqfreq batch with its apply and undo from ``tag_log``; passed when one was previewed (a digest), changed
    an album, and was undone with Plex and its files reading as before."""
    applies = {r["id"]: dict(r) for r in con.execute("SELECT * FROM tag_log WHERE action = 'apply' AND batch IS NOT NULL")}
    rows = []
    for u in con.execute("SELECT * FROM tag_log WHERE action = 'undo' AND undoes IS NOT NULL ORDER BY id"):
        a = applies.get(u["undoes"])
        if not a:
            continue
        ac, uc = json.loads(a["counts"]), json.loads(u["counts"])
        ok = bool(a["digest"]) and (ac.get("applied") or 0) > 0 and uc.get("same") is True and not uc.get("failed")
        rows.append({"batch": a["batch"], "applied_at": _when(a["at"]), "undone_at": _when(u["at"]),
                     "previewed": bool(a["digest"]), "albums": ac.get("applied"), "files": ac.get("files", 0),
                     "undone": uc.get("undone"), "files_undone": uc.get("files_undone", 0), "same": uc.get("same"),
                     "albums_differ": uc.get("albums_differ") or [], "files_differ": uc.get("files_differ") or [],
                     "reason": a["reason"], "undo_reason": u["reason"], "passed": ok})
    standing = con.execute("SELECT COUNT(*) FROM tag_log l WHERE action = 'apply' AND batch IS NOT NULL AND NOT EXISTS "
                           "(SELECT 1 FROM tag_log u WHERE u.action = 'undo' AND u.undoes = l.id)").fetchone()[0]
    good = [r for r in rows if r["passed"]]
    return {"id": "batch", "passed": bool(good), "applied": len(applies), "undone": len(rows),
            "not_undone": standing, "with_files": sum(1 for r in rows if r["files"]), "rows": rows[-EXAMPLES:]}


# --- 4 --------------------------------------------------------------------------------------------------------
def p4(result: dict | None) -> dict:
    if result is None:
        return {"id": "p4", "passed": None, "note": "Not checked here: run python scripts/p4_gate.py --url <traqfreq>."}
    failed = [c.get("check") for c in result.get("checks", []) if not c.get("passed")]
    return {"id": "p4", "passed": bool(result.get("passed")), "failed": failed,
            "checks": [{"check": c.get("check"), "passed": c.get("passed")} for c in result.get("checks", [])]}


def check(settings, now: float | None = None, p4_result: dict | None = None) -> dict:
    """The four checks, read-only. ``p4_result`` is the P4 gate's answer (``tags_gate.compare``) if the caller ran it.
    Raises LookupError before the copy (nothing to check yet)."""
    fz = own.frozen_gate(settings.data_dir, "c5")  # T75: frozen once jimbo-dj is retired (P8)
    if fz is not None:
        return fz
    now = now or time.time()
    st = own.status(settings.data_dir, legacy_db=settings.legacy_db)
    rec = next(c for c in st["cutovers"] if c["name"] == CUTOVER)
    if rec["state"] != own.OWNED or settings.legacy_db is None:
        raise LookupError(f"the {CUTOVER} cut-over isn't owned yet ({rec['state'].replace('_', ' ')}): nothing to gate")
    runs = [r for r in own.runs(settings.data_dir, 100_000, job=file_tags.JOB) if r["started_at"] >= rec["copied_at"]]
    con = own.connect(settings.data_dir)
    try:
        checks = [week(rec, now), reads(runs, settings, now), batch(con), p4(p4_result)]
    finally:
        con.close()
    ok = all(c["passed"] is not False for c in checks) and checks[3]["passed"] is not None
    return {"cutover": CUTOVER, "copied_at": _when(rec["copied_at"]), "week": checks[0]["passed"], "passed": ok,
            "checks": checks, "checked_at": _when(now)}
