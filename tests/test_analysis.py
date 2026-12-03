"""T35, P6 cut-over 3: the analyzer's copy (embeddings by count and length(vec) sums), its queue and its endpoints.
Only against the fixture from scripts/make_fixture.py with ``analyzer=True`` (invented rows)."""

import base64
import datetime as dt
import hashlib
import json
import sqlite3
import struct
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from traqfreq import analysis, own
from traqfreq.app import create_app
from traqfreq.playlog import StepRefused
from traqfreq.settings import Settings
from traqfreq.vendor import analyzer_control

from conftest import _load_make_fixture

AN = own.CUTOVERS["analysis"]
REASON = "T35 test"


def _digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture
def an_db(tmp_path):
    return _load_make_fixture().build(tmp_path / "jimbodj.sqlite", analyzer=True)


@pytest.fixture
def settings(an_db, tmp_path):
    return Settings(data_dir=tmp_path / "data", legacy_db=an_db, port=4492, host="127.0.0.1", tz="America/Denver")


@pytest.fixture
def plex_owned(settings):
    own.copy(settings.legacy_db, settings.data_dir, "plex", REASON)
    return settings


@pytest.fixture
def owned(plex_owned):
    own.copy(plex_owned.legacy_db, plex_owned.data_dir, "analysis", REASON)
    return plex_owned


@pytest.fixture
def client(owned):
    return TestClient(create_app(owned))


def _emb(dim, dtype="float32", v=0.5):
    raw = struct.pack(f"<{dim}{'e' if dtype == 'float16' else 'f'}", *([v] * dim))
    return {"dim": dim, "dtype": dtype, "b64": base64.b64encode(raw).decode()}


def _result(rk, **kw):
    return {"rating_key": rk, "version": 2, "plex_path": f"/music/x/{rk}.flac", "file_size": 1000, "status": "ok",
            "seconds": 3.2, "host": "mini", "features": {"bpm": 120.0, "camelot": "8A", "moods": {"happy": 0.4}},
            "embeddings": {"clap": _emb(512), "effnet": _emb(1280)}, **kw}


def _runs(s, job=None):
    return own.runs(s.data_dir, 50, job)


# --- the copy ---------------------------------------------------------------------------------------------------
def test_copy_needs_plex_and_jimbodjs_tables(settings, legacy_db):
    with pytest.raises(own.CutoverError, match="needs the plex cut-over owned first"):
        own.copy(settings.legacy_db, settings.data_dir, "analysis", REASON)
    own.copy(legacy_db, settings.data_dir, "plex", REASON)  # the plain fixture: no embeddings, no retagged
    with pytest.raises(own.CutoverError, match="not in jimbo-dj's database: embeddings, retagged"):
        own.copy(legacy_db, settings.data_dir, "analysis", REASON)
    log = own.status(settings.data_dir)["log"]
    assert [e["action"] for e in log[:2]] == ["refused", "copied"] and log[2]["action"] == "refused"


def test_copy_checks_embeddings_by_count_and_length(plex_owned):
    s = plex_owned
    before = _digest(s.legacy_db)
    rec = own.copy(s.legacy_db, s.data_dir, "analysis", REASON)
    assert _digest(s.legacy_db) == before and rec["state"] == own.OWNED
    src = sqlite3.connect(s.legacy_db)
    for t in AN.tables:
        n = src.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        assert n and rec["check"]["tables"][t]["jimbodj"] == rec["check"]["tables"][t]["traqfreq"] == n
        assert rec["check"]["tables"][t]["only_jimbodj"] == rec["check"]["tables"][t]["only_traqfreq"] == 0
    by = rec["check"]["tables"]["embeddings"]["by"]
    assert by["clap"]["jimbodj"] == by["clap"]["traqfreq"] == {"rows": 3, "bytes": 3 * 512 * 4}
    assert by["genre400"]["traqfreq"] == {"rows": 1, "bytes": 400 * 2}
    assert rec["check"]["measures"]["analysed"] == {"jimbodj": 3, "traqfreq": 3}
    assert rec["check"]["measures"]["errors"] == {"jimbodj": 1, "traqfreq": 1}
    assert rec["check"]["measures"]["versions"]["traqfreq"] == "1:1 2:3"
    assert set(rec["check"]["meta"]) == set(AN.meta)
    assert rec["check"]["meta"]["analyzer_settings"]["traqfreq"] == rec["check"]["meta"]["analyzer_settings"]["jimbodj"]
    assert rec["stamp"]["last_analyzed_at"] == src.execute("SELECT MAX(analyzed_at) FROM analysis").fetchone()[0]
    assert "max_listen_id" not in rec["stamp"] and "last_sync" not in rec["stamp"]  # plex's marks stay plex's
    # the reading connection reads traqfreq's copy, blobs and all
    conn = own.reader(s.legacy_db, s.data_dir)
    assert conn.execute("SELECT SUM(length(vec)) FROM embeddings").fetchone()[0] == \
        src.execute("SELECT SUM(length(vec)) FROM embeddings").fetchone()[0]
    assert "own" in [r[1] for r in conn.execute("PRAGMA database_list")]
    assert own.switch_off(s.legacy_db, own.record(s.data_dir, "analysis"))["clean"]


def test_blob_check_sees_a_changed_blob(owned):
    lib = own.connect(owned.data_dir)
    from traqfreq import legacy
    legacy.attach(lib, owned.legacy_db, "legacy")
    lib.execute("UPDATE main.embeddings SET vec = substr(vec, 1, 100) WHERE rating_key = 101 AND kind = 'clap'")
    by = own._blob_check(lib, "embeddings", "kind", "vec")
    assert by["clap"]["jimbodj"]["bytes"] - by["clap"]["traqfreq"]["bytes"] == 512 * 4 - 100
    assert by["effnet"]["jimbodj"] == by["effnet"]["traqfreq"]


def test_switch_off_and_rollback(owned):
    s = owned
    src = sqlite3.connect(s.legacy_db)  # the fixture file: jimbo-dj's analyzer left on by mistake
    with src:
        src.execute("INSERT INTO analysis (rating_key, version, status, analyzed_at, host) "
                    "VALUES (104, 2, 'ok', 1893456000, 'mini')")
    so = own.switch_off(s.legacy_db, own.record(s.data_dir, "analysis"))
    assert not so["clean"] and so["missed"] == 1 and so["marks"]["last_analyzed_at"]["moved"]
    row = next(t for t in so["tables"] if t["table"] == "analysis")
    assert row["examples"][0]["rating_key"] == 104
    rec = own.rollback(s.data_dir, "analysis", REASON)
    assert rec["state"] == own.ROLLED_BACK
    conn = own.reader(s.legacy_db, s.data_dir)  # reads go back to jimbo-dj's copy (now 5 analysis rows)
    assert conn.execute("SELECT COUNT(*) FROM analysis").fetchone()[0] == 5
    with pytest.raises(StepRefused, match="isn't owned"):
        analysis.todo(s, 2)


# --- refused before the copy --------------------------------------------------------------------------------------
def test_refused_before_the_copy(plex_owned):
    s = plex_owned
    c = TestClient(create_app(s))
    for method, url, body in (("get", "/api/analysis/todo?version=2", None),
                              ("post", "/api/analysis/results", [_result(104)]),
                              ("post", "/api/analysis/heartbeat", {"done": 1}),
                              ("post", "/api/analysis/agent", {"host": "mini", "running": False}),
                              ("post", "/api/analysis/start", {"reason": REASON}),
                              ("post", "/api/analysis/stop", {"reason": REASON}),
                              ("put", "/api/analysis/settings", {"workers": 3, "reason": REASON}),
                              ("put", "/api/analysis/pause", {"paused": True, "reason": REASON})):
        r = c.request(method, url, json=body)
        assert r.status_code == 409 and "isn't owned by traqfreq" in r.json()["detail"], url
    lib = sqlite3.connect(own.path(s.data_dir))
    assert lib.execute("SELECT name FROM sqlite_master WHERE name = 'analysis'").fetchone() is None
    # the people's calls are logged as refused; the agent's 20-second polls aren't
    assert {r["job"] for r in _runs(s)} == {"analysis_start", "analysis_stop", "analysis_settings", "analysis_pause"}
    assert all(not r["ok"] and r["undo"] == analysis.NOTHING for r in _runs(s))
    # reads work, from jimbo-dj's copy
    ctl = c.get("/api/analysis/control").json()
    assert ctl["owner"] == "jimbo-dj" and ctl["settings"]["workers"] == 2
    # T36: how the agent is pointed here (jimbo-dj's install script unchanged: one .env line)
    assert ctl["point_agent"] == {"env": "JIMBODJ_API", "url": "http://localhost:4492",
                                  "line": "JIMBODJ_API=http://localhost:4492", "back": "http://localhost:4490",
                                  "log": "~/jimbo-dj-agent.log"}
    assert c.get("/api/analysis/status").json()["analysed"] == 3


# --- the queue and results ----------------------------------------------------------------------------------------
def test_queue(client):
    r = client.get("/api/analysis/todo", params={"version": 2}).json()
    # 102 (version 1) and 104 (never analysed); 103 was only retagged; 105's error waits for a retry; 106 is removed
    assert r["remaining"] == 2 and [t["rating_key"] for t in r["tracks"]] == [104, 102]  # played first
    assert client.get("/api/analysis/todo", params={"version": 2, "retry_errors": True}).json()["remaining"] == 3
    assert client.get("/api/analysis/todo", params={"version": 2, "limit": 0}).json()["tracks"] == []
    assert client.get("/api/analysis/todo", params={"version": 2, "order": "loudest"}).status_code == 400


def test_results_stored_logged_and_all_or_none(client, owned):
    before = _digest(owned.legacy_db)
    bad = _result(102, embeddings={"clap": {**_emb(512), "dim": 511}})
    r = client.post("/api/analysis/results", json=[_result(104), bad])
    assert r.status_code == 400 and "doesn't match dim" in r.json()["detail"]
    lib = sqlite3.connect(own.path(owned.data_dir))
    assert lib.execute("SELECT COUNT(*) FROM analysis WHERE rating_key = 104").fetchone()[0] == 0  # none of it
    assert client.post("/api/analysis/results", json=[{"rating_key": 104, "version": 2, "status": "ok",
                                                       "embeddings": {"mfcc": _emb(4)}}]).status_code == 400
    r = client.post("/api/analysis/results",
                    json=[_result(104), _result(102), _result(105, status="error", error="still broken")])
    assert r.status_code == 200 and r.json()["saved"] == 2 and r.json()["errors"] == 1
    assert lib.execute("SELECT plex_path, file_size, host FROM analysis WHERE rating_key = 104").fetchone() == \
        ("/music/x/104.flac", 1000, "mini")
    assert lib.execute("SELECT moods FROM features WHERE rating_key = 104").fetchone()[0] == '{"happy": 0.4}'
    assert lib.execute("SELECT kind, dim, length(vec) FROM embeddings WHERE rating_key = 104 ORDER BY kind").fetchall() \
        == [("clap", 512, 2048), ("effnet", 1280, 5120)]
    # every number shows its rows: each track and what it had before
    log = client.get("/api/analysis/log").json()["batches"]
    assert len(log) == 1 and log[0]["saved"] == 2 and log[0]["host"] == "mini"
    assert log[0]["tracks"] == [[104, "ok", 2, None, None], [102, "ok", 2, 1, "ok"], [105, "error", 2, 2, "error"]]
    # the reading connection shows traqfreq's numbers; jimbo-dj's file is untouched
    st = client.get("/api/analysis/status").json()
    assert st["owner"] == "traqfreq" and st["analysed"] == 4 and st["errors"] == 1  # 101-104 ok, 105 error
    assert st["progress"]["remaining"] == 0
    assert _digest(owned.legacy_db) == before


# --- the agent, Start, Stop, the heartbeat --------------------------------------------------------------------------
def test_start_poll_heartbeat_stop_and_the_run(client, owned, monkeypatch):
    clock = iter(range(10_000))  # noon in Denver, outside the nightly window, a second a call
    noon = dt.datetime(2026, 11, 6, 12, 0, tzinfo=ZoneInfo("America/Denver")).timestamp()
    monkeypatch.setattr(analyzer_control.time, "time", lambda: noon + next(clock))
    assert client.post("/api/analysis/start", json={}).status_code == 409  # a reason is required
    ctl = client.post("/api/analysis/start", json={"reason": REASON}).json()
    assert ctl["start_requested"] and ctl["owner"] == "traqfreq"
    r = client.post("/api/analysis/agent", json={"host": "mini", "cpus": 8, "running": False}).json()
    assert r["start"] and r["reason"] == "manual" and r["args"] == ["--follow-settings", "--workers", "2"]
    started = analyzer_control.time.time()
    hb = client.post("/api/analysis/heartbeat", json={"run_id": "r1", "host": "mini", "state": "running", "done": 3,
                                                      "total": 2, "started_at": started}).json()
    assert hb == {"ok": True, "paused": False, "stop": False, "workers": 2}
    assert client.get("/api/analysis/control").json()["heartbeat"]["done"] == 3
    client.post("/api/analysis/results", json=[_result(104)])
    client.post("/api/analysis/stop", json={"reason": REASON})
    assert client.post("/api/analysis/heartbeat", json={"started_at": started}).json()["stop"] is True
    r = client.post("/api/analysis/agent", json={"host": "mini", "running": True, "run_started_at": started}).json()
    assert r["stop"] and not r["kill"]
    # the run ends: the agent sends how, once, with its next poll
    r = client.post("/api/analysis/agent", json={"host": "mini", "running": False, "last_run": {
        "exit": 0, "started_at": started, "ended_at": analyzer_control.time.time(), "tail": ["done"]}}).json()
    assert r["start"] is False
    runs = _runs(owned)
    assert [x["job"] for x in runs[:3]] == ["analysis_run", "analysis_stop", "analysis_start"]
    run = runs[0]
    assert run["ok"] and run["reason"] == "manual" and run["counts"]["saved"] == 1 and run["counts"]["batches"] == 1
    assert "finished" in run["note"] and run["undo"] == analysis.RUN_UNDO
    assert runs[2]["undo"].startswith("Stop: POST /api/analysis/stop")


def test_nightly_window_once(owned, monkeypatch):
    night = dt.datetime(2026, 11, 6, 3, 0, tzinfo=ZoneInfo("America/Denver")).timestamp()
    monkeypatch.setattr(analyzer_control.time, "time", lambda: night)
    r = analysis.agent(owned, {"host": "mini", "running": False})
    assert r["start"] and r["reason"] == "nightly" and "--stop-at" in r["args"]
    assert analysis.agent(owned, {"host": "mini", "running": False})["start"] is False  # once a window
    # a night with nothing left: no run, and why
    lib = sqlite3.connect(own.path(owned.data_dir))
    with lib:
        lib.execute("UPDATE analysis SET version = 2, plex_path = (SELECT plex_path FROM tracks t WHERE "
                    "t.rating_key = analysis.rating_key)")
        for rk in (104, 105):
            lib.execute("INSERT OR REPLACE INTO analysis (rating_key, version, plex_path, file_size, status, analyzed_at)"
                        " SELECT rating_key, 2, plex_path, file_size, 'ok', 1 FROM tracks WHERE rating_key = ?", (rk,))
    monkeypatch.setattr(analyzer_control.time, "time", lambda: night + 86400)
    assert analysis.agent(owned, {"host": "mini", "running": False})["start"] is False
    assert analysis.control_state(owned)["last_nightly"]["note"] == "nothing to analyse"


def test_settings_and_pause(client, owned):
    r = client.put("/api/analysis/settings", json={"workers": 4, "stop": "07:00", "reason": REASON})
    assert r.status_code == 200 and r.json()["settings"]["workers"] == 4 and r.json()["settings"]["stop"] == "07:00"
    run = _runs(owned, "analysis_settings")[0]
    assert run["counts"]["changed"] == {"workers": {"before": 2, "after": 4}, "stop": {"before": "08:00", "after": "07:00"}}
    assert json.loads(run["undo"].removeprefix("PUT /api/analysis/settings with ").rstrip(".")) == \
        {"workers": 2, "stop": "08:00"}
    assert client.put("/api/analysis/settings", json={"priority": "urgent", "reason": REASON}).status_code == 400
    assert client.put("/api/analysis/settings", json={"workers": 4}).status_code == 409  # no reason
    assert client.put("/api/analysis/pause", json={"paused": True, "hours": 2, "reason": REASON}).json()["paused"]
    assert client.get("/api/analysis/pause").json()["paused"]
    assert client.post("/api/analysis/heartbeat", json={}).json()["paused"] is True
    assert client.put("/api/analysis/pause", json={"paused": True, "hours": 9999, "reason": REASON}).status_code == 400
    assert _runs(owned, "analysis_pause")[0]["undo"] == 'PUT /api/analysis/pause with {"paused": false}.'
    # Start ends a pause, as in jimbo-dj, and says so
    client.post("/api/analysis/start", json={"reason": REASON})
    assert not client.get("/api/analysis/pause").json()["paused"]
    assert "ended the pause" in _runs(owned, "analysis_start")[0]["note"]


def test_command_copies_analysis(plex_owned, monkeypatch, capsys):
    monkeypatch.setenv("TRAQFREQ_DATA_DIR", str(plex_owned.data_dir))
    monkeypatch.setenv("TRAQFREQ_LEGACY_DB", str(plex_owned.legacy_db))
    assert own.main(["copy", "analysis", "--reason", REASON]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["state"] == "owned" and out["check"]["tables"]["embeddings"]["by"]["effnet"]["traqfreq"]["rows"] == 3
