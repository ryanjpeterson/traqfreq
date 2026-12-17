"""T38, P6 cut-over 4: pushing to Plex, Jellyfin and Navidrome with preview, log and undo, and rollback undoing every
push. Only against the fixture from scripts/make_fixture.py (invented rows) and the stand-in servers in push_fakes
(httpx.MockTransport): never a real server."""

import hashlib
import json
import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient

from traqfreq import own, playlist_push, playlist_writes, push_clients
from traqfreq.app import create_app
from traqfreq.playlog import StepFailed, StepRefused
from traqfreq.reading import ServerError
from traqfreq.settings import Settings

from conftest import _load_make_fixture
from push_fakes import FakeJellyfin, FakeNavidrome, FakePlex, calls

REASON = "T38 test"
ENV = {"plex_url": "http://plex.test:32400", "plex_token": "plex-secret", "jellyfin_url": "http://jf.test",
       "jellyfin_key": "jf-secret", "jellyfin_user": "listener", "navidrome_url": "http://nd.test",
       "navidrome_user": "listener", "navidrome_password": "nd-secret"}
ND = {k: f"b{k:031x}"[:32] for k in (101, 102, 103, 104)}  # P3's Navidrome matches in the fixture (105: hidden path)
JF = {k: f"a{k:031x}"[:32] for k in (101, 102, 103, 104, 105)}


@pytest.fixture
def fakes(monkeypatch):
    f = {"plex": FakePlex(), "jellyfin": FakeJellyfin(), "navidrome": FakeNavidrome()}
    monkeypatch.setattr(push_clients, "TRANSPORTS", {s: httpx.MockTransport(x.handler) for s, x in f.items()})
    return f


@pytest.fixture
def base(tmp_path):
    mf = _load_make_fixture()
    db = mf.build(tmp_path / "jimbodj.sqlite")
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
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def _push(s, ref, server, reason=REASON):
    p = playlist_push.preview(s, ref, server)
    return p, playlist_push.push(s, ref, server, reason, p["digest"])


def _switch(s, ref, server, on):
    playlist_writes.set_switch(s, ref, server, on, REASON)


# --- before the copy, and not set up ------------------------------------------------------------------------------

def test_refused_before_the_copy(base, fakes):
    with pytest.raises(StepRefused, match="isn't owned"):
        playlist_push.preview(base, "night-lines", "plex")
    own.copy(base.legacy_db, base.data_dir, "plex", REASON)
    with pytest.raises(StepRefused, match="isn't owned"):
        playlist_push.push(base, "night-lines", "plex", REASON, "x")
    assert _lib(base, "SELECT ok, note FROM runs WHERE job = 'playlist_push'")[-1][0] == 0
    assert all(f.requests == [] for f in fakes.values())  # no server was asked anything
    c = TestClient(create_app(base))
    assert c.get("/api/playlists/night-lines/servers/plex/preview").status_code == 409
    assert c.post("/api/playlists/night-lines/servers/plex/push", json={"reason": "x", "digest": "y"}).status_code == 409


def test_not_set_up(owned, fakes):
    from dataclasses import replace

    s = replace(owned, navidrome_password=None)
    p = playlist_push.preview(s, "night-lines", "navidrome")
    assert "TRAQFREQ_NAVIDROME_PASSWORD" in p["read_error"] and p["digest"] is None
    assert p["found"]["count"] == 3  # found and missing come from P3's matches, without the server
    with pytest.raises(StepRefused, match="isn't set up"):
        playlist_push.push(s, "night-lines", "navidrome", REASON, "x")
    assert "nd-secret" not in json.dumps(p)


def test_needs_a_reason_and_a_known_server(owned):
    with pytest.raises(StepRefused, match="reason"):
        playlist_push.push(owned, "night-lines", "plex", " ", "x")
    with pytest.raises(playlist_writes.BadRequest):
        playlist_push.preview(owned, "night-lines", "spotify")


# --- Plex: jimbo-dj's playlists taken over by plex_key, through its own store.sync ----------------------------

def test_plex_preview_and_take_over_in_place(owned, fakes):
    plex = fakes["plex"]
    before_db = hashlib.sha256(owned.legacy_db.read_bytes()).hexdigest()
    p = playlist_push.preview(owned, "night-lines", "plex")
    assert p["action"] == "push" and p["on"] and p["server_key"] == "9001"
    assert [f["rating_key"] for f in p["found"]["rows"]] == [101, 103, 102, 105]  # the saved order
    assert p["missing"]["count"] == 0
    assert p["now"]["key"] == "9001" and [i["id"] for i in p["now"]["items"]] == ["101", "103", "102"]
    assert p["takes_out"]["count"] == 0 and p["adds"]["count"] == 1 and not p["same"]
    assert not calls(plex, "POST", "PUT", "DELETE")  # a preview only reads
    r = playlist_push.push(owned, "night-lines", "plex", REASON, p["digest"])
    assert r["action"] == "updated" and r["server_key"] == "9001" and r["sent"] == 4
    assert plex.keys(9001) == [101, 103, 102, 105] and set(plex.lists) == {9001, 9002, 7000}  # same key, none new
    assert plex.lists[7000]["title"] == "My own mix" and plex.keys(7000) == [101]  # Ryan's own untouched
    assert all(path.startswith("/playlists") for m, path in plex.requests if m != "GET")  # writes: playlists only
    desc = plex.lists[9001]["summary"]  # Plex's description: traqfreq's, with when it was pushed
    assert "Made by traqfreq. Updated " in desc and "jimbo-dj" not in desc
    row = _lib(owned, "SELECT pushed_at, server_key, error FROM playlist_servers WHERE playlist_id = 1 AND server = 'plex'")[0]
    assert row[0] and row[1] == "9001" and row[2] is None
    assert _lib(owned, "SELECT plex_key, plex_error FROM saved_playlists WHERE id = 1")[0] == (9001, None)
    e = playlist_writes.log(owned, "night-lines")["entries"][0]
    assert e["action"] == "push" and e["server"] == "plex" and e["before"]["items"] == 3 and e["after"]["items"] == 4
    assert e["can_undo"]
    assert hashlib.sha256(owned.legacy_db.read_bytes()).hexdigest() == before_db  # jimbo-dj's file untouched
    run = _lib(owned, "SELECT ok, reason, undo FROM runs WHERE job = 'playlist_push'")[-1]
    assert run[0] == 1 and run[1] == REASON and "undo" in run[2]

    playlist_writes.undo(owned, e["id"], "put it back")
    assert plex.keys(9001) == [101, 103, 102] and set(plex.lists) == {9001, 9002, 7000}
    assert _lib(owned, "SELECT plex_key FROM saved_playlists WHERE id = 1")[0][0] == 9001
    with pytest.raises(StepRefused, match="already undone"):
        playlist_writes.undo(owned, e["id"], "again")


def test_plex_off_takes_it_off_and_undo_puts_it_back(owned, fakes):
    plex = fakes["plex"]
    _switch(owned, "daily-mix", "plex", False)
    p, r = _push(owned, "daily-mix", "plex")
    assert p["action"] == "remove" and p["takes_out"]["count"] == 3 and r["action"] == "removed"
    assert 9002 not in plex.lists and plex.by_title("🎧 Daily mix") is None
    assert _lib(owned, "SELECT server_key FROM playlist_servers WHERE playlist_id = 4 AND server = 'plex'")[0][0] is None
    playlist_writes.undo(owned, r["log_id"], "back")
    key = plex.by_title("🎧 Daily mix")
    assert key is not None and plex.keys(key) == [101, 103, 104]  # made again (Plex gives it a new key)
    assert _lib(owned, "SELECT server_key FROM playlist_servers WHERE playlist_id = 4 AND server = 'plex'")[0][0] == str(key)
    p = playlist_push.preview(owned, "daily-mix", "plex")
    assert p["action"] == "remove"  # the switch is still off: the next push would take it off again


def test_a_new_plex_playlist_is_made_and_its_undo_takes_it_off(owned, fakes):
    plex = fakes["plex"]
    _switch(owned, "from-the-2020s", "plex", True)
    p, r = _push(owned, "from-the-2020s", "plex")
    assert p["now"] is None and r["action"] == "created"
    key = int(r["server_key"])
    assert plex.lists[key]["title"] == "🧭 From the 2020s" and plex.keys(key) == [103, 104, 105]
    playlist_writes.undo(owned, r["log_id"], "no")
    assert key not in plex.lists and set(plex.lists) == {9001, 9002, 7000}


def test_the_preview_must_be_current(owned, fakes):
    p = playlist_push.preview(owned, "night-lines", "plex")
    fakes["plex"].lists[9001]["items"].pop()  # someone edits it in Plex after the preview
    with pytest.raises(StepRefused, match="preview is out of date"):
        playlist_push.push(owned, "night-lines", "plex", REASON, p["digest"])
    with pytest.raises(StepRefused, match="preview is out of date"):
        playlist_push.push(owned, "night-lines", "plex", REASON, "")
    p2 = playlist_push.preview(owned, "night-lines", "plex")
    assert p2["digest"] != p["digest"] and p2["takes_out"]["count"] == 0
    playlist_push.push(owned, "night-lines", "plex", REASON, p2["digest"])


def test_the_undo_needs_the_server_as_the_push_left_it(owned, fakes):
    _, r = _push(owned, "night-lines", "plex")
    fakes["plex"].lists[9001]["items"].pop()
    with pytest.raises(StepRefused, match="list changed since this push"):
        playlist_writes.undo(owned, r["log_id"], "x")


def test_plex_renamed_or_not_ours_is_left_alone(owned, fakes):
    plex = fakes["plex"]
    plex.lists[9001]["title"] = "Night lines (mine now)"  # renamed in Plex: no emoji, so not jimbo-dj's any more
    p = playlist_push.preview(owned, "night-lines", "plex")
    assert p["digest"] is None and "leaves it alone" in p["read_error"]
    with pytest.raises(StepRefused, match="leaves it alone"):
        playlist_push.push(owned, "night-lines", "plex", REASON, "x")
    assert plex.keys(9001) == [101, 103, 102] and not calls(plex, "POST", "PUT", "DELETE")


def test_the_plex_client_writes_only_playlists(fakes):
    with push_clients.PlexPlaylistServer("http://plex.test:32400", "plex-secret") as c:
        for method, path in (("PUT", "/library/metadata/101"), ("DELETE", "/library/sections/1"),
                             ("POST", "/library/metadata/101/rate")):
            with pytest.raises(ServerError, match="writes only playlists"):
                c._send(method, path)
    assert not calls(fakes["plex"], "POST", "PUT", "DELETE")


def test_a_failed_push_is_recorded(owned, fakes):
    fakes["plex"].fail = "write"
    p = playlist_push.preview(owned, "night-lines", "plex")
    with pytest.raises(StepFailed, match="Plex refused the push"):
        playlist_push.push(owned, "night-lines", "plex", REASON, p["digest"])
    err = _lib(owned, "SELECT error FROM playlist_servers WHERE playlist_id = 1 AND server = 'plex'")[0][0]
    assert "500" in err and "plex-secret" not in err
    assert not [e for e in playlist_writes.log(owned, "night-lines")["entries"] if e["action"] == "push"]
    assert playlist_push.due(owned)["rows"][0]["why"] in ("failed",)


# --- Navidrome: NaviBeat's rules ----------------------------------------------------------------------------------

def test_navidrome_made_marked_and_changed_in_place(owned, fakes):
    nd = fakes["navidrome"]
    _switch(owned, "from-the-2020s", "navidrome", True)
    p = playlist_push.preview(owned, "from-the-2020s", "navidrome")
    assert [f["id"] for f in p["found"]["rows"]] == [ND[103], ND[104]]  # only songs Navidrome has, in order
    assert p["missing"]["rows"] == [{"rating_key": 105, "reason": "hidden_path", "title": "Coil", "artist": "Ada Vey"}]
    r = playlist_push.push(owned, "from-the-2020s", "navidrome", REASON, p["digest"])
    pid = r["server_key"]
    made = nd.lists[pid]
    assert made == {"name": "🧭 From the 2020s", "comment": push_clients.MARK, "owner": "listener",
                    "songs": [ND[103], ND[104]]}
    assert ND.get(105) is None and all(("songId", "b" + "0" * 30 + "69") not in q for _, q in nd.requests)

    # saved again with another order: the same playlist id, its songs replaced in one updatePlaylist
    _lib_exec(owned, "UPDATE saved_playlists SET keys = ?, updated_at = CAST(strftime('%s', 'now') AS INTEGER) - 50 WHERE id = 3",
              (json.dumps([104, 101, 103]),))
    _lib_exec(owned, "UPDATE playlist_servers SET pushed_at = pushed_at - 100 WHERE playlist_id = 3")
    assert [r for r in playlist_push.due(owned)["rows"] if r["server"] == "navidrome"] == [
        {"playlist_id": 3, "slug": "from-the-2020s", "title": "🧭 From the 2020s", "kind": "explore",
         "server": "navidrome", "why": "saved_since", "error": None}]
    nd.requests.clear()
    p2, r2 = _push(owned, "from-the-2020s", "navidrome")
    assert p2["takes_out"]["count"] == 0 and p2["adds"]["count"] == 1
    assert r2["server_key"] == pid and nd.lists[pid]["songs"] == [ND[104], ND[101], ND[103]]
    assert not calls(nd, "createPlaylist", "deletePlaylist") and len(calls(nd, "updatePlaylist")) == 1
    assert not [r for r in playlist_push.due(owned)["rows"] if r["server"] == "navidrome"]

    # undone: the list before it, still in place
    playlist_writes.undo(owned, r2["log_id"], "back")
    assert nd.lists[pid]["songs"] == [ND[103], ND[104]] and not calls(nd, "createPlaylist", "deletePlaylist")


def _lib_exec(settings, sql, args=()):
    conn = sqlite3.connect(own.path(settings.data_dir))
    try:
        with conn:
            conn.execute(sql, args)
    finally:
        conn.close()


def test_navidrome_never_touches_a_playlist_it_didnt_make(owned, fakes):
    nd = fakes["navidrome"]
    _switch(owned, "daily-mix", "navidrome", True)  # NaviBeat already has a "🎧 Daily mix" of Ryan's own
    p = playlist_push.preview(owned, "daily-mix", "navidrome")
    assert p["digest"] is None and "never touched" in p["read_error"]
    with pytest.raises(StepRefused, match="never touched"):
        playlist_push.push(owned, "daily-mix", "navidrome", REASON, "x")
    assert nd.lists["nb1"] == {"name": "🎧 Daily mix", "comment": "", "owner": "listener", "songs": ["b1"]}
    assert not calls(nd, "createPlaylist", "updatePlaylist", "deletePlaylist")


def test_navidrome_edit_in_navibeat_shows_in_the_preview(owned, fakes):
    nd = fakes["navidrome"]
    _switch(owned, "night-lines", "navidrome", True)
    _, r = _push(owned, "night-lines", "navidrome")
    pid = r["server_key"]
    nd.lists[pid]["songs"].append("b-added-in-navibeat")
    p = playlist_push.preview(owned, "night-lines", "navidrome")
    assert p["takes_out"] == {"count": 1, "rows": [{"id": "b-added-in-navibeat", "title": "song b-added-in-navibeat",
                                                    "artist": None}]}
    playlist_push.push(owned, "night-lines", "navidrome", REASON, p["digest"])
    assert nd.lists[pid]["songs"] == [ND[101], ND[103], ND[102]]  # 105 has a hidden path there
    # the log keeps the server's list before the push (with NaviBeat's edit): its undo puts that back
    e = playlist_writes.log(owned, "night-lines")["entries"][0]
    playlist_writes.undo(owned, e["id"], "keep the edit")
    assert nd.lists[pid]["songs"][-1] == "b-added-in-navibeat"


def test_navidrome_off_takes_it_off(owned, fakes):
    nd = fakes["navidrome"]
    _switch(owned, "night-lines", "navidrome", True)
    _, r = _push(owned, "night-lines", "navidrome")
    _switch(owned, "night-lines", "navidrome", False)
    p, r2 = _push(owned, "night-lines", "navidrome")
    assert p["action"] == "remove" and r2["action"] == "removed" and r["server_key"] not in nd.lists
    assert set(nd.lists) == {"nb1"}


# --- Jellyfin -------------------------------------------------------------------------------------------------------

def test_jellyfin_made_replaced_and_undone(owned, fakes):
    jf = fakes["jellyfin"]
    _switch(owned, "daily-mix", "jellyfin", True)
    _, r = _push(owned, "daily-mix", "jellyfin")
    pid = r["server_key"]
    assert jf.lists[pid] == {"name": "🎧 Daily mix", "ids": [JF[101], JF[103], JF[104]]}
    _lib_exec(owned, "UPDATE saved_playlists SET keys = ?, updated_at = updated_at + 5 WHERE id = 4",
              (json.dumps([105, 101]),))
    _, r2 = _push(owned, "daily-mix", "jellyfin")
    assert r2["server_key"] == pid and jf.lists[pid]["ids"] == [JF[105], JF[101]]
    with pytest.raises(StepRefused, match="newer push to Jellyfin"):
        playlist_writes.undo(owned, r["log_id"], "older first?")
    playlist_writes.undo(owned, r2["log_id"], "back")
    playlist_writes.undo(owned, r["log_id"], "and back")
    assert pid not in jf.lists and set(jf.lists) == {"pl-own"}


def test_jellyfin_never_touches_a_playlist_it_didnt_make(owned, fakes):
    _switch(owned, "from-the-2020s", "jellyfin", True)  # "pl-own" has this title, made by hand in Jellyfin
    p = playlist_push.preview(owned, "from-the-2020s", "jellyfin")
    assert "never touched" in p["read_error"]
    assert fakes["jellyfin"].lists["pl-own"]["ids"] == ["x"]


def test_a_switch_undo_waits_for_its_push(owned, fakes):
    _switch(owned, "night-lines", "jellyfin", True)
    sw = playlist_writes.log(owned, "night-lines")["entries"][0]
    _push(owned, "night-lines", "jellyfin")
    with pytest.raises(StepRefused, match="changed since"):
        playlist_writes.undo(owned, sw["id"], "x")


# --- rollback: every push undone from the log --------------------------------------------------------------------

def test_rollback_undoes_every_push(owned, fakes, monkeypatch, capsys):
    plex, nd, jf = fakes["plex"], fakes["navidrome"], fakes["jellyfin"]
    _push(owned, "night-lines", "plex")
    _lib_exec(owned, "UPDATE saved_playlists SET keys = ?, updated_at = updated_at + 5 WHERE id = 1", ("[102, 101]",))
    _push(owned, "night-lines", "plex")
    _switch(owned, "night-lines", "navidrome", True)
    _push(owned, "night-lines", "navidrome")
    _switch(owned, "daily-mix", "jellyfin", True)
    _push(owned, "daily-mix", "jellyfin")
    assert plex.keys(9001) == [102, 101] and len(nd.lists) == 2 and len(jf.lists) == 2
    env = {"TRAQFREQ_DATA_DIR": str(owned.data_dir), "TRAQFREQ_LEGACY_DB": str(owned.legacy_db),
           "TRAQFREQ_PLEX_URL": ENV["plex_url"], "TRAQFREQ_PLEX_TOKEN": ENV["plex_token"],
           "TRAQFREQ_JELLYFIN_URL": ENV["jellyfin_url"], "TRAQFREQ_JELLYFIN_KEY": ENV["jellyfin_key"],
           "TRAQFREQ_JELLYFIN_USER": "listener", "TRAQFREQ_NAVIDROME_URL": ENV["navidrome_url"],
           "TRAQFREQ_NAVIDROME_USER": "listener", "TRAQFREQ_NAVIDROME_PASSWORD": ENV["navidrome_password"]}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert own.main(["rollback", "playlists", "--reason", "back to jimbo-dj"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert len(out["pushes"]["undone"]) == 4 and out["pushes"]["failed"] == [] and out["state"] == own.ROLLED_BACK
    assert plex.keys(9001) == [101, 103, 102]  # jimbo-dj's own list, as it left it
    assert set(nd.lists) == {"nb1"} and set(jf.lists) == {"pl-own"}
    assert "plex-secret" not in json.dumps(out) and "nd-secret" not in json.dumps(out)


def test_rollback_refuses_when_a_push_cant_be_undone(owned, fakes, monkeypatch, capsys):
    _push(owned, "night-lines", "plex")
    fakes["plex"].lists[9001]["items"].pop()  # changed in Plex since
    for k, v in {"TRAQFREQ_DATA_DIR": str(owned.data_dir), "TRAQFREQ_LEGACY_DB": str(owned.legacy_db),
                 "TRAQFREQ_PLEX_URL": ENV["plex_url"], "TRAQFREQ_PLEX_TOKEN": ENV["plex_token"]}.items():
        monkeypatch.setenv(k, v)
    assert own.main(["rollback", "playlists", "--reason", "x"]) == 1
    assert "couldn't be undone" in capsys.readouterr().out
    assert own.record(owned.data_dir, "playlists")["state"] == own.OWNED
    assert own.main(["rollback", "playlists", "--reason", "x", "--leave-pushes"]) == 0
    assert own.record(owned.data_dir, "playlists")["state"] == own.ROLLED_BACK


# --- the API --------------------------------------------------------------------------------------------------------

def test_api(owned, fakes):
    c = TestClient(create_app(owned))
    p = c.get("/api/playlists/night-lines/servers/plex/preview").json()
    assert p["action"] == "push" and p["digest"]
    assert c.post("/api/playlists/night-lines/servers/plex/push", json={"digest": p["digest"]}).status_code == 409
    r = c.post("/api/playlists/night-lines/servers/plex/push", json={"digest": p["digest"], "reason": "go"})
    assert r.status_code == 200 and r.json()["action"] == "updated"
    assert c.get("/api/playlists/pushes/due").json()["owned"] is True
    assert c.get("/api/playlists/nope/servers/plex/preview").status_code == 404
    assert c.get("/api/playlists/night-lines/servers/spotify/preview").status_code == 400
    fakes["plex"].fail = "write"
    p = c.get("/api/playlists/night-lines/servers/plex/preview").json()
    _lib_exec(owned, "UPDATE saved_playlists SET keys = '[101]' WHERE id = 1")
    p = c.get("/api/playlists/night-lines/servers/plex/preview").json()
    r = c.post("/api/playlists/night-lines/servers/plex/push", json={"digest": p["digest"], "reason": "go"})
    assert r.status_code == 502 and "plex-secret" not in r.text
    e = c.get("/api/playlists/night-lines/log").json()["entries"][0]
    assert e["action"] == "push" and isinstance(e["after"]["items"], int)


def test_the_description_says_traqfreq_and_when():
    at = 1797512516.0  # 2026-12-17 13:01:56 UTC
    d = playlist_push.description("40 tracks: 2010s metal. Ordered so key and tempo flow. Made by jimbo-dj.", at,
                                  "America/Denver")
    assert d == "40 tracks: 2010s metal. Ordered so key and tempo flow. Made by traqfreq. Updated 17 Dec 2026, 06:01."
    assert playlist_push.description(d, at + 3600, "America/Denver").endswith("Made by traqfreq. Updated 17 Dec 2026, 07:01.")
    assert playlist_push.description(d, at + 3600, "America/Denver").count("Made by") == 1  # replaced, not added again
    assert playlist_push.description("", at, "UTC") == "Made by traqfreq. Updated 17 Dec 2026, 13:01."
