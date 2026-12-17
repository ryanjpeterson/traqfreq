"""T75, P8: retiring jimbo-dj (docs/specs/p8-retire-jimbodj.md).

Once every cut-over is owned and its gate has passed, and jimbo-dj has been off for a week, traqfreq stops reading
jimbo-dj's database for good:

- **The P8 gate** (``gate``; ``GET /api/retire/gate``, ``scripts/p8_gate.py --url``): every cut-over owned, jimbo-dj
  off for a week (its file unchanged for seven days and no connection open on it), every owned cut-over's switch-off
  check clean, and every gate passed: the eight server-side gates (c1–c7, DISCOVER's) as the app answers them now, and
  P5's, which needs jimbo-dj running, from a pass recorded by hand (``traqfreq-cutover gate-record p5 …``).
- **The retirement** (``retire``; ``traqfreq-cutover retire --reason …``): refused unless the P8 gate passes now.
  Then jimbo-dj's last database is archived into ``backups/jimbodj-final-<day>/`` (SQLite's online backup from the
  read-only file, checked: integrity "ok" and every table's rows equal; its sha256 in ``manifest.json``; kept forever:
  the backups' pruning only touches day folders); the tables traqfreq reads that no cut-over copied
  (``LEFTOVERS``: ``mb_related``) are copied into ``library.sqlite`` and checked like a cut-over's; and the gates'
  answers and switch-off checks are frozen into the ``retirement`` row. From then on ``own.reader`` opens
  ``library.sqlite`` alone and ``TRAQFREQ_LEGACY_DB`` can be unset. If the reading connection then counts jimbo-dj's
  numbers (``legacy.MEASURES``) differently from just before, the retirement is undone by itself.
- **Undo** (``unretire``): the leftover tables put aside (``…__rolled_back_<time>``), the row marked undone; reads go
  back to jimbo-dj's file (``TRAQFREQ_LEGACY_DB`` must be set again). The archive is kept.

Every retirement, refusal and undo is in ``cutover_log`` (name ``jimbodj``) and ``runs`` (``retire``/``unretire``).
jimbo-dj's file is only ever opened read-only (``legacy.connect``/``legacy.attach``), as before.
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
import sqlite3
import time
from pathlib import Path

from . import backups, gatecache, legacy, own
from .settings import Settings

NAME = "jimbodj"  # its name in cutover_log
JOB, UNDO_JOB, RECORD_JOB = "retire", "unretire", "gate_record"
DAY, WEEK = 86400, 7
ARCHIVE = "jimbodj-final"  # backups/jimbodj-final-<day>/
ARCHIVE_FILE = "jimbodj.sqlite"
# jimbo-dj tables traqfreq reads that no cut-over copies: jimbo-dj's related-artists cache (T48's neighbours read it
# as cached; nothing in traqfreq writes it). Copied at retirement when jimbo-dj has made it.
LEFTOVERS = ("mb_related",)
# The gates P8 waits for: (id, title, the app's endpoint that answers it). Their checks compare against jimbo-dj's file,
# so they're frozen at retirement.
GATES = (
    ("c1", "Plex scan and play log", "/api/cutovers/gate"),
    ("c2", "History imports", "/api/imports/gate"),
    ("c3", "Analyzer", "/api/analysis/gate"),
    ("c4", "Playlists", "/api/playlists/gate"),
    ("c5", "Fix in Plex", "/api/tags/gate"),
    ("c6", "Jobs and log", "/api/jobs/gate"),
    ("c7", "Backups", "/api/backups/gate"),
    ("d", "DISCOVER", "/api/discover/gate"),
)
# Gates only a script can check (they need jimbo-dj running): passed by hand, with the script's answer and a reason.
BY_HAND = (("p5", "Same tracks as jimbo-dj (scripts/p5_gate.py)"),)


class RetireError(RuntimeError):
    """A retirement, undo or record refused, with the reason (also in cutover_log)."""


def _when(ts) -> str | None:
    return None if ts is None else dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- the P8 gate ---------------------------------------------------------------------------------------------------
def jimbodj_off(legacy_db: Path | None, now: float) -> dict:
    """jimbo-dj off for a week: its database file (and its ``-wal``) unchanged for seven days, and no ``-shm`` beside
    it (a running jimbo-dj keeps one open; a clean stop removes it). Read from the file system only."""
    out = {"id": "off", "passed": False, "days": None, "changed_at": None, "open": None, "files": {}}
    if legacy_db is None:
        return out | {"error": "TRAQFREQ_LEGACY_DB is not set"}
    p = Path(legacy_db)
    if not p.is_file():
        return out | {"error": f"jimbo-dj's database isn't there: {p}"}
    times = []
    for suffix in ("", "-wal", "-shm"):
        f = Path(f"{p}{suffix}")
        if f.exists():
            st = f.stat()
            out["files"][f.name] = {"bytes": st.st_size, "changed_at": _when(st.st_mtime)}
            if suffix != "-shm":
                times.append(st.st_mtime)
    last = max(times)
    days = (now - last) / DAY
    is_open = Path(f"{p}-shm").exists()
    return out | {"days": round(days, 1), "changed_at": _when(last), "open": is_open,
                  "passed": days >= WEEK and not is_open}


def records(data_dir: Path) -> dict[str, dict]:
    """The newest record of each gate passed (or not, or accepted without passing) by hand."""
    p = own.path(data_dir)
    if not p.is_file():
        return {}
    conn = own.connect(data_dir)
    try:
        out = {}
        for r in conn.execute("SELECT * FROM gate_records ORDER BY id"):
            out[r["gate"]] = {"id": r["id"], "at": _when(r["at"]), "passed": bool(r["passed"]),
                              "accepted": bool(r["accepted"]), "reason": r["reason"],
                              "answer": json.loads(r["answer"]) if r["answer"] else None}
        return out
    finally:
        conn.close()


def gate(settings: Settings, answers: dict[str, dict], now: float | None = None) -> dict:
    """The P8 gate "jimbo-dj off for a week", read-only. ``answers``: each gate of ``GATES`` as the app answers it now
    (``gate_answers``); an answer with ``error`` (409 before its copy) hasn't passed. Once retired, the frozen answer."""
    ret = own.retired(settings.data_dir)
    if ret is not None:
        return {**ret["record"]["gate"], "frozen": True, "frozen_at": _when(ret["at"]),
                "retired": {"at": _when(ret["at"]), "reason": ret["reason"]}}
    now = now or time.time()
    st = own.status(settings.data_dir, legacy_db=settings.legacy_db)
    rows = [{"name": c["name"], "title": c["title"], "state": c["state"]} for c in st["cutovers"]]
    owned = {"id": "owned", "passed": all(r["state"] == own.OWNED for r in rows), "rows": rows}
    so_rows = []
    for c in st["cutovers"]:
        so = c.get("switch_off") or {}
        so_rows.append({"name": c["name"], "clean": bool(so.get("clean")), "missed": so.get("missed"),
                        "error": so.get("error")})
    switch_off = {"id": "switch_off", "passed": all(r["clean"] for r in so_rows), "rows": so_rows}
    hand = records(settings.data_dir)
    g_rows = []
    for gid, title, url in GATES:
        a = answers.get(gid) or {"passed": False, "error": "not asked"}
        live_ok = a.get("passed") is True
        rec = hand.get(gid) if not live_ok else None
        acc = bool(rec and rec["accepted"])  # accepted by hand while it doesn't pass by itself
        g_rows.append({"id": gid, "title": title, "url": url, "how": "live", "passed": live_ok or acc,
                       "accepted": acc, "record": rec and {k: rec[k] for k in ("id", "at", "reason", "accepted")},
                       "week": a.get("week"), "error": a.get("error"), "checked_at": a.get("checked_at")})
    for gid, title in BY_HAND:
        rec = hand.get(gid)
        g_rows.append({"id": gid, "title": title, "url": None, "how": "by_hand",
                       "passed": bool(rec and (rec["passed"] or rec["accepted"])),
                       "accepted": bool(rec and rec["accepted"] and not rec["passed"]),
                       "record": rec and {k: rec[k] for k in ("id", "at", "reason", "accepted")},
                       "error": None if rec else f"no pass recorded: traqfreq-cutover gate-record {gid} --answer FILE --reason …"})
    gates = {"id": "gates", "passed": all(r["passed"] for r in g_rows), "rows": g_rows}
    off = jimbodj_off(settings.legacy_db, now)
    leftovers = _leftovers_now(settings.legacy_db)
    checks = [owned, off, switch_off, gates]
    return {"passed": all(c["passed"] for c in checks), "checks": checks, "leftovers": leftovers,
            "checked_at": _when(now), "frozen": False, "retired": None}


def _leftovers_now(legacy_db: Path | None) -> dict:
    """Which ``LEFTOVERS`` jimbo-dj's file has, and their rows (what the retirement will copy)."""
    if legacy_db is None or not Path(legacy_db).is_file():
        return {}
    conn = legacy.connect(legacy_db)
    try:
        have = legacy.table_names(conn)
        return {t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in LEFTOVERS if t in have}
    finally:
        conn.close()


def gate_answers(app) -> dict[str, dict]:
    """Each gate of ``GATES`` answered by the app's own endpoint (the same answer ``scripts/cN_gate.py --url`` prints);
    a refusal (409 before the copy) or failure becomes ``{passed: False, error}``."""
    from fastapi import HTTPException

    by_path = {getattr(r, "path", None): r for r in app.routes if "GET" in (getattr(r, "methods", None) or ())}
    out = {}
    for gid, _title, url in GATES:
        try:
            out[gid] = by_path[url].endpoint(fresh=True)  # asked now, never the hourly answer (gatecache)
        except HTTPException as e:
            out[gid] = {"passed": False, "error": str(e.detail)}
        except Exception as e:  # noqa: BLE001 - one gate failing to answer is that gate not passed, never a crash
            out[gid] = {"passed": False, "error": f"{type(e).__name__}: {e}"}
    return out


# --- by hand -------------------------------------------------------------------------------------------------------
def record_gate(settings: Settings, gid: str, reason: str, answer: dict | None = None, accept: bool = False) -> dict:
    """Record a gate passed (or not) by hand, from the script's own answer (``--json``): the gates traqfreq can't
    check itself (``BY_HAND``). Passed means the answer says ``passed: true``. ``accept``: Ryan accepts it without the
    answer passing (the reason says why; the answer is kept, ``passed`` stays what it said); it then counts for the P8
    gate, shown and logged as accepted, not passed. A live gate (``GATES``) is only ever accepted this way, never
    recorded as passed (it passes by itself); its answer is optional. Logged; refused once retired."""
    ids = [g for g, _ in BY_HAND]
    live = [g for g, *_ in GATES]
    if gid not in ids + live:
        raise RetireError(f"no gate {gid!r}: {', '.join(ids + live)}")
    if gid in live and not accept:
        raise RetireError(f"{gid} is checked by traqfreq itself: it can only be accepted by hand (--accept)")
    if not reason.strip():
        raise RetireError("a reason is required")
    if gid in live and answer is None:
        answer = {"passed": False}
    if not isinstance(answer, dict) or "passed" not in answer:
        raise RetireError("the script's answer is required (its --json output, with passed)")
    if own.retired(settings.data_dir) is not None:
        raise RetireError("jimbo-dj is retired: the gates are frozen")
    t0 = time.time()
    passed = answer.get("passed") is True
    accepted = accept and not passed
    conn = own.connect(settings.data_dir)
    try:
        cur = conn.execute("INSERT INTO gate_records (gate, at, passed, reason, answer, accepted) VALUES (?, ?, ?, ?, ?, ?)",
                           (gid, t0, int(passed), reason, json.dumps(answer, sort_keys=True), int(accepted)))
        rid = cur.lastrowid
    finally:
        conn.close()
    gatecache.forget(settings.data_dir)  # the P8 gate counts this record: asked again on the next read
    said = "passed" if passed else "accepted without passing" if accepted else "not passed"
    own.log_run(settings.data_dir, RECORD_JOB, t0, True, {"gate": gid, "passed": passed, "accepted": accepted, "record": rid},
                f"{gid} recorded {said} by hand", reason,
                "A newer record replaces it: run the script again and record its answer.")
    return records(settings.data_dir)[gid]


# --- the archive ---------------------------------------------------------------------------------------------------
def _archive(settings: Settings, now: float) -> dict:
    """jimbo-dj's last database into ``backups/jimbodj-final-<day>/`` (SQLite's online backup from the read-only
    file, inside one read transaction whose row counts are the check), checked, with ``manifest.json``."""
    root = backups.folder(settings.data_dir)
    root.mkdir(parents=True, exist_ok=True)
    day = backups.day_of(settings, now)
    name = f"{ARCHIVE}-{day}"
    if (root / name).exists():
        name = f"{name}-{int(now)}"
    part = root / f".partial-{name}"
    if part.exists():
        shutil.rmtree(part)
    part.mkdir()
    dst = part / ARCHIVE_FILE
    src = legacy.connect(settings.legacy_db)
    try:
        src.execute("BEGIN")
        live = backups.counts(src)
        d = sqlite3.connect(dst, isolation_level=None)
        try:
            src.backup(d)
            d.execute("PRAGMA journal_mode = DELETE")
        finally:
            d.close()
        src.execute("COMMIT")
    finally:
        src.close()
    check = backups.verify(dst, live)
    if not check["ok"]:
        failed = root / f".failed-{name}"
        if failed.exists():
            shutil.rmtree(failed)
        part.rename(failed)
        raise RetireError(f"jimbo-dj's archive didn't check (kept aside as {failed.name}): "
                          f"integrity {check['integrity']}, differ {check['differ']}")
    src_stat = Path(settings.legacy_db).stat()
    man = {"what": "jimbo-dj's last database, archived when traqfreq retired it (P8)", "at": _when(now),
           "source": str(settings.legacy_db), "source_changed_at": _when(src_stat.st_mtime),
           "file": ARCHIVE_FILE, "bytes": dst.stat().st_size, "sha256": backups.sha256(dst),
           "tables": check["tables"], "rows": check["rows"], "counts": check["counts"], "integrity": check["integrity"],
           "kept": "forever: the nightly backups' pruning only removes day folders"}
    (part / backups.MANIFEST).write_text(json.dumps(man, indent=2, sort_keys=True))
    part.rename(root / name)
    return {"folder": name, "path": str(root / name / ARCHIVE_FILE), **{k: man[k] for k in (
        "bytes", "sha256", "tables", "rows", "integrity", "source_changed_at")}}


# --- the retirement ------------------------------------------------------------------------------------------------
def _copy_leftovers(conn: sqlite3.Connection) -> dict:
    """Inside the retirement's transaction (library.sqlite as main, jimbo-dj as ``legacy``): each leftover table copied
    with jimbo-dj's own CREATE and indexes, checked by count and EXCEPT both ways."""
    in_legacy = own._tables_in(conn, "legacy")
    in_own = own._tables_in(conn, "main")
    out = {}
    for t in LEFTOVERS:
        if t not in in_legacy:
            continue
        if t in in_own:
            raise RetireError(f"already in library.sqlite: {t}")
        conn.execute(conn.execute("SELECT sql FROM legacy.sqlite_master WHERE type = 'table' AND name = ?",
                                  (t,)).fetchone()[0])
        for (isql,) in conn.execute("SELECT sql FROM legacy.sqlite_master WHERE type = 'index' AND tbl_name = ? "
                                    "AND sql IS NOT NULL", (t,)).fetchall():
            conn.execute(isql)
        conn.execute(f'INSERT INTO main."{t}" SELECT * FROM legacy."{t}"')
        a = conn.execute(f'SELECT COUNT(*) FROM legacy."{t}"').fetchone()[0]
        b = conn.execute(f'SELECT COUNT(*) FROM main."{t}"').fetchone()[0]
        only_a = conn.execute(f'SELECT COUNT(*) FROM (SELECT * FROM legacy."{t}" EXCEPT SELECT * FROM main."{t}")'
                              ).fetchone()[0]
        only_b = conn.execute(f'SELECT COUNT(*) FROM (SELECT * FROM main."{t}" EXCEPT SELECT * FROM legacy."{t}")'
                              ).fetchone()[0]
        out[t] = {"jimbodj": a, "traqfreq": b, "only_jimbodj": only_a, "only_traqfreq": only_b}
        if a != b or only_a or only_b:
            raise RetireError(f"{t}: {a} rows in jimbo-dj, {b} copied, {only_a} only in jimbo-dj, {only_b} only in the copy")
    return out


def _measures(conn: sqlite3.Connection) -> dict:
    """jimbo-dj's headline numbers (legacy.MEASURES) on a reading connection: the same before and after retirement."""
    have = legacy.table_names(conn) | {r[0] for r in conn.execute("SELECT name FROM temp.sqlite_master")}
    return {m[0]: conn.execute(m[2]).fetchone()[0] for m in legacy.MEASURES if m[1] in have}


def _log(data_dir: Path, action: str, reason: str, detail: dict) -> None:
    conn = own.connect(data_dir)
    try:
        own._log(conn, NAME, action, reason, detail)
    finally:
        conn.close()


def _refuse(settings: Settings, reason: str, why: str) -> None:
    _log(settings.data_dir, "refused", reason, {"why": why})
    raise RetireError(why)


def retire(settings: Settings, reason: str, answers: dict[str, dict], now: float | None = None) -> dict:
    """Retire jimbo-dj: refused unless the P8 gate passes now (``answers``: ``gate_answers``). Archives its last
    database, copies the leftovers, freezes the gates. Returns the retirement."""
    if not reason.strip():
        raise RetireError("a reason is required")
    now = now or time.time()
    if own.retired(settings.data_dir) is not None:
        _refuse(settings, reason, "jimbo-dj is already retired")
    if settings.legacy_db is None or not Path(settings.legacy_db).is_file():
        _refuse(settings, reason, "TRAQFREQ_LEGACY_DB must point at jimbo-dj's database to retire it (it's archived)")
    g = gate(settings, answers, now)
    if not g["passed"]:
        failed = [c["id"] for c in g["checks"] if not c["passed"]]
        _refuse(settings, reason, f"the P8 gate hasn't passed ({', '.join(failed)}): see GET /api/retire/gate "
                                  f"or scripts/p8_gate.py")
    t0 = time.time()
    before_conn = own.reader(settings.legacy_db, settings.data_dir)
    try:
        before = _measures(before_conn)
    finally:
        before_conn.close()
    st = own.status(settings.data_dir, legacy_db=settings.legacy_db)
    switch_off = {c["name"]: c["switch_off"] for c in st["cutovers"] if c["switch_off"] is not None}
    archive = _archive(settings, now)
    conn = own.connect(settings.data_dir)
    try:
        legacy.attach(conn, settings.legacy_db, "legacy")
        conn.execute("BEGIN IMMEDIATE")
        try:
            left = _copy_leftovers(conn)
            record = {"gate": g, "answers": answers, "switch_off": switch_off, "archive": archive, "leftovers": left,
                      "legacy_db": str(settings.legacy_db), "measures": before}
            cur = conn.execute("INSERT INTO retirement (at, state, reason, record) VALUES (?, ?, ?, ?)",
                               (now, own.RETIRED, reason, json.dumps(record, sort_keys=True, default=str)))
            rid = cur.lastrowid
            own._log(conn, NAME, "retired", reason, {
                "retirement": rid, "archive": archive, "leftovers": left,
                "undo": "traqfreq-cutover unretire --reason … (then set TRAQFREQ_LEGACY_DB again)"})
            conn.execute("COMMIT")
        except BaseException as e:
            conn.execute("ROLLBACK")
            why = str(e) if isinstance(e, RetireError) else f"{type(e).__name__}: {e}"
            own._log(conn, NAME, "refused", reason, {"why": why, "archive": archive})
            if isinstance(e, RetireError):
                raise
            raise RetireError(why) from e
        conn.execute("DETACH DATABASE legacy")
    finally:
        conn.close()
    after_conn = own.reader(None, settings.data_dir)
    try:
        after = _measures(after_conn)
    finally:
        after_conn.close()
    if after != before:
        unretire(settings, f"the reading connection without jimbo-dj counted {after}, with it {before}")
        raise RetireError(f"undone: without jimbo-dj's file the numbers differ ({before} before, {after} after)")
    gatecache.forget(settings.data_dir)
    own.log_run(settings.data_dir, JOB, t0, True,
                {"retirement": rid, "archive": archive["folder"], "bytes": archive["bytes"], "leftovers": left,
                 "measures": after},
                f"jimbo-dj retired: its last database archived in backups/{archive['folder']}; traqfreq reads only "
                f"library.sqlite", reason, "traqfreq-cutover unretire --reason … (then set TRAQFREQ_LEGACY_DB again)")
    return state(settings)


def unretire(settings: Settings, reason: str) -> dict:
    """Undo the retirement: the leftover tables put aside, the row marked undone, reads back to jimbo-dj's file
    (TRAQFREQ_LEGACY_DB must be set again). The archive is kept."""
    if not reason.strip():
        raise RetireError("a reason is required")
    ret = own.retired(settings.data_dir)
    if ret is None:
        _refuse(settings, reason, "jimbo-dj isn't retired, so there's nothing to undo")
    t0 = time.time()
    conn = own.connect(settings.data_dir)
    try:
        suffix = f"__rolled_back_{int(t0)}"
        conn.execute("BEGIN IMMEDIATE")
        try:
            have = own._tables_in(conn, "main")
            moved = {}
            for t in (ret["record"].get("leftovers") or {}):
                if t not in have:
                    continue
                for (idx,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = ? "
                                           "AND sql IS NOT NULL", (t,)).fetchall():
                    conn.execute(f'DROP INDEX "{idx}"')
                conn.execute(f'ALTER TABLE "{t}" RENAME TO "{t}{suffix}"')
                moved[t] = t + suffix
            conn.execute("UPDATE retirement SET state = 'undone', undone_at = ?, undo_reason = ? WHERE id = ?",
                         (t0, reason, ret["id"]))
            own._log(conn, NAME, "unretired", reason, {"retirement": ret["id"], "tables": moved,
                                                       "archive": (ret["record"].get("archive") or {}).get("folder"),
                                                       "undo": "traqfreq-cutover retire --reason …"})
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    gatecache.forget(settings.data_dir)
    own.log_run(settings.data_dir, UNDO_JOB, t0, True, {"retirement": ret["id"], "tables": moved},
                "jimbo-dj's retirement undone: reads go back to its file (TRAQFREQ_LEGACY_DB)", reason,
                "traqfreq-cutover retire --reason …")
    return state(settings)


# --- what SETUP and the command show --------------------------------------------------------------------------------
def state(settings: Settings) -> dict:
    """The retirement as SETUP shows it: retired or not, when and why, the archive, the leftovers, where traqfreq
    reads from, and whether TRAQFREQ_LEGACY_DB is still set (it can go once retired)."""
    ret = own.retired(settings.data_dir)
    db = settings.legacy_db
    reads = "traqfreq" if ret else ("jimbodj" if db and Path(db).is_file() else None)
    out = {"retired": ret is not None, "reads": reads, "legacy_db_set": db is not None,
           "legacy_db_present": bool(db and Path(db).is_file()), "gates": [g for g, *_ in GATES] + [g for g, _ in BY_HAND],
           "records": records(settings.data_dir), "runs": own.runs(settings.data_dir, 5, JOB)
           + own.runs(settings.data_dir, 5, UNDO_JOB)}
    if ret is not None:
        r = ret["record"]
        out |= {"at": _when(ret["at"]), "reason": ret["reason"], "archive": r.get("archive"),
                "leftovers": r.get("leftovers"), "measures": r.get("measures")}
    return out


def archive_ok(data_dir: Path, folder: str) -> dict:
    """The archive checked again against its manifest (sha256, integrity, rows): for SETUP and the P8 notes."""
    root = backups.folder(data_dir) / folder
    try:
        man = json.loads((root / backups.MANIFEST).read_text())
    except (OSError, ValueError) as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    f = root / ARCHIVE_FILE
    if not f.is_file():
        return {"ok": False, "error": "the archived file is gone"}
    sha = backups.sha256(f)
    v = backups.verify(f, man.get("counts"))
    return {"ok": v["ok"] and sha == man.get("sha256"), "sha256": sha == man.get("sha256"),
            "integrity": v["integrity"], "differ": v["differ"]}
