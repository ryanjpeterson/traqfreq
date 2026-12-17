"""T44, P6 cut-over 7: the nightly backups, their restore check, the jimbo-backup hook, the scheduler's backup job and
the gate (docs/specs/t29-cutovers.md, "7. Backups").

Only against the fixture from scripts/make_fixture.py (invented rows), in temporary folders. Nothing here reaches a
server: the autouse guard in conftest refuses outside requests, and the script's HTTP calls are stood in.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import sqlite3
import subprocess
import time
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import ROOT
from traqfreq import backups, c6_gate, c7_gate, own, scheduler, store
from traqfreq.app import create_app
from traqfreq.playlog import StepRefused
from traqfreq.settings import Settings
from traqfreq.vendor import schedule

REASON = "T44 test"
DAY = 86400


@pytest.fixture
def base(legacy_db, tmp_path, monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    for j in schedule.JOBS:
        monkeypatch.delenv(schedule.JOBS[j][1], raising=False)
    return Settings(data_dir=tmp_path / "data", legacy_db=legacy_db, port=4492, host="127.0.0.1", tz="UTC",
                    backup="01:30")


@pytest.fixture
def owned(base):
    own.copy(base.legacy_db, base.data_dir, "plex", REASON)
    store.connect(base.data_dir).close()  # traqfreq.sqlite, as the app makes it
    return base


def _lib(s, sql, args=()):
    con = sqlite3.connect(own.path(s.data_dir))
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def _fake_backup(s, day: str, at: float, ok: bool = True) -> None:
    """A kept backup folder with a manifest only (for the retention and listing checks)."""
    d = backups.folder(s.data_dir) / day
    d.mkdir(parents=True, exist_ok=True)
    (d / backups.MANIFEST).write_text(json.dumps({"id": day, "at": at, "ok": ok, "files": {}}))


# --- settings and the registry -----------------------------------------------------------------------------------------

def test_settings():
    assert Settings.from_env({}).backup == "01:30"
    assert Settings.from_env({"TRAQFREQ_BACKUP": "off"}).backup is None
    assert Settings.from_env({"TRAQFREQ_BACKUP": "4:05"}).backup == "04:05"
    with pytest.raises(ValueError, match="TRAQFREQ_BACKUP"):
        Settings.from_env({"TRAQFREQ_BACKUP": "soon"})
    assert Settings(data_dir=ROOT, legacy_db=None, port=1, host="x").backup is None  # code-made: off


def test_a_job_of_the_scheduler_with_no_cutover(base):
    assert "backup" in scheduler.ORDER and "backup" not in scheduler.MOVED
    st = scheduler.job_state(base, "backup")
    assert st["label"] == backups.LABEL and st["when"] == "Every day at 01:30" and st["when_env"] == "TRAQFREQ_BACKUP"
    assert st["cutover"] is None and not st["owned"] and st["next"] is None  # no library.sqlite: nothing to back up
    assert not scheduler.due(base, "backup", time.time() + 3 * DAY, 0)
    assert scheduler.when(replace(base, backup=None), "backup") == "Off (TRAQFREQ_BACKUP=off)"
    assert scheduler.scheduled_reason(base, "backup") == "Scheduled: Back up traqfreq's databases (Every day at 01:30)"


def test_due_once_library_sqlite_exists_and_run_by_the_scheduler(owned):
    now = time.time()
    assert scheduler.job_state(owned, "backup")["owned"]
    nxt = scheduler.next_after(owned, "backup", now)
    assert not scheduler.due(owned, "backup", nxt - 60, now)
    assert scheduler.due(owned, "backup", nxt + 1, now)
    out = scheduler.run_due(owned, nxt + 1, now)
    assert [o["job"] for o in out] == ["backup"] and out[0]["ok"], out
    job, ok, reason = _lib(owned, "SELECT job, ok, reason FROM runs WHERE job = 'backup'")[0]
    assert ok == 1 and reason.startswith("Scheduled: Back up")
    assert not scheduler.due(owned, "backup", nxt + 120, now)  # marked: once a night
    assert scheduler.due(replace(owned, backup=None), "backup", nxt + DAY + 1, now) is False  # TRAQFREQ_BACKUP=off


def test_c6_gate_leaves_the_backup_to_cut_over_7(owned):
    g = c6_gate.check(owned)
    runs = next(c for c in g["checks"] if c["id"] == "runs")
    assert "backup" not in {r["job"] for r in runs["rows"]}
    assert all(r["cutover"] for r in next(c for c in g["checks"] if c["id"] == "owned")["rows"])


# --- the backup and its restore check ------------------------------------------------------------------------------------

def test_refused_before_library_sqlite_and_without_a_reason(base):
    with pytest.raises(StepRefused, match="reason"):
        backups.run(base, " ")
    with pytest.raises(StepRefused, match="nothing to back up"):
        backups.run(base, REASON)
    assert not own.path(base.data_dir).exists() and not backups.folder(base.data_dir).exists()  # nothing made


def test_backup_is_a_checked_online_copy(owned):
    live = {n: backups.counts(backups._ro(owned.data_dir / n)) for n in backups.FILES}
    out = backups.run(owned, REASON)
    assert out["ok"], out["note"]
    d = backups.folder(owned.data_dir) / out["id"]
    assert sorted(p.name for p in d.iterdir()) == sorted([*backups.FILES, backups.MANIFEST])
    m = backups.manifest(owned.data_dir, out["id"])
    for n in backups.FILES:
        f = m["files"][n]
        assert f["ok"] and f["integrity"] == "ok" and f["differ"] == {} and f["counts"] == live[n]
        assert f["sha256"] == backups.sha256(d / n) and f["bytes"] == (d / n).stat().st_size
        con = sqlite3.connect(d / n)
        assert con.execute("PRAGMA journal_mode").fetchone()[0] == "delete"  # a closed file, no -wal needed
        con.close()
    assert not list(d.glob("*-wal")) and "integrity ok, counts equal to the live file" in out["note"]
    run = own.runs(owned.data_dir, 1, backups.JOB)[0]
    assert run["ok"] and run["reason"] == REASON and "Nothing to undo" in run["undo"]
    assert run["counts"]["files"][own.FILE]["rows"] == sum(live[own.FILE].values())
    assert "counts" not in run["counts"]["files"][own.FILE]  # the log keeps the totals, the manifest the tables
    latest = json.loads((backups.folder(owned.data_dir) / backups.LATEST).read_text())
    assert latest["ok"] is True and latest["id"] == out["id"] and latest["run_id"] == out["run_id"]
    assert '"ok": true' in (backups.folder(owned.data_dir) / backups.LATEST).read_text()  # what the hook greps
    assert backups.check(owned.data_dir, out["id"])["ok"]


def test_the_count_check_reads_the_state_it_copied(owned, monkeypatch):
    """A write landing between the counts and the copy can't make them differ: both are one read transaction."""
    real = backups.counts

    def counts_then_write(con):
        out = real(con)
        w = sqlite3.connect(own.path(owned.data_dir))
        w.execute("INSERT INTO meta (key, value) VALUES ('t44', 'written meanwhile')")
        w.commit()
        w.close()
        return out

    src = owned.data_dir / own.FILE
    monkeypatch.setattr(backups, "counts", counts_then_write)
    dst = owned.data_dir.parent / "copy.sqlite"
    live = backups.copy_file(src, dst)
    monkeypatch.setattr(backups, "counts", real)
    assert backups.verify(dst, live)["ok"]
    assert _lib(owned, "SELECT value FROM meta WHERE key = 't44'") == [("written meanwhile",)]


def test_verify_names_a_bad_copy(owned, tmp_path):
    dst = tmp_path / "x.sqlite"
    live = backups.copy_file(owned.data_dir / own.FILE, dst)
    bad = dict(live, runs=live.get("runs", 0) + 1)
    v = backups.verify(dst, bad)
    assert not v["ok"] and v["differ"] == {"runs": {"live": bad["runs"], "backup": live.get("runs", 0)}}
    junk = tmp_path / "junk.sqlite"
    junk.write_bytes(b"not a database" * 100)
    v = backups.verify(junk, live)
    assert not v["ok"] and "DatabaseError" in v["integrity"][0]


def test_a_failed_check_replaces_nothing_and_is_kept_aside(owned, monkeypatch):
    good = backups.run(owned, REASON)
    before = backups.manifest(owned.data_dir, good["id"])
    monkeypatch.setattr(backups, "verify", lambda p, e: {"ok": False, "integrity": ["page 3: btree broken"],
                                                         "tables": 0, "rows": 0, "counts": {}, "differ": {}})
    out = backups.run(owned, REASON)
    assert not out["ok"] and "didn't check" in out["note"] and "btree broken" in out["note"]
    assert backups.manifest(owned.data_dir, good["id"]) == before  # the good one of that day is still there
    assert (backups.folder(owned.data_dir) / f".failed-{out['id']}" / backups.MANIFEST).is_file()
    assert out["removed"] == [] and own.runs(owned.data_dir, 1, backups.JOB)[0]["ok"] is False
    assert json.loads((backups.folder(owned.data_dir) / backups.LATEST).read_text())["ok"] is False


def test_a_second_run_in_a_day_replaces_that_days_backup(owned):
    a = backups.run(owned, REASON)
    _lib_w = sqlite3.connect(own.path(owned.data_dir))
    _lib_w.execute("INSERT INTO meta (key, value) VALUES ('later', '1')")
    _lib_w.commit()
    _lib_w.close()
    b = backups.run(owned, REASON)
    assert a["id"] == b["id"] and backups.ids(owned.data_dir) == [a["id"]]
    assert not [p for p in backups.folder(owned.data_dir).iterdir() if p.name.startswith(".")]
    assert backups.manifest(owned.data_dir, a["id"])["files"][own.FILE]["counts"]["meta"] >= 1


def test_traqfreq_sqlite_is_optional(base):
    own.copy(base.legacy_db, base.data_dir, "plex", REASON)
    out = backups.run(base, REASON)
    m = backups.manifest(base.data_dir, out["id"])
    assert out["ok"] and m["files"][store.FILE] == {"ok": True, "missing": True}
    assert "traqfreq.sqlite not there" in out["note"]


# --- kept: 7 daily and 4 weekly ------------------------------------------------------------------------------------------

def test_keep_plan():
    import datetime as dt
    days = [(dt.date(2026, 12, 4) - dt.timedelta(days=i)).isoformat() for i in range(60)]
    plan = backups.keep_plan(days)
    assert [d for d, why in plan.items() if why == "daily"] == days[:7]
    weekly = sorted((d for d, why in plan.items() if why == "weekly"), reverse=True)
    assert len(weekly) == 4 and len(plan) == 11
    weeks = [dt.date.fromisoformat(d).isocalendar()[:2] for d in weekly]
    assert len(set(weeks)) == 4 and all(d < days[6] for d in weekly)
    assert backups.keep_plan(days[:5]) == {d: "daily" for d in days[:5]}


def test_the_run_prunes_past_the_plan(owned):
    now = time.time()
    for i in range(1, 40):
        _fake_backup(owned, time.strftime("%Y-%m-%d", time.gmtime(now - i * DAY)), now - i * DAY)
    out = backups.run(owned, REASON, now)
    kept = backups.ids(owned.data_dir)
    assert len(kept) == 11 and kept[0] == out["id"] and len(out["removed"]) == 40 - 11
    run = own.runs(owned.data_dir, 1, backups.JOB)[0]
    assert sorted(run["counts"]["removed"]) == sorted(out["removed"]) and "removed" in run["undo"]
    assert "Kept 11 (7 daily, 4 weekly)" in run["note"]


# --- restore -------------------------------------------------------------------------------------------------------------

def test_restore_into_an_empty_folder_only(owned, tmp_path):
    out = backups.run(owned, REASON)
    src = backups.folder(owned.data_dir) / out["id"]
    r = backups.restore(src, tmp_path / "restored")
    assert r["ok"] and all(f["sha256_same"] and f["integrity"] == "ok" for f in r["files"].values())
    a = backups.counts(backups._ro(own.path(owned.data_dir)))
    b = backups.counts(backups._ro(tmp_path / "restored" / own.FILE))
    assert {k: v for k, v in a.items() if k != "runs"} == {k: v for k, v in b.items() if k != "runs"}
    with pytest.raises(StepRefused, match="already holds a database"):
        backups.restore(src, owned.data_dir)  # never over a live data folder
    with pytest.raises(StepRefused, match="manifest"):
        backups.restore(tmp_path, tmp_path / "other")


def test_check_names_a_changed_file(owned):
    out = backups.run(owned, REASON)
    p = backups.folder(owned.data_dir) / out["id"] / own.FILE
    con = sqlite3.connect(p)
    con.execute("DELETE FROM cutovers")
    con.commit()
    con.close()
    c = backups.check(owned.data_dir, out["id"])
    f = c["files"][own.FILE]
    assert not c["ok"] and not f["sha256_same"] and "cutovers" in f["differ"]
    assert backups.check(owned.data_dir, "../etc")["ok"] is False


# --- the jimbo-backup hook -----------------------------------------------------------------------------------------------

def _hook(folder: Path, max_hours: str = "26") -> tuple[int, str]:
    script = (f'log() {{ echo "LOG $*"; }}; SOURCE_PATH="{folder}"; TRAQFREQ_BACKUP_MAX_HOURS={max_hours}; '
              f'. "{ROOT / "deploy/jimbo-backup/50-traqfreq-internal.sh"}"; '
              'before_sync; rc=$?; echo "RC $rc MSG ${HOOK_MESSAGE:-}"')
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True).stdout
    last = out.strip().splitlines()[-1]
    return int(last.split()[1]), out


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_the_jimbo_backup_hook(owned):
    job = (ROOT / "deploy/jimbo-backup/50-traqfreq-internal.sh").read_text()
    assert 'JOB_SOURCE="/Volumes/jimbos-sloppydrive/traqfreq/data/backups"' in job  # the backups, never the live files
    assert not (ROOT / "deploy/jimbo-backup/traqfreq-hook.inc").name.endswith(".sh")  # not read as a job
    folder = backups.folder(owned.data_dir)
    folder.mkdir(parents=True)
    rc, out = _hook(folder)
    assert rc == 1 and "no backup yet" in out
    backups.run(owned, REASON)
    rc, out = _hook(folder)
    assert rc == 0 and "checked" in out
    latest = folder / backups.LATEST
    old = time.time() - 30 * 3600
    import os
    os.utime(latest, (old, old))
    rc, out = _hook(folder)
    assert rc == 1 and "older than 26 hours" in out
    latest.write_text(json.dumps({"id": "x", "ok": False}, indent=1))
    rc, out = _hook(folder)
    assert rc == 1 and "didn't check" in out


# --- the restore record and the gate -------------------------------------------------------------------------------------

def _week(s, now):
    """A backup run that ended well at each due time of the 8 days before ``now``, as the scheduler logs it."""
    con = sqlite3.connect(own.path(s.data_dir))
    for t in c6_gate._dues(s, "backup", now - 8 * DAY, now - c6_gate.GRACE):
        con.execute("INSERT INTO runs (job, started_at, seconds, ok, counts, note, reason, undo) "
                    "VALUES ('backup', ?, 1, 1, '{}', 'Backed up', ?, 'Nothing to undo.')",
                    (t + 5, scheduler.scheduled_reason(s, "backup")))
    con.commit()
    con.close()


GATES_EQUAL = {k: {"equal": True, "numbers": 3, "differ": [], "differ_n": 0} for k in c7_gate.GATES}


def test_record_restore(owned):
    out = backups.run(owned, REASON)
    with pytest.raises(StepRefused, match="reason"):
        backups.record_restore(owned, {"backup": out["id"]})
    with pytest.raises(StepRefused, match="no backup"):
        backups.record_restore(owned, {"backup": "2001-01-01", "reason": REASON})
    r = backups.record_restore(owned, {"backup": out["id"], "reason": REASON, "restore": {"ok": True},
                                       "gates": GATES_EQUAL, "host": "laptop"})
    assert r["ok"] and "P1–P5 numbers equal" in r["note"]
    gates = dict(GATES_EQUAL, P3={"equal": False, "error": "restored: 500"})
    r = backups.record_restore(owned, {"backup": out["id"], "reason": REASON, "restore": {"ok": True}, "gates": gates})
    assert not r["ok"] and "differ in P3" in r["note"]
    run = own.runs(owned.data_dir, 1, backups.RESTORE_JOB)[0]
    assert "changes nothing here" in run["undo"] and run["counts"]["backup"] == out["id"]


def test_gate_passes_on_a_simulated_week(owned):
    now = time.time()
    _week(owned, now)
    out = backups.run(owned, REASON, now)
    backups.record_restore(owned, {"backup": out["id"], "reason": REASON, "restore": {"ok": True},
                                   "gates": GATES_EQUAL})
    g = c7_gate.check(owned, now + c6_gate.GRACE + 60)
    by = {c["id"]: c for c in g["checks"]}
    assert by["week"]["passed"], by["week"]
    assert by["week"]["due"] == 7 and by["week"]["missing"] == [] and by["week"]["week"]
    assert by["kept"]["passed"], by["kept"]
    assert by["check"]["passed"] and by["check"]["backup"] == out["id"]
    assert by["restore"]["passed"] and by["restore"]["newest"]["was_newest"]
    assert g["passed"] and g["week"]


def test_gate_names_what_fails(owned):
    now = time.time()
    g = c7_gate.check(owned, now)
    by = {c["id"]: c for c in g["checks"]}
    assert not g["passed"] and not g["week"]
    assert not by["week"]["passed"] and by["week"]["missing_n"] >= 1
    assert not by["kept"]["passed"] and by["kept"]["newest"] is None
    assert not by["check"]["passed"] and by["check"]["note"] == "no backup yet"
    assert not by["restore"]["passed"] and "scripts/c7_gate.py" in by["restore"]["note"]
    _fake_backup(owned, "2001-01-01", now - 900 * DAY, ok=False)
    by = {c["id"]: c for c in c7_gate.check(owned, now)["checks"]}
    assert by["kept"]["bad"] == ["2001-01-01"] and not by["kept"]["fresh"]
    off = {c["id"]: c for c in c7_gate.check(replace(owned, backup=None), now)["checks"]}
    assert off["week"]["note"] == "the backup job is off" and off["week"]["off"]["env"]


def test_summary_and_compare():
    live = {"passed": True, "matching": 12, "checked_at": "2026-12-04T01:00", "stamp": 5, "rows": [1, 2],
            "checks": [{"id": "one", "passed": True, "ok": 4, "built_at": 1.5}], "name": "x", "share": 0.5}
    s = c7_gate.summary(live)
    assert s == {"passed": True, "matching": 12, "rows.len": 2, "rows.0": 1, "rows.1": 2, "checks.len": 1, "checks.one.passed": True,
                 "checks.one.ok": 4}
    assert c7_gate.compare(live, dict(live, checked_at="later", stamp=9))["equal"]
    c = c7_gate.compare(live, dict(live, matching=11))
    assert not c["equal"] and c["differ"] == [{"key": "matching", "live": 12, "restored": 11}]
    assert c7_gate.compare(live, None, restored_error="restored: 500")["error"] == "restored: 500"


def test_summary_leaves_out_a_snapshot_age():
    live = {"snapshots": [{"id": "jellyfin", "age_s": 1989294, "tracks": 9}]}
    assert c7_gate.compare(live, {"snapshots": [{"id": "jellyfin", "age_s": 1989300, "tracks": 9}]})["equal"]
    assert c7_gate.summary({"page": 2, "pages": 3}) == {"page": 2, "pages": 3}


# --- the API ---------------------------------------------------------------------------------------------------------------

def test_api(owned):
    c = TestClient(create_app(owned))
    assert c.get("/api/backups").json()["backups"] == []
    r = c.post("/api/jobs/backup/run", json={"reason": REASON})
    assert r.status_code == 200
    scheduler._state["thread"].join(30)
    b = c.get("/api/backups").json()
    assert len(b["backups"]) == 1 and b["backups"][0]["kept"] == "daily" and b["latest"]["ok"]
    assert b["job"]["id"] == "backup" and b["job"]["owned"]
    bid = b["backups"][0]["id"]
    assert c.get(f"/api/backups/{bid}/check").json()["ok"]
    f = c.get(f"/api/backups/{bid}/{own.FILE}")
    assert f.status_code == 200 and f.content[:15] == b"SQLite format 3"
    for bad in (f"/api/backups/{bid}/jimbodj.sqlite", f"/api/backups/{bid}/..%2F{own.FILE}",
                f"/api/backups/..%2F..%2Fdata/{own.FILE}", "/api/backups/2001-01-01/check"):
        r = c.get(bad)  # never a file outside one kept backup (a built web app answers a stray path with index.html)
        assert r.status_code == 404 or not r.content.startswith(b"SQLite format 3"), bad
    assert c.post("/api/backups/restores", json={"backup": bid}).status_code == 409
    r = c.post("/api/backups/restores", json={"backup": bid, "reason": REASON, "restore": {"ok": True},
                                              "gates": GATES_EQUAL})
    assert r.status_code == 200 and r.json()["ok"]
    g = c.get("/api/backups/gate").json()
    assert {x["id"] for x in g["checks"]} == {"week", "kept", "check", "restore"} and g["gates"] == c7_gate.GATES
    assert [r["job"] for r in c.get("/api/runs?job=backup_restore").json()["runs"]] == ["backup_restore"]


def test_command(owned, monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("TRAQFREQ_DATA_DIR", str(owned.data_dir))
    monkeypatch.setenv("TRAQFREQ_LEGACY_DB", str(owned.legacy_db))
    assert own.main(["backup", "--reason", REASON]) == 0
    bid = json.loads(capsys.readouterr().out)["id"]
    assert own.main(["backups"]) == 0
    assert json.loads(capsys.readouterr().out)["backups"][0]["id"] == bid
    assert own.main(["backup-check", bid]) == 0
    assert json.loads(capsys.readouterr().out)["ok"]
    assert own.main(["backup-restore", str(backups.folder(owned.data_dir) / bid), str(tmp_path / "r")]) == 0
    assert json.loads(capsys.readouterr().out)["ok"]
    assert own.main(["backup-check", "2001-01-01"]) == 1


# --- the script --------------------------------------------------------------------------------------------------------------

def _script():
    spec = importlib.util.spec_from_file_location("c7_gate_script", ROOT / "scripts" / "c7_gate.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_script_env_and_gates(tmp_path):
    m = _script()
    env = m.local_env(tmp_path / "d", tmp_path / "j.sqlite", 4499, "UTC", {"TRAQFREQ_JELLYFIN_URL": "http://jf",
                                                                           "TRAQFREQ_SCHEDULER": "on"},
                      base={"PATH": "/bin", "TRAQFREQ_DATA_DIR": "/live"})
    assert env["TRAQFREQ_DATA_DIR"] == str(tmp_path / "d") and env["TRAQFREQ_HOST"] == "127.0.0.1"
    assert env["TRAQFREQ_SCHEDULER"] == "off" and env["TRAQFREQ_BACKUP"] == "off" and env["TZ"] == "UTC"
    assert env["TRAQFREQ_JELLYFIN_URL"] == "http://jf" and env["PATH"] == "/bin"
    ef = tmp_path / ".env"
    ef.write_text("# comment\nexport A=1\nB='two'\n\nC\n")
    assert m.read_env_file(ef) == {"A": "1", "B": "two"}
    answers = {p: {"passed": True, "n": 1} for p in c7_gate.GATES.values()}

    def broken(p):
        if p == "/api/servers/compare":
            raise OSError("refused")
        return answers[p]

    out = m.gates(answers.__getitem__, broken)
    assert all(out[k]["equal"] for k in ("P1", "P2", "P4", "P5"))
    assert not out["P3"]["equal"] and out["P3"]["error"] == "restored: refused"


def test_script_report():
    m = _script()
    g = {"week": False, "passed": False, "checks": [
        {"id": "week", "passed": False, "ran": 3, "due": 4, "when": "Every day at 01:30", "week": False, "days": 4.0,
         "missing": ["2026-12-01T01:30:00+00:00"], "failed": []},
        {"id": "kept", "passed": True, "rows": [{}], "keep": {"daily": 7, "weekly": 4}, "newest": "2026-12-04",
         "fresh": True, "due": "x", "bad": [], "extra": []},
        {"id": "check", "passed": True, "backup": "2026-12-04",
         "files": {"library.sqlite": {"integrity": "ok", "sha256_same": True, "differ": {}}}},
        {"id": "restore", "passed": False, "note": "no restore on the laptop recorded this week: run scripts/c7_gate.py",
         "newest": None}]}
    compared = {"backup": "2026-12-04", "restore": {"ok": True}, "gates": {
        "P1": {"equal": True, "numbers": 9}, "P3": {"equal": False, "error": "restored: refused"},
        "P2": {"equal": False, "differ_n": 1, "differ": [{"key": "matching", "live": 2, "restored": 1}]}}}
    text = m.report(g, compared)
    assert "Restored 2026-12-04 here: restore check ok" in text and "P1: equal (9 numbers)" in text
    assert "P3: couldn't compare: restored: refused" in text and "matching: live 2, restored 1" in text
    assert "3 of 4 nights backed up well" in text and "not a week yet" in text and "missed 2026-12-01" in text
    assert "library.sqlite: integrity ok, sha256 same, 0 counts differ" in text
    assert text.endswith("NOT PASSED")
    assert m.main(["--url", "http://127.0.0.1:9", "--no-restore"]) == 2  # nothing there: couldn't run
