"""T37, P6 cut-over 4: the playlists copy (with playlist_servers from jimbo-dj's in_plex), saving from the Junction,
the three switches and undo. Only against the fixture from scripts/make_fixture.py (invented rows)."""

import hashlib
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from traqfreq import own, playlist_writes
from traqfreq.app import create_app
from traqfreq.playlog import StepRefused
from traqfreq.settings import Settings

from conftest import _load_make_fixture

REASON = "T37 test"
TREE = "b=decade:2010s~10&b=decade:2020s~10&n=8"


@pytest.fixture
def db(tmp_path):
    return _load_make_fixture().build(tmp_path / "jimbodj.sqlite")


@pytest.fixture
def settings(db, tmp_path):
    return Settings(data_dir=tmp_path / "data", legacy_db=db, port=4492, host="127.0.0.1", tz="America/Denver")


@pytest.fixture
def owned(settings):
    own.copy(settings.legacy_db, settings.data_dir, "plex", REASON)
    own.copy(settings.legacy_db, settings.data_dir, "playlists", REASON)
    return settings


@pytest.fixture
def client(owned):
    return TestClient(create_app(owned))


def _legacy(db, sql, args=()):
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def _lib(settings, sql, args=()):
    conn = sqlite3.connect(own.path(settings.data_dir))
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


# --- the copy -------------------------------------------------------------------------------------------------

def test_copy_needs_plex_first(settings):
    with pytest.raises(own.CutoverError, match="plex cut-over owned first"):
        own.copy(settings.legacy_db, settings.data_dir, "playlists", REASON)


def test_copy_checks_counts_and_seeds_the_switches(settings, db):
    digest = hashlib.sha256(db.read_bytes()).hexdigest()
    own.copy(settings.legacy_db, settings.data_dir, "plex", REASON)
    rec = own.copy(settings.legacy_db, settings.data_dir, "playlists", REASON)
    assert rec["state"] == own.OWNED
    tables = rec["check"]["tables"]
    assert set(tables) == {"saved_playlists", "mixes", "cluster_runs", "clusters", "cluster_members", "bans"}
    for t, n in tables.items():
        assert n["jimbodj"] == n["traqfreq"] == _legacy(db, f'SELECT COUNT(*) FROM "{t}"')[0][0]
        assert n["only_jimbodj"] == n["only_traqfreq"] == 0
    m = rec["check"]["measures"]
    assert m["saved"] == {"jimbodj": 10, "traqfreq": 10} and m["in_plex"]["traqfreq"] == 3
    assert m["stored_tracks"]["jimbodj"] == m["stored_tracks"]["traqfreq"]
    assert rec["check"]["meta"]["cluster_run"] == {"jimbodj": "1", "traqfreq": "1"}
    seeded = rec["check"]["after_copy"]
    assert seeded["rows"] == seeded["playlists"] == 10 and seeded["on"] == seeded["in_plex"] == 3
    # every plex row is jimbo-dj's in_plex and plex_key, set by jimbo-dj; no Jellyfin or Navidrome rows yet
    rows = _lib(settings, 'SELECT playlist_id, server, "on", server_key, set_by FROM playlist_servers')
    legacy = {i: (p, k) for i, p, k in _legacy(db, "SELECT id, in_plex, plex_key FROM saved_playlists")}
    assert {r[1] for r in rows} == {"plex"} and {r[4] for r in rows} == {"jimbo-dj"}
    for pid, _s, on, key, _by in rows:
        assert (on, int(key) if key else None) == legacy[pid]
    assert "last_playlist_at" in rec["stamp"]
    assert hashlib.sha256(db.read_bytes()).hexdigest() == digest  # jimbo-dj's file untouched


def test_reader_and_switch_off(owned, db):
    conn = own.reader(owned.legacy_db, owned.data_dir)
    try:
        assert conn.execute("SELECT COUNT(*) FROM playlist_servers").fetchone()[0] == 10
        assert conn.execute("SELECT COUNT(*) FROM saved_playlists").fetchone()[0] == 10
    finally:
        conn.close()
    rec = own.record(owned.data_dir, "playlists")
    assert own.switch_off(db, rec)["clean"]
    # a jimbo-dj push after the switch-off (pushed_at alone) and a save are both seen
    rw = sqlite3.connect(db)
    rw.execute("UPDATE saved_playlists SET pushed_at = 9999999999 WHERE id = 1")
    rw.commit()
    check = own.switch_off(db, rec)
    assert not check["clean"] and check["marks"]["last_playlist_at"]["moved"]
    rw.execute("INSERT INTO saved_playlists (kind, title, keys, created_at, updated_at) "
               "VALUES ('mix', 'late one', '[101]', 9999999999, 9999999999)")
    rw.commit()
    rw.close()
    sp = next(t for t in own.switch_off(db, rec)["tables"] if t["table"] == "saved_playlists")
    assert sp["new"] == 1 and sp["examples"][0]["title"] == "late one"


def test_rollback_puts_the_switches_aside_and_copy_again(owned):
    own.rollback(owned.data_dir, "playlists", REASON)
    have = {r[0] for r in _lib(owned, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "playlist_servers" not in have and any(t.startswith("playlist_servers__rolled_back_") for t in have)
    assert own.copy(owned.legacy_db, owned.data_dir, "playlists", "again")["state"] == own.OWNED


# --- before the copy -----------------------------------------------------------------------------------------

def test_every_write_refused_before_the_copy(settings):
    own.copy(settings.legacy_db, settings.data_dir, "plex", REASON)
    c = TestClient(create_app(settings))
    r = c.post("/api/junction/save", json={"query": TREE, "reason": REASON})
    assert r.status_code == 409 and "playlists cut-over isn't owned" in r.json()["detail"]
    assert c.put("/api/playlists/1/servers/plex", json={"on": True, "reason": REASON}).status_code == 409
    assert c.post("/api/playlists/log/1/undo", json={"reason": REASON}).status_code == 409
    assert c.get("/api/playlists/log").json() == {"owned": False, "entries": []}
    # the switches stay jimbo-dj's, read-only
    sw = c.get("/api/playlists").json()
    assert sw["owner"] == "jimbo-dj"
    assert all(not w["settable"] for k in sw["kinds"] for r in k["rows"] for w in r["switches"])
    assert [r["job"] for r in own.runs(settings.data_dir, job=playlist_writes.JOB_SAVE)] == ["playlist_save"]


def test_reason_required(owned):
    with pytest.raises(StepRefused, match="reason"):
        playlist_writes.save(owned, {"query": TREE})
    with pytest.raises(StepRefused, match="reason"):
        playlist_writes.set_switch(owned, "1", "plex", True, " ")


# --- saving from the Junction ---------------------------------------------------------------------------------

def test_save_is_what_the_junction_previews(client, owned, db):
    preview = client.get(f"/api/junction?{TREE}").json()["picked"]["tracks"]
    r = client.post("/api/junction/save", json={"query": TREE, "name": "Teens", "reason": REASON,
                                                 "from": "/library/junction?" + TREE})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["action"] == "saved" and out["playlist"]["title"] == "\U0001F9ED Teens"
    pid = out["playlist"]["id"]
    row = _lib(owned, "SELECT kind, keys, source, in_plex FROM saved_playlists WHERE id = ?", (pid,))[0]
    assert row[0] == "explore" and row[3] == 0
    assert json.loads(row[1]) == [t["rating_key"] for t in preview]
    src = json.loads(row[2])
    assert src["make"]["type"] == "rules" and src["from"] == "/library/junction?" + TREE
    # all three switches off for a new playlist; the playlist reads back through the reading connection
    assert not any(s["on"] for s in out["playlist"]["switches"].values())
    one = client.get(f"/api/playlists/{out['playlist']['slug']}").json()
    assert one["owner"] == "traqfreq" and [w["settable"] for w in one["playlist"]["switches"]] == [True] * 3
    assert one["stored"]["count"] == len(preview)
    assert _legacy(db, "SELECT COUNT(*) FROM saved_playlists WHERE title = ?", ("\U0001F9ED Teens",))[0][0] == 0
    run = own.runs(owned.data_dir, job=playlist_writes.JOB_SAVE)[0]
    assert run["ok"] and run["reason"] == REASON and "/undo" in run["undo"]


def test_save_again_replaces_and_keeps_switches(client, owned):
    first = client.post("/api/junction/save", json={"query": TREE, "name": "Teens", "reason": REASON,
                                                     "servers": {"jellyfin": True}}).json()
    assert first["playlist"]["switches"]["jellyfin"]["on"]
    again = client.post("/api/junction/save", json={"query": TREE.replace("n=8", "n=5"), "name": "Teens",
                                                     "reason": REASON}).json()
    assert again["action"] == "replaced" and again["playlist"]["id"] == first["playlist"]["id"]
    assert again["playlist"]["switches"]["jellyfin"]["on"] and again["playlist"]["tracks"] == 5
    # undo the replace: the first save's tracks are back
    assert client.post(f"/api/playlists/log/{again['log_id']}/undo", json={"reason": REASON}).status_code == 200
    keys = _lib(owned, "SELECT keys FROM saved_playlists WHERE id = ?", (first["playlist"]["id"],))[0][0]
    assert len(json.loads(keys)) == first["playlist"]["tracks"]


def test_bad_saves(client):
    assert client.post("/api/junction/save", json={"reason": REASON}).status_code == 400
    assert client.post("/api/junction/save", json={"query": "b=nope:x", "reason": REASON}).status_code == 400
    r = client.post("/api/junction/save", json={"query": TREE, "reason": REASON, "servers": {"spotify": True}})
    assert r.status_code == 400


# --- the switches and undo -------------------------------------------------------------------------------------

def test_three_switches_each_on_its_own(client, owned):
    slug = client.get("/api/playlists").json()["kinds"][0]["rows"][0]["slug"]
    for server in ("navidrome", "jellyfin"):
        r = client.put(f"/api/playlists/{slug}/servers/{server}", json={"on": True, "reason": REASON})
        assert r.status_code == 200 and r.json()["action"] == "on"
    assert client.put(f"/api/playlists/{slug}/servers/navidrome",
                      json={"on": True, "reason": REASON}).json()["action"] == "unchanged"
    sw = {w["server"]: w for w in client.get(f"/api/playlists/{slug}").json()["playlist"]["switches"]}
    assert sw["navidrome"]["on"] and sw["jellyfin"]["on"] and sw["navidrome"]["set_by"] == "traqfreq"
    assert client.put(f"/api/playlists/{slug}/servers/spotify", json={"on": True, "reason": REASON}).status_code == 400
    assert client.put("/api/playlists/nope/servers/plex", json={"on": True, "reason": REASON}).status_code == 404
    assert client.get("/api/playlists").json()["on"]["navidrome"] == 1


def test_plex_switch_keeps_in_plex_in_step_and_undo(client, owned):
    pid = _lib(owned, "SELECT id FROM saved_playlists WHERE in_plex = 1 LIMIT 1")[0][0]
    before = _lib(owned, "SELECT * FROM playlist_servers WHERE playlist_id = ? AND server = 'plex'", (pid,))
    r = client.put(f"/api/playlists/{pid}/servers/plex", json={"on": False, "reason": REASON}).json()
    assert _lib(owned, "SELECT in_plex FROM saved_playlists WHERE id = ?", (pid,))[0][0] == 0
    u = client.post(f"/api/playlists/log/{r['log_id']}/undo", json={"reason": REASON})
    assert u.status_code == 200
    assert _lib(owned, "SELECT * FROM playlist_servers WHERE playlist_id = ? AND server = 'plex'", (pid,)) == before
    assert _lib(owned, "SELECT in_plex FROM saved_playlists WHERE id = ?", (pid,))[0][0] == 1
    assert client.post(f"/api/playlists/log/{r['log_id']}/undo", json={"reason": REASON}).status_code == 409
    assert client.post(f"/api/playlists/log/{u.json()['log_id']}/undo", json={"reason": REASON}).status_code == 409


def test_undo_newest_first_and_a_new_save_taken_out(client, owned):
    out = client.post("/api/junction/save", json={"query": TREE, "name": "Teens", "reason": REASON,
                                                   "servers": {"navidrome": True}}).json()
    slug = out["playlist"]["slug"]
    log = client.get(f"/api/playlists/{slug}/log").json()["entries"]
    assert [(e["action"], e["server"]) for e in log] == [("switch", "navidrome"), ("save", None)]
    assert "tracks" in log[1]["after"] and "keys" not in log[1]["after"]
    r = client.post(f"/api/playlists/log/{out['log_id']}/undo", json={"reason": REASON})
    assert r.status_code == 409 and "newer change" in r.json()["detail"]
    assert client.post(f"/api/playlists/log/{log[0]['id']}/undo", json={"reason": REASON}).status_code == 200
    assert client.post(f"/api/playlists/log/{out['log_id']}/undo", json={"reason": REASON}).status_code == 200
    assert client.get(f"/api/playlists/{slug}").status_code == 404
    assert _lib(owned, "SELECT COUNT(*) FROM playlist_servers WHERE playlist_id = ?", (out["playlist"]["id"],)) == [(0,)]
    assert [e["action"] for e in client.get("/api/playlists/log").json()["entries"]][:2] == ["undo", "undo"]


def test_a_plex_switch_undone_seconds_later_lets_the_save_before_it_be_undone(client, owned, monkeypatch):
    """T39: jimbo-dj's set_in_plex stamps updated_at; the switch's undo puts the stamp back, so the save's own check
    (updated_at and keys as it left them) still holds however much later the undo runs."""
    import time as _time
    real, step = _time.time, [0.0]

    def later():
        step[0] += 3.0  # every call three seconds on: the stamps can't match by chance
        return real() + step[0]
    out = client.post("/api/junction/save", json={"query": TREE, "name": "Stamped", "reason": REASON}).json()
    monkeypatch.setattr(_time, "time", later)
    on = client.put(f"/api/playlists/{out['playlist']['id']}/servers/plex", json={"on": True, "reason": REASON}).json()
    assert client.post(f"/api/playlists/log/{on['log_id']}/undo", json={"reason": REASON}).status_code == 200
    assert client.post(f"/api/playlists/log/{out['log_id']}/undo", json={"reason": REASON}).status_code == 200
