"""T39, P6 cut-over 4: the six playlist jobs on traqfreq's copy (mixes, On this day, Keep fresh, re-clustering), each
saving through jimbo-dj's store.save and pushing through playlist_push as the switches say; undoing a run; when they
run; and cut-over 4's gate. Only against the fixture from scripts/make_fixture.py (``analyzer=True``: invented
embeddings) and the stand-in servers in push_fakes (httpx.MockTransport): never a real server."""

import datetime as dt
import hashlib
import importlib.util
import json
import sqlite3
import time
from dataclasses import replace
from zoneinfo import ZoneInfo

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from conftest import ROOT, _load_make_fixture
from push_fakes import FakeJellyfin, FakeNavidrome, FakePlex, calls
from traqfreq import c4_gate, own, playlist_jobs, playlist_push, playlist_writes, push_clients, scheduler
from traqfreq.app import create_app
from traqfreq.playlog import StepFailed, StepRefused
from traqfreq.settings import Settings
from traqfreq.vendor import clusters

REASON = "T39 test"
DENVER = ZoneInfo("America/Denver")
ENV = {"plex_url": "http://plex.test:32400", "plex_token": "plex-secret", "jellyfin_url": "http://jf.test",
       "jellyfin_key": "jf-secret", "jellyfin_user": "listener", "navidrome_url": "http://nd.test",
       "navidrome_user": "listener", "navidrome_password": "nd-secret"}
PLAYED = dt.date(2026, 11, 1)  # the fixture's listens are on 1 November 2026


@pytest.fixture
def fakes(monkeypatch):
    f = {"plex": FakePlex(), "jellyfin": FakeJellyfin(), "navidrome": FakeNavidrome()}
    monkeypatch.setattr(push_clients, "TRANSPORTS", {s: httpx.MockTransport(x.handler) for s, x in f.items()})
    return f


@pytest.fixture
def base(tmp_path):
    mf = _load_make_fixture()
    db = mf.build(tmp_path / "jimbodj.sqlite", analyzer=True)
    mf.load_snapshots(tmp_path / "data")
    return Settings(data_dir=tmp_path / "data", legacy_db=db, port=4492, host="127.0.0.1", tz="America/Denver", **ENV)


@pytest.fixture
def owned(base, fakes):
    own.copy(base.legacy_db, base.data_dir, "plex", REASON)
    own.copy(base.legacy_db, base.data_dir, "playlists", REASON)
    return base


def _lib(settings, sql, args=()):
    conn = sqlite3.connect(own.path(settings.data_dir))
    try:
        with conn:
            return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def _switch(s, ref, server, on):
    playlist_writes.set_switch(s, ref, server, on, REASON)


def _push(s, ref, server):
    p = playlist_push.preview(s, ref, server)
    return playlist_push.push(s, ref, server, REASON, p["digest"])


def _daily(s):
    return _lib(s, "SELECT id, kind, keys, updated_at, in_plex FROM saved_playlists WHERE title = '\U0001F3A7 Daily mix'")[0]


# --- before the copy, and the job connection ----------------------------------------------------------------------

def test_refused_before_the_copy(base, fakes):
    with pytest.raises(StepRefused, match="isn't owned"):
        playlist_jobs.run(base, "daily_mix", REASON)
    assert not own.path(base.data_dir).exists()  # a refusal before any copy writes nothing at all
    own.copy(base.legacy_db, base.data_dir, "plex", REASON)
    with pytest.raises(StepRefused, match="isn't owned"):
        playlist_jobs.run(base, "recluster", REASON)
    assert _lib(base, "SELECT job, ok FROM runs ORDER BY id DESC LIMIT 1")[0] == ("playlist_job_recluster", 0)
    on = replace(base, playlist_jobs=True)
    assert not any(scheduler.due(on, j, time.time() + 30 * 86400, 0) for j in playlist_jobs.JOBS)  # doesn't even try
    assert all(f.requests == [] for f in fakes.values())
    c = TestClient(create_app(base))
    assert c.post("/api/playlists/jobs/daily_mix", json={"reason": "x"}).status_code == 409
    assert c.get("/api/playlists/gate").status_code == 409
    assert c.get("/api/playlists/jobs").json()["owned"] is False


def test_needs_a_reason_and_a_known_job(owned):
    with pytest.raises(StepRefused, match="reason"):
        playlist_jobs.run(owned, "daily_mix", " ")
    with pytest.raises(playlist_writes.BadRequest):
        playlist_jobs.run(owned, "hourly_mix", REASON)


def test_the_job_connection_reads_jimbo_dj_and_writes_only_the_copy(owned):
    t0 = time.time()
    con = playlist_jobs._job_con(owned, "playlist_job_daily_mix", t0, REASON)
    try:
        # features and embeddings are still jimbo-dj's (cut-over 3 not copied): read through a view
        assert con.execute("SELECT COUNT(*) FROM features").fetchone()[0] == 3
        assert con.execute("SELECT type FROM sqlite_temp_master WHERE name = 'embeddings'").fetchone()[0] == "view"
        with pytest.raises(sqlite3.Error):
            con.execute("DELETE FROM features")
        with pytest.raises(sqlite3.Error):
            con.execute("DELETE FROM jd.features")  # attached mode=ro
        # traqfreq's own tables are main's
        assert con.execute("SELECT COUNT(*) FROM saved_playlists").fetchone()[0] == 10
    finally:
        con.close()


# --- the mixes ------------------------------------------------------------------------------------------------------

def test_daily_mix_saves_and_pushes_only_where_switched_on(owned, fakes):
    plex, jf, nd = fakes["plex"], fakes["jellyfin"], fakes["navidrome"]
    before_db = hashlib.sha256(owned.legacy_db.read_bytes()).hexdigest()
    r = playlist_jobs.run(owned, "daily_mix", REASON, today=PLAYED)
    assert r["ok"] and r["saved"] == [4]
    pid, kind, keys, _upd, in_plex = _daily(owned)
    assert kind == "mix" and in_plex == 1 and sorted(json.loads(keys)) == [101, 103]  # the analysed tracks
    assert [p["server"] for p in r["pushed"]] == ["plex"] and r["pushed"][0]["action"] == "updated"
    assert sorted(plex.keys(9002)) == [101, 103]  # jimbo-dj's Daily mix in Plex, replaced in place
    assert not calls(jf, "POST", "DELETE") and not calls(nd, "createPlaylist", "updatePlaylist", "deletePlaylist")
    mix = _lib(owned, "SELECT kind, period, pushed_at, push_result FROM mixes ORDER BY id DESC LIMIT 1")[0]
    assert mix[:2] == ("daily", "2026-11-01") and mix[2] and json.loads(mix[3])["pushed"] == ["plex"]
    log = playlist_writes.log(owned, "daily-mix")["entries"]
    assert [e["action"] for e in log[:2]] == ["push", "save"] and "Daily mix" in log[0]["reason"]
    run = _lib(owned, "SELECT job, ok, counts, undo, reason FROM runs WHERE job = 'playlist_job_daily_mix'")[-1]
    counts = json.loads(run[2])
    assert run[1] == 1 and run[4] == REASON and counts["log_ids"] == [log[1]["id"], log[0]["id"]]
    assert f"/api/playlists/jobs/runs/{r['run_id']}/undo" in run[3]
    assert hashlib.sha256(owned.legacy_db.read_bytes()).hexdigest() == before_db  # jimbo-dj's file untouched

    # Navidrome switched on: the next run makes it there too; NaviBeat's own "🎧 Daily mix" stays untouched
    nd.lists.clear()
    _switch(owned, "daily-mix", "navidrome", True)
    r = playlist_jobs.run(owned, "daily_mix", REASON, today=PLAYED)
    assert sorted(p["server"] for p in r["pushed"]) == ["navidrome", "plex"]
    assert [p["name"] for p in nd.lists.values()] == ["\U0001F3A7 Daily mix"]
    assert not calls(jf, "POST", "DELETE")  # Jellyfin's switch is off: nothing pushed there


def test_a_push_a_server_refuses_is_named_and_the_rest_go_on(owned, fakes):
    _switch(owned, "daily-mix", "navidrome", True)  # Navidrome already has NaviBeat's own "🎧 Daily mix"
    r = playlist_jobs.run(owned, "daily_mix", REASON, today=PLAYED)
    assert not r["ok"] and [p["server"] for p in r["pushed"]] == ["plex"]
    assert r["failed"][0]["server"] == "navidrome" and "traqfreq didn't make" in r["failed"][0]["why"]
    assert fakes["navidrome"].lists["nb1"]["songs"] == ["b1"]
    counts = json.loads(_lib(owned, "SELECT counts FROM runs WHERE job = 'playlist_job_daily_mix'")[-1][0])
    assert counts["push_failed"] == 1 and counts["push_failures"][0]["server"] == "navidrome"


def test_not_set_up_waits(owned, fakes):
    from dataclasses import replace

    s = replace(owned, jellyfin_user=None)
    _switch(s, "daily-mix", "jellyfin", True)
    r = playlist_jobs.run(s, "daily_mix", REASON, today=PLAYED)
    assert r["skipped"][0]["server"] == "jellyfin" and "TRAQFREQ_JELLYFIN_USER" in r["skipped"][0]["why"]
    assert not calls(fakes["jellyfin"], "POST")
    assert any(row["server"] == "jellyfin" for row in playlist_push.due(s)["rows"])  # still waiting


def test_weekly_and_dig(owned, fakes):
    r = playlist_jobs.run(owned, "weekly_mix", REASON, today=PLAYED)
    assert r["ok"] and r["counts"]["period"] == "2026-W44"
    row = _lib(owned, "SELECT kind, in_plex FROM saved_playlists WHERE title = '\U0001F3A7 Weekly mix'")[0]
    assert row == ("mix", 1)  # a new weekly mix starts in Plex, as in jimbo-dj, and traqfreq's switch with it
    assert _lib(owned, "SELECT \"on\", set_by FROM playlist_servers s JOIN saved_playlists p ON p.id = s.playlist_id "
                       "WHERE p.title = '\U0001F3A7 Weekly mix' AND s.server = 'plex'")[0] == (1, "traqfreq")
    assert fakes["plex"].by_title("\U0001F3A7 Weekly mix")
    d = playlist_jobs.run(owned, "dig_mix", REASON, today=PLAYED)  # every analysed track has been played
    assert d["ok"] and d["saved"] == [] and "nothing saved" in d["note"]
    assert not _lib(owned, "SELECT 1 FROM mixes WHERE kind = 'dig'")


def test_undo_a_run(owned, fakes):
    plex = fakes["plex"]
    before = _daily(owned)
    before_plex = plex.keys(9002)
    r = playlist_jobs.run(owned, "daily_mix", REASON, today=PLAYED)
    mid = r["counts"]["mix_ids"][0]
    u = playlist_jobs.undo_run(owned, r["run_id"], "put it back")
    assert sorted(u["undone"], reverse=True) == u["undone"] and len(u["undone"]) == 2
    assert plex.keys(9002) == before_plex
    assert _daily(owned) == before
    assert not _lib(owned, "SELECT 1 FROM mixes WHERE id = ?", (mid,))
    with pytest.raises(StepRefused, match="already undone"):
        playlist_jobs.undo_run(owned, r["run_id"], "again")
    with pytest.raises(playlist_writes.NotFound):
        playlist_jobs.undo_run(owned, 99_999, "no such run")


def test_undo_stops_at_a_newer_change(owned, fakes):
    r = playlist_jobs.run(owned, "daily_mix", REASON, today=PLAYED)
    playlist_jobs.run(owned, "daily_mix", REASON, today=PLAYED + dt.timedelta(days=1))
    with pytest.raises(StepRefused, match="newer"):
        playlist_jobs.undo_run(owned, r["run_id"], "too early")


# --- On this day and Keep fresh ---------------------------------------------------------------------------------------

def test_this_day(owned, fakes):
    r = playlist_jobs.run(owned, "this_day", REASON, today=PLAYED)
    assert r["ok"] and r["counts"]["tracks"] > 0
    row = _lib(owned, "SELECT kind, source, in_plex FROM saved_playlists WHERE title = '\U0001F3A7 On this day'")[0]
    assert row[0] == "mix" and json.loads(row[1]) == {"mix": "this_day", "month": 11, "day": 1} and row[2] == 0
    assert r["pushed"] == []  # new and every switch off: nothing pushed
    r = playlist_jobs.run(owned, "this_day", REASON, today=dt.date(2026, 3, 3))
    assert r["ok"] and r["counts"]["tracks"] == 0 and "nothing saved" in r["note"]


def test_refresh(owned, fakes):
    from traqfreq.vendor import db, refresh

    w = db.connect(own.path(owned.data_dir))
    try:
        refresh.set_every(w, 1, "daily")  # 🧭 Night lines: a rules tree (in Plex)
        refresh.set_every(w, 7, "weekly")  # 🔁 More like Westkreuz: a Radio, remade by Radio (T48 vendored more_like)
    finally:
        w.close()
    r = playlist_jobs.run(owned, "refresh", REASON, today=PLAYED)
    assert r["ok"] and r["counts"]["due"] == 2 and r["counts"]["refreshed"] == 2 and r["counts"]["failed"] == 0
    assert "refresh_failures" not in r["counts"]
    assert r["counts"]["refreshed_before"] == {"1": None, "7": None}
    assert [(p["server"], p["title"]) for p in r["pushed"]] == [
        ("plex", "\U0001F9ED Night lines"), ("plex", "\U0001F501 More like Westkreuz")]
    assert _lib(owned, "SELECT refreshed FROM saved_playlists WHERE id = 1")[0][0] == "2026-11-01"
    assert "Refreshed today (2026-11-01)" in _lib(owned, "SELECT summary FROM saved_playlists WHERE id = 1")[0][0]
    again = playlist_jobs.run(owned, "refresh", REASON, today=PLAYED)
    assert again["counts"]["due"] == 0  # both done for today
    playlist_jobs.undo_run(owned, again["run_id"], "nothing changed")
    playlist_jobs.undo_run(owned, r["run_id"], "back")
    assert _lib(owned, "SELECT refreshed FROM saved_playlists WHERE id IN (1, 7)") == [(None,), (None,)]


# --- re-clustering ---------------------------------------------------------------------------------------------------

def _fit(labels):
    def fit(index, min_cluster_size=80, progress=None):
        lab = np.array([labels.get(int(k), -1) for k in index.keys])
        return lab, np.full(len(lab), 0.9), {"min_cluster_size": min_cluster_size, "min_samples": 10,
                                             "method": "eom", "tried": []}
    return fit


def test_recluster_waits_for_the_analyzer(owned, fakes):
    r = playlist_jobs.run(owned, "recluster", REASON)
    assert r["ok"] and r["counts"]["skipped"] == 1 and "skipped" in r["note"]
    assert _lib(owned, "SELECT value FROM meta WHERE key = 'cluster_run'")[0][0] == "1"


def test_recluster_saves_clusters_and_takes_gone_ones_off(owned, fakes, monkeypatch):
    plex, jf = fakes["plex"], fakes["jellyfin"]
    for server in ("plex", "jellyfin"):
        _switch(owned, "quiet-engines", server, True)
        _push(owned, "quiet-engines", server)
    assert plex.by_title("\U0001FAA9 Quiet Engines") and any(p["name"] == "\U0001FAA9 Quiet Engines"
                                                             for p in jf.lists.values())
    monkeypatch.setattr(playlist_jobs, "CLUSTER_SIZE", 0)  # the fixture has 2 analysed tracks
    monkeypatch.setattr(clusters, "fit", _fit({101: 0}))  # 103 fits nowhere now: Quiet Engines is gone
    r = playlist_jobs.run(owned, "recluster", REASON, force=True)
    assert r["ok"] and r["counts"]["clusters"] == 1 and r["counts"]["gone"] == 1 and r["counts"]["switched_off"] == 2
    new_run = r["counts"]["cluster_run"]
    assert new_run["before"] == 1 and _lib(owned, "SELECT value FROM meta WHERE key = 'cluster_run'")[0][0] == str(
        new_run["after"])
    stale = _lib(owned, "SELECT stale, stale_in_plex, in_plex FROM saved_playlists WHERE title = '\U0001FAA9 Quiet Engines'")
    assert stale == [(1, 1, 0)]
    assert sorted(p["server"] for p in r["pushed"] if p["action"] == "removed") == ["jellyfin", "plex"]
    assert not plex.by_title("\U0001FAA9 Quiet Engines")
    assert not any(p["name"] == "\U0001FAA9 Quiet Engines" for p in jf.lists.values())
    assert plex.lists[7000]["title"] == "My own mix"  # never one someone else made
    new = _lib(owned, "SELECT title, kind FROM saved_playlists WHERE kind = 'cluster' AND stale = 0")
    assert len(new) == 1 and new[0][0].startswith("\U0001FAA9 ")

    u = playlist_jobs.undo_run(owned, r["run_id"], "back to the old clusters")
    assert u["undone"]
    assert _lib(owned, "SELECT value FROM meta WHERE key = 'cluster_run'")[0][0] == "1"
    assert plex.by_title("\U0001FAA9 Quiet Engines")  # put back on Plex and Jellyfin by the push undos
    assert _lib(owned, "SELECT stale FROM saved_playlists WHERE title = '\U0001FAA9 Quiet Engines'")[0][0] == 0


def test_a_collapsed_grouping_keeps_the_clusters(owned, fakes, monkeypatch):
    def collapsed(index, min_cluster_size=80, progress=None):
        raise clusters.RunRejected("every setting collapsed (eom 1: only 1 cluster). The current clusters are kept.")
    monkeypatch.setattr(playlist_jobs, "CLUSTER_SIZE", 0)  # the fixture has 2 analysed tracks
    monkeypatch.setattr(clusters, "fit", collapsed)
    with pytest.raises(StepFailed, match="Kept the current clusters"):
        playlist_jobs.run(owned, "recluster", REASON, force=True)
    assert _lib(owned, "SELECT ok FROM runs WHERE job = 'playlist_job_recluster'")[-1][0] == 0
    assert _lib(owned, "SELECT value FROM meta WHERE key = 'cluster_run'")[0][0] == "1"


# --- when they run ---------------------------------------------------------------------------------------------------

def test_scheduled_at_jimbo_dj_times(owned, fakes):
    copied = own.record(owned.data_dir, "playlists")["copied_at"]
    on = replace(owned, playlist_jobs=True)
    due = lambda now, since: [j for j in playlist_jobs.JOBS if scheduler.due(on, j, now, since)]  # noqa: E731
    assert due(copied + 60, copied - 86400) == []  # the copy doesn't set them off
    later = time.time() + 8 * 86400
    assert due(later, copied) == list(playlist_jobs.JOBS)
    out = scheduler.run_due(on, later, copied)
    assert [o["job"] for o in out] == [j for j in scheduler.ORDER if j in playlist_jobs.JOBS]  # jimbo-dj's order
    reasons = {r[0]: r[1] for r in _lib(owned, "SELECT job, reason FROM runs WHERE job LIKE 'playlist_job_%'")}
    assert reasons["playlist_job_daily_mix"] == "Scheduled: Daily mix (Every day at 06:00)"
    assert reasons["playlist_job_recluster"].startswith("Scheduled: Re-cluster the library (Every Sun at 04:00)")
    assert due(later + 1, copied) == []  # each ran: none due again until its time
    st = TestClient(create_app(owned)).get("/api/playlists/jobs").json()
    assert st["owned"] and [j["id"] for j in st["jobs"]] == list(playlist_jobs.JOBS)
    assert st["jobs"][0]["env"] == "SCHEDULE_DAILY_MIX" and st["jobs"][0]["last"]["job"] == "playlist_job_daily_mix"


def test_settings_switch():
    assert Settings.from_env({}).playlist_jobs is True
    assert Settings.from_env({"TRAQFREQ_PLAYLIST_JOBS": "off"}).playlist_jobs is False
    s = Settings(data_dir=ROOT, legacy_db=None, port=1, host="x")
    assert s.playlist_jobs is False and s.scheduler is False and scheduler.start(s) is False  # tests never start it


# --- the API and the command -----------------------------------------------------------------------------------------

def test_api_and_command(owned, fakes, monkeypatch):
    c = TestClient(create_app(owned))
    r = c.post("/api/playlists/jobs/daily_mix", json={"reason": REASON})
    assert r.status_code == 200 and r.json()["ok"]
    assert c.post("/api/playlists/jobs/hourly", json={"reason": REASON}).status_code == 400
    assert c.post("/api/playlists/jobs/daily_mix", json={}).status_code == 409  # no reason
    u = c.post(f"/api/playlists/jobs/runs/{r.json()['run_id']}/undo", json={"reason": "undo"})
    assert u.status_code == 200 and u.json()["undid"] == r.json()["run_id"]
    assert c.post("/api/playlists/jobs/runs/99999/undo", json={"reason": "x"}).status_code == 404

    for k, v in {"TRAQFREQ_DATA_DIR": str(owned.data_dir), "TRAQFREQ_LEGACY_DB": str(owned.legacy_db),
                 "TZ": "America/Denver"}.items():
        monkeypatch.setenv(k, v)
    assert own.main(["job", "this_day", "--reason", REASON]) == 0
    assert own.main(["jobs"]) == 0
    run_id = _lib(owned, "SELECT id FROM runs WHERE job = 'playlist_job_this_day'")[-1][0]
    assert own.main(["job-undo", str(run_id), "--reason", REASON]) == 0
    assert own.main(["job", "daily_mix", "--reason", " "]) == 1


# --- the gate --------------------------------------------------------------------------------------------------------

def _script():
    spec = importlib.util.spec_from_file_location("c4_gate_script", ROOT / "scripts/c4_gate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _gate_now(s):
    return own.record(s.data_dir, "playlists")["copied_at"] + 8.5 * 86400


def _at(s, after_run: int, after_log: int, ts: float) -> None:
    """Move what ran since (runs, the playlist log, the switches' pushes) to ``ts``: a simulated day."""
    _lib(s, "UPDATE runs SET started_at = ? WHERE id > ?", (ts, after_run))
    _lib(s, "UPDATE playlist_log SET at = ? WHERE id > ?", (ts, after_log))
    _lib(s, "UPDATE playlist_servers SET pushed_at = ? WHERE pushed_at IS NOT NULL", (ts,))


def _marks(s):
    return (_lib(s, "SELECT COALESCE(MAX(id), 0) FROM runs")[0][0],
            _lib(s, "SELECT COALESCE(MAX(id), 0) FROM playlist_log")[0][0])


def _week(s, fakes):
    """Seven days of jobs at their times, the daily mix on all three servers; one push undone and redone."""
    fakes["navidrome"].lists.clear()
    for server in ("jellyfin", "navidrome"):
        _switch(s, "daily-mix", server, True)
    today = dt.datetime.fromtimestamp(_gate_now(s), DENVER).date()
    for i in range(7, 0, -1):
        d = today - dt.timedelta(days=i)
        r0, l0 = _marks(s)
        jobs = ["refresh", "this_day", "daily_mix"] + (["weekly_mix", "dig_mix", "recluster"] if i == 7 else [])
        for j in jobs:
            playlist_jobs.run(s, j, playlist_jobs.SCHEDULED.format(label=playlist_jobs.LABEL[j], when="test"), today=d)
        if i == 3:  # one push undone and redone on the stand-ins
            e = next(x for x in playlist_writes.log(s, "daily-mix")["entries"] if x["action"] == "push"
                     and x["server"] == "jellyfin")
            playlist_writes.undo(s, e["id"], "gate: undo one push")
            _push(s, "daily-mix", "jellyfin")
        _at(s, r0, l0, dt.datetime(d.year, d.month, d.day, 6, 0, tzinfo=DENVER).timestamp())


def test_a_week_passes(owned, fakes):
    _week(owned, fakes)
    g = c4_gate.check(owned, now=_gate_now(owned))
    assert g["passed"] and g["week"], json.dumps(g, indent=1, default=str)
    by = {c["id"]: c for c in g["checks"]}
    assert [r["passed"] for r in by["jobs"]["rows"]] == [True] * 6
    assert {r["server"]: len(r["days"]) for r in by["servers"]["rows"]} == {"plex": 7, "jellyfin": 7, "navidrome": 7}
    assert by["switches"]["wrong"] == 0 and by["undo"]["redone"] >= 1 and by["undo"]["without_undo"] == 0
    assert by["p5"]["passed"] is None
    text = _script().report(g)
    assert "PASSED" in text and "NOT PASSED" not in text
    c = TestClient(create_app(owned))
    assert c.get("/api/playlists/gate").json()["cutover"] == "playlists"


def test_a_week_on_plex_alone_passes(owned, fakes):
    # Jellyfin and Navidrome are backups of Plex, never pushed to (2026-12-17): with no mix on, they're not required
    _week(owned, fakes)
    for server in ("jellyfin", "navidrome"):
        _switch(owned, "daily-mix", server, False)
    by = {c["id"]: c for c in c4_gate.check(owned, now=_gate_now(owned))["checks"]}
    rows = {r["server"]: r for r in by["servers"]["rows"]}
    assert by["servers"]["passed"] and rows["plex"]["used"] and len(rows["plex"]["days"]) == 7
    assert rows["jellyfin"]["used"] is False and rows["jellyfin"]["passed"] and rows["jellyfin"]["missing"] == []
    assert "jellyfin: no mix switched on, not used" in _script().report(c4_gate.check(owned, now=_gate_now(owned)))
    # no server in use at all isn't a pass
    _switch(owned, "daily-mix", "plex", False)
    _lib(owned, "UPDATE playlist_servers SET \"on\" = 0")
    assert not {c["id"]: c for c in c4_gate.check(owned, now=_gate_now(owned))["checks"]}["servers"]["passed"]


def test_what_fails(owned, fakes):
    g = c4_gate.check(owned, now=time.time())
    by = {c["id"]: c for c in g["checks"]}
    assert not g["passed"] and not by["week"]["passed"] and not by["jobs"]["passed"]
    assert {r["server"]: r["mixes_on"] for r in by["servers"]["rows"]} == {"plex": 1, "jellyfin": 0, "navidrome": 0}
    assert not by["undo"]["passed"]  # nothing undone and redone yet
    # a push that went against its switch shows in check 4
    _push(owned, "daily-mix", "plex")
    _lib(owned, "UPDATE playlist_log SET before = json_set(before, '$.switch.on', 0) WHERE action = 'push'")
    by = {c["id"]: c for c in c4_gate.check(owned)["checks"]}
    assert by["switches"]["wrong"] == 1 and not by["switches"]["passed"]
    assert "NOT PASSED" in _script().report(c4_gate.check(owned))
