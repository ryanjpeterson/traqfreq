"""T42, P6 cut-over 6: traqfreq's one scheduler, its jobs table, Run now, the log page and the gate
(docs/specs/t29-cutovers.md, "6. Jobs and log").

Only against the fixture from scripts/make_fixture.py (invented rows). No job here reaches a real server: the
autouse guard in conftest refuses outside requests, and the jobs that run are the file_tags read (refused or over an
empty fixture) and runs written straight into the log as if a week had passed.
"""
from __future__ import annotations

import importlib.util
import json
import sqlite3
import threading
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from conftest import ROOT
from traqfreq import c6_gate, own, playlist_jobs, scheduler
from traqfreq.app import create_app
from traqfreq.playlist_writes import BadRequest, NotFound
from traqfreq.playlog import StepRefused
from traqfreq.settings import Settings
from traqfreq.vendor import schedule

REASON = "T42 test"
DAY = 86400


@pytest.fixture
def base(legacy_db, tmp_path, monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    for j in schedule.JOBS:
        monkeypatch.delenv(schedule.JOBS[j][1], raising=False)
    return Settings(data_dir=tmp_path / "data", legacy_db=legacy_db, port=4492, host="127.0.0.1", tz="UTC",
                    nightly="02:00", playlist_jobs=True, file_tags=True)


@pytest.fixture
def owned(base):
    for name in ("plex", "playlists", "tags"):
        own.copy(base.legacy_db, base.data_dir, name, REASON)
    return base


def _lib(s, sql, args=(), write=False):
    con = sqlite3.connect(own.path(s.data_dir))
    try:
        rows = con.execute(sql, args).fetchall()
        if write:
            con.commit()
        return rows
    finally:
        con.close()


def _jd_meta(legacy_db, key, value):
    """The fixture is jimbo-dj's stand-in: in a test its meta may be set directly (traqfreq never writes it)."""
    con = sqlite3.connect(legacy_db)
    con.execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)))
    con.commit()
    con.close()


# --- the registry ----------------------------------------------------------------------------------------------------

def test_registry_takes_over_the_three_threads_and_names_the_rest_for_p7():
    assert scheduler.MOVED == ("sync", "daily_mix", "weekly_mix", "recluster", "dig_mix", "this_day", "refresh", "file_tags")
    # T45: DISCOVER's three are taken over too (cut-over 8), in jimbo-dj's order; T44's backup after jimbo-dj's jobs
    assert scheduler.DISCOVER == ("releases", "journey", "stats")
    assert scheduler.ORDER == ("sync", "daily_mix", "weekly_mix", "recluster", "dig_mix", "this_day", "refresh",
                               "releases", "journey", "stats", "file_tags", "release_tracks", "backup")
    assert set(scheduler.MOVED) | set(scheduler.DISCOVER) == set(schedule.JOBS)  # every jimbo-dj job is traqfreq's
    assert scheduler.P7 == {}
    assert {scheduler.TAKEN[j].cutover for j in scheduler.DISCOVER} == {"discover"}
    assert {scheduler.TAKEN[j].logs for j in scheduler.DISCOVER} == {"releases", "journey", "stats"}
    assert {scheduler.TAKEN[j].cutover for j in scheduler.MOVED} == {"plex", "playlists", "tags"}
    assert scheduler.TAKEN["backup"].cutover is None and scheduler.TAKEN["backup"].logs == "backup"
    assert scheduler.TAKEN["sync"].logs == "plex_sync" and scheduler.TAKEN["file_tags"].logs == "file_tags"
    assert scheduler.TAKEN["daily_mix"].logs == playlist_jobs.RUN_JOB["daily_mix"]
    for name in ("nightly", "file_tags", "playlist_jobs"):  # the stand-in threads are gone
        mod = importlib.import_module(f"traqfreq.{name}")
        assert not hasattr(mod, "start") and not hasattr(mod, "_loop"), name


def test_settings_switch():
    assert Settings.from_env({}).scheduler is True
    assert Settings.from_env({"TRAQFREQ_SCHEDULER": "off"}).scheduler is False
    s = Settings(data_dir=ROOT, legacy_db=None, port=1, host="x")
    assert s.scheduler is False and scheduler.start(s) is False  # tests never start the thread


# --- before the copy ---------------------------------------------------------------------------------------------------

def test_state_before_any_copy_writes_nothing(base):
    st = scheduler.state(base)
    assert not own.path(base.data_dir).exists()  # reading creates nothing
    assert [j["id"] for j in st["jobs"]] == list(scheduler.ORDER)
    assert all(not j["owned"] and j["next"] is None and j["enabled"] for j in st["jobs"])
    assert st["p7"] == []  # T45: none left
    assert st["scheduler"]["env"] == "TRAQFREQ_SCHEDULER" and st["scheduler"]["running"] is None
    assert st["jimbodj"]["read"] and st["jimbodj"]["newest"] is None  # the fixture's jimbo-dj never ran a job
    sync = st["jobs"][0]
    assert sync["when"] == "Every day at 02:00" and sync["when_env"] == "TRAQFREQ_NIGHTLY"
    assert st["jobs"][1]["when"] == "Every day at 06:00" and st["jobs"][1]["when_env"] == "SCHEDULE_DAILY_MIX"
    assert not any(scheduler.due(base, j, time.time() + 30 * DAY, 0) for j in scheduler.ORDER)  # doesn't even try
    assert scheduler.run_due(base, time.time() + 30 * DAY, 0) == []
    assert not own.path(base.data_dir).exists()


def test_run_now_before_the_copy_is_refused_and_logged(base):
    own.copy(base.legacy_db, base.data_dir, "plex", REASON)  # library.sqlite exists, tags not copied
    out = scheduler.run_now(base, "file_tags", REASON, wait=True)
    assert out["result"]["ok"] is False and "isn't owned" in out["result"]["note"]
    assert _lib(base, "SELECT job, ok, reason FROM runs ORDER BY id DESC LIMIT 1")[0] == ("file_tags", 0, REASON)


# --- each job on or off ------------------------------------------------------------------------------------------------

def test_switch_off_and_on_with_a_reason(owned):
    copied = own.record(owned.data_dir, "tags")["copied_at"]
    nxt = schedule.next_after("file_tags", copied)
    assert scheduler.due(owned, "file_tags", nxt + 1, copied)
    with pytest.raises(StepRefused, match="reason"):
        scheduler.set_enabled(owned, "file_tags", False, " ")
    out = scheduler.set_enabled(owned, "file_tags", False, "Reading the files by hand this week")
    assert out == {"job": "file_tags", "enabled": False, "was": True, "run_id": out["run_id"],
                   "note": "Read the files' genre tags: switched off."}
    assert not scheduler.due(owned, "file_tags", nxt + 1, copied)
    assert scheduler.run_due(replace(owned, nightly=None, playlist_jobs=False), nxt + 1, copied) == []
    row = _lib(owned, "SELECT enabled, reason FROM jobs WHERE id = 'file_tags'")[0]
    assert row == (0, "Reading the files by hand this week")
    log = own.runs(owned.data_dir, 1, job=scheduler.JOB_SWITCH)[0]
    assert log["counts"] == {"job": "file_tags", "enabled": False, "was": True}
    assert log["reason"] == "Reading the files by hand this week" and "Switch it on again" in log["undo"]
    st = scheduler.job_state(owned, "file_tags")
    assert not st["on"] and st["next"] is None and st["set_reason"] == "Reading the files by hand this week"
    back = scheduler.set_enabled(owned, "file_tags", True, "Back on")
    assert back["was"] is False and scheduler.due(owned, "file_tags", nxt + 1, copied)


def test_env_off_wins_over_the_switch(owned):
    off = replace(owned, file_tags=False)
    scheduler.set_enabled(off, "file_tags", True, REASON)
    st = scheduler.job_state(off, "file_tags")
    assert st["enabled"] and not st["env_on"] and not st["on"]
    assert not scheduler.due(off, "file_tags", time.time() + 2 * DAY, 0)


def test_unknown_jobs_are_refused(owned):
    with pytest.raises(NotFound):
        scheduler.set_enabled(owned, "nope", False, REASON)
    with pytest.raises(NotFound):
        scheduler.run_now(owned, "nope", REASON)


# --- when they run -----------------------------------------------------------------------------------------------------

def test_missed_run_runs_once_and_last_at_is_kept(owned):
    owned = replace(owned, nightly=None, playlist_jobs=False)  # only file_tags here: nothing reaches a server
    copied = own.record(owned.data_dir, "tags")["copied_at"]
    nxt = schedule.next_after("file_tags", copied)
    # traqfreq was down for three nights: one run, not three.
    later = nxt + 3 * DAY
    assert [r["job"] for r in scheduler.run_due(owned, later, copied)] == ["file_tags"]
    assert _lib(owned, "SELECT last_at FROM jobs WHERE id = 'file_tags'")[0][0] == later
    assert not scheduler.due(owned, "file_tags", later + 60, copied)
    assert scheduler.due(owned, "file_tags", schedule.next_after("file_tags", later) + 1, copied)


def test_one_job_at_a_time(owned):
    assert scheduler._run_lock.acquire(blocking=False)
    scheduler._running("sync", "Nightly (02:00)", time.time())
    try:
        with pytest.raises(scheduler.Busy, match="Sync the library from Plex is running"):
            scheduler.run_now(owned, "file_tags", REASON)
    finally:
        scheduler._state["running"] = None
        scheduler._run_lock.release()


def test_a_job_that_raises_is_logged_and_the_rest_go_on(owned, monkeypatch):
    def boom(*a, **kw):
        raise KeyError("something unexpected")

    monkeypatch.setattr(scheduler.file_tags, "run", boom)
    out = scheduler.run_now(owned, "file_tags", REASON, wait=True)["result"]
    assert out["ok"] is False
    r = own.runs(owned.data_dir, 1, job="file_tags")[0]
    assert not r["ok"] and r["note"].startswith("Failed:") and r["reason"] == REASON and r["undo"]
    assert not scheduler._run_lock.locked()


def test_scheduled_reasons_match_the_gates(owned):
    assert scheduler.scheduled_reason(owned, "sync") == "Nightly (02:00)"
    assert scheduler.scheduled_reason(owned, "daily_mix") == "Scheduled: Daily mix (Every day at 06:00)"
    assert scheduler.scheduled_reason(owned, "file_tags") == "Scheduled: Read the files' genre tags (Every day at 02:45)"


# --- jimbo-dj's scheduler, read-only -----------------------------------------------------------------------------------

def test_jimbodj_schedule_is_read_from_its_meta(owned):
    at = time.time() - 3600
    _jd_meta(owned.legacy_db, "schedule", {"jobs": {"sync": False}, "push_clusters": False})
    _jd_meta(owned.legacy_db, "schedule_last", {"stats": {"at": at, "ok": True, "note": "rebuilt", "seconds": 1}})
    js = scheduler.jimbodj_schedule(owned)
    by = {j["id"]: j for j in js["jobs"]}
    assert js["read"] and js["newest"] == at and by["stats"]["last_note"] == "rebuilt" and by["stats"]["owner"] == "traqfreq"
    assert by["sync"]["enabled"] is False and by["daily_mix"]["enabled"] is True and by["sync"]["owner"] == "traqfreq"
    nothing = scheduler.jimbodj_schedule(replace(owned, legacy_db=None))
    assert not nothing["read"] and "TRAQFREQ_LEGACY_DB" in nothing["error"]


# --- the log page ------------------------------------------------------------------------------------------------------

def test_runs_log_pages_and_filters(owned):
    assert scheduler.runs_log(replace(owned, data_dir=owned.data_dir / "none"))["runs"] == []
    for i in range(7):
        own.log_run(owned.data_dir, "file_tags" if i % 2 else "plex_sync", time.time(), i != 3, {"i": i}, f"run {i}",
                    REASON, "Nothing to undo.")
    page = scheduler.runs_log(owned, limit=3)
    assert [r["note"] for r in page["runs"]] == ["run 6", "run 5", "run 4"] and page["total"] == 7
    nxt = scheduler.runs_log(owned, limit=3, offset=3)
    assert [r["note"] for r in nxt["runs"]] == ["run 3", "run 2", "run 1"]
    assert [r["note"] for r in scheduler.runs_log(owned, limit=3, offset=6)["runs"]] == ["run 0"]
    assert [r["note"] for r in scheduler.runs_log(owned, job="file_tags")["runs"]] == ["run 5", "run 3", "run 1"]
    assert [r["note"] for r in scheduler.runs_log(owned, failed=True)["runs"]] == ["run 3"]
    assert {j["job"]: (j["runs"], j["failed"]) for j in page["jobs"]} == {"file_tags": (3, 1), "plex_sync": (4, 0)}
    assert scheduler.runs_log(owned, limit=10_000)["limit"] == 500


# --- the API and the command -------------------------------------------------------------------------------------------

def test_api(owned):
    c = TestClient(create_app(owned))
    st = c.get("/api/jobs").json()
    assert [j["id"] for j in st["jobs"]] == list(scheduler.ORDER)
    # T45: discover isn't copied here (nor is T47's release_tracks, which waits for it)
    assert all(j["owned"] for j in st["jobs"] if j["id"] not in scheduler.DISCOVER + ("release_tracks",))
    assert all(j["next"] for j in st["jobs"] if j["id"] in scheduler.MOVED)  # the backup is off here (TRAQFREQ_BACKUP)
    assert c.post("/api/jobs/file_tags", json={"reason": REASON}).status_code == 400  # enabled missing
    assert c.post("/api/jobs/file_tags", json={"enabled": False}).status_code == 409  # no reason
    assert c.post("/api/jobs/nope", json={"enabled": False, "reason": REASON}).status_code == 404
    assert c.post("/api/jobs/file_tags", json={"enabled": False, "reason": REASON}).json()["enabled"] is False
    assert c.post("/api/jobs/file_tags/run", json={}).status_code == 409
    r = c.post("/api/jobs/file_tags/run", json={"reason": "From the page"})
    assert r.status_code == 200 and r.json()["started"]
    scheduler._state["thread"].join(30)
    assert own.runs(owned.data_dir, 1, job="file_tags")[0]["reason"] == "From the page"  # run now works while off
    log = c.get("/api/runs", params={"limit": 1}).json()
    assert [x["job"] for x in log["runs"]] == ["file_tags"] and log["total"] == 2
    assert c.get("/api/runs", params={"job": "job_switch"}).json()["total"] == 1
    g = c.get("/api/jobs/gate").json()
    assert [x["id"] for x in g["checks"]] == ["jimbodj", "owned", "runs", "log"] and g["passed"] is False
    assert not g["week"] and all(r["week"] is False for r in g["checks"][2]["rows"] if r["on"])  # copied just now


def test_command(owned, monkeypatch, capsys):
    monkeypatch.setenv("TRAQFREQ_DATA_DIR", str(owned.data_dir))
    monkeypatch.setenv("TRAQFREQ_LEGACY_DB", str(owned.legacy_db))
    assert own.main(["schedule"]) == 0
    assert [j["id"] for j in json.loads(capsys.readouterr().out)["jobs"]] == list(scheduler.ORDER)
    assert own.main(["schedule-switch", "daily_mix", "off", "--reason", REASON]) == 0
    assert json.loads(capsys.readouterr().out)["enabled"] is False
    assert own.main(["schedule-run", "releases", "--reason", REASON]) == 0  # T45: refused by the job, logged
    assert "isn't owned" in json.loads(capsys.readouterr().out)["result"]["note"]
    assert own.main(["schedule-run", "file_tags", "--reason", REASON]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["job"] == "file_tags"


# --- the gate ----------------------------------------------------------------------------------------------------------

def _week(s, now):
    """Every job's due times in the week before ``now``, each with a run that ended well, as the scheduler logs them."""
    con = sqlite3.connect(own.path(s.data_dir))
    for j in scheduler.ORDER:
        job = scheduler.TAKEN[j]
        for t in c6_gate._dues(s, j, now - 8 * DAY, now - c6_gate.GRACE):
            con.execute("INSERT INTO runs (job, started_at, seconds, ok, counts, note, reason, undo) "
                        "VALUES (?, ?, 1, 1, '{}', 'done', ?, 'Nothing to undo.')",
                        (job.logs, t + 5, scheduler.scheduled_reason(s, j)))
    con.commit()
    con.close()


def test_gate_passes_on_a_simulated_week(owned):
    now = time.time()
    with sqlite3.connect(own.path(owned.data_dir)) as con:  # copied ten days ago
        con.execute("UPDATE cutovers SET copied_at = ?", (now - 10 * DAY,))
    _jd_meta(owned.legacy_db, "schedule_last", {"sync": {"at": now - 9 * DAY, "ok": True, "note": "synced"}})
    _week(owned, now)
    g = c6_gate.check(owned, now)
    by = {c["id"]: c for c in g["checks"]}
    assert by["jimbodj"]["passed"] and by["jimbodj"]["newest"]["job"] == "sync" and by["jimbodj"]["days"] == 9.0
    assert by["owned"]["passed"] and {r["cutover"] for r in by["owned"]["rows"]} == {"plex", "playlists", "tags"}
    rows = {r["job"]: r for r in by["runs"]["rows"]}
    assert by["runs"]["passed"], by["runs"]
    assert rows["sync"]["due"] >= 6 and rows["weekly_mix"]["due"] == 1 and rows["file_tags"]["missing"] == []
    assert by["log"]["passed"] and by["log"]["runs"] > 30
    assert g["passed"] and g["week"]


def test_gate_names_what_fails(owned):
    now = time.time()
    with sqlite3.connect(own.path(owned.data_dir)) as con:
        con.execute("UPDATE cutovers SET copied_at = ?", (now - 10 * DAY,))
    _jd_meta(owned.legacy_db, "schedule_last", {"daily_mix": {"at": now - 2 * DAY, "ok": True, "note": "mixed"}})
    _week(owned, now)
    dues = c6_gate._dues(owned, "this_day", now - 7 * DAY, now - c6_gate.GRACE)
    with sqlite3.connect(own.path(owned.data_dir)) as con:
        con.execute("DELETE FROM runs WHERE job = 'playlist_job_this_day' AND started_at = ?", (dues[2] + 5,))
        con.execute("UPDATE runs SET ok = 0, note = 'Plex refused' WHERE job = 'file_tags' AND started_at = "
                    "(SELECT MAX(started_at) FROM runs WHERE job = 'file_tags')")
        con.execute("INSERT INTO runs (job, started_at, seconds, ok, counts, note, reason, undo) "
                    "VALUES ('playlist_save', ?, 1, 1, '{}', 'saved', 'Kept', '')", (now - DAY,))
    scheduler.set_enabled(owned, "recluster", False, "Not enough analysed yet")
    g = c6_gate.check(owned, now)
    by = {c["id"]: c for c in g["checks"]}
    assert not g["passed"]
    assert not by["jimbodj"]["passed"] and by["jimbodj"]["recent"][0]["job"] == "daily_mix"
    rows = {r["job"]: r for r in by["runs"]["rows"]}
    assert not rows["this_day"]["passed"] and rows["this_day"]["missing_n"] == 1
    assert not rows["file_tags"]["passed"] and rows["file_tags"]["failed"][0]["note"] == "Plex refused"
    assert rows["recluster"]["passed"] is None and rows["recluster"]["off"]["reason"] == "Not enough analysed yet"
    assert by["runs"]["off"] == ["recluster"]
    assert not by["log"]["passed"] and by["log"]["bare"][0]["missing"] == ["undo"]


def test_gate_before_the_copies(base):
    g = c6_gate.check(base)
    by = {c["id"]: c for c in g["checks"]}
    assert not g["passed"] and not by["owned"]["passed"]
    assert all(r["state"] == "not_copied" for r in by["owned"]["rows"])
    assert all(r["passed"] is False for r in by["runs"]["rows"])
    assert not by["log"]["passed"] and by["log"]["runs"] == 0


def test_gate_script_report():
    spec = importlib.util.spec_from_file_location("c6_gate_script", ROOT / "scripts" / "c6_gate.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    g = {"week": False, "passed": False, "checks": [
        {"id": "jimbodj", "passed": False, "newest": {"job": "stats", "label": "Rebuild the stats", "at": "2026-12-03"},
         "days": 1.0, "recent": [{"label": "Rebuild the stats", "at": "2026-12-03"}]},
        {"id": "owned", "passed": True, "rows": [{"cutover": "plex", "state": "owned", "jobs": ["sync"]}]},
        {"id": "runs", "passed": False, "rows": [
            {"job": "sync", "label": "Sync", "passed": False, "due": 7, "ran": 6, "missing": ["2026-12-01T09:00:00+00:00"],
             "failed": []},
            {"job": "recluster", "label": "Re-cluster", "passed": None,
             "off": {"env": False, "env_name": "TRAQFREQ_PLAYLIST_JOBS", "at": "2026-12-02", "reason": "Waiting"}}]},
        {"id": "log", "passed": True, "runs": 40, "jobs": 8, "bare": []}]}
    out = m.report(g)
    assert "Cut-over 6 gate" in out and "6 of 7 due times" in out and "missed 2026-12-01" in out
    assert "off (switched off 2026-12-02: Waiting)" in out and "ran this week: Rebuild the stats" in out
    assert out.endswith("NOT PASSED")


def test_threads_never_start_in_tests(owned):
    create_app(owned)
    assert not any(t.name == "traqfreq-scheduler" for t in threading.enumerate())
