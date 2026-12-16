"""T34: the gate of P6 cut-over 2, "History imports" (docs/specs/t29-cutovers.md). Read-only.

Each source imported once on live data with its counts matching the file or the API, nothing counted twice, and a
week with no new rows on jimbo-dj's side. Five checks, each with the rows behind it:

1. **Switch-off, a week:** the ``plex`` cut-over is owned, its switch-off check is clean (jimbo-dj's listens and
   history_imports unchanged since the copy: an upload to jimbo-dj would show here), and the first cut-over-2 import
   in traqfreq (an upload or ListenBrainz) is at least 7 days old.
2. **Uploads** (Spotify, Apple Music, Last.fm exports): each source's newest upload that isn't undone, and its file
   check (``imports.file_check``, taken before the files were deleted): the rows jimbo-dj's reader read equal the
   import's ``rows``, and every one is a listen (or dated too early, or Apple Music's day summary taken out). The
   listens the import recorded equal what it says it added. A source never uploaded isn't passed.
3. **ListenBrainz:** ListenBrainz's own count (``GET /1/user/<user>/listen-count``, minus the listens it has from the
   last import on) equals traqfreq's ListenBrainz listens. Not checked when ListenBrainz isn't set up.
4. **Counted once:** no two plays (``counted`` 1) from different sources are the same song within jimbo-dj's window
   for the pair (vendored ``window_sql``, ``traqfreq.sources`` with ListenBrainz last), and no import's listens are
   recorded twice (``listens_import``).
5. **Undo and redo:** every import undone and redone once on the fixture: proven by ``tests/test_imports.py``,
   ``tests/test_listenbrainz.py`` and ``tests/test_c2_gate.py`` in CI, never on live data (not checked here). Shown
   with any live undo or redo there was.

``passed`` needs every check that ran and the week. ListenBrainz is read with GET only; the token, when set, only in
the ``Authorization`` header, and never in the answer.
"""
from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import quote

from . import counted, imports, own, playlog
from .c1_gate import DAY, EXAMPLES, WEEK, _when, switch_off
from .sources import SOURCES

CUTOVER = "plex"
LB_COUNT = "https://api.listenbrainz.org/1/user/{user}/listen-count"
LB_LISTENS = "https://api.listenbrainz.org/1/user/{user}/listens"
C2_JOBS = {*imports.JOBS.values(), playlog.JOB_LISTENBRAINZ}


def _done_runs(settings, copied_at: float) -> list[dict]:
    return [r for r in own.runs(settings.data_dir, 100_000) if r["ok"] and r["started_at"] >= copied_at]


# --- 1 --------------------------------------------------------------------------------------------------------
def week(rec: dict, runs: list[dict], now: float) -> dict:
    out = switch_off(rec)
    first = min((r["started_at"] for r in runs if r["job"] in C2_JOBS), default=None)
    days = (now - first) / DAY if first else 0.0
    return {**out, "id": "week", "first_import": _when(first), "days": round(days, 1),
            "passed": out["passed"] and days >= WEEK}


# --- 2 --------------------------------------------------------------------------------------------------------
def uploads(conn, runs: list[dict]) -> dict:
    states = {r[0]: r[1] for r in conn.execute("SELECT import_id, state FROM own.import_state")} \
        if _has(conn, "import_state") else {}
    rows = []
    for source, job in imports.JOBS.items():
        mine = [r for r in runs if r["job"] == job and states.get(r["counts"].get("import_id")) != imports.UNDONE]
        if not mine:
            rows.append({"source": source, "label": SOURCES[source], "passed": False, "note": "not uploaded yet"})
            continue
        r = max(mine, key=lambda x: x["started_at"])
        c, fc = r["counts"], r["counts"].get("file_check")
        iid = c.get("import_id")
        imp = conn.execute("SELECT rows, added FROM own.history_imports WHERE id = ?", (iid,)).fetchone()
        recorded = conn.execute("SELECT COUNT(*) FROM own.listens_import WHERE import_id = ?", (iid,)).fetchone()[0] \
            if _has(conn, "listens_import") else 0
        row = {"source": source, "label": SOURCES[source], "import_id": iid, "run": r["id"], "at": _when(r["started_at"]),
               "rows": imp["rows"] if imp else None, "added": imp["added"] if imp else None, "recorded": recorded,
               "file_check": fc}
        if fc is None:
            row.update(passed=False, note="uploaded before T34's file check: upload the files again to check them")
        else:
            row["passed"] = bool(imp) and fc["rows"] == imp["rows"] and fc["missing"] == 0 and recorded == imp["added"]
        rows.append(row)
    return {"id": "uploads", "passed": all(r["passed"] for r in rows), "rows": rows}


def _has(conn, table: str) -> bool:
    return conn.execute("SELECT 1 FROM own.sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone() is not None


# --- 3 --------------------------------------------------------------------------------------------------------
def listenbrainz(conn, settings, get=None) -> dict:
    out = {"id": "listenbrainz", "passed": None, "set_up": bool(settings.listenbrainz_user)}
    if not out["set_up"]:
        return {**out, "note": "ListenBrainz isn't set up (TRAQFREQ_LISTENBRAINZ_USER): not checked."}
    until = conn.execute("SELECT MAX(at) FROM own.history_imports WHERE source = 'listenbrainz'").fetchone()[0]
    if until is None:
        return {**out, "passed": False, "note": "No ListenBrainz import since the copy."}
    if get is None:
        import requests

        sess = requests.Session()
        sess.headers["User-Agent"] = "traqfreq (self-hosted)"
        if settings.listenbrainz_token:
            sess.headers["Authorization"] = f"Token {settings.listenbrainz_token}"
        get = sess.get
    user = quote(settings.listenbrainz_user, safe="")
    try:
        total = int(((get(LB_COUNT.format(user=user), timeout=30).json().get("payload")) or {}).get("count") or 0)
        later = (get(LB_LISTENS.format(user=user), params={"min_ts": int(until) - 1, "count": 1000}, timeout=30)
                 .json().get("payload") or {}).get("listens") or []
    except Exception as e:  # noqa: BLE001 - reported, never with the token
        return {**out, "passed": False, "error": playlog._clean(f"{type(e).__name__}: {e}", settings)}
    if len(later) >= 1000:
        return {**out, "passed": False, "note": "1,000 or more listens since the last import: import again, then check."}
    theirs = total - sum(1 for x in later if int(x.get("listened_at") or 0) >= int(until))
    ours = conn.execute("SELECT COUNT(*) FROM own.listens WHERE source = 'listenbrainz' AND started_at < ?",
                        (int(until),)).fetchone()[0]
    return {**out, "passed": theirs == ours, "until": _when(until), "listenbrainz": theirs, "traqfreq": ours,
            "after_last_import": total - theirs}


# --- 4 --------------------------------------------------------------------------------------------------------
TWICE = (f"SELECT l.id, l.source, w.id AS other_id, w.source AS other_source, l.match_key, l.started_at, "
         f"w.started_at AS other_started_at FROM own.listens l JOIN own.listens w ON w.match_key = l.match_key "
         f"AND w.source != l.source AND w.id > l.id AND w.counted = 1 "
         f"AND w.started_at BETWEEN l.started_at - {counted.WIDEST} AND l.started_at + {counted.WIDEST} "
         f"AND w.started_at BETWEEN l.started_at - {counted.WINDOW} AND l.started_at + {counted.WINDOW} "
         f"WHERE l.counted = 1")


def counted_once(conn) -> dict:
    twice = [dict(r) for r in conn.execute(TWICE)]
    dup_records = conn.execute("SELECT COUNT(*) FROM (SELECT listen_id FROM own.listens_import GROUP BY listen_id "
                               "HAVING COUNT(*) > 1)").fetchone()[0] if _has(conn, "listens_import") else 0
    return {"id": "counted_once", "passed": not twice and not dup_records, "twice": len(twice),
            "twice_examples": twice[:EXAMPLES], "recorded_twice": dup_records}


# --- 5 --------------------------------------------------------------------------------------------------------
def undo_redo(runs: list[dict]) -> dict:
    live = [{"run": r["id"], "job": r["job"], "import_id": r["counts"].get("import_id"), "at": _when(r["started_at"])}
            for r in runs if r["job"] in (imports.JOB_UNDO, imports.JOB_REDO)]
    return {"id": "undo_redo", "passed": None, "live": live[:EXAMPLES],
            "note": "Checked on the fixture by the tests in CI (tests/test_imports.py, test_listenbrainz.py, "
                    "test_c2_gate.py): every source imported, undone and redone with the library back exactly."}


def check(settings, lb_get=None, now: float | None = None) -> dict:
    """The five checks, read-only. Raises LookupError before the copy (nothing to check yet)."""
    fz = own.frozen_gate(settings.data_dir, "c2")  # T75: frozen once jimbo-dj is retired (P8)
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
        checks = [week(rec, runs, now), uploads(conn, runs), listenbrainz(conn, settings, lb_get), counted_once(conn),
                  undo_redo(runs)]
    finally:
        conn.close()
    ok = all(c["passed"] is not False for c in checks)
    return {"cutover": "imports", "copied_at": _when(rec["copied_at"]), "week": checks[0]["passed"],
            "passed": ok, "checks": checks, "checked_at": _when(now)}
