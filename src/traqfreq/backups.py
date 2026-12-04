"""T44, P6 cut-over 7: traqfreq's nightly backups (docs/specs/t29-cutovers.md, "7. Backups").

``library.sqlite`` holds data that exists nowhere else once jimbo-dj is off, so it is the file to back up;
``traqfreq.sqlite`` (caches, snapshots, refresh logs) is backed up beside it, though all of it can be rebuilt.

- **SQLite's online backup** (``Connection.backup``), never a file copy of a live WAL database. Each file is copied
  inside one read transaction on the live file, and the live file's row counts are read in that same transaction, so
  the count check compares the copy with exactly the state it was taken from.
- **One folder a day:** ``TRAQFREQ_DATA_DIR/backups/YYYY-MM-DD/`` (the day in TZ) with both files (a closed file each,
  in rollback-journal mode, so a copy of the folder is a whole backup) and ``manifest.json`` (when, each file's bytes,
  sha256, tables, rows and its check). A backup is made in ``.partial-<day>`` and replaces that day's earlier one only
  once it has checked, so a failed second run in a day can't destroy a good backup; a failed one is kept aside as
  ``.failed-<day>`` for looking at.
- **The restore check** (``verify``): each copy opened read-only, ``PRAGMA integrity_check`` "ok", and every table's
  row count equal to the live file's when it was taken. ``check`` runs it again on a kept backup (against its
  manifest, and its sha256), as the gate does for last night's.
- **Kept:** the newest 7 (daily), then the newest of each calendar week for 4 more weeks (weekly). The rest are removed
  by the run that made the new one, named in its log entry.
- **The jimbo-backup hook:** ``latest.json`` in the backups folder says how the newest run went; jimbo-backup's job for
  traqfreq (``deploy/jimbo-backup/``) copies the backups folder (never the live files) to the backup drives, and its
  ``before_sync`` hook marks its run failed when traqfreq's last backup is missing, old or didn't check.
- **A job of traqfreq's scheduler** (``backup``, at ``TRAQFREQ_BACKUP``, 01:30 by default, in TZ), with no cut-over to
  wait for: it runs once ``library.sqlite`` exists. Each run is in ``runs`` (job ``backup``); a restore on the laptop
  (``scripts/c7_gate.py``) is recorded as ``backup_restore``.

Writes only under ``backups/`` (and its ``runs`` rows); the live files are only read.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import shutil
import sqlite3
import time
from pathlib import Path
from urllib.parse import quote

from . import nightly, own, store
from .playlog import StepRefused
from .settings import Settings

JOB = "backup"
RESTORE_JOB = "backup_restore"
LABEL = "Back up traqfreq's databases"
DIR = "backups"
FILES = (own.FILE, store.FILE)  # library.sqlite first: the one that exists nowhere else
REQUIRED = own.FILE
MANIFEST = "manifest.json"
LATEST = "latest.json"
KEEP_DAILY, KEEP_WEEKLY = 7, 4
NAME = re.compile(r"^\d{4}-\d{2}-\d{2}$")
UNDO = ("Nothing to undo: a backup only adds backups/{id} (replacing that day's earlier one once the new one checked) "
        "and removes the backups past {d} daily and {w} weekly ({removed}).")


def folder(data_dir: Path) -> Path:
    return Path(data_dir) / DIR


def _ro(p: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{quote(str(Path(p).resolve()))}?mode=ro", uri=True, isolation_level=None)


def counts(con: sqlite3.Connection) -> dict[str, int]:
    """Every table's row count (SQLite's own tables left out)."""
    names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' "
                                       "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {n: con.execute(f'SELECT COUNT(*) FROM "{n.replace(chr(34), chr(34) * 2)}"').fetchone()[0] for n in names}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with Path(p).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def copy_file(src: Path, dst: Path) -> dict[str, int]:
    """SQLite's online backup of ``src`` into ``dst``, inside one read transaction on ``src`` (opened read-only), whose
    row counts are read in the same transaction and returned. ``dst`` is left a closed file in rollback-journal mode."""
    s = _ro(src)
    try:
        s.execute("BEGIN")
        live = counts(s)
        d = sqlite3.connect(dst, isolation_level=None)
        try:
            s.backup(d)
            d.execute("PRAGMA journal_mode = DELETE")
        finally:
            d.close()
        s.execute("COMMIT")
    finally:
        s.close()
    return live


def verify(p: Path, expected: dict[str, int] | None) -> dict:
    """The restore check of one copy: opened read-only, ``PRAGMA integrity_check`` must say "ok", and (with
    ``expected``) every table's row count must equal it. Never raises for a bad file: the reason is in the answer."""
    try:
        con = _ro(p)
        try:
            integ = [r[0] for r in con.execute("PRAGMA integrity_check")]
            got = counts(con)
        finally:
            con.close()
    except sqlite3.Error as e:
        return {"ok": False, "integrity": [f"{type(e).__name__}: {e}"], "tables": 0, "rows": 0, "counts": {},
                "differ": {}}
    differ = {} if expected is None else {
        t: {"live": expected.get(t), "backup": got.get(t)}
        for t in sorted(set(expected) | set(got)) if expected.get(t) != got.get(t)}
    good = integ == ["ok"]
    return {"ok": good and not differ, "integrity": "ok" if good else integ[:10], "tables": len(got),
            "rows": sum(got.values()), "counts": got, "differ": differ}


def day_of(settings: Settings, at: float) -> str:
    return dt.datetime.fromtimestamp(at, nightly.zone(settings)).date().isoformat()


def ids(data_dir: Path) -> list[str]:
    """Every kept backup's id (its day), newest first."""
    root = folder(data_dir)
    if not root.is_dir():
        return []
    return sorted((p.name for p in root.iterdir() if p.is_dir() and NAME.match(p.name)), reverse=True)


def manifest(data_dir: Path, bid: str) -> dict | None:
    if not NAME.match(bid or ""):
        return None
    p = folder(data_dir) / bid / MANIFEST
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return None


def keep_plan(names: list[str]) -> dict[str, str]:
    """Which backups to keep and why: the newest ``KEEP_DAILY`` ("daily"), then the newest of each calendar (ISO) week
    among the older ones, for ``KEEP_WEEKLY`` weeks ("weekly")."""
    names = sorted(names, reverse=True)
    keep = {n: "daily" for n in names[:KEEP_DAILY]}
    weeks: set[tuple[int, int]] = set()
    for n in names[KEEP_DAILY:]:
        if len(weeks) >= KEEP_WEEKLY:
            break
        wk = tuple(dt.date.fromisoformat(n).isocalendar()[:2])
        if wk not in weeks:
            weeks.add(wk)
            keep[n] = "weekly"
    return keep


def prune(data_dir: Path) -> list[str]:
    """Remove the backups ``keep_plan`` doesn't keep; returns their ids."""
    names = ids(data_dir)
    keep = keep_plan(names)
    gone = [n for n in names if n not in keep]
    for n in gone:
        shutil.rmtree(folder(data_dir) / n)
    return gone


def take(settings: Settings, now: float | None = None) -> dict:
    """Make today's backup (in TZ) of each file that exists, check it, and only then put it in place. Returns its
    manifest (``ok`` false, kept aside as ``.failed-<day>``, when a check failed). Refused before ``library.sqlite``
    exists: there's nothing yet that exists nowhere else."""
    now = now or time.time()
    data_dir = Path(settings.data_dir)
    if not (data_dir / REQUIRED).is_file():
        raise StepRefused(f"nothing to back up yet: {REQUIRED} is made by the first cut-over's copy")
    bid = day_of(settings, now)
    root = folder(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f".partial-{bid}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    files: dict[str, dict] = {}
    for name in FILES:
        src = data_dir / name
        if not src.is_file():
            files[name] = {"ok": name != REQUIRED, "missing": True}
            continue
        live = copy_file(src, tmp / name)
        chk = verify(tmp / name, live)
        files[name] = {**chk, "bytes": (tmp / name).stat().st_size, "sha256": sha256(tmp / name)}
    ok = all(f["ok"] for f in files.values())
    m = {"id": bid, "at": now, "tz": str(nightly.zone(settings)), "ok": ok, "files": files}
    (tmp / MANIFEST).write_text(json.dumps(m, indent=1, sort_keys=True))
    if ok:
        dest, old = root / bid, root / f".old-{bid}"
        shutil.rmtree(old, ignore_errors=True)
        if dest.exists():
            dest.rename(old)
        tmp.rename(dest)
        shutil.rmtree(old, ignore_errors=True)
    else:
        failed = root / f".failed-{bid}"
        shutil.rmtree(failed, ignore_errors=True)
        tmp.rename(failed)
    return m


def _short(files: dict) -> dict:
    """A manifest's files without the per-table counts (the log entry and the page)."""
    return {n: {k: v for k, v in f.items() if k != "counts"} for n, f in files.items()}


def _file_note(name: str, f: dict) -> str:
    if f.get("missing"):
        return f"{name} not there" + ("" if f["ok"] else " (needed)")
    if f["ok"]:
        return f"{name} {f['rows']:,} rows in {f['tables']} tables, integrity ok, counts equal to the live file"
    why = [] if f["integrity"] == "ok" else [f"integrity: {'; '.join(map(str, f['integrity']))}"]
    why += [f"{t}: live {d['live']}, backup {d['backup']}" for t, d in list(f["differ"].items())[:5]]
    return f"{name} didn't check ({', '.join(why)})"


def write_latest(data_dir: Path, out: dict) -> None:
    """``latest.json``, for jimbo-backup's hook: the newest run's id, time, ok and note (one key per line)."""
    root = folder(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / (LATEST + ".partial")
    tmp.write_text(json.dumps(out, indent=1, sort_keys=True))
    tmp.replace(root / LATEST)


def run(settings: Settings, reason: str, now: float | None = None) -> dict:
    """The ``backup`` job: ``take``, then ``prune``, logged in ``runs`` with each file's check and what was kept and
    removed; ``latest.json`` updated for jimbo-backup. Refused (nothing logged, nothing made) without a reason or
    before ``library.sqlite`` exists."""
    if not (reason or "").strip():
        raise StepRefused("a reason is required")
    t0 = time.time()
    now = now or t0
    data_dir = Path(settings.data_dir)
    if not own.path(data_dir).is_file():
        raise StepRefused(f"nothing to back up yet: {REQUIRED} is made by the first cut-over's copy")
    try:
        m = take(settings, now)
        error = None
    except (OSError, sqlite3.Error) as e:
        m, error = {"id": day_of(settings, now), "ok": False, "files": {}}, f"{type(e).__name__}: {e}"
    removed = prune(data_dir) if m["ok"] else []
    plan = keep_plan(ids(data_dir))
    daily = sum(1 for v in plan.values() if v == "daily")
    if error:
        note = f"Backup {m['id']} failed: {error}. Nothing replaced or removed."
    elif m["ok"]:
        note = (f"Backed up {m['id']}: " + "; ".join(_file_note(n, f) for n, f in m["files"].items())
                + f". Kept {len(plan)} ({daily} daily, {len(plan) - daily} weekly)"
                + (f"; removed {', '.join(removed)}." if removed else "."))
    else:
        note = (f"Backup {m['id']} didn't check, kept aside as backups/.failed-{m['id']}: "
                + "; ".join(_file_note(n, f) for n, f in m["files"].items()) + ". Nothing replaced or removed.")
    counts_ = {"id": m["id"], "files": _short(m["files"]), "kept": plan, "removed": removed, "error": error}
    undo = UNDO.format(id=m["id"], d=KEEP_DAILY, w=KEEP_WEEKLY,
                       removed=("removed " + ", ".join(removed)) if removed else "none removed this time")
    run_id = own.log_run(data_dir, JOB, t0, m["ok"], counts_, note, reason.strip(), undo)
    write_latest(data_dir, {"id": m["id"], "at": now, "ok": m["ok"], "note": note, "run_id": run_id})
    return {"ok": m["ok"], "id": m["id"], "note": note, "run_id": run_id, "removed": removed}


def check(data_dir: Path, bid: str) -> dict:
    """The restore check again on a kept backup: each file's sha256 as its manifest says, ``integrity_check`` "ok",
    and every count equal to the live file's when it was taken (in the manifest)."""
    m = manifest(data_dir, bid)
    if m is None:
        return {"id": bid, "ok": False, "error": f"no backup {bid!r} with a manifest", "files": {}}
    files = {}
    for name, f in m["files"].items():
        if f.get("missing"):
            files[name] = {"ok": f["ok"], "missing": True}
            continue
        p = folder(data_dir) / bid / name
        if not p.is_file():
            files[name] = {"ok": False, "error": "the file is gone"}
            continue
        chk = verify(p, f.get("counts"))
        same = sha256(p) == f.get("sha256")
        files[name] = {k: v for k, v in chk.items() if k != "counts"} | {"sha256_same": same, "ok": chk["ok"] and same}
    return {"id": bid, "at": m.get("at"), "ok": bool(m.get("ok")) and all(f["ok"] for f in files.values()),
            "files": files}


def restore(src: Path, dest: Path) -> dict:
    """Restore a backup folder (``src``, with its manifest) into an empty data folder ``dest``: each file by SQLite's
    online backup, then checked as ``check`` does (sha256 of the source, integrity and counts). Refuses a ``dest`` that
    already holds a database, so a live data folder can't be overwritten."""
    src, dest = Path(src), Path(dest)
    try:
        m = json.loads((src / MANIFEST).read_text())
    except (OSError, ValueError) as e:
        raise StepRefused(f"{src} has no readable {MANIFEST}: {e}")
    if any((dest / n).exists() for n in FILES):
        raise StepRefused(f"{dest} already holds a database: restore into an empty folder")
    dest.mkdir(parents=True, exist_ok=True)
    files = {}
    for name, f in m["files"].items():
        if f.get("missing"):
            files[name] = {"ok": f["ok"], "missing": True}
            continue
        same = sha256(src / name) == f.get("sha256")
        copy_file(src / name, dest / name)
        chk = verify(dest / name, f.get("counts"))
        files[name] = {k: v for k, v in chk.items() if k != "counts"} | {"sha256_same": same, "ok": chk["ok"] and same}
    return {"id": m.get("id"), "at": m.get("at"), "dest": str(dest),
            "ok": bool(m.get("ok")) and all(f["ok"] for f in files.values()), "files": files}


def file_path(data_dir: Path, bid: str, name: str) -> Path | None:
    """A kept backup's file (for the download a restore on the laptop uses), or None. Only a backup id and one of
    ``FILES`` or the manifest: never any other path."""
    if not NAME.match(bid or "") or name not in (*FILES, MANIFEST):
        return None
    p = folder(data_dir) / bid / name
    return p if p.is_file() else None


def record_restore(settings: Settings, body: dict) -> dict:
    """A restore on the laptop (``scripts/c7_gate.py``), recorded as a ``backup_restore`` run: which backup, whether it
    was the newest kept one, its restore check and the P1–P5 gate numbers compared. It changes nothing here."""
    t0 = time.time()
    b = body or {}
    reason = str(b.get("reason") or "").strip()
    if not reason:
        raise StepRefused("a reason is required")
    bid = str(b.get("backup") or "")
    if manifest(settings.data_dir, bid) is None:
        raise StepRefused(f"no backup {bid!r} here")
    gates = b.get("gates") if isinstance(b.get("gates"), dict) else {}
    restored = b.get("restore") if isinstance(b.get("restore"), dict) else {}
    newest = (ids(settings.data_dir) or [None])[0]
    equal = bool(gates) and all(bool(g.get("equal")) for g in gates.values() if isinstance(g, dict))
    ok = bool(restored.get("ok")) and equal and bid == newest
    differ = [k for k, g in gates.items() if isinstance(g, dict) and not g.get("equal")]
    note = (f"Restore of {bid} on {str(b.get('host') or 'the laptop')[:60]}: restore check "
            f"{'ok' if restored.get('ok') else 'NOT ok'}; " +
            (f"P1–P5 numbers equal ({', '.join(gates)})" if equal else
             f"numbers differ in {', '.join(differ) or 'no gate compared'}") +
            ("" if bid == newest else f"; not the newest backup ({newest})") + ".")
    counts_ = {"backup": bid, "newest": newest, "restore": restored, "gates": gates, "equal": equal}
    run_id = own.log_run(settings.data_dir, RESTORE_JOB, t0, ok, counts_, note, reason,
                         "Nothing to undo: a restore on the laptop changes nothing here (this is its record).")
    return {"ok": ok, "run_id": run_id, "note": note, "backup": bid, "newest": newest}


def listing(settings: Settings) -> dict:
    """Every kept backup (newest first) with why it's kept and each file's size and check; the newest run and the
    newest restore on the laptop. Reading creates nothing."""
    data_dir = Path(settings.data_dir)
    names = ids(data_dir)
    plan = keep_plan(names)
    rows = []
    for n in names:
        m = manifest(data_dir, n) or {}
        rows.append({"id": n, "at": m.get("at"), "ok": bool(m.get("ok")), "kept": plan.get(n),
                     "bytes": sum(f.get("bytes") or 0 for f in (m.get("files") or {}).values()),
                     "files": _short(m.get("files") or {})})
    try:
        latest = json.loads((folder(data_dir) / LATEST).read_text())
    except (OSError, ValueError):
        latest = None
    restores = own.runs(data_dir, 1, RESTORE_JOB)
    return {"dir": DIR, "keep": {"daily": KEEP_DAILY, "weekly": KEEP_WEEKLY}, "files": list(FILES),
            "backups": rows, "latest": latest, "restore": restores[0] if restores else None,
            "ready": own.path(data_dir).is_file()}
