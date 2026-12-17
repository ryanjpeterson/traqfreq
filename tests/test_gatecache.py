"""The gates' answers built once an hour (traqfreq.gatecache), on the fixture (invented rows)."""
from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient

from test_retire import jd, owned_all, settings  # noqa: F401 (their fixtures: every cut-over copied)
from traqfreq import gatecache, own, retire, store
from traqfreq.app import create_app
from traqfreq.settings import Settings

REASON = "test: the hourly gate answers"


def _app(legacy_db: Path, tmp_path: Path):
    s = Settings(data_dir=tmp_path / "data", legacy_db=legacy_db, port=4492, host="127.0.0.1")
    return s, create_app(s)


def test_no_thread_for_a_settings_made_in_code(legacy_db, tmp_path):
    s, app = _app(legacy_db, tmp_path)
    assert s.gate_cache is False and gatecache.start(app, s) is False
    assert Settings.from_env({}).gate_cache is True
    assert Settings.from_env({"TRAQFREQ_GATE_CACHE": "off"}).gate_cache is False


def test_kept_answers_are_served_until_a_change(legacy_db, tmp_path):
    s, app = _app(legacy_db, tmp_path)
    c = TestClient(app)
    # nothing kept yet: every gate is asked as before (409 before the copy), and nothing is kept by reading
    assert c.get("/api/cutovers/gate").status_code == 409
    assert gatecache.read(s.data_dir, "c1") is None
    own.copy(legacy_db, s.data_dir, "plex", REASON)
    built = gatecache.build(app, s)
    assert set(built) == {g for g, _ in gatecache.gates()}
    for gid, url in gatecache.gates():
        hit = gatecache.read(s.data_dir, gid)
        assert hit is not None, gid
        r = c.get(url)
        assert r.status_code == hit["status"], gid
        if hit["status"] == 200:
            body = r.json()
            assert body["cached"]["seconds"] == hit["seconds"]
            fresh = c.get(url, params={"fresh": 1}).json()
            assert "cached" not in fresh and fresh.get("passed") == body.get("passed"), gid
    # the kept answer stays as it was, whatever changed since, until a change clears it
    conn = store.connect(s.data_dir)
    with conn:
        conn.execute("UPDATE gate_cache SET value = json_set(value, '$.passed', 'kept') WHERE gate = 'c6'")
    conn.close()
    assert c.get("/api/jobs/gate").json()["passed"] == "kept"
    assert c.get("/api/jobs/gate", params={"fresh": 1}).json()["passed"] in (True, False)
    own.copy(legacy_db, s.data_dir, "playlists", REASON)  # a copy clears every kept answer
    assert gatecache.read(s.data_dir, "c6") is None
    assert "cached" not in c.get("/api/jobs/gate").json()


def test_a_kept_refusal_and_an_old_answer(legacy_db, tmp_path):
    s, app = _app(legacy_db, tmp_path)
    c = TestClient(app)
    own.copy(legacy_db, s.data_dir, "plex", REASON)
    gatecache.build(app, s)
    hit = gatecache.read(s.data_dir, "c4")  # playlists isn't copied: its gate is a refusal, kept as one
    assert hit["status"] == 409
    r = c.get("/api/playlists/gate")
    assert r.status_code == 409 and r.json()["detail"] == hit["value"]["detail"]
    # older than MAX_AGE (a stopped thread): not served, the gate is asked
    assert gatecache.read(s.data_dir, "c6", now=time.time() + gatecache.MAX_AGE + 1) is None


def test_records_and_the_retirement_ask_fresh(owned_all):
    app = create_app(owned_all)
    gatecache.build(app, owned_all)
    assert gatecache.read(owned_all.data_dir, "p8") is not None
    retire.record_gate(owned_all, "c7", REASON, None, accept=True)  # a record clears every kept answer
    assert gatecache.read(owned_all.data_dir, "p8") is None
    gatecache.build(app, owned_all)
    p8 = TestClient(app).get("/api/retire/gate").json()
    c7 = next(r for ch in p8["checks"] if ch["id"] == "gates" for r in ch["rows"] if r["id"] == "c7")
    assert "cached" in p8 and c7["accepted"] is True
    # the retirement's own answers are always asked now, never the kept ones
    conn = store.connect(owned_all.data_dir)
    with conn:
        conn.execute("UPDATE gate_cache SET value = json_set(value, '$.passed', json('true'))")
    conn.close()
    fresh = retire.gate_answers(app)
    assert all("cached" not in a for a in fresh.values())


def test_the_thread_builds_once_started(legacy_db, tmp_path, monkeypatch):
    s, app = _app(legacy_db, tmp_path)
    s = replace(s, gate_cache=True)
    own.copy(legacy_db, s.data_dir, "plex", REASON)
    monkeypatch.setattr(gatecache, "_state", {"started": False, "last": None})
    assert gatecache.start(app, s, first=0, every=3600) is True
    for _ in range(200):
        if gatecache._state["last"]:
            break
        time.sleep(0.05)
    assert gatecache._state["last"] and gatecache.read(s.data_dir, "c1") is not None
